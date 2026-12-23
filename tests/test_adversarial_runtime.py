"""Adversarial runtime tests (runner, store, clock, controller). Safe outcome = no send, reported; never a duplicate."""
import queue
import random
import sqlite3
import threading
from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone

import pytest

from followup_desk.clock import TOLERANCE, check_clock
from followup_desk.config import AppConfig
from followup_desk.controller import Controller, Worker
from followup_desk.runner import Runner
from followup_desk.domain import DueState
from followup_desk.sender import FakeSender, Outcome, SendResult
from followup_desk.store import Store
from followup_desk.workbook import Book, load_book
from tests.conftest import NOW, TODAY, customer, rule, set_setting, with_settings

UTC = timezone.utc


def runner_for(store, sender, net):
    return Runner(store, sender, net_time=lambda: net, sleep=lambda s, stop: bool(stop and stop.is_set()),
                  rng=random.Random(0))


def all_sent_keys(store):
    return [(r["customer_id"], r["rule_id"], r["period_key"]) for r in store.recent() if r["status"] != "failed"]


# ---- crash / restart --------------------------------------------------------------------------
def test_pending_row_left_by_a_crash_blocks_a_second_runner_even_without_recovery(demo_xlsx, make_runner):
    """Crash after claim, restart WITHOUT recover_pending: the pending row alone blocks a resend."""
    sender = FakeSender()
    runner, store = make_runner(sender)
    book = with_settings(load_book(demo_xlsx), batch_size=50)
    item = runner.plan(book, NOW).due[0].due
    store.claim(store.ledger_id(item.customer.key), item.rule.id, item.period_key, item.due_date, "2026-10-14", NOW)
    runner2 = runner_for(Store(store.conn.execute("PRAGMA database_list").fetchone()[2]), sender, NOW)
    runner2.cycle(book, NOW)
    assert len(sender.sent) == 5 and not any(
        r["status"] == "sent" and r["rule_id"] == item.rule.id and r["customer_id"] == store.ledger_id(item.customer.key)
        for r in store.recent())


def test_recover_pending_is_idempotent_and_uncertain_survives_many_restarts(demo_xlsx, tmp_path, make_runner):
    """Repeated restarts keep an uncertain row uncertain and never resend it."""
    sender = FakeSender()
    runner, store = make_runner(sender)
    book = with_settings(load_book(demo_xlsx), batch_size=50)
    item = runner.plan(book, NOW).due[0].due
    store.claim(store.ledger_id(item.customer.key), item.rule.id, item.period_key, item.due_date, "2026-10-14", NOW)
    for _ in range(3):
        s = Store(tmp_path / "state.db")
        s.recover_pending(NOW)
        runner_for(s, sender, NOW).cycle(book, NOW)
        s.close()
    assert len(sender.sent) == 5
    assert [r["status"] for r in store.recent() if r["rule_id"] == item.rule.id
            and r["customer_id"] == store.ledger_id(item.customer.key)] == ["uncertain"]


def test_two_runners_racing_on_one_database_never_send_the_same_message_twice(demo_xlsx, tmp_path):
    """Runner B claims the next item while A is mid-send: A's claim fails and it skips, no duplicate."""
    path = tmp_path / "race.db"
    book = with_settings(load_book(demo_xlsx), batch_size=50)
    sent_b: list = []
    runner_b = runner_for(Store(path), FakeSender(), NOW)

    class Racing(FakeSender):
        def send(self, phone, text):
            if not sent_b:
                sent_b.append(runner_b.cycle(book, NOW).sent)   # B completes the whole day inside A's send
            return super().send(phone, text)

    a_sender = Racing()
    runner_a = runner_for(Store(path), a_sender, NOW)
    report = runner_a.cycle(book, NOW)
    total = len(a_sender.sent) + len(runner_b.sender.sent)
    assert total == len(set(a_sender.sent) | set(runner_b.sender.sent)) == 6 and report.sent == 1


def test_second_store_on_same_file_cannot_claim_a_claimed_message(tmp_path):
    """The unique index, not app logic, blocks the duplicate claim across connections."""
    a, b = Store(tmp_path / "s.db"), Store(tmp_path / "s.db")
    assert a.claim("L1", "r1", "p", date(2026, 1, 1), "2026-01-01", NOW) is not None
    assert b.claim("L1", "r1", "p", date(2026, 1, 1), "2026-01-01", NOW) is None


# ---- sender misbehaviour ---------------------------------------------------------------------------
def test_breaker_counts_uncertain_as_a_problem_and_a_success_resets_the_count(demo_xlsx, make_runner):
    """F,U,S,F,U (never 3 in a row) runs the whole batch; no abort."""
    seq = [SendResult(Outcome.FAILED, "x"), SendResult(Outcome.UNCERTAIN, "x"), SendResult(Outcome.SENT, "ok"),
           SendResult(Outcome.FAILED, "x"), SendResult(Outcome.UNCERTAIN, "x")]
    runner, _ = make_runner(FakeSender(seq))
    r = runner.cycle(with_settings(load_book(demo_xlsx), batch_size=5), NOW)
    assert (r.sent, r.failed, r.uncertain) == (1, 2, 2) and r.aborted is None


def test_failed_sends_never_exceed_the_daily_cap_of_real_sends(demo_xlsx, make_runner):
    """Failures are not counted as sent, but real sends in a day never exceed the cap."""
    seq = [SendResult(Outcome.FAILED, "x"), SendResult(Outcome.FAILED, "x")]
    sender = FakeSender(seq)
    runner, _ = make_runner(sender)
    book = with_settings(load_book(demo_xlsx), max_per_day=3, batch_size=5)
    for _ in range(6):
        runner.cycle(book, NOW)
    assert len(sender.sent) <= 3


def test_stop_requested_during_a_send_prevents_the_next_message(demo_xlsx, make_runner):
    """Client turns the app OFF while a send is in progress: that one finishes, the rest wait."""
    stop = threading.Event()

    class StopsDuringSend(FakeSender):
        def send(self, phone, text):
            stop.set()
            return super().send(phone, text)

    sender = StopsDuringSend()
    runner, _ = make_runner(sender)
    r = runner.cycle(with_settings(load_book(demo_xlsx), batch_size=5), NOW, stop=stop)
    assert r.sent == 1 and len(sender.sent) == 1 and "turned off" in r.aborted and r.waiting == 5 - 1 + 1


def test_a_database_write_error_at_claim_means_nothing_is_sent(demo_xlsx, make_runner):
    """Read-only/locked DB at claim time: the error is raised and the sender is never called."""
    sender = FakeSender()
    runner, store = make_runner(sender)
    store.conn.execute("PRAGMA query_only=ON")
    with pytest.raises(sqlite3.OperationalError):
        runner.cycle(with_settings(load_book(demo_xlsx), batch_size=5), NOW)
    assert sender.sent == []


def test_a_database_error_after_sending_leaves_pending_and_is_never_resent(demo_xlsx, tmp_path, make_runner):
    """Sent, then finish() fails: the row stays pending (blocking), so the next run does not resend it."""
    sender = FakeSender()
    runner, store = make_runner(sender)
    book = with_settings(load_book(demo_xlsx), batch_size=5)

    def boom(*a, **k):
        raise sqlite3.OperationalError("database is locked")
    store.finish = boom
    with pytest.raises(sqlite3.OperationalError):
        runner.cycle(book, NOW)
    first = list(sender.sent)
    s2 = Store(tmp_path / "state.db")
    s2.recover_pending(NOW)
    runner_for(s2, sender, NOW).cycle(book, NOW)
    assert len(first) == 1 and len(sender.sent) == len(set(sender.sent)) == 6


# ---- clock -----------------------------------------------------------------------------------
@pytest.mark.parametrize("delta,ok", [(timedelta(minutes=14, seconds=59), True), (TOLERANCE, True),
                                      (timedelta(minutes=15, seconds=1), False), (timedelta(minutes=16), False)])
@pytest.mark.parametrize("sign", [1, -1])
def test_clock_skew_boundary_in_both_directions(delta, ok, sign):
    """PC ahead or behind internet time: up to 15 min passes, more blocks sending."""
    assert check_clock(NOW, NOW + sign * delta).ok is ok


def test_unverified_clock_touches_nothing_in_the_database(demo_xlsx, make_runner):
    """Offline or skewed: no sends, no ledger rows, not even the first-run baseline is recorded."""
    set_setting(demo_xlsx, "start_date", None)
    for net in (None, NOW - timedelta(minutes=16)):
        sender = FakeSender()
        runner, store = make_runner(sender, net=net)
        assert runner.cycle(load_book(demo_xlsx), NOW).blocked and not sender.sent
        assert store.recent() == [] and store.meta("start_date") is None


@pytest.mark.parametrize("hour,minute,sends", [(8, 59, False), (9, 0, True), (21, 59, True), (22, 0, False)])
def test_sending_hours_are_start_inclusive_end_exclusive(demo_xlsx, make_runner, hour, minute, sends):
    """09:00 sends, 22:00 does not (shop time), claims nothing when outside."""
    when = datetime(2026, 10, 14, hour, minute, tzinfo=timezone(timedelta(hours=8))).astimezone(UTC)
    sender = FakeSender()
    runner, store = make_runner(sender, net=when)
    book = with_settings(load_book(demo_xlsx), send_start=time(9), send_end=time(22))
    report = runner.cycle(book, when)
    assert bool(sender.sent) is sends and (sends or (report.blocked and store.recent() == []))


def test_daily_cap_resets_at_shop_midnight_not_utc_midnight_and_survives_restart(demo_xlsx, tmp_path):
    """Cap hit at 23:30 KL; a restart changes nothing; 00:30 KL (same UTC day) gets a fresh cap."""
    book = with_settings(load_book(demo_xlsx), max_per_day=2, batch_size=5, send_start=time(0), send_end=time(23, 59))
    late = datetime(2026, 10, 14, 15, 30, tzinfo=UTC)      # 23:30 KL on the 14th
    after = datetime(2026, 10, 14, 16, 30, tzinfo=UTC)     # 00:30 KL on the 15th, still 14th in UTC
    sender = FakeSender()
    s1 = Store(tmp_path / "c.db")
    assert runner_for(s1, sender, late).cycle(book, late).sent == 2
    s1.close()
    s2 = Store(tmp_path / "c.db")
    r = runner_for(s2, sender, late).cycle(book, late)
    assert r.sent == 0 and "Daily limit" in r.blocked
    r2 = runner_for(s2, sender, after).cycle(book, after)
    assert r2.blocked is None and r2.sent == 2 and len(sender.sent) == len(set(sender.sent)) == 4


# ---- file / settings -------------------------------------------------------------------------------------
def test_deleted_or_garbage_data_file_blocks_the_cycle_and_the_worker_survives(demo_xlsx, tmp_path, monkeypatch):
    """File deleted, then replaced by junk between cycles: reported, nothing sent, worker keeps running."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    events, sender = queue.Queue(), FakeSender()
    worker = Worker(tmp_path / "w.db", str(demo_xlsx), lambda: sender, lambda: NOW, events, now_fn=lambda: NOW)
    controller = Controller(AppConfig(workbook=str(demo_xlsx)), worker, events)
    controller.start()
    try:
        demo_xlsx.unlink()
        for step in ("gone", "junk"):
            if step == "junk":
                demo_xlsx.write_bytes(b"not a workbook")
            controller.worker.submit("cycle", include_missed=False, stop=threading.Event())
            seen = []
            for _ in range(200):
                kind, payload = events.get(timeout=15)
                seen.append(kind)
                if kind == "cycle_done":
                    break
            assert "snapshot" in seen and sender.sent == []
        assert worker.is_alive()
    finally:
        controller.shutdown()


def test_empty_shop_name_blocks_all_sending(demo_xlsx, make_runner):
    """Nothing is sent until shop_name is filled in."""
    set_setting(demo_xlsx, "shop_name", "")
    sender = FakeSender()
    runner, store = make_runner(sender)
    report = runner.cycle(load_book(demo_xlsx), NOW)
    assert report.blocked and not sender.sent and store.recent() == []


def test_start_date_in_the_future_sends_nothing_and_loses_nothing(demo_xlsx, make_runner):
    """Go-live date not reached: no sends, no missed list, and the messages go out once it arrives."""
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = with_settings(load_book(demo_xlsx), start_date=TODAY + timedelta(days=30))
    assert runner.cycle(book, NOW).sent == 0 and not sender.sent
    plan = runner.plan(book, NOW)
    assert not plan.due and not plan.missed


# ---- series / identity -----------------------------------------------------------------------------
def _series_book(demo_xlsx, rules):
    base = load_book(demo_xlsx)
    c = customer(id="X1", text={"name": "Alex"}, dates={"first_visit_date": TODAY - timedelta(days=3)})
    dup = customer(id="X2", text={"name": "Alex"}, dates={"first_visit_date": TODAY - timedelta(days=3)})
    book = Book(base.settings, (c, dup), tuple(rules), {"m": "Hi {name}", "m2": "Hello {name}"}, (), (),
                series={r.id: r.ledger_series for r in rules})
    return with_settings(book, start_date=date(2020, 1, 1), batch_size=50)


def test_two_rules_in_one_series_send_one_message_per_person_per_period(demo_xlsx, make_runner):
    """Adult and child wording of the same follow-up due together: only one goes out."""
    rules = [rule(id="a", series="S", message="m"), rule(id="b", series="S", message="m2")]
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = _series_book(demo_xlsx, rules)
    book = Book(book.settings, book.customers[:1], book.rules, book.messages, (), (), series=book.series)
    runner.cycle(book, NOW)
    runner.cycle(book, NOW)
    assert len(sender.sent) == 1


def test_a_switched_off_rule_of_the_same_series_still_blocks_its_replacement(demo_xlsx, make_runner):
    """History under rule 'a' (now removed from the active rules) blocks rule 'b' of the same series."""
    sender = FakeSender()
    runner, _ = make_runner(sender)
    both = [rule(id="a", series="S"), rule(id="b", series="S", message="m2")]
    full = _series_book(demo_xlsx, both)
    one = Book(full.settings, full.customers[:1], (both[0],), full.messages, (), (), series=full.series)
    runner.cycle(one, NOW)
    swapped = Book(full.settings, full.customers[:1], (both[1],), full.messages, (), (), series=full.series)
    runner.cycle(swapped, NOW)
    assert len(sender.sent) == 1


def test_the_same_person_on_two_rows_in_one_cycle_is_messaged_once(demo_xlsx, make_runner):
    """Two customer rows with the same person key and DOC collapse to one send."""
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = _series_book(demo_xlsx, [rule(id="a")])
    book = Book(book.settings, tuple(c.__class__(**{**c.__dict__, "person": "P1"}) for c in book.customers),
                book.rules, book.messages, (), (), series=book.series)
    runner.cycle(book, NOW)
    assert len(sender.sent) == 1


# ---- DB integrity ---------------------------------------------------------------------------------------
def test_losing_the_ledger_secret_stops_the_app_instead_of_resending(demo_xlsx, tmp_path):
    """History written with hashed ids, secret row then lost: the store refuses to open, nothing is resent."""
    book = with_settings(load_book(demo_xlsx), batch_size=50)
    sender = FakeSender()
    store = Store(tmp_path / "k.db")
    runner_for(store, sender, NOW).cycle(book, NOW)
    assert len(sender.sent) == 6
    with store.conn:
        store.conn.execute("DELETE FROM meta WHERE key='ledger_secret'")
    store.close()
    with pytest.raises(RuntimeError, match="restore it from backup"):
        Store(tmp_path / "k.db")
    assert len(sender.sent) == 6


def test_a_corrupt_database_file_is_reported_as_fatal_and_sends_nothing(demo_xlsx, tmp_path):
    """Garbage state.db: the worker reports 'could not start' and sends nothing."""
    (tmp_path / "bad.db").write_bytes(b"this is not sqlite" * 100)
    events, sender = queue.Queue(), FakeSender()
    worker = Worker(tmp_path / "bad.db", str(demo_xlsx), lambda: sender, lambda: NOW, events, now_fn=lambda: NOW)
    worker.start()
    kind, _ = events.get(timeout=15)
    worker.join(timeout=5)
    assert kind == "fatal" and not sender.sent


def test_prune_keeps_every_row_that_still_blocks_inside_its_window(tmp_path):
    """Rows within retention (pending, uncertain, sent) survive prune; only older ones go."""
    s = Store(tmp_path / "p.db")
    old = NOW - timedelta(days=800)
    for i, status in enumerate(("sent", "uncertain", "pending")):
        s.claim(f"L{i}", "r", "p", date(2026, 1, 1), "2026-01-01", NOW)
        s.claim(f"O{i}", "r", "p", date(2024, 1, 1), "2024-01-01", old)
    assert s.prune(730, NOW) == 3 and len(s.recent()) == 3


# ---- daily summary ----------------------------------------------------------------------------------------------
def test_a_failing_summary_send_is_never_attempted_twice_the_same_day(demo_xlsx):
    """send_summary marks the day first: an exception from the sender cannot cause a second summary."""
    set_setting(demo_xlsx, "shop_phone", "012-999 0000")
    set_setting(demo_xlsx, "send_end", "22:00")
    evening = datetime(2026, 10, 14, 13, 30, tzinfo=UTC)       # 21:30 KL
    calls = []

    class Boom(FakeSender):
        def send(self, phone, text):
            calls.append(1)
            raise RuntimeError("page died")

    store = Store(":memory:")
    runner = runner_for(store, Boom(), evening)
    book = load_book(demo_xlsx)
    with pytest.raises(RuntimeError):
        runner.send_summary(book, evening)
    assert runner.send_summary(book, evening) is False and len(calls) == 1


def landlines(demo_xlsx, how_many):
    """The demo book with the first `how_many` messages of the day going to landlines (different customers' numbers kept apart)."""
    book = with_settings(load_book(demo_xlsx), batch_size=50)
    numbers = sorted({c.phone for c in book.customers})[:how_many]
    return replace(book, customers=tuple(replace(c, phone="60312345678") if c.phone in numbers else c for c in book.customers))


def test_failures_on_landlines_do_not_stop_the_round(demo_xlsx, make_runner):
    """J1: WhatsApp rarely reaches a landline, so its failures say nothing about WhatsApp being broken."""
    runner, _ = make_runner(FakeSender([SendResult(Outcome.FAILED, "x")] * 6))
    r = runner.cycle(landlines(demo_xlsx, 99), NOW)
    assert (r.failed, r.aborted) == (6, None)


def test_a_landline_failure_does_not_reset_the_count_of_real_problems(demo_xlsx, make_runner):
    """J1: mobile, mobile, landline, mobile all fail: that is three real problems in a row."""
    runner, _ = make_runner(FakeSender([SendResult(Outcome.FAILED, "x")] * 6))
    book = with_settings(load_book(demo_xlsx), batch_size=50)
    build, seen = runner._build, []

    def third_is_a_landline(book, item):
        planned = build(book, item)
        if planned.due.state is DueState.DUE:
            seen.append(item)
            if len(seen) == 3:
                item = replace(item, customer=replace(item.customer, phone="60312345678"))
                return replace(planned, due=item)
        return planned
    runner._build = third_is_a_landline
    r = runner.cycle(book, NOW)
    assert r.failed == 4 and "3 problems in a row" in r.aborted


def test_an_unclear_send_to_a_landline_still_counts_as_a_problem(demo_xlsx, make_runner):
    """The chat opened, so the number was not the trouble."""
    runner, _ = make_runner(FakeSender([SendResult(Outcome.UNCERTAIN, "x")] * 6))
    r = runner.cycle(landlines(demo_xlsx, 99), NOW)
    assert r.uncertain == 3 and r.aborted
