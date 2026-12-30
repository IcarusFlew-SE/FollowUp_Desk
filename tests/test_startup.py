import socket

from followup_desk import __main__ as app


def test_a_second_demo_says_it_is_already_running(tmp_path, monkeypatch):
    """Opening the demo twice used to clear the running demo's files, then say 'could not start, restart the PC'."""
    from tkinter import messagebox
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    shown = []
    monkeypatch.setattr("tkinter.Tk", lambda: type("Root", (), {"withdraw": lambda self: None})())
    monkeypatch.setattr(messagebox, "showinfo", lambda title, text: shown.append(text))
    with socket.socket() as first:
        first.bind(("127.0.0.1", 0))
        monkeypatch.setattr(app, "LOCK_PORT", first.getsockname()[1])
        running = tmp_path / "FollowUpDesk" / "demo" / "state.db"
        running.parent.mkdir(parents=True)
        running.write_text("in use")
        assert app.run(demo=True) == 0
    assert "already running" in shown[0] and running.read_text() == "in use"
