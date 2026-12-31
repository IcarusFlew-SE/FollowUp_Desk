"""Application controller: everything the window does, with no widget code, so it is testable.

Threading model (kept deliberately simple):
  * the GUI thread owns the window and the Controller;
  * ONE worker thread owns the browser (Playwright objects are bound to the thread that made them)
    and the SQLite connection, and executes commands one at a time from a queue;
  * the worker reports back only through an events queue that the GUI polls.
"""
from __future__ import annotations

import logging
import queue
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

from .config import AppConfig
from .domain import mask_phone
from .runner import CycleReport, Plan, Runner, shop_phone
from .sender import Outcome, Sender
from .store import HistoryMissing, Store, check_history
from .workbook import PAUSED, Book, load_book

log = logging.getLogger("followup")
RETENTION_DAYS = 730
# What the app was doing, in plain words, for error messages ("Something went wrong while ...").
DOING = {"refresh": "reading your files", "cycle": "checking for messages to send", "warmup": "opening WhatsApp",
         "connect": "connecting WhatsApp", "resolve": "saving your answer about a message",
         "approve": "saving your approval", "test": "sending the test message"}


@dataclass
class Snapshot:
    kind: str                                  # "refresh" | "cycle"
    at: datetime
    book: Book | None = None
    plan: Plan | None = None
    recent: list[dict] = field(default_factory=list)
    claimed_today: int = 0
    report: CycleReport | None = None
    error: str | None = None
    upcoming: list = field(default_factory=list)   # [(date, Planned)] for the next 14 days
    needs_approval: bool = False               # first day: sending waits for 'Approve today's messages'
    summary: str = ""                          # the latest daily summary text (counts only)


class Worker(threading.Thread):
    def __init__(self, db_path: Path, workbook_path: str, sender_factory: Callable[[], Sender],
                 net_time: Callable[[], datetime | None], events: "queue.Queue",
                 now_fn: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
                 first_day_approval: bool = False):
        super().__init__(daemon=True, name="followup-worker")
        self.first_day_approval = first_day_approval
        self.db_path, self.workbook_path = db_path, workbook_path
        self.details_file = ""                 # the customer-details file linked in the app ('' = none)
        self.sender_factory, self.net_time, self.events, self.now_fn = sender_factory, net_time, events, now_fn
        self._commands: queue.Queue = queue.Queue()
        self.store: Store | None = None
        self.sender: Sender | None = None
        self.runner: Runner | None = None
        self._last_wait: str | None = None     # the last "waiting" reason written to the log

    def submit(self, name: str, **kwargs) -> None:
        self._commands.put((name, kwargs))

    def run(self) -> None:
        try:
            check_history(self.db_path)
            self.store = Store(self.db_path)
            now = self.now_fn()
            interrupted = self.store.recover_pending(now)
            self.store.prune(RETENTION_DAYS, now)
            self._backup()
            self.sender = self.sender_factory()
            self.runner = Runner(self.store, self.sender, self.net_time, first_day_approval=self.first_day_approval,
                                 now_fn=self.now_fn)
            log.info("FollowUp Desk started.")
            if interrupted:
                log.warning("%s message(s) were being sent when the app last closed. They are marked "
                            "CHECK THE CHAT on the Activity tab.", interrupted)
                self.events.put(("notice", f"{interrupted} message(s) were interrupted last time. "
                                           "Check them in the Activity tab."))
        except HistoryMissing as exc:
            log.error("The send history (state.db) is missing. Newest copy: %s. Nothing is sent.", exc.newest.name)
            self.events.put(("fatal", "The app's record of sent messages (state.db) is missing, so nothing is sent: "
                                      "customers could get the same message twice. Contact support, who can put back "
                                      f"the copy {exc.newest.name} from the app's backup folder."))
            return
        except Exception:
            log.exception("The app could not start")
            self.events.put(("fatal", "The app could not start. Close it and open it again. If this keeps "
                                      "happening, restart the PC, then contact support."))
            return
        while True:
            name, kwargs = self._commands.get()
            failed = None
            if name == "quit":
                break
            try:
                getattr(self, "_do_" + name)(**kwargs)
            except Exception:  # a bug or an odd file must never kill the worker
                doing = DOING.get(name, "working")
                log.exception("Something went wrong while %s. The app carries on and tries again.", doing)
                failed = (f"Something went wrong while {doing}. The app carries on and will try "
                          "again at the next check. If it keeps happening, contact support.")
                self.events.put(("error", failed))
            finally:
                if name == "cycle":
                    self.events.put(("cycle_done", failed))
        self._shutdown()

    def _shutdown(self) -> None:
        for closer in (lambda: self.sender and self.sender.close(), lambda: self.store and self.store.close()):
            try:
                closer()
            except Exception:
                log.exception("A problem occurred while closing the app (nothing was lost)")

    # -- commands ---------------------------------------------------------------------------------
    def _backup(self) -> None:
        """Daily copy of the send history: without it a lost state.db could let messages repeat.
        A failed copy is logged and never stops sending."""
        if str(self.db_path) == ":memory:":
            return
        try:
            if self.store.backup(Path(self.db_path).parent / "backup", self.now_fn().date()):  # type: ignore[union-attr]
                log.info("Saved today's copy of the send history.")
        except Exception:
            log.warning("Today's copy of the send history could not be saved; sending carries on.", exc_info=True)

    def _load(self):
        path = self.workbook_path              # read once: the window can change it at any moment
        self.runner.file = path  # type: ignore[union-attr]
        return load_book(path, details_file=self.details_file)

    def _do_refresh(self) -> None:
        self._publish("refresh", self._load())

    def _do_cycle(self, include_missed: bool, stop: threading.Event) -> None:
        self._backup()
        book = self._load()
        report = self.runner.cycle(book, self.now_fn(), include_missed, stop)  # type: ignore[union-attr]
        if book.ok and self.runner.send_summary(book, self.now_fn()):  # type: ignore[union-attr]
            self.events.put(("notice", "Today's summary was sent to the shop's own WhatsApp number."))
        if report.sent or (report.blocked and "WhatsApp" in report.blocked):   # only what this check proved
            self.events.put(("whatsapp", bool(report.sent)))
        wait = report.blocked or report.aborted
        if wait != self._last_wait:            # log a waiting reason once, not every 5 minutes
            if wait:
                log.info("Waiting: %s", wait)
            elif self._last_wait:
                log.info("Ready again: sending is running normally.")
            self._last_wait = wait
        self._publish("cycle", book, report)

    def _do_warmup(self) -> None:
        """Open WhatsApp Web ahead of time so nobody has to click 'Connect WhatsApp'. A QR code
        that needs scanning is then noticed now, not when a message is already due."""
        problem = self.sender.ready()  # type: ignore[union-attr]
        self.events.put(("whatsapp", problem is None))
        if problem:
            self.events.put(("notice", problem))

    def _do_connect(self) -> None:
        connect = getattr(self.sender, "connect", None)
        if connect is None:
            self.events.put(("notice", "Demo mode: there is no WhatsApp to connect."))
            return
        self.events.put(("notice", "Opening WhatsApp Web. Scan the QR code with the shop phone."))
        ok = connect()
        log.info("WhatsApp connected." if ok else "WhatsApp is not connected yet (QR code not scanned, or window closed).")
        self.events.put(("whatsapp", bool(ok)))
        self.events.put(("notice", "WhatsApp is connected." if ok else
                         "WhatsApp is not connected: the QR code was not scanned within 3 minutes, or the "
                         "WhatsApp window was closed. Click 'Connect WhatsApp' to try again."))

    def _do_resolve(self, row_id: int, was_sent: bool) -> None:
        self.store.resolve(row_id, was_sent, self.now_fn())  # type: ignore[union-attr]
        self._do_refresh()

    def _do_approve(self, file: str) -> None:
        book = self._load()
        if book.ok and book.settings is not None and self.runner.file == file:  # type: ignore[union-attr]
            self.runner.approve(book, self.now_fn())  # type: ignore[union-attr]
            log.info("Today's messages were approved by the shop.")
        self._publish("refresh", book)

    def _do_test(self, text: str) -> None:
        """Send one message to the shop's own number so the owner sees the real wording and emoji. Not a
        customer message: no ledger row, no daily limit, any time of day."""
        book = self._load()
        phone = shop_phone(book) if book.ok else None
        if phone is None:
            self.events.put(("notice", "To send yourself a test, type the owner's WhatsApp number on the "
                                       "Settings sheet (shop_phone), save, and try again."))
            return
        problem = self.sender.ready()  # type: ignore[union-attr]
        if problem:
            self.events.put(("notice", problem))
            return
        result = self.sender.send(phone, "TEST (sent only to the shop's own number):\n\n" + text)  # type: ignore[union-attr]
        log.info("Test message to the shop's own number (%s): %s. %s", mask_phone(phone), result.outcome.value, result.detail)
        self.events.put(("notice", {Outcome.SENT: "The test message was sent to the shop's own WhatsApp number.",
                                    Outcome.FAILED: f"The test message was not sent: {result.detail}",
                                    Outcome.UNCERTAIN: "The test message may not have gone out. Look in WhatsApp."}
                         [result.outcome]))

    def _publish(self, kind: str, book: Book, report: CycleReport | None = None) -> None:
        now = self.now_fn()
        plan, claimed, error, upcoming = None, 0, None, []
        if book.ok and book.settings is not None:
            plan = self.runner.plan(book, now)  # type: ignore[union-attr]
            upcoming = self.runner.upcoming(book, now)  # type: ignore[union-attr]
            day = now.astimezone(ZoneInfo(book.settings.timezone)).date().isoformat()
            claimed = self.store.count_claims(day)  # type: ignore[union-attr]
        else:
            error = book.fatal[0] if book.fatal else "The data file could not be read."
        names = {self.store.ledger_id(k): c.name for c in book.customers  # type: ignore[union-attr]
                 for k in (c.key, *c.people, *c.yearly_people)}
        rules = {r.id: r.name for r in book.rules}
        rules.update({s.rule.id: s.name for s in book.scheduled})
        recent = [dict(row, name=names.get(row["customer_id"], row["customer_id"]),
                       rule=rules.get(row["rule_id"], row["rule_id"]))
                  for row in self.store.recent(300)]  # type: ignore[union-attr]
        needs = bool(plan) and self.runner.approval_needed(book, now)  # type: ignore[union-attr]
        summary = self.store.meta("summary_text") or ""  # type: ignore[union-attr]
        self.events.put(("snapshot", Snapshot(kind, now, book, plan, recent, claimed, report, error, upcoming, needs,
                                              summary)))


class Controller:
    def __init__(self, cfg: AppConfig, worker: Worker, events: "queue.Queue",
                 clock: Callable[[], float] = time.monotonic):
        self.cfg, self.worker, self.events, self._clock = cfg, worker, events, clock
        self.enabled = cfg.enabled and bool(cfg.workbook)
        self.busy = False
        self.fatal: str | None = None
        self.cycle_error: str | None = None     # the last check failed: the banner stays red until one succeeds
        self.paused: str | None = None          # several problems in a row: no checks until turned OFF and ON
        self.snapshot: Snapshot | None = None
        self.notices: list[str] = []
        self._stop: threading.Event | None = None
        self._next_run = 0.0
        self._busy_since = 0.0
        self.stuck = False         # a check ran far longer than its slowest possible length (R2)
        self.whatsapp: bool | None = None   # last known: connected, not connected, or not checked yet

    # -- lifecycle ----------------------------------------------------------------------------------
    def start(self) -> None:
        self.worker.start()
        if self.cfg.workbook:
            self.worker.submit("refresh")
        if self.enabled:
            self.worker.submit("warmup")

    def shutdown(self, wait: float = 15) -> None:
        if self._stop:
            self._stop.set()
        self.worker.submit("quit")
        self.worker.join(timeout=wait)

    # -- user actions ---------------------------------------------------------------------------------
    def set_workbook(self, path: str) -> None:
        self.cfg.workbook = path
        self.cfg.save()
        self.worker.workbook_path = path
        self.refresh()

    def set_details_file(self, path: str) -> None:
        """Link (or with '' unlink) the customer-details (POS) file; kept on this PC only."""
        self.cfg.details_file = path
        self.cfg.save()
        self.worker.details_file = path
        self.refresh()

    def refresh(self) -> None:
        if self.cfg.workbook:
            self.worker.submit("refresh")

    def toggle(self) -> bool:
        if not self.cfg.workbook:
            return False
        self.enabled = not self.enabled
        self.paused = None
        if self.enabled:
            self._next_run = 0.0
            self.worker.submit("warmup")
        elif self._stop:
            self._stop.set()       # interrupts the pause between messages
        self.cfg.enabled = self.enabled
        self.cfg.save()
        return self.enabled

    def connect(self) -> None:
        self.worker.submit("connect")

    def send_missed(self) -> bool:
        if self.busy or not self.cfg.workbook:
            return False
        self._request_cycle(include_missed=True)
        return True

    def approve(self) -> None:
        """First day: the shop has checked Due now. Sending starts at once."""
        self.worker.submit("approve", file=self.cfg.workbook)
        self._next_run = 0.0

    def test_send(self, text: str) -> None:
        self.worker.submit("test", text=text)

    def resolve(self, row_id: int, was_sent: bool) -> None:
        self.worker.submit("resolve", row_id=row_id, was_sent=was_sent)

    # -- called by the window every second ----------------------------------------------------------------
    def tick(self) -> bool:
        """Apply worker events and start a cycle when one is due. True if the display should refresh."""
        changed = False
        while True:
            try:
                kind, payload = self.events.get_nowait()
            except queue.Empty:
                break
            changed = True
            if kind == "snapshot":
                self.snapshot = payload
                if payload.report and payload.report.tripped:
                    self.paused = payload.report.aborted
            elif kind == "cycle_done":
                if self.stuck:
                    log.info("The slow check has finished; the app is running normally again.")
                self.busy = self.stuck = False
                self.cycle_error = payload
            elif kind == "whatsapp":
                self.whatsapp = payload
            elif kind == "fatal":
                self.fatal = payload
            elif kind in ("notice", "error"):
                self.notices.append(payload)
                del self.notices[:-20]
        if self.busy and not self.stuck and self._clock() - self._busy_since > self._stuck_after():
            self.stuck = changed = True
            log.warning("A check has been running for over %d minutes; WhatsApp or Edge may be stuck. "
                        "Close the app and open it again.", self._stuck_after() // 60)
        if self.enabled and not self.busy and not self.fatal and not self.paused and self._clock() >= self._next_run:
            self._request_cycle()
            changed = True
        return changed

    def _request_cycle(self, include_missed: bool = False) -> None:
        self.busy = True
        self._busy_since = self._clock()
        self._stop = threading.Event()
        self._next_run = self._clock() + self._interval_seconds()
        self.worker.submit("cycle", include_missed=include_missed, stop=self._stop)

    def _interval_seconds(self) -> float:
        book = self.snapshot.book if self.snapshot else None
        minutes = book.settings.check_every_minutes if book and book.settings else 5
        return minutes * 60.0

    def _stuck_after(self) -> float:
        """Longest a healthy check can take: per message the longest pause plus about 2 minutes of browser
        timeouts, plus 10 minutes for opening Edge and WhatsApp (and a QR scan queued before it)."""
        book = self.snapshot.book if self.snapshot else None
        s = book.settings if book else None
        batch, gap = (s.batch_size, s.gap_max_seconds) if s else (5, 90)
        return batch * (gap + 120.0) + 600.0

    # -- what to show -----------------------------------------------------------------------------------------
    def status(self) -> tuple[str, str]:
        """(level, text); level is one of: ok, wait, off, error."""
        if self.fatal:
            return "error", self.fatal
        if self.stuck:
            return "error", ("The app seems stuck: a check has not finished for a long time. Close FollowUp Desk "
                             "and open it again. Nothing will be sent twice.")
        if not self.cfg.workbook:
            return "off", "Choose your customer file to begin."
        snap = self.snapshot
        if snap and snap.error:
            return "error", snap.error
        if not self.enabled:
            return "off", "OFF. Nothing will be sent."
        if self.paused:
            return "error", self.paused
        if self.cycle_error:
            return "error", self.cycle_error
        if self.busy:
            return "ok", "ON. Checking and sending now..."
        report = snap.report if snap else None
        if report and (report.blocked or report.aborted):
            return "wait", "ON, but waiting: " + (report.blocked or report.aborted or "")
        paused = next((i.text for i in snap.book.issues if i.where == PAUSED), "") if snap and snap.book else ""
        if paused:
            return "wait", "ON, but waiting: " + paused
        minutes = max(0, int((self._next_run - self._clock()) // 60) + 1)
        last = ""
        if snap and snap.kind == "cycle" and snap.book and snap.book.settings:
            last = f"Last check {snap.at.astimezone(ZoneInfo(snap.book.settings.timezone)):%H:%M}. "
        return "ok", f"ON. {last}Next check in about {minutes} min."
