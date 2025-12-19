from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path

from fxr.db import connect, init_db, set_subscriptions, upsert_customer
from fxr.ulid import new_customer_id


def main() -> None:
    ap = argparse.ArgumentParser(description="Seed a customer into SQLite (POC).")
    ap.add_argument("--db", default="./data/app.sqlite", help="SQLite path")
    ap.add_argument("--email", required=True, help="Customer email (unique)")
    ap.add_argument("--customer-id", default="", help="Optional explicit customer_id (else generated)")
    ap.add_argument("--pairs", default="EURUSD,GBPJPY,EURGBP", help="Comma-separated pair codes")
    args = ap.parse_args()

    customer_id = args.customer_id.strip() or new_customer_id()
    created_utc = datetime.now(timezone.utc).isoformat(timespec="seconds")

    conn = connect(Path(args.db))
    init_db(conn)
    upsert_customer(conn, customer_id=customer_id, email=args.email.strip(), created_utc=created_utc, active=True)
    set_subscriptions(
        conn,
        customer_id=customer_id,
        pair_codes=[p.strip() for p in args.pairs.split(",") if p.strip()],
        created_utc=created_utc,
    )
    print(customer_id)


if __name__ == "__main__":
    main()

