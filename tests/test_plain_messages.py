"""What the shop sees (window messages, app.log) is plain English; program details go to technical.log only."""
import logging
import queue

from followup_desk.config import AppConfig, setup_logging
from followup_desk.controller import Controller, Worker
from followup_desk.runner import Runner
from followup_desk.sender import FakeSender, Outcome, SendResult, WhatsAppWebSender
from followup_desk.workbook import load_book
from tests.conftest import NOW
from tests.test_controller import settle


def _fresh_logging(tmp_path):
    root = logging.getLogger("followup")
    old = root.handlers[:]
    root.handlers.clear()
    setup_logging(tmp_path)
    return root, old


def _restore(root, old):
    for h in root.handlers:
        h.close()
    root.handlers[:] = old


def test_app_log_is_plain_and_technical_log_keeps_the_details(tmp_path):
    root, old = _fresh_logging(tmp_path)
    try:
        root.info("Sent: '1st follow-up' to customer 12 (6012****789).")
        try:
            raise KeyError("internal_detail")
        except KeyError:
            root.exception("Something went wrong while checking for messages to send.")
    finally:
        _restore(root, old)
    plain = (tmp_path / "logs" / "app.log").read_text(encoding="utf-8")
    technical = (tmp_path / "logs" / "technical.log").read_text(encoding="utf-8")
    assert "Sent: '1st follow-up' to customer 12" in plain
    assert "Traceback" not in plain and "internal_detail" not in plain and "INFO" not in plain
    assert "technical details for support: technical.log" in plain
    assert "Traceback" in technical and "internal_detail" in technical
    assert "Sent:" not in technical                        # only problems go to the technical file


def test_technical_log_hides_numbers_and_message_text(tmp_path):
    root, old = _fresh_logging(tmp_path)
    try:
        try:
            try:
                raise ValueError("bad cell '012-345 6789', IC 901014-14-5678")
            except ValueError as first:
                raise RuntimeError('navigated to "https://web.whatsapp.com/send?phone=60123456789&text=Hi%20Alice"') from first
        except RuntimeError:
            root.exception("Something unexpected happened while sending a message")
    finally:
        _restore(root, old)
    technical = (tmp_path / "logs" / "technical.log").read_text(encoding="utf-8")
    assert "RuntimeError" in technical and "https://web.whatsapp.com/send?" in technical      # still useful for support
    error_lines = [line for line in technical.splitlines() if line.startswith(("ValueError", "RuntimeError"))]
    assert len(error_lines) == 2
    assert not any(secret in line for line in error_lines
                   for secret in ("Alice", "60123456789", "345 6789", "901014", "5678"))


def test_each_send_is_logged_as_a_sentence(demo_xlsx, make_runner, tmp_path):
    root, old = _fresh_logging(tmp_path)
    try:
        runner, _ = make_runner(FakeSender([SendResult(Outcome.SENT), SendResult(Outcome.FAILED, "The chat did not open")]))
        runner.cycle(load_book(demo_xlsx), NOW)
    finally:
        _restore(root, old)
    lines = (tmp_path / "logs" / "app.log").read_text(encoding="utf-8").splitlines()
    assert any("Sent: '" in line and "to customer" in line for line in lines)
    assert any("NOT sent: '" in line and "The chat did not open" in line for line in lines)
    assert not any("customer=" in line or "rule=" in line for line in lines)


def test_a_failed_command_shows_a_plain_message_not_the_program_error(demo_xlsx, tmp_path):
    events = queue.Queue()
    worker = Worker(tmp_path / "s.db", str(demo_xlsx), FakeSender, lambda: NOW, events, now_fn=lambda: NOW)
    controller = Controller(AppConfig(workbook=str(demo_xlsx)), worker, events)
    controller.start()
    try:
        worker._do_refresh = lambda: (_ for _ in ()).throw(KeyError("internal_detail"))
        controller.refresh()
        settle(controller, lambda: any("Something went wrong" in n for n in controller.notices))
        notice = next(n for n in controller.notices if "Something went wrong" in n)
        assert "while reading your files" in notice and "internal_detail" not in notice and "KeyError" not in notice
    finally:
        controller.shutdown()


def test_waiting_reason_is_logged_once_not_every_check(demo_xlsx, tmp_path):
    root, old = _fresh_logging(tmp_path)
    events = queue.Queue()
    worker = Worker(tmp_path / "s.db", str(demo_xlsx), lambda: FakeSender(not_ready="WhatsApp is not connected."),
                    lambda: NOW, events, now_fn=lambda: NOW)
    try:
        from followup_desk.store import Store
        worker.store = Store(tmp_path / "s.db")
        worker.sender = FakeSender(not_ready="WhatsApp is not connected.")
        worker.runner = Runner(worker.store, worker.sender, lambda: NOW)
        for _ in range(3):
            worker._do_cycle(include_missed=False, stop=None)
    finally:
        _restore(root, old)
    plain = (tmp_path / "logs" / "app.log").read_text(encoding="utf-8")
    assert plain.count("Waiting: WhatsApp is not connected.") == 1


def test_closing_the_whatsapp_window_during_connect_is_not_an_error(tmp_path, monkeypatch):
    """Seen on a real PC: the window was closed before the QR scan and a raw TargetClosedError reached the log."""
    sender = WhatsAppWebSender(tmp_path / "profile")

    class ClosedPage:
        def goto(self, *a, **k):
            raise RuntimeError("Target page, context or browser has been closed")

    monkeypatch.setattr(sender, "_page", lambda: ClosedPage())
    assert sender.connect(timeout_s=1) is False
