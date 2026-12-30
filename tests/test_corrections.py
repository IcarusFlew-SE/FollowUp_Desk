"""A name, number or DOC corrected after a message was sent must not send it again (owner, 26 Dec 2026): it is held and listed."""
import sqlite3
from datetime import date, timedelta

import pytest

from followup_desk.sender import FakeSender, Outcome, SendResult
from followup_desk.store import _SCHEMA_V1, Store
from followup_desk.workbook import load_book
from tests.conftest import NOW, TODAY
from tests.test_adversarial_input import row
from tests.test_one_customer import shop

DUE = TODAY - timedelta(days=14)            # adults' 1st follow-up is due today
FIRST = row("ALICE TAN", "012-3456789", DUE)


def day(tmp_path, make_runner, rows, n=0, results=None, **settings):
    """One round `n` days later with this customer file: (numbers messaged, names held)."""
    path = shop(tmp_path, rows)
    now, sender = NOW + timedelta(days=n), FakeSender(results)
    runner, store = make_runner(sender, net=now)
    book = load_book(path, TODAY + timedelta(days=n))
    held = [d.customer.name for d in runner.plan(book, now).held]
    coming = [p.due.customer.name for _, p in runner.upcoming(book, now)]
    runner.cycle(book, now)
    store.close()
    return [p for p, _ in sender.sent], held, coming


@pytest.mark.parametrize("fixed", [
    pytest.param(row("ALICE TAN", "012-3456780", DUE), id="phone"),
    pytest.param(row("ALICIA TANG", "012-3456789", DUE), id="name"),
    pytest.param(row("ALICE TAN", "012-3456789", DUE + timedelta(days=1)), id="DOC"),
    pytest.param(row("ALICE TAN", "012-3456789", DUE - timedelta(days=5)), id="DOC earlier"),
])
def test_a_correction_after_a_send_is_held_not_repeated(tmp_path, make_runner, fixed):
    assert day(tmp_path, make_runner, [FIRST])[0] == ["60123456789"]
    sent, held, _ = day(tmp_path, make_runner, [fixed], n=1)
    assert sent == [] and held == [fixed[1]]


def test_a_doc_moved_later_is_not_listed_as_coming_up(tmp_path, make_runner):
    day(tmp_path, make_runner, [FIRST])
    assert day(tmp_path, make_runner, [row("ALICE TAN", "012-3456789", DUE + timedelta(days=6))], n=1) == ([], [], [])


def test_a_message_that_was_not_sent_goes_to_the_corrected_number(tmp_path, make_runner):
    failed = [SendResult(Outcome.FAILED, "x")]
    assert day(tmp_path, make_runner, [FIRST], results=failed)[0] == []
    assert day(tmp_path, make_runner, [row("ALICE TAN", "012-3456780", DUE)], n=1)[0] == ["60123456780"]


def test_real_customers_who_look_alike_are_not_held(tmp_path, make_runner):
    """A relative on the same number, and a second real collection, while the first row is still in the file."""
    day(tmp_path, make_runner, [FIRST])
    relative, second = row("DAVID ONG", "012-3456789", DUE), row("ALICE TAN", "012-3456789", DUE + timedelta(days=1))
    sent, held, _ = day(tmp_path, make_runner, [FIRST, relative, second], n=1)
    assert sent == ["60123456789"] * 2 and held == []


def test_a_new_collection_long_after_a_removed_one_is_messaged(tmp_path, make_runner):
    """Old rows cleared out of the file: a DOC far from the old one is a new collection, not a correction."""
    day(tmp_path, make_runner, [FIRST])
    sent, held, _ = day(tmp_path, make_runner, [row("ALICE TAN", "012-3456789", DUE + timedelta(days=90))], n=90)
    assert sent == ["60123456789"] and held == []


def test_a_correction_does_not_hold_the_next_follow_up(tmp_path, make_runner):
    """Only the message already sent is held: the 9-month follow-up still goes to the corrected number."""
    day(tmp_path, make_runner, [FIRST])
    assert day(tmp_path, make_runner, [row("ALICE TAN", "012-3456780", DUE)], n=256)[0] == ["60123456780"]


def test_an_older_send_history_is_upgraded_and_keeps_its_rows(tmp_path):
    old = sqlite3.connect(tmp_path / "old.db")
    old.executescript(_SCHEMA_V1 + "PRAGMA user_version = 1;")
    old.execute("INSERT INTO meta VALUES ('ledger_secret', 'ab')")
    old.execute("INSERT INTO sends VALUES (1,'L1','f1','2026-01-01','2026-01-15','2026-01-15','sent','','x','x')")
    old.commit()
    old.close()
    for customer in ("L2", "L3"):                            # the second opening finds it already upgraded
        store = Store(tmp_path / "old.db")
        assert ("L1", "f1", "2026-01-01") in store.state()[0]
        assert store.claim(customer, "f1", "p", date(2026, 1, 1), "2026-01-01", NOW, "n", "p")
        store.close()


def test_the_history_holds_no_readable_name_or_number(tmp_path, make_runner):
    day(tmp_path, make_runner, [FIRST])
    text = "\n".join(sqlite3.connect(tmp_path / "state.db").iterdump()).upper()
    assert "ALICE" not in text and "3456789" not in text


def test_a_history_without_a_key_stores_nothing_extra(tmp_path):
    """Old histories have no key, so a tag could be guessed: they keep none."""
    store = Store(tmp_path / "s.db")
    store._secret = b""
    assert store.tag("name", "ALICE TAN") == ""
