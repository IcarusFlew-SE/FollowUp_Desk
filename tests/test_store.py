from datetime import date, datetime, timedelta, timezone

from followup_desk.store import Store
from tests.conftest import NOW

DUE = date(2026, 10, 14)


def claim(store, cid="C1", rule="r1", key="once"):
    return store.claim(cid, rule, key, DUE, "2026-10-14", NOW)


def test_a_message_can_be_claimed_only_once(tmp_path):
    store = Store(tmp_path / "s.db")
    row = claim(store)
    assert row is not None
    assert claim(store) is None                               # pending blocks
    store.finish(row, "sent", "", NOW)
    assert claim(store) is None                               # sent blocks
    assert claim(store, key="2027") is not None               # a different period is allowed
    assert claim(store, cid="C2") is not None                 # a different customer is allowed


def test_failed_attempts_do_not_block_but_are_counted(tmp_path):
    store = Store(tmp_path / "s.db")
    row = claim(store)
    store.finish(row, "failed", "bad number", NOW)
    blocked, failures = store.state()
    assert ("C1", "r1", "once") not in blocked and failures[("C1", "r1", "once")] == 1
    assert claim(store) is not None                           # retry allowed


def test_uncertain_blocks_until_the_client_resolves_it(tmp_path):
    store = Store(tmp_path / "s.db")
    row = claim(store)
    store.finish(row, "uncertain", "?", NOW)
    assert ("C1", "r1", "once") in store.state()[0]
    assert store.resolve(row, was_sent=False, now=NOW)
    assert ("C1", "r1", "once") not in store.state()[0]       # allowed again
    assert not store.resolve(row, was_sent=True, now=NOW)     # only 'uncertain' rows can be resolved


def test_resolving_as_sent_blocks_forever(tmp_path):
    store = Store(tmp_path / "s.db")
    row = claim(store)
    store.finish(row, "uncertain", "?", NOW)
    store.resolve(row, was_sent=True, now=NOW)
    assert claim(store) is None


def test_crash_between_claim_and_finish_never_leads_to_a_duplicate(tmp_path):
    path = tmp_path / "s.db"
    first = Store(path)
    claim(first)                                              # process dies here: still 'pending'
    first.close()
    second = Store(path)                                      # next start-up
    assert second.recover_pending(NOW) == 1
    assert second.recent()[0]["status"] == "uncertain"
    assert claim(second) is None


def test_daily_count_includes_pending_sent_and_uncertain_but_not_failed(tmp_path):
    store = Store(tmp_path / "s.db")
    store.finish(claim(store, "A"), "sent", "", NOW)
    store.finish(claim(store, "B"), "uncertain", "", NOW)
    store.finish(claim(store, "C"), "failed", "", NOW)
    claim(store, "D")                                          # pending
    assert store.count_claims("2026-10-14") == 3
    assert store.count_claims("2026-10-15") == 0


def test_baseline_is_set_once_and_survives_restarts(tmp_path):
    path = tmp_path / "s.db"
    assert Store(path).baseline(date(2026, 10, 14)) == date(2026, 10, 14)
    assert Store(path).baseline(date(2027, 1, 1)) == date(2026, 10, 14)


def test_prune_removes_only_old_rows(tmp_path):
    store = Store(tmp_path / "s.db")
    old = NOW - timedelta(days=800)
    store.finish(store.claim("OLD", "r1", "once", DUE, "x", old), "sent", "", old)
    store.finish(claim(store, "NEW"), "sent", "", NOW)
    assert store.prune(730, NOW) == 1
    assert [r["customer_id"] for r in store.recent()] == ["NEW"]


def test_reopening_an_existing_database_is_safe(tmp_path):
    path = tmp_path / "s.db"
    Store(path).close()
    Store(path).close()


def test_ledger_ids_are_keyed_hashes_that_survive_a_restart(tmp_path):
    store = Store(tmp_path / "s.db")
    lid = store.ledger_id("P0123456789abcdef")
    assert lid != "P0123456789abcdef" and lid.startswith("L")
    assert Store(tmp_path / "s.db").ledger_id("P0123456789abcdef") == lid      # same key after reopening
    assert Store(tmp_path / "other.db").ledger_id("P0123456789abcdef") != lid  # another install: unlinkable


def test_a_database_with_history_from_before_the_key_keeps_its_ids(tmp_path):
    import sqlite3
    store = Store(tmp_path / "old.db")
    store.conn.execute("DELETE FROM meta WHERE key='ledger_secret'")            # as written by older versions
    store.conn.commit()
    claim(store, cid="Pold")
    store.close()
    reopened = Store(tmp_path / "old.db")
    assert reopened.ledger_id("Pold") == "Pold"                                 # nothing already sent is forgotten
    assert ("Pold", "r1", "once") in reopened.state()[0]
    assert sqlite3.connect(tmp_path / "old.db").execute(
        "SELECT value FROM meta WHERE key='ledger_secret'").fetchone() == ("",)


def test_daily_backup_is_a_full_copy_made_once_a_day_and_only_seven_are_kept(tmp_path):
    import sqlite3
    from datetime import date, timedelta
    store = Store(tmp_path / "state.db")
    store.claim("c1", "r1", "once", date(2026, 10, 1), "2026-10-14", NOW)
    folder = tmp_path / "backup"
    (folder).mkdir()
    (folder / "state-2026-01-01.tmp").write_bytes(b"half")              # an interrupted copy
    copy = store.backup(folder, date(2026, 10, 14))
    assert copy is not None and not list(folder.glob("*.tmp"))
    check = sqlite3.connect(copy)
    assert check.execute("SELECT COUNT(*) FROM sends").fetchone()[0] == 1
    assert check.execute("SELECT value FROM meta WHERE key='ledger_secret'").fetchone()[0]
    check.close()
    assert store.backup(folder, date(2026, 10, 14)) is None             # once a day
    for n in range(1, 10):
        store.backup(folder, date(2026, 10, 14) + timedelta(days=n))
    kept = sorted(p.name for p in folder.glob("state-*.db"))
    assert len(kept) == 7 and kept[-1] == "state-2026-10-23.db"
