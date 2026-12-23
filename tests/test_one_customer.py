"""Who counts as one customer: the latest number (owner, 22 Dec 2026), children's name typos, typed dates, renamed rules."""
from datetime import date, timedelta

import pytest

from followup_desk.sender import FakeSender
from followup_desk.workbook import load_book, settings_file_for
from tests.conftest import NOW, TODAY, edit_workbook
from tests.test_adversarial_input import row
from tests.test_birthdays import setup
from tests.test_shoplog import make_companion, make_log

DUE = TODAY - timedelta(days=14)            # adults' 1st follow-up is due today
OLD, NEW = "012-5550002", "017-5550003"
OLD_SENT, NEW_SENT = "60125550002", "60175550003"
NAME = "LEE MEI LING"


def follow_ups(path, make_runner, db="state.db", day=0):
    sender = FakeSender()
    runner, store = make_runner(sender, net=NOW + timedelta(days=day), db=db)
    report = runner.cycle(load_book(path, TODAY + timedelta(days=day)), NOW + timedelta(days=day))
    store.close()
    return [p for p, t in sender.sent if "birthday" not in t], report


def shop(tmp_path, rows):
    path = make_log(tmp_path, rows)
    make_companion(path)
    return path


def levels(path, words):
    return [i.level for i in load_book(path, TODAY).issues if words in i.text]


@pytest.mark.parametrize("order", [1, -1])
def test_messages_go_to_the_latest_number_whatever_the_row_order(tmp_path, make_runner, order):
    rows = [row(NAME, OLD, TODAY - timedelta(days=270)), row(NAME, NEW, TODAY - timedelta(days=60))]
    path = shop(tmp_path, rows[::order])
    assert follow_ups(path, make_runner)[0] == [NEW_SENT]                  # the older collection's 2nd follow-up
    assert levels(path, "goes to the latest one") == ["warning"]


def test_the_same_collection_on_two_numbers_is_messaged_once(tmp_path, make_runner):
    assert follow_ups(shop(tmp_path, [row(NAME, OLD, DUE), row(NAME, NEW, DUE)]), make_runner)[0] == [NEW_SENT]


def test_a_new_number_added_later_repeats_nothing(tmp_path, make_runner):
    assert follow_ups(shop(tmp_path, [row(NAME, OLD, DUE)]), make_runner)[0] == [OLD_SENT]
    path = shop(tmp_path, [row(NAME, OLD, DUE), row(NAME, NEW, DUE)])
    assert follow_ups(path, make_runner, day=1)[0] == []


def test_a_stop_on_the_old_number_covers_the_new_one(tmp_path, make_runner):
    path = shop(tmp_path, [row(NAME, OLD, TODAY - timedelta(days=270)), row(NAME, NEW, DUE)])
    edit_workbook(settings_file_for(path), lambda wb: wb["Opt-out"].__setitem__("A2", OLD))
    assert follow_ups(path, make_runner)[0] == []


def test_different_birth_dates_are_different_people(tmp_path, make_runner):
    rows = [row(NAME, OLD, DUE), row(NAME, NEW, DUE), row(NAME, "019-5550004", DUE)]    # the third: nobody can tell
    path = setup(tmp_path, rows, [[NAME, OLD, None, date(1980, 1, 2)], [NAME, NEW, None, date(1991, 3, 4)]])
    assert sorted(follow_ups(path, make_runner)[0]) == [OLD_SENT, NEW_SENT, "60195550004"]
    assert levels(path, "different people and each keeps") == ["info"]


def test_the_same_birth_date_is_proof_so_only_a_note(tmp_path, make_runner):
    path = setup(tmp_path, [row(NAME, OLD, DUE), row(NAME, NEW, DUE)],
                 [[NAME, OLD, None, date(1980, 1, 2)], [NAME, NEW, None, date(1980, 1, 2)]])
    assert follow_ups(path, make_runner)[0] == [NEW_SENT] and levels(path, "goes to the latest one") == ["info"]


def test_numbers_are_not_joined_while_the_birth_dates_cannot_be_read(tmp_path):
    path = setup(tmp_path, [row(NAME, OLD, DUE), row(NAME, NEW, DUE)], None)        # the linked file is missing
    assert {c.phone for c in load_book(path, TODAY).customers} == {OLD_SENT, NEW_SENT}


KID_DUE = TODAY - timedelta(days=180)
KIDS = [row("TAN JIA YING", OLD, KID_DUE, item="KID"), row("TAN JIA YIN", OLD, KID_DUE, item="KID")]


def test_a_typo_in_a_childs_name_is_one_check_up(tmp_path, make_runner):
    assert follow_ups(shop(tmp_path, KIDS), make_runner)[0] == [OLD_SENT]


def test_brother_and_sister_with_their_own_birth_dates_stay_two(tmp_path, make_runner):
    path = setup(tmp_path, KIDS, [["TAN JIA YING", OLD, None, date(2015, 1, 2)], ["TAN JIA YIN", OLD, None, date(2017, 3, 4)]])
    assert follow_ups(path, make_runner)[0] == [OLD_SENT] * 2


@pytest.mark.parametrize("first", range(2))
def test_a_typo_row_added_after_the_message_repeats_nothing(tmp_path, make_runner, first):
    names = ["ALI BIN ABU", "ALI B ABU"]                                  # whichever key the app settles on
    assert len(follow_ups(shop(tmp_path, [row(names[first], OLD, DUE)]), make_runner)[0]) == 1
    path = shop(tmp_path, [row(n, OLD, DUE) for n in names])
    assert follow_ups(path, make_runner, day=1)[0] == []


@pytest.mark.parametrize("typed_after, sent_today", [(1, False), (6, False), (7, True), (14, True)])
def test_a_follow_up_date_typed_far_too_early_is_not_used(tmp_path, make_runner, typed_after, sent_today):
    doc = TODAY - timedelta(days=typed_after)
    path = shop(tmp_path, [row(NAME, OLD, doc)])
    edit_workbook(path, lambda wb: wb.active.__setitem__("G2", TODAY))
    assert bool(follow_ups(path, make_runner)[0]) is sent_today
    assert bool(levels(path, "too early")) is not sent_today


def rules_edit(path, fn):
    edit_workbook(settings_file_for(path), lambda wb: fn(wb["Rules"]))


def rule_row(ws, rule_id):
    return next(r for r in range(2, ws.max_row + 1) if ws.cell(r, 1).value == rule_id)


def test_renaming_a_rule_that_already_sent_stops_sending(tmp_path, make_runner):
    path = shop(tmp_path, [row(NAME, OLD, KID_DUE, item="KID")])
    assert follow_ups(path, make_runner)[0] == [OLD_SENT]
    rules_edit(path, lambda ws: setattr(ws.cell(rule_row(ws, "K1"), 1), "value", "KID1"))
    sent, report = follow_ups(path, make_runner, day=1)
    assert sent == [] and "no longer has K1" in report.blocked
    rules_edit(path, lambda ws: setattr(ws.cell(rule_row(ws, "KID1"), 1), "value", "K1"))
    sent, report = follow_ups(path, make_runner, day=1)
    assert sent == [] and report.blocked is None


@pytest.mark.parametrize("series_kept", [True, False])
def test_a_rule_renamed_or_deleted_keeps_its_history_through_the_series(tmp_path, make_runner, series_kept):
    path = shop(tmp_path, [row(NAME, OLD, DUE)])
    assert follow_ups(path, make_runner)[0] == [OLD_SENT]

    def edit(ws):
        r = rule_row(ws, "F1")
        if series_kept:
            ws.cell(r, 1).value = "F9"
        else:
            ws.cell(r, 10).value = None                                  # same id, series wiped
    rules_edit(path, edit)
    assert follow_ups(path, make_runner, day=1)[0] == []


def test_deleting_a_rule_and_adding_none_does_not_stop_the_others(tmp_path, make_runner):
    path = shop(tmp_path, [row("KID ONE", OLD, KID_DUE, item="KID"), row(NAME, NEW, DUE + timedelta(days=1))])
    assert follow_ups(path, make_runner)[0] == [OLD_SENT]
    rules_edit(path, lambda ws: ws.delete_rows(rule_row(ws, "K1")))
    assert follow_ups(path, make_runner, day=1)[0] == [NEW_SENT]
