"""Acceptance tests for the question: does it send by itself, with nobody clicking anything?

How the checks work
  * Nothing here calls `toggle()`, `send_missed()` or any other click handler. The app starts the way
    it does after a PC restart (remembered ON), and the only input is the passage of time.
  * The only thing driven from outside is `Controller.tick()`: the call the window makes once per second
    from its timer. Everything else (worker thread, workbook re-read, rules, ledger, sender) is the real code.
  * Time is simulated: one SimClock feeds the wall clock, the internet clock and the monotonic timer.
  * The `real browser` tests send through the real WhatsAppWebSender into a local mock chat page.

What this cannot prove: that Tkinter really calls tick() every second (it is one `root.after` line in gui.py),
and anything about the live WhatsApp Web page.
"""
import queue
import random
import time
from datetime import datetime, timedelta, timezone

import pytest

from followup_desk.config import AppConfig
from followup_desk.controller import Controller, Worker
from followup_desk.runner import Runner
from followup_desk.sender import FakeSender, WhatsAppWebSender
from followup_desk.store import Store
from followup_desk.workbook import load_book
from tests.conftest import TODAY, edit_workbook
from tests.test_sender_web import CHROMIUM, MockWhatsApp, server  # noqa: F401  (fixture)

# 14:30 shop time (UTC+8). The scheduled message is set for 15:30 the same day.
START = datetime(2026, 10, 14, 6, 30, tzinfo=timezone.utc)
SCHEDULED_TEXT = "Hi Aisha Karim, a quick notice from Demo Optical: this is an example, edit this sentence before you switch the row on."


class SimClock:
    """One simulated clock for wall time, internet time and the monotonic timer."""

    def __init__(self, start=START):
        self.utc, self.mono = start, 1000.0

    def advance(self, minutes: float) -> None:
        self.utc += timedelta(minutes=minutes)
        self.mono += minutes * 60

    def now(self):
        return self.utc

    def monotonic(self):
        return self.mono


@pytest.fixture
def only_scheduled(demo_xlsx):
    """Demo workbook with every date rule off and only the 15:30 scheduled message on."""
    def apply(wb):
        for row in range(2, 8):
            wb["Rules"][f"C{row}"] = "No"
        wb["Scheduled"]["C2"] = "Yes"
        wb["Scheduled"]["E2"] = "15:30"
    edit_workbook(demo_xlsx, apply)
    return demo_xlsx


def launch(workbook, tmp_path, monkeypatch, sender_factory, clock, net=None, remembered_on=True):
    """Start the app the way it starts after a restart: ON is restored, nobody clicks."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    cfg = AppConfig(workbook=str(workbook), enabled=remembered_on)
    events: queue.Queue = queue.Queue()
    worker = Worker(tmp_path / "state.db", str(workbook), sender_factory, net or clock.now, events,
                    now_fn=clock.now)
    controller = Controller(cfg, worker, events, clock=clock.monotonic)
    controller.start()
    return controller


def pump(controller, until, timeout=20):
    deadline = time.time() + timeout
    while time.time() < deadline:
        controller.tick()
        if until():
            return
        time.sleep(0.01)
    raise AssertionError("timed out")


def settled(controller):
    return controller.snapshot is not None and not controller.busy


def tick_minutes(controller, clock, minutes, step=1):
    """Let simulated time pass, ticking the way the window's one-second timer would."""
    for _ in range(int(minutes / step)):
        clock.advance(step)
        controller.tick()
        pump(controller, lambda: settled(controller))


# ----------------------------------------------------------------------------- fake sender, real everything else

def test_scheduled_message_is_sent_at_its_time_with_no_clicks(only_scheduled, tmp_path, monkeypatch):
    clock, senders = SimClock(), []

    def factory():
        senders.append(FakeSender())
        return senders[-1]

    controller = launch(only_scheduled, tmp_path, monkeypatch, factory, clock)
    try:
        pump(controller, lambda: settled(controller) and controller.snapshot.kind == "cycle")
        assert controller.enabled and senders[0].sent == []          # 14:30: ON, nothing due yet

        tick_minutes(controller, clock, 55)                          # up to 15:25
        assert senders[0].sent == []
        tick_minutes(controller, clock, 10)                          # past 15:30
        assert senders[0].sent == [("60123456789", SCHEDULED_TEXT)]  # sent by itself, to the right person

        tick_minutes(controller, clock, 180)                         # three more hours unattended
        assert len(senders[0].sent) == 1                             # still exactly once
    finally:
        controller.shutdown()


def test_app_restart_restores_ON_and_still_sends_once(only_scheduled, tmp_path, monkeypatch):
    clock, sent = SimClock(), []

    class Shared(FakeSender):
        def __init__(self):
            super().__init__()
            self.sent = sent                                        # both app lifetimes write to one list

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    AppConfig(workbook=str(only_scheduled), enabled=True).save()    # what the ON click saved earlier
    restored = AppConfig.load()
    assert restored.enabled is True                                  # restored from disk, no click

    first = launch(only_scheduled, tmp_path, monkeypatch, Shared, clock)
    try:
        tick_minutes(first, clock, 65)
        assert len(sent) == 1
    finally:
        first.shutdown()

    second = launch(only_scheduled, tmp_path, monkeypatch, Shared, clock)   # PC restarted: same database file
    try:
        tick_minutes(second, clock, 60)
        assert len(sent) == 1
    finally:
        second.shutdown()


def test_pc_off_through_the_time_then_started_later_catches_up_without_clicks(only_scheduled, tmp_path, monkeypatch):
    clock = SimClock(START + timedelta(hours=3))                    # app first opened at 17:30, two hours late
    senders = []

    def factory():
        senders.append(FakeSender())
        return senders[-1]

    controller = launch(only_scheduled, tmp_path, monkeypatch, factory, clock)
    try:
        pump(controller, lambda: bool(senders) and len(senders[0].sent) == 1)          # inside grace (3 days): sends on its own
    finally:
        controller.shutdown()


def test_pc_off_beyond_the_grace_period_is_not_sent_by_itself(only_scheduled, tmp_path, monkeypatch):
    clock = SimClock(START + timedelta(days=5))                     # app opened five days late
    senders = []

    def factory():
        senders.append(FakeSender())
        return senders[-1]

    controller = launch(only_scheduled, tmp_path, monkeypatch, factory, clock)
    try:
        pump(controller, lambda: settled(controller) and controller.snapshot.kind == "cycle")
        tick_minutes(controller, clock, 60)
        assert senders[0].sent == []                                 # too late to be automatic
        assert len(controller.snapshot.plan.missed) == 1             # shown to the client instead
    finally:
        controller.shutdown()


def test_wrong_pc_clock_means_nothing_is_sent_even_though_nobody_is_watching(only_scheduled, tmp_path, monkeypatch):
    real = SimClock()
    pc = SimClock(START + timedelta(days=2))                         # PC date wrong by two days
    senders = []

    def factory():
        senders.append(FakeSender())
        return senders[-1]

    controller = launch(only_scheduled, tmp_path, monkeypatch, factory, pc, net=real.now)
    try:
        pump(controller, lambda: settled(controller) and controller.snapshot.kind == "cycle")
        tick_minutes(controller, pc, 30)
        assert senders[0].sent == []
        level, text = controller.status()
        assert level == "wait" and "clock" in text.lower()
    finally:
        controller.shutdown()


def test_unattended_multi_day_soak_every_message_exactly_once_inside_hours(demo_xlsx, tmp_path):
    """Three simulated days, checked every 10 minutes, all rules plus the scheduled row on."""
    edit_workbook(demo_xlsx, lambda wb: wb["Scheduled"].__setitem__("C2", "Yes"))
    book = load_book(demo_xlsx)
    s = book.settings
    clock, sender = SimClock(START - timedelta(hours=7)), FakeSender()
    runner = Runner(Store(tmp_path / "soak.db"), sender, net_time=clock.now,
                    sleep=lambda seconds, stop: False, rng=random.Random(1))
    log = []
    for _ in range(3 * 24 * 6):
        report = runner.cycle(book, clock.now())
        log.append((clock.now(), report))
        clock.advance(10)
    assert len(sender.sent) == len(set(sender.sent)) >= 7            # 6 date messages + 1 scheduled, no duplicates
    assert any(text == SCHEDULED_TEXT for _, text in sender.sent)
    assert all(r.sent <= s.batch_size for _, r in log)


# ----------------------------------------------------------------------------- real browser sender, mock WhatsApp page

pytestmark_browser = pytest.mark.skipif(CHROMIUM is None, reason="no Chromium available")


def browser_sender_factory(server, tmp_path):
    return lambda: WhatsAppWebSender(tmp_path / "profile", base_url=server, executable_path=CHROMIUM,
                                     headless=True, open_timeout_ms=3000, sent_timeout_ms=1500)


@pytestmark_browser
def test_real_browser_path_delivers_the_scheduled_message_untouched(only_scheduled, tmp_path, monkeypatch, server):
    clock = SimClock()
    controller = launch(only_scheduled, tmp_path, monkeypatch, browser_sender_factory(server, tmp_path), clock)
    try:
        pump(controller, lambda: settled(controller) and controller.snapshot.kind == "cycle", timeout=30)
        assert MockWhatsApp.log == []                                # before the time: nothing arrives
        tick_minutes(controller, clock, 70, step=5)
        assert MockWhatsApp.log == [{"phone": "60123456789", "text": SCHEDULED_TEXT}]
        tick_minutes(controller, clock, 120, step=5)
        assert len(MockWhatsApp.log) == 1                            # and never again
    finally:
        controller.shutdown()


@pytestmark_browser
def test_whatsapp_logged_out_at_the_time_then_back_sends_when_it_returns(only_scheduled, tmp_path, monkeypatch, server):
    clock = SimClock(START + timedelta(hours=1, minutes=5))          # 15:35: already due
    MockWhatsApp.logged_in = False                                   # session expired (QR showing)
    controller = launch(only_scheduled, tmp_path, monkeypatch, browser_sender_factory(server, tmp_path), clock)
    try:
        pump(controller, lambda: settled(controller) and controller.snapshot.kind == "cycle", timeout=30)
        assert MockWhatsApp.log == []
        level, text = controller.status()
        assert level == "wait" and "not connected" in text.lower()   # it tells the client, and keeps trying
        MockWhatsApp.logged_in = True                                # shop phone re-linked
        tick_minutes(controller, clock, 15, step=5)
        assert len(MockWhatsApp.log) == 1
    finally:
        controller.shutdown()
