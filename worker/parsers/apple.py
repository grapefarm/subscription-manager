from __future__ import annotations

from datetime import date
import re

from .base import (
    ParsedReceiptRecord,
    _CURRENCY_TOKEN,
    _match_currency_amount,
    build_snippet,
    extract_amount_and_currency,
    extract_billing_dates,
    extract_cycle,
    extract_html_table_rows,
    html_to_text,
    infer_category_by_service,
    merge_same_item_records,
)

_APPLE_KEYWORDS = re.compile(
    r"(apple|icloud|收據|訂閱|receipt|invoice|領収書|お支払い)",
    re.IGNORECASE,
)

_APPLE_ITEM_LINE_RE = re.compile(
    r"(?:item|品項|項目|訂閱項目|subscription)\s*[:：]\s*([^\n\r|]+?)\s+"
    rf"({_CURRENCY_TOKEN})",
    re.IGNORECASE,
)

_SKIP_ROW_RE = re.compile(
    r"^(?:subtotal|tax|total|grand\s+total|discount|billing\s+date|next\s+billing\s+date|order|"
    r"小計|稅金|總計|總金額|合計|折扣|扣款日|下次扣款日|訂單)",
    re.IGNORECASE,
)

_PLAN_STRIP_RE = re.compile(
    r"(?:\s*(?:\d+\s*(?:gb|tb)|premium|standard|basic|family|duo|student|individual|"
    r"plus|pro|plan|annual|yearly|monthly|quarterly|"
    r"(?:個人|家庭|雙人|學生|高級|標準|基本)?方案|年繳|年額|月繳|季繳))\s*$",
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


def _extract_table_item_candidates(raw_body: str) -> list[tuple[str, str, str]]:
    """Return list of (raw_item_name, amount_text, full_row_text) from HTML <tr> rows."""
    candidates: list[tuple[str, str, str]] = []
    amount_re = re.compile(rf"({_CURRENCY_TOKEN})", re.IGNORECASE)
    for row in extract_html_table_rows(raw_body):
        if _SKIP_ROW_RE.search(row.strip()):
            continue
        amt_match = amount_re.search(row)
        if not amt_match:
            continue
        raw_name = row[: amt_match.start()].strip(" -:|")
        if not raw_name or _SKIP_ROW_RE.search(raw_name):
            continue
        candidates.append((raw_name, amt_match.group(1), row))
    return candidates


def parse_apple_email(
    *,
    sender: str,
    subject: str,
    body: str,
    gmail_message_id: str,
    received_date: date | None = None,
) -> list[ParsedReceiptRecord]:
    """Parse an Apple Store receipt email (TW/EN/JP), splitting HTML tables and merging same items."""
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

    item_tuples: list[tuple[str, str, str]] = []
    for match in _APPLE_ITEM_LINE_RE.finditer(clean_body):
        raw_item = match.group(1)
        if not _SKIP_ROW_RE.search(raw_item.strip()):
            item_tuples.append((raw_item, match.group(2), match.group(0)))

    if not item_tuples:
        item_tuples = _extract_table_item_candidates(body)

    if item_tuples:
        records: list[ParsedReceiptRecord] = []
        details_by_key: dict[str, list[str]] = {}
        for raw_item, amount_text, full_text in item_tuples:
            amt_cur = _match_currency_amount(amount_text)
            if amt_cur is None:
                continue
            item_name = _normalize_apple_item_name(raw_item)
            amount, currency = amt_cur
            item_cycle = extract_cycle(full_text, default="monthly")
            category = infer_category_by_service(item_name, "apple")
            details_by_key.setdefault(item_name.lower(), []).append(full_text.strip())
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
                        category=category,
                        status="pending",
                    )
                )
            except ValueError:
                continue
        if records:
            return merge_same_item_records(records, details_by_key)

    amount_currency = extract_amount_and_currency(combined)
    if amount_currency is None:
        return []

    amount, currency = amount_currency
    item_name = _infer_single_apple_item_name(combined)
    cycle = extract_cycle(combined, default="monthly")
    category = infer_category_by_service(item_name, "apple")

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
                category=category,
                status="pending",
            )
        ]
    except ValueError:
        return []
