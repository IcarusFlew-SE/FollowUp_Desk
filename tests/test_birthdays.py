"""Birthday messages from the optional customer-details file (e.g. a POS export with IC numbers). Made-up people only."""
import builtins
import struct
from datetime import date, datetime, timedelta

import pytest
from openpyxl import Workbook

from followup_desk.sender import FakeSender
from followup_desk.workbook import PAUSED, _typed_dob, dob_from_ic, load_book, settings_file_for
from tests.conftest import NOW, TODAY, edit_workbook
from tests.test_shoplog import COLLECTED, make_companion, make_log

DETAILS = "Customer Details.xlsx"
EARLIER = COLLECTED - timedelta(days=400)
IC_TODAY = "901014-14-5678"            # born 14 Oct 1990: birthday = TODAY


def make_details(folder, data, head=("NAME", "CONTACT NO", "IC NO", "DOB")):
    wb = Workbook()
    ws = wb.active
    ws.append(["Customer list export"])      # a title row above the headings, as exports often have
    ws.append(list(head))
    for row in data:
        ws.append(list(row))
    wb.save(folder / DETAILS)


def setup(tmp_path, log_rows, detail_rows, **settings):
    path = make_log(tmp_path, log_rows)
    make_companion(path, details_file=DETAILS, **settings)
    if detail_rows is not None:
        make_details(tmp_path, detail_rows)
    return path


def wishes(sender):
    return [(p, t) for p, t in sender.sent if "birthday" in t]


@pytest.mark.parametrize("raw, born", [
    ("901014-14-5678", date(1990, 10, 14)),
    ("050101 10 1234", date(2005, 1, 1)),
    (50101101234, date(2005, 1, 1)),             # Excel stored it as a number and dropped the leading 0
    ("261231-14-5678", date(1926, 12, 31)),      # 2026-12-31 is after TODAY, so 1926
    ("A1234567", None),                          # old IC: no birth date in it
    ("901332-14-5678", None),                    # month 13: a typo
    ("", None),
])
def test_the_birth_date_is_read_from_a_mykad_number(raw, born):
    assert dob_from_ic(raw, TODAY) == born


def test_one_wish_a_year_however_many_rows_and_spellings(tmp_path, make_runner):
    path = setup(tmp_path,
                 [[COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"],
                  [COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"],       # repeated order row
                  [EARLIER, "ALICE  TAN", "012-3456789", "F", 90, "C/L"],        # an earlier collection
                  [EARLIER, "ALI B ABU", "012-5550001", "M", 91, "SV"],
                  [COLLECTED, "ALI BIN ABU", "012-5550001", "M", 102, "SV"]],    # same man, name typed two ways
                 [["Alice Tan", "0123456789", IC_TODAY, None],
                  ["ALI BIN ABU", "+60125550001", None, datetime(1985, 10, 14)]])
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(path, TODAY), NOW)
    runner.cycle(load_book(path, TODAY), NOW)
    next_day = TODAY + timedelta(days=1)                                         # the day after: not again
    runner.cycle(load_book(path, next_day), NOW + timedelta(days=1))
    assert sorted(p for p, _ in wishes(sender)) == ["60123456789", "60125550001"]
    assert any(t.startswith("Happy birthday month, Ms. ALICE!") for _, t in wishes(sender))


def test_same_name_and_birth_date_on_two_numbers_is_wished_once_on_the_latest(tmp_path, make_runner):
    path = setup(tmp_path,
                 [[EARLIER, "LEE MEI LING", "012-5550002", "F", 91, "SV"],
                  [COLLECTED, "LEE MEI LING", "017-5550003", "F", 102, "SV"]],    # changed number
                 [["LEE MEI LING", "012-5550002", IC_TODAY, None],
                  ["LEE MEI LING", "017-5550003", IC_TODAY, None]])
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = load_book(path, TODAY)
    runner.cycle(book, NOW)
    assert [p for p, _ in wishes(sender)] == ["60175550003"]
    assert any("same name and birth date" in i.text for i in book.issues)
    assert any("every message goes to the latest one" in i.text for i in book.issues)


def test_unclear_birth_dates_send_nothing_and_are_listed(tmp_path, make_runner):
    path = setup(tmp_path,
                 [[COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"],
                  [COLLECTED, "TAN AH KOW", "012-5550002", "M", 102, "SV"]],
                 [["ALICE TAN", "012-3456789", IC_TODAY, datetime(1990, 10, 15)],     # DOB and IC disagree
                  ["TAN AH KOW", "012-5550002", IC_TODAY, None],
                  ["TAN AH KOW", "012-5550002", "800101-14-5678", None]])            # two birth dates
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = load_book(path, TODAY)
    runner.cycle(book, NOW)
    assert wishes(sender) == []
    text = " ".join(i.text for i in book.issues)
    assert "disagree" in text and "2 different birth dates" in text


def test_a_child_is_wished_on_the_parents_number_and_a_different_name_is_not_matched(tmp_path, make_runner):
    path = setup(tmp_path,
                 [[COLLECTED, "BEN LIM", "016-5550202", "M", 103, "KID"],
                  [COLLECTED, "MRS LIM", "016-5550202", "F", 104, "MF"]],
                 [["BEN LIM", "016-5550202", "161014-14-5678", None],
                  ["SOMEONE ELSE", "016-5550202", "800101-14-5678", None]])
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(path, TODAY), NOW)
    assert [t for _, t in wishes(sender)] == [
        "Happy birthday month, BEN LIM! Warm wishes from all of us at Test Optical. "
        "(Reply STOP if you would rather not receive these messages.)"]


def test_an_opted_out_number_gets_no_wish(tmp_path, make_runner):
    path = setup(tmp_path, [[COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"]],
                 [["ALICE TAN", "012-3456789", IC_TODAY, None]])
    edit_workbook(settings_file_for(path), lambda wb: wb["Opt-out"].append(["012-3456789"]))
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(path, TODAY), NOW)
    assert sender.sent == []


def test_a_missing_details_file_stops_birthdays_and_pauses_follow_ups(tmp_path, make_runner):
    path = setup(tmp_path, [[COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"]], None)
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = load_book(path, TODAY)
    runner.cycle(book, NOW)
    assert book.ok and sender.sent == []                     # who is under 18 is not known, so follow-ups wait too
    assert any(i.level == "error" and i.where == PAUSED for i in book.issues)
    assert any(i.level == "error" and "Birthday messages are off" in i.text for i in book.issues)


def test_details_file_with_other_headings_works_after_updating_the_settings(tmp_path, make_runner):
    path = setup(tmp_path, [[COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"]], None,
                 details_col_name="CUSTOMER", details_col_phone="MOBILE", details_col_ic="NRIC")
    make_details(tmp_path, [["ALICE TAN", "0123456789", IC_TODAY]], head=("CUSTOMER", "MOBILE", "NRIC"))
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(path, TODAY), NOW)
    assert len(wishes(sender)) == 1


def test_the_send_history_holds_no_ic_number_or_birth_date(tmp_path, make_runner):
    path = setup(tmp_path, [[COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"]],
                 [["ALICE TAN", "012-3456789", IC_TODAY, None]])
    runner, store = make_runner(FakeSender())
    runner.cycle(load_book(path, TODAY), NOW)
    store.conn.close()
    raw = (tmp_path / "state.db").read_bytes()
    assert b"901014" not in raw and b"1990-10-14" not in raw and b"3456789" not in raw


def test_a_newer_row_spelled_differently_after_the_wish_does_not_send_it_again(tmp_path, make_runner):
    details = [["ALI BIN ABU", "012-5550001", "851014-14-5678", None]]
    path = setup(tmp_path, [[EARLIER, "ALI B ABU", "012-5550001", "M", 91, "SV"]], details)
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(path, TODAY), NOW)
    make_log(tmp_path, [[EARLIER, "ALI B ABU", "012-5550001", "M", 91, "SV"],
                        [COLLECTED, "ALI BIN ABU", "012-5550001", "M", 102, "SV"]])   # typed in later the same day
    runner.cycle(load_book(path, TODAY), NOW)
    assert len(wishes(sender)) == 1


def test_stop_on_any_of_a_persons_rows_means_no_wish(tmp_path, make_runner):
    path = setup(tmp_path, [[EARLIER, "ALICE TAN", "012-3456789", "F", 90, "SV"],
                            [COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"]],
                 [["ALICE TAN", "012-3456789", IC_TODAY, None]])
    edit_workbook(path, lambda wb: (wb["Sheet1"].__setitem__("O1", "STATUS"), wb["Sheet1"].__setitem__("O2", "Stop")))
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(path, TODAY), NOW)
    assert wishes(sender) == []


IC_ODD = "901014-14-5677"              # born 14 Oct 1990, last digit odd = male


def ids_book(path):
    return {c.name: c for c in load_book(path, TODAY).customers}


def test_common_headings_are_found_with_default_settings(tmp_path, make_runner):
    path = setup(tmp_path, [[COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"]], None)
    make_details(tmp_path, [["ALICE TAN", "0123456789", IC_TODAY]], head=("CUSTOMER NAME", "H/P NO", "NRIC"))
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(path, TODAY), NOW)
    assert len(wishes(sender)) == 1


def test_two_phone_columns_are_both_used(tmp_path, make_runner):
    path = setup(tmp_path, [[COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"]], None)
    make_details(tmp_path, [["ALICE TAN", "0199999999", "0123456789", IC_TODAY]],      # the shop has her 2nd number
                 head=("NAME", "PHONE", "MOBILE", "IC NO"))
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(path, TODAY), NOW)
    assert [p for p, _ in wishes(sender)] == ["60123456789"]


def test_the_configured_heading_wins_over_a_synonym(tmp_path, make_runner):
    path = setup(tmp_path, [[COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"]], None, details_col_phone="MOBILE")
    make_details(tmp_path, [["ALICE TAN", "0199999999", "0123456789", IC_TODAY]], head=("NAME", "PHONE", "MOBILE", "IC NO"))
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(path, TODAY), NOW)
    assert [p for p, _ in wishes(sender)] == ["60123456789"]


def test_text_dates_with_a_part_above_12_show_the_order(tmp_path, make_runner):
    path = setup(tmp_path, [[COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"],
                            [COLLECTED, "BEN LIM", "016-5550202", "M", 103, "SV"]], None)
    make_details(tmp_path, [["ALICE TAN", "012-3456789", None, "03/04/1990"],     # 3 April if day first
                            ["BEN LIM", "016-5550202", None, "25/12/1980"]])      # proves day first
    customers = ids_book(path)
    assert customers["ALICE TAN"].dates["birthday"] == date(1990, 4, 3)
    assert customers["BEN LIM"].dates["birthday"] == date(1980, 12, 25)


def test_text_dates_proving_month_first_give_the_wish_on_the_day(tmp_path, make_runner):
    path = setup(tmp_path, [[COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"]], None)
    make_details(tmp_path, [["ALICE TAN", "012-3456789", None, "10/14/1990"],      # 14 Oct = TODAY if month first
                            ["BEN LIM", "016-5550202", None, "12/25/1980"]])      # proves month first
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(path, TODAY), NOW)
    assert [p for p, _ in wishes(sender)] == ["60123456789"]


def test_an_ambiguous_text_date_is_not_used_so_the_ic_is_used(tmp_path, make_runner):
    path = setup(tmp_path, [[COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"]], None)
    make_details(tmp_path, [["ALICE TAN", "012-3456789", IC_TODAY, "03/04/1990"]])
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = load_book(path, TODAY)
    runner.cycle(book, NOW)
    assert len(wishes(sender)) == 1
    assert any("could be day/month or month/day" in i.text for i in book.issues)


def test_an_ambiguous_text_date_without_an_ic_sends_no_wish_and_says_why(tmp_path, make_runner):
    path = setup(tmp_path, [[COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"]], None)
    make_details(tmp_path, [["ALICE TAN", "012-3456789", None, "03/04/1990"]])
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = load_book(path, TODAY)
    runner.cycle(book, NOW)
    assert wishes(sender) == []
    assert any("1 dates of birth such as 03/04/1990 could be day/month or month/day" in i.text for i in book.issues)


def test_a_blank_gender_adult_is_greeted_mr_from_an_odd_ic(tmp_path, make_runner):
    path = setup(tmp_path, [[COLLECTED, "ALICE TAN", "012-3456789", "", 101, "SV"]], None)
    make_details(tmp_path, [["ALICE TAN", "012-3456789", IC_ODD, None]])
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(path, TODAY), NOW)
    assert any("Hi Mr. ALICE," in t for _, t in sender.sent)


def test_a_typed_gender_is_not_changed_by_the_ic(tmp_path, make_runner):
    path = setup(tmp_path, [[COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"]], None)
    make_details(tmp_path, [["ALICE TAN", "012-3456789", IC_ODD, None]])
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(path, TODAY), NOW)
    texts = [t for _, t in sender.sent]
    assert any("Hi Ms. ALICE," in t for t in texts) and not any("Mr." in t for t in texts)


def test_a_child_is_not_titled_from_an_ic(tmp_path, make_runner):
    path = setup(tmp_path, [[COLLECTED, "BEN LIM", "016-5550202", "", 103, "KID"]], None)
    make_details(tmp_path, [["BEN LIM", "016-5550202", "161014-14-5677", None]])
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(path, TODAY), NOW)
    assert len(sender.sent) == 1 and "BEN LIM!" in sender.sent[0][1] and "Mr." not in sender.sent[0][1]


def test_a_typed_gender_that_is_not_m_or_f_is_not_overwritten_by_the_ic(tmp_path, make_runner):
    path = setup(tmp_path, [[COLLECTED, "ALICE TAN", "012-3456789", "X", 101, "SV"]], None)
    make_details(tmp_path, [["ALICE TAN", "012-3456789", IC_ODD, None]])
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(path, TODAY), NOW)
    texts = [t for _, t in sender.sent]
    assert any("Hi ALICE TAN," in t for t in texts) and not any("Mr." in t for t in texts)


def test_a_new_lower_number_after_the_wish_does_not_send_it_again(tmp_path, make_runner):
    details = [["ALICE TAN", "012-3456789", IC_TODAY, None], ["ALICE TAN", "019-9999999", IC_TODAY, None],
               ["ALICE TAN", "011-1111111", IC_TODAY, None]]
    log = [[EARLIER, "ALICE TAN", "012-3456789", "F", 90, "SV"], [COLLECTED, "ALICE TAN", "019-9999999", "F", 101, "SV"]]
    path = setup(tmp_path, log, details)
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(path, TODAY), NOW)
    make_log(tmp_path, log + [[COLLECTED + timedelta(days=1), "ALICE TAN", "011-1111111", "F", 102, "SV"]])
    runner.cycle(load_book(path, TODAY), NOW)
    assert len(wishes(sender)) == 1


def test_opting_out_one_of_a_persons_numbers_stops_the_wish_on_the_other(tmp_path, make_runner):
    path = setup(tmp_path, [[EARLIER, "LEE MEI LING", "012-5550002", "F", 91, "SV"],
                            [COLLECTED, "LEE MEI LING", "017-5550003", "F", 102, "SV"]],
                 [["LEE MEI LING", "012-5550002", IC_TODAY, None], ["LEE MEI LING", "017-5550003", IC_TODAY, None]])
    edit_workbook(settings_file_for(path), lambda wb: wb["Opt-out"].append(["012-5550002"]))
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(path, TODAY), NOW)
    assert wishes(sender) == []


def test_a_name_one_letter_apart_on_the_same_phone_is_not_matched(tmp_path, make_runner):
    path = setup(tmp_path, [[COLLECTED, "TAN MEI LING", "012-5550002", "F", 101, "SV"]],
                 [["TAN MEI LIN", "012-5550002", IC_TODAY, None],          # the daughter, on her mother's phone
                  ["Tan, Mei-Ling", "012-5550009", IC_TODAY, None]])       # punctuation only: same name, other phone
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(path, TODAY), NOW)
    assert wishes(sender) == []


def test_punctuation_and_spacing_still_match(tmp_path, make_runner):
    path = setup(tmp_path, [[COLLECTED, "TAN MEI LING", "012-5550002", "F", 101, "SV"]],
                 [["Tan, Mei-Ling", "012-5550002", IC_TODAY, None]])
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(path, TODAY), NOW)
    assert len(wishes(sender)) == 1


def test_a_future_date_of_birth_falls_back_to_the_ic(tmp_path, make_runner):
    path = setup(tmp_path, [[COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"]],
                 [["ALICE TAN", "012-3456789", IC_TODAY, datetime(2030, 10, 14)]])
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(path, TODAY), NOW)
    assert len(wishes(sender)) == 1


def test_a_folder_as_details_file_says_so(tmp_path):
    path = setup(tmp_path, [[COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"]], None)
    (tmp_path / DETAILS).mkdir()
    book = load_book(path, TODAY)
    assert book.ok and any("is a folder, not a file" in i.text for i in book.issues)


def test_full_width_digits_and_excel_error_rows(tmp_path):
    path = make_log(tmp_path, [[COLLECTED, "ALICE TAN", "０１２-３４５６７８９", "F", 101, "SV"],
                               ["#N/A", "#N/A", "#N/A", None, None, None]])
    make_companion(path)
    book = load_book(path, TODAY)
    assert [c.phone for c in book.customers] == ["60123456789"]
    assert any("only Excel errors" in i.text for i in book.issues)
    assert dob_from_ic(float("inf"), TODAY) is None and dob_from_ic(float("nan"), TODAY) is None


def add_column(path, heading, values):
    """An extra column (e.g. IC NO) after the shop file's headings; values for rows 2, 3, ..."""
    def apply(wb):
        ws = wb.active
        col = ws.max_column + 1
        ws.cell(1, col, heading)
        for r, value in enumerate(values, start=2):
            ws.cell(r, col, value)
    edit_workbook(path, apply)


def test_ic_numbers_in_the_customer_file_itself_give_one_wish_without_a_details_file(tmp_path, make_runner):
    path = make_log(tmp_path, [[COLLECTED, "ALICE TAN", "012-3456789", None, 101, "SV"],
                               [EARLIER, "ALICE TAN", "012-3456789", None, 90, "C/L"],    # repeated, older visit
                               [COLLECTED, "BOB ONG", "012-5550001", "M", 102, "SV"],
                               [COLLECTED, "CHUA KIM", "012-5550002", "F", 103, "SV"]])
    add_column(path, "NRIC", [IC_TODAY.replace("5678", "5670"), "901014145670", "800101-14-5679", None])
    make_companion(path)
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = load_book(path, TODAY)
    runner.cycle(book, NOW)
    runner.cycle(load_book(path, TODAY), NOW)
    assert [t[:30] for _, t in wishes(sender)] == ["Happy birthday month, Ms. ALIC"]     # even IC digit: Ms.
    text = " ".join(i.text for i in book.issues)
    assert "3 birth dates read" in text and "1 have no IC number" in text


def test_customer_file_ic_and_details_file_must_agree(tmp_path, make_runner):
    path = setup(tmp_path, [[COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"]],
                 [["ALICE TAN", "012-3456789", "800101-14-5678", None]])
    add_column(path, "IC NO", [IC_TODAY])
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = load_book(path, TODAY)
    runner.cycle(book, NOW)
    assert wishes(sender) == []
    assert any("2 different birth dates" in i.text for i in book.issues)


def test_a_birthday_heading_in_the_customer_file_goes_through_the_once_a_year_check(tmp_path, make_runner):
    path = make_log(tmp_path, [[COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"],
                               [EARLIER, "ALICE  TAN", "017-5550003", "F", 90, "SV"]])      # same person, old number
    add_column(path, "BIRTHDAY", [datetime(1990, 10, 14), datetime(1990, 10, 14)])
    make_companion(path)
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(path, TODAY), NOW)
    assert [p for p, _ in wishes(sender)] == ["60123456789"]                                # once, latest number


# ----------------------------------------------------------------------------- the shop's POS export, two ways to link it

POS_HEAD = ("active", "code", "ename", "cname", "pricetype", "salestype", "nidentity", "oldentity", "dob", "age",
            "gender", "race", "m_status", "religion", "company", "dept", "language 1", "language 2", "contact",
            "joindate", None, None, "handphone", None, "terms")


def pos_row(active, name, ic, dob, gender, contact, handphone):
    return [active, "C001", name, None, "R", "W", ic, None, dob, None, gender, "X", "X", "X", None, None, "EN", None,
            contact, datetime(2020, 1, 1), None, None, handphone, None, "COD"]


def pos_setup(tmp_path, log_rows, pos_rows, **settings):
    path = make_log(tmp_path, log_rows)
    make_companion(path, **settings)
    make_details(tmp_path, pos_rows, head=POS_HEAD)
    return path


def test_the_pos_export_is_read_with_the_default_settings(tmp_path, make_runner):
    path = pos_setup(tmp_path,
                     [[COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"],
                      [COLLECTED, "ALI BIN ABU", "012-5550001", "", 102, "SV"],      # blank GENDER
                      [COLLECTED, "BOB LEE", "012-5550004", "M", 103, "SV"]],
                     [pos_row("Y", "ALICE TAN", IC_TODAY, None, "F", "03-1234567", "012-3456789"),
                      pos_row("Y", "ALI BIN ABU", None, datetime(1985, 10, 14), "MALE", "012-5550001", None),
                      pos_row("N", "BOB LEE", "801014-14-5677", None, "M", None, "012-5550004")],   # inactive
                     details_file=DETAILS)
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = load_book(path, TODAY)
    runner.cycle(book, NOW)
    got = {p: t for p, t in wishes(sender)}
    assert sorted(got) == ["60123456789", "60125550001"]
    assert got["60125550001"].startswith("Happy birthday month, Mr. ALI!")     # from the gender column (no IC)
    assert any("1 rows marked inactive were not used" in i.text for i in book.issues)


def test_the_file_linked_in_the_app_is_used_when_the_setting_is_blank(tmp_path, make_runner):
    elsewhere = tmp_path / "pos"
    elsewhere.mkdir()
    path = make_log(tmp_path, [[COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"]])
    make_companion(path)
    make_details(elsewhere, [pos_row("Y", "ALICE TAN", IC_TODAY, None, "F", None, "012-3456789")], head=POS_HEAD)
    linked = str(elsewhere / DETAILS)
    assert not any("Customer details file" in i.text for i in load_book(path, TODAY).issues)
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = load_book(path, TODAY, details_file=linked)
    runner.cycle(book, NOW)
    assert len(wishes(sender)) == 1
    assert any("from the file linked in the app" in i.text for i in book.issues)


def test_a_full_path_in_the_setting_wins_over_the_linked_file(tmp_path, make_runner):
    elsewhere = tmp_path / "pos"
    elsewhere.mkdir()
    path = make_log(tmp_path, [[COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"]])
    make_companion(path, details_file=f'"{elsewhere / DETAILS}"')      # pasted with Windows 'Copy as path' quotes
    make_details(elsewhere, [pos_row("Y", "ALICE TAN", IC_TODAY, None, "F", None, "012-3456789")], head=POS_HEAD)
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = load_book(path, TODAY, details_file=str(tmp_path / "missing.xlsx"))
    runner.cycle(book, NOW)
    assert len(wishes(sender)) == 1
    assert any("from the setting details_file" in i.text and "linked in the app is not used" in i.text
               for i in book.issues)


def test_a_csv_export_says_to_save_it_as_xlsx(tmp_path, make_runner):
    path = make_log(tmp_path, [[COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"]])
    make_companion(path)
    (tmp_path / "pos.csv").write_text("ename,handphone,dob\n", encoding="utf-8")
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = load_book(path, TODAY, details_file=str(tmp_path / "pos.csv"))
    runner.cycle(book, NOW)
    assert book.ok and sender.sent == [] and any(i.where == PAUSED for i in book.issues)
    assert any(i.level == "error" and "Excel Workbook (*.xlsx)" in i.text for i in book.issues)


def test_a_number_found_under_another_name_is_counted_not_matched(tmp_path, make_runner):
    path = pos_setup(tmp_path, [[COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"]],
                     [pos_row("Y", "ALICE TAN MEI", IC_TODAY, None, "F", None, "012-3456789")], details_file=DETAILS)
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = load_book(path, TODAY)
    runner.cycle(book, NOW)
    assert wishes(sender) == []
    assert any("1 of them have their number in the details file but under a different name" in i.text
               for i in book.issues)


def test_birthdays_are_one_rule_for_everyone_sent_during_the_month(tmp_path, make_runner):
    path = setup(tmp_path, [[COLLECTED, "ALICE TAN", "012-3456789", "F", 101, "SV"],
                            [COLLECTED, "BEN LIM", "016-5550202", "M", 103, "KID"]],
                 [["ALICE TAN", "012-3456789", "901031-14-5678", None],          # last day of this month
                  ["BEN LIM", "016-5550202", "161101-14-5678", None]])           # next month
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = load_book(path, TODAY)
    assert [(r.id, r.audience.value) for r in book.rules if r.date_column == "birthday"] == [("b1", "all")]
    runner.cycle(book, NOW)
    assert [p for p, _ in wishes(sender)] == ["60123456789"]
    later = timedelta(days=18)                                                     # 1 November
    november, _ = make_runner(sender, net=NOW + later)
    november.cycle(load_book(path, TODAY + later), NOW + later)
    assert [p for p, _ in wishes(sender)] == ["60123456789", "60165550202"]


def test_new_settings_files_name_the_pos_headings(tmp_path):
    from followup_desk.template import LOG_SETTINGS
    values = {row[0]: row[1] for row in LOG_SETTINGS}
    assert (values["details_col_name"], values["details_col_phone"], values["details_col_ic"]) == \
        ("ENAME", "HANDPHONE, CONTACT", "NIDENTITY")


# ----------------------------------------------------------------------------- the POS's own old .XLS file (Excel 2 format)

def old_xls(rows):
    """The bytes of a made-up Excel 2.x sheet, the format the shop's POS exports."""
    def record(code, body):
        return struct.pack("<HH", code, len(body)) + body
    out = record(0x0009, struct.pack("<HH", 7, 0x10))                                   # start of sheet
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            at = struct.pack("<HH", r, c) + b"\x40\x00\x00"
            if isinstance(v, str):
                out += record(0x0004, at + bytes([len(v)]) + v.encode("cp1252"))
            elif v is not None:
                out += record(0x0003, at + struct.pack("<d", v))
    return out + record(0x000A, b"")                                                    # end of sheet


XLS_ROWS = [("active", "ename", "nidentity", "dob", "gender", "handphone"),
            (1, "ALICE TAN", "901014-14-5678", "14-Oct-90", "F", 123456789),            # a number that lost its leading 0
            (1, "ALI BIN ABU", "-   -", "14-Oct-85", "M", "012-5550001"),               # birth date only
            (1, "SITI AMINAH", "901014-14-5678", "-   -", "F", "012-5550002"),          # IC number only
            (1, "TAN AH KOW", "", "-   -", "M", "012-5550003"),                         # neither
            (0, "BOB LEE", "801014-14-5677", "14-Oct-80", "M", "012-5550004")]          # inactive
XLS_LOG = [[COLLECTED, name, phone, "F", 101 + i, "SV"] for i, (name, phone) in enumerate([
    ("ALICE TAN", "012-3456789"), ("ALI BIN ABU", "012-5550001"), ("SITI AMINAH", "012-5550002"),
    ("TAN AH KOW", "012-5550003"), ("BOB LEE", "012-5550004")])]


def xls_setup(tmp_path, data):
    path = make_log(tmp_path, XLS_LOG)
    make_companion(path)
    pos = tmp_path / "pos system" / "DB01.XLS"
    pos.parent.mkdir()
    pos.write_bytes(data)
    return path, pos


def birthday_errors(book):
    return [i.text for i in book.issues if i.level == "error" and i.where == "Birthday messages"]


def test_the_pos_xls_is_read_where_it_is_and_never_changed(tmp_path, make_runner):
    path, pos = xls_setup(tmp_path, old_xls(XLS_ROWS))
    before = pos.read_bytes()
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = load_book(path, TODAY, details_file=str(pos))
    runner.cycle(book, NOW)
    assert birthday_errors(book) == []
    assert sorted(p for p, _ in wishes(sender)) == ["60123456789", "60125550001", "60125550002"]
    assert any("3 birth dates read; 1 rows without a usable IC number or date of birth; 1 rows marked inactive" in i.text
               for i in book.issues)
    assert pos.read_bytes() == before and [f.name for f in pos.parent.iterdir()] == ["DB01.XLS"]


@pytest.mark.parametrize("raw, born", [
    ("14-Oct-90", date(1990, 10, 14)),
    (" 5-jan-07 ", date(2007, 1, 5)),
    ("14-Oct-26", date(2026, 10, 14)),           # born today
    ("15-Oct-26", date(1926, 10, 15)),           # tomorrow cannot be a birth date, so 1926
    ("29-Feb-28", date(1928, 2, 29)),
    ("01-Jan-45", date(1945, 1, 1)),
    ("14-Oct-1990", date(1990, 10, 14)),
])
def test_a_birth_date_with_a_month_name_is_read(raw, born):
    assert _typed_dob(raw, None, TODAY) == (born, False)


@pytest.mark.parametrize("raw", ["-   -", "31-Feb-90", "14-Okt-90", "14-Oct", 33160.0])
def test_what_is_not_a_birth_date_is_not_guessed(raw):
    with pytest.raises(ValueError):
        _typed_dob(raw, None, TODAY)


def test_a_half_written_xls_is_never_partly_used(tmp_path):
    whole = old_xls(XLS_ROWS)
    path, pos = xls_setup(tmp_path, whole)
    for size in range(0, len(whole), 7):                      # cut off anywhere, also inside the end mark
        pos.write_bytes(whole[:size])
        book = load_book(path, TODAY, details_file=str(pos))
        assert book.ok and len(birthday_errors(book)) == 1, size
        assert "export it again from your sales (POS) system" in birthday_errors(book)[0]
    pos.write_bytes(whole[:-1])
    assert birthday_errors(load_book(path, TODAY, details_file=str(pos)))


def fails_with(error):
    def fail(*args, **kwargs):
        raise error
    return fail


@pytest.mark.parametrize("error, says", [
    (PermissionError(13, "in use"), "cannot be read right now"),
    (OSError(22, "network name is no longer available"), "drive or network"),
    (FileNotFoundError(2, "gone"), "was not found"),
])
def test_a_pos_file_that_cannot_be_reached_stops_birthdays_and_pauses_follow_ups(tmp_path, make_runner, monkeypatch, error, says):
    path, pos = xls_setup(tmp_path, old_xls(XLS_ROWS))
    read = type(pos).read_bytes                        # only the POS file fails: the customer file is read the same way
    monkeypatch.setattr(type(pos), "read_bytes", lambda p: fails_with(error)() if p == pos else read(p))
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = load_book(path, TODAY, details_file=str(pos))
    runner.cycle(book, NOW)
    assert len(birthday_errors(book)) == 1 and says in birthday_errors(book)[0]
    assert sender.sent == [] and any(i.where == PAUSED for i in book.issues)
    monkeypatch.undo()                                                                   # the drive is back
    runner.cycle(load_book(path, TODAY, details_file=str(pos)), NOW)
    assert len(sender.sent) == 8                                                         # 5 follow-ups + 3 wishes


def test_a_pc_without_the_new_component_says_to_run_the_installer(tmp_path, monkeypatch):
    path, pos = xls_setup(tmp_path, old_xls(XLS_ROWS))
    real = builtins.__import__
    monkeypatch.setattr(builtins, "__import__",
                        lambda name, *a, **k: fails_with(ImportError(name))() if name == "xlrd" else real(name, *a, **k))
    book = load_book(path, TODAY, details_file=str(pos))
    assert book.ok and "install.bat" in birthday_errors(book)[0]


def test_a_new_format_file_named_xls_is_still_read(tmp_path):
    path, pos = xls_setup(tmp_path, b"")
    make_details(tmp_path, [["ALICE TAN", "012-3456789", IC_TODAY, None]])
    pos.write_bytes((tmp_path / DETAILS).read_bytes())
    book = load_book(path, TODAY, details_file=str(pos))
    assert birthday_errors(book) == [] and any("1 birth dates read" in i.text for i in book.issues)
