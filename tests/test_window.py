"""The window and Windows itself: stay awake while ON, close at once when the PC shuts down, and the setup steps."""
import queue
import sys
import threading
import time
import tkinter as tk

import pytest

from followup_desk import gui
from followup_desk.config import AppConfig
from followup_desk.controller import Controller, Snapshot
from followup_desk.workbook import load_book, settings_file_for
from tests.conftest import NOW, TODAY, set_setting
from tests.test_settings_file import shop


class FakeWorker:
    def __init__(self):
        self.commands, self.waited = [], None

    def submit(self, name, **kwargs):
        self.commands.append(name)

    def join(self, timeout):
        self.waited = timeout


@pytest.fixture
def window(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    for attempt in range(5):                   # Tcl now and then fails to start a second time in one process
        try:
            root = tk.Tk()
            break
        except tk.TclError as exc:
            time.sleep(0.2)
            if attempt == 4:
                pytest.skip(f"no display: {exc}")
    root.withdraw()
    awake = []
    monkeypatch.setattr(gui, "keep_awake", awake.append)
    controller = Controller(AppConfig(workbook=str(shop(tmp_path))), FakeWorker(), queue.Queue())
    app = gui.App(root, controller)
    yield app, awake
    try:
        root.destroy()
    except tk.TclError:
        pass                                   # the test closed it


def test_the_pc_is_kept_awake_only_while_the_app_is_on(window):
    app, awake = window
    app.render()
    assert awake == []
    app.on_toggle()
    app.render()
    assert awake == [True]
    app.on_toggle()
    assert awake == [True, False]


@pytest.mark.skipif(not sys.platform.startswith("win"), reason="Windows only")
def test_windows_accepts_the_request_and_lets_go_of_it():
    import ctypes
    state = lambda: ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(0x80000000)) & 0xFFFFFFFF  # noqa: E731
    gui.keep_awake(True)
    assert state() == 0x80000001               # returns the state before this call
    gui.keep_awake(True)
    gui.keep_awake(False)
    assert state() == 0x80000000


@pytest.mark.skipif(not sys.platform.startswith("win"), reason="Windows only")
def test_a_windows_shutdown_closes_the_app_at_once_without_a_question(window, monkeypatch):
    """What Windows sends at Shut down, Restart and Sign out; the app is still ON the next time it starts."""
    import ctypes
    app, _ = window
    app.on_toggle()
    monkeypatch.setattr(gui.messagebox, "askyesno", lambda *a, **k: pytest.fail("asked a question"))
    app.root.deiconify()
    app.root.update()                          # Windows only knows the window once it has been drawn
    handle, reply = ctypes.c_void_p(int(app.root.wm_frame(), 16)), ctypes.c_size_t()
    ask = lambda: ctypes.windll.user32.SendMessageTimeoutW(handle, 0x0011, None, None, 0, 5000, ctypes.byref(reply))  # noqa: E731
    threading.Timer(0.3, ask).start()          # WM_QUERYENDSESSION, from outside the window's own thread as Windows does
    app.root.after(4000, app.root.quit)
    app.root.mainloop()
    worker = app.c.worker
    assert worker.commands[-1] == "quit" and worker.waited < 5                    # Windows waits about 5 seconds
    assert AppConfig.load().enabled
    with pytest.raises(tk.TclError):
        app.root.winfo_exists()


def test_getting_started_asks_for_the_owners_number(window):
    app, _ = window
    path = app.c.cfg.workbook
    for number, mark in (("", "\u2717"), ("012-999 0000", "\u2713")):
        set_setting(settings_file_for(path), "shop_phone", number)
        app.c.snapshot = Snapshot("refresh", NOW, load_book(path, TODAY))
        app.render()
        assert f"{mark} Owner's number" in app.setup_text.cget("text")
