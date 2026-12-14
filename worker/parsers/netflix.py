from __future__ import annotations

from datetime import date
import re

from .base import (
    ParsedReceiptRecord,
    build_snippet,
    extract_amount_and_currency,
    extract_date,
)

_NETFLIX_KEYWORDS = re.compile(
    r"(netflix|收據|扣款|帳單|membership|receipt|invoice|請求書|お支払い|領収書)",
    re.IGNORECASE,
)

_PLAN_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"(高級|premium|プレミアム)", "Netflix Premium"),
    (r"(標準|standard|スタンダード)", "Netflix Standard"),
    (r"(基本|basic|ベーシック)", "Netflix Basic"),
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
    if "netflix" not in sender.lower() and "netflix" not in subject.lower():
        return []

    combined = f"{subject}\n{body}"
    if not _NETFLIX_KEYWORDS.search(combined):
        return []

    amount_currency = extract_amount_and_currency(combined)
    if amount_currency is None:
        return []

    amount, currency = amount_currency
    billing_dt = extract_date(combined, fallback=received_date or date.today())
    if billing_dt is None:
        return []

    item_name = "Netflix"
    for pattern, label in _PLAN_PATTERNS:
        if re.search(pattern, combined, re.IGNORECASE):
            item_name = label
            break

    return [
        ParsedReceiptRecord(
            provider="netflix",
            item_name=item_name[:120],
            amount=amount,
            currency=currency,
            billing_date=billing_dt,
            gmail_message_id=gmail_message_id[:128],
            raw_snippet=build_snippet(subject, body),
            cycle="monthly",
            category="影音",
            status="pending",
        )
    ]
