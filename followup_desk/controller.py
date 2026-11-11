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
from .runner import CycleReport, Plan, Runner
from .sender import Sender
from .store import Store
from .workbook import Book, load_book

log = logging.getLogger("followup")
RETENTION_DAYS = 730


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


class Worker(threading.Thread):
    def __init__(self, db_path: Path, workbook_path: str, sender_factory: Callable[[], Sender],
                 net_time: Callable[[], datetime | None], events: "queue.Queue",
                 now_fn: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        super().__init__(daemon=True, name="followup-worker")
        self.db_path, self.workbook_path = db_path, workbook_path
        self.sender_factory, self.net_time, self.events, self.now_fn = sender_factory, net_time, events, now_fn
        self._commands: queue.Queue = queue.Queue()
        self.store: Store | None = None
        self.sender: Sender | None = None
        self.runner: Runner | None = None

    def submit(self, name: str, **kwargs) -> None:
        self._commands.put((name, kwargs))

    def run(self) -> None:
        try:
            self.store = Store(self.db_path)
            now = self.now_fn()
            interrupted = self.store.recover_pending(now)
            self.store.prune(RETENTION_DAYS, now)
            self.sender = self.sender_factory()
            self.runner = Runner(self.store, self.sender, self.net_time)
            if interrupted:
                self.events.put(("notice", f"{interrupted} message(s) were interrupted last time. "
                                           "Check them in the Activity tab."))
        except Exception as exc:
            log.exception("worker failed to start")
            self.events.put(("fatal", f"The app could not start: {exc}"))
            return
        while True:
            name, kwargs = self._commands.get()
            if name == "quit":
                break
            try:
                getattr(self, "_do_" + name)(**kwargs)
            except Exception as exc:  # a bug or an odd file must never kill the worker
                log.exception("command %s failed", name)
                self.events.put(("error", f"Something went wrong ({name}): {exc}"))
            finally:
                if name == "cycle":
                    self.events.put(("cycle_done", None))
        self._shutdown()

    def _shutdown(self) -> None:
        for closer in (lambda: self.sender and self.sender.close(), lambda: self.store and self.store.close()):
            try:
                closer()
            except Exception:
                log.exception("error during shutdown")

    # -- commands ---------------------------------------------------------------------------------
    def _do_refresh(self) -> None:
        self._publish("refresh", load_book(self.workbook_path))

    def _do_cycle(self, include_missed: bool, stop: threading.Event) -> None:
        book = load_book(self.workbook_path)
        report = self.runner.cycle(book, self.now_fn(), include_missed, stop)  # type: ignore[union-attr]
        if report.blocked or report.aborted:
            log.info("cycle: %s", report.summary())
        self._publish("cycle", book, report)

    def _do_warmup(self) -> None:
        """Open WhatsApp Web ahead of time so nobody has to click 'Connect WhatsApp'. A QR code
        that needs scanning is then noticed now, not when a message is already due."""
        problem = self.sender.ready()  # type: ignore[union-attr]
        if problem:
            self.events.put(("notice", problem))

    def _do_connect(self) -> None:
        connect = getattr(self.sender, "connect", None)
        if connect is None:
            self.events.put(("notice", "Demo mode: there is no WhatsApp to connect."))
            return
        self.events.put(("notice", "Opening WhatsApp Web. Scan the QR code with the shop phone."))
        ok = connect()
        self.events.put(("notice", "WhatsApp is connected." if ok else
                         "WhatsApp did not connect in time. Click 'Connect WhatsApp' to try again."))

    def _do_resolve(self, row_id: int, was_sent: bool) -> None:
        self.store.resolve(row_id, was_sent, self.now_fn())  # type: ignore[union-attr]
        self._do_refresh()

    def _publish(self, kind: str, book: Book, report: CycleReport | None = None) -> None:
        now = self.now_fn()
        plan, claimed, error = None, 0, None
        if book.ok and book.settings is not None:
            plan = self.runner.plan(book, now)  # type: ignore[union-attr]
            day = now.astimezone(ZoneInfo(book.settings.timezone)).date().isoformat()
            claimed = self.store.count_claims(day)  # type: ignore[union-attr]
        else:
            error = book.fatal[0] if book.fatal else "The data file could not be read."
        names = {self.store.ledger_id(c.key): c.name for c in book.customers}  # type: ignore[union-attr]
        rules = {r.id: r.name for r in book.rules}
        rules.update({s.rule.id: s.name for s in book.scheduled})
        recent = [dict(row, name=names.get(row["customer_id"], row["customer_id"]),
                       rule=rules.get(row["rule_id"], row["rule_id"]))
                  for row in self.store.recent(300)]  # type: ignore[union-attr]
        self.events.put(("snapshot", Snapshot(kind, now, book, plan, recent, claimed, report, error)))


class Controller:
    def __init__(self, cfg: AppConfig, worker: Worker, events: "queue.Queue",
                 clock: Callable[[], float] = time.monotonic):
        self.cfg, self.worker, self.events, self._clock = cfg, worker, events, clock
        self.enabled = cfg.enabled and bool(cfg.workbook)
        self.busy = False
        self.fatal: str | None = None
        self.snapshot: Snapshot | None = None
        self.notices: list[str] = []
        self._stop: threading.Event | None = None
        self._next_run = 0.0

    # -- lifecycle ----------------------------------------------------------------------------------
    def start(self) -> None:
        self.worker.start()
        if self.cfg.workbook:
            self.worker.submit("refresh")
        if self.enabled:
            self.worker.submit("warmup")

    def shutdown(self) -> None:
        if self._stop:
            self._stop.set()
        self.worker.submit("quit")
        self.worker.join(timeout=15)

    # -- user actions ---------------------------------------------------------------------------------
    def set_workbook(self, path: str) -> None:
        self.cfg.workbook = path
        self.cfg.save()
        self.worker.workbook_path = path
        self.refresh()

    def refresh(self) -> None:
        if self.cfg.workbook:
            self.worker.submit("refresh")

    def toggle(self) -> bool:
        if not self.cfg.workbook:
            return False
        self.enabled = not self.enabled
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
            elif kind == "cycle_done":
                self.busy = False
            elif kind == "fatal":
                self.fatal = payload
            elif kind in ("notice", "error"):
                self.notices.append(payload)
                del self.notices[:-20]
        if self.enabled and not self.busy and not self.fatal and self._clock() >= self._next_run:
            self._request_cycle()
            changed = True
        return changed

    def _request_cycle(self, include_missed: bool = False) -> None:
        self.busy = True
        self._stop = threading.Event()
        self._next_run = self._clock() + self._interval_seconds()
        self.worker.submit("cycle", include_missed=include_missed, stop=self._stop)

    def _interval_seconds(self) -> float:
        book = self.snapshot.book if self.snapshot else None
        minutes = book.settings.check_every_minutes if book and book.settings else 5
        return minutes * 60.0

    # -- what to show -----------------------------------------------------------------------------------------
    def status(self) -> tuple[str, str]:
        """(level, text); level is one of: ok, wait, off, error."""
        if self.fatal:
            return "error", self.fatal
        if not self.cfg.workbook:
            return "off", "Choose your customer file to begin."
        snap = self.snapshot
        if snap and snap.error:
            return "error", snap.error
        if not self.enabled:
            return "off", "OFF. Nothing will be sent."
        if self.busy:
            return "ok", "ON. Checking and sending now..."
        report = snap.report if snap else None
        if report and (report.blocked or report.aborted):
            return "wait", "ON, but waiting: " + (report.blocked or report.aborted or "")
        minutes = max(0, int((self._next_run - self._clock()) // 60) + 1)
        return "ok", f"ON. Next check in about {minutes} min."
