from datetime import date

from followup_desk.domain import Audience, DueState, When, evaluate
from tests.conftest import customer, rule


def run(rules, customers, today, start=date(2020, 1, 1), visible=30):
    return evaluate(customers, rules, today, start, visible)


def one(rules, customers, today, **kw):
    out = run(rules, customers, today, **kw)
    assert len(out) <= 1
    return out[0] if out else None


FIRST = customer(dates={"first_visit_date": date(2026, 10, 1)})


def test_once_not_due_before_offset():
    assert one([rule()], [FIRST], date(2026, 10, 3)) is None


def test_once_due_from_offset_through_grace():
    for day in (4, 9):                                   # age 0 .. 5
        item = one([rule()], [FIRST], date(2026, 10, day))
        assert item.state is DueState.DUE and item.period_key == "once"


def test_once_becomes_missed_after_grace_then_disappears():
    assert one([rule()], [FIRST], date(2026, 10, 10)).state is DueState.MISSED     # age 6
    assert one([rule()], [FIRST], date(2026, 11, 8)).state is DueState.MISSED      # age 35 = 5 + 30
    assert one([rule()], [FIRST], date(2026, 11, 9)) is None                       # age 36


def test_every_time_key_follows_the_date_value():
    r = rule(when=When.EVERY_TIME, date_column="last_checkup_date", offset_days=180, grace_days=30)
    a = customer(dates={"last_checkup_date": date(2026, 4, 1)})
    b = customer(dates={"last_checkup_date": date(2026, 4, 2)})
    assert one([r], [a], date(2026, 10, 1)).period_key == "2026-04-01"
    assert one([r], [b], date(2026, 10, 2)).period_key == "2026-04-02"


def test_yearly_birthday_window_and_key():
    r = rule(when=When.YEARLY, date_column="birthday", offset_days=0, grace_days=2)
    c = customer(dates={"birthday": date(1990, 10, 14)})
    assert one([r], [c], date(2026, 10, 13)) is None
    assert one([r], [c], date(2026, 10, 14)).period_key == "2026"
    assert one([r], [c], date(2026, 10, 16)).state is DueState.DUE
    assert one([r], [c], date(2026, 10, 17)).state is DueState.MISSED
    assert one([r], [c], date(2027, 10, 14)).period_key == "2027"      # next year is a new period


def test_yearly_days_before_crosses_the_year_boundary():
    r = rule(when=When.YEARLY, date_column="birthday", offset_days=-3, grace_days=2)
    c = customer(dates={"birthday": date(2000, 1, 1)})
    item = one([r], [c], date(2026, 12, 29))
    assert item.due_date == date(2026, 12, 29) and item.period_key == "2027"


def test_yearly_leap_day_birthday_uses_28_feb_in_common_years():
    r = rule(when=When.YEARLY, date_column="birthday", offset_days=0, grace_days=0)
    c = customer(dates={"birthday": date(2000, 2, 29)})
    assert one([r], [c], date(2027, 2, 28)).due_date == date(2027, 2, 28)
    assert one([r], [c], date(2028, 2, 29)).due_date == date(2028, 2, 29)


def test_a_date_entered_today_is_not_its_own_anniversary():
    r = rule(when=When.YEARLY, date_column="birthday", offset_days=0, grace_days=2)
    c = customer(dates={"birthday": date(2026, 10, 14)})
    assert one([r], [c], date(2026, 10, 14)) is None


def test_nothing_due_before_start_date_is_returned():
    assert one([rule()], [FIRST], date(2026, 10, 5), start=date(2026, 10, 5)) is None   # due 10-04
    assert one([rule()], [FIRST], date(2026, 10, 5), start=date(2026, 10, 4)) is not None


def test_audience_filter():
    kid = customer(id="K", kind=customer().kind.__class__("child"), dates={"first_visit_date": date(2026, 10, 1)})
    adult_rule, child_rule = rule(audience=Audience.ADULT), rule(id="r2", audience=Audience.CHILD)
    out = run([adult_rule, child_rule], [FIRST, kid], date(2026, 10, 4))
    assert {(d.customer.id, d.rule.id) for d in out} == {("C1", "r1"), ("K", "r2")}


def test_ineligible_customers_are_never_returned():
    for bad in (customer(consent=False), customer(active=False), customer(phone="")):
        bad = customer(id="X", consent=bad.consent, active=bad.active, phone=bad.phone,
                       dates={"first_visit_date": date(2026, 10, 1)})
        assert run([rule()], [bad], date(2026, 10, 4)) == []


def test_missing_date_is_skipped_quietly():
    assert run([rule()], [customer()], date(2026, 10, 4)) == []
