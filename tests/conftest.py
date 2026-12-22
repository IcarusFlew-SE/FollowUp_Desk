import random
from dataclasses import replace
from datetime import date, datetime, timezone

import pytest
from openpyxl import load_workbook

from followup_desk.domain import Audience, Customer, Kind, Rule, When
from followup_desk.runner import Runner
from followup_desk.sender import FakeSender
from followup_desk.store import Store
from followup_desk.template import build_workbook

TODAY = date(2026, 10, 14)
NOW = datetime(2026, 10, 14, 5, 0, tzinfo=timezone.utc)   # 13:00 in Kuala Lumpur


def customer(**kw) -> Customer:
    base = dict(id="C1", name="Alex", kind=Kind.ADULT, guardian="", phone="60123456789",
                consent=True, active=True, text={"name": "Alex"}, dates={})
    base.update(kw)
    return Customer(**base)


def rule(**kw) -> Rule:
    base = dict(id="r1", name="Rule", audience=Audience.ALL, when=When.ONCE,
                date_column="first_visit_date", offset_days=3, grace_days=5, message="m")
    base.update(kw)
    return Rule(**base)


def edit_workbook(path, fn):
    wb = load_workbook(path)
    fn(wb)
    wb.save(path)


def set_setting(path, key, value):
    def apply(wb):
        for ws in (wb[s] for s in ("Settings", "Advanced") if s in wb.sheetnames):
            name = next(c.column for c in ws[1] if c.value == "setting")      # hidden in the shop's own settings file
            for r in range(2, ws.max_row + 1):
                if ws.cell(r, name).value == key:
                    ws.cell(r, 2).value = value
                    return
        wb["Settings"].append([key, value, ""])
    edit_workbook(path, apply)


def ids(planned):
    return {(p.due.customer.id, p.due.rule.id) for p in planned}


@pytest.fixture
def demo_xlsx(tmp_path):
    path = build_workbook(tmp_path / "demo.xlsx", today=TODAY, demo=True)
    set_setting(path, "gap_min_seconds", 0)
    set_setting(path, "gap_max_seconds", 0)
    # the demo's Scheduled row is switched off here so the date-rule expectations stay unchanged;
    # tests/test_scheduled.py switches it on
    edit_workbook(path, lambda wb: wb["Scheduled"].__setitem__("C2", "No"))
    return path


@pytest.fixture
def make_runner(tmp_path):
    def build(sender=None, net=NOW, db="state.db"):
        store = Store(tmp_path / db)
        runner = Runner(store, sender or FakeSender(), net_time=lambda: net,
                        sleep=lambda seconds, stop: bool(stop and stop.is_set()), rng=random.Random(0))
        return runner, store
    return build


def with_settings(book, **changes):
    return replace(book, settings=replace(book.settings, **changes))
