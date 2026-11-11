"""The shop's own customer log (e.g. 'FOLLOW UP.xlsx'): one Excel table, one row per collection.

The fixture copies the client's real layout (headings, an Excel Table, DOC+14 / DOC+270 formula columns,
thousands of pre-filled formula rows, notes after phone numbers, repeated order rows) with made-up people.
"""
import hashlib
import sqlite3
from datetime import datetime, timedelta

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.table import Table

from followup_desk.sender import FakeSender
from followup_desk.template import build_settings_workbook
from followup_desk.workbook import is_shop_log, load_book, settings_file_for
from tests.conftest import NOW, TODAY, edit_workbook, set_setting

HEAD = ["DOC", "NAME", "CONTACT NO", "GENDER", "OR NO", "ITEM TYPE", "1ST FOLLOW UP", "2ND FOLLOW UP",
        "KID FOLLOW UP 1", "KID FOLLOW UP 12", "KID FOLLOW UP 13"]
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
    ws.add_table(Table(displayName="Table1", ref=f"A1:K{ws.max_row}"))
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
    assert len(book.rules) == 4 and len(book.messages) == 5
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
                             ("BEN LIM", "f2"), ("ALICE TAN", "f3")}


def test_repeated_order_rows_are_messaged_once_and_reported(log_xlsx, make_runner):
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = load_book(log_xlsx, TODAY)
    for _ in range(3):
        runner.cycle(book, NOW)
    to_may = [t for p, t in sender.sent if p == "60125550101"]
    assert len(to_may) == 1
    assert any(i.level == "info" and "5 rows for the same customer" in i.text for i in book.issues)
    assert len(sender.sent) == len(set(sender.sent)) == 6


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


def test_parent_and_child_sharing_a_number_each_get_their_own_message(log_xlsx, make_runner):
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(log_xlsx, TODAY), NOW)
    to_family = sorted(t for p, t in sender.sent if p == "60165550202")
    assert len(to_family) == 2
    assert any("BEN LIM's new eyewear" in t for t in to_family)       # the kids' message
    assert any(t.startswith("Hi MRS LIM") for t in to_family)


def test_overseas_numbers_keep_their_own_country_code(log_xlsx):
    siew = next(c for c in load_book(log_xlsx, TODAY).customers if c.name == "SIEW")
    assert siew.phone == "6597770011"                     # not 60 65..., which would be a stranger


def test_a_number_without_0_or_plus_is_flagged_because_its_country_is_a_guess(tmp_path):
    path = make_log(tmp_path, [[COLLECTED, "SG NO PLUS", "6593870011", "F", 1, "SV"],    # Singapore, '+' forgotten
                               [COLLECTED, "ZERO DROPPED", 123456789, "F", 2, "SV"],     # Excel dropped the 0
                               [COLLECTED, "NORMAL", "012-3456789", "F", 3, "SV"],
                               [COLLECTED, "OVERSEAS", "+65 9387 0011", "F", 4, "SV"]])
    make_companion(path)
    flagged = {i.where for i in load_book(path, TODAY).issues if "no leading 0 or +" in i.text}
    assert flagged == {"Customer file row 2 (SG NO PLUS)", "Customer file row 3 (ZERO DROPPED)"}


def test_correcting_item_type_after_a_follow_up_went_out_does_not_send_it_again(tmp_path, make_runner):
    path = make_log(tmp_path, [[COLLECTED, "BEN LIM", "016-5550202", "M", 103, "SV"]])   # typed as adult
    make_companion(path)
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(path, TODAY), NOW)
    assert [t for _, t in sender.sent if "Hi BEN LIM" in t]                       # F1, adult wording
    edit_workbook(path, lambda wb: wb["Sheet1"].__setitem__("F2", "KID"))        # staff correct ITEM TYPE
    book = load_book(path, TODAY)
    assert book.customers[0].kind.value == "child"
    assert not runner.plan(book, NOW).due                                       # F2 is the same 1st follow-up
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
