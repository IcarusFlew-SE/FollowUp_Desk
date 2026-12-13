"""One sending cycle: verify, plan, then send a small batch safely.

Order of the safeguards inside `cycle` (each one stops the cycle before anything is sent):
  1. data file valid  2. clock verified  3. inside sending hours  4. WhatsApp connected
  5. daily cap and batch size  6. per message: claim -> send -> record
  7. circuit breaker after consecutive failures
"""
from __future__ import annotations

import logging
import random
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from threading import Event
from typing import Callable
from zoneinfo import ZoneInfo

from .clock import check_clock
from .domain import Due, DueState, MissingValue, evaluate, evaluate_scheduled, mask_phone, render
from .sender import Outcome, SendResult, Sender
from .store import Store
from .workbook import Book, normalize_phone

log = logging.getLogger("followup")

_OUTCOME_WORDS = {Outcome.SENT: "Sent", Outcome.FAILED: "NOT sent",
                  Outcome.UNCERTAIN: "CHECK THE CHAT, not sure it was sent"}
MAX_ATTEMPTS = 3  # a message that failed this many times is given up on (and shown to the client)
BREAKER = 3        # consecutive failures that stop a cycle


@dataclass(frozen=True, eq=False)
class Planned:
    due: Due
    text: str | None
    problem: str | None


@dataclass
class Plan:
    today: date
    due: list[Planned] = field(default_factory=list)       # will be sent automatically
    missed: list[Planned] = field(default_factory=list)    # window passed; client decides
    problems: list[Planned] = field(default_factory=list)  # cannot be built (e.g. empty field)
    gave_up: list[Due] = field(default_factory=list)       # failed MAX_ATTEMPTS times


@dataclass
class CycleReport:
    at: datetime
    blocked: str | None = None   # nothing was attempted, and why
    aborted: str | None = None   # stopped part-way, and why
    sent: int = 0
    failed: int = 0
    uncertain: int = 0
    waiting: int = 0             # due, but left for a later cycle (cap / batch size)

    def summary(self) -> str:
        if self.blocked:
            return self.blocked
        parts = [f"{self.sent} sent"]
        if self.failed:
            parts.append(f"{self.failed} failed")
        if self.uncertain:
            parts.append(f"{self.uncertain} need checking")
        if self.waiting:
            parts.append(f"{self.waiting} waiting for the next check")
        text = ", ".join(parts)
        return f"{text}. {self.aborted}" if self.aborted else text


def is_no(value: str) -> bool:
    return str(value).strip().lower() in ("no", "n", "false", "off", "0")


def shop_phone(book: Book) -> str | None:
    """The shop's own WhatsApp number (setting shop_phone) for test messages and the daily summary; None = off."""
    s = book.settings
    return normalize_phone(s.extra.get("shop_phone", ""), s.country_code) if s else None


def summary_text(day: date, counts: Counter, missed: int, problems: int) -> str:
    """Counts only: no customer names or numbers ever leave in a summary."""
    lines = [f"FollowUp Desk, {day:%a %d %b %Y}:",
             f"{counts['sent']} sent, {counts['failed']} not sent (retried later), "
             f"{counts['uncertain']} to check in the Activity tab."]
    if missed:
        lines.append(f"{missed} missed: see the Missed tab.")
    if problems:
        lines.append(f"{problems} customer row(s) need fixing: see the Data check tab.")
    lines.append("No summary one evening means the app or the PC was not running: open FollowUp Desk on the shop PC.")
    return "\n".join(lines)


def _wait(seconds: float, stop: Event | None) -> bool:
    """Sleep that wakes immediately when the client turns the app OFF. True = stop requested."""
    if stop is None:
        import time
        time.sleep(seconds)
        return False
    return stop.wait(seconds)


class Runner:
    def __init__(self, store: Store, sender: Sender, net_time: Callable[[], datetime | None],
                 sleep: Callable[[float, Event | None], bool] = _wait,
                 rng: random.Random | None = None, first_day_approval: bool = False):
        self.store, self.sender, self.net_time = store, sender, net_time
        self.first_day_approval = first_day_approval     # the real app: True; tests and the demo: False
        self.sleep = sleep
        self.rng = rng or random.Random()

    # -- planning (no side effects except recording the first-run date) ---------------------
    def plan(self, book: Book, now_utc: datetime) -> Plan:
        s = book.settings
        assert s is not None
        local = now_utc.astimezone(ZoneInfo(s.timezone))
        today = local.date()
        start = s.start_date or self.store.baseline(today)
        blocked, failures = self._blocked(book)
        plan = Plan(today)
        items = (evaluate(book.customers, book.rules, today, start, s.missed_visible_days)
                 + evaluate_scheduled(book.customers, book.scheduled, local, start, s.missed_visible_days))
        seen: set[tuple[str, str, str]] = set()
        # follow-ups first: a big scheduled broadcast must never push a follow-up into Missed
        for item in sorted(items, key=lambda d: (d.rule.id.startswith("sched_"), d.due_date, d.customer.id, d.rule.id)):
            ledger = self.store.ledger_id(item.customer.key)
            key = (ledger, item.rule.ledger_series, item.period_key)
            if key in blocked or key in seen:
                continue                       # already sent / in flight / needs checking, or the
            seen.add(key)                      # same person on another row (e.g. repeated order rows)
            if failures[(ledger, item.rule.id, item.period_key)] >= MAX_ATTEMPTS:
                plan.gave_up.append(item)
                continue
            planned = self._build(book, item)
            if planned.problem:
                plan.problems.append(planned)
            elif item.state is DueState.DUE:
                plan.due.append(planned)
            else:
                plan.missed.append(planned)
        return plan

    def _blocked(self, book: Book) -> tuple[set[tuple[str, str, str]], Counter]:
        """Ledger keys that count as already sent, in flight or needing a check, and the failure counts.
        The ledger holds one row per (customer, rule id, period). A message counts as already sent when ANY rule
        of its series was sent (even a switched-off one), e.g. the adult wording before ITEM TYPE became KID."""
        blocked_rows, failures = self.store.state()
        series_of = {**book.series, **{r.id: r.ledger_series for r in book.rules}}
        return {(c, series_of.get(r, r), p) for c, r, p in blocked_rows}, failures

    def upcoming(self, book: Book, now_utc: datetime, days: int = 14) -> list[tuple[date, Planned]]:
        """What becomes due on each of the next `days` days (read-only; nothing already sent is listed)."""
        s = book.settings
        assert s is not None
        zone = ZoneInfo(s.timezone)
        today = now_utc.astimezone(zone).date()
        start = s.start_date or self.store.baseline(today)
        blocked, _ = self._blocked(book)
        out: list[tuple[date, Planned]] = []
        seen: set[tuple[str, str, str]] = set()
        for n in range(1, days + 1):
            day = today + timedelta(days=n)
            items = [d for d in evaluate(book.customers, book.rules, day, start, 0) if d.due_date == day]
            items += [d for d in evaluate_scheduled(book.customers, book.scheduled,
                                                    datetime.combine(day, time(23, 59), zone), start, 0)
                      if d.due_date == day]
            for item in sorted(items, key=lambda d: (d.rule.id.startswith("sched_"), d.customer.id, d.rule.id)):
                key = (self.store.ledger_id(item.customer.key), item.rule.ledger_series, item.period_key)
                if key in blocked or key in seen:
                    continue
                seen.add(key)
                planned = self._build(book, item)
                if not planned.problem:
                    out.append((day, planned))
        return out

    @staticmethod
    def _build(book: Book, item: Due) -> Planned:
        values = {**book.settings.extra, **item.customer.text}  # type: ignore[union-attr]
        try:
            titled = not is_no(values.get("title_names", "yes"))
            return Planned(item, render(book.messages[item.rule.message], values, titled), None)
        except MissingValue as exc:
            return Planned(item, None, f"'{exc.key}' is empty for this customer")

    # -- first-day approval (N1) and the shop's own number (N2, N4) ---------------------------
    def approval_needed(self, book: Book, now_utc: datetime) -> bool:
        """Until the first message has really been sent, each day's sending waits for a click on 'Approve'."""
        s = book.settings
        if not self.first_day_approval or s is None or is_no(s.extra.get("approve_first_day", "yes")):
            return False
        day = now_utc.astimezone(ZoneInfo(s.timezone)).date().isoformat()
        return not self.store.has_sent() and self.store.meta("approved_day") != day

    def approve(self, book: Book, now_utc: datetime) -> None:
        s = book.settings
        assert s is not None
        self.store.set_meta("approved_day", now_utc.astimezone(ZoneInfo(s.timezone)).date().isoformat())

    def send_summary(self, book: Book, now_utc: datetime) -> bool:
        """Once a day, in the last hour of sending hours, a count-only summary to the shop's own number.
        A missing summary one evening is the alarm that the app or the PC was not running (R1).
        The text is also kept (meta summary_text) for the window, with or without a shop_phone."""
        s = book.settings
        if s is None:
            return False
        local = now_utc.astimezone(ZoneInfo(s.timezone))
        day = local.date().isoformat()
        hour_before = (datetime.combine(local.date(), s.send_end) - timedelta(hours=1)).time()
        if not (max(s.send_start, hour_before) <= local.time() < s.send_end) or self.store.meta("summary_day") == day:
            return False
        if not check_clock(now_utc, self.net_time()).ok:
            return False
        plan = self.plan(book, now_utc)
        problems = sum(i.level == "error" for i in book.issues) + len(plan.problems)
        text = summary_text(local.date(), self.store.day_counts(day), len(plan.missed), problems)
        self.store.set_meta("summary_text", text)
        phone = shop_phone(book)
        if phone is None or self.sender.ready():
            return False
        self.store.set_meta("summary_day", day)          # before sending: a summary is never sent twice
        result = self.sender.send(phone, text)
        log.info("Daily summary to the shop's own number (%s): %s.", mask_phone(phone), result.outcome.value)
        if result.outcome is Outcome.FAILED and self.store.meta("summary_retry") != day:
            self.store.set_meta("summary_retry", day)    # definitely not sent: one more try at the next check
            self.store.set_meta("summary_day", "")
        return result.outcome is Outcome.SENT

    # -- one cycle ----------------------------------------------------------------------------
    def cycle(self, book: Book, now_utc: datetime, include_missed: bool = False,
              stop: Event | None = None) -> CycleReport:
        report = CycleReport(now_utc)
        if not book.ok or book.settings is None:
            report.blocked = "Fix the data file first: " + (book.fatal[0] if book.fatal else "unknown problem")
            return report
        s = book.settings

        clock = check_clock(now_utc, self.net_time())
        if not clock.ok:
            report.blocked = clock.reason
            return report

        local = now_utc.astimezone(ZoneInfo(s.timezone))
        if not (s.send_start <= local.time() < s.send_end):
            report.blocked = (f"Outside sending hours ({s.send_start:%H:%M} to {s.send_end:%H:%M}). "
                              "Waiting until they start.")
            return report

        plan = self.plan(book, now_utc)
        # "Send these now..." (include_missed): the missed messages the client asked for go first; due ones
        # would otherwise fill the batch and the click would send none of what it offered.
        targets = (plan.missed + plan.due) if include_missed else plan.due
        if not targets:
            return report

        if self.approval_needed(book, now_utc):
            report.blocked = (f"First day: check the {len(targets)} message(s) on the Due now tab, then click "
                              "'Approve today's messages'.")
            return report

        problem = self.sender.ready()
        if problem:
            report.blocked = problem
            return report

        day = local.date().isoformat()
        room = max(0, s.max_per_day - self.store.count_claims(day))
        batch = targets[: min(room, s.batch_size)]
        report.waiting = len(targets) - len(batch)
        if room == 0:
            report.blocked = f"Daily limit of {s.max_per_day} messages reached. The rest will go out tomorrow."
            return report

        consecutive = 0
        for index, planned in enumerate(batch):
            if stop is not None and stop.is_set():
                report.aborted = "Stopped because the app was turned off."
                report.waiting += len(batch) - index
                break
            if index and self.sleep(self.rng.uniform(s.gap_min_seconds, s.gap_max_seconds), stop):
                report.aborted = "Stopped because the app was turned off."
                report.waiting += len(batch) - index
                break

            item = planned.due
            row = self.store.claim(self.store.ledger_id(item.customer.key), item.rule.id, item.period_key,
                                   item.due_date, day, now_utc)
            if row is None:
                continue                       # lost a race: someone already claimed it
            try:
                result = self.sender.send(item.customer.phone, planned.text or "")
            except Exception:                  # unknown outcome: never assume it failed
                log.exception("Something unexpected happened while sending a message")
                result = SendResult(Outcome.UNCERTAIN, "Something unexpected happened while sending. Check the chat.")
            self.store.finish(row, result.outcome.value, result.detail, now_utc)
            log.info("%s: '%s' to customer %s (%s).%s", _OUTCOME_WORDS[result.outcome], item.rule.name,
                     item.customer.id, mask_phone(item.customer.phone),
                     f" {result.detail}" if result.outcome is not Outcome.SENT and result.detail else "")

            if result.outcome is Outcome.SENT:
                report.sent += 1
                consecutive = 0
            else:
                if result.outcome is Outcome.FAILED:
                    report.failed += 1
                else:
                    report.uncertain += 1
                consecutive += 1
                if consecutive >= BREAKER:
                    report.aborted = (f"Stopped after {BREAKER} problems in a row. "
                                      "Check WhatsApp, then turn the app OFF and ON again.")
                    report.waiting += len(batch) - index - 1
                    break
        return report
