from __future__ import annotations

import argparse
from datetime import date
import json
import os
from pathlib import Path
from typing import Any
from uuid import UUID

from db import insert_pending_receipts_batch
from parsers import ParsedReceiptRecord, parse_email_by_sender


def _parse_optional_iso_date(raw: Any) -> date | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return date.fromisoformat(raw.strip())
    except ValueError:
        return None


def _dedup_batch_records(records: list[ParsedReceiptRecord]) -> list[ParsedReceiptRecord]:
    """Deduplicate overlaps only within the same provider and same email (gmail_message_id)."""
    seen: set[tuple[str, str, str, object, object]] = set()
    unique: list[ParsedReceiptRecord] = []
    for rec in records:
        key = (
            rec.provider.strip().lower(),
            rec.gmail_message_id.strip(),
            rec.item_name.strip().lower(),
            rec.amount,
            rec.billing_date,
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(rec)
    return unique


def process_messages(messages: list[Any]) -> list[ParsedReceiptRecord]:
    """Parse raw email payloads into normalized pending receipt records, skipping malformed items."""
    parsed: list[ParsedReceiptRecord] = []
    if not isinstance(messages, list):
        return parsed

    for msg in messages:
        if not isinstance(msg, dict):
            continue
        received_dt = _parse_optional_iso_date(msg.get("received_date"))
        try:
            records = parse_email_by_sender(
                sender=str(msg.get("sender") or ""),
                subject=str(msg.get("subject") or ""),
                body=str(msg.get("body") or ""),
                gmail_message_id=str(msg.get("gmail_message_id") or ""),
                received_date=received_dt,
            )
            parsed.extend(records)
        except Exception:
            continue
    return _dedup_batch_records(parsed)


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

    result = insert_pending_receipts_batch(database_url, user_id, records)
    print(
        f"Parsed {len(records)} receipt(s), inserted {result.inserted} new pending row(s), "
        f"skipped {result.skipped}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
