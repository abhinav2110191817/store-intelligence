from __future__ import annotations

import argparse
import csv
from datetime import datetime
from pathlib import Path

from app.storage import init_db, upsert_pos


def main() -> None:
    parser = argparse.ArgumentParser(description="Load POS transactions into the local API database.")
    parser.add_argument("--csv", type=Path, default=Path("data/sample/pos_transactions.csv"))
    args = parser.parse_args()
    init_db()
    with args.csv.open("r", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            transaction_id = row.get("transaction_id") or row.get("invoice_number") or row.get("order_id")
            timestamp_raw = row.get("timestamp")
            if not timestamp_raw and row.get("order_date") and row.get("order_time"):
                timestamp_raw = f"{row['order_date']} {row['order_time']}"
                timestamp = datetime.strptime(timestamp_raw, "%d-%m-%Y %H:%M:%S")
            else:
                timestamp = datetime.fromisoformat(timestamp_raw)
            amount = float(row.get("basket_value_inr") or row.get("total_amount") or row.get("NMV") or 0)
            upsert_pos(row["store_id"] if row.get("store_id", "").startswith("STORE_") else "STORE_BLR_002", str(transaction_id), timestamp, amount)
    print(f"loaded POS rows from {args.csv}")


if __name__ == "__main__":
    main()
