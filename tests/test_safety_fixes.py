"""R19-R22: a STOP covers the whole person, the opt-out sheet is never silently ignored, a lost send history stops the app."""
import queue
from datetime import date

import pytest

from followup_desk.controller import Worker
from followup_desk.sender import FakeSender
from followup_desk.store import HistoryMissing, Store, check_history
from followup_desk.workbook import load_book, settings_file_for
from tests.conftest import NOW, TODAY, edit_workbook
from tests.test_adversarial_input import row
from tests.test_shoplog import make_companion, make_log


def status_book(tmp_path, *people):
    """people: (name, phone, STATUS)"""
    path = make_log(tmp_path, [row(name, phone) for name, phone, _ in people])

    def add_status(wb):
        ws = wb["Sheet1"]
        ws["O1"] = "STATUS"
        for n, (*_, status) in enumerate(people, start=2):
            ws.cell(n, 15, status)
    edit_workbook(path, add_status)
    make_companion(path)
    return load_book(path, TODAY)


def test_stop_on_one_row_covers_every_row_number_and_same_name(tmp_path):
    book = status_book(tmp_path, ("ALICE TAN", "012-3456789", "Stop"), ("ALICE TAN", "012-3456789", None),
                       ("HER SON", "012-3456789", None), ("Alice  Tan", "013-3456780", None), ("BEN", "014-3456780", None))
    assert [c.active for c in book.customers] == [False, False, False, False, True]
    listed = [i for i in book.issues if "has a STOP on another row" in i.text]
    assert len(listed) == 1 and "3456780" not in listed[0].text          # the other number is listed, masked


def test_stop_counts_even_on_a_row_that_is_skipped(tmp_path):
    book = status_book(tmp_path, ("ALICE TAN", None, "Stop"), ("ALICE TAN", "012-3456789", None),
                       (None, "013-3456780", "Stop"), ("BEN", "013-3456780", None), ("CARA", "014-3456780", None))
    assert {c.name: c.active for c in book.customers} == {"ALICE TAN": False, "BEN": False, "CARA": True}


@pytest.mark.parametrize("status, active, warned", [
    ("DNC", False, True), ("Do not contact", False, True), ("停止", False, True), ("Opted-out", False, False),
    ("Active", True, False), ("ok", True, False), ("-", True, False), ("  ", True, False)])
def test_an_unknown_status_word_stops_messages_and_is_listed(tmp_path, status, active, warned):
    book = status_book(tmp_path, ("ALICE TAN", "012-3456789", status))
    assert book.customers[0].active is active
    assert any("does not know this word" in i.text for i in book.issues) is warned


def renamed_opt_out(tmp_path, title, **extra):
    path = make_log(tmp_path, [row("A", "012-3456789"), row("B", "012-3456780")])
    make_companion(path)

    def apply(wb):
        wb["Opt-out"].append(["012-3456789"])
        wb["Opt-out"].title = title
        for name, phone in extra.items():
            ws = wb.create_sheet(name)
            ws.append(["phone"])
            ws.append([phone])
    edit_workbook(settings_file_for(path), apply)
    book = load_book(path, TODAY)
    return {c.name: c.active for c in book.customers}, book


@pytest.mark.parametrize("title", ["Optout", "OptOuts", "Opt out", "OPTED OUT", "Opt-out (2)", "STOP list"])
def test_opt_out_sheet_is_found_under_common_names(tmp_path, title):
    assert renamed_opt_out(tmp_path, title)[0] == {"A": False, "B": True}


def test_two_opt_out_sheets_both_count(tmp_path):
    assert renamed_opt_out(tmp_path, "Opt-out", Optout="012-3456780")[0] == {"A": False, "B": False}


@pytest.mark.parametrize("title", ["Blacklist", "Optical", "Stock"])
def test_without_an_opt_out_sheet_nobody_is_messaged(tmp_path, title):
    active, book = renamed_opt_out(tmp_path, title)
    assert not any(active.values())
    assert any(i.level == "error" and "NOBODY is messaged" in i.text for i in book.issues)


@pytest.mark.parametrize("grace, warned", [(1, True), (2, False)])       # 5 people, 2 a day: 3 days needed
def test_an_announcement_that_cannot_reach_everyone_is_flagged(tmp_path, grace, warned):
    path = make_log(tmp_path, [row(f"PERSON {n}", f"012-345678{n}") for n in range(5)] + [row("PERSON 0", "012-3456780")])
    make_companion(path, max_per_day=2)

    def switch_on(wb):
        wb["Scheduled"]["C2"], wb["Scheduled"]["H2"] = "Yes", grace
    edit_workbook(settings_file_for(path), switch_on)
    book = load_book(path, TODAY)
    assert book.scheduled
    found = [i.text for i in book.issues if "can be sent in time" in i.text]
    assert bool(found) is warned and all("for 5 people" in t and "grace_days to 2" in t for t in found)


@pytest.mark.parametrize("left_behind", [None, b""])
def test_a_missing_send_history_with_copies_stops_the_app(tmp_path, left_behind):
    db = tmp_path / "state.db"
    check_history(db)                                                     # first install: nothing to restore
    store = Store(db)
    for day in (date(2026, 10, 12), date(2026, 10, 13)):
        store.backup(tmp_path / "backup", day)
    store.close()
    check_history(db)                                                     # normal start
    db.unlink()
    if left_behind is not None:
        db.write_bytes(left_behind)
    with pytest.raises(HistoryMissing):
        check_history(db)

    events = queue.Queue()
    worker = Worker(db, "unused.xlsx", FakeSender, lambda: NOW, events, now_fn=lambda: NOW)
    worker.submit("quit")                                                 # so a worker that wrongly starts ends, not hangs
    worker.run()
    kind, text = events.get_nowait()
    assert kind == "fatal" and "state-2026-10-13.db" in text
    assert not db.exists() or db.stat().st_size == 0                      # no fresh history was created
