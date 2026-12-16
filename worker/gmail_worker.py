from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date, datetime, timezone
import json
import logging
import os
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx

from crypto import decrypt_refresh_token, encrypt_refresh_token
from db import (
    fetch_active_gmail_tokens,
    insert_pending_receipts_batch,
    mark_gmail_token_revoked,
    update_gmail_token_last_scanned,
    update_refreshed_gmail_token,
)
from gmail_client import InvalidGrantError, fetch_five_provider_messages, refresh_access_token
from parsers import ParsedReceiptRecord, parse_email_by_sender

logger = logging.getLogger(__name__)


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


def process_messages_with_stats(messages: list[Any]) -> tuple[list[ParsedReceiptRecord], int]:
    """Parse raw email payloads into normalized pending receipt records, counting malformed items."""
    parsed: list[ParsedReceiptRecord] = []
    bad_messages = 0
    if not isinstance(messages, list):
        return parsed, bad_messages

    for msg in messages:
        if not isinstance(msg, dict):
            bad_messages += 1
            logger.warning("Skipping non-dict Gmail message item error_type=TypeError")
            continue
        msg_id = str(msg.get("gmail_message_id") or "")
        received_dt = _parse_optional_iso_date(msg.get("received_date"))
        try:
            records = parse_email_by_sender(
                sender=str(msg.get("sender") or ""),
                subject=str(msg.get("subject") or ""),
                body=str(msg.get("body") or ""),
                gmail_message_id=msg_id,
                received_date=received_dt,
            )
            parsed.extend(records)
        except Exception as exc:
            bad_messages += 1
            logger.warning(
                "Skipping unparseable Gmail message_id=%s error_type=%s",
                msg_id,
                type(exc).__name__,
            )
            continue
    return _dedup_batch_records(parsed), bad_messages


def process_messages(messages: list[Any]) -> list[ParsedReceiptRecord]:
    """Parse raw email payloads into normalized pending receipt records, skipping malformed items."""
    records, _ = process_messages_with_stats(messages)
    return records


@dataclass(frozen=True, slots=True)
class GmailScanSummary:
    scanned_users: int
    revoked_users: int
    failed_users: int
    inserted_receipts: int
    skipped_receipts: int
    bad_messages: int = 0


def scan_all_active_users(
    *,
    database_url: str,
    encryption_key_b64: str,
    client_id: str,
    client_secret: str,
    http_client: httpx.Client | None = None,
) -> GmailScanSummary:
    """Scan Gmail for all active non-demo users with per-user failure isolation."""
    active_tokens = fetch_active_gmail_tokens(database_url)
    scanned_users = 0
    revoked_users = 0
    failed_users = 0
    inserted_receipts = 0
    skipped_receipts = 0
    bad_messages = 0

    for token_row in active_tokens:
        try:
            refresh_token = decrypt_refresh_token(
                token_row.encrypted_refresh_token,
                token_row.user_id,
                encryption_key_b64,
            )
            refreshed = refresh_access_token(
                client_id=client_id,
                client_secret=client_secret,
                refresh_token=refresh_token,
                http_client=http_client,
            )
            effective_rt = refreshed.refresh_token or refresh_token
            re_encrypted_rt = encrypt_refresh_token(
                effective_rt,
                token_row.user_id,
                encryption_key_b64,
            )
            update_refreshed_gmail_token(
                database_url=database_url,
                user_id=token_row.user_id,
                encrypted_refresh_token=re_encrypted_rt,
                access_token_expires_at=refreshed.access_token_expires_at,
            )

            fetch_result = fetch_five_provider_messages(
                access_token=refreshed.access_token,
                max_per_provider=100,
                http_client=http_client,
            )
            records, parse_bad = process_messages_with_stats(fetch_result.messages)
            user_bad = fetch_result.bad_messages + parse_bad
            bad_messages += user_bad

            batch_result = insert_pending_receipts_batch(
                database_url,
                token_row.user_id,
                records,
            )

            scan_time = datetime.now(timezone.utc)
            update_gmail_token_last_scanned(
                database_url=database_url,
                user_id=token_row.user_id,
                last_scanned_at=scan_time,
            )

            scanned_users += 1
            inserted_receipts += batch_result.inserted
            skipped_receipts += batch_result.skipped
            logger.info(
                "Scanned user_id=%s messages=%d parsed=%d inserted=%d skipped=%d bad_messages=%d",
                token_row.user_id,
                len(fetch_result.messages),
                len(records),
                batch_result.inserted,
                batch_result.skipped,
                user_bad,
            )
        except InvalidGrantError:
            mark_gmail_token_revoked(database_url, token_row.user_id, "invalid_grant")
            revoked_users += 1
            logger.warning("Marked user_id=%s gmail_token revoked (invalid_grant)", token_row.user_id)
        except Exception as exc:
            failed_users += 1
            logger.error(
                "Failed scanning user_id=%s error_type=%s",
                token_row.user_id,
                type(exc).__name__,
            )

    return GmailScanSummary(
        scanned_users=scanned_users,
        revoked_users=revoked_users,
        failed_users=failed_users,
        inserted_receipts=inserted_receipts,
        skipped_receipts=skipped_receipts,
        bad_messages=bad_messages,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Subscription Manager Gmail receipt worker (CLI/Cron only, no HTTP API)."
    )
    parser.add_argument(
        "--scan-gmail",
        action="store_true",
        help="Scan Gmail for all active users in gmail_tokens.",
    )
    parser.add_argument(
        "--user-id",
        required=False,
        help="Target user UUID in Subscription Manager (required with --input-json).",
    )
    parser.add_argument(
        "--input-json",
        type=Path,
        required=False,
        help="Path to JSON file containing email message objects.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Parse messages and print summary without writing to PostgreSQL.",
    )
    args = parser.parse_args(argv)

    if args.scan_gmail:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        )
        logging.getLogger("httpx").setLevel(logging.WARNING)
        logging.getLogger("httpcore").setLevel(logging.WARNING)
        database_url = os.environ.get("DATABASE_URL")
        encryption_key = os.environ.get("GMAIL_TOKEN_ENCRYPTION_KEY")
        client_id = os.environ.get("GOOGLE_OAUTH_CLIENT_ID")
        client_secret = os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET")
        if not database_url or not encryption_key or not client_id or not client_secret:
            raise RuntimeError(
                "DATABASE_URL, GMAIL_TOKEN_ENCRYPTION_KEY, GOOGLE_OAUTH_CLIENT_ID, and GOOGLE_OAUTH_CLIENT_SECRET are required for --scan-gmail."
            )
        summary = scan_all_active_users(
            database_url=database_url,
            encryption_key_b64=encryption_key,
            client_id=client_id,
            client_secret=client_secret,
        )
        print(
            f"Gmail scan complete: scanned={summary.scanned_users}, revoked={summary.revoked_users}, "
            f"failed={summary.failed_users}, inserted={summary.inserted_receipts}, "
            f"skipped={summary.skipped_receipts}, bad_messages={summary.bad_messages}."
        )
        if summary.failed_users > 0 and summary.scanned_users == 0:
            return 1
        return 0

    if not args.user_id or not args.input_json:
        parser.error("Provide --scan-gmail, or both --user-id and --input-json.")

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
