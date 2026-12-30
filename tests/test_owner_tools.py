"""Owner tools: first-day approval (N1), test message to the shop's own number (N2), daily summary (N4)."""
import queue
import random
from datetime import datetime, timedelta, timezone

from followup_desk.config import AppConfig
from followup_desk.controller import Controller, Worker
from followup_desk.runner import Runner
from followup_desk.sender import FakeSender, Outcome, SendResult
from followup_desk.store import Store
from followup_desk.workbook import load_book
from tests.conftest import NOW, TODAY, set_setting
from tests.test_controller import settle

EVENING = datetime(2026, 10, 14, 13, 30, tzinfo=timezone.utc)   # 21:30 in Kuala Lumpur: last hour before 22:00


def runner_at(store, sender, now, approval=False):
    return Runner(store, sender, net_time=lambda: now, sleep=lambda s, stop: False, rng=random.Random(0),
                  first_day_approval=approval)


def test_first_day_waits_for_approval_then_sends_and_never_asks_again(demo_xlsx, tmp_path):
    store, sender = Store(tmp_path / "s.db"), FakeSender()
    book = load_book(demo_xlsx, TODAY)
    runner = runner_at(store, sender, NOW, approval=True)
    report = runner.cycle(book, NOW)
    assert report.blocked.startswith("First day") and sender.sent == []
    assert runner.approval_needed(book, NOW)
    runner.approve(book, NOW)
    assert runner.cycle(book, NOW).sent > 0
    next_day = NOW + timedelta(days=1)
    assert not runner_at(store, sender, next_day, approval=True).approval_needed(book, next_day)


def test_first_day_approval_can_be_switched_off(demo_xlsx, tmp_path):
    set_setting(demo_xlsx, "approve_first_day", "No")
    sender = FakeSender()
    assert runner_at(Store(tmp_path / "s.db"), sender, NOW, approval=True).cycle(load_book(demo_xlsx, TODAY), NOW).sent > 0


def test_daily_summary_goes_once_in_the_last_hour_with_counts_only(demo_xlsx, tmp_path):
    set_setting(demo_xlsx, "shop_phone", "012-999 0000")
    set_setting(demo_xlsx, "send_end", "22:00")                                   # the demo sends all day
    store, sender = Store(tmp_path / "s.db"), FakeSender()
    book = load_book(demo_xlsx, TODAY)
    sent = runner_at(store, sender, NOW).cycle(book, NOW).sent
    assert not runner_at(store, sender, NOW).send_summary(book, NOW)            # 13:00: too early
    evening = runner_at(store, sender, EVENING)
    assert evening.send_summary(book, EVENING)
    assert not evening.send_summary(book, EVENING + timedelta(minutes=5))       # once a day
    phone, text = sender.sent[-1]
    assert phone == "60129990000" and f"{sent} sent" in text
    names = {c.name for c in book.customers}
    assert not any(name in text for name in names) and len(sender.sent) == sent + 1


def test_no_shop_phone_means_no_summary(demo_xlsx, tmp_path):
    store, sender = Store(tmp_path / "s.db"), FakeSender()
    assert not runner_at(store, sender, EVENING).send_summary(load_book(demo_xlsx, TODAY), EVENING)
    assert sender.sent == []


def test_no_shop_phone_still_keeps_the_summary_for_the_window(demo_xlsx, tmp_path):
    """E-desktop: without shop_phone nothing is sent, but the count-only text is kept for the Activity tab."""
    set_setting(demo_xlsx, "send_end", "22:00")
    store = Store(tmp_path / "s.db")
    runner_at(store, FakeSender(), EVENING).send_summary(load_book(demo_xlsx, TODAY), EVENING)
    assert store.meta("summary_text").startswith("FollowUp Desk, ")


def test_a_summary_that_definitely_failed_is_retried_once_only(demo_xlsx, tmp_path):
    """E1: FAILED (nothing went out) gets one more try at the next check; a second failure ends the day."""
    set_setting(demo_xlsx, "shop_phone", "012-999 0000")
    set_setting(demo_xlsx, "send_end", "22:00")
    book, store = load_book(demo_xlsx, TODAY), Store(tmp_path / "s.db")
    failed = SendResult(Outcome.FAILED, "no chat")
    sender = FakeSender([failed, failed, failed])
    runner = runner_at(store, sender, EVENING)
    for minutes in (0, 5, 10, 15):
        runner.send_summary(book, EVENING + timedelta(minutes=minutes))
    assert sender._results == [failed]                                           # exactly two attempts


def test_an_uncertain_summary_is_never_retried(demo_xlsx, tmp_path):
    """UNCERTAIN may have gone out: no second summary that day."""
    set_setting(demo_xlsx, "shop_phone", "012-999 0000")
    set_setting(demo_xlsx, "send_end", "22:00")
    book, store = load_book(demo_xlsx, TODAY), Store(tmp_path / "s.db")
    unsure = SendResult(Outcome.UNCERTAIN, "check")
    sender = FakeSender([unsure, unsure])
    runner = runner_at(store, sender, EVENING)
    runner.send_summary(book, EVENING)
    runner.send_summary(book, EVENING + timedelta(minutes=5))
    assert sender._results == [unsure]


def _controller(demo_xlsx, tmp_path, sender):
    events = queue.Queue()
    worker = Worker(tmp_path / "s.db", str(demo_xlsx), lambda: sender, lambda: NOW, events, now_fn=lambda: NOW)
    return Controller(AppConfig(workbook=str(demo_xlsx)), worker, events)


def test_send_me_a_test_goes_only_to_the_shop_and_is_not_in_the_history(demo_xlsx, tmp_path):
    set_setting(demo_xlsx, "shop_phone", "+60 12-999 0000")
    sender = FakeSender()
    controller = _controller(demo_xlsx, tmp_path, sender)
    controller.start()
    try:
        controller.test_send("Hello 😀")
        settle(controller, lambda: any("test message was sent" in n for n in controller.notices))
        assert sender.sent == [("60129990000", "TEST (sent only to the shop's own number):\n\nHello 😀")]
        controller.refresh()
        settle(controller, lambda: controller.snapshot is not None)
        assert controller.snapshot.recent == []                                 # not a customer message
    finally:
        controller.shutdown()


def test_send_me_a_test_without_a_shop_phone_says_what_to_do(demo_xlsx, tmp_path):
    sender = FakeSender()
    controller = _controller(demo_xlsx, tmp_path, sender)
    controller.start()
    try:
        controller.test_send("Hello")
        settle(controller, lambda: any("shop_phone" in n for n in controller.notices))
        assert sender.sent == []
    finally:
        controller.shutdown()


def test_banner_shows_the_last_check_time_in_shop_time(demo_xlsx):
    """E3: after a check the green banner says when it ran (shop time zone), so staff see it is alive."""
    from followup_desk.controller import Snapshot
    from followup_desk.runner import CycleReport
    controller = Controller(AppConfig(workbook=str(demo_xlsx), enabled=True), worker=None, events=queue.Queue())
    controller.snapshot = Snapshot("cycle", NOW, load_book(demo_xlsx, TODAY), report=CycleReport(NOW))
    level, text = controller.status()
    assert level == "ok" and "Last check 13:00." in text


def test_approving_a_test_file_does_not_approve_the_real_customer_file(demo_xlsx, tmp_path):
    """The setup guide sends one real test from a test file first: the shop's own file must still ask on its first day."""
    store, sender = Store(tmp_path / "s.db"), FakeSender()
    book = load_book(demo_xlsx, TODAY)
    runner = runner_at(store, sender, NOW, approval=True)
    runner.file = "C:/test/Test.xlsx"
    runner.approve(book, NOW)
    assert runner.cycle(book, NOW).sent > 0
    runner.file = "C:/shop/FOLLOW UP.xlsx"
    already = len(sender.sent)
    assert runner.cycle(book, NOW).blocked.startswith("First day") and len(sender.sent) == already
    runner.approve(book, NOW)
    assert not runner.approval_needed(book, NOW)
    assert "FOLLOW UP" not in store.meta("approved_file")                         # a keyed hash, not the path
