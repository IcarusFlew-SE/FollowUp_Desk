from datetime import date, datetime

import pytest

from followup_desk.template import build_workbook
from followup_desk.workbook import load_book, normalize_phone, parse_clock, parse_date
from tests.conftest import TODAY, edit_workbook, set_setting


def errors(book):
    return [i for i in book.issues if i.level == "error"]


def test_demo_workbook_loads_with_exactly_the_one_planted_error(demo_xlsx):
    book = load_book(demo_xlsx)
    assert book.ok and len(book.rules) == 6 and len(book.messages) == 7
    assert len(book.customers) == 6                         # DEMO-7 (bad phone) is excluded
    assert [i.where for i in errors(book)] == ["Customers row 8 (DEMO-7)"]


def test_starter_template_has_no_problems_and_nothing_sendable(tmp_path):
    path = build_workbook(tmp_path / "starter.xlsx", today=TODAY)
    book = load_book(path)
    assert book.ok and not book.issues
    assert not any(c.eligible for c in book.customers)       # sample rows have consent = No


@pytest.mark.parametrize("raw, expected", [
    ("012-345 6789", "60123456789"), ("+60 12-345 6789", "60123456789"), ("0123456789", "60123456789"),
    ("60123456789", "60123456789"), (123456789.0, "60123456789"), ("0060123456789", "60123456789"),
    ("abc", None), ("", None), (None, None), ("12345", None), ("1" * 20, None),
    # as typed in the shop's own file
    ("012-3720008 (M)", "60123720008"), ("010-7600090(MUM)", "60107600090"), ("-", None),
    ("+6593870011", "6593870011"), ("+65-97770011", "6597770011"), ("+44-7455700001", "447455700001"),
    ("012-1111111 / 016-2222222", "60121111111"),
    # other countries: '+'/'00' kept; without them only when the country is clear, else held (None)
    ("+86 138 1234 5678", "8613812345678"), ("008613812345678", "8613812345678"), ("13812345678", "8613812345678"),
    ("6593870011", "6593870011"), ("447455700001", "447455700001"), ("97770011", None), ("85291234567", "85291234567"),
])
def test_normalize_phone(raw, expected):
    assert normalize_phone(raw, "60") == expected


def test_parse_date_accepts_real_dates_and_common_text_formats():
    assert parse_date(datetime(2026, 10, 14, 0, 0)) == date(2026, 10, 14)
    assert parse_date("2026-10-14") == date(2026, 10, 14)
    assert parse_date("14/10/2026") == date(2026, 10, 14)     # day first, as in Malaysia
    assert parse_date("  ") is None and parse_date(None) is None
    for bad in ("tomorrow", "31/02/2026", "1850-01-01", 45000, "2026-13-01"):
        with pytest.raises(ValueError):
            parse_date(bad)


def test_parse_clock():
    assert parse_clock("9:05").hour == 9
    for bad in ("25:00", "10", "ten", "10:75"):
        with pytest.raises(ValueError):
            parse_clock(bad)


def test_missing_file_and_garbage_file_fail_safely(tmp_path):
    assert "not found" in load_book(tmp_path / "nope.xlsx").fatal[0]
    junk = tmp_path / "junk.xlsx"
    junk.write_bytes(b"this is not a spreadsheet")
    assert not load_book(junk).ok


def test_missing_sheet_or_column_is_fatal(demo_xlsx):
    edit_workbook(demo_xlsx, lambda wb: wb.remove(wb["Rules"]))
    assert "missing sheet" in load_book(demo_xlsx).fatal[0]


def test_missing_required_column_is_fatal(tmp_path):
    path = build_workbook(tmp_path / "x.xlsx", today=TODAY)
    edit_workbook(path, lambda wb: wb["Customers"].delete_cols(5))     # phone
    assert "phone" in load_book(path).fatal[0]


@pytest.mark.parametrize("key, value", [("timezone", "Mars/Olympus"), ("send_start", "25:00"),
                                        ("max_per_day", "lots"), ("shop_name", ""), ("country_code", "abc")])
def test_invalid_settings_stop_the_app_instead_of_silently_defaulting(demo_xlsx, key, value):
    set_setting(demo_xlsx, key, value)
    book = load_book(demo_xlsx)
    assert not book.ok and book.fatal


def test_send_window_must_be_ordered(demo_xlsx):
    set_setting(demo_xlsx, "send_start", "18:00")
    set_setting(demo_xlsx, "send_end", "10:00")
    assert not load_book(demo_xlsx).ok


def test_typo_in_a_message_blocks_that_message_and_the_rules_using_it(demo_xlsx):
    def apply(wb):
        ws = wb["Messages"]
        ws["B6"] = "Happy birthday {nmae}!"          # birthday_adult
    edit_workbook(demo_xlsx, apply)
    book = load_book(demo_xlsx)
    assert "birthday_adult" not in book.messages
    assert "r5" not in {r.id for r in book.rules}
    assert any("unknown placeholder" in i.text for i in errors(book))
    assert any("message 'birthday_adult' was not found" in i.text for i in errors(book))


def test_bad_rule_values_turn_that_rule_off_only(demo_xlsx):
    def apply(wb):
        ws = wb["Rules"]
        ws["E2"] = "Sometimes"             # R1 'when'
        ws["H3"] = "abc"                   # R2 grace_days
        ws["F4"] = "no_such_column"        # R3 date_column
    edit_workbook(demo_xlsx, apply)
    book = load_book(demo_xlsx)
    assert {r.id for r in book.rules} == {"r4", "r5", "r6"}
    assert len([i for i in errors(book) if i.where.startswith("Rules")]) == 3


def test_disabled_rule_is_silently_skipped_and_duplicate_ids_are_reported(demo_xlsx):
    def apply(wb):
        ws = wb["Rules"]
        ws["C2"] = "No"
        ws["A3"] = "R1"
    edit_workbook(demo_xlsx, apply)
    book = load_book(demo_xlsx)
    assert "r1" not in {r.id for r in book.rules}
    assert "r2" not in {r.id for r in book.rules}      # r2 row now duplicates id r1 -> ignored


def test_customer_row_validation(demo_xlsx):
    def apply(wb):
        ws = wb["Customers"]
        ws.append(["DEMO-1", "Duplicate", "Adult", "", "0123456789", None, None, None, "Yes", "Active"])
        ws.append(["K9", "Kid", "Child", "", "0123456789", None, None, None, "Yes", "Active"])
        ws.append(["Q1", "Maybe", "Adult", "", "0123456789", None, None, None, "", "Active"])
        ws.append(["Q2", "Gone", "Adult", "", "", None, None, None, "Yes", "Opted-out"])   # fine: no phone needed
        ws.append(["Q3", "Odd", "Robot", "", "0123456789", None, None, None, "Yes", "Active"])
    edit_workbook(demo_xlsx, apply)
    book = load_book(demo_xlsx)
    messages = " | ".join(i.text for i in errors(book))
    assert "duplicate customer_id" in messages
    assert "child needs guardian_name" in messages
    assert "consent must be Yes or No" in messages
    assert "type must be Adult or Child" in messages
    assert "Q2" in {c.id for c in book.customers}


def test_invalid_date_in_a_rule_column_is_a_warning_not_a_crash(demo_xlsx):
    def apply(wb):
        ws = wb["Customers"]
        ws["F2"] = "not a date"             # DEMO-1 birthday
    edit_workbook(demo_xlsx, apply)
    book = load_book(demo_xlsx)
    assert any(i.level == "warning" and "birthday" in i.text for i in book.issues)
    assert "birthday" not in next(c for c in book.customers if c.id == "DEMO-1").dates


def test_new_column_becomes_a_placeholder_without_code_changes(demo_xlsx):
    def apply(wb):
        wb["Customers"]["K1"] = "Voucher Code"
        wb["Customers"]["K2"] = "ABC-123"
        wb["Messages"]["B6"] = "Happy birthday {name}! Your code: {voucher_code}"
    edit_workbook(demo_xlsx, apply)
    book = load_book(demo_xlsx)
    assert "birthday_adult" in book.messages
    assert next(c for c in book.customers if c.id == "DEMO-1").text["voucher_code"] == "ABC-123"


def test_the_file_is_read_from_a_copy_so_the_original_is_untouched(demo_xlsx):
    before = demo_xlsx.read_bytes()
    load_book(demo_xlsx)
    assert demo_xlsx.read_bytes() == before
