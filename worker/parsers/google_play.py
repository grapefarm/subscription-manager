from __future__ import annotations

from datetime import date
import html
import re

from .base import (
    ParsedReceiptRecord,
    SKIP_RECEIPT_ROW_RE,
    _CURRENCY_TOKEN,
    _KNOWN_SERVICE_PATTERNS,
    _match_currency_amount,
    build_snippet,
    canonicalize_known_service,
    extract_amount_and_currency,
    extract_billing_dates,
    extract_cycle,
    extract_html_table_cells,
    html_to_text,
    infer_category_by_service,
    merge_same_item_records,
)

_GOOGLE_PLAY_KEYWORDS = re.compile(
    r"(google\s*play|GPA\.\d{4}|收據|訂單|receipt|order|領収書|ご注文)",
    re.IGNORECASE,
)

_LINE_ITEM_RE = re.compile(
    r"(?:item|品項|項目|商品|subscription|訂閱)\s*[:：]\s*([^\n\r|]+?)\s+"
    rf"({_CURRENCY_TOKEN})",
    re.IGNORECASE,
)

_LABELED_ITEM_ONLY_RE = re.compile(
    r"(?:item|品項|項目|商品|subscription|訂閱)\s*[:：]\s*([^\n\r|.。]+)",
    re.IGNORECASE,
)

_PLAN_STRIP_RE = re.compile(
    r"(?:\s*(?:\d+\s*(?:gb|tb)|premium|standard|basic|family|duo|student|individual|"
    r"plus|pro|plan|annual|yearly|monthly|quarterly|subscription|storage|"
    r"(?:個人|家庭|雙人|學生|高級|標準|基本)?方案|年繳|年額|月繳|季繳))\s*$",
    re.IGNORECASE,
)


def _normalize_item_name(raw_name: str) -> str:
    cleaned = re.sub(r"\([^)]*\)", "", raw_name).strip()
    while True:
        stripped = _PLAN_STRIP_RE.sub("", cleaned).strip()
        if stripped == cleaned or not stripped:
            break
        cleaned = stripped
    canonical = canonicalize_known_service(cleaned)
    if canonical is not None:
        return canonical
    return cleaned[:120] or "Google Play"


_ALLOWED_BETWEEN_SERVICE_AND_AMOUNT_RE = re.compile(
    r"^(?:"
    r"[\s:：\-–—/().,|]+"
    r"|\d+\s*(?:gb|tb)"
    r"|\d+"
    r"|premium|standard|basic|family|duo|student|individual|lite|plus|pro|plan|subscription|storage|with"
    r"|annual|yearly|monthly|quarterly|year|month|mo|yr"
    r"|total|price|amount|subtotal"
    r"|個人|家庭|雙人|學生|高級|標準|基本|方案|訂閱"
    r"|年繳|年額|月繳|季繳|年|月"
    r"|價格|金額|總計|合計|料金|總金額|實付金額"
    r")*$",
    re.IGNORECASE,
)


def _find_nearest_service_before_amount(clean_body: str) -> str | None:
    amt_match = re.search(_CURRENCY_TOKEN, clean_body, re.IGNORECASE)
    if not amt_match:
        return None
    before_amount = clean_body[: amt_match.start()]

    matches: list[tuple[int, int, str]] = []
    for pattern, canonical in _KNOWN_SERVICE_PATTERNS:
        for m in pattern.finditer(before_amount):
            matches.append((m.end(), m.start(), canonical))

    # Check closest to the amount first (highest end index, then longest match)
    matches.sort(key=lambda item: (item[0], item[0] - item[1]), reverse=True)
    for end_idx, _start_idx, canonical in matches:
        between = before_amount[end_idx:]
        if _ALLOWED_BETWEEN_SERVICE_AND_AMOUNT_RE.match(between):
            return canonical
    return None


def _infer_item_name_from_text(clean_subject: str, clean_body: str) -> str:
    for match in _LABELED_ITEM_ONLY_RE.finditer(clean_body):
        labeled = match.group(1).strip()
        if SKIP_RECEIPT_ROW_RE.search(labeled):
            continue
        canonical = canonicalize_known_service(labeled)
        if canonical is not None:
            return canonical

    if re.search(r"youtube\s+tv", clean_subject, re.IGNORECASE):
        return "YouTube TV"
    if re.search(r"youtube\s+kids", clean_subject, re.IGNORECASE):
        return "YouTube Kids"
    if re.search(r"youtube\s+music", clean_subject, re.IGNORECASE):
        return "YouTube Music"

    nearest = _find_nearest_service_before_amount(clean_body)
    if nearest is not None:
        return nearest

    # Fallback: only check subject / body if no labeled item and no direct pre-amount service matched
    from_subject = canonicalize_known_service(clean_subject)
    if from_subject is not None:
        return from_subject

    return "Google Play"


def _extract_table_item_candidates(raw_body: str) -> list[tuple[str, str, str]]:
    """Return (first_cell_name, amount_text, full_row_text) from HTML <tr> rows."""
    candidates: list[tuple[str, str, str]] = []
    amount_re = re.compile(rf"({_CURRENCY_TOKEN})", re.IGNORECASE)
    for cells in extract_html_table_cells(raw_body):
        row_text = " ".join(cells)
        amt_match = amount_re.search(row_text)
        if not amt_match:
            continue
        first_cell = cells[0]
        first_amt = amount_re.search(first_cell)
        raw_name = first_cell[: first_amt.start()].strip(" -:|") if first_amt else first_cell.strip(" -:|")
        if not raw_name or SKIP_RECEIPT_ROW_RE.search(raw_name):
            continue
        candidates.append((raw_name, amt_match.group(1), row_text))
    return candidates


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

    item_tuples: list[tuple[str, str, str]] = []
    for match in _LINE_ITEM_RE.finditer(clean_body):
        raw_item = match.group(1)
        if not SKIP_RECEIPT_ROW_RE.search(raw_item.strip()):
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
            item_name = _normalize_item_name(raw_item)
            amount, currency = amt_cur
            category = infer_category_by_service(item_name, "google_play")
            details_by_key.setdefault(item_name.lower(), []).append(full_text.strip())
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
                        cycle=extract_cycle(full_text, default=cycle),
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
    item_name = _infer_item_name_from_text(clean_subject, clean_body)
    category = infer_category_by_service(item_name, "google_play")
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
                category=category,
                status="pending",
            )
        ]
    except ValueError:
        return []
