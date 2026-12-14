from __future__ import annotations

import argparse
from datetime import date
import json
import os
from pathlib import Path
from typing import Any
from uuid import UUID

from db import insert_pending_receipts
from parsers import ParsedReceiptRecord, parse_email_by_sender


def process_messages(messages: list[dict[str, Any]]) -> list[ParsedReceiptRecord]:
    """Parse raw email payloads into normalized pending receipt records."""
    parsed: list[ParsedReceiptRecord] = []
    for msg in messages:
        received_raw = msg.get("received_date")
        received_dt = date.fromisoformat(received_raw) if isinstance(received_raw, str) and received_raw else None
        records = parse_email_by_sender(
            sender=str(msg.get("sender", "")),
            subject=str(msg.get("subject", "")),
            body=str(msg.get("body", "")),
            gmail_message_id=str(msg.get("gmail_message_id", "")),
            received_date=received_dt,
        )
        parsed.extend(records)
    return parsed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Subscription Manager Gmail receipt worker (CLI/Cron only, no HTTP API)."
    )
    parser.add_argument(
        "--user-id",
        required=True,
        help="Target user UUID in Subscription Manager.",
    )
    parser.add_argument(
        "--input-json",
        type=Path,
        required=True,
        help="Path to JSON file containing email message objects.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Parse messages and print summary without writing to PostgreSQL.",
    )
    args = parser.parse_args(argv)

    user_id = UUID(args.user_id)
    payload = json.loads(args.input_json.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise ValueError("Input JSON must be a list of email message objects.")

    records = process_messages(payload)
    if args.dry_run:
        print(f"Parsed {len(records)} pending receipt(s) for user {user_id}.")
        return 0

    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL environment variable is required when not using --dry-run.")

    inserted = insert_pending_receipts(database_url, user_id, records)
    print(f"Parsed {len(records)} receipt(s), inserted {inserted} new pending row(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
