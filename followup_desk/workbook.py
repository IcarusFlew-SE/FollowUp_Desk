"""Excel workbook loader and validator.

The workbook is the client's only interface, so it is treated as untrusted input: every cell is
validated, bad rows are excluded and reported (never guessed at), and the file is read from a
temporary copy so an open Excel window can never block or be corrupted by the app.
"""
from __future__ import annotations

import hashlib
import re
import shutil
import tempfile
from dataclasses import dataclass, replace
from datetime import date, datetime, time
from pathlib import Path
from typing import Any, Mapping
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from openpyxl import load_workbook

from .domain import Audience, Customer, Kind, Rule, Scheduled, When, mask_phone, template_problems

REQUIRED_SCHEDULED_COLUMNS = ("id", "name", "enabled", "send_date", "audience", "message")
REQUIRED_CUSTOMER_COLUMNS = ("customer_id", "name", "type", "guardian_name", "phone", "consent", "status")
REQUIRED_RULE_COLUMNS = ("id", "name", "enabled", "audience", "when", "date_column",
                         "offset_days", "grace_days", "message")

DEFAULT_SETTINGS = {
    "timezone": "Asia/Kuala_Lumpur",
    "send_start": "10:00",
    "send_end": "18:00",
    "max_per_day": "30",
    "batch_size": "5",
    "gap_min_seconds": "30",
    "gap_max_seconds": "90",
    "country_code": "60",
    "check_every_minutes": "5",
    "missed_visible_days": "30",
}
DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d %b %Y", "%d %B %Y")


@dataclass(frozen=True)
class Issue:
    level: str   # "error" | "warning" | "info"
    where: str
    text: str


@dataclass(frozen=True)
class Settings:
    shop_name: str
    timezone: str
    send_start: time
    send_end: time
    max_per_day: int
    batch_size: int
    gap_min_seconds: int
    gap_max_seconds: int
    country_code: str
    check_every_minutes: int
    missed_visible_days: int
    start_date: date | None
    extra: Mapping[str, str]   # every Settings row, normalised key -> text (for {placeholders})


@dataclass(frozen=True)
class Book:
    settings: Settings | None
    customers: tuple[Customer, ...]
    rules: tuple[Rule, ...]
    messages: Mapping[str, str]
    issues: tuple[Issue, ...]
    fatal: tuple[str, ...]
    scheduled: tuple[Scheduled, ...] = ()   # optional "Scheduled" sheet: one-off messages at a set date/time
    settings_file: str | None = None        # where Messages/Rules/Settings were read from, if not the data file

    @property
    def ok(self) -> bool:
        return not self.fatal and self.settings is not None

    @staticmethod
    def failed(*reasons: str) -> "Book":
        return Book(None, (), (), {}, (), tuple(reasons))


# ----------------------------------------------------------------------------- cell helpers

def norm_key(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(value).strip().lower()).strip("_")


def cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%d %b %Y") if value.time() == time(0) else value.strftime("%d %b %Y %H:%M")
    if isinstance(value, date):
        return value.strftime("%d %b %Y")
    if isinstance(value, time):
        return value.strftime("%H:%M")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def parse_date(value: Any) -> date | None:
    """None for a blank cell; ValueError for a cell that is not a plausible date."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    result: date | None = None
    if isinstance(value, datetime):
        result = value.date()
    elif isinstance(value, date):
        result = value
    elif isinstance(value, str):
        for fmt in DATE_FORMATS:
            try:
                result = datetime.strptime(value.strip(), fmt).date()
                break
            except ValueError:
                continue
    if result is None or not (1900 <= result.year <= 2100):
        raise ValueError(f"not a valid date: {value!r}")
    return result


def parse_clock(value: Any) -> time:
    if isinstance(value, datetime):
        return value.time().replace(second=0, microsecond=0)
    if isinstance(value, time):
        return value.replace(second=0, microsecond=0)
    if isinstance(value, float) and 0 <= value < 1:        # Excel time stored as a fraction of a day
        minutes = round(value * 24 * 60)
        if minutes < 24 * 60:
            return time(minutes // 60, minutes % 60)
    match =re.fullmatch(r"(\d{1,2}):(\d{2})", str(value).strip())
    if not match or int(match.group(1)) > 23 or int(match.group(2)) > 59:
        raise ValueError(f"not a valid time (use HH:MM): {value!r}")
    return time(int(match.group(1)), int(match.group(2)))


def parse_yes_no(value: Any) -> bool | None:
    text = cell_text(value).lower()
    if text in ("yes", "y", "true", "1"):
        return True
    if text in ("no", "n", "false", "0"):
        return False
    return None


def normalize_phone(raw: Any, country_code: str) -> str | None:
    """Digits-only international format, or None if it cannot be a real number.

    Accepts what staff really type: notes such as '012-3720008 (M)' or '(MUM)', and several numbers
    in one cell ('012-1111111 / 016-2222222': the first is used). A number written with '+' is already
    international and is never given the local country code (+65 9387 0011 stays Singaporean).
    """
    text = re.sub(r"\([^)]*\)", " ", cell_text(raw))           # drop notes in brackets
    parts = [p for p in re.split(r"[/,;]", text) if re.search(r"\d", p)]
    if not parts:
        return None
    first = parts[0].strip()
    digits = re.sub(r"\D", "", first)
    if first.startswith("+"):
        return digits if 10 <= len(digits) <= 15 else None
    if digits.startswith("00"):
        digits = digits[2:]
    elif digits.startswith("0"):
        digits = country_code + digits[1:]
    elif not digits.startswith(country_code) and len(digits) <= 10:
        digits = country_code + digits  # Excel dropped the leading zero
    return digits if 10 <= len(digits) <= 15 else None


def phone_country_guessed(raw: Any, country_code: str) -> bool:
    """True when `normalize_phone` had to ADD the country code to a number typed with neither a
    leading 0 nor '+' (e.g. Excel dropped the zero). That is a guess: '6593870011' (a Singapore
    number typed without '+') becomes 60 65..., a stranger. Callers report it so staff can check."""
    text = re.sub(r"\([^)]*\)", " ", cell_text(raw))
    parts = [p for p in re.split(r"[/,;]", text) if re.search(r"\d", p)]
    if not parts or parts[0].strip().startswith("+"):
        return False
    digits = re.sub(r"\D", "", parts[0])
    return not digits.startswith("0") and not digits.startswith(country_code) and len(digits) <= 10


def table(rows: list[list[Any]]) -> tuple[list[str], list[tuple[int, dict[str, Any]]]]:
    """(headers, [(excel_row_number, {header: value})]) with blank rows removed."""
    if not rows:
        return [], []
    headers = [norm_key(c) if c is not None else "" for c in rows[0]]
    records: list[tuple[int, dict[str, Any]]] = []
    for number, row in enumerate(rows[1:], start=2):
        rec = {h: v for h, v in zip(headers, row) if h}
        if any(cell_text(v) for v in rec.values()):
            records.append((number, rec))
    return [h for h in headers if h], records


# ----------------------------------------------------------------------------- loading

def _read_sheets(path: Path) -> dict[str, list[list[Any]]]:
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "data.xlsx"
        shutil.copyfile(path, copy)
        wb = load_workbook(copy, read_only=True, data_only=True)
        try:
            return {norm_key(ws.title): [list(r) for r in ws.iter_rows(values_only=True)]
                    for ws in wb.worksheets}
        finally:
            wb.close()


def _open(path: Path, label: str) -> tuple[dict[str, list[list[Any]]] | None, Book | None]:
    try:
        return _read_sheets(path), None
    except FileNotFoundError:
        return None, Book.failed(f"The {label} was not found: {path}")
    except PermissionError:
        return None, Book.failed(f"The {label} cannot be read right now. Close it in Excel and try again.")
    except Exception as exc:  # corrupt or half-saved file
        return None, Book.failed(f"The {label} could not be opened ({type(exc).__name__}). "
                                 "Is it a valid .xlsx file?")


def load_book(path: Path | str, today: date | None = None) -> Book:
    """Load either layout:

    * the FollowUp workbook (Customers, Messages, Rules, Settings sheets in one file), or
    * the shop's own customer log (one table, one row per collection, e.g. 'FOLLOW UP.xlsx'). That file
      is only ever READ, never changed; Messages, Rules and Settings then live in the companion file
      'FollowUp Settings.xlsx' in the same folder (see `settings_file_for`).

    `today` (default: the PC's date) is only used to flag implausible dates in the shop's log.
    """
    path = Path(path)
    sheets, failed = _open(path, "data file")
    if failed:
        return failed
    assert sheets is not None
    if is_shop_log(path, sheets):
        return _load_shop_log(path, sheets, today or date.today())

    missing = [name for name in ("customers", "messages", "rules", "settings") if name not in sheets]
    if missing:
        return Book.failed("The data file is missing sheet(s): " + ", ".join(missing))

    c_headers, c_rows = table(sheets["customers"])
    fatal = _config_problems(sheets)
    absent = [c for c in REQUIRED_CUSTOMER_COLUMNS if c not in c_headers]
    if absent:
        fatal.insert(0, f"The Customers sheet is missing column(s): {', '.join(absent)}")
    if len(set(c_headers)) != len(c_headers):
        fatal.append("The Customers sheet has two columns with the same name")
    if fatal:
        return Book.failed(*fatal)

    settings, setting_errors = parse_settings(table(sheets["settings"])[1])
    if settings is None:
        return Book.failed(*setting_errors)

    def customers_for(date_columns: set[str], issues: list[Issue]) -> list[Customer]:
        return _parse_customers(c_rows, date_columns, settings, issues)

    return _assemble(sheets, settings, set(c_headers), customers_for)


def _config_problems(sheets: dict[str, list[list[Any]]]) -> list[str]:
    fatal: list[str] = []
    for sheet, need in (("Rules", REQUIRED_RULE_COLUMNS), ("Messages", ("name", "text")),
                        ("Settings", ("setting", "value"))):
        have = table(sheets[norm_key(sheet)])[0]
        absent = [c for c in need if c not in have]
        if absent:
            fatal.append(f"The {sheet} sheet is missing column(s): {', '.join(absent)}")
    return fatal


def _assemble(sheets: dict[str, list[list[Any]]], settings: Settings, customer_columns: set[str],
              customers_for: Any, settings_file: str | None = None,
              issues: list[Issue] | None = None) -> Book:
    """Messages, rules, customers and scheduled messages, with every problem collected as an Issue."""
    _, m_rows = table(sheets["messages"])
    _, r_rows = table(sheets["rules"])
    c_headers = sorted(customer_columns)
    issues = issues if issues is not None else []
    allowed = set(c_headers) | set(settings.extra)

    messages: dict[str, str] = {}
    for number, rec in m_rows:
        name, text = norm_key(rec.get("name", "")), cell_text(rec.get("text"))
        if not name:
            issues.append(Issue("error", f"Messages row {number}", "the message has no name"))
            continue
        problems = template_problems(text, allowed)
        if problems:
            issues.append(Issue("error", f"Messages row {number} ({name})", "; ".join(problems)))
            continue
        messages[name] = text

    rules: list[Rule] = []
    seen_rules: set[str] = set()
    for number, rec in r_rows:
        rule = _parse_rule(number, rec, set(c_headers), messages, seen_rules, issues)
        if rule is not None:
            rules.append(rule)

    date_columns = {r.date_column for r in rules}
    customers = customers_for(date_columns, issues)
    customers = _apply_opt_out(sheets.get("opt_out"), customers, settings, issues)
    scheduled = _parse_scheduled_sheet(sheets.get("scheduled"), messages, customers, settings, issues)
    return Book(settings, tuple(customers), tuple(rules), messages, tuple(issues), (), tuple(scheduled),
                settings_file)


# ----------------------------------------------------------------------------- opt-out list (PDPA)

def _apply_opt_out(rows: list[list[Any]] | None, customers: list[Customer], settings: Settings,
                   issues: list[Issue]) -> list[Customer]:
    """Optional 'Opt-out' sheet: phone numbers that must never be messaged again.

    It lets the shop honour a 'stop' request without touching the customer data itself.
    """
    if not rows:
        return customers
    headers, records = table(rows)
    if "phone" not in headers:
        issues.append(Issue("error", "Opt-out sheet", "missing column 'phone'; the opt-out list cannot be read"))
        return customers
    stopped: set[str] = set()
    for number, rec in records:
        if not cell_text(rec.get("phone")):
            continue
        phone = normalize_phone(rec.get("phone"), settings.country_code)
        if phone is None:
            issues.append(Issue("warning", f"Opt-out row {number}", "not a valid phone number"))
        else:
            stopped.add(phone)
    return [replace(c, active=False) if c.phone in stopped and c.active else c for c in customers]


# ----------------------------------------------------------------------------- the shop's own customer log

SETTINGS_FILE_NAME = "FollowUp Settings.xlsx"
CONFIG_SHEETS = ("customers", "messages", "rules", "settings")
LOG_COLUMN_DEFAULTS = {          # Settings key -> heading in the shop's file (as the client uses today)
    "col_date": "DOC",           # Date of Collection: the follow-ups count from this date
    "col_name": "NAME",
    "col_phone": "CONTACT NO",
    "col_receipt": "OR NO",
    "col_item_type": "ITEM TYPE",
    "col_status": "STATUS",      # optional; 'Opted-out' / 'Stop' there also stops messages
}
LOG_DEFAULTS = {**LOG_COLUMN_DEFAULTS, "child_item_types": "KID", "customer_sheet": "", "future_days_allowed": "60"}
PERSON_SALT = "followup-desk|person|"
OPTED_OUT_WORDS = {"opted_out", "opt_out", "optout", "stop", "inactive"}


def settings_file_for(path: Path | str) -> Path:
    return Path(path).with_name(SETTINGS_FILE_NAME)


def _find_header(rows: list[list[Any]], wanted: tuple[str, ...]) -> int | None:
    """Index of the heading row (within the first 10 rows) that contains every wanted heading."""
    for index, row in enumerate(rows[:10]):
        have = {norm_key(c) for c in row if c is not None}
        if all(w in have for w in wanted):
            return index
    return None


def is_shop_log(path: Path | str, sheets: dict[str, list[list[Any]]] | None = None) -> bool:
    """True for the shop's own customer log (no FollowUp sheets, and either a companion settings file
    already exists or a sheet has the default DOC / NAME / CONTACT NO headings)."""
    if sheets is None:
        try:
            sheets = _read_sheets(Path(path))
        except Exception:
            return False
    if any(name in sheets for name in CONFIG_SHEETS):
        return False
    if settings_file_for(path).exists():
        return True
    wanted = tuple(norm_key(LOG_COLUMN_DEFAULTS[k]) for k in ("col_date", "col_name", "col_phone"))
    return any(_find_header(rows, wanted) is not None for rows in sheets.values())


def person_key(phone: str, name: str) -> str:
    """Pseudonymous identity (no readable number or name in the ledger): same phone + same name =
    same person, so repeated order rows are messaged once, while a parent and child who share a
    number are still two people."""
    raw = PERSON_SALT + phone + "|" + re.sub(r"\s+", " ", name).strip().upper()
    return "P" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _load_shop_log(path: Path, sheets: dict[str, list[list[Any]]], today: date) -> Book:
    conf_path = settings_file_for(path)
    if not conf_path.exists():
        return Book.failed(f"The messages and settings file '{SETTINGS_FILE_NAME}' was not found next to "
                           "your customer file. Click 'Choose a different file' and pick your customer "
                           "file again: the app will create it.")
    conf, failed = _open(conf_path, f"settings file '{SETTINGS_FILE_NAME}'")
    if failed:
        return failed
    assert conf is not None
    missing = [name for name in ("messages", "rules", "settings") if name not in conf]
    if missing:
        return Book.failed(f"'{SETTINGS_FILE_NAME}' is missing sheet(s): " + ", ".join(missing))
    fatal = _config_problems(conf)
    if fatal:
        return Book.failed(*(f"{SETTINGS_FILE_NAME}: {f}" for f in fatal))
    settings, setting_errors = parse_settings(table(conf["settings"])[1])
    if settings is None:
        return Book.failed(*(f"{SETTINGS_FILE_NAME}: {e}" for e in setting_errors))

    def opt(key: str) -> str:
        return settings.extra.get(key) or LOG_DEFAULTS[key]

    cols = {k: norm_key(opt(k)) for k in LOG_COLUMN_DEFAULTS}
    wanted = (cols["col_date"], cols["col_name"], cols["col_phone"])
    sheet_name = norm_key(opt("customer_sheet"))
    candidates = [sheet_name] if sheet_name else list(sheets)
    # Every sheet with the headings is read (e.g. a new sheet started for a new year), unless
    # 'customer_sheet' names one. Each sheet keeps its own heading row.
    found = []
    for name in candidates:
        rows = sheets.get(name)
        index = _find_header(rows, wanted) if rows else None
        if index is not None:
            headers = [norm_key(c) if c is not None else "" for c in rows[index]]
            found.append((name, rows, index, headers))
    if not found:
        where = f"the sheet '{opt('customer_sheet')}'" if sheet_name else "any sheet"
        return Book.failed(f"Your customer file has no heading row with {opt('col_date')}, {opt('col_name')} "
                           f"and {opt('col_phone')} in {where}. Do not rename these headings (or update "
                           f"col_date / col_name / col_phone in '{SETTINGS_FILE_NAME}').")
    try:
        future_days = int(float(opt("future_days_allowed")))
    except ValueError:
        return Book.failed(f"{SETTINGS_FILE_NAME}: Setting 'future_days_allowed' must be a whole number")
    children = {norm_key(t) for t in re.split(r"[,;]", opt("child_item_types")) if t.strip()}
    several = len(found) > 1

    def customers_for(date_columns: set[str], issues: list[Issue]) -> list[Customer]:
        customers: list[Customer] = []
        for position, (name, rows, index, headers) in enumerate(found):
            customers += _parse_log_rows(
                rows[index + 1:], index + 2, headers, cols, children, date_columns | {cols["col_date"]},
                settings, today, future_days, issues,
                label=f"Customer file sheet '{name}'" if several else "Customer file",
                row_id_prefix=f"{name}:" if position else "")   # the first sheet keeps its ROW ids
        return customers

    columns = {h for _, _, _, headers in found for h in headers if h}
    return _assemble(conf, settings, columns, customers_for, settings_file=str(conf_path))


def _parse_log_rows(rows: list[list[Any]], first_row: int, headers: list[str], cols: dict[str, str],
                    children: set[str], date_columns: set[str], settings: Settings, today: date,
                    future_days: int, issues: list[Issue], label: str = "Customer file",
                    row_id_prefix: str = "") -> list[Customer]:
    """One Customer per row (a row is one collection). Rows that only hold the table's pre-filled
    formulas (no date, name or number typed) are ignored. `label` names the sheet in reported issues."""
    customers: list[Customer] = []
    groups: dict[tuple[str, date | None], list[int]] = {}
    doc_col = cols["col_date"]
    for number, row in enumerate(rows, start=first_row):
        rec = {h: v for h, v in zip(headers, row) if h}
        if not any(cell_text(rec.get(cols[k])) for k in ("col_date", "col_name", "col_phone")):
            continue
        name = cell_text(rec.get(cols["col_name"]))
        where = f"{label} row {number}" + (f" ({name})" if name else "")
        if not name:
            issues.append(Issue("error", where, "NAME is empty; no messages for this row"))
            continue
        phone = normalize_phone(rec.get(cols["col_phone"]), settings.country_code)
        if phone is None:
            issues.append(Issue("error", where, "CONTACT NO is missing or not a valid phone number; "
                                                "no messages for this row"))
            continue
        if phone_country_guessed(rec.get(cols["col_phone"]), settings.country_code):
            issues.append(Issue("warning", where, f"CONTACT NO has no leading 0 or +, so it was read as "
                                                  f"+{settings.country_code} {mask_phone(phone)[len(settings.country_code):]}. "
                                                  "If it is an overseas number, type + and its country code"))
        if re.fullmatch(r"[\d.\s]+", name):
            issues.append(Issue("warning", where, f"NAME looks like a number ('{name}'); it is used as written"))

        dates: dict[str, date] = {}
        for column in date_columns:
            raw = rec.get(column)
            try:
                parsed = parse_date(raw)
            except ValueError:
                shown = cell_text(raw)
                shown = shown if len(shown) <= 30 else shown[:30] + "..."
                issues.append(Issue("warning", where, f"'{column}' is not a valid date ('{shown}'); "
                                                      "no messages based on it for this row"))
                continue
            if parsed is None:
                continue
            if column == doc_col and parsed > today:
                if (parsed - today).days > future_days:
                    issues.append(Issue("error", where, f"DOC {parsed:%d %b %Y} is more than {future_days} days "
                                                        "in the future (a typo?); no messages until it is corrected"))
                    continue
                issues.append(Issue("warning", where, f"DOC {parsed:%d %b %Y} is in the future; its follow-ups "
                                                      "wait for that date. Check it is not a typo"))
            dates[column] = parsed

        item_type = cell_text(rec.get(cols["col_item_type"]))
        item_key = norm_key(item_type)                    # 'containing KID': KID, KIDS, KID SV, SV/KID
        kind = Kind.CHILD if any(t in item_key for t in children) else Kind.ADULT
        status = norm_key(rec.get(cols["col_status"], "") or "")
        receipt = cell_text(rec.get(cols["col_receipt"]))
        person = person_key(phone, name)
        groups.setdefault((person, dates.get(doc_col)), []).append(number)
        text = {k: cell_text(v) for k, v in rec.items()}
        text["name"] = name
        customers.append(Customer(
            id=receipt or f"{row_id_prefix}ROW{number}", name=name, kind=kind, guardian="", phone=phone,
            consent=True,   # collected in store on paper (Settings: consent_basis); opt-outs are honoured
            active=status not in OPTED_OUT_WORDS, text=text, dates=dates, person=person,
        ))
    for (_, doc), numbers in groups.items():
        if len(numbers) > 1:
            when = f" on DOC {doc:%d %b %Y}" if doc else ""
            issues.append(Issue("info", f"{label} rows {numbers[0]} to {numbers[-1]}",
                                f"{len(numbers)} rows for the same customer{when}; each message is sent once"))
    return customers


def _parse_scheduled_sheet(rows: list[list[Any]] | None, messages: Mapping[str, str],
                           customers: list[Customer], settings: Settings, issues: list[Issue]) -> list[Scheduled]:
    """The Scheduled sheet is optional. A problem in it switches off scheduled messages only."""
    if not rows:
        return []
    headers, records = table(rows)
    absent = [c for c in REQUIRED_SCHEDULED_COLUMNS if c not in headers]
    if absent:
        issues.append(Issue("error", "Scheduled sheet",
                            f"missing column(s): {', '.join(absent)}; scheduled messages are off"))
        return []
    known = {c.id for c in customers}
    seen: set[str] = set()
    out: list[Scheduled] = []
    for number, rec in records:
        item = _parse_scheduled(number, rec, messages, known, settings, seen, issues)
        if item is not None:
            out.append(item)
    return out


def _parse_scheduled(number: int, rec: dict[str, Any], messages: Mapping[str, str], known_customers: set[str],
                     settings: Settings, seen: set[str], issues: list[Issue]) -> Scheduled | None:
    where = f"Scheduled row {number}"
    item_id = norm_key(rec.get("id", ""))
    if not item_id:
        issues.append(Issue("error", where, "the scheduled message has no id"))
        return None
    where = f"Scheduled row {number} ({item_id})"
    if item_id in seen:
        issues.append(Issue("error", where, "duplicate id; this row is ignored"))
        return None
    seen.add(item_id)

    enabled = parse_yes_no(rec.get("enabled"))
    if enabled is None:
        issues.append(Issue("error", where, "'enabled' must be Yes or No; this row is off"))
        return None
    if not enabled:
        return None

    problems: list[str] = []
    audience = _enum(Audience, rec.get("audience"), problems, "audience")
    try:
        send_on = parse_date(rec.get("send_date"))
        if send_on is None:
            problems.append("'send_date' is empty")
    except ValueError as exc:
        send_on = None
        problems.append(f"'send_date' {exc}")
    send_at = settings.send_start                      # blank time = the moment sending opens
    if cell_text(rec.get("send_time")):
        try:
            send_at = parse_clock(rec.get("send_time"))
        except ValueError as exc:
            problems.append(f"'send_time': {exc}")
    message = norm_key(rec.get("message", ""))
    if message not in messages:
        problems.append(f"message '{message}' was not found (or has errors)")
    grace = _int(rec.get("grace_days"), 3, 0, 365, "grace_days", problems)
    wanted = frozenset(p for p in re.split(r"[,;\s]+", cell_text(rec.get("customer_ids"))) if p)
    if problems or audience is None or send_on is None:
        issues.append(Issue("error", where, "; ".join(problems) + "; this row is off"))
        return None
    unknown = sorted(wanted - known_customers)
    if unknown:
        issues.append(Issue("warning", where, "customer_ids not found (or skipped): " + ", ".join(unknown)))
    return Scheduled(item_id, cell_text(rec.get("name")) or item_id, audience, send_on, send_at, grace,
                     message, wanted)


def parse_settings(records: list[tuple[int, dict[str, Any]]]) -> tuple[Settings | None, list[str]]:
    raw: dict[str, Any] = {}
    for _, rec in records:
        key = norm_key(rec.get("setting", ""))
        if key:
            raw[key] = rec.get("value")
    errors: list[str] = []

    def value(key: str) -> Any:
        v = raw.get(key)
        return v if cell_text(v) != "" else DEFAULT_SETTINGS.get(key, "")

    def number(key: str, lo: int, hi: int) -> int:
        try:
            n = int(float(cell_text(value(key))))
        except ValueError:
            errors.append(f"Setting '{key}' must be a whole number")
            return lo
        if not lo <= n <= hi:
            errors.append(f"Setting '{key}' must be between {lo} and {hi}")
        return n

    def clock(key: str) -> time:
        try:
            return parse_clock(value(key))
        except ValueError as exc:
            errors.append(f"Setting '{key}': {exc}")
            return time(0)

    shop = cell_text(raw.get("shop_name"))
    if not shop:
        errors.append("Setting 'shop_name' is empty")
    tz = cell_text(value("timezone"))
    try:
        ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        errors.append(f"Setting 'timezone' is not a valid time zone name (e.g. Asia/Kuala_Lumpur): {tz!r}")
    start, end = clock("send_start"), clock("send_end")
    if start >= end:
        errors.append("Setting 'send_start' must be earlier than 'send_end'")
    gap_min, gap_max = number("gap_min_seconds", 0, 3600), number("gap_max_seconds", 0, 3600)
    if gap_min > gap_max:
        errors.append("Setting 'gap_min_seconds' must not exceed 'gap_max_seconds'")
    country = re.sub(r"\D", "", cell_text(value("country_code")))
    if not 1 <= len(country) <= 3:
        errors.append("Setting 'country_code' must be 1 to 3 digits (e.g. 60)")
    try:
        start_date = parse_date(raw.get("start_date"))
    except ValueError as exc:
        errors.append(f"Setting 'start_date': {exc}")
        start_date = None

    settings = Settings(
        shop_name=shop, timezone=tz, send_start=start, send_end=end,
        max_per_day=number("max_per_day", 1, 500), batch_size=number("batch_size", 1, 50),
        gap_min_seconds=gap_min, gap_max_seconds=gap_max, country_code=country,
        check_every_minutes=number("check_every_minutes", 1, 60),
        missed_visible_days=number("missed_visible_days", 0, 365),
        start_date=start_date,
        extra={k: cell_text(v) for k, v in raw.items()},
    )
    return (None, errors) if errors else (settings, [])


def _parse_rule(number: int, rec: dict[str, Any], customer_columns: set[str],
                messages: Mapping[str, str], seen: set[str], issues: list[Issue]) -> Rule | None:
    where = f"Rules row {number}"
    rule_id = norm_key(rec.get("id", ""))
    if not rule_id:
        issues.append(Issue("error", where, "the rule has no id"))
        return None
    where = f"Rules row {number} ({rule_id})"
    if rule_id in seen:
        issues.append(Issue("error", where, "duplicate rule id; this rule is ignored"))
        return None
    seen.add(rule_id)

    enabled = parse_yes_no(rec.get("enabled"))
    if enabled is None:
        issues.append(Issue("error", where, "'enabled' must be Yes or No; this rule is off"))
        return None
    if not enabled:
        return None

    problems: list[str] = []
    audience = _enum(Audience, rec.get("audience"), problems, "audience")
    when = _enum(When, cell_text(rec.get("when")).lower().replace("_", " "), problems, "when")
    column = norm_key(rec.get("date_column", ""))
    if column not in customer_columns:
        problems.append(f"date_column '{column}' is not a column on the Customers sheet")
    message = norm_key(rec.get("message", ""))
    if message not in messages:
        problems.append(f"message '{message}' was not found (or has errors)")
    offset = _int(rec.get("offset_days"), 0, -365, 365, "offset_days", problems)
    grace = _int(rec.get("grace_days"), 3, 0, 365, "grace_days", problems)
    if problems or audience is None or when is None:
        issues.append(Issue("error", where, "; ".join(problems) + "; this rule is off"))
        return None
    series = norm_key(rec.get("series") or "")       # optional column; blank = the rule is its own series
    return Rule(rule_id, cell_text(rec.get("name")) or rule_id, audience, when, column, offset, grace, message,
                series)


def _enum(enum_cls: Any, raw: Any, problems: list[str], label: str) -> Any:
    text = cell_text(raw).lower()
    for member in enum_cls:
        if member.value == text:
            return member
    problems.append(f"'{label}' must be one of: " + ", ".join(m.value for m in enum_cls))
    return None


def _int(raw: Any, default: int, lo: int, hi: int, label: str, problems: list[str]) -> int:
    text = cell_text(raw)
    if text == "":
        return default
    try:
        n = int(float(text))
    except ValueError:
        problems.append(f"'{label}' must be a whole number")
        return default
    if not lo <= n <= hi:
        problems.append(f"'{label}' must be between {lo} and {hi}")
    return n


def _parse_customers(rows: list[tuple[int, dict[str, Any]]], date_columns: set[str],
                     settings: Settings, issues: list[Issue]) -> list[Customer]:
    customers: list[Customer] = []
    seen: set[str] = set()
    for number, rec in rows:
        cid = cell_text(rec.get("customer_id"))
        where = f"Customers row {number}" + (f" ({cid})" if cid else "")
        if not cid:
            issues.append(Issue("error", where, "customer_id is empty; row ignored"))
            continue
        if cid in seen:
            issues.append(Issue("error", where, "duplicate customer_id; row ignored"))
            continue
        seen.add(cid)

        problems: list[str] = []
        name = cell_text(rec.get("name"))
        if not name:
            problems.append("name is empty")
        kind_text = cell_text(rec.get("type")).lower()
        kind = Kind(kind_text) if kind_text in ("adult", "child") else None
        if kind is None:
            problems.append("type must be Adult or Child")
        guardian = cell_text(rec.get("guardian_name"))
        if kind is Kind.CHILD and not guardian:
            problems.append("a child needs guardian_name (messages go to the guardian)")
        consent = parse_yes_no(rec.get("consent"))
        if consent is None:
            problems.append("consent must be Yes or No")
        status = cell_text(rec.get("status")).lower().replace(" ", "-")
        if status not in ("active", "opted-out"):
            problems.append("status must be Active or Opted-out")

        eligible = consent is True and status == "active"
        phone = normalize_phone(rec.get("phone"), settings.country_code)
        if eligible and phone is None:
            problems.append("phone number is missing or invalid")

        if problems or kind is None or consent is None:
            issues.append(Issue("error", where, "; ".join(problems) + "; customer skipped"))
            continue

        dates: dict[str, date] = {}
        for column in date_columns:
            try:
                parsed = parse_date(rec.get(column))
            except ValueError:
                issues.append(Issue("warning", where, f"'{column}' is not a valid date; skipped for that rule"))
                continue
            if parsed is not None:
                dates[column] = parsed

        customers.append(Customer(
            id=cid, name=name, kind=kind, guardian=guardian, phone=phone or "",
            consent=consent, active=(status == "active"),
            text={k: cell_text(v) for k, v in rec.items()}, dates=dates,
        ))
    return customers
