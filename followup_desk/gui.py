"""The window. Deliberately thin: it only draws what the Controller says and forwards clicks.

All decisions (when to send, what is due, what is safe) live in modules that are unit tested
without a screen. Written for Tkinter, which ships with the standard Python installer.
"""
from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
import time
import tkinter as tk
from collections import Counter
from datetime import date, datetime
from tkinter import filedialog, messagebox, ttk
from zoneinfo import ZoneInfo

from openpyxl import Workbook

from .config import data_dir
from .controller import Controller, Snapshot
from .domain import Kind, When, mask_phone
from .runner import shop_phone
from .template import build_settings_workbook, build_workbook
from .workbook import is_shop_log, settings_file_for

log = logging.getLogger("followup")
COLORS = {"ok": "#1e8e3e", "wait": "#b06000", "off": "#5f6368", "error": "#c5221f"}
MUTED = "#5f6368"
STRIPE = "#f4f6f8"
STATUS_TEXT = {"sent": "Sent", "failed": "Failed", "uncertain": "CHECK THE CHAT", "pending": "Sending..."}
FONT = "Segoe UI"
SETTINGS_SHEETS = ("messages", "rules", "scheduled", "settings", "advanced", "opt-out")    # problems fixed in the settings file
# Data check levels in plain words (the codes stay internal for sorting and counting)
LEVEL_TEXT = {"ERROR": "Must fix", "WARNING": "Please check", "INFO": "Notes", "SUMMARY": "Summary", "OK": "OK"}
STATUS_TAG = {"Failed": "failed", "CHECK THE CHAT": "check"}     # only lines that need a look stand out
DATE_FORMATS = ("%a %d %b %Y", "%d %b %Y %H:%M")    # how dates are shown; also how a date column is sorted
_SCALE = 1.0                                         # screen pixels per design pixel (set once the window exists)


def _px(n: float) -> int:
    """Sizes are designed at 100% display scaling; the window is DPI-aware, so scale them to the screen."""
    return int(n * _SCALE)


def _sort_key(value) -> tuple:
    text = str(value)
    for fmt in DATE_FORMATS:
        try:
            return (0, datetime.strptime(text, fmt), "")
        except ValueError:
            pass
    return (1, datetime.min, text.lower())


def _tree(parent: tk.Misc, columns: list[tuple[str, str, int]]) -> tuple[ttk.Frame, ttk.Treeview]:
    frame = ttk.Frame(parent)
    tree = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings", selectmode="browse")
    for key, title, width in columns:
        tree.heading(key, text=title)
        tree.column(key, width=_px(width), anchor="w", stretch=(key == columns[-1][0]))
    tree.tag_configure("odd", background=STRIPE)
    tree.tag_configure("muted", foreground=MUTED)
    tree.tag_configure("ERROR", foreground=COLORS["error"])
    tree.tag_configure("WARNING", foreground=COLORS["wait"])
    tree.tag_configure("failed", foreground=COLORS["error"])
    tree.tag_configure("check", foreground=COLORS["wait"], font=(FONT, 10, "bold"))
    scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=scroll.set)
    tree.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y")
    return frame, tree


def keep_awake(on: bool) -> None:
    """While ON, Windows does not put an idle PC to sleep (a sleeping PC sends nothing). The screen may still turn off, and
    shutting down, restarting or choosing Sleep work as usual. Windows forgets this by itself when the app ends."""
    if sys.platform.startswith("win"):
        import ctypes
        continuous, system_required = 0x80000000, 0x00000001
        if not ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(continuous | (system_required if on else 0))):
            log.warning("Windows did not accept the request to stay awake. Set Sleep to Never in the Windows power settings.")


def open_file(path: str) -> None:
    if sys.platform.startswith("win"):
        os.startfile(path)  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["xdg-open", path])


class App:
    def __init__(self, root: tk.Tk, controller: Controller, demo: bool = False):
        self.root, self.c, self.demo = root, controller, demo
        self._shown: Snapshot | None = None
        self._detail: dict[str, dict[str, tuple[str, str]]] = {}     # tree name -> row id -> (title, full text)
        root.title("FollowUp Desk" + (" (DEMO: nothing is really sent)" if demo else ""))
        global _SCALE
        _SCALE = max(1.0, root.winfo_fpixels("1i") / 96)
        root.geometry(f"{_px(1020)}x{_px(680)}")
        root.minsize(_px(820), _px(520))
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.protocol("WM_SAVE_YOURSELF", self.on_windows_ending)      # Windows is shutting down or signing out
        self._awake = False
        root.report_callback_exception = self._on_error
        self._last_error = -1e9
        self._rows: dict[str, tuple[ttk.Treeview, list, str]] = {}   # tree name -> (tree, all rows, empty text)
        self._empty_notes: dict[str, tk.Label] = {}
        style = ttk.Style(root)                       # larger, easier-to-read tables for shop staff
        style.configure("Treeview", font=(FONT, 10), rowheight=_px(26))
        style.configure("Treeview.Heading", font=(FONT, 10, "bold"))

        self.banner = tk.Label(root, font=(FONT, 13, "bold"), fg="white", pady=_px(8), wraplength=_px(960),
                               cursor="hand2")
        self.banner.pack(fill="x")
        self.banner.bind("<Button-1>", self.on_banner)

        self.setup = ttk.Frame(root)                 # shown only until everything needed is done
        self.setup_text = ttk.Label(self.setup, font=(FONT, 10))
        self.setup_button = ttk.Button(self.setup)
        self.setup_button.pack(side="left", padx=(0, 8))      # first, so a narrow window cuts the text, not the button
        self.setup_text.pack(side="left")
        self._setup_shown = ""

        row = ttk.Frame(root)
        row.pack(fill="x", padx=12, pady=(8, 4))
        self.toggle = tk.Button(row, font=(FONT, 11, "bold"), fg="white", padx=_px(16), relief="flat",
                                cursor="hand2", command=self.on_toggle)
        self.toggle.pack(side="left", padx=(0, 10))
        self.row = row
        ttk.Button(row, text="Connect WhatsApp", command=self.c.connect).pack(side="left", padx=(0, 6))
        ttk.Button(row, text="Open Customer Info File", command=self.on_open_file).pack(side="left", padx=6)
        ttk.Button(row, text="Open Messages & Settings", command=self.on_open_settings).pack(side="left", padx=6)
        ttk.Button(row, text="Check the files now (F5)", command=self.c.refresh).pack(side="left", padx=6)
        more = ttk.Menubutton(row, text="More")
        menu = tk.Menu(more, tearoff=False)
        menu.add_command(label="Choose a different customer file...", command=self.choose_workbook)
        menu.add_command(label="Link the customer details (POS) file...", command=self.link_details)
        menu.add_command(label="Unlink the customer details (POS) file", command=self.unlink_details)
        menu.add_command(label="Save the Activity list to Excel...", command=self.on_export)
        menu.add_command(label="Open log", command=self.on_open_log)
        more["menu"] = menu
        more.pack(side="right")

        find = ttk.Frame(root)
        find.pack(fill="x", padx=12, pady=(4, 0))
        ttk.Label(find, text="Find:").pack(side="left")
        self.query = tk.StringVar()
        self.find_box = ttk.Entry(find, textvariable=self.query, width=30)
        self.find_box.pack(side="left", padx=6)
        ttk.Button(find, text="Clear", command=lambda: self.query.set("")).pack(side="left")
        ttk.Label(find, text="Type a name, message or date to filter (Ctrl+F).  Ctrl+1 to 5: switch tabs",
                  foreground=MUTED).pack(side="left", padx=8)
        self.query.trace_add("write", lambda *_: self._refilter())
        self.find_box.bind("<Escape>", lambda e: self.query.set(""))
        root.bind("<Control-f>", lambda e: (self.find_box.focus_set(), self.find_box.select_range(0, "end")))

        self.tabs = ttk.Notebook(root)
        self.tabs.pack(fill="both", expand=True, padx=12, pady=6)
        self._tab_names: dict[str, tuple[tk.Widget, str]] = {}      # key -> (tab widget, plain title)

        due_frame = ttk.Frame(self.tabs)
        top = ttk.Frame(due_frame)
        top.pack(fill="x", pady=4)
        self.due_note = ttk.Label(top, text="These go out by themselves during sending hours while the app is ON. "
                                            "Nothing to do here.")
        self.due_note.pack(side="left")
        self.b_approve = tk.Button(top, text="Approve today's messages", font=(FONT, 10, "bold"), fg="white",
                                   bg=COLORS["ok"], activebackground=COLORS["ok"], activeforeground="white",
                                   relief="flat", padx=_px(12), cursor="hand2", command=self.on_approve)
        frame, self.t_due = _tree(due_frame, [("who", "Customer", 230), ("rule", "Message", 260),
                                              ("due", "Due", 125), ("text", "Preview (double-click to read all)", 400)])
        frame.pack(fill="both", expand=True)
        self._add_tab("due", due_frame, "Due now")

        coming = ttk.Frame(self.tabs)
        self.coming_note = ttk.Label(coming, anchor="w")
        self.coming_note.pack(fill="x", pady=4)
        frame, self.t_coming = _tree(coming, [("day", "Date", 125), ("who", "Customer", 220), ("rule", "Message", 240),
                                              ("text", "Preview (double-click to read all)", 400)])
        frame.pack(fill="both", expand=True)
        self._add_tab("coming", coming, "Coming up")

        missed = ttk.Frame(self.tabs)
        top = ttk.Frame(missed)
        top.pack(fill="x", pady=4)
        ttk.Label(top, text="These were not sent in time. They are only sent if you ask.").pack(side="left")
        self.b_send_missed = ttk.Button(top, text="Send these now...", command=self.on_send_missed, state="disabled")
        self.b_send_missed.pack(side="right")
        frame, self.t_missed = _tree(missed, [("who", "Customer", 230), ("rule", "Message", 260),
                                              ("due", "Was due", 125), ("text", "Preview (double-click to read all)", 400)])
        frame.pack(fill="both", expand=True)
        self._add_tab("missed", missed, "Missed")

        activity = ttk.Frame(self.tabs)
        top = ttk.Frame(activity)
        top.pack(fill="x", pady=4)
        ttk.Label(top, text="Select a 'CHECK THE CHAT' line, look in WhatsApp, then tell the app what happened:").pack(side="left")
        self.b_not = ttk.Button(top, text="It was NOT sent", command=lambda: self.on_resolve(False), state="disabled")
        self.b_not.pack(side="right", padx=4)
        self.b_was = ttk.Button(top, text="It WAS sent", command=lambda: self.on_resolve(True), state="disabled")
        self.b_was.pack(side="right", padx=4)
        self.summary_note = ttk.Label(activity, foreground="#555555", anchor="w")   # empty until the first summary
        self.summary_note.pack(fill="x", pady=(0, 4))
        frame, self.t_activity = _tree(activity, [("when", "When", 150), ("who", "Customer", 200),
                                                  ("rule", "Message", 240), ("status", "Result", 130),
                                                  ("detail", "Detail", 300)])
        frame.pack(fill="both", expand=True)
        self._add_tab("activity", activity, "Activity")
        self.t_activity.bind("<<TreeviewSelect>>", lambda e: self._update_resolve_buttons())

        check_frame = ttk.Frame(self.tabs)
        top = ttk.Frame(check_frame)
        top.pack(fill="x", pady=4)
        ttk.Label(top, text="Red lines: correct them in the file under 'Fix it in', save it, then press F5.").pack(side="left")
        ttk.Button(top, text="Open Customer Info File", command=self.on_open_file).pack(side="right", padx=4)
        ttk.Button(top, text="Open Settings File", command=self.on_open_settings).pack(side="right", padx=4)
        frame, self.t_check = _tree(check_frame, [("level", "Action", 105), ("fix", "Fix it in", 120),
                                                  ("where", "Where", 250), ("text", "Problem", 480)])
        frame.pack(fill="both", expand=True)
        self._add_tab("check", check_frame, "Data check")

        for name, tree in (("due", self.t_due), ("coming", self.t_coming), ("missed", self.t_missed),
                           ("activity", self.t_activity), ("check", self.t_check)):
            self._detail[name] = {}
            tree.bind("<Double-1>", lambda e, n=name, t=tree: self._show_detail(n, t))
            tree.bind("<Return>", lambda e, n=name, t=tree: self._show_detail(n, t))

        self._sort: dict[str, tuple[str, bool]] = {}           # table -> (column, descending)
        self._titles: dict[str, dict[str, str]] = {}
        for name, tree in (("due", self.t_due), ("coming", self.t_coming), ("missed", self.t_missed),
                           ("activity", self.t_activity), ("check", self.t_check)):
            self._titles[name] = {col: tree.heading(col, "text") for col in tree["columns"]}
            for col in tree["columns"]:
                tree.heading(col, command=lambda n=name, c=col: self.on_sort(n, c))

        self.footer = ttk.Label(root, anchor="w")
        # packed at the bottom before the tabs, so a short window shrinks the tables, not the footer
        self.footer.pack(side="bottom", fill="x", padx=12, pady=(0, 8), before=self.tabs)

        root.bind("<F5>", lambda e: self.c.refresh())
        self.tabs.enable_traversal()                  # Ctrl+Tab / Ctrl+Shift+Tab
        for n, tab in enumerate(self.tabs.tabs(), start=1):
            root.bind(f"<Control-Key-{n}>", lambda e, t=tab: self.tabs.select(t))
        root.bind("<Configure>", self._on_resize)
        self.render()
        root.after(1000, self._tick)

    def _add_tab(self, key: str, widget: tk.Widget, title: str) -> None:
        self.tabs.add(widget, text=title)
        self._tab_names[key] = (widget, title)

    def _set_tab(self, key: str, suffix: str = "") -> None:
        widget, title = self._tab_names[key]
        self.tabs.tab(widget, text=title + (f" ({suffix})" if suffix else ""))

    def _on_resize(self, event: tk.Event) -> None:
        if event.widget is self.root:
            self.banner.config(wraplength=max(_px(300), event.width - _px(40)))

    # -- clicks -------------------------------------------------------------------------------------------
    def on_toggle(self) -> None:
        if not self.c.cfg.workbook and not self.choose_workbook():
            return
        self.c.toggle()
        self.render()

    def on_banner(self, _event=None) -> None:
        """Clicking the banner opens the place that needs attention."""
        snap = self.c.snapshot
        if not self.c.cfg.workbook:
            self.choose_workbook()
        elif snap and snap.error:
            self._select("check")
        elif snap and snap.needs_approval:
            self._select("due")
        elif snap and (self.c.paused or any(r["status"] == "uncertain" for r in snap.recent)):
            self._select("activity")
        elif snap and snap.plan and snap.plan.missed:
            self._select("missed")

    def _select(self, key: str) -> None:
        self.tabs.select(self._tab_names[key][0])

    def on_approve(self) -> None:
        snap = self.c.snapshot
        count = len(snap.plan.due) if snap and snap.plan else 0
        if messagebox.askyesno("Approve today's messages",
                               f"Send the {count} message(s) on the Due now tab today?\n\n"
                               "Double-click a line first to read a whole message. You are only asked until the "
                               "first message has really gone out, and when you choose another customer file."):
            self.c.approve()
            if not self.c.enabled:
                messagebox.showinfo("Approved", "Approved. Click Turn ON to start sending.")

    def on_sort(self, name: str, col: str) -> None:
        current = self._sort.get(name)
        self._sort[name] = (col, bool(current and current[0] == col and not current[1]))
        tree = self._rows[name][0] if name in self._rows else None
        for c, title in self._titles[name].items():
            arrow = (" \u25bc" if self._sort[name][1] else " \u25b2") if c == col else ""
            (tree or getattr(self, "t_" + name)).heading(c, text=title + arrow)
        if name in self._rows:
            self._show(name)

    def on_export(self) -> None:
        rows = self._rows.get("activity", (None, [], ""))[1]
        if not rows:
            messagebox.showinfo("Save the Activity list", "Nothing has been sent yet, so there is nothing to save.")
            return
        path = filedialog.asksaveasfilename(title="Save the Activity list as", defaultextension=".xlsx",
                                            initialfile=f"FollowUp Activity {date.today():%Y-%m-%d}.xlsx",
                                            filetypes=[("Excel", "*.xlsx")])
        if not path:
            return
        wb = Workbook()
        ws = wb.active
        ws.title = "Activity"
        ws.append(["When", "Customer", "Message", "Result", "Detail"])
        for _, values, _ in rows:
            ws.append(list(values))
            for cell in ws[ws.max_row]:   # plain text: a name like "=HYPERLINK(..." must never run as a formula
                if cell.data_type == "f":
                    cell.data_type = "s"
        for column, width in zip("ABCDE", (18, 30, 30, 18, 60)):
            ws.column_dimensions[column].width = width
        try:
            wb.save(path)
        except OSError:
            messagebox.showerror("Could not save", "The file could not be saved. If it is open in Excel, close it "
                                                   "and try again, or choose another name.")
            return
        if messagebox.askyesno("Saved", f"Saved {len(rows)} line(s). It contains customer names: keep it private."
                                        "\n\nOpen it now?"):
            open_file(path)

    def on_open_file(self) -> None:
        if self.c.cfg.workbook:
            open_file(self.c.cfg.workbook)

    def on_open_settings(self) -> None:
        """The shop's own customer file keeps messages and settings in a companion file next to it."""
        if not self.c.cfg.workbook:
            return
        companion = settings_file_for(self.c.cfg.workbook)
        open_file(str(companion) if companion.exists() else self.c.cfg.workbook)

    def on_open_log(self) -> None:
        """The plain-English activity log (app.log). technical.log beside it is for support."""
        logs = data_dir() / ("demo" if self.demo else "") / "logs"
        log_file = logs / "app.log"
        open_file(str(log_file if log_file.exists() else logs.parent))

    def on_send_missed(self) -> None:
        snap = self.c.snapshot
        count = len(snap.plan.missed) if snap and snap.plan else 0
        if not count:
            messagebox.showinfo("Missed messages", "There is nothing missed to send.")
        elif messagebox.askyesno("Send missed messages",
                                 f"{count} message(s) were due earlier and are now late.\n\n"
                                 + (f"Up to {min(count, snap.book.settings.batch_size)} will be sent now, with "
                                    "pauses between them. Click again afterwards for the rest.\n\n"
                                    if snap.book and snap.book.settings and count > snap.book.settings.batch_size
                                    else "")
                                 + "Send them now?"):
            if not self.c.send_missed():
                messagebox.showinfo("Please wait", "The app is busy. Try again in a moment.")

    def _selected_needs_check(self) -> bool:
        selected = self.t_activity.selection()
        return bool(selected) and selected[0].isdigit() and \
            self.t_activity.set(selected[0], "status") == STATUS_TEXT["uncertain"]

    def _update_resolve_buttons(self) -> None:
        state = "normal" if self._selected_needs_check() else "disabled"
        self.b_was.config(state=state)
        self.b_not.config(state=state)

    def on_resolve(self, was_sent: bool) -> None:
        if not self._selected_needs_check():
            messagebox.showinfo("Activity", "Select a 'CHECK THE CHAT' line first.")
            return
        self.c.resolve(int(self.t_activity.selection()[0]), was_sent)

    def _show_detail(self, name: str, tree: ttk.Treeview) -> None:
        """Double-click or Enter on a row: the whole message (or problem), selectable and copyable."""
        selected = tree.selection()
        entry = self._detail.get(name, {}).get(selected[0]) if selected else None
        if not entry:
            return
        title, body = entry
        win = tk.Toplevel(self.root)
        win.title(title)
        win.geometry(f"{_px(560)}x{_px(320)}")
        win.transient(self.root)
        text = tk.Text(win, wrap="word", font=(FONT, 11), padx=10, pady=10)
        text.insert("1.0", body)
        text.config(state="disabled")
        buttons = ttk.Frame(win)
        buttons.pack(side="bottom", pady=6)
        text.pack(fill="both", expand=True)
        if name in ("due", "coming", "missed"):
            def test() -> None:
                snap = self.c.snapshot
                phone = shop_phone(snap.book) if snap and snap.book and snap.book.ok else None
                if phone is None:
                    messagebox.showinfo("Send me a test", "Type the owner's WhatsApp number on the Settings "
                                                          "sheet (shop_phone), save, press F5, then try again.",
                                        parent=win)
                    return
                if messagebox.askyesno("Send me a test", f"Send this message as a test to {mask_phone(phone)}?\n\n"
                                                         "If that is not the shop's own number, click No and correct "
                                                         "shop_phone in the Settings sheet.", parent=win):
                    self.c.test_send(body)
            ttk.Button(buttons, text="Send me a test", command=test).pack(side="left", padx=4)
        ttk.Button(buttons, text="Close", command=win.destroy).pack(side="left", padx=4)
        win.bind("<Escape>", lambda e: win.destroy())
        win.focus_set()

    def choose_workbook(self) -> bool:
        have = messagebox.askyesnocancel("Customer file",
                                         "Do you already have a customer file (for example your FOLLOW UP file)?\n\n"
                                         "Yes: pick it.   No: create a new starter file.")
        if have is None:
            return False
        if have:
            path = filedialog.askopenfilename(title="Pick the customer file", filetypes=[("Excel", "*.xlsx")])
        else:
            path = filedialog.asksaveasfilename(title="Save the new starter file as", defaultextension=".xlsx",
                                                initialfile="FollowUp Data.xlsx", filetypes=[("Excel", "*.xlsx")])
            if path:
                build_workbook(path)
        if not path:
            return False
        companion = settings_file_for(path)
        if have and not companion.exists() and is_shop_log(path):
            build_settings_workbook(companion)
            messagebox.showinfo("Messages and settings",
                                "Your customer file will only be read, never changed.\n\n"
                                f"Your messages, timing and settings are in a new file next to it:\n{companion}\n\n"
                                "Click 'Open Messages & Settings', type your shop name in Settings, "
                                "check the messages, then save.")
            if messagebox.askyesno("Birthday messages",
                                   "Do you also have a customer list exported from your sales (POS) system, with IC "
                                   "numbers or dates of birth?\n\nYes: pick it now. It is used for birthday messages and to tell adults (18 or "
                                   "over) from children.   "
                                   "No: skip (you can link it later under More)."):
                self.link_details()
        self.c.set_workbook(path)
        return True

    def link_details(self) -> None:
        """Option 2 of 2 for the POS file (option 1: type its name or full path in the setting details_file)."""
        path = filedialog.askopenfilename(title="Pick the customer details (POS) file",
                                          filetypes=[("Excel", "*.xls *.xlsx *.xlsm"), ("All files", "*.*")])
        if not path:
            return
        self.c.set_details_file(path)
        messagebox.showinfo("Customer details file",
                            f"Linked:\n{path}\n\nIt is only read, never changed. The Data check tab shows how many "
                            "birth dates were read and how many customers were matched.\n\nIf the setting "
                            "details_file in Messages & Settings is filled in, that file is used instead.")

    def unlink_details(self) -> None:
        if not self.c.cfg.details_file:
            messagebox.showinfo("Customer details file", "No customer details file is linked in the app.")
        elif messagebox.askyesno("Customer details file",
                                 "Stop using this file? Birthday messages stop, and only ITEM TYPE then decides who is a "
                                 f"child: under-18s not marked KID get the adult messages.\n\n{self.c.cfg.details_file}"):
            self.c.set_details_file("")

    def on_close(self) -> None:
        if self.c.enabled and not messagebox.askyesno(
                "Close FollowUp Desk", "Closing the app stops automatic messages until it is opened again.\n\nClose anyway?"):
            return
        self.c.shutdown()
        self.root.destroy()

    def on_windows_ending(self) -> None:
        """Shut down, restart or sign out: close at once, without a question. Windows waits about 5 seconds, so a message
        being sent right now is not waited for: it shows as CHECK THE CHAT next time. The app stays ON for the next start."""
        log.info("Windows is shutting down or signing out: FollowUp Desk closes.")
        self.c.shutdown(wait=3)
        self.root.destroy()

    def _on_error(self, exc, value, tb) -> None:
        if time.monotonic() - self._last_error < 600:     # the tick repeats every second: one report per 10 minutes
            return
        self._last_error = time.monotonic()
        log.error("Something went wrong in the window. The app keeps running.", exc_info=(exc, value, tb))
        messagebox.showerror("Something went wrong",
                             "Something went wrong in the window, but the app keeps running and nothing was "
                             "sent twice.\n\nIf it happens again, close the app and open it again. "
                             "Details for support were saved in technical.log (click More, then Open log).")

    # -- drawing ------------------------------------------------------------------------------------------
    def _tick(self) -> None:
        try:
            self.c.tick()
            self.render()
        finally:                               # an error here must never stop the checks for good
            self.root.after(1000, self._tick)

    def render(self) -> None:
        level, text = self.c.status()
        self.banner.config(text=text, bg=COLORS[level])
        on = self.c.enabled
        if on != self._awake:
            self._awake = on
            keep_awake(on)
        self.toggle.config(text="Turn OFF" if on else "Turn ON", bg=COLORS["error"] if on else COLORS["ok"],
                           activebackground=COLORS["error"] if on else COLORS["ok"], activeforeground="white")
        self._render_setup()
        snap = self.c.snapshot
        if snap is not self._shown:       # redraw the tables only when there is new data
            self._shown = snap
            if snap:
                self._draw_tables(snap)
        notice = self.c.notices[-1] if self.c.notices else ""
        parts = []
        if snap and snap.book and snap.book.settings:
            s = snap.book.settings
            parts += [f"Sending hours {s.send_start:%H:%M} to {s.send_end:%H:%M}",
                      f"Messages today: {snap.claimed_today} of {s.max_per_day}"]
        if notice:
            parts.append(notice)
        self.footer.config(text="   |   ".join(parts))

    def _render_setup(self) -> None:
        """'Getting started' line: what is done, and one button for the next step. Hidden once all is done."""
        snap = self.c.snapshot
        s = snap.book.settings if snap and snap.book else None
        steps = [("Customer file", bool(self.c.cfg.workbook), "Choose file", self.choose_workbook),
                 ("Files read", bool(snap) and not snap.error, "Open Data check",
                  lambda: self._select("check"))]
        if snap and snap.book and snap.book.settings_file:          # the shop's own file: go-live date expected
            steps.append(("Go-live date", bool(s and s.start_date), "Open settings",
                          self.on_open_settings))
            steps.append(("Owner's number", shop_phone(snap.book) is not None, "Open settings",
                          self.on_open_settings))
        steps += [("WhatsApp", self.c.whatsapp is True, "Connect WhatsApp", self.c.connect),
                  ("Turned ON", self.c.enabled, "Turn ON", self.on_toggle)]
        todo = [step for step in steps if not step[1]]
        text = "Getting started:  " + "   ".join(("\u2713 " if done else "\u2717 ") + label
                                                    for label, done, _, _ in steps) if todo else ""
        if text == self._setup_shown:
            return
        self._setup_shown = text
        if not todo:
            self.setup.pack_forget()
            return
        self.setup_text.config(text=text)
        self.setup_button.config(text="Next: " + todo[0][2], command=todo[0][3])
        self.setup.pack(fill="x", padx=12, pady=(6, 0), before=self.row)

    def _fill(self, tree: ttk.Treeview, name: str, rows: list[tuple[str, tuple, tuple[str, str] | None]],
              empty: str) -> None:
        """rows: (row id, shown values, (popup title, full text) or None). An empty table says why."""
        if name != "activity":            # row ids are positions here, so after new data they mean other lines
            tree.selection_remove(tree.selection())
        self._rows[name] = (tree, rows, empty)
        self._detail[name] = {iid: detail for iid, _, detail in rows if detail}
        self._show(name)

    def _show(self, name: str) -> None:
        """Draw a table's rows, keeping only those that match the Find box."""
        tree, rows, empty = self._rows[name]
        lines = []                                          # (row id, values as shown, colour tag)
        for iid, values, _ in rows:
            level = values[0] if name == "check" else ""
            tag = level or (STATUS_TAG.get(values[3], "") if name == "activity" else "")
            lines.append((iid, (LEVEL_TEXT.get(level, level), *values[1:]) if level else values, tag))
        query = self.query.get().strip().lower()
        if query and lines:
            lines = [line for line in lines if any(query in str(v).lower() for v in line[1])]
            empty = f"Nothing here matches '{self.query.get().strip()}'. Click Clear to see everything."
        if name in self._sort:
            col, descending = self._sort[name]
            at = list(tree["columns"]).index(col)
            pinned = [line for line in lines if line[0] == "summary"]
            rest = sorted((line for line in lines if line[0] != "summary"), key=lambda line: _sort_key(line[1][at]),
                          reverse=descending)
            lines = pinned + rest
        selected = tree.selection()          # kept across redraws: a 5-minute refresh must not drop the line in use
        tree.delete(*tree.get_children())
        note = self._empty_notes.get(name)
        if note is None:      # shown over the empty table, so a narrow first column cannot cut it off
            note = self._empty_notes[name] = tk.Label(tree, fg=MUTED, bg="white", font=(FONT, 10), anchor="w")
        if not lines:
            note.config(text=empty)
            note.place(x=_px(8), y=_px(34))
            return
        note.place_forget()
        for n, (iid, shown, level) in enumerate(lines):
            tree.insert("", "end", iid=iid, values=shown, tags=(("odd",) if n % 2 else ()) + ((level,) if level else ()))
        if selected and tree.exists(selected[0]):
            tree.selection_set(selected[0])
            tree.see(selected[0])

    def _refilter(self) -> None:
        for name in self._rows:
            self._show(name)
        self._update_resolve_buttons()

    def _draw_tables(self, snap: Snapshot) -> None:
        def who(due) -> str:
            c = due.customer
            if c.kind_on(due.due_date) is not Kind.CHILD:
                return c.name
            return f"{c.name}  (child, to {c.guardian})" if c.guardian else f"{c.name}  (child)"

        def message_rows(items, day_of) -> list:
            rows = []
            for i, p in enumerate(items):
                text = p.text or ""
                shown = (who(p.due), p.due.rule.name, day_of(p), text.replace("\n", " ")[:140])
                rows.append((str(i), shown, (f"{p.due.rule.name}: {p.due.customer.name}", text)))
            return rows

        one_file = bool(snap.book) and not snap.book.settings_file
        settings_keys = set(snap.book.settings.extra) if snap.book and snap.book.settings else set()

        def fix_label(where: str) -> str:
            return "Your file" if one_file else _fix_in(where)

        def fix_problem(problem: str) -> str:
            key = problem.split("'")[1] if problem.count("'") >= 2 else ""
            return "Your file" if one_file else ("Settings file" if key in settings_keys else "Customer file")

        plan = snap.plan
        due, missed = (plan.due, plan.missed) if plan else ([], [])
        self._fill(self.t_due, "due", message_rows(due, lambda p: f"{p.due.due_date:%a %d %b %Y}"),
                   "Nothing is due right now. See the Coming up tab for what is next.")
        self._fill(self.t_missed, "missed", message_rows(missed, lambda p: f"{p.due.due_date:%a %d %b %Y}"),
                   "Nothing was missed.")

        coming = snap.upcoming
        rows = []
        for i, (day, p) in enumerate(coming):
            text = p.text or ""
            rows.append((str(i), (f"{day:%a %d %b %Y}", who(p.due), p.due.rule.name,
                                  text.replace("\n", " ")[:140]),
                         (f"{p.due.rule.name}: {p.due.customer.name} on {day:%d %b %Y}", text)))
        self._fill(self.t_coming, "coming", rows, "Nothing is due in the next 14 days.")
        limit = snap.book.settings.max_per_day if snap.book and snap.book.settings else 0
        per_day = Counter(day for day, _ in coming)
        if per_day:
            busiest, most = max(per_day.items(), key=lambda kv: (kv[1], -kv[0].toordinal()))
            self.coming_note.config(text=f"Next 14 days: {len(coming)} message(s). Busiest day: {busiest:%a %d %b} "
                                         f"with {most} (daily limit {limit}). Messages over the limit go out the next day."
                                         + (" Birthday messages are listed on the 1st and spread over the month."
                                            if any(p.due.rule.when is When.BIRTH_MONTH for _, p in coming) else ""))
        else:
            self.coming_note.config(text="Next 14 days: nothing is due.")

        tz = ZoneInfo(snap.book.settings.timezone) if snap.book and snap.book.settings else None
        rows = []
        to_check = 0
        for r in snap.recent:
            when = datetime.fromisoformat(r["updated_at"])
            when = when.astimezone(tz) if tz else when
            to_check += r["status"] == "uncertain"
            rows.append((str(r["id"]), (when.strftime("%d %b %Y %H:%M"), r["name"], r["rule"],
                                        STATUS_TEXT.get(r["status"], r["status"]), r["detail"]),
                         (f"{r['rule']}: {r['name']}", f"{STATUS_TEXT.get(r['status'], r['status'])}\n\n{r['detail']}")))
        self._fill(self.t_activity, "activity", rows, "Nothing has been sent yet.")
        lines = snap.summary.splitlines()[:-1]        # the last line is the "no summary = PC off" hint for the phone
        self.summary_note.config(text=("Daily summary " + " ".join(lines)) if lines else "")
        self._update_resolve_buttons()

        issues: list[tuple[str, tuple]] = []
        if snap.error:
            issues.append(("e", ("ERROR", "Data file", "Data file", snap.error)))
        if snap.book:
            issues += [(f"i{n}", (i.level.upper(), fix_label(i.where), i.where, i.text))
                       for n, i in enumerate(snap.book.issues)]
        if plan:
            issues += [(f"p{n}", ("ERROR", fix_problem(p.problem or ""), f"{who(p.due)} / {p.due.rule.name}",
                                  p.problem or ""))
                       for n, p in enumerate(plan.problems)]
            issues += [(f"g{n}", ("ERROR", "Customer file", f"{who(d)} / {d.rule.name}",
                                  "Failed 3 times, so the app has stopped trying. Check the number, or send "
                                  "it yourself in WhatsApp."))
                       for n, d in enumerate(plan.gave_up)]
            issues += [(f"h{n}", ("WARNING", "Customer file", f"{who(d)} / {d.rule.name}",
                                  "Not sent again: this customer seems to have had this message before the name, number or "
                                  "DOC was corrected. If they did not get it (for example, the old number was wrong), send "
                                  "it yourself in WhatsApp."))
                       for n, d in enumerate(plan.held)]
        order = {"ERROR": 0, "WARNING": 1, "INFO": 2}
        # most important first; the settings file (which the shop edits in one place) before the customer file
        issues.sort(key=lambda item: (order.get(item[1][0], 3), item[1][1] != "Settings file"))
        notes = [values for _, values in issues if values[0] == "INFO"]      # nothing to do: folded into one line
        todo = [line for line in issues if line[1][0] != "INFO"]
        folded = fold_alike(todo)
        shown, hidden = folded[:500], len(folded) - 500       # keep the table quick; counts use every line
        kids = sum(1 for c in snap.book.customers if c.kind_on(snap.plan.today) is Kind.CHILD) if snap.book and snap.plan else 0
        if snap.book and snap.book.ok:
            shown.insert(0, ("summary", ("SUMMARY", "", "", check_summary(len(snap.book.customers), issues, kids)), None))
        if hidden > 0:
            shown.append(("more", ("INFO", "", "", f"{hidden:,} more lines are not shown here."), None))
        if not todo and not snap.error:
            shown.append(("ok", ("OK", "", "", "No problems found in the customer file."), None))
        lines = [(iid, values, detail or (values[2] or "Data check", values[3])) for iid, values, detail in shown]
        if notes:
            lines.append(("notes", ("INFO", "", "", f"{len(notes)} notes, nothing to do. Double-click to read them."),
                          ("Notes", "\n\n".join(f"{v[2]}\n{v[3]}" for v in notes))))
        self._fill(self.t_check, "check", lines, "No problems found.")
        needs = sum(1 for _, v in issues if v[0] in ("ERROR", "WARNING"))
        self._set_tab("due", str(len(due)) if due else "")
        if snap.needs_approval and due:
            self.b_approve.config(text=f"Approve today's {len(due)} message(s)")
            self.b_approve.pack(side="right")
            self.due_note.config(text="First day: read the messages below, then approve them. Nothing is sent before.")
        else:
            self.b_approve.pack_forget()
            self.due_note.config(text="These go out by themselves during sending hours while the app is ON. "
                                      "Nothing to do here."
                                      + (f" {len(plan.later)} more birthday message(s) are spread over the rest of this month."
                                         if plan and plan.later else ""))
        self._set_tab("coming", str(len(coming)) if coming else "")
        self._set_tab("missed", str(len(missed)) if missed else "")
        self.b_send_missed.config(state="normal" if missed else "disabled")
        self._set_tab("activity", f"{to_check} to check" if to_check else "")
        self._set_tab("check", str(needs) if needs else "")


def _fix_in(where: str) -> str:
    """Which file the shop fixes a Data check line in: its settings file, or the customer file."""
    return "Settings file" if where.lower().startswith(SETTINGS_SHEETS) else "Customer file"


def _kind(text: str) -> str:
    """A problem without the details that differ per row: the bad value, dates and numbers."""
    text = re.sub(r"\('.*?'\)", "", text.split(" The rows around it")[0])
    return re.sub(r"\d[\d*,]*", "#", re.sub(r"\b\d\d [A-Z][a-z]{2} \d{4}\b", "#", text))


def fold_alike(lines: list[tuple[str, tuple]]) -> list[tuple[str, tuple, tuple[str, str] | None]]:
    """Three or more rows with the same problem become one line; double-click lists them all. Every row stays in 'Where',
    so Find still finds a name. The settings file's own lines are few and each needs its own fix: never folded."""
    groups: dict[tuple, list[tuple[str, tuple]]] = {}
    for iid, values in lines:
        level, fix, where, text = values
        alone = iid if where.lower().startswith(SETTINGS_SHEETS) else ""
        groups.setdefault((level, fix, _kind(text), alone), []).append((iid, values))
    out: list[tuple[str, tuple, tuple[str, str] | None]] = []
    for (level, fix, _, _), same in groups.items():
        if len(same) < 3:
            out += [(iid, values, None) for iid, values in same]
            continue
        places = ", ".join(values[2].removeprefix("Customer file ") for _, values in same)
        texts = [values[3] for _, values in same]
        example = texts[0] if len(set(texts)) == 1 else f"For example: {texts[0]}"
        out.append((f"{same[0][0]}+", (level, fix, f"{len(same)} lines: {places}", f"(Double-click for all {len(same)}) {example}"),
                    (f"{len(same)} lines with the same problem", "\n\n".join(f"{v[2]}\n{v[3]}" for _, v in same))))
    return out


def check_summary(rows_read: int, issues: list[tuple[str, tuple]], children: int = 0) -> str:
    """One plain line at the top of Data check, so a long list reads as 'mostly fine, a few to fix'."""
    counts = {level: sum(1 for _, values in issues if values[0] == level) for level in ("ERROR", "WARNING")}
    parts = [f"{rows_read:,} customer rows read" + ((f" ({children:,} {'child' if children == 1 else 'children'})" if children else ""))]
    if counts["ERROR"]:
        parts.append(f"{counts['ERROR']} must be fixed")
    if counts["WARNING"]:
        parts.append(f"{counts['WARNING']} to check")
    if len(parts) == 1:
        parts.append("no problems found")
    return parts[0] + ": " + ", ".join(parts[1:]) + "."


def run_gui(controller: Controller, demo: bool = False) -> None:
    if sys.platform.startswith("win"):
        try:                                    # sharp text at 125%/150% display scaling instead of a blurry bitmap
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    app = App(root, controller, demo)
    controller.start()
    if not controller.cfg.workbook:
        root.after(300, app.choose_workbook)
    root.mainloop()
