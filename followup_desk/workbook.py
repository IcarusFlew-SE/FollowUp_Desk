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
from collections import Counter
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Mapping
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from openpyxl import load_workbook

from .domain import (TYPED_SLACK, Audience, Customer, Kind, Rule, Scheduled, When, mask_phone, safe_date,
                     template_problems, title_for)

REQUIRED_SCHEDULED_COLUMNS = ("id", "name", "enabled", "send_date", "audience", "message")
REQUIRED_CUSTOMER_COLUMNS = ("customer_id", "name", "type", "guardian_name", "phone", "consent", "status")
REQUIRED_RULE_COLUMNS = ("id", "name", "enabled", "audience", "when", "date_column",
                         "offset_days", "grace_days", "message")

DEFAULT_SETTINGS = {
    "timezone": "Asia/Kuala_Lumpur",
    "send_start": "09:00",
    "send_end": "22:00",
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
    series: Mapping[str, str] = field(default_factory=dict)   # rule id -> series, from ALL Rules rows (even switched off)

    @property
    def ok(self) -> bool:
        return not self.fatal and self.settings is not None

    @staticmethod
    def failed(*reasons: str) -> "Book":
        return Book(None, (), (), {}, (), tuple(reasons))


# ----------------------------------------------------------------------------- cell helpers

def norm_key(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(value).strip().lower()).strip("_")


_INVISIBLE = re.compile("[\u200b\u200c\u200d\u2060\ufeff]")    # zero-width characters pasted from chats
_EXCEL_ERROR = re.compile(r"#(N/A|REF!|VALUE!|DIV/0!|NAME\?|NULL!|NUM!|SPILL!|CALC!)")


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
    text = _INVISIBLE.sub("", str(value)).strip()
    return "" if _EXCEL_ERROR.fullmatch(text) else text      # '#N/A' is not a name, phone or date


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


# Countries this shop sees: calling code -> (name, national number lengths without the leading 0). ITU codes are
# prefix-free, so at most one matches. Any other country still works when typed with '+'.
COUNTRIES = {
    "60": ("Malaysia", (8, 9, 10)), "65": ("Singapore", (8,)), "673": ("Brunei", (7,)),
    "62": ("Indonesia", (9, 10, 11, 12)), "66": ("Thailand", (8, 9)), "63": ("Philippines", (8, 9, 10)),
    "84": ("Vietnam", (9, 10)), "86": ("China", (10, 11)), "852": ("Hong Kong", (8,)), "853": ("Macau", (8,)),
    "886": ("Taiwan", (8, 9)), "91": ("India", (10,)), "61": ("Australia", (9,)),
    "44": ("United Kingdom", (9, 10)), "1": ("USA/Canada", (10,)),
}
MY_MOBILE_NO_ZERO = re.compile(r"1\d{8,9}")     # 012 345 6789 after Excel dropped the 0
CHINA_MOBILE = re.compile(r"1[3-9]\d{9}")       # 11 digits, so never a Malaysian mobile without its 0 (9-10)


def country_of(phone: str) -> str | None:
    """Calling code of an international number, if it is one of COUNTRIES."""
    return next((phone[:n] for n in (1, 2, 3) if phone[:n] in COUNTRIES), None)


def read_phone(raw: Any, country_code: str) -> tuple[str | None, str]:
    """(digits-only international number or None, a note for Data check or '').

    Accepts what staff really type: notes such as '012-3720008 (M)' or '(MUM)', and several numbers
    in one cell ('012-1111111 / 016-2222222': the first is used). A number written with '+' or '00' is already
    international and is never given the local country code (+65 9387 0011 stays Singaporean). A number with
    neither 0 nor '+' is read only when its country is clear; otherwise it is None with a note (held, not guessed:
    '6593870011' once became 60 65..., a stranger).
    """
    text = re.sub(r"\([^)]*\)", " ", cell_text(raw))           # drop notes in brackets
    parts = [p for p in re.split(r"[/,;]", text) if re.search(r"\d", p)]
    if not parts:
        return None, ""
    first = re.split(r"(?i)\b(?:ext|extension)\b", parts[0])[0].strip()   # '... ext 12' is not part of the number
    digits = re.sub(r"\D", "", first)
    note = ""
    if first.startswith("+") or digits.startswith("00"):
        digits = digits if first.startswith("+") else digits[2:]
        code = country_of(digits)
        if code and code != country_code and len(digits) - len(code) not in COUNTRIES[code][1]:
            note = f"has an unusual length for {COUNTRIES[code][0]} (+{code}); please check the number"
    elif digits.startswith("0"):
        digits = country_code + digits[1:]
    elif digits.startswith(country_code):
        pass                                                      # already international, '+' left out
    elif country_code == "60" and MY_MOBILE_NO_ZERO.fullmatch(digits):
        digits = country_code + digits
    elif CHINA_MOBILE.fullmatch(digits):                         # before USA/Canada '1': the shop has Chinese customers
        digits, note = "86" + digits, "was read as a China mobile (+86). If that is right, type +86 before it to confirm"
    elif (code := country_of(digits)) and len(digits) - len(code) in COUNTRIES[code][1]:
        note = (f"was read as {COUNTRIES[code][0]} (+{code}). If that is right, type + before it to confirm; "
                "if it is Malaysian, type the 0 in front")
    else:
        return None, ("CONTACT NO has no leading 0 or +, so its country is unclear; no messages for this row until "
                      "you type 0 (Malaysia) or + and the country code")
    if country_of(digits) == country_code and country_code in COUNTRIES:
        national = digits[len(country_code):]
        if national.startswith("0"):                              # '+60 012...': the local 0 typed after the code
            digits = country_code + national[1:]
        if len(digits) - len(country_code) not in COUNTRIES[country_code][1]:
            return None, (f"CONTACT NO has too many or too few digits for {COUNTRIES[country_code][0]}; "
                          "no messages for this row until it is corrected (one number per cell)")
    return (digits, note) if 10 <= len(digits) <= 15 else (None, "")


def normalize_phone(raw: Any, country_code: str) -> str | None:
    """`read_phone` without the note."""
    return read_phone(raw, country_code)[0]


def malaysian_mobile_length_wrong(phone: str) -> bool:
    """True for a Malaysian mobile (60 1x...) whose digit count cannot be right: 011 numbers have 8 digits after
    the prefix, other 01x numbers 7. Such a number cannot receive WhatsApp, so staff are told to check it."""
    if not phone.startswith("601"):
        return False
    return len(phone) != (12 if phone.startswith("6011") else 11)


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
    except Exception:  # corrupt or half-saved file
        return None, Book.failed(f"The {label} could not be opened. It may be half-saved or damaged: "
                                 "open it in Excel, save it, and the app will try again.")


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

    def customers_for(date_columns: set[str], issues: list[Issue], due: Mapping[str, tuple[str, int]]) -> list[Customer]:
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
    allowed = set(c_headers) | set(settings.extra) | {"title"}

    messages: dict[str, str] = {}
    for number, rec in m_rows:
        name, text = norm_key(rec.get("name", "")), cell_text(rec.get("text"))
        if not name:
            issues.append(Issue("error", f"Messages row {number}", "the message has no name"))
            continue
        if not text.strip():
            issues.append(Issue("info", f"Messages row {number} ({name})",
                                "the message is empty; rules that use it are off"))
            continue
        if re.search(r"\[[^\]]*\]", text):
            issues.append(Issue("warning", f"Messages row {number} ({name})",
                                "still has [text in square brackets] to replace; it is not sent until you do"))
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

    series = {norm_key(rec.get("id", "")): norm_key(rec.get("series") or "")
              for _, rec in r_rows if rec.get("series")}   # every row, even a switched-off rule: its history still counts
    due = {r.due_column: (r.date_column, r.offset_days) for r in rules if r.due_column}
    date_columns = {r.date_column for r in rules} | set(due)
    customers = customers_for(date_columns, issues, due)
    customers = _apply_opt_out(sheets.get("opt_out"), customers, settings, issues)
    scheduled = _parse_scheduled_sheet(sheets.get("scheduled"), messages, customers, settings, issues)
    return Book(settings, tuple(customers), tuple(rules), messages, tuple(issues), (), tuple(scheduled),
                settings_file, series)


# ----------------------------------------------------------------------------- opt-out list (PDPA)

def _apply_opt_out(rows: list[list[Any]] | None, customers: list[Customer], settings: Settings,
                   issues: list[Issue]) -> list[Customer]:
    """Optional 'Opt-out' sheet: phone numbers that must never be messaged again.

    It lets the shop honour a 'stop' request without touching the customer data itself.
    """
    if not rows:
        return customers
    headers, records = table(rows)
    if "phone" not in headers:   # an unreadable opt-out list must never let opted-out people be messaged
        issues.append(Issue("error", "Opt-out sheet", "missing column 'phone', so the opt-out list cannot be read; "
                                                      "NOBODY is messaged until the heading 'phone' is back"))
        return [replace(c, active=False) for c in customers]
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
    "col_gender": "GENDER",      # optional; M/F gives {title} = Mr./Ms. (adults only)
    "col_status": "STATUS",      # optional; 'Opted-out' / 'Stop' there also stops messages
    "col_customer_type": "CUSTOMER TYPE",   # optional; ADULT / KID there beats ITEM TYPE
}
ADULT_WORDS = {"adult", "dewasa"}
CHILD_WORDS = {"kid", "kids", "child", "children", "anak"}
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

    def customers_for(date_columns: set[str], issues: list[Issue], due: Mapping[str, tuple[str, int]]) -> list[Customer]:
        customers: list[Customer] = []
        for position, (name, rows, index, headers) in enumerate(found):
            customers += _parse_log_rows(
                rows[index + 1:], index + 2, headers, cols, children, date_columns | {cols["col_date"]},
                settings, today, future_days, issues,
                label=f"Customer file sheet '{name}'" if several else "Customer file",
                row_id_prefix=f"{name}:" if position else "",    # the first sheet keeps its ROW ids
                due=due, titles={norm_key(c): cell_text(c) for c in rows[index] if c is not None})
        return customers

    columns = {h for _, _, _, headers in found for h in headers if h}
    return _assemble(conf, settings, columns, customers_for, settings_file=str(conf_path))


class _RowDates:
    """Reads the date cells of one row of the shop's log: light, in-memory cleaning; the file is never changed.

    * DOC far in the future: an error, with a suggested year taken from the rows around it (never applied).
    * A typed follow-up date (a rule's due_column, e.g. 1ST FOLLOW UP) that is not a date, or not within
      more than TYPED_SLACK after DOC + offset: a note, and DOC + offset is used instead.
    """

    def __init__(self, doc_col: str, columns: set[str], due: Mapping[str, tuple[str, int]],
                 titles: Mapping[str, str], today: date, future_days: int, issues: list[Issue]):
        self.doc_col, self.due, self.titles = doc_col, due, titles
        self.today, self.future_days, self.issues = today, future_days, issues
        self.columns = sorted(columns, key=lambda c: (c != doc_col, c))   # DOC first: others are checked against it
        self.doc_by_row: dict[int, date] = {}
        self.far_future: list[tuple[int, str, date]] = []

    def title(self, column: str) -> str:
        return self.titles.get(column) or column.upper()               # the heading as the shop wrote it

    def read(self, rec: Mapping[str, Any], number: int, where: str) -> dict[str, date]:
        dates: dict[str, date] = {}
        for column in self.columns:
            raw = rec.get(column)
            try:
                parsed = parse_date(raw)
            except ValueError:
                self._unreadable(column, raw, dates, where)
                continue
            if parsed is not None and self._usable(column, parsed, dates, number, where):
                dates[column] = parsed
        return dates

    def _unreadable(self, column: str, raw: Any, dates: Mapping[str, date], where: str) -> None:
        shown = cell_text(raw)
        shown = shown if len(shown) <= 30 else shown[:30] + "..."
        fallback = self.due.get(column)
        if not fallback:
            self.issues.append(Issue("warning", where, f"{self.title(column)} is not a valid date ('{shown}'); "
                                                       "no messages based on it for this row"))
        elif fallback[0] in dates:                    # nothing to add when DOC itself is unusable
            self.issues.append(Issue("info", where, f"{self.title(column)} ('{shown}') is not a usable date; "
                                                    f"{self.title(fallback[0])} + {fallback[1]} days is used instead"))

    def _usable(self, column: str, parsed: date, dates: Mapping[str, date], number: int, where: str) -> bool:
        fallback = self.due.get(column)
        if fallback:
            base = dates.get(fallback[0])
            if base is not None and not base <= parsed <= base + timedelta(days=max(fallback[1], 0)) + TYPED_SLACK:
                self.issues.append(Issue("info", where, f"{self.title(column)} {parsed:%d %b %Y} is before "
                                                        f"{self.title(fallback[0])} or more than {fallback[1] + TYPED_SLACK.days:,} days after it; "
                                                        f"{self.title(fallback[0])} + {fallback[1]} days is used instead"))
                return False
            return True
        if column != self.doc_col:
            return True
        if parsed > self.today and (parsed - self.today).days > self.future_days:
            self.far_future.append((number, where, parsed))
            return False
        if parsed > self.today:
            self.issues.append(Issue("warning", where, f"DOC {parsed:%d %b %Y} is in the future; its follow-ups "
                                                       "wait for that date. Check it is not a typo"))
        self.doc_by_row[number] = parsed
        return True

    def finish(self) -> None:
        """Report far-future DOCs last, when the rows around each one are known."""
        for number, where, parsed in self.far_future:
            self.issues.append(Issue("error", where, f"DOC {parsed:%d %b %Y} is more than {self.future_days} days "
                                                     "in the future (a typo?); no messages until it is corrected."
                                                     + _year_hint(parsed, self.doc_by_row, number)))


def _parse_log_rows(rows: list[list[Any]], first_row: int, headers: list[str], cols: dict[str, str],
                    children: set[str], date_columns: set[str], settings: Settings, today: date,
                    future_days: int, issues: list[Issue], label: str = "Customer file",
                    row_id_prefix: str = "", due: Mapping[str, tuple[str, int]] | None = None,
                    titles: Mapping[str, str] | None = None) -> list[Customer]:
    """One Customer per row (a row is one collection). Rows that only hold the table's pre-filled
    formulas (no date, name or number typed) are ignored. `label` names the sheet in reported issues.

    Light, in-memory cleaning only; the file itself is never changed. `due` maps a typed follow-up column
    (e.g. 1ST FOLLOW UP) to the date it falls back on (DOC + offset); `titles` gives headings as written."""
    customers: list[Customer] = []
    groups: dict[tuple[str, date | None], list[int]] = {}
    kinds: dict[str, dict[Kind, list[int]]] = {}         # person -> kind -> row numbers (adult/child mix-ups)
    names: dict[str, str] = {}
    item_counts: Counter = Counter()                       # (ITEM TYPE, kind) -> rows
    countries: Counter = Counter()                         # country name -> rows
    doc_col = cols["col_date"]
    reader = _RowDates(doc_col, date_columns, due or {}, titles or {}, today, future_days, issues)
    for number, row in enumerate(rows, start=first_row):
        rec = {h: v for h, v in zip(headers, row) if h}
        if not any(cell_text(rec.get(cols[k])) for k in ("col_date", "col_name", "col_phone")):
            continue
        name = cell_text(rec.get(cols["col_name"]))
        where = f"{label} row {number}" + (f" ({name})" if name else "")
        if not name:
            issues.append(Issue("error", where, "NAME is empty; no messages for this row"))
            continue
        phone, note = read_phone(rec.get(cols["col_phone"]), settings.country_code)
        if phone is None:
            issues.append(Issue("error", where, note or "CONTACT NO is missing or not a valid phone number; "
                                                        "no messages for this row"))
            continue
        countries[COUNTRIES.get(country_of(phone) or "", ("other countries",))[0]] += 1
        if note:
            issues.append(Issue("warning", where, f"CONTACT NO {mask_phone(phone)} {note}"))
        elif settings.country_code == "60" and malaysian_mobile_length_wrong(phone):
            issues.append(Issue("warning", where, f"CONTACT NO {mask_phone(phone)} has a digit too many or too few "
                                                  "for a Malaysian mobile; the message will probably fail. "
                                                  "Please check the number"))
        if re.fullmatch(r"[\d.\s]+", name):
            issues.append(Issue("warning", where, f"NAME looks like a number ('{name}'); it is used as written"))

        if not cell_text(rec.get(doc_col)):
            issues.append(Issue("warning", where, f"{reader.title(doc_col)} is empty; "
                                                  "no messages for this row until it is filled in"))
        dates = reader.read(rec, number, where)

        item_type = cell_text(rec.get(cols["col_item_type"]))
        item_key = norm_key(item_type)                    # 'containing KID': KID, KIDS, KID SV, SV/KID
        kind = Kind.CHILD if any(t in item_key for t in children) else Kind.ADULT
        item_counts[(item_type.upper(), kind)] += 1
        marked = cell_text(rec.get(cols["col_customer_type"]))
        if marked:                                        # optional column: the shop's own word wins
            mark_key = norm_key(marked)
            if mark_key in ADULT_WORDS:
                kind = Kind.ADULT
            elif mark_key in CHILD_WORDS or mark_key in children:     # whole word: 'NOT KID' is not a child
                kind = Kind.CHILD
            else:
                issues.append(Issue("warning", where, f"CUSTOMER TYPE '{marked[:30]}' is not ADULT or KID; "
                                                      "ITEM TYPE is used instead"))
        status = norm_key(rec.get(cols["col_status"], "") or "")
        receipt = cell_text(rec.get(cols["col_receipt"]))
        person = person_key(phone, name)
        groups.setdefault((person, dates.get(doc_col)), []).append(number)
        kinds.setdefault(person, {}).setdefault(kind, []).append(number)
        names[person] = name
        text = {k: cell_text(v) for k, v in rec.items()}
        text["name"] = name
        if kind is Kind.ADULT and not text.get("title"):   # a child's message goes to the guardian, whose gender is unknown
            text["title"] = title_for(cell_text(rec.get(cols["col_gender"])))
        customers.append(Customer(
            id=receipt or f"{row_id_prefix}ROW{number}", name=name, kind=kind, guardian="", phone=phone,
            consent=True,   # collected in store on paper (Settings: consent_basis); opt-outs are honoured
            active=status not in OPTED_OUT_WORDS, text=text, dates=dates, person=person,
        ))
    reader.finish()
    for (_, doc), numbers in groups.items():
        if len(numbers) > 1:
            when = f" on DOC {doc:%d %b %Y}" if doc else ""
            issues.append(Issue("info", f"{label} rows {numbers[0]} to {numbers[-1]}",
                                f"{len(numbers)} rows for the same customer{when}; each message is sent once"))
    for person, by_kind in kinds.items():
        if len(by_kind) > 1:
            child, adult = by_kind[Kind.CHILD], by_kind[Kind.ADULT]
            issues.append(Issue("warning", f"{label} rows {', '.join(map(str, sorted(child + adult)[:6]))} "
                                           f"({names[person]})",
                                f"The same name and number is a child on row(s) {', '.join(map(str, child[:3]))} and an "
                                f"adult on row(s) {', '.join(map(str, adult[:3]))}, so both kinds of message apply. "
                                "If one is wrong, correct ITEM TYPE (or type ADULT or KID in a CUSTOMER TYPE column)"))
    if item_counts:
        shown = sorted(item_counts.items(), key=lambda kv: (-kv[1], kv[0][0]))
        parts = [f"{item or '(blank)'} {count:,}" + (" (child)" if kind is Kind.CHILD else "")
                 for (item, kind), count in shown[:12]]
        more = f" and {len(shown) - 12} more" if len(shown) > 12 else ""
        issues.append(Issue("info", f"{label} ITEM TYPE",
                            "Item types read: " + ", ".join(parts) + more + ". Those marked (child) get the children's "
                            "messages; change which words count as a child in the setting child_item_types"))
    if set(countries) - {"Malaysia"}:
        issues.append(Issue("info", f"{label} CONTACT NO", "Phone numbers read: " + ", ".join(
            f"{name} {count:,}" for name, count in countries.most_common())))
    return _merge_name_typos(customers, doc_col, groups, names, label, issues)


NAME_TYPO_RATIO = 0.85   # 'ALI B ABU' / 'ALI BIN ABU' score 0.90; a couple sharing a phone scored 0.67 or less in the shop's file


def _merge_name_typos(customers: list[Customer], doc_col: str, groups: Mapping[tuple[str, date | None], list[int]],
                      names: Mapping[str, str], label: str, issues: list[Issue]) -> list[Customer]:
    """Adults with the same number and DOC whose names differ only by a typo would be two people and get the
    same message twice. Treat them as one person (the smaller key, so row order never changes who it is) and
    say so. Clearly different names on one number (a couple sharing a phone) stay two people."""
    by_visit: dict[tuple[str, date | None], set[str]] = {}
    for c in customers:
        if c.kind is Kind.ADULT:
            by_visit.setdefault((c.phone, c.dates.get(doc_col)), set()).add(c.person)
    alias: dict[str, str] = {}
    for (_, doc), people in by_visit.items():
        ordered = sorted(people)
        for i, person in enumerate(ordered):
            spelled = re.sub(r"\s+", " ", names[person]).strip().upper()
            for earlier in ordered[:i]:
                other = re.sub(r"\s+", " ", names[earlier]).strip().upper()
                if SequenceMatcher(None, spelled, other).ratio() >= NAME_TYPO_RATIO:
                    alias[person] = alias.get(earlier, earlier)
                    rows = sorted(groups.get((earlier, doc), []) + groups.get((person, doc), []))
                    issues.append(Issue("warning", f"{label} rows {', '.join(map(str, rows[:6]))} "
                                                   f"({names[earlier]} / {names[person]})",
                                        "Same number and DOC, and the names differ only slightly, so they are treated "
                                        "as one person and messaged once. If it is a typo, correct the name; if they "
                                        "really are two people, make the names clearly different"))
                    break
    if not alias:
        return customers
    return [replace(c, person=alias[c.person]) if c.kind is Kind.ADULT and c.person in alias else c
            for c in customers]


def _year_hint(typed: date, doc_by_row: Mapping[int, date], number: int, reach: int = 5) -> str:
    """Suggest (never apply) a corrected year for a DOC typed far in the future, from the rows around it.
    The log is kept roughly in date order, so if nearby rows share one year and the same day in that year sits
    among them, that is very likely what was meant (e.g. 04 Aug 2027 between rows of early Aug 2024)."""
    near = [doc_by_row[n] for n in range(number - reach, number + reach + 1) if n in doc_by_row]
    years = {d.year for d in near}
    if len(near) < 2 or len(years) != 1:
        return ""
    guess = safe_date(years.pop(), typed.month, typed.day)
    if not min(near) - timedelta(days=31) <= guess <= max(near) + timedelta(days=31):
        return ""
    return f" The rows around it are from {min(near):%b %Y}: did you mean {guess:%d %b %Y}?"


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
    offset = _int(rec.get("offset_days"), 0, -1200, 1200, "offset_days", problems)
    grace = _int(rec.get("grace_days"), 3, 0, 365, "grace_days", problems)
    if problems or audience is None or when is None:
        issues.append(Issue("error", where, "; ".join(problems) + "; this rule is off"))
        return None
    series = norm_key(rec.get("series") or "")       # optional column; blank = the rule is its own series
    due_column = norm_key(rec.get("due_column") or "")  # optional: the shop's typed follow-up date
    if due_column and due_column not in customer_columns:
        issues.append(Issue("warning", where, f"due_column '{cell_text(rec.get('due_column'))}' is not a column in "
                                              f"the customer file; the date is counted from {column} instead"))
        due_column = ""
    return Rule(rule_id, cell_text(rec.get("name")) or rule_id, audience, when, column, offset, grace, message,
                series, due_column)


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
