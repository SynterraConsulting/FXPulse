from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS customers (
  id INTEGER PRIMARY KEY,
  customer_id TEXT NOT NULL UNIQUE,
  email TEXT NOT NULL UNIQUE,
  active INTEGER NOT NULL DEFAULT 1,
  created_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS subscriptions (
  id INTEGER PRIMARY KEY,
  customer_id TEXT NOT NULL,
  pair_code TEXT NOT NULL,
  active INTEGER NOT NULL DEFAULT 1,
  created_utc TEXT NOT NULL,
  UNIQUE(customer_id, pair_code),
  FOREIGN KEY(customer_id) REFERENCES customers(customer_id) ON DELETE CASCADE
);
"""


@dataclass(frozen=True)
class Customer:
    customer_id: str
    email: str
    active: bool


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)
    conn.commit()


def upsert_customer(
    conn: sqlite3.Connection,
    *,
    customer_id: str,
    email: str,
    created_utc: str,
    active: bool = True,
) -> None:
    conn.execute(
        """
        INSERT INTO customers(customer_id, email, active, created_utc)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(customer_id) DO UPDATE SET
          email=excluded.email,
          active=excluded.active
        """,
        (customer_id, email, 1 if active else 0, created_utc),
    )
    conn.commit()


def set_subscriptions(
    conn: sqlite3.Connection,
    *,
    customer_id: str,
    pair_codes: Iterable[str],
    created_utc: str,
) -> None:
    existing = {
        row["pair_code"]
        for row in conn.execute(
            "SELECT pair_code FROM subscriptions WHERE customer_id=? AND active=1",
            (customer_id,),
        ).fetchall()
    }
    desired = {p.upper().replace("/", "") for p in pair_codes}

    for pair_code in desired - existing:
        conn.execute(
            """
            INSERT OR IGNORE INTO subscriptions(customer_id, pair_code, active, created_utc)
            VALUES (?, ?, 1, ?)
            """,
            (customer_id, pair_code, created_utc),
        )

    for pair_code in existing - desired:
        conn.execute(
            "UPDATE subscriptions SET active=0 WHERE customer_id=? AND pair_code=?",
            (customer_id, pair_code),
        )

    conn.commit()


def get_customer(conn: sqlite3.Connection, *, customer_id: str) -> Optional[Customer]:
    row = conn.execute(
        "SELECT customer_id, email, active FROM customers WHERE customer_id=?",
        (customer_id,),
    ).fetchone()
    if not row:
        return None
    return Customer(customer_id=row["customer_id"], email=row["email"], active=bool(row["active"]))


def list_active_subscriptions(conn: sqlite3.Connection, *, customer_id: str) -> list[str]:
    rows = conn.execute(
        "SELECT pair_code FROM subscriptions WHERE customer_id=? AND active=1 ORDER BY pair_code",
        (customer_id,),
    ).fetchall()
    return [r["pair_code"] for r in rows]


def list_active_customers(conn: sqlite3.Connection) -> list[Customer]:
    rows = conn.execute(
        "SELECT customer_id, email, active FROM customers WHERE active=1 ORDER BY id",
    ).fetchall()
    return [Customer(customer_id=r["customer_id"], email=r["email"], active=bool(r["active"])) for r in rows]
