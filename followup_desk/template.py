"""Builds the client's Excel workbook (blank starter, or a demo with sample data)."""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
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
    ["approve_first_day", "Yes", "Yes = until the first message has really gone out, each day's messages wait until you click 'Approve today's messages'. No = send without asking"],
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
    "  - audience: Adult, Child or All. customer_ids: leave blank for everyone in the audience, or list ids such as C001, C007.",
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
    ["followup_1_child", "Hello, it has been about 6 months since {name} started wearing new glasses from {shop_name}. "
                         "A follow-up check keeps them working well. Reply here to book a time." + STOP_LINE],
    ["followup_kid_next", "Hello, how is {name} getting on with the glasses? It is time for the regular 6-monthly "
                          "check at {shop_name}. Reply here to book a time." + STOP_LINE],
    ["followup_2_adult", "Hi {name}, it has been about 9 months since you collected your eyewear from {shop_name}. "
                         "It is a good time for an eye check-up to make sure your prescription is still right. "
                         "Reply here to book a time." + STOP_LINE],
    ["birthday", "Happy birthday, {name}! Warm wishes from all of us at {shop_name}." + STOP_LINE],
    ["announcement", "Hi {name}, a quick notice from {shop_name}: this is an example, edit this sentence before you switch the row on."
                     + STOP_LINE],
]

# 'Every time' = once per customer per DOC, so each collection gets its own follow-ups, and repeated
# rows for the same collection are messaged once.
# due_column: the shop's own follow-up date column. When it holds a believable date, that date is used;
# when it is blank or not a usable date, the date is counted from DOC (offset_days) instead.
LOG_RULE_COLUMNS = RULE_COLUMNS + ["due_column"]
LOG_RULES = [
    ["F1", "1st follow-up, 14 days after collection (adults)", "Yes", "Adult", "Every time", "doc", 14, 10, "followup_1_adult", "FU1", "1ST FOLLOW UP"],
    ["F3", "2nd follow-up, 270 days after collection (adults)", "Yes", "Adult", "Every time", "doc", 270, 14, "followup_2_adult", "FU2", "2ND FOLLOW UP"],
]
# Kids: six check-ups, one every 6 months for 3 years. No series: each visit is its own message.
LOG_RULES += [[f"K{n}", f"Kids' check-up {n} of 6, {180 * n} days after collection", "Yes", "Child", "Every time", "doc",
               180 * n, 14, "followup_1_child" if n == 1 else "followup_kid_next", "", f"KID FOLLOW UP {n}"]
              for n in range(1, 7)]
# Birthdays: the date comes from an IC NO (or DOB) column in the customer file and/or the customer-details file
# (setting details_file); nothing is sent while there is neither.
# One rule for everyone (a child's goes to the parent's number), on the birthday itself (grace 0: a day the app could
# not send goes to the Missed tab). Series BDAY: one wish a year even if ITEM TYPE changes between adult and kid.
LOG_RULES += [
    ["B1", "Birthday wishes, on the day (everyone)", "Yes", "All", "Yearly", "birthday", 0, 0, "birthday", "BDAY", ""],
]

LOG_SETTINGS = [
    ["shop_name", "", "REQUIRED. Your shop name, used in messages as {shop_name}. Nothing is sent until it is filled in"],
    ["consent_basis", "Customer consent collected in store on the customer form",
     "For your PDPA records: how customers agreed to be contacted. Not used in messages"],
    ["timezone", "Asia/Kuala_Lumpur", "The shop's time zone. Keeps dates right even if the PC's time zone is wrong"],
    ["send_start", "09:00", "Messages are only sent from this time (HH:MM)"],
    ["send_end", "22:00", "...until this time"],
    ["max_per_day", 30, "Most messages sent in one day"],
    ["batch_size", 5, "Most messages per check (keeps sending gradual)"],
    ["gap_min_seconds", 30, "Shortest pause between two messages"],
    ["gap_max_seconds", 90, "Longest pause between two messages"],
    ["check_every_minutes", 5, "How often the app looks for messages that are due"],
    ["country_code", "60", "Added to numbers that start with 0 (60 = Malaysia). Numbers typed with + are left as they are"],
    ["missed_visible_days", 30, "How long a missed message stays on the Missed tab"],
    ["start_date", "", "Optional. Nothing due before this date is sent. Blank = the day the app first ran"],
    ["shop_phone", "", "Optional. The shop's own WhatsApp number. Used for 'Send me a test' and a daily summary (counts only) in the last hour of sending. Blank = both off"],
    ["approve_first_day", "Yes", "Yes = until the first message has really gone out, each day's messages wait until you click 'Approve today's messages'. No = send without asking"],
    ["col_date", "DOC", "Heading of the Date of Collection column in your customer file"],
    ["col_name", "NAME", "Heading of the name column"],
    ["col_phone", "CONTACT NO", "Heading of the phone column"],
    ["col_receipt", "OR NO", "Heading of the receipt number column (shown in the app; used in Scheduled customer_ids)"],
    ["col_item_type", "ITEM TYPE", "Heading of the item type column"],
    ["col_gender", "GENDER", "Heading of the gender column (M or F)"],
    ["title_names", "Yes", "Yes = adults are greeted as Mr. or Ms. (from GENDER M or F) wherever a message says {name}, with the first word of the name only (Ms. AMY). Blank gender or children: full name, no title. No = never"],
    ["child_item_types", "KID", "Item types that mean the customer is a child (separate several with commas)"],
    ["col_customer_type", "CUSTOMER TYPE", "Optional column. Type ADULT or KID there to override ITEM TYPE for that row. Leave the column out if not needed"],
    ["future_days_allowed", 60, "A DOC further in the future than this is treated as a typo and not used"],
    ["details_file", "", "Optional. Your customer list exported from your sales (POS) system, for birthday messages. Two ways to link it: type its name here (if it is in the same folder as your customer file, e.g. Customer Details.xlsx) or its full path (e.g. D:\\POS\\customers.xlsx); or leave this blank and pick the file in the app (More > Link the customer details (POS) file). When both are there, this setting wins. It must be an Excel file (.xls or .xlsx), exported to the same folder and name each time"],
    ["details_col_name", "ENAME", "Heading of the name column in the details file. Common headings (e.g. NAME, CUSTOMER NAME) are also found when this one is missing"],
    ["details_col_phone", "HANDPHONE, CONTACT", "Heading(s) of the phone column(s) in the details file, separated by commas. A customer is found under every number listed. Common headings (e.g. MOBILE, H/P NO) are also found when these are missing"],
    ["details_col_ic", "NIDENTITY", "Heading of the IC number column in the details file, or in your customer file if you add one there (the birth date and sex are read from the MyKad number). Common headings (e.g. IC NO, NRIC) are also found when this one is missing"],
    ["details_col_dob", "DOB", "Heading of the date of birth column in the details file or your customer file (used before the IC number when both are there). Common headings (e.g. DATE OF BIRTH) are also found when this one is missing"],
    ["details_col_gender", "GENDER", "Optional. Heading of the gender column in the details file. Used for Mr./Ms. only when there is no IC number"],
    ["details_col_active", "ACTIVE", "Optional. Heading of the active column in the details file. Rows marked N, No, 0, False or Inactive are not used"],
    ["customer_sheet", "", "Optional. Blank = read every sheet with the DOC, NAME and CONTACT NO headings. Or type one sheet's name"],
]

LOG_HELP = [
    "HOW FOLLOWUP DESK USES YOUR FILES",
    "",
    "1. Your customer file (e.g. FOLLOW UP.xlsx): keep using it exactly as you do now. The app only READS it and never changes it.",
    "  - One row per collection. Type DOC (Date of Collection), NAME, CONTACT NO, GENDER, OR NO and ITEM TYPE as usual.",
    "  - Do not rename the headings DOC, NAME and CONTACT NO.",
    "  - An ITEM TYPE containing KID (e.g. KID, KIDS, KID SV) means the customer is a child: the kids' messages are used, sent to the number in CONTACT NO.",
    "  - Optional: add a column CUSTOMER TYPE and type ADULT or KID in it to decide for one row whatever ITEM TYPE says. Data check lists every item type and which ones count as a child.",
    "  - Adults get two follow-ups (1ST FOLLOW UP, 2ND FOLLOW UP). Children get six check-ups, one every 6 months for 3 years (KID FOLLOW UP 1 to 6).",
    "  - GENDER M or F: adults are greeted as Mr. or Ms. wherever a message says {name}, using the first word of NAME only (AMY TAN becomes Ms. AMY; switch off with title_names = No). Blank gender or a child: the full name, no title.",
    "  - Notes in brackets after a number, such as 012-3456789 (M), are fine. Overseas numbers must start with +, e.g. +65 9123 4567.",
    "  - The same customer on several rows with the same DOC is messaged only once. A new DOC (a new collection) gets its own follow-ups.",
    "  - The FOLLOW UP dates are used as typed (or as your formulas work them out). If one is blank",
    "    or not a usable date, the app counts the days in offset_days from DOC instead. Change a follow-up date to move that message.",
    "  - A new sheet in the same file (e.g. for a new year) with the same headings is read too. To read one sheet only, type its name in customer_sheet (Settings).",
    "  - Data check lists the same name with different numbers: correct a mistyped number; a changed number is fine.",
    "",
    "Birthdays (optional): add an IC NO column to your customer file, or link your customer list from your sales (POS) system: in the app (More > Link the customer details (POS) file) or by typing its name or full path in details_file (Settings).",
    "  - The app only READS it. Each customer is matched by CONTACT NO and the same NAME (spaces and punctuation do not matter); the IC number is used only for the birth date.",
    "  - Each person gets one birthday message a year, even if they are on many rows or their name is spelled two ways.",
    "  - If the date of birth and the IC number disagree, or one number has two birth dates for the same name, no message is sent and Data check lists it.",
    "",
    "2. This file (FollowUp Settings.xlsx) holds everything else:",
    "Messages: your pre-typed messages. Edit the text freely. {name}, {shop_name} or any heading from your customer file",
    "  (written in small letters with _ for spaces, e.g. {or_no}, {item_type}) are filled in for each customer.",
    "  - {title} alone gives Mr. or Ms.; you only need it to place the title somewhere other than before {name}.",
    "  - Keep the 'Reply STOP' sentence: customers must always have an easy way to stop messages (PDPA).",
    "Rules: when each message is sent. Do NOT change the 'id' or 'series' columns (they are how the app remembers what was sent).",
    "  - series: rules with the same series are ONE message in different wordings. A customer gets only one of them per",
    "    DOC, even if ITEM TYPE is corrected after it was sent. Leave it blank for a message of its own.",
    "  - due_column: your follow-up date column (used when it holds a date). offset_days: days after DOC when it does not.",
    "  - grace_days: how many days late it may still go out automatically (e.g. if the PC was off",
    "    or the row was typed in late). After that it appears on the Missed tab.",
    "Scheduled: a one-off message on a date and time you choose (e.g. a closure notice). customer_ids: blank = everyone,",
    "  or a list of OR NO receipt numbers. Each customer receives it once.",
    "Opt-out: when a customer asks to stop, type their phone number here. They will never be messaged again.",
    "Settings: shop name (required), sending hours, limits, and the headings used in your customer file.",
    "",
    "Privacy (PDPA): only send to customers who agreed to be contacted; record how in consent_basis. The app stores no names,",
    "numbers or message text in its history, and keeps it for 2 years. Keep the customer file on this PC, not in a shared folder.",
]


def build_settings_workbook(path: Path | str, today: date | None = None) -> Path:
    """The companion 'FollowUp Settings.xlsx' for a shop that keeps customers in its own file."""
    today = today or date.today()
    wb = Workbook()
    messages = wb.active
    messages.title = "Messages"
    _header(messages, ["name", "text"])
    for row in LOG_MESSAGES:
        messages.append(row)
    messages.column_dimensions["A"].width = 20
    messages.column_dimensions["B"].width = 120
    for r in range(2, 60):
        messages[f"B{r}"].alignment = Alignment(wrap_text=True, vertical="top")

    rules = wb.create_sheet("Rules")
    _header(rules, LOG_RULE_COLUMNS)
    for row in LOG_RULES:
        rules.append(row)
    for letter, width in zip("ABCDEFGHIJK", (6, 52, 10, 10, 12, 14, 12, 12, 20, 10, 18)):
        rules.column_dimensions[letter].width = width
    _dropdown(rules, "C", "Yes,No", 60)
    _dropdown(rules, "D", "Adult,Child,All", 60)
    _dropdown(rules, "E", "Once,Every time,Yearly", 60)

    scheduled = wb.create_sheet("Scheduled")
    _header(scheduled, SCHEDULED_COLUMNS)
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

    opt_out = wb.create_sheet("Opt-out")
    _header(opt_out, ["phone", "name", "date_added", "note"])
    for letter, width in zip("ABCD", (18, 28, 14, 50)):
        opt_out.column_dimensions[letter].width = width
    for r in range(2, 2000):
        opt_out[f"A{r}"].number_format = "@"
        opt_out[f"C{r}"].number_format = "yyyy-mm-dd"

    settings = wb.create_sheet("Settings")
    _header(settings, ["setting", "value", "notes"])
    for row in LOG_SETTINGS:
        settings.append(row)
    settings.column_dimensions["A"].width = 24
    settings.column_dimensions["B"].width = 60
    settings.column_dimensions["C"].width = 90

    help_sheet = wb.create_sheet("Help")
    for line in LOG_HELP:
        help_sheet.append([line])
    help_sheet["A1"].font = Font(bold=True, size=14)
    help_sheet.column_dimensions["A"].width = 150

    Path(path).parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return Path(path)


if __name__ == "__main__":
    # python -m followup_desk.template "FollowUp Data.xlsx"            new all-in-one starter workbook
    # python -m followup_desk.template --for "C:\...\FOLLOW UP.xlsx"   companion settings for the shop's own file
    if len(sys.argv) > 1 and sys.argv[1] == "--for":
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
