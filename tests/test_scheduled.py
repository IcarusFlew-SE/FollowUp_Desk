"""Scheduled messages: a fixed date and time, sent once, through the same safeguards."""
from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone

import pytest

from followup_desk.domain import Audience, DueState, Kind, Scheduled, evaluate_scheduled
from followup_desk.sender import FakeSender
from followup_desk.workbook import load_book, parse_clock
from tests.conftest import NOW, TODAY, customer, edit_workbook, ids, with_settings
from tests.test_adversarial_input import row
from tests.test_one_customer import shop

LONG_AGO = date(2020, 1, 1)


def sched(**kw) -> Scheduled:
    base = dict(id="s1", name="Notice", audience=Audience.ALL, send_on=date(2026, 10, 14),
                send_at=time(10, 0), grace_days=3, message="m", customer_ids=frozenset())
    base.update(kw)
    return Scheduled(**base)


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, day, hour, minute)


def run(items, customers, now, start=LONG_AGO, visible=30):
    return evaluate_scheduled(customers, items, now, start, visible)


# ------------------------------------------------------------------ engine

def test_nothing_before_the_chosen_date():
    assert run([sched()], [customer()], at(13, 23, 59)) == []


def test_nothing_on_the_day_before_the_chosen_time_then_due_from_that_minute():
    assert run([sched()], [customer()], at(14, 9, 59)) == []
    [item] = run([sched()], [customer()], at(14, 10, 0))
    assert item.state is DueState.DUE and item.period_key == "once" and item.rule.id == "sched_s1"


def test_still_due_inside_grace_then_missed_then_gone():
    assert run([sched()], [customer()], at(17, 9))[0].state is DueState.DUE      # 3 days late = grace
    assert run([sched()], [customer()], at(18, 9))[0].state is DueState.MISSED
    assert run([sched()], [customer()], datetime(2026, 11, 16, 9))[0].state is DueState.MISSED  # 3 + 30 days
    assert run([sched()], [customer()], datetime(2026, 11, 17, 9)) == []


def test_audience_and_named_customers_are_respected():
    adult, child = customer(id="A"), customer(id="K", kind=Kind.CHILD)
    assert {d.customer.id for d in run([sched(audience=Audience.ADULT)], [adult, child], at(14, 11))} == {"A"}
    named = sched(customer_ids=frozenset({"K"}))
    assert {d.customer.id for d in run([named], [adult, child], at(14, 11))} == {"K"}


def test_consent_and_opt_out_still_block_scheduled_messages():
    people = [customer(id="A", consent=False), customer(id="B", active=False), customer(id="C", phone="")]
    assert run([sched()], people, at(14, 11)) == []


def test_a_naming_list_with_no_matching_customer_never_turns_into_everyone():
    assert run([sched(customer_ids=frozenset({"NOBODY"}))], [customer(id="A")], at(14, 11)) == []


def test_dates_before_the_start_date_are_ignored():
    assert run([sched()], [customer()], at(14, 11), start=date(2026, 10, 15)) == []


# ------------------------------------------------------------------ loader

def enable(path, **cells):
    def apply(wb):
        ws = wb["Scheduled"]
        ws["C2"] = "Yes"
        for ref, value in cells.items():
            ws[ref] = value
    edit_workbook(path, apply)


def test_demo_scheduled_row_loads(demo_xlsx):
    enable(demo_xlsx)
    book = load_book(demo_xlsx)
    [s] = book.scheduled
    assert (s.id, s.send_on, s.send_at, s.customer_ids) == ("s1", TODAY, time(9, 0), frozenset({"DEMO-1"}))


def test_disabled_row_is_not_loaded(demo_xlsx):
    assert load_book(demo_xlsx).scheduled == ()


def test_blank_time_means_the_moment_sending_opens(demo_xlsx):
    enable(demo_xlsx, E2=None)
    assert load_book(demo_xlsx).scheduled[0].send_at == time(0, 0)       # demo send_start is 00:00


@pytest.mark.parametrize("cell, value, fragment", [
    ("D2", "not a date", "send_date"),
    ("D2", None, "send_date"),
    ("E2", "25:99", "send_time"),
    ("F2", "Everyone", "audience"),
    ("I2", "no_such_message", "was not found"),
    ("H2", "abc", "grace_days"),
])
def test_bad_rows_are_switched_off_with_a_clear_reason(demo_xlsx, cell, value, fragment):
    enable(demo_xlsx, **{cell: value})
    book = load_book(demo_xlsx)
    assert book.ok and book.scheduled == ()
    assert any(i.level == "error" and i.where.startswith("Scheduled row 2") and fragment in i.text
               for i in book.issues)


def test_unknown_customer_ids_warn_but_do_not_widen_the_audience(demo_xlsx):
    enable(demo_xlsx, G2="DEMO-1, GHOST")
    book = load_book(demo_xlsx)
    assert book.scheduled[0].customer_ids == frozenset({"DEMO-1", "GHOST"})
    assert any(i.level == "warning" and "GHOST" in i.text for i in book.issues)


def test_duplicate_ids_and_a_damaged_sheet_do_not_break_the_rest(demo_xlsx):
    def apply(wb):
        ws = wb["Scheduled"]
        ws["C2"] = "Yes"
        ws.append(list(c.value for c in ws[2]))                          # same id again
    edit_workbook(demo_xlsx, apply)
    book = load_book(demo_xlsx)
    assert len(book.scheduled) == 1 and any("duplicate id" in i.text for i in book.issues)

    edit_workbook(demo_xlsx, lambda wb: wb["Scheduled"].__setitem__("A1", "oops"))
    book = load_book(demo_xlsx)
    assert book.ok and book.scheduled == () and len(book.rules) == 6
    assert any("Scheduled sheet" in i.where for i in book.issues)


def test_workbooks_without_the_sheet_still_work(demo_xlsx):
    edit_workbook(demo_xlsx, lambda wb: wb.remove(wb["Scheduled"]))
    book = load_book(demo_xlsx)
    assert book.ok and book.scheduled == ()


def test_excel_time_stored_as_a_fraction_of_a_day_is_understood():
    assert parse_clock(0.4375) == time(10, 30)
    with pytest.raises(ValueError):
        parse_clock(1.5)


# ------------------------------------------------------------------ end to end

def test_scheduled_message_goes_out_once_to_the_named_customer_only(demo_xlsx, make_runner):
    enable(demo_xlsx)
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = with_settings(load_book(demo_xlsx), batch_size=50)
    for _ in range(3):
        runner.cycle(book, NOW)
    notices = [(phone, text) for phone, text in sender.sent if "quick notice" in text]
    assert len(notices) == 1 and notices[0][0] == "60123456789"          # DEMO-1 only, once
    assert notices[0][1].startswith("Hi Aisha Karim, a quick notice from Demo Optical")


def test_scheduled_message_waits_for_its_time(demo_xlsx, make_runner):
    enable(demo_xlsx, E2="23:00")                                         # NOW is 13:00 shop time
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = with_settings(load_book(demo_xlsx), batch_size=50)
    runner.cycle(book, NOW)
    assert not any("quick notice" in t for _, t in sender.sent)
    later = NOW + timedelta(hours=10, minutes=1)                          # 23:01 shop time
    runner2, _ = make_runner(sender, net=later)
    plan = runner2.plan(book, later)
    assert ("DEMO-1", "sched_s1") in ids(plan.due)


def test_wrong_pc_clock_cannot_trigger_a_scheduled_message(demo_xlsx, make_runner):
    enable(demo_xlsx)
    sender = FakeSender()
    skewed_pc = NOW + timedelta(days=40)                                  # PC date far ahead of the internet
    runner, _ = make_runner(sender, net=NOW)
    report = runner.cycle(with_settings(load_book(demo_xlsx), batch_size=50), skewed_pc)
    assert report.blocked and sender.sent == []


def test_a_broadcast_is_spread_over_days_by_the_daily_limit(demo_xlsx, make_runner):
    def many(wb):
        ws = wb["Scheduled"]
        ws["C2"], ws["G2"], ws["H2"] = "Yes", None, 5                      # everyone, 5 days of grace
    edit_workbook(demo_xlsx, many)
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = with_settings(load_book(demo_xlsx), batch_size=50, max_per_day=3)
    eligible = [c for c in book.customers if c.eligible]
    runner.cycle(book, NOW)
    assert len([t for _, t in sender.sent if "quick notice" in t]) <= 3
    tomorrow = NOW + timedelta(days=1)
    runner2, _ = make_runner(sender, net=tomorrow)
    runner2.cycle(book, tomorrow)
    notices = [(p, t) for p, t in sender.sent if "quick notice" in t]
    assert len(notices) == len(set(notices)) <= len(eligible)             # never twice to anyone


# ------------------------------------------------------------------ to the latest customers (owner, 26 Dec 2026)

def promotion(tmp_path, rows, who, audience="All"):
    path = shop(tmp_path, rows)
    values = ["P1", "Promotion", "Yes", TODAY, "09:00", audience, who, 3, "announcement"]

    def apply(wb):
        for column, value in enumerate(values, start=1):
            wb["Scheduled"].cell(2, column).value = value
    edit_workbook(path.parent / "FollowUp Settings.xlsx", apply)
    book = load_book(path, TODAY)
    due = evaluate_scheduled(book.customers, book.scheduled, at(14, 11), LONG_AGO, 30)
    return {d.customer.name for d in due}, [i.text for i in book.issues if i.where.startswith("Scheduled")], book


def collected(name, days_ago, phone, item="SV"):
    return row(name, phone, TODAY - timedelta(days=days_ago), item=item, orno=7)     # one receipt number for all of them


SHOP = [collected("OLDEST", 900, "012-3456781"), collected("NEWEST", 20, "012-3456782"), collected("NEWEST", 400, "012-3456782"),
        collected("MIDDLE", 100, "012-3456783"), collected("A CHILD", 50, "012-3456784", "KID")]


@pytest.mark.parametrize("who, audience, names", [
    ("latest 2", "All", {"NEWEST", "A CHILD"}), ("Latest 2", "Adult", {"NEWEST", "MIDDLE"}),
    ("latest 99", "All", {"OLDEST", "NEWEST", "MIDDLE", "A CHILD"}), (" LATEST  1 ", "All", {"NEWEST"})])
def test_a_promotion_can_go_to_the_latest_customers(tmp_path, who, audience, names):
    assert promotion(tmp_path, SHOP, who, audience)[:2] == (names, [])


@pytest.mark.parametrize("who", ["latest", "latest 0", "latest ten", "latest 5, 7", "latest5 customers"])
def test_an_unclear_latest_switches_the_row_off(tmp_path, who):
    names, issues, _ = promotion(tmp_path, SHOP, who)
    assert names == set() and "latest 300" in issues[0]


def test_customers_added_after_the_send_date_do_not_push_others_out(tmp_path):
    """Sending may take days: the group is fixed on the send date, so it does not grow as new customers are entered."""
    later = [*SHOP, collected("NEW TOMORROW", -1, "012-3456785")]
    assert promotion(tmp_path, later, "latest 2")[0] == {"NEWEST", "A CHILD"}


def test_a_stopped_customer_is_not_replaced_by_an_older_one(tmp_path):
    book = promotion(tmp_path, SHOP, "latest 2")[2]
    people = [replace(c, active=c.name != "NEWEST") for c in book.customers]
    assert {d.customer.name for d in run(book.scheduled, people, at(14, 11))} == {"A CHILD"}
