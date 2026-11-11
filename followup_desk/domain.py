"""Domain model, rule engine and message templating.

Pure functions only: no file, network, database or clock access. Time is always passed in,
which makes every date scenario reproducible in tests.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from enum import Enum
from typing import Iterable, Mapping, Sequence


class Kind(str, Enum):
    ADULT = "adult"
    CHILD = "child"


class Audience(str, Enum):
    ADULT = "adult"
    CHILD = "child"
    ALL = "all"


class When(str, Enum):
    ONCE = "once"              # one message per customer, ever (e.g. first-visit follow-up)
    EVERY_TIME = "every time"  # one message per distinct date value (e.g. after each check-up)
    YEARLY = "yearly"          # one message per year on the anniversary (e.g. birthday)


class DueState(str, Enum):
    DUE = "due"        # inside the grace window: sent automatically
    MISSED = "missed"  # window passed unsent: shown to the client, sent only on request


@dataclass(frozen=True, eq=False)
class Customer:
    id: str
    name: str
    kind: Kind
    guardian: str
    phone: str                    # normalised digits; for children, the guardian's number
    consent: bool
    active: bool
    text: Mapping[str, str]       # every column as display text, usable as {placeholders}
    dates: Mapping[str, date]     # only the date columns that rules refer to
    person: str = ""              # identity for the once-only ledger; blank = use `id`.
                                  # The shop's own log has one row per collection, so several rows
                                  # can be the same person: they share this key and are messaged once.

    @property
    def key(self) -> str:
        return self.person or self.id

    @property
    def eligible(self) -> bool:
        return self.consent and self.active and bool(self.phone)


@dataclass(frozen=True)
class Rule:
    id: str            # stable identity: sent history is keyed on this, never on the name
    name: str
    audience: Audience
    when: When
    date_column: str
    offset_days: int   # negative = days before the date
    grace_days: int    # how late a message may still be sent automatically
    message: str       # key of the message template
    series: str = ""   # rules sharing a series are ONE message in different wordings (e.g. adult / child):
                       # a customer receives at most one of them per period, even if their type is
                       # corrected after one went out. Blank = the rule is its own series.

    @property
    def ledger_series(self) -> str:
        return self.series or self.id


@dataclass(frozen=True)
class Scheduled:
    """A one-off message for a fixed date and time (e.g. a shop-closure notice or a promotion).

    It is sent to everyone in `audience`, or only to `customer_ids` when that list is not empty.
    It shares the ledger of the date-based rules: each customer receives it at most once.
    """
    id: str
    name: str
    audience: Audience
    send_on: date
    send_at: time
    grace_days: int
    message: str
    customer_ids: frozenset[str]   # empty = everyone in the audience

    @property
    def rule(self) -> Rule:
        """The rule-shaped identity used by the ledger. The prefix keeps it apart from Rules ids."""
        return Rule("sched_" + self.id, self.name, self.audience, When.ONCE, "", 0,
                    self.grace_days, self.message)


@dataclass(frozen=True, eq=False)
class Due:
    customer: Customer
    rule: Rule
    due_date: date
    period_key: str
    state: DueState

    @property
    def ident(self) -> tuple[str, str, str]:
        """The once-only key: one message per (customer, rule series, period)."""
        return (self.customer.key, self.rule.ledger_series, self.period_key)


# ----------------------------------------------------------------------------- rule engine

def safe_date(year: int, month: int, day: int) -> date:
    try:
        return date(year, month, day)
    except ValueError:  # 29 Feb in a non-leap year
        return date(year, month, 28)


def cycle_due(rule: Rule, base: date, today: date) -> tuple[date, str] | None:
    """Return (due date, period key) of the cycle that is current for `today`, or None."""
    offset = timedelta(days=rule.offset_days)
    if rule.when is When.ONCE:
        return base + offset, "once"
    if rule.when is When.EVERY_TIME:
        return base + offset, base.isoformat()
    best: tuple[date, str] | None = None
    for year in (today.year - 1, today.year, today.year + 1):
        if year <= base.year:        # an anniversary is never the original date itself
            continue
        anniversary = safe_date(year, base.month, base.day)
        due = anniversary + offset
        if due <= today and (best is None or due > best[0]):
            best = (due, str(year))
    return best


def classify(due: date, today: date, grace_days: int, missed_visible_days: int) -> DueState | None:
    age = (today - due).days
    if age < 0:
        return None
    if age <= grace_days:
        return DueState.DUE
    if age <= grace_days + missed_visible_days:
        return DueState.MISSED
    return None  # too old to matter: silently dropped


def evaluate(customers: Iterable[Customer], rules: Sequence[Rule], today: date,
             start_date: date, missed_visible_days: int) -> list[Due]:
    """Everything due or missed on `today`, before the sent-history filter is applied.

    Nothing due before `start_date` is ever returned, so installing the software on a
    shop with years of history cannot trigger a flood of old messages.
    """
    out: list[Due] = []
    for rule in rules:
        for c in customers:
            if not c.eligible:
                continue
            if rule.audience is not Audience.ALL and rule.audience.value != c.kind.value:
                continue
            base = c.dates.get(rule.date_column)
            if base is None:
                continue
            cycle = cycle_due(rule, base, today)
            if cycle is None:
                continue
            due, key = cycle
            if due < start_date:
                continue
            state = classify(due, today, rule.grace_days, missed_visible_days)
            if state is not None:
                out.append(Due(c, rule, due, key, state))
    return out


def evaluate_scheduled(customers: Iterable[Customer], scheduled: Sequence[Scheduled], now_local: datetime,
                       start_date: date, missed_visible_days: int) -> list[Due]:
    """Scheduled messages that are due or missed at `now_local` (the shop's local time).

    Nothing is due before its date and time. Later, the same grace / missed rules apply as for
    the date-based rules, and the sent-history filter in the runner guarantees once-only sending.
    """
    today = now_local.date()
    out: list[Due] = []
    for item in scheduled:
        if item.send_on < start_date:
            continue
        if item.send_on == today and now_local.time() < item.send_at:
            continue                                   # today, but not yet the chosen time
        state = classify(item.send_on, today, item.grace_days, missed_visible_days)
        if state is None:
            continue
        rule = item.rule
        for c in customers:
            if not c.eligible:
                continue
            if item.audience is not Audience.ALL and item.audience.value != c.kind.value:
                continue
            if item.customer_ids and c.id not in item.customer_ids:
                continue
            out.append(Due(c, rule, item.send_on, "once", state))
    return out


# ----------------------------------------------------------------------------- templates

class MissingValue(Exception):
    """A placeholder has no value for this customer; the message must not be sent half-empty."""

    def __init__(self, key: str):
        super().__init__(key)
        self.key = key


_TOKEN = re.compile(r"\{([^{}]*)\}")
_IDENT = re.compile(r"^[A-Za-z0-9_]+$")


def template_problems(text: str, allowed: set[str]) -> list[str]:
    """Validate a message template. Run at load time so typos never reach a customer."""
    if not text.strip():
        return ["the message is empty"]
    problems: list[str] = []
    for token in _TOKEN.findall(text):
        if not _IDENT.match(token):
            problems.append(f"'{{{token}}}' is not a valid placeholder")
        elif token.lower() not in allowed:
            problems.append(f"unknown placeholder '{{{token}}}'")
    leftover = _TOKEN.sub("", text)
    if "{" in leftover or "}" in leftover:
        problems.append("unmatched curly bracket")
    return problems


def render(text: str, values: Mapping[str, str]) -> str:
    """Substitute {placeholders}. Deliberately not str.format: cell text is untrusted input."""
    def sub(match: re.Match[str]) -> str:
        key = match.group(1).lower()
        value = values.get(key, "")
        if not value:
            raise MissingValue(key)
        return value

    return _TOKEN.sub(sub, text)


def mask_phone(phone: str) -> str:
    """60123456789 -> 6012****789 (for logs: never write full numbers)."""
    if len(phone) <= 7:
        return "*" * len(phone)
    return phone[:4] + "*" * (len(phone) - 7) + phone[-3:]
