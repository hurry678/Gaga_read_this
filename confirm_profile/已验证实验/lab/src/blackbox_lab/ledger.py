from __future__ import annotations

import fcntl
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from .common import canonical, config, now


class BudgetExceeded(RuntimeError):
    pass


class Ledger:
    """Crash-persistent reservations with attempt-specific accounting views.

    A ``pending`` call may be in flight or may have been interrupted. A
    ``returned`` call has its response metadata but still waits for the platform
    bill. Both retain their full conservative reservation. ``uncertain`` calls
    also retain it and permanently block that attempt from issuing more requests.
    """

    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS limits(scope TEXT PRIMARY KEY, micro INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS calls(
              id TEXT PRIMARY KEY,
              attempt_id TEXT NOT NULL DEFAULT '',
              stage TEXT NOT NULL,
              run_id TEXT NOT NULL,
              purpose TEXT NOT NULL,
              model TEXT NOT NULL,
              reserved INTEGER NOT NULL,
              cost INTEGER,
              status TEXT NOT NULL,
              created_at TEXT NOT NULL,
              response_usage TEXT,
              billing TEXT,
              response_id TEXT,
              response_model TEXT);
            CREATE TABLE IF NOT EXISTS events(
              id INTEGER PRIMARY KEY, kind TEXT NOT NULL, data TEXT NOT NULL, created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS rate_slots(name TEXT PRIMARY KEY, next_at REAL NOT NULL);
            """)
            existing = {row[1] for row in c.execute("PRAGMA table_info(calls)")}
            for name, definition in {
                "attempt_id": "TEXT NOT NULL DEFAULT ''",
                "response_model": "TEXT",
            }.items():
                if name not in existing:
                    c.execute(f"ALTER TABLE calls ADD COLUMN {name} {definition}")
            c.execute("UPDATE calls SET attempt_id='legacy' WHERE attempt_id=''")
            for key, value in config()["budgets"].items():
                c.execute("INSERT OR IGNORE INTO limits VALUES(?,?)", (key, value))
                stored = c.execute("SELECT micro FROM limits WHERE scope=?", (key,)).fetchone()[0]
                if stored != value:
                    raise RuntimeError("Existing campaign budget cannot change silently")
        path.chmod(0o600)

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    @contextmanager
    def paid_request_lock(self):
        """Serialize all paid requests sharing this ledger across processes."""
        path = self.path.with_suffix(self.path.suffix + ".requests.lock")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as lock:
            path.chmod(0o600)
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    @staticmethod
    def _used(c, clause="", args=()):
        return c.execute(
            "SELECT COALESCE(SUM(CASE "
            "WHEN status IN ('settled','settled_uncertain') THEN cost ELSE reserved END),0) "
            "FROM calls" + clause,
            args,
        ).fetchone()[0]

    def reserve(self, stage, run_id, purpose, model, maximum, run_limit=None, attempt_id=""):
        if maximum <= 0:
            raise ValueError("Reservation must be positive")
        if not attempt_id:
            raise ValueError("A current attempt_id is required")
        identifier = uuid.uuid4().hex
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            if c.execute("SELECT 1 FROM events WHERE kind='reservation_overrun' LIMIT 1").fetchone():
                raise BudgetExceeded("Prior reservation overrun requires an audit")
            checks = [("total", "", ()), (stage, " WHERE stage=?", (stage,))]
            for scope, clause, args in checks:
                row = c.execute("SELECT micro FROM limits WHERE scope=?", (scope,)).fetchone()
                if row is None or self._used(c, clause, args) + maximum > row[0]:
                    raise BudgetExceeded(f"Budget exhausted: {scope}")
            if run_limit is not None:
                if self._used(c, " WHERE run_id=?", (run_id,)) + maximum > run_limit:
                    raise BudgetExceeded("Per-run budget exhausted")
            c.execute(
                "INSERT INTO calls(id,attempt_id,stage,run_id,purpose,model,reserved,cost,status,created_at) "
                "VALUES(?,?,?,?,?,?,?,NULL,'pending',?)",
                (identifier, attempt_id, stage, run_id, purpose, model, maximum, now()),
            )
        return identifier

    def uncertain(self, identifier, reason, response_id=None):
        with self.connect() as c:
            c.execute(
                "UPDATE calls SET status='uncertain', response_id=COALESCE(?,response_id) "
                "WHERE id=? AND status IN ('pending','returned','uncertain')",
                (response_id, identifier),
            )
            c.execute(
                "INSERT INTO events(kind,data,created_at) VALUES('uncertain',?,?)",
                (canonical({"call_id": identifier, "reason": reason}), now()),
            )

    def response_received(self, identifier, usage, response_id, response_model=None):
        with self.connect() as c:
            row = c.execute("SELECT status FROM calls WHERE id=?", (identifier,)).fetchone()
            if row is None:
                raise KeyError(identifier)
            if row["status"] == "pending":
                c.execute(
                    "UPDATE calls SET status='returned',response_usage=?,response_id=?,response_model=? "
                    "WHERE id=?",
                    (canonical(usage), response_id, response_model, identifier),
                )
            elif row["status"] == "returned":
                c.execute(
                    "UPDATE calls SET response_usage=?,response_id=?,response_model=? WHERE id=?",
                    (canonical(usage), response_id, response_model, identifier),
                )
            else:
                raise RuntimeError("Response cannot be attached to call in state " + row["status"])

    def event(self, kind, value):
        with self.connect() as c:
            c.execute(
                "INSERT INTO events(kind,data,created_at) VALUES(?,?,?)",
                (kind, canonical(value), now()),
            )

    def usage_slot(self):
        """Share the provider's one-usage-query-per-second limit across processes."""
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            current = time.time()
            row = c.execute("SELECT next_at FROM rate_slots WHERE name='usage'").fetchone()
            slot = max(current, row[0] if row else current)
            c.execute("INSERT OR REPLACE INTO rate_slots VALUES('usage',?)", (slot + 1.1,))
        if slot > current:
            time.sleep(slot - current)

    def settle(self, identifier, actual_micro, billing, usage=None, response_id=None, response_model=None):
        if isinstance(actual_micro, bool) or not isinstance(actual_micro, int) or actual_micro < 0:
            raise ValueError("Actual cost must be nonnegative integer micro-yuan")
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT * FROM calls WHERE id=?", (identifier,)).fetchone()
            if row is None:
                raise KeyError(identifier)
            if row["status"] in {"settled", "settled_uncertain"}:
                if row["cost"] != actual_micro or row["billing"] != canonical(billing):
                    raise RuntimeError("Conflicting settlement")
                return
            duplicate = c.execute(
                "SELECT id FROM calls WHERE json_extract(billing,'$.id')=? AND id!=?",
                (billing.get("id"), identifier),
            ).fetchone() if billing.get("id") else None
            if duplicate:
                raise RuntimeError("Billing record already assigned")
            final_status = "settled_uncertain" if row["status"] in {"pending", "uncertain"} else "settled"
            c.execute(
                "UPDATE calls SET cost=?,status=?,billing=?,"
                "response_usage=COALESCE(?,response_usage),response_id=COALESCE(?,response_id),"
                "response_model=COALESCE(?,response_model) WHERE id=?",
                (actual_micro, final_status, canonical(billing), canonical(usage) if usage is not None else None,
                 response_id, response_model, identifier),
            )
            if actual_micro > row["reserved"]:
                c.execute(
                    "INSERT INTO events(kind,data,created_at) VALUES('reservation_overrun',?,?)",
                    (canonical({"call_id": identifier}), now()),
                )
                c.commit()
                raise BudgetExceeded("Provider exceeded conservative reservation; live execution stopped")

    def unbilled(self, attempt_id):
        """Return request-order calls that have a bill still to reconcile."""
        with self.connect() as c:
            return [dict(row) for row in c.execute(
                "SELECT rowid AS local_rowid,* FROM calls "
                "WHERE attempt_id=? AND status IN ('pending','returned','uncertain') ORDER BY rowid",
                (attempt_id,),
            ).fetchall()]

    def blocking_uncertainty(self, attempt_id):
        with self.connect() as c:
            rows = c.execute(
                "SELECT id,status FROM calls WHERE attempt_id=? AND status IN ('pending','uncertain') "
                "ORDER BY rowid", (attempt_id,)
            ).fetchall()
            return [dict(row) for row in rows]

    def has_calls(self, attempt_id):
        with self.connect() as c:
            return c.execute("SELECT 1 FROM calls WHERE attempt_id=? LIMIT 1", (attempt_id,)).fetchone() is not None

    def snapshot(self, run_id=None, attempt_id=None):
        clauses, args = [], []
        if run_id is not None:
            clauses.append("run_id=?")
            args.append(run_id)
        if attempt_id is not None:
            clauses.append("attempt_id=?")
            args.append(attempt_id)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self.connect() as c:
            rows = c.execute("SELECT * FROM calls" + where, tuple(args)).fetchall()
            return {
                "calls": len(rows),
                "settled_micro": sum(r["cost"] or 0 for r in rows if r["status"] in {"settled", "settled_uncertain"}),
                "reserved_micro": sum(r["reserved"] for r in rows if r["status"] not in {"settled", "settled_uncertain"}),
                "unsettled_calls": sum(r["status"] not in {"settled", "settled_uncertain"} for r in rows),
                "uncertain_calls": sum(r["status"] in {"uncertain", "settled_uncertain"} for r in rows),
                "input_tokens": sum((__import__("json").loads(r["response_usage"] or "{}") or {}).get("prompt_tokens", 0) for r in rows),
                "output_tokens": sum((__import__("json").loads(r["response_usage"] or "{}") or {}).get("completion_tokens", 0) for r in rows),
            }

    def rows(self, run_id=None, attempt_id=None):
        clauses, args = [], []
        if run_id is not None:
            clauses.append("run_id=?")
            args.append(run_id)
        if attempt_id is not None:
            clauses.append("attempt_id=?")
            args.append(attempt_id)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with self.connect() as c:
            return [dict(r) for r in c.execute(
                "SELECT rowid AS local_rowid,* FROM calls" + where + " ORDER BY rowid",
                tuple(args),
            ).fetchall()]
