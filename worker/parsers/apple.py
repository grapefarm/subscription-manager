from __future__ import annotations

from datetime import date
import html
import re

from .base import (
    ParsedReceiptRecord,
    SKIP_RECEIPT_ROW_RE,
    _CURRENCY_TOKEN,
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

_APPLE_KEYWORDS = re.compile(
    r"(apple|icloud|收據|訂閱|receipt|invoice|領収書|お支払い)",
    re.IGNORECASE,
)

_APPLE_ITEM_LINE_RE = re.compile(
    r"(?:item|品項|項目|訂閱項目|subscription)\s*[:：]\s*([^\n\r|]+?)\s+"
    rf"({_CURRENCY_TOKEN})",
    re.IGNORECASE,
)

_APPLE_LABELED_ITEM_ONLY_RE = re.compile(
    r"(?:item|品項|項目|訂閱項目|subscription)\s*[:：]\s*([^\n\r|.。]+)",
    re.IGNORECASE,
)

_GARBAGE_APPLE_ITEM_RE = re.compile(
    r"^(?:item|品項|項目|訂閱項目|subscription)\s*[:：]?$",
    re.IGNORECASE,
)

_PLAN_STRIP_RE = re.compile(
    r"(?:\s*(?:\d+\s*(?:gb|tb)|premium|standard|basic|family|duo|student|individual|"
    r"plus|pro|plan|annual|yearly|monthly|quarterly|subscription|storage|super|"
    r"(?:個人|家庭|雙人|學生|高級|標準|基本)?方案|年繳|年額|月繳|季繳))\s*$",
    re.IGNORECASE,
)


def _normalize_apple_item_name(raw_name: str) -> str:
    cleaned = re.sub(r"\([^)]*\)|（[^）]*）", "", raw_name).strip()
    while True:
        stripped = re.sub(r"[\s\-:：,，]+$", "", cleaned)
        stripped = _PLAN_STRIP_RE.sub("", stripped).strip()
        stripped = re.sub(r"[\s\-:：,，]+$", "", stripped)
        if stripped == cleaned or not stripped:
            break
        cleaned = stripped
    canonical = canonicalize_known_service(cleaned)
    if canonical is not None:
        return canonical
    return cleaned[:120] or "Apple"


def _segment_apple_body(raw_body: str) -> str:
    text = re.sub(r"</?(?:p|div|br|li|tr|td|th|h[1-6])\b[^>]*>", "\n", raw_body, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    return html.unescape(text)


def _infer_single_apple_item_name(clean_subject: str, clean_body: str) -> str:
    for match in _APPLE_LABELED_ITEM_ONLY_RE.finditer(clean_body):
        labeled = match.group(1).strip()
        if _GARBAGE_APPLE_ITEM_RE.match(labeled) or SKIP_RECEIPT_ROW_RE.search(labeled):
            continue
        canonical = canonicalize_known_service(labeled)
        if canonical is not None:
            return canonical
        normalized = _normalize_apple_item_name(labeled)
        if normalized and normalized != "Apple":
            return normalized

    from_subject = canonicalize_known_service(clean_subject)
    if from_subject is not None:
        return from_subject

    from_body = canonicalize_known_service(clean_body)
    if from_body is not None:
        return from_body

    amt_match = re.search(_CURRENCY_TOKEN, clean_body, re.IGNORECASE)
    if amt_match:
        before = clean_body[: amt_match.start()].strip(" .:-")
        last_part = re.split(r"[\r\n!?。！？]+|\.(?!\d)", before)[-1].strip(" .:-")
        if last_part and not _GARBAGE_APPLE_ITEM_RE.match(last_part) and not SKIP_RECEIPT_ROW_RE.search(last_part):
            normalized = _normalize_apple_item_name(last_part)
            if normalized and normalized != "Apple":
                return normalized
    return "Apple"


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

    segmented_for_items = _segment_apple_body(body) if body else clean_body
    label_re = re.compile(r"(?:item|品項|項目|訂閱項目|subscription)\s*[:：]", re.IGNORECASE)
    label_matches = list(label_re.finditer(segmented_for_items))
    has_item_label = bool(label_matches)
    item_tuples: list[tuple[str, str, str]] = []

    for idx, lbl_match in enumerate(label_matches):
        chunk_start = lbl_match.start()
        chunk_end = label_matches[idx + 1].start() if idx + 1 < len(label_matches) else len(segmented_for_items)
        raw_chunk = segmented_for_items[chunk_start:chunk_end].split("\n", 1)[0].strip()
        after_label = raw_chunk[lbl_match.end() - chunk_start :].strip()
        amt_match = re.search(rf"({_CURRENCY_TOKEN})", after_label, re.IGNORECASE)
        if not amt_match:
            continue
        raw_item = after_label[: amt_match.start()].strip(" .:-")
        if (
            not raw_item
            or _GARBAGE_APPLE_ITEM_RE.match(raw_item)
            or SKIP_RECEIPT_ROW_RE.search(raw_item)
            or re.match(rf"^(?:{_CURRENCY_TOKEN})", raw_item, re.IGNORECASE)
        ):
            continue
        item_tuples.append((raw_item, amt_match.group(1), raw_chunk))

    if not item_tuples:
        item_tuples = _extract_table_item_candidates(body)

    if has_item_label and not item_tuples:
        def _is_valid_labeled_text(val: str) -> bool:
            stripped = re.sub(
                r"^(?:(?:item|品項|項目|訂閱項目|subscription)\s*[:：]\s*)+",
                "",
                val.strip(),
                flags=re.IGNORECASE,
            ).strip()
            return bool(
                stripped
                and not _GARBAGE_APPLE_ITEM_RE.match(stripped)
                and not SKIP_RECEIPT_ROW_RE.search(stripped)
                and not re.match(rf"^(?:{_CURRENCY_TOKEN})", stripped, re.IGNORECASE)
            )

        has_valid_labeled_name = any(
            _is_valid_labeled_text(m.group(1))
            for m in _APPLE_LABELED_ITEM_ONLY_RE.finditer(segmented_for_items)
        )
        if not has_valid_labeled_name:
            return []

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
    item_name = _infer_single_apple_item_name(clean_subject, clean_body)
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
