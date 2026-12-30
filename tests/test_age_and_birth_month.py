"""18 or over on the day a message is due = adult; birthday wishes go during the birthday month. Made-up people only."""
from datetime import date, datetime, timedelta

import pytest

from followup_desk.config import AppConfig
from followup_desk.controller import Controller, Snapshot
from followup_desk.domain import Audience, DueState, Kind, When, evaluate
from followup_desk.sender import FakeSender
from followup_desk.workbook import Book, load_book, parse_settings, settings_file_for
from tests.conftest import NOW, TODAY, customer, edit_workbook, rule
from tests.test_birthdays import make_details, setup
from tests.test_shoplog import COLLECTED, make_companion, make_log

BIRTH_MONTH = rule(id="b1", when=When.BIRTH_MONTH, date_column="birthday", offset_days=0, grace_days=0, series="bday")
ADULTS = rule(id="f1", audience=Audience.ADULT, when=When.EVERY_TIME, date_column="doc", offset_days=14, series="fu1")
KIDS = rule(id="k1", audience=Audience.CHILD, when=When.EVERY_TIME, date_column="doc", offset_days=14)


# ----------------------------------------------------------------------------- adult or child

@pytest.mark.parametrize("born, day, kind", [
    (date(2008, 10, 15), date(2026, 10, 14), Kind.CHILD),       # the day before the 18th birthday
    (date(2008, 10, 14), date(2026, 10, 14), Kind.ADULT),       # the 18th birthday
    (date(2008, 10, 13), date(2026, 10, 14), Kind.ADULT),
    (date(2008, 2, 29), date(2026, 2, 28), Kind.CHILD),         # born on 29 February: 18 on 1 March
    (date(2008, 2, 29), date(2026, 3, 1), Kind.ADULT),
])
def test_eighteen_on_the_day_is_an_adult(born, day, kind):
    typed_other_way = Kind.CHILD if kind is Kind.ADULT else Kind.ADULT
    assert customer(kind=typed_other_way, born=born).kind_on(day) is kind
    assert customer(kind=typed_other_way, born=born, kind_typed=True).kind_on(day) is typed_other_way    # the shop's word wins
    assert customer(kind=typed_other_way).kind_on(day) is typed_other_way                                # no birth date


@pytest.mark.parametrize("born, rule_id", [(date(2008, 10, 14), "f1"), (date(2008, 10, 15), "k1")])
def test_the_age_on_the_due_date_counts_however_late_it_is_sent(born, rule_id):
    c = customer(born=born, dates={"doc": date(2026, 9, 30)})                # due 14 Oct
    for day in (date(2026, 10, 14), date(2026, 10, 18)):                     # still the same message days later
        assert [d.rule.id for d in evaluate([c], [ADULTS, KIDS], day, date(2026, 1, 1), 30)] == [rule_id]


def sent(tmp_path, make_runner, log_rows, detail_rows, customer_types=()):
    path = setup(tmp_path, log_rows, detail_rows)
    if customer_types:
        def apply(wb):
            ws = wb["Sheet1"]
            ws["O1"] = "CUSTOMER TYPE"
            for n, value in enumerate(customer_types, start=2):
                ws.cell(n, 15, value)
        edit_workbook(path, apply)
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book = load_book(path, TODAY)
    runner.cycle(book, NOW)
    return sender.sent, book


def test_the_birth_date_beats_item_type_and_customer_type_beats_both(tmp_path, make_runner):
    six_months_ago = datetime.combine(TODAY, datetime.min.time()) - timedelta(days=180)          # kids' check-up 1 is due
    messages, book = sent(tmp_path, make_runner,
                          [[six_months_ago, "TEEN", "012-0000001", "M", 1, "SV"],
                           [COLLECTED, "YOUNG", "012-0000002", "M", 2, "SV"],                     # no adult follow-up at 14 days
                           [COLLECTED, "GROWN", "012-0000003", "M", 3, "KID"],
                           [COLLECTED, "FIXED", "012-0000004", "M", 4, "SV"],
                           [COLLECTED, "UNKNOWN", "012-0000005", "M", 5, "SV"]],
                          [["TEEN", "012-0000001", "120101-14-5677", None], ["YOUNG", "012-0000002", "120101-14-5677", None],
                           ["GROWN", "012-0000003", "900101-14-5677", None], ["FIXED", "012-0000004", "120101-14-5677", None]],
                          customer_types=(None, None, None, "ADULT", None))
    texts = {phone[-1]: text for phone, text in messages}
    assert sorted(texts) == ["1", "3", "4", "5"]
    assert "glasses for TEEN were collected" in texts["1"]                        # full name, no Mr.
    assert all(f"Hi Mr. {name}, thank you" in texts[n] for n, name in (("3", "GROWN"), ("4", "FIXED"), ("5", "UNKNOWN")))
    notes = [i.text for i in book.issues if i.where == "Adult or child"]
    assert len(notes) == 2 and notes[0].startswith("2 customers are under 18") and "GROWN" in notes[1]


def test_an_inactive_pos_entry_still_tells_the_age(tmp_path, make_runner):
    path = make_log(tmp_path, [[COLLECTED, "YOUNG", "012-0000002", "M", 2, "SV"]])
    make_companion(path, details_file="Customer Details.xlsx")
    make_details(tmp_path, [["YOUNG", "012-0000002", "121014-14-5677", "N"]], head=("NAME", "CONTACT NO", "IC NO", "ACTIVE"))
    c, = load_book(path, TODAY).customers
    assert c.kind_on(TODAY) is Kind.CHILD and "birthday" not in c.dates       # but no birthday wish


def test_a_birth_date_after_the_collection_is_not_believed(tmp_path, make_runner):
    _, book = sent(tmp_path, make_runner, [[COLLECTED, "ALICE", "012-0000001", "F", 1, "SV"]],
                   [["ALICE", "012-0000001", None, datetime(2026, 10, 5)]])
    assert book.customers[0].kind_on(TODAY) is Kind.ADULT


def test_while_the_pos_file_is_unreadable_only_certain_messages_go(tmp_path, make_runner):
    """CUSTOMER TYPE and notices to everyone need no age; everything else waits, and the banner says so."""
    path = setup(tmp_path, [[COLLECTED, "SURE", "012-0000001", "F", 1, "SV"], [COLLECTED, "UNSURE", "012-0000002", "F", 2, "SV"]], None)
    edit_workbook(path, lambda wb: (wb["Sheet1"].__setitem__("O1", "CUSTOMER TYPE"), wb["Sheet1"].__setitem__("O2", "ADULT")))

    def notice(wb):
        wb["Scheduled"]["C2"], wb["Scheduled"]["D2"] = "Yes", datetime.combine(TODAY, datetime.min.time())
    edit_workbook(settings_file_for(path), notice)
    runner, _ = make_runner(FakeSender())
    book = load_book(path, TODAY)
    plan = runner.plan(book, NOW)
    assert sorted((p.due.customer.name, p.due.rule.id) for p in plan.due) == [("SURE", "f1"), ("SURE", "sched_s1"), ("UNSURE", "sched_s1")]

    controller = Controller.__new__(Controller)
    controller.fatal = controller.stuck = controller.cycle_error = controller.paused = None
    controller.enabled = True
    controller.busy, controller.cfg = False, AppConfig(workbook="x", enabled=True)
    controller.snapshot = Snapshot.__new__(Snapshot)
    for name, value in dict(error=None, report=None, book=book, kind="cycle").items():
        object.__setattr__(controller.snapshot, name, value)
    level, text = controller.status()
    assert level == "wait" and "Follow-ups are paused" in text and "unlink it" in text


# ----------------------------------------------------------------------------- the birthday month

def month_item(day, start=date(2026, 1, 1), born=date(1990, 3, 20)):
    found = evaluate([customer(dates={"birthday": born})], [BIRTH_MONTH], day, start, 30)
    return found[0] if found else None


def test_born_in_march_is_due_all_march_and_missed_after():
    assert month_item(date(2027, 2, 28)) is None
    for day in (date(2027, 3, 1), date(2027, 3, 20), date(2027, 3, 31)):
        item = month_item(day)
        assert (item.state, item.period_key) == (DueState.DUE, "2027")
    assert month_item(date(2027, 4, 1)).state is DueState.MISSED
    assert month_item(date(2027, 5, 1)) is None
    assert month_item(date(2028, 2, 29), born=date(2000, 2, 29)).state is DueState.DUE


def test_going_live_mid_month_covers_that_month_but_not_the_one_before():
    start = date(2027, 3, 15)
    assert month_item(date(2027, 3, 14), start) is None
    for day in (date(2027, 3, 15), date(2027, 3, 31)):
        assert month_item(day, start).state is DueState.DUE
    assert month_item(date(2027, 4, 1), start).state is DueState.MISSED
    assert month_item(date(2027, 3, 15), start, born=date(1990, 2, 20)) is None


def book_of(customers, rules=(BIRTH_MONTH,), **settings):
    values = {"shop_name": "Test", "start_date": "2026-01-01", "gap_min_seconds": 0, "gap_max_seconds": 0, "batch_size": 50, **settings}
    parsed, errors = parse_settings([(n, {"setting": k, "value": v}) for n, (k, v) in enumerate(values.items())])
    assert not errors
    return Book(parsed, tuple(customers), tuple(rules), {"m": "Hi {name}"}, (), ())


def people(n, **dates):
    return [customer(id=f"C{i:03}", phone=f"6012000{i:04}", dates=dates or {"birthday": date(1990, 11, 1 + i % 30)}) for i in range(n)]


def test_a_month_of_birthdays_is_spread_and_finished_once_each(make_runner):
    sender = FakeSender()
    runner, _ = make_runner(sender)
    book, per_day = book_of(people(200)), []
    first = NOW.replace(month=11, day=1)
    for n in range(30):
        runner.net_time = lambda n=n: first + timedelta(days=n)
        before = len(sender.sent)
        for _ in range(3):                                                    # several checks a day do not send more
            runner.cycle(book, first + timedelta(days=n))
        per_day.append(len(sender.sent) - before)
    assert max(per_day) <= 7 and len(sender.sent) == len({p for p, _ in sender.sent}) == 200


def test_the_days_left_carry_what_an_absent_pc_did_not_send(make_runner):
    runner, _ = make_runner()
    plan = runner.plan(book_of(people(80)), NOW.replace(month=11, day=29))     # 2 days left
    assert (len(plan.due), len(plan.later)) == (40, 40)


def test_follow_ups_go_before_birthdays_and_birthdays_before_notices(make_runner):
    sender = FakeSender()
    runner, _ = make_runner(sender)
    birthdays = people(4, birthday=date(1990, 10, 20))
    follow_ups = [customer(id=f"A{i}", phone=f"6013000{i:04}", dates={"doc": date(2026, 9, 30)}) for i in range(3)]
    runner.cycle(book_of(birthdays + follow_ups, (BIRTH_MONTH, ADULTS), max_per_day=5), NOW)
    assert [p[:5] for p, _ in sender.sent] == ["60130"] * 3 + ["60120"] * 2


@pytest.mark.parametrize("name, ic", [
    ("ALICE TAN", "901120-14-5678"),                 # birth date corrected to another month
    ("ALICE TAN", "901014-14-5678"),                 # corrected within the month
])
def test_correcting_a_birth_date_after_the_wish_never_sends_a_second_one(tmp_path, make_runner, name, ic):
    log = [[COLLECTED - timedelta(days=100), name, "012-3456789", "F", 101, "SV"]]
    path = setup(tmp_path, log, [[name, "012-3456789", "901001-14-5678", None]])
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(path, TODAY), NOW)
    assert len(sender.sent) == 1
    make_details(tmp_path, [[name, "012-3456789", ic, None]])
    for days in (0, 25):                                                       # the same day, and in November
        runner.net_time = lambda days=days: NOW + timedelta(days=days)
        runner.cycle(load_book(path, TODAY + timedelta(days=days)), NOW + timedelta(days=days))
    assert len(sender.sent) == 1


def test_an_earlier_row_matched_later_does_not_repeat_the_wish(tmp_path, make_runner):
    """The wish went out under one spelling; the other, older spelling is then found in the POS file too."""
    old = COLLECTED - timedelta(days=400)
    path = setup(tmp_path, [[old, "ALI B ABU", "012-5550001", "M", 91, "SV"], [old + timedelta(days=9), "ALI BIN ABU", "012-5550001", "M", 92, "SV"]],
                 [["ALI BIN ABU", "012-5550001", "901001-14-5677", None]])
    sender = FakeSender()
    runner, _ = make_runner(sender)
    runner.cycle(load_book(path, TODAY), NOW)
    make_details(tmp_path, [["ALI BIN ABU", "012-5550001", "901001-14-5677", None], ["ALI B ABU", "012-5550001", "901001-14-5677", None]])
    runner.cycle(load_book(path, TODAY), NOW)
    assert len(sender.sent) == 1
