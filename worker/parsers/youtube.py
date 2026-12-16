from __future__ import annotations

from datetime import date
import re

from .base import (
    ParsedReceiptRecord,
    build_snippet,
    extract_amount_and_currency,
    extract_billing_dates,
    extract_cycle,
    html_to_text,
)

_YOUTUBE_KEYWORDS = re.compile(
    r"(youtube|收據|扣款|帳單|membership|receipt|invoice|請求書|お支払い|領収書)",
    re.IGNORECASE,
)
_ITEM_LINE_RE = re.compile(
    r"(?:item|品項|項目|訂閱項目|subscription|plan|方案)\s*[:：]\s*"
    r"(YouTube\s+TV|YouTube\s+Kids|YouTube\s+Music(?:\s+Premium)?|"
    r"YouTube(?:\s+Premium(?:\s+(?:Family|Lite|Student))?)?)",
    re.IGNORECASE,
)


def _infer_youtube_service(clean_subject: str, clean_body: str) -> tuple[str, str]:
    candidates = [clean_subject]
    candidates.extend(m.group(1) for m in _ITEM_LINE_RE.finditer(clean_body))
    for text in candidates:
        if re.search(r"youtube\s+tv", text, re.IGNORECASE):
            return "YouTube TV", "影音"
        if re.search(r"youtube\s+kids", text, re.IGNORECASE):
            return "YouTube Kids", "影音"
        if re.search(r"youtube\s+music", text, re.IGNORECASE):
            return "YouTube Music", "音樂"
    return "YouTube", "影音"


def parse_youtube_email(
    *,
    sender: str,
    subject: str,
    body: str,
    gmail_message_id: str,
    received_date: date | None = None,
) -> list[ParsedReceiptRecord]:
    """Parse a YouTube Premium / YouTube Music receipt email (TW/EN/JP)."""
    clean_subject = html_to_text(subject)
    clean_body = html_to_text(body)
    combined = f"{clean_subject}\n{clean_body}"

    if "youtube" not in sender.lower() and "youtube" not in combined.lower():
        return []
    if not _YOUTUBE_KEYWORDS.search(combined):
        return []

    amount_currency = extract_amount_and_currency(combined, subject=clean_subject)
    if amount_currency is None:
        return []

    amount, currency = amount_currency
    billing_dt, next_billing_dt = extract_billing_dates(combined, fallback=received_date)
    if billing_dt is None:
        return []

    item_name, category = _infer_youtube_service(clean_subject, clean_body)
    cycle = extract_cycle(combined, default="monthly")

    try:
        return [
            ParsedReceiptRecord(
                provider="youtube",
                item_name=item_name,
                amount=amount,
                currency=currency,
                billing_date=billing_dt,
                next_billing_date=next_billing_dt,
                gmail_message_id=gmail_message_id.strip(),
                raw_snippet=build_snippet(clean_subject, clean_body),
                cycle=cycle,
                category=category,
                status="pending",
            )
        ]
    except ValueError:
        return []
