"""SQLite send ledger: the single source of truth for 'has this message already gone out?'.

It deliberately holds no names, numbers or text, only keyed hashes of them. State machine per message:

    claim ──> pending ──> sent
                     ├──> failed     (definitely not sent; may be retried, up to a limit)
                     └──> uncertain  (outcome unknown, e.g. app killed mid-send; NEVER auto-resent)

A message is recorded as 'pending' BEFORE it is sent. If the process dies in between, the
message is never sent twice: a missed message is recoverable, a duplicate is not.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

BLOCKING = ("pending", "sent", "uncertain")

_SCHEMA_V1 = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE sends (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id TEXT NOT NULL,
    rule_id     TEXT NOT NULL,
    period_key  TEXT NOT NULL,
    due_date    TEXT NOT NULL,
    day         TEXT NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('pending','sent','failed','uncertain')),
    detail      TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE UNIQUE INDEX ux_sends_active ON sends (customer_id, rule_id, period_key)
    WHERE status IN ('pending','sent','uncertain');
CREATE INDEX ix_sends_day ON sends (day);
"""


class HistoryMissing(RuntimeError):
    """state.db is gone but its daily copies are there: a fresh history would send recent messages again."""

    def __init__(self, newest: Path):
        super().__init__(f"state.db is missing; newest copy: {newest.name}")
        self.newest = newest


def check_history(path: Path | str) -> None:
    """Call before opening the real send history: SQLite would silently create an empty one."""
    path = Path(path)
    if path.exists() and path.stat().st_size:
        return
    copies = sorted((path.parent / "backup").glob("state-*.db"))     # ISO dates in the names: the last is the newest
    if copies:
        raise HistoryMissing(copies[-1])


def _ts(now: datetime) -> str:
    return now.isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path | str):
        self.conn = sqlite3.connect(str(path), timeout=10)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self._migrate()
        self._secret = self._ledger_secret()

    def _migrate(self) -> None:
        version = self.conn.execute("PRAGMA user_version").fetchone()[0]
        if version < 1:
            self.conn.executescript(_SCHEMA_V1)
            self.conn.execute("PRAGMA user_version = 1")
        if version < 2:                    # tags that recognise a corrected name or number (Runner._corrections)
            with self.conn:                # all or nothing: a half-done upgrade would stop the app from starting
                self.conn.execute("BEGIN")
                for column in ("name_tag", "phone_tag"):
                    self.conn.execute(f"ALTER TABLE sends ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
                self.conn.execute("PRAGMA user_version = 2")
        # future schema changes: add `if version < 3:` blocks here, never edit the earlier ones.

    def close(self) -> None:
        self.conn.close()

    # -- pseudonymous ledger ids ----------------------------------------------------------------
    def _ledger_secret(self) -> bytes:
        """A random key made once per install and kept in this database (so it is backed up with the
        history it protects). Without it, a ledger id cannot be linked back to a phone and name.

        A database that already holds history from before this key existed keeps its ids as they
        are (an empty key), so nothing that was sent is ever forgotten and sent again."""
        row = self.conn.execute("SELECT value FROM meta WHERE key='ledger_secret'").fetchone()
        if row is None:
            if self.conn.execute("SELECT 1 FROM sends WHERE customer_id LIKE 'L%' LIMIT 1").fetchone():
                # hashed history without its key: a new key would forget every send and repeat them all
                raise RuntimeError("state.db has send history but its ledger key is missing: restore it from backup")
            has_history = self.conn.execute("SELECT 1 FROM sends LIMIT 1").fetchone() is not None
            value = "" if has_history else secrets.token_hex(32)
            with self.conn:
                self.conn.execute("INSERT INTO meta VALUES ('ledger_secret', ?)", (value,))
            return value.encode()
        return row["value"].encode()

    def ledger_id(self, customer_key: str) -> str:
        """The id stored for a customer: a keyed hash, never the customer's own key."""
        if not self._secret:
            return customer_key                       # legacy database: ids unchanged
        return "L" + hmac.new(self._secret, customer_key.encode("utf-8"), hashlib.sha256).hexdigest()[:24]

    def tag(self, kind: str, value: str) -> str:
        """A keyed hash of a name or number alone. '' in a legacy database: without a key it could be guessed."""
        return self.ledger_id(f"{kind}|{value}") if self._secret else ""

    # -- meta -----------------------------------------------------------------------------
    def baseline(self, today: date) -> date:
        """The day the software first ran. Nothing due before it is ever sent."""
        row = self.conn.execute("SELECT value FROM meta WHERE key='start_date'").fetchone()
        if row:
            return date.fromisoformat(row["value"])
        with self.conn:
            self.conn.execute("INSERT INTO meta VALUES ('start_date', ?)", (today.isoformat(),))
        return today

    def meta(self, key: str) -> str | None:
        row = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row else None

    def set_meta(self, key: str, value: str) -> None:
        with self.conn:
            self.conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, value))

    def has_sent(self) -> bool:
        """True once any message has really been sent (or confirmed as sent)."""
        return self.conn.execute("SELECT 1 FROM sends WHERE status='sent' LIMIT 1").fetchone() is not None

    def day_counts(self, day: str) -> Counter:
        """Status -> number of messages claimed on `day` (for the daily summary)."""
        return Counter({r["status"]: r["n"] for r in self.conn.execute(
            "SELECT status, COUNT(*) AS n FROM sends WHERE day=? GROUP BY status", (day,))})

    # -- once-only ledger -------------------------------------------------------------------
    def claim(self, customer_id: str, rule_id: str, period_key: str, due: date,
              day: str, now: datetime, name_tag: str = "", phone_tag: str = "") -> int | None:
        """Reserve the right to send. Returns the row id, or None if already claimed/sent."""
        try:
            with self.conn:
                cur = self.conn.execute(
                    "INSERT INTO sends (customer_id, rule_id, period_key, due_date, day, status, "
                    "created_at, updated_at, name_tag, phone_tag) VALUES (?,?,?,?,?, 'pending', ?, ?, ?, ?)",
                    (customer_id, rule_id, period_key, due.isoformat(), day, _ts(now), _ts(now), name_tag, phone_tag))
            return cur.lastrowid
        except sqlite3.IntegrityError:
            return None

    def finish(self, row_id: int, status: str, detail: str, now: datetime) -> None:
        with self.conn:
            self.conn.execute("UPDATE sends SET status=?, detail=?, updated_at=? WHERE id=?",
                              (status, detail[:300], _ts(now), row_id))

    def state(self) -> tuple[set[tuple[str, str, str]], Counter]:
        """(keys that must never be sent again, failed-attempt counts per key)."""
        blocked: set[tuple[str, str, str]] = set()
        failures: Counter = Counter()
        for r in self.conn.execute("SELECT customer_id, rule_id, period_key, status FROM sends"):
            key = (r["customer_id"], r["rule_id"], r["period_key"])
            if r["status"] in BLOCKING:
                blocked.add(key)
            else:
                failures[key] += 1
        return blocked, failures

    def claimed(self) -> list[sqlite3.Row]:
        """Every message that must never be sent again, with the tags of who got it."""
        marks = ",".join("?" * len(BLOCKING))
        return self.conn.execute("SELECT customer_id, rule_id, period_key, name_tag, phone_tag FROM sends "
                                 f"WHERE status IN ({marks})", BLOCKING).fetchall()

    def count_claims(self, day: str, rule_id: str | None = None) -> int:
        """Messages claimed on `day`, of one rule or (default) of all."""
        marks = ",".join("?" * len(BLOCKING))
        return self.conn.execute(f"SELECT COUNT(*) FROM sends WHERE day=? AND status IN ({marks}) "
                                 "AND (? IS NULL OR rule_id=?)", (day, *BLOCKING, rule_id, rule_id)).fetchone()[0]

    # -- recovery & manual resolution --------------------------------------------------------
    def recover_pending(self, now: datetime) -> int:
        """At start-up: anything still 'pending' was interrupted. Never resend it blindly."""
        with self.conn:
            cur = self.conn.execute(
                "UPDATE sends SET status='uncertain', updated_at=?, "
                "detail='The app closed while sending. Check the WhatsApp chat.' WHERE status='pending'",
                (_ts(now),))
        return cur.rowcount

    def resolve(self, row_id: int, was_sent: bool, now: datetime) -> bool:
        """The client checked the chat and tells us what really happened."""
        status, detail = (("sent", "Confirmed as sent by you") if was_sent
                          else ("failed", "Marked as not sent by you; will be retried"))
        with self.conn:
            cur = self.conn.execute(
                "UPDATE sends SET status=?, detail=?, updated_at=? WHERE id=? AND status='uncertain'",
                (status, detail, _ts(now), row_id))
        return cur.rowcount == 1

    def recent(self, limit: int = 300) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM sends ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]

    def backup(self, folder: Path, day: date, keep: int = 7) -> Path | None:
        """One consistent copy per day (SQLite online backup), newest `keep` kept. The copy holds the
        ledger secret, so it stays in the app's private folder. None if today's copy already exists."""
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"state-{day.isoformat()}.db"
        if target.exists():
            return None
        for stale in folder.glob("state-*.tmp"):     # left by a copy interrupted on an earlier day
            stale.unlink(missing_ok=True)
        partial = target.with_suffix(".tmp")
        copy = sqlite3.connect(str(partial))
        try:
            self.conn.backup(copy)
        finally:
            copy.close()
        partial.replace(target)                  # a half-written copy never looks like a good one
        for old in sorted(folder.glob("state-*.db"))[:-keep]:
            old.unlink()
        return target

    def prune(self, keep_days: int, now: datetime) -> int:
        """Data retention: drop ledger rows older than `keep_days`."""
        cutoff = _ts(now - timedelta(days=keep_days))
        with self.conn:
            cur = self.conn.execute("DELETE FROM sends WHERE created_at < ?", (cutoff,))
        return cur.rowcount
