"""Domain model, rule engine and message templating.

Pure functions only: no file, network, database or clock access. Time is always passed in,
which makes every date scenario reproducible in tests.
"""
from __future__ import annotations

import calendar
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
    BIRTH_MONTH = "birth month"  # one message per year, any day in the month of the date (offset and grace not used)


ADULT_AGE = 18
YEARLY_RULES = (When.YEARLY, When.BIRTH_MONTH)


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
    yearly_people: tuple[str, ...] = ()   # identities for yearly rules (birthdays): the keys of all the spellings and
                                  # numbers this person has. A wish is counted under the first; one sent under any
                                  # of them counts, so correcting a birth date or name never repeats it. Empty = `key`.
    people: tuple[str, ...] = ()  # every identity this customer is known under (typo spellings, earlier numbers), own key
                                  # first: a message sent under any of them is never sent again. Empty = `key`.
    born: date | None = None      # known birth date: the age on the due date decides adult or child, not `kind`
    kind_typed: bool = False      # the shop typed ADULT or KID (CUSTOMER TYPE): that wins over the age
    age_missing: bool = False     # the linked birth-date file cannot be read: adult or child is not known now

    @property
    def key(self) -> str:
        return self.person or self.id

    @property
    def eligible(self) -> bool:
        return self.consent and self.active and bool(self.phone)

    def kind_on(self, day: date) -> Kind | None:
        """Adult or child for a message due on `day`: 18 or over is an adult. None = not known, so neither."""
        if self.kind_typed or self.born is None:
            return None if self.age_missing and not self.kind_typed else self.kind
        age = day.year - self.born.year - ((day.month, day.day) < (self.born.month, self.born.day))
        return Kind.ADULT if age >= ADULT_AGE else Kind.CHILD

    def in_audience(self, audience: "Audience", day: date) -> bool:
        kind = self.kind_on(day)
        return audience is Audience.ALL or (kind is not None and audience.value == kind.value)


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
    due_column: str = ""  # optional: a column holding the follow-up date the shop typed (e.g. 1ST FOLLOW UP).
                          # Used when it holds a believable date; otherwise date_column + offset_days.
                          # The once-only key stays on date_column, so editing it after a send never repeats.

    @property
    def ledger_series(self) -> str:
        return self.series or self.id


@dataclass(frozen=True)
class Scheduled:
    """A one-off message for a fixed date and time (e.g. a shop-closure notice or a promotion).

    It is sent to everyone in `audience`, or only to `customer_ids` when that list is not empty, or only to `latest`.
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
    latest: frozenset[str] | None = None   # 'latest 300': the identities of those customers; None = not used

    def includes(self, c: Customer) -> bool:
        if self.latest is not None:
            return c.key in self.latest
        return not self.customer_ids or c.id in self.customer_ids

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
    def who(self) -> str:
        """The ledger identity this message is counted under."""
        return self.known_as[0]

    @property
    def known_as(self) -> tuple[str, ...]:
        """Every ledger identity under which this message may already have been sent."""
        yearly = self.customer.yearly_people if self.rule.when in YEARLY_RULES else ()
        return tuple(dict.fromkeys(yearly + self.customer.people)) or (self.customer.key,)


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
    if rule.when is When.BIRTH_MONTH:
        base, offset = base.replace(day=1), timedelta(0)
    best: tuple[date, str] | None = None
    for year in (today.year - 1, today.year, today.year + 1):
        if year <= base.year:        # an anniversary is never the original date itself
            continue
        anniversary = safe_date(year, base.month, base.day)
        due = anniversary + offset
        if due <= today and (best is None or due > best[0]):
            best = (due, str(year))
    return best


TYPED_SLACK = timedelta(days=180)  # a typed follow-up date this much later than base + offset_days is a typo


def typed_window(base: date, offset_days: int) -> tuple[date, date]:
    """The believable range for a typed follow-up date. The shop may move one earlier, but not to within a week of the
    base date or a third of the normal wait: a slip such as DOC + 1 would send at once."""
    offset = max(offset_days, 0)
    return base + timedelta(days=min(offset, max(7, offset // 3))), base + timedelta(days=offset) + TYPED_SLACK


def typed_due(rule: Rule, base: date, dates: Mapping[str, date]) -> date | None:
    """The follow-up date the shop typed for this rule, if it is believable (typed_window). None = use base date + offset_days. Yearly rules never use it."""
    if not rule.due_column or rule.when in YEARLY_RULES:
        return None
    typed = dates.get(rule.due_column)
    if typed is None:
        return None
    first, last = typed_window(base, rule.offset_days)
    return typed if first <= typed <= last else None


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
    eligible = [c for c in customers if c.eligible]     # once, not once per rule (Coming up calls this daily x 14)
    for rule in rules:
        for c in eligible:
            base = c.dates.get(rule.date_column)
            if base is None:
                continue
            cycle = cycle_due(rule, base, today)
            if cycle is None:
                continue
            due, key = cycle
            due = typed_due(rule, base, c.dates) or due
            grace = rule.grace_days
            if rule.when is When.BIRTH_MONTH:
                if (due.year, due.month) == (start_date.year, start_date.month):
                    due = max(due, start_date)       # going live mid-month still covers that month
                grace = calendar.monthrange(due.year, due.month)[1] - due.day
            if due < start_date or not c.in_audience(rule.audience, due):
                continue
            state = classify(due, today, grace, missed_visible_days)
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
            if not c.in_audience(item.audience, item.send_on):
                continue
            if not item.includes(c):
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


_TITLES = {"m": "Mr.", "male": "Mr.", "lelaki": "Mr.", "f": "Ms.", "female": "Ms.", "perempuan": "Ms."}
_TITLE_SLOT = re.compile(r"\{title\}[ \t]?", re.IGNORECASE)


def title_for(gender: str) -> str:
    """Mr. / Ms. from a gender cell (M/F, Male/Female, Lelaki/Perempuan); blank when it is empty or unknown."""
    return _TITLES.get(gender.strip().strip(".").lower(), "")


_HONORIFIC = re.compile(r"(mr|mrs|ms|miss|mdm|madam|dr|prof|datuk|dato'?|datin|puan|pn|encik|en|cik|tuan|"
                        r"hj|hjh|haji|hajah|tan sri|tun|ir)\b\.?", re.IGNORECASE)


# First words that are only part of a given name: 'Mr. MOHD' is nobody, so the whole name is used.
_PART_NAMES = {"mohd", "mohamad", "mohamed", "mohammad", "mohammed", "muhamad", "muhammad", "muhammed", "muhd", "md",
               "nur", "nor", "noor", "nurul", "siti", "abdul", "abd", "wan", "nik", "che", "syed", "sharifah"}


def short_name(name: str) -> str:
    """First word of the name for a Mr./Ms. greeting ('TAN AH KOW' -> 'TAN'); the whole name when that word is
    only an initial ('A. RAHMAN') or part of a name ('MOHD FAIZ'), so nobody is greeted 'Mr. A.' or 'Mr. MOHD'."""
    words = name.split()
    first = words[0].rstrip(",;") if words else ""
    return first if len(first.rstrip(".")) > 1 and first.rstrip(".").lower() not in _PART_NAMES else name


def titled_name(name: str, title: str) -> str:
    """'Ms. AMY' for a known title; the full name unchanged when there is no title or it already starts with one."""
    return name if not title or _HONORIFIC.match(name.strip()) else f"{title} {short_name(name)}"


def render(text: str, values: Mapping[str, str], auto_title: bool = False) -> str:
    """Substitute {placeholders}. Deliberately not str.format: cell text is untrusted input.
    {title} is the one optional placeholder: with no known gender, or a name that already starts with a title,
    it is dropped with the space after it and {name} stays the full name.
    With a title, {name} is the first word only: 'Ms. AMY' (text with {title}) or, when auto_title is on and the
    text does not place {title} itself, {name} becomes 'Mr. NAME' / 'Ms. NAME' without editing the messages."""
    title, name = values.get("title", ""), values.get("name", "")
    if not title or _HONORIFIC.match(name.strip()):
        text = _TITLE_SLOT.sub("", text)
    elif _TITLE_SLOT.search(text):
        values = {**values, "name": short_name(name)}
    elif auto_title and name:
        values = {**values, "name": titled_name(name, title)}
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
