from __future__ import annotations

from datetime import date
import re

from .base import (
    ParsedReceiptRecord,
    build_snippet,
    extract_amount_and_currency,
    extract_date,
)

_SPOTIFY_KEYWORDS = re.compile(
    r"(spotify|收據|扣款|訂閱|premium|receipt|invoice|領収書|お支払い)",
    re.IGNORECASE,
)

_PLAN_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"(family|家庭|ファミリー)", "Spotify Family"),
    (r"(duo|雙人)", "Spotify Duo"),
    (r"(student|學生|学割)", "Spotify Student"),
    (r"(individual|個人|premium|スタンダード)", "Spotify Premium"),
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
    if "spotify" not in sender.lower() and "spotify" not in subject.lower():
        return []

    combined = f"{subject}\n{body}"
    if not _SPOTIFY_KEYWORDS.search(combined):
        return []

    amount_currency = extract_amount_and_currency(combined)
    if amount_currency is None:
        return []

    amount, currency = amount_currency
    billing_dt = extract_date(combined, fallback=received_date or date.today())
    if billing_dt is None:
        return []

    item_name = "Spotify"
    for pattern, label in _PLAN_PATTERNS:
        if re.search(pattern, combined, re.IGNORECASE):
            item_name = label
            break

    return [
        ParsedReceiptRecord(
            provider="spotify",
            item_name=item_name[:120],
            amount=amount,
            currency=currency,
            billing_date=billing_dt,
            gmail_message_id=gmail_message_id[:128],
            raw_snippet=build_snippet(subject, body),
            cycle="monthly",
            category="音樂",
            status="pending",
        )
    ]
