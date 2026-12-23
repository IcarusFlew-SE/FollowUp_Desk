import threading
from datetime import datetime, time, timedelta, timezone

from followup_desk.runner import BREAKER, MAX_ATTEMPTS, Runner
from followup_desk.sender import FakeSender, Outcome, SendResult
from followup_desk.store import Store
from followup_desk.workbook import load_book
from tests.conftest import NOW, edit_workbook, ids, set_setting, with_settings

# What the demo workbook should produce on 2026-10-14 (shop time):
DEMO_DUE = {("DEMO-1", "r1"), ("DEMO-1", "r5"), ("DEMO-2", "r2"), ("DEMO-2", "r4"),
            ("DEMO-2", "r6"), ("DEMO-3", "r3")}
DEMO_MISSED = {("DEMO-4", "r3")}


def test_plan_matches_the_expected_demo_schedule(demo_xlsx, make_runner):
    runner, _ = make_runner()
    plan = runner.plan(load_book(demo_xlsx), NOW)
    assert ids(plan.due) == DEMO_DUE and ids(plan.missed) == DEMO_MISSED and not plan.problems


def test_every_message_goes_out_exactly_once_across_many_cycles(demo_xlsx, make_runner):
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = load_book(demo_xlsx)
    reports = [runner.cycle(book, NOW) for _ in range(4)]
    assert [r.sent for r in reports] == [5, 1, 0, 0]            # batch_size 5, then the last one
    assert len(sender.sent) == 6 == len(set(sender.sent))       # no duplicates


def test_children_are_messaged_at_the_guardians_number_and_addressed_to_the_guardian(demo_xlsx, make_runner):
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(with_settings(load_book(demo_xlsx), batch_size=50), NOW)
    kid = [text for phone, text in sender.sent if "Ben Lim" in text]
    assert len(kid) == 3 and all(t.startswith("Hi Mrs Lim") for t in kid)
    assert {phone for phone, text in sender.sent if "Ben Lim" in text} == {"60187654321"}


def test_restarting_the_app_does_not_resend(demo_xlsx, tmp_path, make_runner):
    sender = FakeSender()
    runner, store = make_runner(sender)
    book = with_settings(load_book(demo_xlsx), batch_size=50)
    runner.cycle(book, NOW)
    store.close()
    runner2, _ = make_runner(sender)                             # fresh process, same database file
    assert runner2.cycle(book, NOW).sent == 0 and len(sender.sent) == 6


def test_missed_messages_wait_for_the_client_and_then_go_once(demo_xlsx, make_runner):
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = with_settings(load_book(demo_xlsx), batch_size=50)
    runner.cycle(book, NOW)
    assert not any("Dina Wong" in t for _, t in sender.sent)
    assert runner.cycle(book, NOW, include_missed=True).sent == 1
    assert runner.cycle(book, NOW, include_missed=True).sent == 0


def test_send_missed_click_sends_the_missed_messages_before_due_ones(demo_xlsx, make_runner):
    """Regression: with more due items than the batch size, one click used to send none of the missed ones."""
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = with_settings(load_book(demo_xlsx), batch_size=1)
    plan = runner.plan(book, NOW)
    assert plan.due and plan.missed
    missed_text = plan.missed[0].text
    runner.cycle(book, NOW, include_missed=True)
    assert [t for _, t in sender.sent] == [missed_text]


def test_pc_off_for_ten_days_catches_up_inside_grace_but_never_resends_old_items(demo_xlsx, make_runner):
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = with_settings(load_book(demo_xlsx), batch_size=50)
    later = NOW + timedelta(days=10)                             # app was closed; clock is correct
    runner2 = Runner(runner.store, sender, net_time=lambda: later, sleep=runner.sleep, rng=runner.rng)
    plan = runner2.plan(book, later)
    # short-grace messages (follow-ups, birthdays) are now late: shown to the client, not sent
    assert {("DEMO-1", "r1"), ("DEMO-1", "r5"), ("DEMO-2", "r2"), ("DEMO-2", "r6")} <= ids(plan.missed)
    # long-grace check-up reminders (30 days) are still inside their window: caught up automatically
    assert ids(plan.due) == {("DEMO-2", "r4"), ("DEMO-3", "r3")}
    assert runner2.cycle(book, later).sent == 2
    assert runner2.cycle(book, later).sent == 0


def test_a_message_just_inside_grace_is_still_sent_after_a_gap(demo_xlsx, make_runner):
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = with_settings(load_book(demo_xlsx), batch_size=50)
    on_day_4 = NOW + timedelta(days=4)                           # DEMO-1 R1 due 10-14, grace 5
    runner = Runner(runner.store, sender, net_time=lambda: on_day_4, sleep=runner.sleep, rng=runner.rng)
    plan = runner.plan(book, on_day_4)
    assert ("DEMO-1", "r1") in ids(plan.due)


def test_shop_timezone_decides_the_date_not_the_pc(demo_xlsx, make_runner):
    runner, _ = make_runner()
    book = load_book(demo_xlsx)
    before_midnight = datetime(2026, 10, 13, 15, 0, tzinfo=timezone.utc)   # 23:00 on the 13th in KL
    after_midnight = datetime(2026, 10, 13, 17, 0, tzinfo=timezone.utc)    # 01:00 on the 14th in KL
    early, late = runner.plan(book, before_midnight), runner.plan(book, after_midnight)
    assert str(early.today) == "2026-10-13" and str(late.today) == "2026-10-14"
    assert ("DEMO-1", "r5") not in ids(early.due) and ("DEMO-1", "r5") in ids(late.due)


def test_first_run_baseline_prevents_a_flood_of_old_messages(demo_xlsx, make_runner):
    set_setting(demo_xlsx, "start_date", None)                   # use the first-run date instead
    runner, _ = make_runner()
    plan = runner.plan(load_book(demo_xlsx), NOW)
    assert ids(plan.due) == {("DEMO-1", "r1"), ("DEMO-1", "r5")}   # only items due on/after day one
    assert not plan.missed


def test_wrong_pc_clock_blocks_all_sending(demo_xlsx, make_runner):
    sender = FakeSender()
    runner, store = make_runner(sender, net=NOW + timedelta(days=2))
    report = runner.cycle(load_book(demo_xlsx), NOW)
    assert report.blocked and "differs from internet time" in report.blocked
    assert not sender.sent and store.recent() == []


def test_offline_blocks_sending(demo_xlsx, make_runner):
    sender = FakeSender()
    runner, _ = make_runner(sender, net=None)
    assert "no internet" in runner.cycle(load_book(demo_xlsx), NOW).blocked and not sender.sent


def test_outside_sending_hours_nothing_is_sent_and_nothing_is_lost(demo_xlsx, make_runner):
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = with_settings(load_book(demo_xlsx), batch_size=50)
    book = with_settings(book, send_start=time(10, 0), send_end=time(18, 0))
    night = datetime(2026, 10, 14, 15, 0, tzinfo=timezone.utc)     # 23:00 KL
    runner = Runner(runner.store, sender, net_time=lambda: night, sleep=runner.sleep, rng=runner.rng)
    assert "Outside sending hours" in runner.cycle(book, night).blocked and not sender.sent
    morning = datetime(2026, 10, 14, 3, 0, tzinfo=timezone.utc)    # 11:00 KL
    runner = Runner(runner.store, sender, net_time=lambda: morning, sleep=runner.sleep, rng=runner.rng)
    assert runner.cycle(book, morning).sent == 6


def test_whatsapp_not_connected_blocks_without_claiming_anything(demo_xlsx, make_runner):
    sender = FakeSender(not_ready="WhatsApp is not connected.")
    runner, store = make_runner(sender)
    report = runner.cycle(load_book(demo_xlsx), NOW)
    assert report.blocked == "WhatsApp is not connected." and store.recent() == []


def test_daily_cap_is_enforced_across_cycles(demo_xlsx, make_runner):
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = with_settings(load_book(demo_xlsx), max_per_day=4, batch_size=3)
    assert runner.cycle(book, NOW).sent == 3
    assert runner.cycle(book, NOW).sent == 1
    report = runner.cycle(book, NOW)
    assert report.sent == 0 and "Daily limit" in report.blocked and len(sender.sent) == 4
    tomorrow = NOW + timedelta(days=1)
    runner = Runner(runner.store, sender, net_time=lambda: tomorrow, sleep=runner.sleep, rng=runner.rng)
    assert runner.cycle(book, tomorrow).sent == 2                  # the rest go out under the new day's cap
    assert len(sender.sent) == 6 == len(set(sender.sent))


def test_circuit_breaker_stops_the_cycle_after_consecutive_failures(demo_xlsx, make_runner):
    sender = FakeSender([SendResult(Outcome.FAILED, "x")] * 10)
    runner, _ = make_runner(sender)
    report = runner.cycle(with_settings(load_book(demo_xlsx), batch_size=50), NOW)
    assert report.failed == BREAKER and report.aborted and not sender.sent
    assert report.waiting == len(DEMO_DUE) - BREAKER


def test_failed_messages_are_retried_a_limited_number_of_times(demo_xlsx, make_runner):
    book = with_settings(load_book(demo_xlsx), batch_size=1)
    book = type(book)(book.settings, book.customers[:1], book.rules[:1], book.messages, book.issues, ())
    sender = FakeSender([SendResult(Outcome.FAILED, "no")] * 10)
    runner, _ = make_runner(sender)
    for _ in range(MAX_ATTEMPTS + 2):
        runner.cycle(book, NOW)
    plan = runner.plan(book, NOW)
    assert not plan.due and len(plan.gave_up) == 1                 # shown to the client, never retried again


def test_unknown_outcome_is_never_resent_until_the_client_decides(demo_xlsx, make_runner):
    sender = FakeSender([SendResult(Outcome.UNCERTAIN, "still in box")])
    runner, store = make_runner(sender)
    book = with_settings(load_book(demo_xlsx), batch_size=1)
    runner.cycle(book, NOW)
    uncertain = next(r for r in store.recent() if r["status"] == "uncertain")
    key = (uncertain["customer_id"], uncertain["rule_id"], uncertain["period_key"])
    before = {(store.ledger_id(p.due.customer.key), p.due.rule.id, p.due.period_key) for p in runner.plan(
        with_settings(book, batch_size=50), NOW).due}
    assert before and key not in before          # the key format matches the plan's (not vacuous)
    assert key not in {(store.ledger_id(p.due.customer.key), p.due.rule.id, p.due.period_key) for p in runner.plan(book, NOW).due}
    store.resolve(uncertain["id"], was_sent=True, now=NOW)
    assert key not in {(store.ledger_id(p.due.customer.key), p.due.rule.id, p.due.period_key) for p in runner.plan(book, NOW).due}


class _Exploding(FakeSender):
    def send(self, phone, text):
        raise RuntimeError("browser crashed")


def test_a_sender_that_crashes_leaves_an_uncertain_record_not_a_retry(demo_xlsx, make_runner):
    runner, store = make_runner(_Exploding())
    report = runner.cycle(with_settings(load_book(demo_xlsx), batch_size=1), NOW)
    assert report.uncertain == 1 and store.recent()[0]["status"] == "uncertain"


def test_interruption_mid_send_is_recovered_without_resending(demo_xlsx, tmp_path, make_runner):
    sender = FakeSender()
    runner, store = make_runner(sender)
    book = with_settings(load_book(demo_xlsx), batch_size=50)
    item = runner.plan(book, NOW).due[0].due
    store.claim(store.ledger_id(item.customer.key), item.rule.id, item.period_key, item.due_date, "2026-10-14", NOW)   # killed here
    store.close()
    runner2, store2 = make_runner(sender)
    assert store2.recover_pending(NOW) == 1
    runner2.cycle(book, NOW)
    assert len(sender.sent) == 5                                   # the in-flight one was not sent again


def test_stopping_the_app_interrupts_sending(demo_xlsx, make_runner):
    sender = FakeSender()
    runner, _ = make_runner(sender)
    stop = threading.Event()
    stop.set()
    report = runner.cycle(with_settings(load_book(demo_xlsx), batch_size=50), NOW, stop=stop)
    assert report.sent == 0 and "turned off" in report.aborted


def test_an_empty_field_blocks_that_message_instead_of_sending_it_half_empty(demo_xlsx, make_runner):
    set_setting(demo_xlsx, "birthday_voucher", "")
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = with_settings(load_book(demo_xlsx), batch_size=50)
    plan = runner.plan(book, NOW)
    assert {p.due.rule.id for p in plan.problems} == {"r5", "r6"}
    runner.cycle(book, NOW)
    assert all("birthday" not in t.lower() for _, t in sender.sent)


def test_renaming_a_rule_does_not_cause_duplicates(demo_xlsx, make_runner):
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(with_settings(load_book(demo_xlsx), batch_size=50), NOW)
    edit_workbook(demo_xlsx, lambda wb: wb["Rules"].__setitem__("B2", "Totally new name"))
    book = load_book(demo_xlsx)
    assert runner.cycle(with_settings(book, batch_size=50), NOW).sent == 0


def test_opting_out_takes_effect_before_the_next_batch(demo_xlsx, make_runner):
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(demo_xlsx), NOW)                        # first batch of 5
    def opt_out(wb):
        ws = wb["Customers"]
        for row in ws.iter_rows(min_row=2):
            if row[0].value == "DEMO-3":
                row[9].value = "Opted-out"
    edit_workbook(demo_xlsx, opt_out)
    runner.cycle(load_book(demo_xlsx), NOW)
    assert not any("Chandra" in t for _, t in sender.sent) or any("Chandra" in t for _, t in sender.sent[:5])


def test_fatal_data_problem_stops_the_cycle_cleanly(tmp_path, make_runner):
    runner, _ = make_runner()
    report = runner.cycle(load_book(tmp_path / "missing.xlsx"), NOW)
    assert report.blocked.startswith("Fix the data file first")


def round_with_times(demo_xlsx, make_runner, *times):
    """One round of up to 5 messages where the clock reads `times`, one per message."""
    sender = FakeSender()
    runner, store = make_runner(sender)
    runner.now_fn = iter(times).__next__
    book = with_settings(load_book(demo_xlsx), send_start=time(9), send_end=time(22))      # the demo sends round the clock
    return runner.cycle(book, NOW), sender, store


def test_a_round_stops_at_closing_time(demo_xlsx, make_runner):
    """R29b: the hours were checked only when the round started, so the last messages went out after closing."""
    closing = NOW.replace(hour=14)                                       # 22:00 in Kuala Lumpur
    report, sender, store = round_with_times(demo_xlsx, make_runner, NOW, closing - timedelta(seconds=1), closing)
    assert report.sent == len(sender.sent) == 2 and "sending hours" in report.aborted
    assert report.waiting == 4 and len(store.recent(50)) == 2            # the rest are not claimed, so they go out later


def test_a_round_interrupted_by_sleep_does_not_carry_on_the_next_day(demo_xlsx, make_runner):
    """R29b: the PC slept overnight in a gap; it is inside sending hours again, but the plan is yesterday's."""
    report, sender, _ = round_with_times(demo_xlsx, make_runner, NOW, NOW + timedelta(days=1))
    assert report.sent == len(sender.sent) == 1 and report.aborted
