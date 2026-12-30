"""Builds the client's Excel workbook (blank starter, or a demo with sample data)."""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation

from .domain import safe_date

CUSTOMER_COLUMNS = ["customer_id", "name", "type", "guardian_name", "phone", "birthday",
                    "first_visit_date", "last_checkup_date", "consent", "status"]
RULE_COLUMNS = ["id", "name", "enabled", "audience", "when", "date_column", "offset_days",
                "grace_days", "message", "series"]   # series: optional, see domain.Rule

RULES = [
    ["R1", "First visit follow-up (adults)", "Yes", "Adult", "Once", "first_visit_date", 3, 5, "followup_adult", "first_visit"],
    ["R2", "First visit follow-up (children, to guardian)", "Yes", "Child", "Once", "first_visit_date", 3, 5, "followup_child", "first_visit"],
    ["R3", "Check-up reminder (adults)", "Yes", "Adult", "Every time", "last_checkup_date", 365, 30, "checkup_adult", "checkup"],
    ["R4", "Check-up reminder (children, to guardian)", "Yes", "Child", "Every time", "last_checkup_date", 180, 30, "checkup_child", "checkup"],
    ["R5", "Birthday wishes + voucher (adults)", "Yes", "Adult", "Yearly", "birthday", 0, 2, "birthday_adult", "birthday"],
    ["R6", "Birthday wishes + voucher (children, to guardian)", "Yes", "Child", "Yearly", "birthday", 0, 2, "birthday_child", "birthday"],
]

SCHEDULED_COLUMNS = ["id", "name", "enabled", "send_date", "send_time", "audience", "customer_ids",
                     "grace_days", "message"]


def _scheduled_rows(today: date, demo: bool) -> list[list]:
    if demo:   # a targeted notice that is already due, so the demo shows the feature
        return [["S1", "Demo: notice to one customer", "Yes", today, "09:00", "All", "DEMO-1", 3, "announcement"]]
    return [["S1", "Example: shop notice to everyone (edit, then set enabled to Yes)", "No",
             today + timedelta(days=7), "09:00", "All", "", 3, "announcement"]]


MESSAGES = [
    ["followup_adult", "Hi {name}, thank you for visiting {shop_name}! We hope you are enjoying your new eyewear. "
                       "If you have any questions or need an adjustment, just reply to this message."],
    ["followup_child", "Hi {guardian_name}, thank you for bringing {name} to {shop_name}. We hope {name} is "
                       "comfortable with the new eyewear. If you have any questions, just reply to this message."],
    ["checkup_adult", "Hi {name}, it has been a while since your last eye check-up at {shop_name}. Regular "
                      "check-ups keep your vision healthy. Reply here to book a time that suits you."],
    ["checkup_child", "Hi {guardian_name}, it is time for {name}'s next eye check-up at {shop_name}. Children's "
                      "eyes change quickly, so regular check-ups matter. Reply here to book a time."],
    ["birthday_adult", "Happy birthday, {name}! From all of us at {shop_name}, here is a small gift: "
                       "{birthday_voucher}. We hope to see you soon."],
    ["announcement", "Hi {name}, a quick notice from {shop_name}: this is an example, edit this sentence before you switch the row on."],
    ["birthday_child", "Hi {guardian_name}, wishing {name} a very happy birthday from {shop_name}! "
                       "Here is a small gift: {birthday_voucher}."],
]

SETTINGS = [
    ["shop_name", "Your Shop Name", "Appears in messages as {shop_name}"],
    ["birthday_voucher", "show this message for 10% off any frame, valid for 30 days",
     "Appears in birthday messages as {birthday_voucher}"],
    ["timezone", "Asia/Kuala_Lumpur", "The shop's time zone. Keeps dates right even if the PC's time zone is wrong"],
    ["send_start", "09:00", "Messages are only sent from this time (HH:MM)"],
    ["send_end", "22:00", "...until this time"],
    ["max_per_day", 30, "Most messages sent in one day"],
    ["batch_size", 5, "Most messages per check (keeps sending gradual)"],
    ["gap_min_seconds", 30, "Shortest pause between two messages"],
    ["gap_max_seconds", 90, "Longest pause between two messages"],
    ["check_every_minutes", 5, "How often the app looks for messages that are due"],
    ["country_code", "60", "Added to numbers that start with 0 (60 = Malaysia)"],
    ["missed_visible_days", 30, "How long a missed message stays on the Missed tab"],
    ["start_date", "", "Optional. Nothing due before this date is sent. Blank = the day the app first ran"],
    ["shop_phone", "", "Optional. The shop's own WhatsApp number. Used for 'Send me a test' and a daily summary (counts only) in the last hour of sending. Blank = both off"],
    ["approve_first_day", "Yes", "Yes = until the first message has really gone out, each day's messages wait until you click 'Approve today's messages'; another customer file asks again. No = send without asking"],
]

HELP = [
    "HOW THIS FILE WORKS",
    "",
    "Customers: one row per customer. Add as many columns as you like; any column can be used in a message as {column_name}.",
    "  - For a child, put the GUARDIAN's phone number in 'phone'. Messages are addressed to the guardian.",
    "  - Messages are only ever sent when consent is Yes and status is Active. To stop messaging someone, set status to Opted-out.",
    "  - Fill in dates as real dates (e.g. 2026-10-14). Update last_checkup_date after each check-up.",
    "Messages: your pre-typed messages. Edit the text freely. Placeholders in {curly brackets} are replaced for each customer.",
    "  - A typo such as {nmae} is caught when the file is loaded and that message will not be sent.",
    "Rules: when each message is sent. Do NOT change the 'id' or 'series' columns (they are how the app remembers what was sent).",
    "  - series: rules with the same series are ONE message (adult and kids' wording). A customer gets only one of them per",
    "    date, even if 'type' is corrected after it was sent.",
    "  - when = Once: one message per customer, ever (e.g. first visit).",
    "  - when = Every time: one message each time the date changes (e.g. after every check-up).",
    "  - when = Yearly: one message every year on the date (e.g. birthday).",
    "  - offset_days: days after the date (use a negative number for days before).",
    "  - grace_days: if the PC was off, a message is still sent up to this many days late. After that it appears on the Missed tab.",
    "Scheduled: a message sent on a date and time YOU choose (e.g. a shop-closure notice or a promotion). Optional sheet.",
    "  - send_date and send_time: when it should go (blank time = when sending opens each day). Nothing is sent before then.",
    "  - audience: Adult, Child or All. customer_ids: leave blank for everyone in the audience, or list ids such as C001, C007, or type latest 300 for the 300 customers with the newest collections.",
    "  - Each customer receives a scheduled message only once. To send the same text again later, add a NEW row with a NEW id.",
    "  - It follows the same limits as everything else: sending hours, daily limit, and grace_days for a late PC.",
    "Settings: shop name, sending hours and limits.",
    "",
    "Do not rename the sheets or the column headings. Close and save the file for changes to be picked up (the app re-reads it every few minutes).",
]


def _header(ws, columns: list[str]) -> None:
    ws.append(columns)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="2F5597")
        cell.alignment = Alignment(vertical="center")
    ws.freeze_panes = "A2"


def _dropdown(ws, column: str, options: str, rows: int = 2000) -> None:
    dv = DataValidation(type="list", formula1=f'"{options}"', allow_blank=True)
    dv.error, dv.errorTitle = "Please pick a value from the list.", "Not allowed"
    ws.add_data_validation(dv)
    dv.add(f"{column}2:{column}{rows}")


def build_workbook(path: Path | str, today: date | None = None, demo: bool = False) -> Path:
    today = today or date.today()
    wb = Workbook()
    customers = wb.active
    customers.title = "Customers"
    _header(customers, CUSTOMER_COLUMNS)
    for row in (_demo_customers(today) if demo else _sample_customers(today)):
        customers.append(row)
    for letter, width in zip("ABCDEFGHIJ", (14, 22, 10, 22, 16, 14, 18, 18, 10, 12)):
        customers.column_dimensions[letter].width = width
    for r in range(2, 2001):
        customers[f"E{r}"].number_format = "@"          # keep phone numbers as text
        for letter in "FGH":
            customers[f"{letter}{r}"].number_format = "yyyy-mm-dd"
    _dropdown(customers, "C", "Adult,Child")
    _dropdown(customers, "I", "Yes,No")
    _dropdown(customers, "J", "Active,Opted-out")
    dates = DataValidation(type="date", operator="between", formula1="1", formula2="73415", allow_blank=True)
    dates.error, dates.errorTitle = "Please enter a real date, e.g. 2026-10-14.", "Not a date"
    customers.add_data_validation(dates)
    for letter in "FGH":
        dates.add(f"{letter}2:{letter}2000")

    messages = wb.create_sheet("Messages")
    _header(messages, ["name", "text"])
    for row in MESSAGES:
        messages.append(row)
    messages.column_dimensions["A"].width = 18
    messages.column_dimensions["B"].width = 120
    for r in range(2, 60):
        messages[f"B{r}"].alignment = Alignment(wrap_text=True, vertical="top")

    rules = wb.create_sheet("Rules")
    _header(rules, RULE_COLUMNS)
    for row in RULES:
        rules.append(row)
    for letter, width in zip("ABCDEFGHI", (6, 48, 10, 10, 12, 20, 12, 12, 18)):
        rules.column_dimensions[letter].width = width
    _dropdown(rules, "C", "Yes,No", 60)
    _dropdown(rules, "D", "Adult,Child,All", 60)
    _dropdown(rules, "E", "Once,Every time,Yearly", 60)

    scheduled = wb.create_sheet("Scheduled")
    _header(scheduled, SCHEDULED_COLUMNS)
    for row in _scheduled_rows(today, demo):
        scheduled.append(row)
    for letter, width in zip("ABCDEFGHI", (6, 52, 10, 14, 12, 10, 28, 12, 18)):
        scheduled.column_dimensions[letter].width = width
    for r in range(2, 500):
        scheduled[f"D{r}"].number_format = "yyyy-mm-dd"
        scheduled[f"E{r}"].number_format = "hh:mm"
        scheduled[f"G{r}"].number_format = "@"
    _dropdown(scheduled, "C", "Yes,No", 500)
    _dropdown(scheduled, "F", "Adult,Child,All", 500)
    sdates = DataValidation(type="date", operator="between", formula1="1", formula2="73415", allow_blank=True)
    sdates.error, sdates.errorTitle = "Please enter a real date, e.g. 2026-10-14.", "Not a date"
    scheduled.add_data_validation(sdates)
    sdates.add("D2:D500")

    settings = wb.create_sheet("Settings")
    _header(settings, ["setting", "value", "notes"])
    for key, value, note in SETTINGS:
        if demo and key == "send_start":
            value = "00:00"
        if demo and key == "send_end":
            value = "23:59"
        if demo and key == "shop_name":
            value = "Demo Optical"
        if demo and key == "start_date":
            value = today - timedelta(days=120)   # so past-due demo rows are not ignored
        if demo and key in ("gap_min_seconds", "gap_max_seconds"):
            value = 1
        settings.append([key, value, note])
    settings.column_dimensions["A"].width = 24
    settings.column_dimensions["B"].width = 60
    settings.column_dimensions["C"].width = 80

    help_sheet = wb.create_sheet("Help")
    for line in HELP:
        help_sheet.append([line])
    help_sheet["A1"].font = Font(bold=True, size=14)
    help_sheet.column_dimensions["A"].width = 150

    Path(path).parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return Path(path)


def _sample_customers(today: date) -> list[list]:
    """Starter rows: consent is 'No' so nothing can be sent to these made-up numbers by accident."""
    return [
        ["C001", "Sample Adult", "Adult", "", "0120000001", date(1990, 6, 15), today, None, "No", "Active"],
        ["C002", "Sample Child", "Child", "Sample Guardian", "0120000002", date(2016, 3, 2), today, None, "No", "Active"],
    ]


def _demo_customers(today: date) -> list[list]:
    """Rows that exercise every rule. Used only with --demo, which never sends for real."""
    def birthday(year: int, days_ago: int) -> date:
        d = today - timedelta(days=days_ago)
        return safe_date(year, d.month, d.day)

    return [
        ["DEMO-1", "Aisha Karim", "Adult", "", "012-3456789", birthday(1990, 0), today - timedelta(days=3), None, "Yes", "Active"],
        ["DEMO-2", "Ben Lim", "Child", "Mrs Lim", "0187654321", birthday(2016, 1), today - timedelta(days=4),
         today - timedelta(days=181), "Yes", "Active"],
        ["DEMO-3", "Chandra Raj", "Adult", "", "0191112222", birthday(1985, 200), today - timedelta(days=900),
         today - timedelta(days=366 + 5), "Yes", "Active"],
        ["DEMO-4", "Dina Wong", "Adult", "", "0173334444", birthday(1992, 50), today - timedelta(days=60),
         today - timedelta(days=366 + 45), "Yes", "Active"],
        ["DEMO-5", "No Consent", "Adult", "", "0165556666", birthday(1980, 0), today - timedelta(days=3), None, "No", "Active"],
        ["DEMO-6", "Opted Out", "Adult", "", "0167778888", birthday(1980, 0), today - timedelta(days=3), None, "Yes", "Opted-out"],
        ["DEMO-7", "Bad Phone", "Adult", "", "abc", birthday(1980, 0), today - timedelta(days=3), None, "Yes", "Active"],
    ]


# ----------------------------------------------------------------------------- companion file for the shop's own log
# Used when the client keeps customers in their own Excel table (one row per collection: DOC, NAME,
# CONTACT NO, GENDER, OR NO, ITEM TYPE, ...). That file is never changed; everything the app needs
# besides the customers lives in 'FollowUp Settings.xlsx' next to it.

STOP_LINE = " (Reply STOP if you would rather not receive these messages.)"

LOG_MESSAGES = [
    ["followup_1_adult", "Hi {name}, thank you for collecting your new eyewear from {shop_name}! We hope you are "
                         "enjoying it. If anything needs adjusting, just reply to this message." + STOP_LINE],
    ["followup_2_adult", "Hi {name}, it has been about 9 months since you collected your eyewear from {shop_name}. "
                         "It is a good time for an eye check-up to make sure your prescription is still right. "
                         "Reply here to book a time." + STOP_LINE],
    ["followup_1_child", "Hello from {shop_name}. It has been about 6 months since the new glasses for {name} were "
                         "collected. A follow-up check keeps them working well. Reply here to book a time." + STOP_LINE],
    ["followup_kid_next", "Hello from {shop_name}. It is time for the regular 6-monthly eye check for {name}. "
                          "Reply here to book a time." + STOP_LINE],
    ["birthday", "Happy birthday month, {name}! Warm wishes from all of us at {shop_name}." + STOP_LINE],
    ["announcement", "Hi {name}, a quick notice from {shop_name}: this is an example, edit this sentence before you switch the row on."
                     + STOP_LINE],
]

# What the shop sees on the Messages sheet; the name in LOG_MESSAGES is in a hidden column.
MESSAGE_LABELS = {
    "followup_1_adult": "Adults: 14 days after collection",
    "followup_2_adult": "Adults: about 9 months after collection",
    "followup_1_child": "Kids (under 18): 1st check-up, 6 months after collection",
    "followup_kid_next": "Kids (under 18): check-ups 2 to 6, every 6 months",
    "birthday": "Everyone: during their birthday month",
    "announcement": "One-off notice (only used by the Scheduled sheet)",
}

# 'Every time' = once per customer per DOC, so each collection gets its own follow-ups, and repeated
# rows for the same collection are messaged once.
# due_column: the shop's own follow-up date column. When it holds a believable date, that date is used;
# when it is blank or not a usable date, the date is counted from DOC (offset_days) instead.
# switch: the On/Off setting on the Settings sheet that turns the rule on or off.
LOG_RULE_COLUMNS = RULE_COLUMNS + ["due_column", "switch"]
LOG_RULES = [
    ["F1", "1st follow-up, 14 days after collection (adults)", "Yes", "Adult", "Every time", "doc", 14, 10, "followup_1_adult", "FU1", "1ST FOLLOW UP", "send_1st_follow_up"],
    ["F3", "2nd follow-up, 270 days after collection (adults)", "Yes", "Adult", "Every time", "doc", 270, 14, "followup_2_adult", "FU2", "2ND FOLLOW UP", "send_2nd_follow_up"],
]
# Kids: six check-ups, one every 6 months for 3 years. No series: each visit is its own message.
LOG_RULES += [[f"K{n}", f"Kids' check-up {n} of 6, {180 * n} days after collection", "Yes", "Child", "Every time", "doc",
               180 * n, 14, "followup_1_child" if n == 1 else "followup_kid_next", "", f"KID FOLLOW UP {n}", "send_kids_check_ups"]
              for n in range(1, 7)]
# Birthdays: the date comes from an IC NO (or DOB) column in the customer file and/or the customer-details file
# (setting details_file); nothing is sent while there is neither.
# One rule for everyone (a child's goes to the parent's number), sent during the birthday month and spread over its days
# (not reached by the end of the month: Missed tab). Series BDAY: one wish a year even if ITEM TYPE changes between adult and kid.
LOG_RULES += [
    ["B1", "Birthday wishes, during the birthday month (everyone)", "Yes", "All", "Birth month", "birthday", 0, 0, "birthday", "BDAY", "", "send_birthdays"],
]

# The Settings sheet: (setting, what the shop sees, value, what it does). The setting's name is in a hidden column.
SHOP_SETTINGS = [
    ["shop_name", "Shop name", "", "Must be filled in. Shown in your messages. Nothing is sent while it is empty."],
    ["shop_phone", "Owner's WhatsApp number", "", "Gets your test messages and a short daily summary (numbers only, no customer names)."],
    ["start_date", "Go-live date", "", "Messages due before this date are never sent. Example: 15 Jan 2027."],
    ["send_1st_follow_up", "1st follow-up", "On", "Adults, 14 days after collection."],
    ["send_2nd_follow_up", "2nd follow-up", "On", "Adults, about 9 months after collection."],
    ["send_kids_check_ups", "Kids' check-ups", "On", "Under 18, every 6 months for 3 years."],
    ["send_birthdays", "Birthday messages", "On", "Everyone with a known birth date, once a year in their birthday month."],
    ["send_start", "Send from", "09:00", "No message goes out before this time."],
    ["send_end", "Send until", "22:00", "No message goes out after this time."],
    ["max_per_day", "Most messages a day", 30, "Keep it at 30 or lower: sending more can get your WhatsApp number blocked."],
]

# The hidden Advanced sheet, for support.
LOG_SETTINGS = [
    ["consent_basis", "Customer consent collected in store on the customer form",
     "For your PDPA records: how customers agreed to be contacted. Not used in messages"],
    ["timezone", "Asia/Kuala_Lumpur", "The shop's time zone. Keeps dates right even if the PC's time zone is wrong"],
    ["batch_size", 5, "Most messages per check (keeps sending gradual)"],
    ["gap_min_seconds", 30, "Shortest pause between two messages"],
    ["gap_max_seconds", 90, "Longest pause between two messages"],
    ["check_every_minutes", 5, "How often the app looks for messages that are due"],
    ["country_code", "60", "Added to numbers that start with 0 (60 = Malaysia). Numbers typed with + are left as they are"],
    ["missed_visible_days", 30, "How long a missed message stays on the Missed tab"],
    ["approve_first_day", "Yes", "Yes = until the first message has really gone out, each day's messages wait until you click 'Approve today's messages'; another customer file asks again. No = send without asking"],
    ["col_date", "DOC", "Heading of the Date of Collection column in your customer file"],
    ["col_name", "NAME", "Heading of the name column"],
    ["col_phone", "CONTACT NO", "Heading of the phone column"],
    ["col_receipt", "OR NO", "Heading of the receipt number column (shown in the app; used in Scheduled customer_ids)"],
    ["col_item_type", "ITEM TYPE", "Heading of the item type column"],
    ["col_gender", "GENDER", "Heading of the gender column (M or F)"],
    ["title_names", "Yes", "Yes = adults are greeted as Mr. or Ms. (from GENDER M or F) wherever a message says {name}, with the first word of the name only (Ms. AMY). Blank gender or children: full name, no title. No = never"],
    ["child_item_types", "KID", "Item types that mean the customer is a child when no birth date is known (separate several with commas)"],
    ["col_customer_type", "CUSTOMER TYPE", "Optional column. Type ADULT or KID there to override the birth date and ITEM TYPE for that row. Leave the column out if not needed"],
    ["future_days_allowed", 60, "A DOC further in the future than this is treated as a typo and not used"],
    ["details_file", "", "Optional. Your customer list exported from your sales (POS) system, for birthday messages and to tell adults (18 or over) from children. Two ways to link it: type its name here (if it is in the same folder as your customer file, e.g. Customer Details.xlsx) or its full path (e.g. D:\\POS\\customers.xlsx); or leave this blank and pick the file in the app (More > Link the customer details (POS) file). When both are there, this setting wins. It must be an Excel file (.xls or .xlsx), exported to the same folder and name each time"],
    ["details_col_name", "ENAME", "Heading of the name column in the details file. Common headings (e.g. NAME, CUSTOMER NAME) are also found when this one is missing"],
    ["details_col_phone", "HANDPHONE, CONTACT", "Heading(s) of the phone column(s) in the details file, separated by commas. A customer is found under every number listed. Common headings (e.g. MOBILE, H/P NO) are also found when these are missing"],
    ["details_col_ic", "NIDENTITY", "Heading of the IC number column in the details file, or in your customer file if you add one there (the birth date and sex are read from the MyKad number). Common headings (e.g. IC NO, NRIC) are also found when this one is missing"],
    ["details_col_dob", "DOB", "Heading of the date of birth column in the details file or your customer file (used before the IC number when both are there). Common headings (e.g. DATE OF BIRTH) are also found when this one is missing"],
    ["details_col_gender", "GENDER", "Optional. Heading of the gender column in the details file. Used for Mr./Ms. only when there is no IC number"],
    ["details_col_active", "ACTIVE", "Optional. Heading of the active column in the details file. Rows marked N, No, 0, False or Inactive are not used"],
    ["customer_sheet", "", "Optional. Blank = read every visible sheet with the DOC, NAME and CONTACT NO headings. Or type one sheet's name"],
]

LOG_HELP = [
    "HOW TO USE THIS FILE",
    "",
    "After any change: save and close this file. The app uses it within 5 minutes (or press F5 in the app).",
    "",
    "Settings: fill in the yellow cells. Switch a message On or Off here.",
    "Messages: change the yellow text freely. {name} and {shop_name} are filled in for each customer.",
    "    Keep the 'Reply STOP' sentence, so customers always have a way to stop.",
    "Opt-out: someone asks to stop? Type their phone number here. They get no more messages.",
    "Scheduled: a one-off notice, for example a holiday closure. Leave Enabled on No if you do not need it.",
    "",
    "Your customer file (FOLLOW UP.xlsx) is only read, never changed. Keep using it as you do now.",
    "18 or over = adult, under 18 = kid. With no birth date, an ITEM TYPE containing KID means kid.",
    "",
    "Please do not rename the sheets or the headings.",
    "For support: the timing and technical settings are on two hidden sheets, Rules and Advanced (right-click a sheet tab > Unhide).",
]


LOG_SWITCHES = [row for row in SHOP_SETTINGS if row[2] in ("On", "Off")]
_INPUT = PatternFill("solid", fgColor="FFF8DC")       # yellow = the shop may type here
_BOX = Border(*[Side(style="thin", color="BFBFBF")] * 4)


def _shop_sheet(ws, widths: tuple[int, ...], hidden: str, rows: int) -> None:
    """A sheet for shop staff: roomy, wrapped, yellow where they type (column B), internal names hidden."""
    for letter, width in zip("ABC", widths):
        ws.column_dimensions[letter].width = width
    ws.column_dimensions[hidden].hidden = True
    for r in range(2, rows + 2):
        for cell in ws[r][:3]:
            if cell.column_letter != hidden:              # wrapped text in a hidden column makes the row too tall
                cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="left")
        ws[f"A{r}"].font = Font(bold=True)
        ws[f"B{r}"].fill, ws[f"B{r}"].border = _INPUT, _BOX


def upgrade_settings(old: Path | str, new: Path | str) -> Path:
    """A settings file in today's layout with everything the shop had: values, wording, timing, notices and opt-outs.
    The old file is only read. Refuses to overwrite, and to go on when an opt-out list cannot be read."""
    from .workbook import _OPT_OUT_SHEET, _read_sheets, cell_text, norm_key, table
    if Path(new).exists():
        raise ValueError(f"Not overwritten: {new} already exists")
    sheets = _read_sheets(Path(old))
    absent = [name for name in ("messages", "rules", "settings") if name not in sheets]
    if absent:
        raise ValueError("The old file has no sheet(s): " + ", ".join(absent))

    def records(name: str) -> list[dict]:
        return [rec for _, rec in table(sheets.get(name, []))[1]]

    build_settings_workbook(new)
    wb = load_workbook(new)

    def columns(ws) -> dict[str, int]:
        return {norm_key(c.value): c.column for c in ws[1] if c.value}

    def rows_by(ws, key: str) -> dict[str, int]:
        return {norm_key(ws.cell(r, columns(ws)[key]).value or ""): r for r in range(2, ws.max_row + 1)}

    def add(ws, rec: dict) -> None:
        at = columns(ws)
        r = next(n for n in range(2, ws.max_row + 2) if all(ws.cell(n, c).value is None for c in at.values()))
        for key, value in rec.items():
            if key in at:
                ws.cell(r, at[key], value)

    for rec in records("advanced") + records("settings"):
        key, value = norm_key(rec.get("setting") or rec.get("what_to_set") or ""), rec.get("value")
        if not key or cell_text(value) == "":
            continue
        ws = next((wb[s] for s in ("Settings", "Advanced") if key in rows_by(wb[s], "setting")), None)
        if ws is None:
            add(wb["Advanced"], {"setting": key, "value": value})             # the shop's own {placeholder}
        else:
            ws.cell(rows_by(ws, "setting")[key], columns(ws)["value"], value)

    ws, used = wb["Messages"], {norm_key(rec.get("message") or "") for rec in records("rules")}
    for rec in records("messages"):
        name = norm_key(rec.get("name") or rec.get("when_it_is_sent") or "")
        if not cell_text(rec.get("text")) and name not in used:
            continue                                  # no rule used it yet (e.g. birthday): keep the default text
        if name in rows_by(ws, "name"):
            ws.cell(rows_by(ws, "name")[name], columns(ws)["text"]).value = rec.get("text")   # blank = switched off: stays blank
        elif name:
            add(ws, {"when_it_is_sent": name, "text": rec.get("text"), "name": name})

    ws, old_rules = wb["Rules"], {norm_key(rec.get("id") or ""): rec for rec in records("rules")}
    at, known = columns(ws), rows_by(ws, "id")
    for rule_id, rec in old_rules.items():
        if rule_id not in known:
            add(ws, rec)                                                      # also retired rules: their history counts
            continue
        keep = ("enabled",) if rule_id == "b1" else ("enabled", "offset_days", "grace_days", "message", "due_column")
        for key in keep:
            if key in rec:
                ws.cell(known[rule_id], at[key]).value = rec[key]
    for key, *_ in LOG_SWITCHES:                      # a message the shop had off is Off on the Settings sheet
        mine = [r for r in known.values() if ws.cell(r, at["switch"]).value == key]
        if all(cell_text(ws.cell(r, at["enabled"]).value).lower() == "no" for r in mine):
            wb["Settings"].cell(rows_by(wb["Settings"], "setting")[key], 2, "Off")
            for r in mine:
                ws.cell(r, at["enabled"], "Yes")

    for name, rows in sheets.items():
        if _OPT_OUT_SHEET.fullmatch(name):
            if rows and "phone" not in table(rows)[0]:
                Path(new).unlink()
                raise ValueError(f"The old file's opt-out sheet '{name}' has no heading 'phone'. Correct it first")
            for rec in records(name):
                add(wb["Opt-out"], rec)
    if records("scheduled"):
        wb["Scheduled"].delete_rows(2)
        for rec in records("scheduled"):
            add(wb["Scheduled"], rec)
    wb.save(new)
    return Path(new)


def build_settings_workbook(path: Path | str, today: date | None = None) -> Path:
    """The companion 'FollowUp Settings.xlsx' for a shop that keeps customers in its own file."""
    today = today or date.today()
    wb = Workbook()
    settings = wb.active
    settings.title = "Settings"
    _header(settings, ["What to set", "Value", "What it does", "setting"])
    for key, label, value, note in SHOP_SETTINGS:
        settings.append([label, value, note, key])
    _shop_sheet(settings, (30, 34, 84), hidden="D", rows=len(SHOP_SETTINGS))
    for r in range(2, settings.max_row + 1):
        settings.row_dimensions[r].height = 24
    at = {key: f"B{r}" for r, (key, *_) in enumerate(SHOP_SETTINGS, start=2)}
    for key in ("shop_phone", "send_start", "send_end"):
        settings[at[key]].number_format = "@"                     # keeps the 0 in front of a phone number
    settings[at["start_date"]].number_format = "dd mmm yyyy"
    switches = DataValidation(type="list", formula1='"On,Off"', allow_blank=False)
    switches.error, switches.errorTitle = "Please pick On or Off.", "Not allowed"
    dates = DataValidation(type="date", operator="between", formula1="36526", formula2="73415", allow_blank=True)
    dates.error, dates.errorTitle = "Please type a real date, e.g. 15 Jan 2027.", "Not a date"
    limit = DataValidation(type="whole", operator="between", formula1="1", formula2="500", allow_blank=False)
    limit.error, limit.errorTitle = "Please type a whole number, e.g. 30.", "Not a number"
    for check in (switches, dates, limit):
        settings.add_data_validation(check)
    for key, *_ in LOG_SWITCHES:
        switches.add(at[key])
    dates.add(at["start_date"])
    limit.add(at["max_per_day"])

    messages = wb.create_sheet("Messages")
    _header(messages, ["When it is sent", "Text", "name"])
    for name, text in LOG_MESSAGES:
        messages.append([MESSAGE_LABELS[name], text, name])
    _shop_sheet(messages, (38, 110), hidden="C", rows=len(LOG_MESSAGES))

    opt_out = wb.create_sheet("Opt-out")
    _header(opt_out, ["Phone", "Name", "Date added", "Note"])
    for letter, width in zip("ABCD", (18, 28, 14, 50)):
        opt_out.column_dimensions[letter].width = width
    for r in range(2, 2000):
        opt_out[f"A{r}"].number_format = "@"
        opt_out[f"C{r}"].number_format = "dd mmm yyyy"

    scheduled = wb.create_sheet("Scheduled")
    _header(scheduled, [c.replace("_", " ").capitalize() for c in SCHEDULED_COLUMNS])
    scheduled.append(["S1", "Example: shop notice to everyone (edit, then set enabled to Yes)", "No",
                      today + timedelta(days=7), "09:00", "All", "", 3, "announcement"])
    for letter, width in zip("ABCDEFGHI", (6, 52, 10, 14, 12, 10, 28, 12, 18)):
        scheduled.column_dimensions[letter].width = width
    for r in range(2, 500):
        scheduled[f"D{r}"].number_format = "yyyy-mm-dd"
        scheduled[f"E{r}"].number_format = "hh:mm"
        scheduled[f"G{r}"].number_format = "@"
    _dropdown(scheduled, "C", "Yes,No", 500)
    _dropdown(scheduled, "F", "Adult,Child,All", 500)

    help_sheet = wb.create_sheet("Help")
    for line in LOG_HELP:
        help_sheet.append([line])
    help_sheet["A1"].font = Font(bold=True, size=14)
    help_sheet.column_dimensions["A"].width = 150

    rules = wb.create_sheet("Rules")
    _header(rules, LOG_RULE_COLUMNS)
    for row in LOG_RULES:
        rules.append(row)
    for letter, width in zip("ABCDEFGHIJKL", (6, 52, 10, 10, 12, 14, 12, 12, 20, 10, 18, 22)):
        rules.column_dimensions[letter].width = width
    _dropdown(rules, "C", "Yes,No", 60)
    _dropdown(rules, "D", "Adult,Child,All", 60)
    _dropdown(rules, "E", "Once,Every time,Yearly,Birth month", 60)

    advanced = wb.create_sheet("Advanced")
    _header(advanced, ["setting", "value", "notes"])
    for row in LOG_SETTINGS:
        advanced.append(row)
    for letter, width in zip("ABC", (24, 60, 90)):
        advanced.column_dimensions[letter].width = width
    rules.sheet_state = advanced.sheet_state = "hidden"

    Path(path).parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return Path(path)


if __name__ == "__main__":
    # python -m followup_desk.template "FollowUp Data.xlsx"            new all-in-one starter workbook
    # python -m followup_desk.template --for "C:\...\FOLLOW UP.xlsx"   companion settings for the shop's own file
    # python -m followup_desk.template --upgrade "OLD.xlsx" "NEW.xlsx"  the shop's settings in today's layout
    if len(sys.argv) > 1 and sys.argv[1] == "--upgrade":
        if len(sys.argv) < 4:
            sys.exit('Usage: python -m followup_desk.template --upgrade "OLD settings.xlsx" "NEW settings.xlsx"')
        try:
            print("Created", upgrade_settings(sys.argv[2], sys.argv[3]))
        except ValueError as exc:
            sys.exit(str(exc))
    elif len(sys.argv) > 1 and sys.argv[1] == "--for":
        if len(sys.argv) < 3:
            sys.exit('Usage: python -m followup_desk.template --for "FOLLOW UP.xlsx"')
        from .workbook import settings_file_for
        target = settings_file_for(sys.argv[2])
        if target.exists():
            sys.exit(f"Not overwritten: {target} already exists")
        print("Created", build_settings_workbook(target))
    else:
        target = Path(sys.argv[1] if len(sys.argv) > 1 else "FollowUp Data.xlsx")
        print("Created", build_workbook(target))
