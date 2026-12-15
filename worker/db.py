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


@dataclass(frozen=True, slots=True)
class ActiveGmailToken:
    user_id: UUID
    encrypted_refresh_token: str
    access_token_expires_at: datetime | None


FETCH_ACTIVE_GMAIL_TOKENS_SQL = """
SELECT gt.user_id, gt.encrypted_refresh_token, gt.access_token_expires_at
FROM gmail_tokens gt
INNER JOIN "AspNetUsers" u ON u."Id" = gt.user_id
WHERE gt.status = 'active'
  AND LOWER(COALESCE(u."Email", '')) <> 'demo@subman.app'
ORDER BY gt.updated_at ASC
"""

UPDATE_REFRESHED_GMAIL_TOKEN_SQL = """
UPDATE gmail_tokens
SET encrypted_refresh_token = %(encrypted_refresh_token)s,
    access_token_expires_at = %(access_token_expires_at)s,
    updated_at = %(updated_at)s,
    last_error_code = NULL
WHERE user_id = %(user_id)s
"""

UPDATE_GMAIL_TOKEN_LAST_SCANNED_SQL = """
UPDATE gmail_tokens
SET last_scanned_at = %(last_scanned_at)s,
    updated_at = %(updated_at)s
WHERE user_id = %(user_id)s
"""

MARK_GMAIL_TOKEN_REVOKED_SQL = """
UPDATE gmail_tokens
SET status = 'revoked',
    last_error_code = %(error_code)s,
    updated_at = %(updated_at)s
WHERE user_id = %(user_id)s
"""


def fetch_active_gmail_tokens(database_url: str) -> list[ActiveGmailToken]:
    """Return active Gmail tokens excluding demo@subman.app."""
    tokens: list[ActiveGmailToken] = []
    with psycopg.connect(database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(FETCH_ACTIVE_GMAIL_TOKENS_SQL)
            for user_id_val, enc_rt, exp_at in cur.fetchall():
                uid = user_id_val if isinstance(user_id_val, UUID) else UUID(str(user_id_val))
                tokens.append(
                    ActiveGmailToken(
                        user_id=uid,
                        encrypted_refresh_token=str(enc_rt),
                        access_token_expires_at=exp_at,
                    )
                )
    return tokens


def update_refreshed_gmail_token(
    database_url: str,
    user_id: UUID,
    encrypted_refresh_token: str,
    access_token_expires_at: datetime | None,
) -> None:
    """Persist rotated/re-encrypted refresh token and access_token_expires_at immediately after refresh."""
    now = datetime.now(timezone.utc)
    with psycopg.connect(database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                UPDATE_REFRESHED_GMAIL_TOKEN_SQL,
                {
                    "user_id": user_id,
                    "encrypted_refresh_token": encrypted_refresh_token,
                    "access_token_expires_at": access_token_expires_at,
                    "updated_at": now,
                },
            )
        conn.commit()


def update_gmail_token_last_scanned(
    database_url: str,
    user_id: UUID,
    last_scanned_at: datetime,
) -> None:
    """Update last_scanned_at after a full scan/parse/insert succeeds."""
    now = datetime.now(timezone.utc)
    with psycopg.connect(database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                UPDATE_GMAIL_TOKEN_LAST_SCANNED_SQL,
                {
                    "user_id": user_id,
                    "last_scanned_at": last_scanned_at,
                    "updated_at": now,
                },
            )
        conn.commit()


def mark_gmail_token_revoked(
    database_url: str,
    user_id: UUID,
    error_code: str = "invalid_grant",
) -> None:
    now = datetime.now(timezone.utc)
    with psycopg.connect(database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                MARK_GMAIL_TOKEN_REVOKED_SQL,
                {
                    "user_id": user_id,
                    "error_code": error_code[:64],
                    "updated_at": now,
                },
            )
        conn.commit()
