import queue
import time

import pytest

from followup_desk.config import AppConfig
from followup_desk.controller import Controller, Worker
from followup_desk.sender import FakeSender
from tests.conftest import NOW


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def app(demo_xlsx, tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    events, clock, senders = queue.Queue(), Clock(), []

    def factory():
        senders.append(FakeSender())
        return senders[-1]

    worker = Worker(tmp_path / "state.db", str(demo_xlsx), factory, lambda: NOW, events, now_fn=lambda: NOW)
    cfg = AppConfig(workbook=str(demo_xlsx))
    controller = Controller(cfg, worker, events, clock=clock)
    controller.start()
    yield controller, clock, senders
    controller.shutdown()


def settle(controller, condition, timeout=15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        controller.tick()
        if condition():
            return
        time.sleep(0.02)
    raise AssertionError("timed out waiting for the app")


def idle(controller):
    return controller.snapshot is not None and not controller.busy


def test_starts_off_and_shows_what_is_coming_without_sending_anything(app):
    controller, _, senders = app
    settle(controller, lambda: controller.snapshot is not None)
    assert controller.status() == ("off", "OFF. Nothing will be sent.")
    assert len(controller.snapshot.plan.due) == 6 and not senders[0].sent


def test_turning_on_sends_a_batch_and_reports_it(app):
    controller, _, senders = app
    settle(controller, lambda: controller.snapshot is not None)
    assert controller.toggle() is True
    settle(controller, lambda: controller.snapshot.kind == "cycle" and idle(controller))
    assert len(senders[0].sent) == 5 and controller.snapshot.report.sent == 5
    assert controller.snapshot.claimed_today == 5
    assert controller.status()[0] == "ok"


def test_next_cycle_waits_for_the_interval_then_finishes_the_job_once(app):
    controller, clock, senders = app
    settle(controller, lambda: controller.snapshot is not None)
    controller.toggle()
    settle(controller, lambda: controller.snapshot.kind == "cycle" and idle(controller))
    clock.t += 60                                            # one minute: interval is 5
    controller.tick()
    assert not controller.busy and len(senders[0].sent) == 5
    clock.t += 300
    settle(controller, lambda: len(senders[0].sent) == 6 and idle(controller))
    clock.t += 600
    controller.tick()
    settle(controller, lambda: idle(controller))
    assert len(senders[0].sent) == 6                         # never more than once


def test_turning_off_stops_further_cycles_and_is_remembered(app):
    controller, clock, senders = app
    settle(controller, lambda: controller.snapshot is not None)
    controller.toggle()
    settle(controller, lambda: controller.snapshot.kind == "cycle" and idle(controller))
    controller.toggle()
    clock.t += 10_000
    controller.tick()
    assert not controller.busy and controller.cfg.enabled is False
    assert controller.status()[0] == "off" and len(senders[0].sent) == 5


def test_send_missed_is_an_explicit_action(app):
    controller, _, senders = app
    settle(controller, lambda: controller.snapshot is not None)
    assert controller.send_missed() is True                  # allowed even while OFF: the client asked
    settle(controller, lambda: controller.snapshot.kind == "cycle" and idle(controller))
    assert len(senders[0].sent) == 5 and not controller.enabled   # first batch; app stays OFF


def test_a_broken_data_file_is_reported_and_the_app_recovers_when_it_is_fixed(app, demo_xlsx):
    controller, _, _ = app
    settle(controller, lambda: controller.snapshot is not None)
    good = demo_xlsx.read_bytes()
    demo_xlsx.write_bytes(b"corrupt")
    controller.refresh()
    settle(controller, lambda: controller.snapshot.error is not None)
    assert controller.status()[0] == "error"
    demo_xlsx.write_bytes(good)
    controller.refresh()
    settle(controller, lambda: controller.snapshot.error is None)
    assert controller.status()[0] == "off"


def test_blocked_cycle_is_shown_as_waiting_not_as_an_error(app):
    controller, _, senders = app
    settle(controller, lambda: controller.snapshot is not None)
    senders[0].not_ready = "WhatsApp is not connected."
    controller.toggle()
    settle(controller, lambda: controller.snapshot.kind == "cycle" and idle(controller))
    level, text = controller.status()
    assert level == "wait" and "WhatsApp is not connected." in text and not senders[0].sent


def test_resolving_an_uncertain_message_goes_through_the_worker(app):
    controller, _, senders = app
    from followup_desk.sender import Outcome, SendResult
    settle(controller, lambda: controller.snapshot is not None)
    senders[0]._results = [SendResult(Outcome.UNCERTAIN, "?")]
    controller.toggle()
    settle(controller, lambda: controller.snapshot.kind == "cycle" and idle(controller))
    row = next(r for r in controller.snapshot.recent if r["status"] == "uncertain")
    controller.resolve(row["id"], True)
    settle(controller, lambda: next(r for r in controller.snapshot.recent if r["id"] == row["id"])["status"] == "sent")


def test_worker_start_failure_is_surfaced_not_swallowed(demo_xlsx, tmp_path):
    events = queue.Queue()

    def boom():
        raise RuntimeError("no browser")

    worker = Worker(tmp_path / "s.db", str(demo_xlsx), boom, lambda: NOW, events, now_fn=lambda: NOW)
    controller = Controller(AppConfig(workbook=str(demo_xlsx)), worker, events)
    controller.start()
    settle(controller, lambda: controller.fatal is not None)
    level, text = controller.status()
    assert level == "error" and "could not start" in text
    assert "no browser" not in text and "RuntimeError" not in text      # plain words, not program internals


def test_turning_on_opens_whatsapp_by_itself_and_reports_a_problem(app):
    controller, _, senders = app
    settle(controller, lambda: controller.snapshot is not None)
    calls = []
    senders[0].ready = lambda: calls.append(1) or "WhatsApp is not connected."
    controller.toggle()
    settle(controller, lambda: any("not connected" in n for n in controller.notices))
    assert calls                                             # ready() ran with no 'Connect WhatsApp' click


def test_app_restored_as_on_warms_up_whatsapp_at_start(demo_xlsx, tmp_path):
    events, ready_calls = queue.Queue(), []

    class Sender(FakeSender):
        def ready(self):
            ready_calls.append(1)

    worker = Worker(tmp_path / "s.db", str(demo_xlsx), Sender, lambda: NOW, events, now_fn=lambda: NOW)
    controller = Controller(AppConfig(workbook=str(demo_xlsx), enabled=True), worker, events, clock=Clock())
    controller.start()
    try:
        settle(controller, lambda: controller.snapshot is not None and ready_calls)
    finally:
        controller.shutdown()


def test_worker_saves_a_copy_of_the_send_history_at_start(app, tmp_path):
    controller, _, _ = app
    settle(controller, lambda: controller.snapshot is not None)
    assert [p.name for p in (tmp_path / "backup").glob("state-*.db")] == ["state-2026-10-14.db"]


def test_a_check_that_never_finishes_is_reported_as_stuck_then_clears(app):
    import threading
    controller, clock, senders = app
    settle(controller, lambda: controller.snapshot is not None)
    release = threading.Event()
    original = senders[0].send
    senders[0].send = lambda phone, text: release.wait(10) and original(phone, text)
    controller.toggle()
    settle(controller, lambda: controller.busy)
    clock.t += 60
    controller.tick()
    assert not controller.stuck and controller.status()[0] == "ok"
    clock.t += 20 * 60                       # batch 5 x (0 s gap + 120 s) + 600 s = 20 minutes
    controller.tick()
    level, text = controller.status()
    assert controller.stuck and level == "error" and "Close FollowUp Desk" in text
    release.set()
    settle(controller, lambda: idle(controller))
    assert not controller.stuck and controller.status()[0] == "ok"


def test_the_app_gives_the_round_a_running_clock(app):
    """R29b: without it the round would keep its start time and send past closing."""
    controller, _, _ = app
    settle(controller, lambda: controller.snapshot is not None)
    assert controller.worker.runner.now_fn is controller.worker.now_fn


def test_three_problems_in_a_row_pause_sending_until_turned_off_and_on(app):
    """A changed WhatsApp page must not use up every customer's three attempts while nobody is looking."""
    controller, clock, senders = app
    from followup_desk.sender import Outcome, SendResult
    settle(controller, lambda: controller.snapshot is not None)
    senders[0]._results = [SendResult(Outcome.FAILED, "The chat did not open")] * 3
    controller.toggle()
    settle(controller, lambda: controller.snapshot.kind == "cycle" and idle(controller))
    clock.t += 10_000
    controller.refresh()                                     # F5 must not hide the pause either
    settle(controller, lambda: controller.snapshot.kind == "refresh")
    assert not controller.busy and not senders[0].sent
    level, text = controller.status()
    assert level == "error" and "3 problems in a row" in text and "OFF and ON" in text
    controller.toggle()
    controller.toggle()
    settle(controller, lambda: len(senders[0].sent) == 5 and idle(controller))
    assert controller.status()[0] == "ok"


def test_a_late_approval_click_does_not_approve_a_file_chosen_afterwards(app):
    controller, _, _ = app
    settle(controller, lambda: controller.snapshot is not None)
    worker, approved = controller.worker, []
    worker.runner.approve = lambda *_: approved.append(1)
    for file, count in (("C:/another/file.xlsx", 0), (worker.workbook_path, 1)):
        controller.snapshot = None
        worker.submit("approve", file=file)
        settle(controller, lambda: controller.snapshot is not None)
        assert len(approved) == count
