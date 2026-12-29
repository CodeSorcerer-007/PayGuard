"""Private transactional mock bank ledger inside SQLite (never exposed directly over HTTP)."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass

from payguard.clock import ist_day_key
from payguard.crypto import random_id_hex


class LedgerError(RuntimeError):
    """Raised when an atomic ledger constraint fails."""


@dataclass(frozen=True)
class DebitResult:
    ledger_ref: str
    balance_before_paise: int
    balance_after_paise: int
    ist_day: str
    committed_at: int


class MockBankLedger:
    """Private mock bank using conditional SQLite updates inside the caller's BEGIN IMMEDIATE tx."""

    def __init__(self, *, fault_hook: Callable[[str], None] | None = None) -> None:
        self._fault_hook = fault_hook

    def set_fault_hook(self, hook: Callable[[str], None] | None) -> None:
        """Test-only hook to simulate mid-commit failures and prove rollback atomicity."""
        self._fault_hook = hook

    def execute_debit_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        tx_id: str,
        quote_id: str,
        owner_id: str,
        permission_id: str,
        seller_id: str,
        destination_ref: str,
        mock_account_id: str,
        amount_paise: int,
        committed_at: int,
    ) -> DebitResult:
        """Conditionally consume permission allowance, mark quote paid, debit balance, insert ledger entry.

        MUST be called inside an active BEGIN IMMEDIATE transaction. Checks every rowcount.
        """
        if isinstance(amount_paise, bool) or not isinstance(amount_paise, int) or amount_paise <= 0:
            raise LedgerError("Invalid debit amount_paise.")

        # 1. Conditionally consume permission allowance and 1 use.
        perm_cur = conn.execute(
            """
            UPDATE permissions
            SET spent_paise = spent_paise + ?,
                used_count = used_count + 1,
                status = CASE
                    WHEN (used_count + 1 >= signed_uses) OR (spent_paise + ? >= signed_amount_paise)
                    THEN 'EXHAUSTED'
                    ELSE 'ACTIVE'
                END
            WHERE permission_id = ?
              AND owner_id = ?
              AND status = 'ACTIVE'
              AND used_count < signed_uses
              AND spent_paise + ? <= signed_amount_paise
              AND expires_at > ?
            """,
            (amount_paise, amount_paise, permission_id, owner_id, amount_paise, committed_at),
        )
        if perm_cur.rowcount != 1:
            raise LedgerError("Permission could not be atomically consumed.")

        # 2. Mark quote paid conditionally (prevents duplicate payment of same signed quote).
        q_cur = conn.execute(
            "UPDATE quotes SET is_paid = 1 WHERE quote_id = ? AND is_paid = 0",
            (quote_id,),
        )
        if q_cur.rowcount != 1:
            raise LedgerError("Quote was already marked paid.")

        # 3. Read current balance and conditionally debit.
        row = conn.execute(
            "SELECT balance_paise FROM owner_state WHERE owner_id = ?",
            (owner_id,),
        ).fetchone()
        if row is None:
            raise LedgerError(f"Owner not found: {owner_id}")
        bal_before = int(row["balance_paise"])
        bal_after = bal_before - amount_paise
        if bal_after < 0:
            raise LedgerError("Insufficient simulated balance.")

        bal_cur = conn.execute(
            """
            UPDATE owner_state
            SET balance_paise = balance_paise - ?, updated_at = ?
            WHERE owner_id = ? AND balance_paise >= ?
            """,
            (amount_paise, committed_at, owner_id, amount_paise),
        )
        if bal_cur.rowcount != 1:
            raise LedgerError("Atomic balance debit failed (insufficient funds).")

        if self._fault_hook:
            self._fault_hook("after_balance_update")

        # 4. Insert immutable ledger entry.
        ledger_ref = f"LDG-{random_id_hex()[:12].upper()}"
        day_key = ist_day_key(committed_at)
        conn.execute(
            """
            INSERT INTO ledger_entries (
                ledger_ref, tx_id, quote_id, owner_id, permission_id,
                seller_id, destination_ref, mock_account_id, amount_paise,
                currency, balance_before_paise, balance_after_paise,
                ist_day, committed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'INR', ?, ?, ?, ?)
            """,
            (
                ledger_ref,
                tx_id,
                quote_id,
                owner_id,
                permission_id,
                seller_id,
                destination_ref,
                mock_account_id,
                amount_paise,
                bal_before,
                bal_after,
                day_key,
                committed_at,
            ),
        )

        if self._fault_hook:
            self._fault_hook("before_commit")

        return DebitResult(
            ledger_ref=ledger_ref,
            balance_before_paise=bal_before,
            balance_after_paise=bal_after,
            ist_day=day_key,
            committed_at=committed_at,
        )


def check_balance_invariant(conn: sqlite3.Connection, owner_id: str) -> dict[str, int | bool]:
    """Verify starting_balance - sum(committed debits) == current balance."""
    owner = conn.execute(
        "SELECT starting_balance_paise, balance_paise FROM owner_state WHERE owner_id = ?",
        (owner_id,),
    ).fetchone()
    if owner is None:
        raise LedgerError(f"Owner not found: {owner_id}")
    starting = int(owner["starting_balance_paise"])
    ending = int(owner["balance_paise"])
    debit_sum = int(
        conn.execute(
            "SELECT COALESCE(SUM(amount_paise), 0) AS s FROM ledger_entries WHERE owner_id = ?",
            (owner_id,),
        ).fetchone()["s"]
    )
    debit_count = int(
        conn.execute(
            "SELECT COUNT(*) AS c FROM ledger_entries WHERE owner_id = ?",
            (owner_id,),
        ).fetchone()["c"]
    )
    perm_spent_sum = int(
        conn.execute(
            "SELECT COALESCE(SUM(spent_paise), 0) AS s FROM permissions WHERE owner_id = ?",
            (owner_id,),
        ).fetchone()["s"]
    )
    perm_uses_sum = int(
        conn.execute(
            "SELECT COALESCE(SUM(used_count), 0) AS s FROM permissions WHERE owner_id = ?",
            (owner_id,),
        ).fetchone()["s"]
    )
    return {
        "starting_balance_paise": starting,
        "ending_balance_paise": ending,
        "ledger_debit_sum_paise": debit_sum,
        "ledger_debit_count": debit_count,
        "permission_spent_sum_paise": perm_spent_sum,
        "permission_used_count_sum": perm_uses_sum,
        "balance_invariant_ok": (starting - debit_sum == ending),
        "permission_sync_ok": (perm_spent_sum == debit_sum and perm_uses_sum == debit_count),
    }
