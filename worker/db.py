from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable, Sequence
from uuid import UUID, uuid4

import psycopg

from parsers.base import ParsedReceiptRecord, VALID_CYCLES

INSERT_PENDING_RECEIPT_SQL = """
INSERT INTO parsed_receipts (
    id,
    user_id,
    provider,
    item_name,
    amount,
    currency,
    billing_date,
    next_billing_date,
    gmail_message_id,
    raw_snippet,
    cycle,
    category,
    status,
    created_at
)
VALUES (
    %(id)s,
    %(user_id)s,
    %(provider)s,
    %(item_name)s,
    %(amount)s,
    %(currency)s,
    %(billing_date)s,
    %(next_billing_date)s,
    %(gmail_message_id)s,
    %(raw_snippet)s,
    %(cycle)s,
    %(category)s,
    %(status)s,
    %(created_at)s
)
ON CONFLICT (user_id, gmail_message_id, item_name) DO NOTHING
"""


@dataclass(frozen=True, slots=True)
class InsertBatchResult:
    inserted: int
    skipped: int


def build_insert_params(user_id: UUID, record: ParsedReceiptRecord) -> dict[str, object]:
    """Convert a ParsedReceiptRecord into snake_case parameters for parsed_receipts."""
    if record.cycle not in VALID_CYCLES:
        raise ValueError(f"Invalid cycle: {record.cycle}")

    currency = record.currency.strip()
    if not currency or len(currency) > 8:
        raise ValueError(f"Invalid currency length: {currency!r}")

    gmail_message_id = record.gmail_message_id.strip()
    if not gmail_message_id or len(gmail_message_id) > 128:
        raise ValueError(f"Invalid gmail_message_id length: {len(gmail_message_id)}")

    raw_snippet = record.raw_snippet
    if len(raw_snippet) > 1000:
        raw_snippet = f"{raw_snippet[:997]}..."

    return {
        "id": uuid4(),
        "user_id": user_id,
        "provider": record.provider[:32],
        "item_name": record.item_name[:120],
        "amount": record.amount,
        "currency": currency,
        "billing_date": record.billing_date,
        "next_billing_date": record.next_billing_date,
        "gmail_message_id": gmail_message_id,
        "raw_snippet": raw_snippet,
        "cycle": record.cycle,
        "category": record.category[:32] if record.category else None,
        "status": "pending",
        "created_at": datetime.now(timezone.utc),
    }


def insert_pending_receipts_batch(
    database_url: str,
    user_id: UUID,
    records: Iterable[ParsedReceiptRecord],
) -> InsertBatchResult:
    """Insert pending receipts with per-row savepoints so one bad row never aborts the batch."""
    record_list: Sequence[ParsedReceiptRecord] = list(records)
    if not record_list:
        return InsertBatchResult(inserted=0, skipped=0)

    inserted = 0
    skipped = 0
    with psycopg.connect(database_url) as conn:
        for record in record_list:
            try:
                row = build_insert_params(user_id, record)
                with conn.transaction():
                    with conn.cursor() as cur:
                        cur.execute(INSERT_PENDING_RECEIPT_SQL, row)
                        if cur.rowcount == 1:
                            inserted += 1
                        else:
                            skipped += 1
            except (psycopg.Error, ValueError):
                skipped += 1
        conn.commit()
    return InsertBatchResult(inserted=inserted, skipped=skipped)


def insert_pending_receipts(
    database_url: str,
    user_id: UUID,
    records: Iterable[ParsedReceiptRecord],
) -> int:
    """Insert pending receipts into parsed_receipts and return newly inserted row count."""
    return insert_pending_receipts_batch(database_url, user_id, records).inserted
