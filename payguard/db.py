"""SQLite database management with WAL, STRICT tables, per-connection FKs, and BEGIN IMMEDIATE."""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from payguard.clock import Clock

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def connect_db(db_path: Path, *, busy_timeout_ms: int = 30000, init_wal: bool = False) -> sqlite3.Connection:
    """Open a configured SQLite connection with foreign_keys=ON, busy_timeout, and synchronous=FULL.

    Set WAL mode once during schema initialization (init_wal=True) rather than on every
    concurrent worker connection so opening connections never contends on the header write lock.
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(
        str(db_path),
        timeout=busy_timeout_ms / 1000.0,
        isolation_level=None,  # explicit transaction control
        check_same_thread=False,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(f"PRAGMA busy_timeout = {int(busy_timeout_ms)}")
    if init_wal:
        conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = FULL")
    return conn


@contextmanager
def immediate_tx(conn: sqlite3.Connection, *, max_retries: int = 20) -> Iterator[sqlite3.Connection]:
    """Run a short atomic write transaction using BEGIN IMMEDIATE with bounded busy retry & rollback."""
    for attempt in range(max_retries):
        try:
            conn.execute("BEGIN IMMEDIATE")
            break
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc).lower() and "busy" not in str(exc).lower():
                raise
            if attempt == max_retries - 1:
                raise
            time.sleep(min(0.01 * (1.5**attempt), 0.25))
    try:
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def apply_migrations(conn: sqlite3.Connection, clock: Clock) -> list[int]:
    """Apply versioned SQL migrations idempotently and verify foreign keys."""
    ver = sqlite3.sqlite_version_info
    if ver < (3, 37, 0):
        raise RuntimeError(f"SQLite >= 3.37.0 required for STRICT tables, got {sqlite3.sqlite_version}")
    conn.execute("PRAGMA journal_mode = WAL")

    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at INTEGER NOT NULL) STRICT"
    )
    applied = {
        int(row["version"])
        for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
    }
    newly_applied: list[int] = []

    migration_files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    for path in migration_files:
        prefix = path.name.split("_", 1)[0]
        if not prefix.isdigit():
            continue
        version = int(prefix)
        if version in applied:
            continue
        sql_text = path.read_text(encoding="utf-8")
        disable_fks = "pragma:foreign_keys=off" in sql_text.lower()
        if disable_fks:
            conn.execute("PRAGMA foreign_keys = OFF")
        try:
            # Run each statement cleanly inside a transaction.
            with immediate_tx(conn):
                for statement in _split_sql(sql_text):
                    conn.execute(statement)
                conn.execute(
                    "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                    (version, clock.now_ts()),
                )
                fk_issues = conn.execute("PRAGMA foreign_key_check").fetchall()
                if fk_issues:
                    raise RuntimeError(f"Foreign key check failed after migration {version}: {fk_issues}")
        finally:
            if disable_fks:
                conn.execute("PRAGMA foreign_keys = ON")
        newly_applied.append(version)
    return newly_applied


def _split_sql(sql_text: str) -> list[str]:
    statements: list[str] = []
    buf: list[str] = []
    for line in sql_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("--") or not stripped:
            continue
        buf.append(line)
        if stripped.endswith(";"):
            stmt = "\n".join(buf).strip()
            if stmt:
                statements.append(stmt)
            buf.clear()
    leftover = "\n".join(buf).strip()
    if leftover:
        statements.append(leftover)
    return statements
