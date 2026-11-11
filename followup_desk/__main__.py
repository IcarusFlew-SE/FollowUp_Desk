"""Entry points.

    python -m followup_desk                 start the app
    python -m followup_desk --demo          start with sample data; nothing is ever really sent
    python -m followup_desk --check FILE    support tool: validate a file and print what the rules produce
"""
from __future__ import annotations

import argparse
import logging
import queue
import shutil
import socket
import sys
from dataclasses import replace
from datetime import date, datetime, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .clock import fetch_network_time
from .config import AppConfig, data_dir, setup_logging
from .controller import Controller, Worker
from .domain import mask_phone
from .runner import Runner
from .sender import FakeSender, WhatsAppWebSender
from .store import Store
from .template import build_workbook
from .workbook import load_book

log = logging.getLogger("followup")
LOCK_PORT = 47653   # held for as long as the app runs; stops two copies sending at once


def check(path: Path, on: str | None) -> int:
    book = load_book(path, date.fromisoformat(on) if on else None)
    for reason in book.fatal:
        print("FATAL:", reason)
    if not book.ok or book.settings is None:
        return 1
    s = book.settings
    moment = (datetime.combine(date.fromisoformat(on), time(12, 0), ZoneInfo(s.timezone)).astimezone(timezone.utc)
              if on else datetime.now(timezone.utc))
    # show everything the rules produce: ignore the "first run" baseline in this support view
    book = replace(book, settings=replace(s, start_date=s.start_date or date(1900, 1, 1)))
    store = Store(":memory:")
    plan = Runner(store, FakeSender(), net_time=lambda: moment).plan(book, moment)
    print(f"{len(book.customers)} customers, {len(book.rules)} active rules, {len(book.scheduled)} scheduled, "
          f"{len(book.messages)} messages; "
          f"evaluated for {plan.today}")
    for issue in book.issues:
        print(f"  {issue.level.upper():8} {issue.where}: {issue.text}")
    for title, items in (("DUE", plan.due), ("MISSED", plan.missed)):
        for p in items:
            c = p.due.customer
            print(f"  {title:7} {c.id:10} {mask_phone(c.phone):14} {p.due.rule.id:4} due {p.due.due_date}: {p.text}")
    for p in plan.problems:
        print(f"  PROBLEM {p.due.customer.id} {p.due.rule.id}: {p.problem}")
    return 1 if any(i.level == "error" for i in book.issues) else 0


def run(demo: bool) -> int:
    folder = data_dir()
    if demo:
        folder = folder / "demo"
        shutil.rmtree(folder, ignore_errors=True)       # a demo always starts fresh
        folder.mkdir(parents=True)
    setup_logging(folder)
    log.info("starting%s", " (demo)" if demo else "")

    lock = socket.socket()
    try:
        lock.bind(("127.0.0.1", LOCK_PORT))
    except OSError:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        messagebox.showinfo("FollowUp Desk", "FollowUp Desk is already running on this PC.")
        return 0

    if demo:
        cfg = AppConfig(workbook=str(build_workbook(folder / "Demo Data.xlsx", demo=True)))
        cfg.save = lambda: None                         # never overwrite the real saved settings
        sender_factory = FakeSender
        net_time = lambda: datetime.now(timezone.utc)   # noqa: E731  (nothing real is sent in demo)
    else:
        cfg = AppConfig.load()
        sender_factory = lambda: WhatsAppWebSender(folder / "wa-profile")   # noqa: E731
        net_time = fetch_network_time

    events: queue.Queue = queue.Queue()
    worker = Worker(folder / "state.db", cfg.workbook, sender_factory, net_time, events)
    controller = Controller(cfg, worker, events)

    from .gui import run_gui
    run_gui(controller, demo)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="followup_desk", description="FollowUp Desk")
    parser.add_argument("--demo", action="store_true", help="start with sample data; nothing is really sent")
    parser.add_argument("--check", metavar="FILE", help="validate a data file and print what would be sent")
    parser.add_argument("--date", metavar="YYYY-MM-DD", help="with --check: evaluate as if today were this date")
    args = parser.parse_args(argv)
    if args.check:
        return check(Path(args.check), args.date)
    return run(args.demo)


if __name__ == "__main__":
    sys.exit(main())
