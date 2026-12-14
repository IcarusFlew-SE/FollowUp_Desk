"""The shop's own customer log (e.g. 'FOLLOW UP.xlsx'): one Excel table, one row per collection.

The fixture copies the client's real layout (headings, an Excel Table, DOC+14 / DOC+270 formula columns,
thousands of pre-filled formula rows, notes after phone numbers, repeated order rows) with made-up people.
"""
import hashlib
import sqlite3
from datetime import date, datetime, timedelta

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.table import Table

from followup_desk.sender import FakeSender
from followup_desk.template import build_settings_workbook
from followup_desk.workbook import is_shop_log, load_book, settings_file_for
from tests.conftest import NOW, TODAY, edit_workbook, set_setting

HEAD = ["DOC", "NAME", "CONTACT NO", "GENDER", "OR NO", "ITEM TYPE", "1ST FOLLOW UP", "2ND FOLLOW UP",
        "KID FOLLOW UP 1", "KID FOLLOW UP 2", "KID FOLLOW UP 3", "KID FOLLOW UP 4", "KID FOLLOW UP 5", "KID FOLLOW UP 6"]
COLLECTED = datetime(2026, 9, 30)                           # + 14 days = TODAY: 1st follow-up due
NINE_MONTHS_AGO = datetime.combine(TODAY, datetime.min.time()) - timedelta(days=270)   # 2nd follow-up due


def rows():
    return [
        [COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"],
        *[[COLLECTED, "MAY", "012-5550101", "F", 2952, "SV"] for _ in range(5)],   # repeated order rows
        [COLLECTED, "BEN LIM", "016-5550202(M)", "M", 103, "KID"],                  # child, mother's number
        [COLLECTED, "MRS LIM", "016-5550202", "F", 104, "MF"],                      # the mother herself
        [COLLECTED, "SIEW", "+65-97770011", "F", 105, "SV"],                        # Singapore number
        [NINE_MONTHS_AGO, "ALICE TAN", "012-3456789", "F", 90, "C/L"],              # an earlier collection
        [COLLECTED, "NO PHONE", None, "M", 107, "SV"],
        [datetime(2027, 11, 17), "FUTURE TYPO", "013-1111111", "M", 108, "SV"],
        ["not a date", "BAD DATE", "013-2222222", "M", 109, "SV"],
    ]


def make_log(folder, data=None, blank_formula_rows=40):
    path = folder / "FOLLOW UP.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.append(HEAD)
    for r, row in enumerate(data if data is not None else rows(), start=2):
        ws.append(list(row) + [f"=A{r}+14", f"=Table1[[#This Row],[DOC]]+270"])
    start = ws.max_row + 1
    for r in range(start, start + blank_formula_rows):         # as Excel saves them: cached 14 Jan 1900 values
        ws.append([None] * 6 + [datetime(1900, 1, 14), datetime(1900, 9, 26)])
    ws.add_table(Table(displayName="Table1", ref=f"A1:N{ws.max_row}"))
    wb.save(path)
    return path


def make_companion(log_path, **settings):
    path = build_settings_workbook(settings_file_for(log_path), today=TODAY)
    for key, value in {"shop_name": "Test Optical", "start_date": "2026-01-01",
                       "gap_min_seconds": 0, "gap_max_seconds": 0, "batch_size": 50, **settings}.items():
        set_setting(path, key, value)
    return path


@pytest.fixture
def log_xlsx(tmp_path):
    path = make_log(tmp_path)
    make_companion(path)
    return path


def due_set(plan):
    return {(p.due.customer.name, p.due.rule.id) for p in plan.due}


def test_the_shops_file_is_recognised_and_loaded_as_it_is(log_xlsx):
    assert is_shop_log(log_xlsx)
    book = load_book(log_xlsx, TODAY)
    assert book.ok and book.settings_file == str(settings_file_for(log_xlsx))
    assert len(book.rules) == 10 and len(book.messages) == 7
    names = [c.name for c in book.customers]
    assert "NO PHONE" not in names                       # skipped with an error, never guessed
    assert len(names) == 12                              # the 40 formula-only rows are not customers
    assert not any("ROW" in c.id for c in book.customers if c.name != "BAD DATE")   # OR NO is the shown id


def test_the_shops_file_is_never_modified(log_xlsx, make_runner):
    before = hashlib.sha256(log_xlsx.read_bytes()).hexdigest()
    runner, _ = make_runner()
    runner.cycle(load_book(log_xlsx, TODAY), NOW)
    assert hashlib.sha256(log_xlsx.read_bytes()).hexdigest() == before


def test_follow_ups_count_from_doc_not_from_the_formula_columns(log_xlsx, make_runner):
    runner, _ = make_runner()
    plan = runner.plan(load_book(log_xlsx, TODAY), NOW)
    assert due_set(plan) == {("ALICE TAN", "f1"), ("MAY", "f1"), ("MRS LIM", "f1"), ("SIEW", "f1"),
                             ("ALICE TAN", "f3")}   # BEN LIM is a child: his first check-up is 180 days out


def test_repeated_order_rows_are_messaged_once_and_reported(log_xlsx, make_runner):
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = load_book(log_xlsx, TODAY)
    for _ in range(3):
        runner.cycle(book, NOW)
    to_may = [t for p, t in sender.sent if p == "60125550101"]
    assert len(to_may) == 1
    assert any(i.level == "info" and "5 rows for the same customer" in i.text for i in book.issues)
    assert len(sender.sent) == len(set(sender.sent)) == 5   # the child's first check-up is 180 days out


def add_sheet(log_path, title, data):
    """A second sheet (e.g. started for a new year), with a title line above its heading row."""
    def apply(wb):
        ws = wb.create_sheet(title)
        ws.append([f"CUSTOMERS {title}"])
        ws.append(HEAD[:6])
        for row in data:
            ws.append(row)
    edit_workbook(log_path, apply)


def test_customers_on_every_matching_sheet_are_read(log_xlsx, make_runner):
    add_sheet(log_xlsx, "2027", [
        [COLLECTED, "NEW SHEET", "017-5550001", "F", None, "SV"],
        [COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"],     # also on Sheet1 for the same DOC
        [COLLECTED, "NO PHONE 2", None, "M", 201, "SV"],
    ])
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = load_book(log_xlsx, TODAY)
    runner.cycle(book, NOW)
    assert "60175550001" in {p for p, _ in sender.sent}                  # the new sheet's customer
    assert len([t for p, t in sender.sent if p == "60123456789"]) == 2      # f1 + f3 once, not twice
    new = next(c for c in book.customers if c.name == "NEW SHEET")
    assert new.id == "2027:ROW3"                                          # no clash with Sheet1's ROW ids
    assert any(i.where == "Customer file sheet '2027' row 5 (NO PHONE 2)" for i in book.issues)


def test_customer_sheet_setting_limits_reading_to_one_sheet(log_xlsx):
    add_sheet(log_xlsx, "2027", [[COLLECTED, "NEW SHEET", "017-5550001", "F", None, "SV"]])
    set_setting(settings_file_for(log_xlsx), "customer_sheet", "2027")
    names = {c.name for c in load_book(log_xlsx, TODAY).customers}
    assert names == {"NEW SHEET"}


def test_parent_and_child_sharing_a_number_each_get_their_own_message(tmp_path, make_runner):
    kid_doc = datetime.combine(TODAY, datetime.min.time()) - timedelta(days=180)      # first check-up due today
    path = make_log(tmp_path, [[kid_doc, "BEN LIM", "016-5550202", "M", 103, "KID"],
                               [COLLECTED, "MRS LIM", "016-5550202", "F", 104, "MF"]])
    make_companion(path)
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(path, TODAY), NOW)
    to_family = sorted(t for p, t in sender.sent if p == "60165550202")
    assert len(to_family) == 2
    assert any("BEN LIM" in t and "6 months" in t for t in to_family)  # the kids' message
    assert any(t.startswith("Hi MRS LIM") for t in to_family)


def test_a_name_typo_on_the_same_number_and_doc_is_one_person_but_a_couple_is_two(tmp_path, make_runner):
    path = make_log(tmp_path, [[COLLECTED, "ALI B ABU", "012-5550001", "M", 201, "SV"],
                               [COLLECTED, "ALI BIN ABU", "012-5550001", "M", 202, "SV"],     # typo: one person
                               [COLLECTED, "TAN AH KOW", "012-5550002", "M", 203, "SV"],
                               [COLLECTED, "LEE MEI LING", "012-5550002", "F", 204, "SV"]])   # couple: two people
    make_companion(path)
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = load_book(path, TODAY)
    for _ in range(2):
        runner.cycle(book, NOW)
    assert [p for p, _ in sender.sent].count("60125550001") == 1
    assert [p for p, _ in sender.sent].count("60125550002") == 2
    assert sum("names differ only slightly" in i.text for i in book.issues) == 1


def test_overseas_numbers_keep_their_own_country_code(log_xlsx):
    siew = next(c for c in load_book(log_xlsx, TODAY).customers if c.name == "SIEW")
    assert siew.phone == "6597770011"                     # not 60 65..., which would be a stranger


def test_a_number_without_0_or_plus_is_read_only_when_its_country_is_clear(tmp_path, make_runner):
    path = make_log(tmp_path, [[COLLECTED, "SG NO PLUS", "6593870011", "F", 1, "SV"],    # Singapore, '+' forgotten
                               [COLLECTED, "ZERO DROPPED", 123456789, "F", 2, "SV"],     # Excel dropped the 0
                               [COLLECTED, "CN NO PLUS", "13812345678", "F", 3, "SV"],   # China mobile, no +86
                               [COLLECTED, "UNCLEAR", "97770011", "F", 4, "SV"],         # Kelantan landline or SG?
                               [COLLECTED, "CN PLUS", "+86 138 1234 5678", "F", 5, "SV"],
                               [COLLECTED, "SG TOO LONG", "+65 9387 00110", "F", 6, "SV"]])
    make_companion(path)
    book = load_book(path, TODAY)
    phones = {c.name: c.phone for c in book.customers}
    assert phones == {"SG NO PLUS": "6593870011", "ZERO DROPPED": "60123456789", "CN NO PLUS": "8613812345678",
                      "CN PLUS": "8613812345678", "SG TOO LONG": "65938700110"}    # UNCLEAR is held, never guessed
    by_row = {i.where.split(" (")[0]: (i.level, i.text) for i in book.issues if "CONTACT NO" in i.text}
    assert by_row["Customer file row 2"][0] == "warning" and "Singapore" in by_row["Customer file row 2"][1]
    assert "Customer file row 3" not in by_row
    assert by_row["Customer file row 4"][0] == "warning" and "China" in by_row["Customer file row 4"][1]
    assert by_row["Customer file row 5"][0] == "error" and "country is unclear" in by_row["Customer file row 5"][1]
    assert "Customer file row 6" not in by_row
    assert "unusual length for Singapore" in by_row["Customer file row 7"][1]
    note = next(i.text for i in book.issues if i.where == "Customer file CONTACT NO")
    assert "China 2" in note and "Singapore 2" in note and "Malaysia 1" in note
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(book, NOW)
    assert not any(p.endswith("97770011") for p, _ in sender.sent)


def test_a_malaysian_mobile_with_the_wrong_digit_count_is_flagged(tmp_path):
    path = make_log(tmp_path, [[COLLECTED, "SHORT 011", "011-2345678", "F", 1, "SV"],      # 011 needs 8 digits
                               [COLLECTED, "LONG 012", "012-34567890", "F", 2, "SV"],      # 012 needs 7
                               [COLLECTED, "GOOD 011", "011-23456789", "F", 3, "SV"],
                               [COLLECTED, "GOOD 012", "012-3456789", "F", 4, "SV"],
                               [COLLECTED, "LANDLINE", "03-12345678", "F", 5, "SV"],       # not a mobile: no opinion
                               [COLLECTED, "OVERSEAS", "+65 9387 0011", "F", 6, "SV"]])
    make_companion(path)
    book = load_book(path, TODAY)
    flagged = {i.where for i in book.issues if "digit too many or too few" in i.text}
    assert flagged == {"Customer file row 2 (SHORT 011)", "Customer file row 3 (LONG 012)"}
    assert len(book.customers) == 6                     # warn only: every row is still read, nothing is changed


def test_correcting_item_type_after_a_follow_up_went_out_does_not_send_it_again(tmp_path, make_runner):
    path = make_log(tmp_path, [[COLLECTED, "BEN LIM", "016-5550202", "M", 103, "SV"]])   # typed as adult
    make_companion(path)
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(path, TODAY), NOW)
    assert [t for _, t in sender.sent if "Hi Mr. BEN," in t]                   # F1, adult wording
    edit_workbook(path, lambda wb: wb["Sheet1"].__setitem__("F2", "KID"))        # staff correct ITEM TYPE
    book = load_book(path, TODAY)
    assert book.customers[0].kind.value == "child"
    assert not runner.plan(book, NOW).due                                       # his first check-up is 180 days out
    runner.cycle(book, NOW)
    assert len(sender.sent) == 1


@pytest.mark.parametrize("item_type, kind", [("KID", "child"), ("KIDS", "child"), ("KID SV", "child"),
                                             ("SV/KID", "child"), ("kid", "child"), ("SV", "adult"),
                                             ("MF/OF", "adult"), (None, "adult")])
def test_an_item_type_containing_kid_means_a_child(tmp_path, item_type, kind):
    path = make_log(tmp_path, [[COLLECTED, "X", "012-3456789", "M", 1, item_type]])
    make_companion(path)
    assert load_book(path, TODAY).customers[0].kind.value == kind


def test_implausible_dates_are_reported_and_not_used(log_xlsx):
    book = load_book(log_xlsx, TODAY)
    found = {i.where: (i.level, i.text) for i in book.issues}
    future = next(v for k, v in found.items() if "FUTURE TYPO" in k)
    assert future[0] == "error" and "future" in future[1]
    assert next(c for c in book.customers if c.name == "FUTURE TYPO").dates == {}
    bad = next(v for k, v in found.items() if "BAD DATE" in k)
    assert bad[0] == "warning" and "not a valid date" in bad[1]


def test_a_doc_a_few_days_ahead_is_kept_with_a_warning(tmp_path):
    path = make_log(tmp_path, [[datetime(2026, 10, 20), "SOON", "012-0000001", "M", 1, "SV"]])
    make_companion(path)
    book = load_book(path, TODAY)
    assert book.customers[0].dates and book.issues[0].level == "warning"


def test_opt_out_sheet_stops_messages_without_touching_the_shops_file(log_xlsx, make_runner):
    edit_workbook(settings_file_for(log_xlsx), lambda wb: wb["Opt-out"].append(["+60 12-555 0101", "May"]))
    runner, _ = make_runner()
    plan = runner.plan(load_book(log_xlsx, TODAY), NOW)
    assert "MAY" not in {n for n, _ in due_set(plan)}


def test_an_optional_status_column_in_the_shops_file_is_honoured(tmp_path, make_runner):
    data = [r + [None] * 5 for r in rows()[:1]]
    path = make_log(tmp_path, data)
    edit_workbook(path, lambda wb: (wb["Sheet1"].__setitem__("L1", "STATUS"), wb["Sheet1"].__setitem__("L2", "Stop")))
    make_companion(path)
    runner, _ = make_runner()
    assert not runner.plan(load_book(path, TODAY), NOW).due


def test_the_send_history_holds_no_names_or_numbers(log_xlsx, tmp_path, make_runner):
    runner, store = make_runner(db="ledger.db")
    runner.cycle(load_book(log_xlsx, TODAY), NOW)
    store.close()
    dump = "\n".join(sqlite3.connect(tmp_path / "ledger.db").iterdump())
    assert "MAY" not in dump and "5550101" not in dump and "3456789" not in dump


def test_a_new_row_typed_in_later_is_picked_up_without_resending_the_others(log_xlsx, make_runner):
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(log_xlsx, TODAY), NOW)
    first = len(sender.sent)

    def add(wb):
        ws = wb["Sheet1"]
        ws.insert_rows(2)                                    # staff insert a row at the top, shifting all rows
        for col, value in enumerate([COLLECTED, "NEW PERSON", "019-8888888", "M", 200, "SV"], start=1):
            ws.cell(2, col, value)
    edit_workbook(log_xlsx, add)
    runner.cycle(load_book(log_xlsx, TODAY), NOW)
    assert len(sender.sent) == first + 1 and sender.sent[-1][0] == "60198888888"


def test_without_a_shop_name_nothing_can_be_sent(tmp_path):
    path = make_log(tmp_path)
    build_settings_workbook(settings_file_for(path), today=TODAY)       # untouched starter
    book = load_book(path, TODAY)
    assert not book.ok and "shop_name" in book.fatal[0]


def test_missing_companion_file_says_what_to_do(tmp_path):
    path = make_log(tmp_path)
    book = load_book(path, TODAY)
    assert not book.ok and "FollowUp Settings.xlsx" in book.fatal[0] and "Choose a different file" in book.fatal[0]


def test_renamed_heading_works_after_updating_the_setting(tmp_path, make_runner):
    path = make_log(tmp_path, rows()[:1])
    edit_workbook(path, lambda wb: wb["Sheet1"].__setitem__("C1", "PHONE"))
    make_companion(path, col_phone="PHONE")
    runner, _ = make_runner()
    assert due_set(runner.plan(load_book(path, TODAY), NOW)) == {("ALICE TAN", "f1")}


def test_starter_settings_messages_offer_a_way_to_stop(tmp_path):
    path = build_settings_workbook(tmp_path / "s.xlsx", today=TODAY)
    texts = [r[1] for r in load_workbook(path)["Messages"].iter_rows(min_row=2, values_only=True) if r[1]]
    assert texts and all("Reply STOP" in t for t in texts)


def test_the_followup_workbook_format_is_not_mistaken_for_a_shop_log(demo_xlsx):
    assert not is_shop_log(demo_xlsx)


# ----------------------------------------------------------------------------- typed follow-up dates (due_column)

def make_typed_log(folder, data):
    """Rows of DOC, NAME, CONTACT NO, GENDER, OR NO, ITEM TYPE, 1ST FOLLOW UP, 2ND FOLLOW UP as typed by staff."""
    path = folder / "FOLLOW UP.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.append(HEAD)
    for row in data:
        ws.append(list(row))
    wb.save(path)
    make_companion(path)
    return path


def _due_dates(path, today):
    from followup_desk.store import Store
    from followup_desk.runner import Runner
    from followup_desk.sender import FakeSender
    now = datetime.combine(today, datetime.min.time().replace(hour=12)).replace(tzinfo=NOW.tzinfo)
    plan = Runner(Store(":memory:"), FakeSender(), lambda: now).plan(load_book(path, today), now)
    return {(p.due.customer.name, p.due.rule.id, p.due.due_date) for p in plan.due + plan.missed}


def test_a_follow_up_date_typed_by_staff_is_used(tmp_path):
    """Seen on a real test: DOC 1 Nov and 1ST FOLLOW UP typed as 14 Nov. It must be due on 14 Nov, not DOC+14."""
    doc = datetime(2026, 10, 1)
    path = make_typed_log(tmp_path, [[doc, "TYPED", "012-3456789", "M", 1, "SV",
                                      datetime(2026, 10, 14), datetime(2027, 1, 18)]])
    assert ("TYPED", "f1", TODAY) in _due_dates(path, TODAY)                     # typed 14 Oct, DOC+14 = 15 Oct
    assert ("TYPED", "f3", date(2027, 1, 18)) in _due_dates(path, date(2027, 1, 18))


def test_a_blank_or_unusable_follow_up_date_falls_back_to_doc_plus_offset(tmp_path):
    doc = datetime(2026, 9, 30)                                                   # + 14 = TODAY
    path = make_typed_log(tmp_path, [
        [doc, "BLANK", "012-1111111", "M", 1, "SV", None, None],                  # formula values lost
        [doc, "ABSURD", "012-2222222", "M", 2, "SV", datetime(2418, 8, 11), None],  # typed over, seen in real file
        [doc, "BEFORE DOC", "012-3333333", "M", 3, "SV", datetime(2026, 9, 1), None],
        [doc, "TEXT", "012-4444444", "M", 4, "SV", "call first", None],
    ])
    due = _due_dates(path, TODAY)
    for name in ("BLANK", "ABSURD", "BEFORE DOC", "TEXT"):
        assert (name, "f1", TODAY) in due, name
    notes = {i.where.split("(")[1].rstrip(")"): i for i in load_book(path, TODAY).issues if "is used instead" in i.text}
    assert set(notes) == {"ABSURD", "BEFORE DOC", "TEXT"}                       # a blank cell needs no note
    assert all(n.level == "info" and "DOC + 14 days is used instead" in n.text for n in notes.values())


def test_changing_a_typed_follow_up_date_after_it_was_sent_does_not_send_it_again(tmp_path, make_runner):
    doc = datetime(2026, 9, 25)
    path = make_typed_log(tmp_path, [[doc, "MOVED", "012-3456789", "M", 1, "SV", datetime(2026, 10, 14), None]])
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(path, TODAY), NOW)
    assert len(sender.sent) == 1
    edit_workbook(path, lambda wb: wb["Sheet1"].__setitem__("G2", datetime(2026, 10, 14) - timedelta(days=1)))
    runner.cycle(load_book(path, TODAY), NOW)
    assert len(sender.sent) == 1                       # the once-only key is the DOC, not the typed date


def test_an_old_settings_file_without_due_column_keeps_counting_from_doc(tmp_path):
    doc = datetime(2026, 10, 1)
    path = make_typed_log(tmp_path, [[doc, "OLD", "012-3456789", "M", 1, "SV", datetime(2026, 10, 14), None]])
    edit_workbook(settings_file_for(path), lambda wb: wb["Rules"].delete_cols(11))   # as files made before this change
    due = _due_dates(path, date(2026, 10, 15))
    assert ("OLD", "f1", date(2026, 10, 15)) in due and not _due_dates(path, TODAY)


def test_a_mistyped_future_year_gets_a_suggestion_from_the_rows_around_it(tmp_path):
    path = make_typed_log(tmp_path, [
        [datetime(2024, 8, 2), "A", "012-1111111", "M", 1, "SV"],
        [datetime(2024, 8, 3), "B", "012-2222222", "M", 2, "SV"],
        [datetime(2027, 8, 4), "TYPO", "012-3333333", "M", 3, "SV"],             # as rows 930 / 1928 of the real file
        [datetime(2024, 8, 6), "C", "012-4444444", "M", 4, "SV"],
    ])
    error = next(i for i in load_book(path, TODAY).issues if "TYPO" in i.where)
    assert error.level == "error" and "did you mean 04 Aug 2024?" in error.text


def test_data_check_summary_reads_as_one_plain_line():
    from followup_desk.gui import check_summary
    issues = [("a", ("ERROR", "", "")), ("b", ("WARNING", "", "")), ("c", ("WARNING", "", "")), ("d", ("INFO", "", ""))]
    assert check_summary(1614, issues, 18) == ("1,614 customer rows read (18 children): 1 to fix, "
                                               "2 to double-check, 1 notes, no action needed.")
    assert check_summary(3, []) == "3 customer rows read: no problems found."


def test_title_follows_gender_for_adults_and_is_left_out_for_children_and_unknown(tmp_path):
    path = make_log(tmp_path, [[COLLECTED, "AMY", "012-3456789", "F", 1, "SV"],
                               [COLLECTED, "BOB", "013-3456789", "m", 2, "SV"],
                               [COLLECTED, "CHI", "014-3456789", "", 3, "SV"],
                               [COLLECTED, "KIM", "015-3456789", "F", 4, "KID"]])
    make_companion(path)
    book = load_book(path, TODAY)
    assert book.ok
    assert {c.name: c.text.get("title", "") for c in book.customers} == {"AMY": "Ms.", "BOB": "Mr.", "CHI": "", "KIM": ""}


def _texts(path, make_runner):
    runner, _ = make_runner()
    plan = runner.plan(load_book(path, TODAY), NOW)
    return {p.due.customer.name: p.text for p in plan.due}


def test_greetings_follow_the_gender_column_without_editing_any_message(tmp_path, make_runner):
    path = make_log(tmp_path, [[COLLECTED, "AMY", "012-3456789", "F", 1, "SV"],
                               [COLLECTED, "BOB", "013-3456789", "m", 2, "SV"],
                               [COLLECTED, "CHI", "014-3456789", "", 3, "SV"],
                               [COLLECTED, "MRS LIM", "015-3456789", "F", 4, "SV"]])
    make_companion(path)
    texts = _texts(path, make_runner)
    assert texts["AMY"].startswith("Hi Ms. AMY,")
    assert texts["BOB"].startswith("Hi Mr. BOB,")
    assert texts["CHI"].startswith("Hi CHI,")                 # gender unknown: name only, still sent
    assert texts["MRS LIM"].startswith("Hi MRS LIM,")         # the name already carries a title


def test_the_title_can_be_switched_off(tmp_path, make_runner):
    path = make_log(tmp_path, [[COLLECTED, "AMY", "012-3456789", "F", 1, "SV"]])
    make_companion(path, title_names="No")
    assert _texts(path, make_runner)["AMY"].startswith("Hi AMY,")


def test_a_childs_message_gets_no_title_because_it_goes_to_the_guardian(tmp_path, make_runner):
    kid = datetime.combine(TODAY, datetime.min.time()) - timedelta(days=180)
    path = make_log(tmp_path, [[kid, "KIM", "012-3456789", "F", 1, "KID"]])
    make_companion(path)
    text = _texts(path, make_runner)["KIM"]
    assert "Ms." not in text and "KIM" in text


@pytest.mark.parametrize("days, rule", [(180, "k1"), (360, "k2"), (540, "k3"), (720, "k4"), (900, "k5"), (1080, "k6")])
def test_a_child_gets_six_checkups_six_months_apart_and_adults_get_none_of_them(tmp_path, days, rule):
    doc = datetime.combine(TODAY, datetime.min.time()) - timedelta(days=days)
    path = make_log(tmp_path, [[doc, "KIM", "012-3456789", "F", 1, "KID"], [doc, "AMY", "013-3456789", "F", 2, "SV"]])
    make_companion(path)
    due = {(n, r) for n, r, _ in _due_dates(path, TODAY)}
    assert ("KIM", rule) in due and not any(n == "AMY" and r.startswith("k") for n, r in due)


def test_a_typed_kid_date_three_years_out_is_accepted(tmp_path):
    doc = datetime(2026, 1, 1)
    typed = datetime(2028, 12, 20)                      # 1,085 days after DOC, typed by staff
    path = make_typed_log(tmp_path, [[doc, "KIM", "012-3456789", "F", 1, "KID", None, None, None, None, None, None,
                                      None, typed]])
    make_companion(path)
    assert ("KIM", "k6", typed.date()) in _due_dates(path, typed.date())


def test_a_switched_off_rule_keeps_its_series_so_its_history_still_counts(tmp_path):
    path = make_log(tmp_path, [[COLLECTED, "AMY", "012-3456789", "F", 1, "SV"]])
    companion = make_companion(path)

    def switch_off(wb):
        ws = wb["Rules"]
        for row in ws.iter_rows(min_row=2):
            if row[0].value == "F3":
                row[2].value = "No"
    edit_workbook(companion, switch_off)
    book = load_book(path, TODAY)
    assert "f3" not in {r.id for r in book.rules} and book.series["f3"] == "fu2"


def test_empty_and_bracketed_messages_are_held_back_quietly(tmp_path):
    path = make_log(tmp_path, [[COLLECTED, "AMY", "012-3456789", "F", 1, "SV"]])
    companion = make_companion(path)
    edit_workbook(companion, lambda wb: (wb["Messages"].append(["birthday", "", ""]),
                                          wb["Messages"].append(["promotion", "Hi {name}, [him/her] is welcome", ""])))
    book = load_book(path, TODAY)
    levels = {(i.level, i.where.split(" (")[-1].rstrip(")")): i.text for i in book.issues if "Messages" in i.where}
    assert ("info", "birthday") in levels and ("warning", "promotion") in levels
    assert "birthday" not in book.messages and "promotion" not in book.messages


def test_coming_up_lists_what_becomes_due_and_leaves_out_what_was_already_sent(tmp_path, make_runner):
    kid_doc = datetime.combine(TODAY, datetime.min.time()) - timedelta(days=170)      # first check-up in 10 days
    path = make_log(tmp_path, [[kid_doc, "KIM", "012-3456789", "F", 1, "KID"],
                               [datetime.combine(TODAY, datetime.min.time()) - timedelta(days=10), "AMY",
                                "013-3456789", "F", 2, "SV"]])                          # first follow-up in 4 days
    make_companion(path)
    runner, _ = make_runner()
    book = load_book(path, TODAY)
    coming = {(p.due.customer.name, p.due.rule.id): day for day, p in runner.upcoming(book, NOW)}
    assert coming == {("AMY", "f1"): TODAY + timedelta(days=4), ("KIM", "k1"): TODAY + timedelta(days=10)}
    assert coming[("AMY", "f1")] != TODAY                       # today's items belong to "Due now", not here


def test_history_of_a_switched_off_rule_still_blocks_its_series(tmp_path, make_runner):
    """F1 went out under the adult wording; later F1 is switched off and a kids' rule of the same series is added,
    and ITEM TYPE is corrected to KID. The same 1st follow-up must not go out again."""
    path = make_log(tmp_path, [[COLLECTED, "BEN LIM", "016-5550202", "M", 103, "SV"]])
    companion = make_companion(path)
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(path, TODAY), NOW)
    assert len(sender.sent) == 1

    def change(wb):
        ws = wb["Rules"]
        for row in ws.iter_rows(min_row=2):
            if row[0].value == "F1":
                row[2].value = "No"
        ws.append(["F2", "kids' wording", "Yes", "Child", "Every time", "doc", 14, 10, "followup_1_adult", "FU1", ""])
    edit_workbook(companion, change)
    edit_workbook(path, lambda wb: wb["Sheet1"].__setitem__("F2", "KID"))
    book = load_book(path, TODAY)
    assert "f2" in {r.id for r in book.rules} and "f1" not in {r.id for r in book.rules}
    assert not runner.plan(book, NOW).due
    runner.cycle(book, NOW)
    assert len(sender.sent) == 1


def test_coming_up_leaves_out_a_message_already_claimed(tmp_path, make_runner):
    doc = datetime.combine(TODAY, datetime.min.time()) - timedelta(days=10)
    path = make_log(tmp_path, [[doc, "AMY", "013-3456789", "F", 2, "SV"]])
    make_companion(path)
    runner, store = make_runner()
    book = load_book(path, TODAY)
    (day, item), = runner.upcoming(book, NOW)
    store.claim(store.ledger_id(item.due.customer.key), item.due.rule.id, item.due.period_key, day, day.isoformat(), NOW)
    assert runner.upcoming(book, NOW) == []


# -- adult / child aids (plan 9.10 A1-A3) ------------------------------------------------------------

def _log_with_type_column(folder, data):
    """HEAD plus an optional CUSTOMER TYPE column (O); data rows: DOC, NAME, CONTACT NO, GENDER, OR NO, ITEM TYPE, type."""
    path = folder / "FOLLOW UP.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.append(HEAD + ["CUSTOMER TYPE"])
    for row in data:
        ws.append(list(row[:6]) + [None] * 8 + [row[6]])
    wb.save(path)
    make_companion(path)
    return path


def test_data_check_lists_item_types_and_marks_which_count_as_children(tmp_path):
    path = make_log(tmp_path, [[COLLECTED, "AMY", "012-3456789", "F", 1, "SV"],
                               [COLLECTED, "BOB", "013-3456789", "M", 2, "sv"],
                               [COLLECTED, "KIM", "014-3456789", "F", 3, "KID SV"]])
    make_companion(path)
    note = next(i.text for i in load_book(path, TODAY).issues if i.where.endswith("ITEM TYPE"))
    assert note.startswith("Item types read: SV 2, KID SV 1 (child).")


def test_same_person_as_child_and_adult_is_flagged_but_still_messaged(tmp_path):
    path = make_log(tmp_path, [[COLLECTED, "KIM", "014-3456789", "F", 1, "KID"],
                               [COLLECTED, "KIM", "014-3456789", "F", 2, "SV"],
                               [COLLECTED, "AMY", "012-3456789", "F", 3, "KID"],     # same number, other name:
                               [COLLECTED, "MRS AMY", "012-3456789", "F", 4, "SV"]])  # a parent, not flagged
    make_companion(path)
    book = load_book(path, TODAY)
    mixed = [i for i in book.issues if "both kinds of message" in i.text]
    assert len(mixed) == 1 and mixed[0].level == "warning" and "(KIM)" in mixed[0].where
    assert len(book.customers) == 4


def test_customer_type_column_overrides_item_type_and_a_bad_word_falls_back(tmp_path):
    path = _log_with_type_column(tmp_path, [[COLLECTED, "AMY", "012-3456789", "F", 1, "KID", "Adult"],
                                            [COLLECTED, "BEN", "013-3456789", "M", 2, "SV", "kid"],
                                            [COLLECTED, "CHI", "014-3456789", "F", 3, "KID", None],
                                            [COLLECTED, "DAN", "015-3456789", "M", 4, "KID", "teen"],
                                            [COLLECTED, "EVE", "016-3456789", "F", 5, "SV", "not kid"]])
    book = load_book(path, TODAY)
    kinds = {c.name: c.kind.value for c in book.customers}
    assert kinds == {"AMY": "adult", "BEN": "child", "CHI": "child", "DAN": "child", "EVE": "adult"}
    assert any("CUSTOMER TYPE 'not kid'" in i.text for i in book.issues)      # whole words only
    assert [c.text.get("title") for c in book.customers if c.name == "AMY"] == ["Ms."]   # adult again: titled
    bad = [i for i in book.issues if "CUSTOMER TYPE 'teen'" in i.text]
    assert len(bad) == 1 and bad[0].level == "warning"


def test_without_a_customer_type_column_nothing_changes(tmp_path):
    path = make_log(tmp_path, [[COLLECTED, "KIM", "014-3456789", "F", 1, "KID"]])
    make_companion(path)
    book = load_book(path, TODAY)
    assert [c.kind.value for c in book.customers] == ["child"]
    assert not any("CUSTOMER TYPE" in i.text for i in book.issues if i.level != "info")
