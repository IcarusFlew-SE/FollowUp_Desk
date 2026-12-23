"""The settings file the shop sees: plain labels, On/Off switches, technical parts hidden, and the upgrade of an older file."""
import queue
import tkinter as tk

import pytest
from openpyxl import Workbook, load_workbook

from followup_desk import controller as ctl
from followup_desk.config import AppConfig
from followup_desk.domain import titled_name
from followup_desk.sender import FakeSender
from followup_desk.template import LOG_SETTINGS, SHOP_SETTINGS, build_settings_workbook, upgrade_settings
from followup_desk.workbook import load_book, settings_file_for
from tests.conftest import NOW, TODAY, edit_workbook, set_setting
from tests.test_adversarial_input import row
from tests.test_shoplog import make_companion, make_log


def shop(tmp_path, **settings):
    path = make_log(tmp_path, [row("ALICE TAN", "012-3456789")])
    make_companion(path, **settings)
    return path


def rule_ids(path):
    return {r.id for r in load_book(path, TODAY).rules}


def test_the_shop_sees_only_what_it_may_change(tmp_path):
    wb = load_workbook(build_settings_workbook(tmp_path / "s.xlsx"))
    assert [ws.title for ws in wb if ws.sheet_state == "visible"] == ["Settings", "Messages", "Opt-out", "Scheduled", "Help"]
    assert wb.active.title == "Settings" and wb["Settings"].max_row == 1 + len(SHOP_SETTINGS) <= 12
    assert wb["Settings"].column_dimensions["D"].hidden and wb["Messages"].column_dimensions["C"].hidden
    seen = " ".join(str(c.value) for name in ("Settings", "Messages") for r in wb[name].iter_rows(max_col=2) for c in r)
    assert "_" not in seen.replace("shop_name", "")
    assert not {r[0] for r in SHOP_SETTINGS} & {r[0] for r in LOG_SETTINGS}


@pytest.mark.parametrize("switch, rules", [
    ("send_1st_follow_up", {"f1"}), ("send_2nd_follow_up", {"f3"}), ("send_birthdays", {"b1"}),
    ("send_kids_check_ups", {"k1", "k2", "k3", "k4", "k5", "k6"})])
def test_each_switch_turns_its_messages_off_and_keeps_their_history(tmp_path, switch, rules):
    path = shop(tmp_path)
    everything = rule_ids(path)
    set_setting(settings_file_for(path), switch, "Off")
    book = load_book(path, TODAY)
    assert everything - {r.id for r in book.rules} == rules and book.series["f1"] == "fu1"
    assert not [i for i in book.issues if i.level == "error"]


@pytest.mark.parametrize("typed", [None, "maybe"])
def test_an_unclear_switch_sends_nothing_and_says_so(tmp_path, typed):
    path = shop(tmp_path)
    set_setting(settings_file_for(path), "send_1st_follow_up", typed)
    book = load_book(path, TODAY)
    assert "f1" not in {r.id for r in book.rules}
    assert any(i.level == "error" and "Pick On or Off" in i.text for i in book.issues)


def test_a_missing_shop_name_is_named_as_the_shop_sees_it(tmp_path):
    book = load_book(shop(tmp_path, shop_name=None), TODAY)
    assert "'Shop name'" in book.fatal[0]


def test_a_row_the_shop_adds_needs_no_hidden_name(tmp_path):
    path = shop(tmp_path)

    def add(wb):
        wb["Settings"].append(["Voucher code", "ABC10"])
        wb["Messages"].append(["Holiday", "Hi {name}, use {voucher_code}"])
    edit_workbook(settings_file_for(path), add)
    book = load_book(path, TODAY)
    assert book.settings.extra["voucher_code"] == "ABC10" and "holiday" in book.messages


def old_file(path):
    """The layout used until 22 Dec 2026: technical names, everything visible."""
    wb = Workbook()
    wb.active.title = "Messages"
    for r in (["name", "text"], ["followup_1_adult", "Our own words, {name}"], ["followup_1_child", None], ["birthday", None], ["promo", "Hi {name}"]):
        wb["Messages"].append(r)
    sheets = {
        "Rules": [["id", "name", "enabled", "audience", "when", "date_column", "offset_days", "grace_days", "message", "series", "due_column"],
                  ["F1", "first", "Yes", "Adult", "Every time", "doc", 21, 5, "followup_1_adult", "FU1", None],
                  ["F2", "retired", "No", "Child", "Every time", "doc", 14, 10, "followup_1_child", "FU1", None],
                  ["F3", "second", "No", "Adult", "Every time", "doc", 270, 14, "followup_2_adult", "FU2", "2ND FOLLOW UP"]],
        "Settings": [["setting", "value", "notes"], ["shop_name", "Old Shop", ""], ["max_per_day", 12, ""], ["col_phone", "CONTACT NO", ""],
                     ["parking", "Level 2", ""], ["start_date", None, ""]],
        "Opt-out": [["phone", "name"], ["012-3456789", None], [None, None], ["013-3456789", "BEN"]],
        "Scheduled": [["id", "name", "enabled", "send_date", "send_time", "audience", "customer_ids", "grace_days", "message"],
                      ["S9", "closed", "No", TODAY, "10:00", "All", None, 3, "promo"]],
    }
    for title, data in sheets.items():
        ws = wb.create_sheet(title)
        for r in data:
            ws.append(r)
    wb.save(path)


def test_upgrading_an_old_file_keeps_everything_the_shop_had(tmp_path):
    path = make_log(tmp_path, [row("ALICE TAN", "012-3456789"), row("CARA", "014-3456789")])
    old, new = tmp_path / "old.xlsx", settings_file_for(path)
    old_file(old)
    before = old.read_bytes()
    upgrade_settings(old, new)
    assert old.read_bytes() == before
    book = load_book(path, TODAY)
    s, rules = book.settings, {r.id: r for r in book.rules}
    assert (s.shop_name, s.max_per_day, s.extra["parking"]) == ("Old Shop", 12, "Level 2")
    assert book.messages["followup_1_adult"] == "Our own words, {name}" and "promo" in book.messages
    assert "followup_1_child" not in book.messages                                   # blank = off, not our default text
    assert book.messages["birthday"].startswith("Happy birthday month") and "b1" in rules     # no rule used it before
    assert (rules["f1"].offset_days, rules["f1"].grace_days, rules["f1"].due_column) == (21, 5, "")
    assert "f3" not in rules and "f2" not in rules and book.series["f2"] == "fu1"
    settings = {r[3]: r[1] for r in load_workbook(new)["Settings"].iter_rows(min_row=2, values_only=True)}
    assert (settings["send_1st_follow_up"], settings["send_2nd_follow_up"]) == ("On", "Off")
    assert {c.name: c.active for c in book.customers} == {"ALICE TAN": False, "CARA": True}
    assert [r[0] for r in load_workbook(new)["Opt-out"].iter_rows(min_row=2, max_row=4, values_only=True)] == ["012-3456789", "013-3456789", None]
    assert load_workbook(new)["Scheduled"]["A2"].value == "S9"
    with pytest.raises(ValueError, match="already exists"):
        upgrade_settings(old, new)
    again = tmp_path / "again.xlsx"
    upgrade_settings(new, again)                                                     # a file in the new layout: nothing lost
    assert [[c.value for c in r] for ws in load_workbook(again) for r in ws] == [[c.value for c in r] for ws in load_workbook(new) for r in ws]


def test_upgrading_stops_when_the_opt_out_list_cannot_be_read(tmp_path):
    old_file(tmp_path / "old.xlsx")
    edit_workbook(tmp_path / "old.xlsx", lambda wb: wb["Opt-out"].__setitem__("A1", "number"))
    with pytest.raises(ValueError, match="no heading 'phone'"):
        upgrade_settings(tmp_path / "old.xlsx", tmp_path / "new.xlsx")
    assert not (tmp_path / "new.xlsx").exists()


@pytest.mark.parametrize("name, shown", [("MOHD FAIZ BIN ALI", "Mr. MOHD FAIZ BIN ALI"), ("Md. Noor", "Mr. Md. Noor"),
                                         ("AHMAD ZAKI", "Mr. AHMAD"), ("NORMAN LEE", "Mr. NORMAN")])
def test_part_names_are_never_used_alone(name, shown):
    assert titled_name(name, "Mr.") == shown


def test_the_banner_stays_red_while_checks_fail(tmp_path, monkeypatch):
    events = queue.Queue()
    worker = ctl.Worker(tmp_path / "state.db", "x.xlsx", FakeSender, lambda: NOW, events, now_fn=lambda: NOW)
    c = ctl.Controller(AppConfig(workbook="x.xlsx", enabled=True), worker, events)
    monkeypatch.setattr(worker, "_do_cycle", lambda **kw: 1 / 0)
    monkeypatch.setattr(c, "_request_cycle", lambda *a: None)
    for command in ("cycle", "quit"):
        worker.submit(command)
    worker.run()
    c.tick()
    assert c.status()[0] == "error" and "Something went wrong" in c.status()[1]
    events.put(("notice", "something else"))
    c.tick()
    assert c.status()[0] == "error"
    events.put(("cycle_done", None))                                                  # a check that worked
    c.tick()
    assert c.status()[0] == "ok"


def test_data_check_lists_what_to_do_and_folds_the_notes(tmp_path):
    from followup_desk.gui import App
    path = make_log(tmp_path, [row("ALICE TAN", "012-3456789"), row("NO PHONE", None)])
    make_companion(path)
    book = load_book(path, TODAY)
    c = ctl.Controller(AppConfig(workbook=str(path)), None, queue.Queue())
    c.snapshot = ctl.Snapshot("refresh", NOW, book, None, [], 0, None, None, [], False, "")
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    root.withdraw()
    try:
        app = App(root, c)
        lines = [app.t_check.item(i)["values"] for i in app.t_check.get_children()]
        assert [line[0] for line in lines] == ["Summary", "Must fix", "Notes"]
        assert "NO PHONE" in lines[1][2] and "Double-click" in lines[2][3]
        assert "ITEM TYPE" in app._detail["check"]["notes"][1]
    finally:
        root.destroy()
