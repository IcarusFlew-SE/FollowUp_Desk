"""Adversarial INPUT tests: messy staff typing, hostile cell text, bad settings, damaged files.

Safe outcomes expected everywhere: a bad row is skipped and reported, bad structure or settings stop the app with a
plain message, nothing is ever sent to a wrong or half-formed recipient, and nothing raises a traceback.
Bugs this file found were fixed on 10 Dec 2026; their tests now guard the fixes. Tests marked QUESTION pin a judgement call.
All data is made up.
"""
import hashlib
import os
import stat
import tempfile
from datetime import date, datetime, timedelta

import pytest
from openpyxl import Workbook, load_workbook

from followup_desk.domain import MissingValue, classify, evaluate, render, template_problems, titled_name
from followup_desk.sender import FakeSender
from followup_desk.workbook import load_book, parse_date, person_key, read_phone, settings_file_for
from tests.conftest import NOW, TODAY, customer, edit_workbook, rule
from tests.test_shoplog import COLLECTED, make_companion, make_log

HEAD = ["DOC", "NAME", "CONTACT NO", "GENDER", "OR NO", "ITEM TYPE"]


def row(name="ALICE TAN", phone="012-3456789", doc=COLLECTED, gender="F", orno=None, item="SV"):
    return [doc, name, phone, gender, orno, item]


def book_of(tmp_path, rows, **settings):
    path = make_log(tmp_path, rows)
    make_companion(path, **settings)
    return load_book(path, TODAY)


def raw_book(tmp_path, grid, sheet="Sheet1", extra_sheets=(), **settings):
    """A customer file written exactly as given (own headings, merged cells, hidden sheets...)."""
    path = tmp_path / "FOLLOW UP.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    for r in grid:
        ws.append(r)
    for title, data, state in extra_sheets:
        other = wb.create_sheet(title)
        for r in data:
            other.append(r)
        other.sheet_state = state
    wb.save(path)
    make_companion(path, **settings)
    return load_book(path, TODAY), path


def texts(book, level=None):
    return [i.text for i in book.issues if level is None or i.level == level]


def sent(tmp_path, make_runner, book):
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(book, NOW)
    return sender.sent


# ----------------------------------------------------------------------------- phones

@pytest.mark.parametrize("raw", [
    "'0123456789", "012​-3456789", "(wife) 012-3456789", "60 12 345 6789", "+60 12-345 6789",
    60123456789.0, "012.345.6789", "012-3456789 (wife)/ (self)", "​0123456789",
    "０１２－３４５６７８９",   # full-width digits: one-to-one with 0-9 (NFKC), not a guess
])
def test_messy_but_clear_phone_typing_reads_to_one_number(raw):
    """Apostrophe, zero-width space, notes, dots, float from Excel, full-width digits: all read as the same Malaysian number."""
    assert read_phone(raw, "60")[0] == "60123456789"


@pytest.mark.parametrize("raw", [
    "٠١٢٣٤٥٦٧٨٩",          # Arabic-Indic digits
    "012-3456789 013-1111111", "012-3456789 & 013-1111111", "0123456789\n0131111111",   # two numbers, no / separator
    "abc", "012-ABC", "+", "00", "0", " ", "1234567890123456", True, "#REF!", "#N/A",
])
def test_unreadable_phone_is_held_never_guessed(raw):
    """Digits in other scripts, two glued numbers, letters, errors: no number (the row is skipped), no exception."""
    assert read_phone(raw, "60")[0] is None


@pytest.mark.parametrize("raw", [
    pytest.param("+60 012-3456789"),
    pytest.param("012-345 6789 ext 12"),
    pytest.param("+60123456789 012"),
])
def test_extra_digits_never_make_a_number_that_cannot_exist(raw):
    """A Malaysian number is 60 + 8-10 digits: longer must be held (None), not sent to a wrong or dead number."""
    phone = read_phone(raw, "60")[0]
    assert phone is None or phone == "60123456789"


def test_question_landline_is_accepted_as_a_number_without_a_warning():
    """QUESTION: 03-1234 5678 (a landline, cannot receive WhatsApp) is read as 60312345678 and gets no warning."""
    assert read_phone("03-1234 5678", "60") == ("60312345678", "")


# ----------------------------------------------------------------------------- dates

@pytest.mark.parametrize("raw", ["5/12/26", "30 Sept 2026", 46000, 46000.0, "2026/09/30", True, "12/25/2026",
                                 "２０２６-０９-３０", "tomorrow", "0"])
def test_unusable_doc_text_gives_a_warning_and_no_messages(tmp_path, make_runner, raw):
    """A DOC typed as an Excel serial, a short year or other odd text: reported, no date used, nothing sent."""
    book = book_of(tmp_path, [row(doc=raw)])
    assert book.ok and any("DOC" in t and "not a valid date" in t for t in texts(book, "warning"))
    assert book.customers[0].dates == {}
    assert sent(tmp_path, make_runner, book) == []


def test_question_ambiguous_day_month_is_read_day_first():
    """QUESTION: '03/04/2026' is 3 April (dd/mm, Malaysian habit); month-first '12/25/2026' is refused, not swapped."""
    assert parse_date("03/04/2026") == date(2026, 4, 3)
    assert parse_date("5/12/2026") == date(2026, 12, 5)
    with pytest.raises(ValueError):
        parse_date("12/25/2026")


def test_doc_in_year_2099_is_an_error_and_year_1900_never_triggers_a_followup(tmp_path, make_runner):
    """DOC 2099 = far-future typo (error, no date); DOC 1900 is a placeholder-looking date and is far too old to send."""
    book = book_of(tmp_path, [row("FUTURE", "012-3456781", doc=datetime(2099, 1, 1)),
                              row("ANCIENT", "012-3456782", doc=datetime(1900, 1, 14))])
    assert any("FUTURE" in i.where and i.level == "error" for i in book.issues)
    assert {c.name: c.dates for c in book.customers}["FUTURE"] == {}
    assert sent(tmp_path, make_runner, book) == []


def test_doc_a_week_ahead_waits_and_is_warned(tmp_path, make_runner):
    """A DOC 7 days in the future is kept with a warning; its follow-up is not due yet, so nothing is sent."""
    soon = datetime.combine(TODAY, datetime.min.time()) + timedelta(days=7)
    book = book_of(tmp_path, [row(doc=soon)])
    assert any("in the future" in t for t in texts(book, "warning"))
    assert sent(tmp_path, make_runner, book) == []


@pytest.mark.parametrize("doc", [
    pytest.param("=DATE(2026,9,30)"),
    pytest.param(None),
])
def test_a_row_with_no_usable_doc_is_reported(tmp_path, doc):
    """A DOC that is an uncached formula or blank leaves the person unreachable: staff must be told in Data check."""
    book = book_of(tmp_path, [row("NODOC", doc=doc)])
    assert any("NODOC" in i.where and "DOC" in i.text for i in book.issues)


# ----------------------------------------------------------------------------- layout and headings

@pytest.mark.parametrize("heads", [
    ["doc", "name", "contact no"], ["DOC ", " NAME", "CONTACT NO  "], ["Doc", "Name", "Contact   No"],
    ["DOC", "NAME", "CONTACT_NO"],
])
def test_heading_case_and_spacing_do_not_matter(tmp_path, heads):
    """Lowercase, padded or oddly spaced headings still match."""
    book, _ = raw_book(tmp_path, [heads, [COLLECTED, "ALICE", "012-3456789"]])
    assert book.ok and [c.name for c in book.customers] == ["ALICE"]


def test_renamed_or_buried_heading_row_stops_with_a_plain_message(tmp_path):
    """Heading in row 12 (beyond the first 10 rows) or renamed to CONTACT NUMBER: fatal, plain, no traceback."""
    for grid in ([["x"]] * 11 + [["DOC", "NAME", "CONTACT NO"], [COLLECTED, "A", "012-3456789"]],
                 [["DOC", "NAME", "CONTACT NUMBER"], [COLLECTED, "A", "012-3456789"]]):
        book, _ = raw_book(tmp_path, grid)
        assert not book.ok and "Do not rename" in book.fatal[0]


def test_duplicate_doc_heading_does_not_crash_and_never_sends_to_the_wrong_person(tmp_path, make_runner):
    """Two DOC columns: the later one wins (QUESTION); no crash, and only the person with a real date is messaged."""
    book, _ = raw_book(tmp_path, [["DOC", "NAME", "CONTACT NO", "DOC"],
                                  [COLLECTED, "ALICE", "012-3456789", None],
                                  [None, "BEN", "012-3456780", COLLECTED]])
    assert book.ok
    assert [p for p, _ in sent(tmp_path, make_runner, book)] == ["60123456780"]


def test_blank_rows_and_junk_between_customers_are_skipped(tmp_path):
    """Empty rows in the middle do not stop the reading; a junk row with only a name is an error, not a customer."""
    book = book_of(tmp_path, [row("A", "012-3456781"), [None] * 6, [None, None, None, "F"], ["", "", ""],
                              [None, "JUNK ONLY", None], row("B", "012-3456782")])
    assert [c.name for c in book.customers] == ["A", "B"]
    assert any("JUNK ONLY" in i.where for i in book.issues if i.level == "error")


def test_merged_name_cell_never_messages_the_rows_below_it(tmp_path, make_runner):
    """NAME merged over three rows: only the top row has a name; the other rows are errors and get nothing."""
    path = tmp_path / "FOLLOW UP.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.append(["DOC", "NAME", "CONTACT NO"])
    for n in range(3):
        ws.append([COLLECTED, "FAMILY LIM" if n == 0 else None, f"012-345678{n}"])
    ws.merge_cells("B2:B4")
    wb.save(path)
    make_companion(path)
    book = load_book(path, TODAY)
    assert [c.name for c in book.customers] == ["FAMILY LIM"]
    assert sum("Type the NAME" in t for t in texts(book, "error")) == 2
    assert len(sent(tmp_path, make_runner, book)) == 1


@pytest.mark.parametrize("phone, landline", [
    ("03-1234 5678", True), ("082-123 456", True), ("+60 4-123 4567", True),
    ("012-3456789", False), ("011-1234 5678", False), ("+65 6123 4567", False)])
def test_a_landline_is_kept_but_listed(tmp_path, phone, landline):
    """J1: a landline can have WhatsApp Business, so it is tried, and the shop is told it will probably fail."""
    book = book_of(tmp_path, [row(phone=phone)])
    assert len(book.customers) == 1 and any("landline" in t for t in texts(book, "warning")) is landline


PLAIN = ["DOC", "NAME", "CONTACT NO"]


@pytest.mark.parametrize("state", ["hidden", "veryHidden"])
def test_hidden_sheets_are_skipped_and_listed_and_visible_ones_are_read(tmp_path, state):
    """J3: an old copy the shop hid could message a customer again on an old number. Visible sheets are all read."""
    grid = [PLAIN, [COLLECTED, "VISIBLE", "012-3456781"]]
    archive = [PLAIN, [COLLECTED, "FROM ARCHIVE", "012-3456782"], [COLLECTED, "ALSO ARCHIVED", "012-3456784"]]
    second = [PLAIN, [COLLECTED, "SECOND SHEET", "012-3456783"]]
    book, _ = raw_book(tmp_path, grid, extra_sheets=[("Archive", archive, state), ("2027", second, "visible")])
    assert sorted(c.name for c in book.customers) == ["SECOND SHEET", "VISIBLE"]
    assert any(i.level == "warning" and "'archive'" in i.where and "2 customer row(s)" in i.text for i in book.issues)
    assert any(i.level == "info" and "sheet1 (1 row), 2027 (1 row)" in i.text for i in book.issues)


def test_a_stop_on_a_hidden_sheet_still_stops_the_customer(tmp_path):
    """J3: skipping a sheet must never bring back somebody who said STOP."""
    grid = [PLAIN, [COLLECTED, "SAID STOP", "012-3456781"], [COLLECTED, "OTHER", "012-3456782"]]
    old = [[*PLAIN, "STATUS"], [COLLECTED, "SAID STOP", "012-3456781", "STOP"]]
    book, _ = raw_book(tmp_path, grid, extra_sheets=[("Archive", old, "hidden")])
    assert {c.name: c.active for c in book.customers} == {"SAID STOP": False, "OTHER": True}


def test_a_hidden_sheet_named_in_the_settings_is_read(tmp_path):
    grid = [PLAIN, [COLLECTED, "VISIBLE", "012-3456781"]]
    old = [PLAIN, [COLLECTED, "CHOSEN", "012-3456782"]]
    book, _ = raw_book(tmp_path, grid, extra_sheets=[("Archive", old, "hidden")], customer_sheet="Archive")
    assert [c.name for c in book.customers] == ["CHOSEN"]


def test_only_hidden_customer_sheets_stops_with_a_plain_message(tmp_path):
    book, _ = raw_book(tmp_path, [["Notes"]], extra_sheets=[("2026", [PLAIN, [COLLECTED, "A", "012-3456782"]], "hidden")])
    assert not book.ok and "2026" in book.fatal[0] and "Unhide" in book.fatal[0]


def test_excel_error_values_never_become_a_customer_name_or_number(tmp_path):
    """#REF! phone and an uncached NAME formula are skipped with an error; a #VALUE! DOC is a warning."""
    book = book_of(tmp_path, [row("A", "#REF!"), row("=UPPER(\"x\")", "012-3456782"), row("C", "012-3456783", doc="#VALUE!")])
    assert [c.name for c in book.customers] == ["C"] and book.customers[0].dates == {}
    assert len(texts(book, "error")) == 2 and any("not a valid date" in t for t in texts(book, "warning"))


@pytest.mark.parametrize("name", [
    pytest.param("#N/A"),
    pytest.param("#REF!"),
    pytest.param("​"),
    pytest.param("​​ "),
])
def test_a_name_that_is_not_a_name_is_not_messaged(tmp_path, name):
    """Names that are Excel errors or invisible characters must be skipped like an empty NAME, not greeted."""
    book = book_of(tmp_path, [row(name, "012-3456789")])
    assert book.customers == ()


# ----------------------------------------------------------------------------- hostile names and templates

@pytest.mark.parametrize("name", ["李小明", "ராம்", "AMY \U0001f600", "@HYPERLINK(\"http://x\",\"y\")",
                                  "+cmd|' /C calc'!A0", "<b>x</b>", "A" * 5000, "O'Brien \"Q\" & Sons\\n"])
def test_unusual_names_load_and_are_greeted_as_written(tmp_path, make_runner, name):
    """Scripts, emoji, formula-like text, markup and 5000 characters: one customer, one message, text kept as typed."""
    book = book_of(tmp_path, [row(name)])
    assert book.ok and len(book.customers) == 1
    messages = [t for _, t in sent(tmp_path, make_runner, book)]
    assert len(messages) == 1 and name.split()[0] in messages[0]                 # titled adult: first word only


@pytest.mark.parametrize("name", ["{name}", "{phone}", "{shop_name}", "{{name}}", "{title}", "%s", "{0}"])
def test_a_name_that_looks_like_a_placeholder_is_never_expanded_twice(name):
    """Substitution is single-pass: a customer named '{shop_name}' is greeted with those exact characters."""
    values = {"name": name, "shop_name": "SHOP", "phone": "6012", "title": ""}
    assert render("Hi {name} from {shop_name}", values) == f"Hi {name} from SHOP"


def test_a_name_with_a_placeholder_survives_the_whole_pipeline(tmp_path, make_runner):
    """End to end: name '{shop_name}' is sent literally, once (the title goes in front: 'Ms. {shop_name}')."""
    book = book_of(tmp_path, [row("{shop_name}")])
    messages = [t for _, t in sent(tmp_path, make_runner, book)]
    assert len(messages) == 1 and "{shop_name}" in messages[0] and "Test Optical" not in messages[0].split("{shop_name}")[0]


@pytest.mark.parametrize("text", ["{nmae}", "{name", "name}", "{{name}}", "{0}", "{__class__}", "{name.__class__}",
                                  "{ name }", "{}", "{name!r}", "{name:>10}", "{na me}", "   ", "", "Hi {name} {", "}{"])
def test_malformed_templates_are_all_rejected_at_load(text):
    """Typos, unbalanced or format-spec braces and empty text each give at least one plain problem."""
    assert template_problems(text, {"name", "shop_name"})


@pytest.mark.parametrize("text", ["Hi {name} 100% %s %(x)s $HOME ${shop_name}", "{NAME} {Shop_Name}", "Hi {name}\n❤", pytest.param("x" * 100_000, id="100k-chars")])
def test_odd_but_valid_templates_are_accepted_and_rendered_literally(text):
    """Percent signs, dollar signs, mixed case, emoji and a 100k-character body pass; nothing is interpreted. (QUESTION: no length limit.)"""
    assert template_problems(text, {"name", "shop_name"}) == []
    out = render(text, {"name": "A", "shop_name": "S"})
    assert "%s" not in text or "%s" in out


@pytest.mark.parametrize("values", [{}, {"name": ""}, {"name": None}])
def test_empty_placeholder_value_blocks_the_message(values):
    """No value (missing, empty, None) for {name} raises MissingValue: the message is not sent half-empty."""
    with pytest.raises((MissingValue, TypeError)) as caught:
        render("Hi {name}", values)
    assert caught.type is MissingValue or values == {"name": None}


def test_empty_name_with_a_title_still_blocks_the_message():
    """render('Hi {name}', name='' + title 'Mr.', auto_title) must refuse, not send 'Hi Mr. '."""
    with pytest.raises(MissingValue):
        render("Hi {name}", {"name": "", "title": "Mr."}, auto_title=True)


@pytest.mark.parametrize("name, gender_title, shown", [
    ("Drake Lim", "Mr.", "Mr. Drake"), ("Enrique", "Mr.", "Mr. Enrique"), ("Encik Ali", "Mr.", "Encik Ali"),
    ("  Dr. Wong", "Ms.", "  Dr. Wong"), ("MS CHEN", "Ms.", "MS CHEN"), ("Amy", "", "Amy"), ("", "Ms.", "Ms. "),
])
def test_titled_name_never_doubles_a_title_and_does_not_mistake_names_for_honorifics(name, gender_title, shown):
    """'Drake' and 'Enrique' are not 'Dr'/'En'; existing honorifics are kept; no title means the name unchanged."""
    assert titled_name(name, gender_title) == shown


# ----------------------------------------------------------------------------- dedup and identity

def test_question_a_couple_with_one_letter_different_names_on_one_visit_is_merged_into_one_person(tmp_path):
    """QUESTION: 'TAN AH KOW' / 'TAN AH KAW' (same phone, same DOC) are merged: one of two real people is not messaged."""
    book = book_of(tmp_path, [row("TAN AH KOW", gender="M"), row("TAN AH KAW", gender="F")])
    assert len({c.person for c in book.customers}) == 1 and any("differ only slightly" in t for t in texts(book))


def test_same_name_pair_on_different_doc_or_different_phone_stays_two_people(tmp_path):
    """Similar names are merged only for the same number AND the same DOC; otherwise they are separate people."""
    other_day = COLLECTED - timedelta(days=1)
    book = book_of(tmp_path, [row("TAN AH KOW"), row("TAN AH KAW", doc=other_day),
                              row("LEE MEI", "012-3456780"), row("LEE MEI", "012-3456781")])
    assert len({c.person for c in book.customers}) == 4


def test_a_child_is_never_merged_into_a_parent_with_a_similar_name(tmp_path):
    """Merging is for adults only: 'ALI' (KID) and 'ALI B' (adult) on one number stay two people."""
    book = book_of(tmp_path, [row("ALI B ABU", item="SV"), row("ALI BIN ABU", item="KID")])
    assert len({c.person for c in book.customers}) == 2


def test_name_typo_merge_survives_row_order_and_three_spellings(tmp_path):
    """The surviving identity is the same whichever row comes first, and a chain of typos collapses to one person."""
    spellings = ["ALI BIN ABU", "ALI B ABU", "ALI BN ABU"]
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    one = book_of(tmp_path / "a", [row(n) for n in spellings])
    two = book_of(tmp_path / "b", [row(n) for n in reversed(spellings)])
    assert {c.person for c in one.customers} == {c.person for c in two.customers}
    assert len({c.person for c in one.customers}) == 1


def test_one_customer_typed_in_different_formats_is_one_identity():
    """Case, extra spaces and +60 versus 0 prefix do not create a second person; a different name does."""
    a = person_key(read_phone("012-3456789", "60")[0], "Alice  Tan")
    assert a == person_key(read_phone("+60 12 345 6789", "60")[0], " ALICE TAN ")
    assert a != person_key("60123456789", "ALICE TAM")


# ----------------------------------------------------------------------------- opt-out list

def _opt_out(tmp_path, entries, header="phone"):
    path = make_log(tmp_path, [row("A", "012-3456789"), row("B", "012-3456780")])
    make_companion(path)

    def apply(wb):
        ws = wb["Opt-out"]
        ws["A1"] = header
        for n, value in enumerate(entries, start=2):
            ws.cell(n, 1, value)
    edit_workbook(settings_file_for(path), apply)
    return load_book(path, TODAY)


@pytest.mark.parametrize("entry", ["+60 12-345 6789", 60123456789.0, "012 345 6789", "(self) 0123456789", "0123456789 / 0139999999"])
def test_opt_out_matches_however_the_number_was_typed(tmp_path, entry):
    """Opt-out numbers typed in any of the usual ways stop that person only."""
    book = _opt_out(tmp_path, [entry])
    assert {c.name: c.active for c in book.customers} == {"A": False, "B": True}


def test_garbage_and_blank_opt_out_lines_are_reported_and_stop_nobody(tmp_path):
    """'abc' is a warning; blank lines are ignored; neither opts out anyone else."""
    book = _opt_out(tmp_path, ["abc", None, "   "])
    assert all(c.active for c in book.customers) and any("not a valid phone" in t for t in texts(book, "warning"))


def test_an_unreadable_opt_out_sheet_must_not_leave_opted_out_people_messageable(tmp_path):
    """Opt-out heading changed to 'Phone Number': nobody may be messaged until it is fixed."""
    book = _opt_out(tmp_path, ["012-3456789"], header="Phone Number")
    assert not book.ok or not any(c.eligible for c in book.customers)


# ----------------------------------------------------------------------------- settings and rules

@pytest.mark.parametrize("key, value", [
    ("max_per_day", 9999), ("max_per_day", 0), ("max_per_day", -1), ("batch_size", 51), ("gap_min_seconds", -5),
    ("gap_max_seconds", 99999), ("send_end", "25:00"), ("send_start", "9am"), ("start_date", "garbage"),
    ("start_date", "2026-13-45"), ("missed_visible_days", 366), ("check_every_minutes", 0), ("country_code", "1234"),
    ("country_code", "+"), ("timezone", "Asia/Kuala Lumpur"), ("timezone", "../../etc/passwd"), ("shop_name", "   "),
])
def test_bad_setting_values_stop_the_app_and_name_the_setting(tmp_path, key, value):
    """Out-of-range or garbage settings are fatal with a plain message that names the setting (never clamped silently)."""
    book = book_of(tmp_path, [row()], **{key: value})
    assert not book.ok and key in " ".join(book.fatal) and "Traceback" not in " ".join(book.fatal)


def test_gap_min_above_gap_max_is_refused(tmp_path):
    """A shortest pause longer than the longest pause is fatal."""
    book = book_of(tmp_path, [row()], gap_min_seconds=90, gap_max_seconds=30)
    assert not book.ok and "gap_min_seconds" in " ".join(book.fatal)


def test_unknown_setting_key_is_harmless_and_duplicate_key_last_row_wins(tmp_path):
    """QUESTION: an unknown key loads fine; a duplicated key silently takes the LAST row."""
    path = make_log(tmp_path, [row()])
    make_companion(path, favourite_colour="blue")
    edit_workbook(settings_file_for(path), lambda wb: wb["Settings"].append(["max_per_day", 7, ""]))
    book = load_book(path, TODAY)
    assert book.ok and book.settings.max_per_day == 7 and book.settings.extra["favourite_colour"] == "blue"


def _edit_rule(book_path, rule_id, **cells):
    def apply(wb):
        ws = wb["Rules"]
        heads = [c.value for c in ws[1]]
        for r in ws.iter_rows(min_row=2):
            if r[0].value == rule_id:
                for key, value in cells.items():
                    r[heads.index(key)].value = value
    edit_workbook(settings_file_for(book_path), apply)


@pytest.mark.parametrize("cells", [
    {"offset_days": 5000}, {"offset_days": "abc"}, {"grace_days": 366}, {"grace_days": -1}, {"enabled": "maybe"},
    {"when": "sometimes"}, {"audience": "everyone"}, {"message": "no_such_message"}, {"date_column": "no_such_column"},
])
def test_a_bad_rule_row_switches_only_that_rule_off_and_says_why(tmp_path, cells):
    """One bad value turns off that rule with an error naming it; the other rules keep working."""
    path = make_log(tmp_path, [row()])
    make_companion(path)
    _edit_rule(path, "F1", **cells)
    book = load_book(path, TODAY)
    assert book.ok and "f1" not in {r.id for r in book.rules} and "f3" in {r.id for r in book.rules}
    assert any("f1" in i.where and i.level == "error" for i in book.issues)


def test_duplicate_rule_id_second_copy_is_ignored(tmp_path):
    """A pasted-twice rule id: first wins, the copy is an error, so one message per person, not two."""
    path = make_log(tmp_path, [row()])
    make_companion(path)
    edit_workbook(settings_file_for(path), lambda wb: wb["Rules"].append(
        ["F1", "copy", "Yes", "Adult", "Every time", "doc", 1, 10, "followup_1_adult", "FU1", ""]))
    book = load_book(path, TODAY)
    assert [r.id for r in book.rules].count("f1") == 1 and any("duplicate rule id" in t for t in texts(book, "error"))


def test_a_rule_pointing_at_a_message_with_a_typo_is_off_so_nothing_goes_out(tmp_path, make_runner):
    """A broken message disables the rules that use it; the shop's other messages still go."""
    path = make_log(tmp_path, [row()])
    make_companion(path)
    edit_workbook(settings_file_for(path), lambda wb: wb["Messages"].cell(2, 2, "Hi {nmae}, welcome"))
    book = load_book(path, TODAY)
    assert "f1" not in {r.id for r in book.rules} and sent(tmp_path, make_runner, book) == []


@pytest.mark.parametrize("grace, today_offset, state", [
    (0, 0, "due"), (0, 1, "missed"), (0, 30, "missed"), (0, 31, None), (5, 5, "due"), (5, 6, "missed"), (5, -1, None),
])
def test_classify_edges(grace, today_offset, state):
    """Day-exact boundaries of due / missed / dropped (missed stays visible 30 days)."""
    due = date(2026, 10, 1)
    got = classify(due, due + timedelta(days=today_offset), grace, 30)
    assert (got.value if got else None) == state


def test_question_negative_offset_creates_a_follow_up_dated_before_the_visit():
    """QUESTION: offset_days -5 is accepted; a visit yesterday is already 'due' (dated 6 days ago, before the visit)."""
    c = customer(dates={"first_visit_date": TODAY - timedelta(days=1)})
    out = evaluate([c], [rule(offset_days=-5, grace_days=10)], TODAY, date(2026, 1, 1), 30)
    assert len(out) == 1 and out[0].due_date < c.dates["first_visit_date"]


def test_nothing_due_before_start_date_and_opted_out_people_are_never_due():
    """The baseline hides old history; an inactive customer is never returned."""
    c = customer(dates={"first_visit_date": TODAY - timedelta(days=4)})
    assert evaluate([c], [rule(grace_days=10)], TODAY, TODAY + timedelta(days=1), 30) == []
    assert evaluate([customer(active=False, dates=c.dates)], [rule(grace_days=10)], TODAY, date(2026, 1, 1), 30) == []


# ----------------------------------------------------------------------------- damaged and locked files

@pytest.mark.parametrize("damage", ["empty", "truncated", "garbage"])
@pytest.mark.parametrize("which", ["data", "settings"])
def test_damaged_files_stop_with_a_plain_message(tmp_path, damage, which):
    """0-byte, half-saved and random-bytes files (customer or settings file) give a fatal plain message, no traceback."""
    path = make_log(tmp_path, [row()])
    make_companion(path)
    target = path if which == "data" else settings_file_for(path)
    good = target.read_bytes()
    target.write_bytes({"empty": b"", "truncated": good[: len(good) // 2], "garbage": os.urandom(2048)}[damage])
    book = load_book(path, TODAY)
    assert not book.ok and book.fatal and "Traceback" not in book.fatal[0]


def test_locked_file_says_to_close_excel(tmp_path, monkeypatch):
    """A file Excel holds open (PermissionError on reading) gives the 'close it in Excel' message and no crash."""
    path = make_log(tmp_path, [row()])
    make_companion(path)

    def locked(*_a, **_k):
        raise PermissionError("in use")
    monkeypatch.setattr("followup_desk.workbook.Path.read_bytes", locked)
    assert "Close it in Excel" in load_book(path, TODAY).fatal[0]


def test_loading_leaves_no_copy_of_customer_data_on_disk(tmp_path, monkeypatch):
    """The files are read into memory: a copy in %TEMP% would stay behind after a power cut."""
    path = make_log(tmp_path, [row()])
    make_companion(path)

    def no_temp(*_a, **_k):
        raise AssertionError("a temporary copy was made")
    for name in ("mkdtemp", "mkstemp", "NamedTemporaryFile", "TemporaryFile"):
        monkeypatch.setattr(tempfile, name, no_temp)
    assert load_book(path, TODAY).ok


def test_read_only_shop_file_loads_and_is_byte_identical_afterwards(tmp_path):
    """Invariant 1: a read-only file loads fine; its SHA-256 and read-only flag are unchanged after loading."""
    path = make_log(tmp_path, [row()])
    make_companion(path)
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    os.chmod(path, stat.S_IREAD)
    try:
        book = load_book(path, TODAY)
        assert book.ok and len(book.customers) == 1
        assert hashlib.sha256(path.read_bytes()).hexdigest() == before and not os.access(path, os.W_OK)
    finally:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)


def test_loading_hostile_content_leaves_both_files_untouched(tmp_path):
    """Invariant 1 again with formula, error and script-laden cells: neither file changes by a single byte."""
    path = make_log(tmp_path, [row("=HYPERLINK(\"x\")", "#REF!"), row("​", "abc", doc="5/12/26"), row("{name}")])
    conf = make_companion(path)
    digests = lambda: [hashlib.sha256(p.read_bytes()).hexdigest() for p in (path, conf)]  # noqa: E731
    before = digests()
    load_book(path, TODAY)
    assert digests() == before
