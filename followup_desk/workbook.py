"""Excel workbook loader and validator.

The workbook is the client's only interface, so it is treated as untrusted input: every cell is
validated, bad rows are excluded and reported (never guessed at), and the file is read from a
temporary copy so an open Excel window can never block or be corrupted by the app.
"""
from __future__ import annotations

import hashlib
import io
import math
import os
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Collection, Mapping
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from openpyxl import load_workbook

from .domain import (YEARLY_RULES, Audience, Customer, Kind, Rule, Scheduled, When, mask_phone, safe_date,
                     template_problems, title_for, typed_window)

LONG_MESSAGE, LONG_NAME = 1000, 60     # characters; longer is used as typed, with a Data check warning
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
    text = re.sub(r"\([^)]*\)", " ", unicodedata.normalize("NFKC", cell_text(raw)))   # drop notes in brackets; ０１２ = 012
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


def malaysian_landline(phone: str) -> bool:
    """True for 03-, 04-, 082-... numbers: every Malaysian mobile starts with 01. Few landlines have WhatsApp."""
    return phone.startswith("60") and not phone.startswith("601")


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

def _read_sheets(path: Path, hidden: set[str] | None = None) -> dict[str, list[list[Any]]]:
    """Every sheet, hidden ones too (Rules and Advanced are hidden on purpose); `hidden` collects their names."""
    data = io.BytesIO(Path(path).read_bytes())            # in memory: a temp copy could stay on disk after a power cut
    wb = load_workbook(data, read_only=True, data_only=True)
    try:
        if hidden is not None:
            hidden.update(norm_key(ws.title) for ws in wb.worksheets if ws.sheet_state != "visible")
        return {norm_key(ws.title): [list(r) for r in ws.iter_rows(values_only=True)]
                for ws in wb.worksheets}
    finally:
        wb.close()


def _read_details_sheets(path: Path) -> dict[str, list[list[Any]]]:
    """Like _read_sheets, and also the old .xls format that POS systems export. Told apart by content, not by name."""
    data = path.read_bytes()                              # read once, then let go: the POS can overwrite its file any time
    if data.startswith(b"PK"):
        return _read_sheets(path)
    import xlrd                                           # here, so a PC without it loses birthdays only
    book = xlrd.open_workbook(file_contents=data, logfile=io.StringIO())      # its notes must not reach our logs

    def value(cell: Any) -> Any:
        if cell.ctype == xlrd.XL_CELL_DATE:
            try:
                return xlrd.xldate_as_datetime(cell.value, book.datemode)
            except (ValueError, OverflowError):
                return cell.value
        if cell.ctype == xlrd.XL_CELL_ERROR:
            return xlrd.error_text_from_code.get(cell.value, "#N/A")
        return None if cell.value == "" else cell.value
    return {norm_key(ws.name): [[value(c) for c in row] for row in ws.get_rows()] for ws in book.sheets()}


def _open(path: Path, label: str, read: Any = _read_sheets,
          fix: str = "open it in Excel, save it") -> tuple[dict[str, list[list[Any]]] | None, Book | None]:
    try:
        return read(path), None
    except FileNotFoundError:
        return None, Book.failed(f"The {label} was not found: {path}")
    except PermissionError:
        return None, Book.failed(f"The {label} cannot be read right now. Close it in Excel and try again.")
    except ImportError:
        return None, Book.failed(f"The {label} needs a component that is not on this PC yet. Close the app, run "
                                 "install.bat once (with internet), and start the app again.")
    except OSError:  # network or USB drive gone
        return None, Book.failed(f"The {label} cannot be reached right now. Check that its drive or network is "
                                 "connected; the app will try again.")
    except Exception:  # corrupt or half-saved file
        return None, Book.failed(f"The {label} could not be opened. It may be half-saved or damaged: "
                                 f"{fix}, and the app will try again.")


def load_book(path: Path | str, today: date | None = None, details_file: str = "") -> Book:
    """Load either layout:

    * the FollowUp workbook (Customers, Messages, Rules, Settings sheets in one file), or
    * the shop's own customer log (one table, one row per collection, e.g. 'FOLLOW UP.xlsx'). That file
      is only ever READ, never changed; Messages, Rules and Settings then live in the companion file
      'FollowUp Settings.xlsx' in the same folder (see `settings_file_for`).

    `today` (default: the PC's date) is only used to flag implausible dates in the shop's log.
    `details_file`: the customer-details (POS) file linked in the app; the setting details_file wins over it.
    """
    path = Path(path)
    hidden: set[str] = set()
    sheets, failed = _open(path, "data file", lambda p: _read_sheets(p, hidden))
    if failed:
        return failed
    assert sheets is not None
    if is_shop_log(path, sheets):
        return _load_shop_log(path, sheets, today or date.today(), details_file, hidden)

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

    setting_rows = table(sheets["settings"])[1]
    settings, setting_errors = parse_settings(setting_rows)
    if settings is None:
        return Book.failed(*setting_errors)

    def customers_for(date_columns: set[str], issues: list[Issue], due: Mapping[str, tuple[str, int]]) -> list[Customer]:
        return _parse_customers(c_rows, date_columns, settings, issues)

    return _assemble(sheets, settings, set(c_headers), customers_for, issues=_repeated_settings("Settings", setting_rows))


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
        name, text = norm_key(rec.get("name") or rec.get("when_it_is_sent") or ""), cell_text(rec.get("text"))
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
        if len(text) > LONG_MESSAGE:
            issues.append(Issue("warning", f"Messages row {number} ({name})", f"Shorten this message if you can: it is "
                                f"{len(text):,} characters long, and long messages are rarely read. It is still sent"))

    rules: list[Rule] = []
    seen_rules: set[str] = set()
    for number, rec in r_rows:
        rule = _parse_rule(number, rec, set(c_headers), messages, seen_rules, issues, settings.extra,
                           shop_file=settings_file is not None)
        if rule is not None:
            rules.append(rule)

    series = {norm_key(rec["id"]): norm_key(rec.get("series") or "") or norm_key(rec["id"])
              for _, rec in r_rows if rec.get("id")}   # every row, even a switched-off rule: its history still counts
    due = {r.due_column: (r.date_column, r.offset_days) for r in rules if r.due_column}
    date_columns = {r.date_column for r in rules} | set(due)
    customers = customers_for(date_columns, issues, due)
    customers = _apply_opt_out(sheets, customers, settings, issues)
    scheduled = _parse_scheduled_sheet(sheets.get("scheduled"), messages, customers, settings, issues)
    return Book(settings, tuple(customers), tuple(rules), messages, tuple(issues), (), tuple(scheduled),
                settings_file, series)


# ----------------------------------------------------------------------------- opt-out list (PDPA)

# Opt-out, Optout, OptOuts, Opted out, Opt-out (2), STOP list... but not 'Optical' or 'Stock'
_OPT_OUT_SHEET = re.compile(r"opt(ed)?_?outs?(_.*)?|stop(ped|s)?(_.*)?")


def _apply_opt_out(sheets: Mapping[str, list[list[Any]]], customers: list[Customer], settings: Settings,
                   issues: list[Issue]) -> list[Customer]:
    """The 'Opt-out' sheet: phone numbers that must never be messaged again.

    It lets the shop honour a 'stop' request without touching the customer data itself.
    """
    stopped = _opt_out_phones(sheets, settings.country_code, issues)
    if stopped is None:          # an unreadable opt-out list must never let opted-out people be messaged
        issues.append(Issue("error", "Opt-out sheet", "the opt-out list cannot be read, so NOBODY is messaged. There must "
                                                      "be a sheet named 'Opt-out' with the heading 'phone' in its first "
                                                      "row; put the name or the heading back"))
        return [replace(c, active=False) for c in customers]
    return [replace(c, active=False) if c.phone in stopped and c.active else c for c in customers]


def _opt_out_phones(sheets: Mapping[str, list[list[Any]]], country_code: str,
                    issues: list[Issue] | None = None) -> set[str] | None:
    """The numbers on the Opt-out sheet(s); None when the shop's settings file has no such sheet, or one has no 'phone' column
    (then nobody may be messaged: the list was probably renamed)."""
    found = [rows for name, rows in sheets.items() if _OPT_OUT_SHEET.fullmatch(name)]
    if not found:
        return set() if "customers" in sheets else None    # the starter workbook opts out in its required status column
    records: list[tuple[int, dict[str, Any]]] = []
    for rows in found:
        headers, part = table(rows)
        if rows and "phone" not in headers:
            return None
        records += part
    stopped: set[str] = set()
    for number, rec in records:
        if not cell_text(rec.get("phone")):
            continue
        phone = normalize_phone(rec.get("phone"), country_code)
        if phone is None:
            if issues is not None:
                issues.append(Issue("warning", f"Opt-out row {number}", "not a valid phone number; fix it so this "
                                                                        "customer is not messaged"))
        else:
            stopped.add(phone)
    return stopped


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
DETAILS_DEFAULTS = {             # the optional customer-details file (e.g. the shop's POS export) that gives birth dates
    "details_file": "",          # file name (same folder as the shop's file) or full path; blank = the file linked in the app
    "details_col_name": "ENAME",
    "details_col_phone": "HANDPHONE, CONTACT",   # several phone columns: a person is found under each number
    "details_col_ic": "NIDENTITY",   # MyKad number: its first 6 digits are the birth date (YYMMDD)
    "details_col_dob": "DOB",    # a typed birth date wins over the IC number
    "details_col_gender": "GENDER",  # optional: Mr./Ms. when there is no IC number
    "details_col_active": "ACTIVE",  # optional: rows marked inactive (N, No, 0, False, Inactive) are not used
}
LOG_DEFAULTS = {**LOG_COLUMN_DEFAULTS, **DETAILS_DEFAULTS, "child_item_types": "KID", "customer_sheet": "",
                "future_days_allowed": "60"}
PAUSED = "Follow-ups paused"     # `where` of the issue the window shows in its banner
BIRTHDAY = "birthday"            # the date column birthday rules use; filled in from the details file
PERSON_SALT = "followup-desk|person|"
OPTED_OUT_WORDS = {"opted_out", "opt_out", "optout", "stop", "inactive"}
ACTIVE_WORDS = {"active", "aktif", "ok"}   # any other word in STATUS also stops messages, with a warning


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


def _load_shop_log(path: Path, sheets: dict[str, list[list[Any]]], today: date, linked: str = "",
                   hidden: Collection[str] = ()) -> Book:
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
    # the hidden Advanced sheet first: a setting also typed on the Settings sheet wins
    advanced, shown = table(conf.get("advanced", []))[1], table(conf["settings"])[1]
    records = advanced + shown
    settings, setting_errors = parse_settings(records)
    if settings is None:
        for _, rec in records:                                    # name a setting the way the shop sees it
            if rec.get("what_to_set") and rec.get("setting"):
                setting_errors = [e.replace(f"'{rec['setting']}'", f"'{rec['what_to_set']}' ({rec['setting']})")
                                  for e in setting_errors]
        return Book.failed(*(f"{SETTINGS_FILE_NAME}: {e}" for e in setting_errors))

    def opt(key: str) -> str:
        return settings.extra.get(key) or LOG_DEFAULTS[key]

    cols = {k: norm_key(opt(k)) for k in LOG_COLUMN_DEFAULTS}
    wanted = (cols["col_date"], cols["col_name"], cols["col_phone"])
    sheet_name = norm_key(opt("customer_sheet"))
    candidates = [sheet_name] if sheet_name else list(sheets)
    # Every visible sheet with the headings is read (e.g. a new sheet started for a new year), unless
    # 'customer_sheet' names one. A hidden sheet (e.g. an old copy) only keeps its STOPs. Each sheet keeps its own heading row.
    found = []
    for name in candidates:
        rows = sheets.get(name)
        index = _find_header(rows, wanted) if rows else None
        if index is not None:
            headers = [norm_key(c) if c is not None else "" for c in rows[index]]
            found.append((name, rows, index, headers))
    put_away = [f for f in found if f[0] in hidden and not sheet_name]
    if put_away and len(put_away) == len(found):
        return Book.failed(f"The sheet with your customers ({put_away[0][0]}) is hidden, so nothing is sent. In Excel, "
                           "right-click any sheet tab, choose Unhide, and save the file.")
    found = [f for f in found if f not in put_away]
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
        stops: set[tuple[str, str]] = set()
        births = _own_birth_entries(found, cols, opt, settings.country_code, today, several, issues)
        details = _read_details(path.parent, opt, settings.country_code, today, issues, linked)
        for phone, entries in (details or {}).items():
            births.setdefault(phone, []).extend(entries)
        for name, rows, index, headers in put_away:
            skipped = _parse_log_rows(rows[index + 1:], index + 2, headers, cols, children, {cols["col_date"]}, settings,
                                      today, future_days, [], stops=stops)
            issues.append(Issue("warning", f"Customer file sheet '{name}'",
                                f"This sheet is hidden, so its {len(skipped):,} customer row(s) get no messages (a STOP on it "
                                "still counts). If they should, right-click a sheet tab in Excel and choose Unhide"))
        read: list[str] = []
        for position, (name, rows, index, headers) in enumerate(found):
            before = len(customers)
            customers += _parse_log_rows(
                rows[index + 1:], index + 2, headers, cols, children, (date_columns - {BIRTHDAY}) | {cols["col_date"]},
                settings, today, future_days, issues,
                label=f"Customer file sheet '{name}'" if several else "Customer file",
                row_id_prefix=f"{name}:" if position else "",    # the first sheet keeps its ROW ids
                due=due, titles={norm_key(c): cell_text(c) for c in rows[index] if c is not None},
                stops=stops, births=births)
            count = len(customers) - before
            read.append(f"{name} ({count:,} row{'' if count == 1 else 's'})")
        issues.append(Issue("info", "Customer file", "Sheets read: " + ", ".join(read)))
        customers = _stop_whole_person(customers, stops, issues)
        lost = details is None and bool(opt("details_file").strip().strip('"').strip() or linked.strip())
        stopped = _opt_out_phones(conf, settings.country_code)
        if details is not None or births:
            customers = _attach_birthdays(customers, births, cols["col_date"], cols["col_gender"], issues,
                                          stopped if stopped is not None else {c.phone for c in customers})
            _report_ages(customers, today, issues)
        if lost:       # ages are unknown: going on by ITEM TYPE alone would send children the adult message
            issues.append(Issue("error", PAUSED, "Follow-ups are paused: the customer details (POS) file cannot be used, so "
                                                 "the app cannot tell who is under 18. See the line about that file on the "
                                                 "Data check tab. To go on without it, unlink it (More menu, or clear "
                                                 "the setting details_file)"))
            return [replace(c, age_missing=c.born is None) for c in customers]    # nor who shares a name: numbers stay
        customers = _use_latest_number(customers, cols["col_date"], stopped or set(), issues)
        if details is not None or births:
            return customers
        if BIRTHDAY in date_columns:
            issues.append(Issue("info", "Birthday messages", f"A birthday rule is on, but the customer file has no "
                                                             f"{opt('details_col_ic')} (IC number) or "
                                                             f"{opt('details_col_dob')} column and the setting "
                                                             "details_file is blank and no details file is "
                                                             "linked in the app, so no birthday messages are sent"))
        return customers

    columns = {h for _, _, _, headers in found for h in headers if h} | {BIRTHDAY}
    return _assemble(conf, settings, columns, customers_for, settings_file=str(conf_path),
                     issues=_repeated_settings("Advanced", advanced) + _repeated_settings("Settings", shown))


class _RowDates:
    """Reads the date cells of one row of the shop's log: light, in-memory cleaning; the file is never changed.

    * DOC far in the future: an error, with a suggested year taken from the rows around it (never applied).
    * A typed follow-up date (a rule's due_column, e.g. 1ST FOLLOW UP) that is not a date, or not within
      the believable range (typed_window): listed, and DOC + offset is used instead.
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
            if base is not None:
                first, last = typed_window(base, fallback[1])
                if not first <= parsed <= last:
                    early = base <= parsed < first       # may be meant: say it, not only as a note
                    self.issues.append(Issue("warning" if early else "info", where,
                                             f"{self.title(column)} {parsed:%d %b %Y} is too {'early' if parsed < first else 'late'} "
                                             f"to be right, so {self.title(fallback[0])} + {fallback[1]} days is used "
                                             f"instead. The earliest date it can be is {first:%d %b %Y}"))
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
                    titles: Mapping[str, str] | None = None,
                    stops: set[tuple[str, str]] | None = None,
                    births: Mapping[str, list[tuple[str, date, str, bool]]] | None = None) -> list[Customer]:
    """One Customer per row (a row is one collection). Rows that only hold the table's pre-filled
    formulas (no date, name or number typed) are ignored. `label` names the sheet in reported issues.

    Light, in-memory cleaning only; the file itself is never changed. `due` maps a typed follow-up column
    (e.g. 1ST FOLLOW UP) to the date it falls back on (DOC + offset); `titles` gives headings as written.
    `stops` collects (phone, name) of every row whose STATUS stops messages, also rows skipped for another problem."""
    customers: list[Customer] = []
    groups: dict[tuple[str, date | None], list[int]] = {}
    kinds: dict[str, dict[Kind, list[int]]] = {}         # person -> kind -> row numbers (adult/child mix-ups)
    names: dict[str, str] = {}
    item_counts: Counter = Counter()                       # (ITEM TYPE, kind) -> rows
    countries: Counter = Counter()                         # country name -> rows
    unclear: dict[str, list[int]] = {}                     # unknown STATUS word -> row numbers
    doc_col = cols["col_date"]
    reader = _RowDates(doc_col, date_columns, due or {}, titles or {}, today, future_days, issues)
    errors = 0                                             # rows whose DOC, NAME and CONTACT NO are all Excel errors
    for number, row in enumerate(rows, start=first_row):
        rec = {h: v for h, v in zip(headers, row) if h}
        if not any(cell_text(rec.get(cols[k])) for k in ("col_date", "col_name", "col_phone")):
            errors += any(_EXCEL_ERROR.fullmatch(str(rec.get(cols[k]) or "").strip())
                          for k in ("col_date", "col_name", "col_phone"))
            continue
        name = " ".join(cell_text(rec.get(cols["col_name"])).split())     # a line break inside a cell is a space
        where = f"{label} row {number}" + (f" ({name})" if name else "")
        phone, note = read_phone(rec.get(cols["col_phone"]), settings.country_code)
        status = cell_text(rec.get(cols["col_status"]))
        active = not _bare(status) or norm_key(status) in ACTIVE_WORDS      # '-' counts as blank
        if not active:
            if stops is not None:
                stops.add((phone or "", spelled(name)))
            if norm_key(status) not in OPTED_OUT_WORDS:
                unclear.setdefault(status, []).append(number)
        if not name:
            issues.append(Issue("error", where, "Type the NAME. This row gets no messages until then"))
            continue
        if phone is None:
            issues.append(Issue("error", where, note or "Type a correct CONTACT NO: it is missing or not a valid "
                                                        "phone number. This row gets no messages until then"))
            continue
        if settings.country_code == "60" and malaysian_mobile_length_wrong(phone):
            issues.append(Issue("error", where, f"Correct the CONTACT NO: {mask_phone(phone)} has a digit too many or too few "
                                                "for a Malaysian mobile. This row gets no messages until then"))
            continue
        countries[COUNTRIES.get(country_of(phone) or "", ("other countries",))[0]] += 1
        if note:
            issues.append(Issue("warning", where, f"CONTACT NO {mask_phone(phone)} {note}"))
        if malaysian_landline(phone):
            issues.append(Issue("warning", where, f"Type a mobile number if there is one: {mask_phone(phone)} looks like a "
                                                  "landline, so WhatsApp will probably not reach it"))
        if re.fullmatch(r"[\d.\s]+", name):
            issues.append(Issue("warning", where, f"NAME looks like a number ('{name}'); it is used as written"))
        if len(name) > LONG_NAME:
            issues.append(Issue("warning", where, _long_name(name)))

        if not cell_text(rec.get(doc_col)):
            issues.append(Issue("warning", where, f"Type the {reader.title(doc_col)}: it is empty. This row gets no "
                                                  "messages until then"))
        dates = reader.read(rec, number, where)

        item_type = cell_text(rec.get(cols["col_item_type"]))
        item_key = norm_key(item_type)                    # 'containing KID': KID, KIDS, KID SV, SV/KID
        kind = Kind.CHILD if any(t in item_key for t in children) else Kind.ADULT
        item_counts[(item_type.upper(), kind)] += 1
        marked = cell_text(rec.get(cols["col_customer_type"]))
        kind_typed = False
        if marked:                                        # optional column: the shop's own word wins
            mark_key = norm_key(marked)
            kind_typed = True
            if mark_key in ADULT_WORDS:
                kind = Kind.ADULT
            elif mark_key in CHILD_WORDS or mark_key in children:     # whole word: 'NOT KID' is not a child
                kind = Kind.CHILD
            else:
                kind_typed = False
                issues.append(Issue("warning", where, f"CUSTOMER TYPE '{marked[:30]}' is not ADULT or KID; "
                                                      "the birth date or ITEM TYPE is used instead"))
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
            active=active, text=text, dates=dates, person=person, kind_typed=kind_typed,
        ))
    reader.finish()
    for word, numbers in unclear.items():
        issues.append(Issue("warning", f"{label} STATUS '{word[:30]}'",
                            f"The app does not know this word, so to be safe the customers on row(s) "
                            f"{', '.join(map(str, numbers[:6]))}{' and more' if len(numbers) > 6 else ''} get no messages. "
                            "If they may be messaged, clear the cell or type Active; if not, type Stop"))
    if errors:
        issues.append(Issue("warning", label, f"{errors:,} rows have only Excel errors (such as #N/A) in DOC, NAME and "
                                              "CONTACT NO, so they are skipped. Fix the formulas or type the values"))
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
                                f"adult on row(s) {', '.join(map(str, adult[:3]))}, so both kinds of message apply "
                                "(unless a birth date is known: then the age decides). "
                                "If one is wrong, correct ITEM TYPE (or type ADULT or KID in a CUSTOMER TYPE column)"))
    if item_counts:
        shown = sorted(item_counts.items(), key=lambda kv: (-kv[1], kv[0][0]))
        parts = [f"{item or '(blank)'} {count:,}" + (" (child)" if kind is Kind.CHILD else "")
                 for (item, kind), count in shown[:12]]
        more = f" and {len(shown) - 12} more" if len(shown) > 12 else ""
        issues.append(Issue("info", f"{label} ITEM TYPE",
                            "Item types read: " + ", ".join(parts) + more + ". Those marked (child) get the children's "
                            "messages when no birth date is known; change which words count as a child in the setting child_item_types"))
    if set(countries) - {"Malaysia"}:
        issues.append(Issue("info", f"{label} CONTACT NO", "Phone numbers read: " + ", ".join(
            f"{name} {count:,}" for name, count in countries.most_common())))
    return _merge_name_typos(customers, doc_col, groups, names, label, issues, births or {})


def _stop_whole_person(customers: list[Customer], stops: set[tuple[str, str]], issues: list[Issue]) -> list[Customer]:
    """A STOP in STATUS on one row stops every row with that number, and every row with that name on another number.
    The same name can be somebody else, so those are listed: a missed message can be fixed, one after a STOP cannot."""
    phones, names = {p for p, _ in stops if p}, {n for _, n in stops if n}
    out, other_numbers = [], {}
    for c in customers:
        if c.active and (c.phone in phones or spelled(c.name) in names):
            if c.phone not in phones:
                other_numbers[(c.name, c.phone)] = None
            c = replace(c, active=False)
        out.append(c)
    for name, phone in other_numbers:
        issues.append(Issue("warning", f"STATUS ({name})", f"This name has a STOP on another row, so {mask_phone(phone)} "
                                                           "gets no messages either. If it is a different person, make "
                                                           "the two names different (e.g. add a second name)"))
    return out


NAME_TYPO_RATIO = 0.85   # 'ALI B ABU' / 'ALI BIN ABU' score 0.90; a couple sharing a phone scored 0.67 or less in the shop's file


def _merge_name_typos(customers: list[Customer], doc_col: str, groups: Mapping[tuple[str, date | None], list[int]],
                      names: Mapping[str, str], label: str, issues: list[Issue],
                      births: Mapping[str, list[tuple[str, date, str, bool]]]) -> list[Customer]:
    """Two adults, or two children, with the same number and DOC whose names differ only by a typo would be two people
    and get the same message twice. Treat them as one person (the smaller key, so row order never changes who it is) and
    say so. Clearly different names on one number (a couple sharing a phone), and names with different known birth
    dates (a brother and sister), stay two people."""
    def born(phone: str, person: str) -> set[date]:
        return {d for name, d, _, _ in births.get(phone, ()) if _bare(name) == _bare(names[person])}

    by_visit: dict[tuple[Kind, str, date | None], set[str]] = {}
    for c in customers:
        by_visit.setdefault((c.kind, c.phone, c.dates.get(doc_col)), set()).add(c.person)
    alias: dict[tuple[Kind, str], str] = {}
    for (kind, phone, doc), people in by_visit.items():
        ordered = sorted(people)
        for i, person in enumerate(ordered):
            for earlier in ordered[:i]:
                a, b = born(phone, person), born(phone, earlier)
                if similar(names[person], names[earlier]) and not (a and b and not a & b):
                    alias[kind, person] = alias.get((kind, earlier), earlier)
                    rows = sorted(groups.get((earlier, doc), []) + groups.get((person, doc), []))
                    issues.append(Issue("warning", f"{label} rows {', '.join(map(str, rows[:6]))} "
                                                   f"({names[earlier]} / {names[person]})",
                                        "Same number and DOC, and the names differ only slightly, so they are treated "
                                        "as one person and messaged once. If it is a typo, correct the name; if they "
                                        "really are two people, make the names clearly different"))
                    break
    if not alias:
        return customers
    known: dict[tuple[Kind, str], list[str]] = {}       # the key used -> every key it stands for: a typo row added later
    for (kind, person), used in sorted(alias.items()):  # can change the key used, and must not repeat what was sent
        known.setdefault((kind, used), [used]).append(person)
    out = []
    for c in customers:
        used = alias.get((c.kind, c.person), c.person)
        out.append(replace(c, person=used, people=tuple(known[c.kind, used])) if (c.kind, used) in known else c)
    return out


def _use_latest_number(customers: list[Customer], doc_col: str, stopped: set[str], issues: list[Issue]) -> list[Customer]:
    """The same name on several numbers is one customer who changed number (owner's decision, 22 Dec 2026): every message
    goes to the number of the latest collection, once. Different known birth dates prove they are different people: those
    keep their own numbers, and so does a row of that name with no birth date (nobody can tell whose it is).
    The ledger identities stay as they were, so nothing already sent is repeated. A STOP on any of the numbers stops all."""
    by_name: dict[str, set[str]] = {}
    rows_of: dict[str, list[int]] = {}
    born: dict[str, date] = {}
    for i, c in enumerate(customers):
        by_name.setdefault(spelled(c.name), set()).add(c.person)
        rows_of.setdefault(c.person, []).append(i)
        if c.born or c.dates.get(BIRTHDAY):
            born[c.person] = c.born or c.dates[BIRTHDAY]
    out = list(customers)
    for name, people in by_name.items():
        if len({customers[i].phone for p in people for i in rows_of[p]}) < 2:
            continue
        where, dates = f"Customer file ({name})", {born[p] for p in people if p in born}
        groups = [people] if len(dates) < 2 else [{p for p in people if born.get(p) == d} for d in dates]
        if len(dates) > 1:
            issues.append(Issue("info", where, "The same name has different birth dates, so these are different people "
                                               "and each keeps their own number"))
        for group in groups:
            rows = sorted(i for p in group for i in rows_of[p])
            phones = {customers[i].phone for i in rows}
            if len(phones) < 2:
                continue
            latest = customers[max(rows, key=lambda i: (customers[i].dates.get(doc_col) or date.min, i))]
            stop = bool(phones & stopped) or not all(customers[i].active for i in rows)
            keys = sorted({k for i in rows for k in (customers[i].people or (customers[i].key,))})
            for i in rows:
                c = customers[i]
                out[i] = replace(c, phone=latest.phone, active=c.active and not stop,
                                 people=tuple(dict.fromkeys([c.key, *keys])))
            proven = all(p in born for p in group)
            text = ("One of this customer's numbers asked to stop, so none of them gets messages" if stop else
                    f"This name is on {len(phones)} numbers, so every message goes to the latest one, {mask_phone(latest.phone)}")
            issues.append(Issue("info" if proven else "warning", where, text + ("" if proven else
                                ". If they are different people, make the names different (e.g. add a second name)")))
    return out


def spelled(name: str) -> str:
    return re.sub(r"\s+", " ", name).strip().upper()


def _bare(name: str) -> str:
    """The name without spaces, punctuation or case: 'Tan, Mei-Ling' = 'TAN MEILING'. Letters of any script are kept."""
    return re.sub(r"[\W_]+", "", name).upper()


def similar(a: str, b: str) -> bool:
    return SequenceMatcher(None, spelled(a), spelled(b)).ratio() >= NAME_TYPO_RATIO


# ----------------------------------------------------------------------------- birthdays (customer-details file)

def _ic_digits(raw: Any) -> str | None:
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        if isinstance(raw, float) and not math.isfinite(raw):
            return None
        digits = f"{int(raw):012d}"                       # Excel stored it as a number and dropped a leading 0
    else:
        digits = re.sub(r"[\s-]", "", cell_text(raw))
    return digits if re.fullmatch(r"\d{12}", digits) else None


def sex_from_ic(raw: Any) -> str:
    """'M' or 'F' from the last digit of a MyKad number (odd = male); '' when there is no 12-digit number."""
    digits = _ic_digits(raw)
    return "" if digits is None else ("M" if int(digits[-1]) % 2 else "F")


def dob_from_ic(raw: Any, today: date) -> date | None:
    """Birth date from a Malaysian MyKad number (YYMMDD-PB-NNNN). None for an old IC, a passport or a typo.
    shortcut: someone aged 100+ reads as born this century; harmless, a birthday only needs the day and month."""
    digits = _ic_digits(raw)
    if digits is None:
        return None
    yy, mm, dd = int(digits[:2]), int(digits[2:4]), int(digits[4:6])
    for year in (2000 + yy, 1900 + yy):
        try:
            born = date(year, mm, dd)
        except ValueError:
            continue
        if born <= today:
            return born
    return None


DETAILS_SYNONYMS = {       # common headings per role, compared with norm_key; the configured heading always wins
    "name": ("name", "customer", "customer_name", "cust_name", "full_name", "nama", "ename", "english_name"),
    "phone": ("contact_no", "contact", "contact_number", "phone", "phone_no", "phone_number", "mobile", "mobile_no",
              "hp", "hp_no", "h_p", "h_p_no", "handphone", "tel", "tel_no", "telephone", "no_tel"),
    "ic": ("ic", "ic_no", "nric", "nric_no", "mykad", "mykad_no", "ic_number", "no_ic", "new_ic", "new_ic_no",
           "nidentity", "new_identity"),
    "dob": ("dob", "date_of_birth", "birth_date", "birthdate", "birthday", "tarikh_lahir"),
    "gender": ("gender", "sex", "jantina"),                 # optional
    "active": ("active", "is_active"),                       # optional
}
INACTIVE_WORDS = {"n", "no", "0", "false", "inactive", "tidak"}
DETAILS_TYPES = (".xls", ".xlsx", ".xlsm")


def _wanted(opt: Any, role: str) -> tuple[str, ...]:
    """The heading(s) typed in the setting details_col_<role>; several may be separated by commas."""
    return tuple(k for k in (norm_key(part) for part in re.split(r"[,;]", opt(f"details_col_{role}"))) if k)
_SLASH_DATE = re.compile(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})")


def _details_heading(headers: list[str], configured: tuple[str, ...], role: str) -> list[str]:
    """The heading(s) that could be this role: the configured ones present, else the common synonyms present."""
    return [k for k in configured if k in headers] or [s for s in DETAILS_SYNONYMS[role] if s in headers]


def _details_heading_row(sheets: Mapping[str, list[list[Any]]], want: Mapping[str, tuple[str, ...]]):
    """(rows, index, headers, candidates) of the first row in the first 10 of any sheet with a name, a phone and an
    IC or DOB column; None when there is none."""
    for rows in sheets.values():
        for index, row in enumerate(rows[:10]):
            headers = [norm_key(c) if c is not None else "" for c in row]
            cands = {role: _details_heading(headers, want[role], role) for role in DETAILS_SYNONYMS}
            if cands["name"] and cands["phone"] and (cands["ic"] or cands["dob"]):
                return rows, index, headers, cands
    return None


def _slash_parts(raw: Any) -> tuple[int, int, int] | None:
    match = _SLASH_DATE.fullmatch(raw.strip()) if isinstance(raw, str) else None
    return (int(match[1]), int(match[2]), int(match[3])) if match else None


def _dob_order(values: list[Any]) -> str | None:
    """'dmy' or 'mdy' when the column's text dates prove one order (a first part above 12 is a day, a second is a month).
    None when there is no such evidence or it conflicts."""
    parts = [p for p in map(_slash_parts, values) if p]
    day_first = any(a > 12 for a, _, _ in parts)
    month_first = any(b > 12 for _, b, _ in parts)
    if day_first != month_first:
        return "dmy" if day_first else "mdy"
    return None


def _month_name_dob(raw: Any, today: date) -> date | None:
    """A text date such as 14-Oct-90 (how the POS writes it) or 14-Oct-1990; None for anything else.
    A two-digit year that would be in the future means 19xx."""
    for fmt in ("%d-%b-%y", "%d-%b-%Y"):
        try:
            born = datetime.strptime(cell_text(raw), fmt).date()
        except ValueError:
            continue
        return born.replace(year=born.year - 100) if fmt.endswith("y") and born > today else born
    return None


def _typed_dob(raw: Any, order: str | None, today: date) -> tuple[date | None, bool]:
    """(birth date, ambiguous) for a DOB cell. An ambiguous text date (both parts 12 or less, different, order unproven)
    gives (None, True): it is not used. Raises ValueError for a cell that is not a date."""
    parts = _slash_parts(raw)
    if parts is None:
        return _month_name_dob(raw, today) or parse_date(raw), False
    a, b, year = parts
    if a > 12:
        day, month = a, b
    elif b > 12 or order == "mdy":
        day, month = b, a
    elif order == "dmy" or a == b:
        day, month = a, b
    else:
        return None, True
    try:
        born = date(year, month, day)
    except ValueError as e:
        raise ValueError(f"not a valid date: {raw!r}") from e
    return parse_date(born), False


def _read_details(folder: Path, opt: Any, country_code: str, today: date, issues: list[Issue],
                  linked: str = "") -> dict[str, list[tuple[str, date, str, bool]]] | None:
    """The optional customer-details file: phone -> [(name, birth date, sex, active)]. Read from a copy and never changed, like the
    shop's file. A problem here switches birthday messages off and pauses follow-ups (listed in Data check).
    Two ways to link it: the setting details_file (a name in the shop's folder, or a full path), or the file picked
    in the app (`linked`, kept on this PC). The setting wins when both are there.
    The IC number is used for the birth date and sex only and is never kept; other columns are never used."""
    typed = opt("details_file").strip().strip('"').strip()    # Windows 'Copy as path' adds quotes
    file_name = typed or linked.strip()
    if not file_name:
        return None
    where = "Birthday messages"
    source = "the setting details_file" if typed else "the file linked in the app"
    issues.append(Issue("info", where, f"Customer details file: '{Path(file_name).name}' (from {source})"
                        + ("; the file linked in the app is not used while details_file is filled in"
                           if typed and linked.strip() else "")))
    if os.path.isdir(folder / file_name):                  # unlike Path.is_dir, never raises when a network drive is gone
        issues.append(Issue("error", where, f"details_file '{file_name}' is a folder, not a file. Type the file's name, "
                                            "e.g. Customer Details.xlsx. Birthday messages are off until then."))
        return None
    if Path(file_name).suffix.lower() not in DETAILS_TYPES:
        issues.append(Issue("error", where, f"'{Path(file_name).name}' is not an Excel file (.xls or .xlsx). Open it in "
                                            "Excel, choose File > Save As > 'Excel Workbook (*.xlsx)', and link that "
                                            "file. Birthday messages are off until then."))
        return None
    sheets, failed = _open(folder / file_name, f"customer details file '{Path(file_name).name}'", _read_details_sheets,
                           "export it again from your sales (POS) system")
    if failed:
        issues.append(Issue("error", where, failed.fatal[0] + " Birthday messages are off until it can be read."))
        return None
    assert sheets is not None
    want = {role: _wanted(opt, role) for role in DETAILS_SYNONYMS}
    located = _details_heading_row(sheets, want)
    if located is None:
        issues.append(Issue("error", where, f"'{Path(file_name).name}' has no heading row with {opt('details_col_name')}, "
                                            f"{opt('details_col_phone')} and {opt('details_col_ic')} or "
                                            f"{opt('details_col_dob')}. Common headings such as CUSTOMER, MOBILE, NRIC "
                                            "or DATE OF BIRTH are recognised too. Birthday messages are off. Type the "
                                            "file's own headings in the settings details_col_name, details_col_phone, "
                                            f"details_col_ic and details_col_dob in '{SETTINGS_FILE_NAME}'"))
        return None
    rows, index, headers, cands = located
    for role, found in cands.items():
        if len(found) > 1 and role != "phone":                # several phone columns are all used
            titles = {norm_key(c): cell_text(c) for c in rows[index] if c is not None}
            issues.append(Issue("error", where, f"'{Path(file_name).name}' has more than one column that could be the {role} "
                                                f"({' or '.join(titles[h] for h in found)}). Type the one to use in the "
                                                f"setting details_col_{role} in '{SETTINGS_FILE_NAME}'. Birthday "
                                                "messages are off until then."))
            return None
    col = {role: found[0] if found else "" for role, found in cands.items()}
    col["phone"] = cands["phone"]
    records = [{h: v for h, v in zip(headers, row) if h} for row in rows[index + 1:]]
    entries, summary = _birth_entries(
        records, col, lambda raw: normalize_phone(raw, country_code) if cell_text(raw) else None, today)
    issues.append(Issue("info", where, f"'{Path(file_name).name}': {summary}"))
    return entries


def _birth_entries(records: list[Mapping[str, Any]], col: Mapping[str, str], phone_of: Any,
                   today: date) -> tuple[dict[str, list[tuple[str, date, str, bool]]], str]:
    """(phone -> [(name, birth date, sex, active)], plain-English counts) from rows with a name, a phone and an IC number
    (MyKad YYMMDD-PB-NNNN) or date-of-birth column. `col` maps name/ic/dob/gender/active to a heading ('' = no column)
    and phone to a list of headings: a row with two numbers is found under both (the name must still match)."""
    order = _dob_order([rec.get(col["dob"]) for rec in records])
    found: dict[str, list[tuple[str, date, str, bool]]] = {}
    read = no_date = clash = unclear = no_phone = inactive = 0
    for rec in records:
        name = cell_text(rec.get(col["name"]))
        phones = list(dict.fromkeys(p for p in (phone_of(rec.get(h)) for h in col["phone"]) if p is not None))
        if not name or not phones:
            no_phone += bool(name)
            continue
        active = not (col.get("active") and norm_key(cell_text(rec.get(col["active"]))) in INACTIVE_WORDS)
        inactive += not active
        try:
            typed, ambiguous = _typed_dob(rec.get(col["dob"]), order, today)
        except ValueError:
            typed, ambiguous = None, False
        unclear += ambiguous
        if typed and typed > today:
            typed = None                                  # a birth date in the future is a typo: the IC decides
        from_ic = dob_from_ic(rec.get(col["ic"]), today)
        if typed and from_ic and (typed.month, typed.day) != (from_ic.month, from_ic.day):
            clash += active                                    # which one is right is unknown: no wish rather than a wrong one
            continue
        born = typed or from_ic
        if born is None or born > today:
            no_date += active
            continue
        sex = sex_from_ic(rec.get(col["ic"])) if from_ic else ""    # the IC wins over a typed gender
        if not sex and col.get("gender"):
            sex = {"Mr.": "M", "Ms.": "F"}.get(title_for(cell_text(rec.get(col["gender"]))), "")
        for phone in phones:
            found.setdefault(phone, []).append((name, born, sex, active))
        read += active
    return found, (f"{read:,} birth dates read"
                        + (f"; {no_date:,} rows without a usable IC number or date of birth" if no_date else "")
                        + (f"; {no_phone:,} rows without a usable phone number" if no_phone else "")
                        + (f"; {inactive:,} rows marked inactive were not used for birthdays (only for the age)" if inactive else "")
                        + (f"; {clash:,} rows where the date of birth and the IC number disagree (no birthday "
                           "message for them until one is corrected)" if clash else "")
                        + (f"; {unclear:,} dates of birth such as 03/04/1990 could be day/month or month/day, so the IC "
                           "number was used or no birthday is sent; type them as Excel dates to fix" if unclear else ""))


def _report_ages(customers: list[Customer], today: date, issues: list[Issue]) -> None:
    """Say where the age (18 or over = adult) overrules ITEM TYPE."""
    young = {c.person for c in customers if c.born and c.kind is Kind.ADULT and c.kind_on(today) is Kind.CHILD}
    grown = {c.person: c.name for c in customers if c.born and c.kind is Kind.CHILD and c.kind_on(today) is Kind.ADULT}
    if young:
        issues.append(Issue("info", "Adult or child", f"{len(young):,} customers are under 18 today although ITEM TYPE does not "
                                                      "say KID. Messages due before their 18th birthday are the children's"))
    if grown:
        names = ", ".join(list(grown.values())[:6]) + (" and more" if len(grown) > 6 else "")
        issues.append(Issue("warning", "Adult or child", f"ITEM TYPE says KID, but these customers are 18 or over, so they get "
                                                         f"the adult messages: {names}. If it is a child's order under a "
                                                         "parent's name, type the child's name, or KID in a CUSTOMER TYPE column"))


def _own_birth_entries(found: list, cols: Mapping[str, str], opt: Any, country_code: str, today: date,
                       several: bool, issues: list[Issue]) -> dict[str, list[tuple[str, date, str, bool]]]:
    """Birth dates from an optional IC number (or DOB) column in the shop's own customer file, read like the details
    file's. No such column: nothing, and nothing is said."""
    births: dict[str, list[tuple[str, date, str, bool]]] = {}
    for sheet, rows, index, headers in found:
        label = f"Customer file sheet '{sheet}'" if several else "Customer file"
        col = {"name": cols["col_name"], "phone": [cols["col_phone"]]}
        for role in ("ic", "dob"):
            cands = _details_heading(headers, _wanted(opt, role), role)
            if len(cands) > 1:
                titles = {norm_key(c): cell_text(c) for c in rows[index] if c is not None}
                issues.append(Issue("error", f"Birthday messages ({label})",
                                    f"More than one column could be the {'IC number' if role == 'ic' else 'date of birth'} "
                                    f"({' or '.join(titles[h] for h in cands)}), so it is not used. Type the one to use "
                                    f"in the setting details_col_{role} in '{SETTINGS_FILE_NAME}'"))
                cands = []
            col[role] = cands[0] if cands else ""
        if not (col["ic"] or col["dob"]):
            continue
        records = [{h: v for h, v in zip(headers, row) if h} for row in rows[index + 1:]]
        entries, summary = _birth_entries(records, col, lambda raw: read_phone(raw, country_code)[0], today)
        issues.append(Issue("info", f"Birthday messages ({label})", summary))
        for phone, got in entries.items():
            births.setdefault(phone, []).extend(got)
    return births


def _attach_birthdays(customers: list[Customer], details: Mapping[str, list[tuple[str, date, str, bool]]], doc_col: str,
                      gender_col: str, issues: list[Issue], stopped: set[str] = frozenset()) -> list[Customer]:
    """Give each person in the shop's file their birth date, for the birthday rules and for their age (adult or child).

    Match: same phone and the same name (ignoring spaces, case and punctuation). Not 'similar' as for typos: a mother
    and daughter on one phone can be one letter apart (TAN MEI LING / TAN MEI LIN). Several birth dates = no wish, listed.
    Once a year: people with the same birth date and the same phone or the same name are one person. The date goes on
    their most recent row only and their wish is counted once for all their names and numbers, so a name spelled two ways,
    or repeated order rows, get one wish. The age (`born`) goes on every row dated on or after the birth date.
    Gender: when every matched entry's IC gives the same sex, a blank GENDER on an adult's rows is read from it (Mr./Ms.)."""
    people: dict[str, list[int]] = {}
    for i, c in enumerate(customers):
        people.setdefault(c.person, []).append(i)
    born: dict[str, date] = {}
    not_found = gendered = other_name = 0
    for person, rows in people.items():
        names = {customers[i].name for i in rows}
        phone = customers[rows[0]].phone
        mine = {_bare(n) for n in names} - {""}
        matched = [e for e in details.get(phone, ()) if _bare(e[0]) in mine]
        dates = {d for _, d, _, active in matched if active}
        ages = dates or {d for _, d, _, _ in matched}                  # an inactive entry still tells the age
        age = next(iter(ages)) if len(ages) == 1 else None
        sexes = {s for _, _, s, active in matched if active}
        title = title_for(sexes.pop()) if len(sexes) == 1 else ""      # '' (blank sex) gives no title
        titled = False
        for i in rows:
            c = customers[i]
            if age and not c.kind_typed and age <= (c.dates.get(doc_col) or age):
                c = customers[i] = replace(c, born=age)
                if c.kind is Kind.CHILD and not c.text.get("title"):   # typed KID; used only once they are 18
                    c = customers[i] = replace(c, text={**c.text, "title": title_for(c.text.get(gender_col, ""))})
            if title and (c.kind is Kind.ADULT or c.born) and not c.text.get("title") and not c.text.get(gender_col):
                customers[i] = replace(c, text={**c.text, "title": title})
                titled = True
        gendered += titled
        if len(dates) == 1:
            born[person] = dates.pop()
        elif dates:
            issues.append(Issue("warning", f"Birthday messages ({customers[rows[0]].name})",
                                f"{len(dates)} different birth dates (IC number or date of birth) for this name and number "
                                f"({mask_phone(phone)}), so no birthday message is sent and ITEM TYPE decides adult or child. Correct the wrong one in the "
                                "customer file or the details file"))
        else:
            not_found += 1
            other_name += bool(details.get(phone))
    parent = {p: p for p in born}

    def root(p: str) -> str:
        while parent[p] != p:
            p = parent[p]
        return p
    first: dict[tuple[str, str, date], str] = {}
    for p in sorted(born):
        c = customers[people[p][0]]
        for key in (("phone", c.phone, born[p]), ("name", spelled(c.name), born[p])):
            if key in first:
                parent[root(p)] = root(first[key])
            else:
                first[key] = p
    groups: dict[str, list[str]] = {}
    for p in sorted(born):
        groups.setdefault(root(p), []).append(p)
    out = list(customers)
    for members in groups.values():
        rows = [i for p in members for i in people[p]]
        phones = sorted({customers[i].phone for i in rows})
        if not all(customers[i].active for i in rows) or stopped & set(phones):
            continue                                      # stopped on any of their rows or numbers: no birthday wish
        dob = born[members[0]]
        carrier = max(rows, key=lambda i: (customers[i].dates.get(doc_col) or date.min, i))
        first_seen = min(rows, key=lambda i: (customers[i].dates.get(doc_col) or date.max, i))
        c = customers[carrier]
        # the EARLIEST collection's key first: a new row (a later DOC) never changes it
        out[carrier] = replace(c, dates={**c.dates, BIRTHDAY: dob}, yearly_people=tuple(dict.fromkeys(
            [customers[first_seen].key] + sorted(customers[i].key for i in rows))))
        if len(phones) > 1:
            issues.append(Issue("info", f"Birthday messages ({c.name})",
                                f"The same person (same name and birth date) is on {len(phones)} numbers; the "
                                f"birthday message goes once, to {mask_phone(c.phone)} (the latest collection)"))
    issues.append(Issue("info", "Birthday messages", f"{len(born):,} customers matched to a birth date"
                        + (f"; {not_found:,} have no IC number or date of birth (same number and the same name) in the "
                           "customer file or the details file, so they get no birthday message" if not_found else "")
                        + (f"; {other_name:,} of them have their number in the details file but under a different "
                           "name (names must be the same, ignoring spaces, case and punctuation)" if other_name else "")))
    if gendered:
        issues.append(Issue("info", "Birthday messages", f"{gendered:,} adults with a blank GENDER are greeted "
                                                              "Mr./Ms. from the details (IC number or gender)"))
    return out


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
    seen: set[str] = set()
    out: list[Scheduled] = []
    for number, rec in records:
        item = _parse_scheduled(number, rec, messages, customers, settings, seen, issues)
        if item is not None:
            out.append(item)
            people = len({c.key for c in customers if c.eligible
                          and c.in_audience(item.audience, item.send_on)
                          and item.includes(c)})
            most = settings.max_per_day * (item.grace_days + 1)
            if people > most:
                issues.append(Issue("warning", f"Scheduled row {number} ({item.id})",
                                    f"this message is for {people:,} people, but at most {most:,} can be sent in time "
                                    f"({settings.max_per_day} a day, {item.grace_days + 1} day(s)); the rest go to the "
                                    "Missed tab. Choose fewer people in customer_ids, or raise grace_days to "
                                    f"{-(-people // settings.max_per_day) - 1} or more"))
    return out


def _parse_scheduled(number: int, rec: dict[str, Any], messages: Mapping[str, str], customers: list[Customer],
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
    who = cell_text(rec.get("customer_ids")).strip()
    count = re.fullmatch(r"latest\s+([1-9]\d*)", who, re.IGNORECASE)
    if who.lower().startswith("latest") and not count:
        problems.append("to send to your latest customers, type only the word latest and how many in 'customer_ids', "
                        "for example: latest 300")
    wanted = frozenset() if count else frozenset(p for p in re.split(r"[,;\s]+", who) if p)
    if problems or audience is None or send_on is None:
        issues.append(Issue("error", where, "; ".join(problems) + "; this row is off"))
        return None
    latest = None
    if count:
        latest = _latest_customers(customers, norm_key(settings.extra.get("col_date") or LOG_COLUMN_DEFAULTS["col_date"]),
                                   int(count[1]), audience, send_on)
        if not latest:
            issues.append(Issue("warning", where, f"no customers with a collection date up to {send_on:%d %b %Y} were found, "
                                                  "so nobody gets this message"))
    unknown = sorted(wanted - {c.id for c in customers})
    if unknown:
        issues.append(Issue("warning", where, "customer_ids not found (or skipped): " + ", ".join(unknown)))
    return Scheduled(item_id, cell_text(rec.get("name")) or item_id, audience, send_on, send_at, grace,
                     message, wanted, latest)


def _latest_customers(customers: list[Customer], doc_col: str, count: int, audience: Audience, on: date) -> frozenset[str]:
    """Every identity of the `count` customers with the newest collections up to `on`. The group is fixed on that date and
    counts stopped customers too, so it does not take in more people while the message is going out."""
    newest: dict[frozenset[str], date] = {}
    for c in customers:
        doc = c.dates.get(doc_col)
        if doc is not None and doc <= on and c.in_audience(audience, on):
            person = frozenset(c.people or (c.key,))
            newest[person] = max(doc, newest.get(person, doc))
    return frozenset().union(*sorted(newest, key=lambda p: (newest[p], min(p)), reverse=True)[:count])


def _long_name(name: str) -> str:
    return (f"Check the NAME: it is {len(name)} characters long, so it may hold more than a name. "
            "It is used as written")


def _repeated_settings(sheet: str, rows: list[tuple[int, dict[str, Any]]]) -> list[Issue]:
    """The same setting on several rows of one sheet: only one of them counts, so say which. A row the shop added has
    no hidden name, so its plain label is compared with the labels of the other rows."""
    hidden = {norm_key(rec["what_to_set"]): norm_key(rec["setting"]) for _, rec in rows
              if rec.get("setting") and rec.get("what_to_set")}
    found: dict[str, list[tuple[int, str, str]]] = {}
    for number, rec in rows:
        typed = norm_key(rec.get("setting") or rec.get("what_to_set") or "")
        if typed:
            label = cell_text(rec.get("what_to_set") or rec.get("setting"))
            found.setdefault(hidden.get(typed, typed), []).append((number, typed, label))
    return [Issue("warning", f"{sheet} sheet", f"'{same[0][2]}' is there {len(same)} times (rows "
                  f"{', '.join(str(n) for n, _, _ in same)}). Only row {max(n for n, typed, _ in same if typed == key)} is "
                  "used: type the right value there and delete the other row(s)")
            for key, same in found.items() if len(same) > 1]


def parse_settings(records: list[tuple[int, dict[str, Any]]]) -> tuple[Settings | None, list[str]]:
    raw: dict[str, Any] = {}
    for _, rec in records:
        key = norm_key(rec.get("setting") or rec.get("what_to_set") or "")    # a row the shop added has no hidden name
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
                messages: Mapping[str, str], seen: set[str], issues: list[Issue],
                switches: Mapping[str, str], shop_file: bool = False) -> Rule | None:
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
    switch = norm_key(rec.get("switch") or "")       # optional: the On/Off setting the shop uses for this rule
    if enabled and switch:
        typed = switches.get(switch, "")
        enabled = {"on": True, "off": False}.get(typed.lower(), parse_yes_no(typed))
        if enabled is None:
            issues.append(Issue("error", "Settings sheet", f"Pick On or Off for '{cell_text(rec.get('name')) or rule_id}' "
                                                           f"({switch}). It is not sent until then"))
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
        problems.append(f"message '{message}' was not found (or is empty, or has errors): see the Messages sheet")
    offset = _int(rec.get("offset_days"), 0, -1200, 1200, "offset_days", problems)
    if shop_file and offset < 0 and when not in YEARLY_RULES:
        problems.append("offset_days is below 0, but a follow-up cannot go out before the collection date")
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

        if len(name) > LONG_NAME:
            issues.append(Issue("warning", where, _long_name(name)))
        customers.append(Customer(
            id=cid, name=name, kind=kind, guardian=guardian, phone=phone or "",
            consent=consent, active=(status == "active"),
            text={k: cell_text(v) for k, v in rec.items()}, dates=dates,
        ))
    return customers
