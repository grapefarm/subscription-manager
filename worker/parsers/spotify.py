from __future__ import annotations

from datetime import date
import re

from .base import (
    ParsedReceiptRecord,
    build_snippet,
    extract_amount_and_currency,
    extract_billing_dates,
    html_to_text,
)

_SPOTIFY_KEYWORDS = re.compile(
    r"(spotify|收據|扣款|訂閱|premium|receipt|invoice|領収書|お支払い)",
    re.IGNORECASE,
)


def parse_spotify_email(
    *,
    sender: str,
    subject: str,
    body: str,
    gmail_message_id: str,
    received_date: date | None = None,
) -> list[ParsedReceiptRecord]:
    """Parse a Spotify billing/receipt email (TW/EN/JP) into pending records."""
    clean_subject = html_to_text(subject)
    clean_body = html_to_text(body)
    if "spotify" not in sender.lower() and "spotify" not in clean_subject.lower():
        return []

    combined = f"{clean_subject}\n{clean_body}"
    if not _SPOTIFY_KEYWORDS.search(combined):
        return []

    amount_currency = extract_amount_and_currency(combined, subject=clean_subject)
    if amount_currency is None:
        return []

    amount, currency = amount_currency
    billing_dt, next_billing_dt = extract_billing_dates(combined, fallback=received_date)
    if billing_dt is None:
        return []

    try:
        return [
            ParsedReceiptRecord(
                provider="spotify",
                item_name="Spotify",
                amount=amount,
                currency=currency,
                billing_date=billing_dt,
                next_billing_date=next_billing_dt,
                gmail_message_id=gmail_message_id.strip(),
                raw_snippet=build_snippet(clean_subject, clean_body),
                cycle="monthly",
                category="音樂",
                status="pending",
            )
        ]
    except ValueError:
        return []
