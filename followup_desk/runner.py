"""One sending cycle: verify, plan, then send a small batch safely.

Order of the safeguards inside `cycle` (each one stops the cycle before anything is sent):
  1. data file valid  2. clock verified  3. inside sending hours  4. WhatsApp connected
  5. daily cap and batch size  6. per message: claim -> send -> record
  7. circuit breaker after consecutive failures
"""
from __future__ import annotations

import logging
import random
from dataclasses import dataclass, field
from datetime import date, datetime
from threading import Event
from typing import Callable
from zoneinfo import ZoneInfo

from .clock import check_clock
from .domain import Due, DueState, MissingValue, evaluate, evaluate_scheduled, mask_phone, render
from .sender import Outcome, SendResult, Sender
from .store import Store
from .workbook import Book

log = logging.getLogger("followup")

MAX_ATTEMPTS = 3   # a message that failed this many times is given up on (and shown to the client)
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
                 rng: random.Random | None = None):
        self.store, self.sender, self.net_time = store, sender, net_time
        self.sleep = sleep
        self.rng = rng or random.Random()

    # -- planning (no side effects except recording the first-run date) ---------------------
    def plan(self, book: Book, now_utc: datetime) -> Plan:
        s = book.settings
        assert s is not None
        local = now_utc.astimezone(ZoneInfo(s.timezone))
        today = local.date()
        start = s.start_date or self.store.baseline(today)
        blocked_rows, failures = self.store.state()
        # The ledger holds one row per (customer, rule id, period). A message counts as already sent
        # when ANY rule of its series was sent, e.g. the adult wording before ITEM TYPE became KID.
        series_of = {r.id: r.ledger_series for r in book.rules}
        blocked = {(c, series_of.get(r, r), p) for c, r, p in blocked_rows}
        plan = Plan(today)
        items = (evaluate(book.customers, book.rules, today, start, s.missed_visible_days)
                 + evaluate_scheduled(book.customers, book.scheduled, local, start, s.missed_visible_days))
        seen: set[tuple[str, str, str]] = set()
        for item in sorted(items, key=lambda d: (d.due_date, d.customer.id, d.rule.id)):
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

    @staticmethod
    def _build(book: Book, item: Due) -> Planned:
        values = {**book.settings.extra, **item.customer.text}  # type: ignore[union-attr]
        try:
            return Planned(item, render(book.messages[item.rule.message], values), None)
        except MissingValue as exc:
            return Planned(item, None, f"'{exc.key}' is empty for this customer")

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
        targets = plan.due + (plan.missed if include_missed else [])
        if not targets:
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
            except Exception as exc:           # unknown outcome: never assume it failed
                log.exception("unexpected error while sending")
                result = SendResult(Outcome.UNCERTAIN, f"Unexpected error: {type(exc).__name__}")
            self.store.finish(row, result.outcome.value, result.detail, now_utc)
            log.info("%s customer=%s rule=%s phone=%s %s", result.outcome.value.upper(), item.customer.id,
                     item.rule.id, mask_phone(item.customer.phone), result.detail)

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
