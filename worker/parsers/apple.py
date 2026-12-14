from __future__ import annotations

from datetime import date
import re

from .base import (
    ParsedReceiptRecord,
    _match_currency_amount,
    build_snippet,
    extract_amount_and_currency,
    extract_billing_dates,
    extract_cycle,
    html_to_text,
)

_APPLE_KEYWORDS = re.compile(
    r"(apple|icloud|收據|訂閱|receipt|invoice|領収書|お支払い)",
    re.IGNORECASE,
)

_APPLE_ITEM_LINE_RE = re.compile(
    r"(?:item|品項|項目|訂閱項目|subscription)\s*[:：]\s*([^\n\r|]+?)\s+"
    r"((?:NT\$|TWD|US\$|USD|JPY|EUR|¥|￥|\$|€)\s*[0-9][0-9,]*(?:\.[0-9]{1,2})?)",
    re.IGNORECASE,
)

_PLAN_STRIP_RE = re.compile(
    r"(?:\s+(?:premium|standard|basic|family|duo|student|individual|plus|pro|plan|\d+\s*(?:gb|tb))"
    r"|(?:個人|家庭|雙人|學生|高級|標準|基本)?方案)\s*$",
    re.IGNORECASE,
)


def _normalize_apple_item_name(raw_name: str) -> str:
    cleaned = re.sub(r"\([^)]*\)", "", raw_name).strip()
    while True:
        stripped = _PLAN_STRIP_RE.sub("", cleaned).strip()
        if stripped == cleaned or not stripped:
            break
        cleaned = stripped
    return cleaned[:120] or "Apple"


def _infer_single_apple_item_name(combined: str) -> str:
    lower = combined.lower()
    if "icloud" in lower:
        return "iCloud+"
    if "apple music" in lower:
        return "Apple Music"
    if "apple tv" in lower:
        return "Apple TV"
    if "apple one" in lower:
        return "Apple One"
    if "apple arcade" in lower:
        return "Apple Arcade"
    return "Apple"


def parse_apple_email(
    *,
    sender: str,
    subject: str,
    body: str,
    gmail_message_id: str,
    received_date: date | None = None,
) -> list[ParsedReceiptRecord]:
    """Parse an Apple Store receipt email (TW/EN/JP), splitting multi-item receipts."""
    clean_subject = html_to_text(subject)
    clean_body = html_to_text(body)
    combined = f"{clean_subject}\n{clean_body}"

    if "apple" not in sender.lower() and "apple" not in combined.lower() and "icloud" not in combined.lower():
        return []
    if not _APPLE_KEYWORDS.search(combined):
        return []

    billing_dt, next_billing_dt = extract_billing_dates(combined, fallback=received_date)
    if billing_dt is None:
        return []

    snippet = build_snippet(clean_subject, clean_body)
    msg_id = gmail_message_id.strip()

    item_matches = list(_APPLE_ITEM_LINE_RE.finditer(clean_body))
    if item_matches:
        records: list[ParsedReceiptRecord] = []
        seen_names: set[str] = set()
        for match in item_matches:
            raw_item = match.group(1)
            if re.search(r"^(?:subtotal|tax|total|小計|稅金|總計|合計)$", raw_item.strip(), re.IGNORECASE):
                continue
            amt_cur = _match_currency_amount(match.group(2))
            if amt_cur is None:
                continue
            item_name = _normalize_apple_item_name(raw_item)
            if item_name.lower() in seen_names:
                continue
            seen_names.add(item_name.lower())
            amount, currency = amt_cur
            item_cycle = extract_cycle(match.group(0), default="monthly")
            try:
                records.append(
                    ParsedReceiptRecord(
                        provider="apple",
                        item_name=item_name,
                        amount=amount,
                        currency=currency,
                        billing_date=billing_dt,
                        next_billing_date=next_billing_dt,
                        gmail_message_id=msg_id,
                        raw_snippet=snippet,
                        cycle=item_cycle,
                        category=None,
                        status="pending",
                    )
                )
            except ValueError:
                continue
        if records:
            return records

    amount_currency = extract_amount_and_currency(combined)
    if amount_currency is None:
        return []

    amount, currency = amount_currency
    item_name = _infer_single_apple_item_name(combined)
    cycle = extract_cycle(combined, default="monthly")

    try:
        return [
            ParsedReceiptRecord(
                provider="apple",
                item_name=item_name,
                amount=amount,
                currency=currency,
                billing_date=billing_dt,
                next_billing_date=next_billing_dt,
                gmail_message_id=msg_id,
                raw_snippet=snippet,
                cycle=cycle,
                category=None,
                status="pending",
            )
        ]
    except ValueError:
        return []
