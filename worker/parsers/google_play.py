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

_GOOGLE_PLAY_KEYWORDS = re.compile(
    r"(google\s*play|GPA\.\d{4}|收據|訂單|receipt|order|領収書|ご注文)",
    re.IGNORECASE,
)

_LINE_ITEM_RE = re.compile(
    r"(?:item|品項|項目|商品|subscription|訂閱)\s*[:：]\s*([^\n\r|]+?)\s+"
    r"((?:NT\$|TWD|US\$|USD|JPY|EUR|¥|￥|\$|€)\s*[0-9][0-9,]*(?:\.[0-9]{1,2})?)",
    re.IGNORECASE,
)

_PLAN_STRIP_RE = re.compile(
    r"(?:\s+(?:premium|standard|basic|family|duo|student|individual|plus|pro|plan)"
    r"|(?:個人|家庭|雙人|學生|高級|標準|基本)?方案)\s*$",
    re.IGNORECASE,
)


def _normalize_item_name(raw_name: str) -> str:
    cleaned = re.sub(r"\([^)]*\)", "", raw_name).strip()
    while True:
        stripped = _PLAN_STRIP_RE.sub("", cleaned).strip()
        if stripped == cleaned or not stripped:
            break
        cleaned = stripped
    return cleaned[:120] or "Google Play"


def _infer_item_name_from_text(combined: str) -> str:
    lower = combined.lower()
    if "youtube music" in lower:
        return "YouTube Music"
    if "youtube" in lower:
        return "YouTube"
    if "spotify" in lower:
        return "Spotify"
    if "google one" in lower:
        return "Google One"
    if "chatgpt" in lower:
        return "ChatGPT"
    return "Google Play"


def parse_google_play_email(
    *,
    sender: str,
    subject: str,
    body: str,
    gmail_message_id: str,
    received_date: date | None = None,
) -> list[ParsedReceiptRecord]:
    """Parse a Google Play order/subscription receipt email (TW/EN/JP)."""
    clean_subject = html_to_text(subject)
    clean_body = html_to_text(body)
    combined = f"{clean_subject}\n{clean_body}"

    sender_lower = sender.lower()
    if "googleplay" not in sender_lower and "google play" not in combined.lower() and "gpa." not in combined.lower():
        return []
    if not _GOOGLE_PLAY_KEYWORDS.search(combined):
        return []

    billing_dt, next_billing_dt = extract_billing_dates(combined, fallback=received_date)
    if billing_dt is None:
        return []

    snippet = build_snippet(clean_subject, clean_body)
    cycle = extract_cycle(combined, default="monthly")
    msg_id = gmail_message_id.strip()

    line_matches = list(_LINE_ITEM_RE.finditer(clean_body))
    if line_matches:
        records: list[ParsedReceiptRecord] = []
        seen_names: set[str] = set()
        for match in line_matches:
            raw_item = match.group(1)
            if re.search(r"^(?:subtotal|tax|total|小計|稅金|總計|合計)$", raw_item.strip(), re.IGNORECASE):
                continue
            amt_cur = _match_currency_amount(match.group(2))
            if amt_cur is None:
                continue
            item_name = _normalize_item_name(raw_item)
            if item_name.lower() in seen_names:
                continue
            seen_names.add(item_name.lower())
            amount, currency = amt_cur
            try:
                records.append(
                    ParsedReceiptRecord(
                        provider="google_play",
                        item_name=item_name,
                        amount=amount,
                        currency=currency,
                        billing_date=billing_dt,
                        next_billing_date=next_billing_dt,
                        gmail_message_id=msg_id,
                        raw_snippet=snippet,
                        cycle=extract_cycle(match.group(0), default=cycle),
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
    item_name = _infer_item_name_from_text(combined)
    try:
        return [
            ParsedReceiptRecord(
                provider="google_play",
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
