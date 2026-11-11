"""The window. Deliberately thin: it only draws what the Controller says and forwards clicks.

All decisions (when to send, what is due, what is safe) live in modules that are unit tested
without a screen. Written for Tkinter, which ships with the standard Python installer.
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from zoneinfo import ZoneInfo

from .controller import Controller, Snapshot
from .template import build_settings_workbook, build_workbook
from .workbook import is_shop_log, settings_file_for

log = logging.getLogger("followup")
COLORS = {"ok": "#1e8e3e", "wait": "#b06000", "off": "#5f6368", "error": "#c5221f"}
STATUS_TEXT = {"sent": "Sent", "failed": "Failed", "uncertain": "CHECK THE CHAT", "pending": "Sending..."}
FONT = "Segoe UI"


def _tree(parent: tk.Misc, columns: list[tuple[str, str, int]]) -> tuple[ttk.Frame, ttk.Treeview]:
    frame = ttk.Frame(parent)
    tree = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings", selectmode="browse")
    for key, title, width in columns:
        tree.heading(key, text=title)
        tree.column(key, width=width, anchor="w", stretch=(key == columns[-1][0]))
    scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=scroll.set)
    tree.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y")
    return frame, tree


def open_file(path: str) -> None:
    if sys.platform.startswith("win"):
        os.startfile(path)  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["xdg-open", path])


class App:
    def __init__(self, root: tk.Tk, controller: Controller, demo: bool = False):
        self.root, self.c, self.demo = root, controller, demo
        self._shown: Snapshot | None = None
        root.title("FollowUp Desk" + (" (DEMO: nothing is really sent)" if demo else ""))
        root.geometry("1020x680")
        root.minsize(820, 520)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.report_callback_exception = self._on_error

        self.banner = tk.Label(root, font=(FONT, 15, "bold"), fg="white", pady=12, wraplength=960)
        self.banner.pack(fill="x")
        self.toggle = tk.Button(root, font=(FONT, 16, "bold"), fg="white", height=2, command=self.on_toggle)
        self.toggle.pack(fill="x", padx=12, pady=(10, 4))

        row = ttk.Frame(root)
        row.pack(fill="x", padx=12, pady=4)
        ttk.Button(row, text="Connect WhatsApp", command=self.c.connect).pack(side="left", padx=(0, 6))
        ttk.Button(row, text="Open customer file", command=self.on_open_file).pack(side="left", padx=6)
        ttk.Button(row, text="Open messages & settings", command=self.on_open_settings).pack(side="left", padx=6)
        ttk.Button(row, text="Check the file now", command=self.c.refresh).pack(side="left", padx=6)
        ttk.Button(row, text="Choose a different file", command=self.choose_workbook).pack(side="left", padx=6)

        self.tabs = ttk.Notebook(root)
        self.tabs.pack(fill="both", expand=True, padx=12, pady=6)

        due_frame, self.t_due = _tree(self.tabs, [("who", "Customer", 230), ("rule", "Message", 260),
                                                    ("due", "Due", 100), ("text", "Preview", 400)])
        self.tabs.add(due_frame, text="Due now")

        missed = ttk.Frame(self.tabs)
        top = ttk.Frame(missed)
        top.pack(fill="x", pady=4)
        ttk.Label(top, text="These were not sent in time. They are only sent if you ask.").pack(side="left")
        ttk.Button(top, text="Send these now...", command=self.on_send_missed).pack(side="right")
        frame, self.t_missed = _tree(missed, [("who", "Customer", 230), ("rule", "Message", 260),
                                              ("due", "Was due", 100), ("text", "Preview", 400)])
        frame.pack(fill="both", expand=True)
        self.tabs.add(missed, text="Missed")

        activity = ttk.Frame(self.tabs)
        top = ttk.Frame(activity)
        top.pack(fill="x", pady=4)
        ttk.Label(top, text="Select a 'CHECK THE CHAT' line, look in WhatsApp, then tell the app what happened:").pack(side="left")
        ttk.Button(top, text="It was NOT sent", command=lambda: self.on_resolve(False)).pack(side="right", padx=4)
        ttk.Button(top, text="It WAS sent", command=lambda: self.on_resolve(True)).pack(side="right", padx=4)
        frame, self.t_activity = _tree(activity, [("when", "When", 140), ("who", "Customer", 200),
                                                  ("rule", "Message", 240), ("status", "Result", 130),
                                                  ("detail", "Detail", 300)])
        frame.pack(fill="both", expand=True)
        self.tabs.add(activity, text="Activity")

        check_frame, self.t_check = _tree(self.tabs, [("level", "", 80), ("where", "Where", 280), ("text", "Problem", 560)])
        self.tabs.add(check_frame, text="Data check")

        self.footer = ttk.Label(root, anchor="w")
        self.footer.pack(fill="x", padx=12, pady=(0, 8))

        self.render()
        root.after(1000, self._tick)

    # -- clicks -------------------------------------------------------------------------------------------
    def on_toggle(self) -> None:
        if not self.c.cfg.workbook and not self.choose_workbook():
            return
        self.c.toggle()
        self.render()

    def on_open_file(self) -> None:
        if self.c.cfg.workbook:
            open_file(self.c.cfg.workbook)

    def on_open_settings(self) -> None:
        """The shop's own customer file keeps messages and settings in a companion file next to it."""
        if not self.c.cfg.workbook:
            return
        companion = settings_file_for(self.c.cfg.workbook)
        open_file(str(companion) if companion.exists() else self.c.cfg.workbook)

    def on_send_missed(self) -> None:
        snap = self.c.snapshot
        count = len(snap.plan.missed) if snap and snap.plan else 0
        if not count:
            messagebox.showinfo("Missed messages", "There is nothing missed to send.")
        elif messagebox.askyesno("Send missed messages",
                                 f"{count} message(s) were due earlier and are now late "
                                 "(for example, birthday wishes after the birthday).\n\nSend them now?"):
            if not self.c.send_missed():
                messagebox.showinfo("Please wait", "The app is busy. Try again in a moment.")

    def on_resolve(self, was_sent: bool) -> None:
        selected = self.t_activity.selection()
        if not selected:
            messagebox.showinfo("Activity", "Select a 'CHECK THE CHAT' line first.")
            return
        row_id = int(selected[0])
        if self.t_activity.set(row_id, "status") != STATUS_TEXT["uncertain"]:
            messagebox.showinfo("Activity", "Only lines marked 'CHECK THE CHAT' can be changed.")
            return
        self.c.resolve(row_id, was_sent)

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
                                "Click 'Open messages & settings', type your shop name in Settings, "
                                "check the messages, then save.")
        self.c.set_workbook(path)
        return True

    def on_close(self) -> None:
        if self.c.enabled and not messagebox.askyesno(
                "Close FollowUp Desk", "Closing the app stops automatic messages until it is opened again.\n\nClose anyway?"):
            return
        self.c.shutdown()
        self.root.destroy()

    def _on_error(self, exc, value, tb) -> None:
        log.error("window error", exc_info=(exc, value, tb))
        messagebox.showerror("Something went wrong", f"{value}\n\nDetails were saved to the log.")

    # -- drawing ------------------------------------------------------------------------------------------
    def _tick(self) -> None:
        self.c.tick()
        self.render()
        self.root.after(1000, self._tick)

    def render(self) -> None:
        level, text = self.c.status()
        self.banner.config(text=text, bg=COLORS[level])
        on = self.c.enabled
        self.toggle.config(text="TURN OFF" if on else "TURN ON", bg=COLORS["error"] if on else COLORS["ok"],
                           activebackground=COLORS["error"] if on else COLORS["ok"], activeforeground="white")
        snap = self.c.snapshot
        if snap is not self._shown:       # redraw the tables only when there is new data
            self._shown = snap
            if snap:
                self._draw_tables(snap)
        notice = self.c.notices[-1] if self.c.notices else ""
        sent_today = f"Messages today: {snap.claimed_today} of {snap.book.settings.max_per_day}   |   " \
            if snap and snap.book and snap.book.settings else ""
        self.footer.config(text=sent_today + notice)

    def _fill(self, tree: ttk.Treeview, rows: list[tuple[str, tuple]]) -> None:
        tree.delete(*tree.get_children())
        for iid, values in rows:
            tree.insert("", "end", iid=iid, values=values)

    def _draw_tables(self, snap: Snapshot) -> None:
        def who(c) -> str:
            return f"{c.name}  (to {c.guardian})" if c.guardian and c.kind.value == "child" else c.name

        plan = snap.plan
        for tree, items in ((self.t_due, plan.due if plan else []), (self.t_missed, plan.missed if plan else [])):
            self._fill(tree, [(str(i), (who(p.due.customer), p.due.rule.name, p.due.due_date.isoformat(),
                                        (p.text or "").replace("\n", " ")[:140])) for i, p in enumerate(items)])

        tz = ZoneInfo(snap.book.settings.timezone) if snap.book and snap.book.settings else None
        rows = []
        for r in snap.recent:
            when = datetime.fromisoformat(r["updated_at"])
            when = when.astimezone(tz) if tz else when
            rows.append((str(r["id"]), (when.strftime("%d %b %H:%M"), r["name"], r["rule"],
                                        STATUS_TEXT.get(r["status"], r["status"]), r["detail"])))
        self._fill(self.t_activity, rows)

        issues: list[tuple[str, tuple]] = []
        if snap.error:
            issues.append(("e", ("ERROR", "Data file", snap.error)))
        if snap.book:
            issues += [(f"i{n}", (i.level.upper(), i.where, i.text)) for n, i in enumerate(snap.book.issues[:500])]
        if plan:
            issues += [(f"p{n}", ("ERROR", f"{who(p.due.customer)} / {p.due.rule.name}", p.problem or ""))
                       for n, p in enumerate(plan.problems)]
            issues += [(f"g{n}", ("ERROR", f"{who(d.customer)} / {d.rule.name}",
                                  "Failed several times; the app has given up. Check the number."))
                       for n, d in enumerate(plan.gave_up)]
        if not issues:
            issues.append(("ok", ("OK", "", "No problems found in the customer file.")))
        self._fill(self.t_check, issues)


def run_gui(controller: Controller, demo: bool = False) -> None:
    root = tk.Tk()
    app = App(root, controller, demo)
    controller.start()
    if not controller.cfg.workbook:
        root.after(300, app.choose_workbook)
    root.mainloop()
