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

_NETFLIX_KEYWORDS = re.compile(
    r"(netflix|收據|扣款|帳單|membership|receipt|invoice|請求書|お支払い|領収書)",
    re.IGNORECASE,
)


def parse_netflix_email(
    *,
    sender: str,
    subject: str,
    body: str,
    gmail_message_id: str,
    received_date: date | None = None,
) -> list[ParsedReceiptRecord]:
    """Parse a Netflix billing/receipt email (TW/EN/JP) into pending records."""
    clean_subject = html_to_text(subject)
    clean_body = html_to_text(body)
    if "netflix" not in sender.lower() and "netflix" not in clean_subject.lower():
        return []

    combined = f"{clean_subject}\n{clean_body}"
    if not _NETFLIX_KEYWORDS.search(combined):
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
                provider="netflix",
                item_name="Netflix",
                amount=amount,
                currency=currency,
                billing_date=billing_dt,
                next_billing_date=next_billing_dt,
                gmail_message_id=gmail_message_id.strip(),
                raw_snippet=build_snippet(clean_subject, clean_body),
                cycle="monthly",
                category="影音",
                status="pending",
            )
        ]
    except ValueError:
        return []
