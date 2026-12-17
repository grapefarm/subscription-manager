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
    extract_labeled_item_tuples,
    html_to_text,
    infer_bare_dollar_currency,
    infer_category_by_service,
    merge_same_item_records,
    normalize_labeled_item_name,
    truncate_labeled_item_text,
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

_GARBAGE_ITEM_RE = re.compile(
    r"^(?:item|品項|項目|商品|訂閱項目|subscription)\s*[:：]?$",
    re.IGNORECASE,
)

def _normalize_item_name(raw_name: str) -> str:
    return normalize_labeled_item_name(raw_name, "Google Play")


_BLOCK_BREAK_TAG_RE = re.compile(r"</?(?:p|div|br|li|tr|td|th|h[1-6])\b[^>]*>", re.IGNORECASE)
_BLOCK_BREAK_WITH_SPAN_RE = re.compile(
    r"</?(?:p|div|br|span|li|tr|td|th|h[1-6])\b[^>]*>",
    re.IGNORECASE,
)
_ANY_TAG_RE = re.compile(r"<[^>]+>")
_PARENS_RE = re.compile(r"\([^)]*\)|（[^）]*）")
_AMOUNT_LABEL_ONLY_RE = re.compile(
    r"^(?:price|total|total\s+price|amount|subtotal|價格|金額|總計|合計|料金|總金額|實付金額)\s*[:：]?$",
    re.IGNORECASE,
)


_PROMO_SPAN_RE = re.compile(
    r"<span\b[^>]*>\s*(?:try|watch|enjoy|get|upgrade|promo|ad|thanks\s+for\s+trying|想看|試用|免費|感謝試用)[^<]*</span>",
    re.IGNORECASE,
)
_PROMO_CLAUSE_RE = re.compile(
    r"^(?:try|watch|enjoy|get|upgrade|promo|ad|thanks\s+for\s+trying|想看|試用|免費|感謝試用)\b",
    re.IGNORECASE,
)
_PURE_MODIFIER_RE = re.compile(
    r"^(?:premium|standard|basic|family|duo|student|individual|lite|plus|pro|plan|base\s+plan|"
    r"annual|yearly|monthly|quarterly|方案|基本方案|個人|家庭|雙人|學生|高級|標準|基本|年繳|月繳)+$",
    re.IGNORECASE,
)


def _segment_body_preserving_blocks(raw_body: str, *, break_on_span: bool = True) -> str:
    break_re = _BLOCK_BREAK_WITH_SPAN_RE if break_on_span else _BLOCK_BREAK_TAG_RE
    source = raw_body if break_on_span else _PROMO_SPAN_RE.sub("\n", raw_body)
    text = break_re.sub("\n", source)
    text = _ANY_TAG_RE.sub(" ", text)
    return html.unescape(text)


def _canonical_in_segment(segment: str) -> str | None:
    for delim_re in (r"[:：]", r"\s+-\s+", r"[,，]"):
        parts = [p.strip() for p in re.split(delim_re, segment) if p.strip()]
        if len(parts) > 1:
            left = parts[0]
            right = parts[-1]
            if _PROMO_CLAUSE_RE.search(left):
                right_c = canonicalize_known_service(right)
                if right_c is not None:
                    return right_c
            if _PROMO_CLAUSE_RE.search(right):
                left_c = canonicalize_known_service(left)
                if left_c is not None:
                    return left_c
            for right_part in reversed(parts[1:]):
                if not _PROMO_CLAUSE_RE.search(right_part):
                    right_canonical = canonicalize_known_service(right_part)
                    if right_canonical is not None:
                        return right_canonical
    return canonicalize_known_service(segment)


def _apply_paren_variant(
    base_canonical: str,
    raw_segment: str,
    paren_contents: list[str],
    placeholder_re: re.Pattern[str],
) -> str:
    if base_canonical != "YouTube":
        return base_canonical
    for idx_str in placeholder_re.findall(raw_segment):
        inner = paren_contents[int(idx_str)].strip("()（） ")
        if re.fullmatch(r"kids", inner, re.IGNORECASE):
            return "YouTube Kids"
        if re.fullmatch(r"music", inner, re.IGNORECASE):
            return "YouTube Music"
        if re.fullmatch(r"tv", inner, re.IGNORECASE):
            return "YouTube TV"
    return base_canonical


def _find_service_before_amount_in_segmented(segmented: str) -> str | None:
    amt_match = re.search(_CURRENCY_TOKEN, segmented, re.IGNORECASE)
    if not amt_match:
        return None
    before_amount = segmented[: amt_match.start()]
    before_no_gpa = re.sub(r"(?:order|訂單)\s*GPA\.[0-9A-Za-z.-]+", "\n", before_amount, flags=re.IGNORECASE)
    paren_contents: list[str] = []

    def _stash_paren(m: re.Match[str]) -> str:
        idx = len(paren_contents)
        paren_contents.append(m.group(0))
        return f" \x00P{idx}\x00 "

    before_masked = _PARENS_RE.sub(_stash_paren, before_no_gpa)
    placeholder_re = re.compile(r"\x00P(\d+)\x00")
    raw_segments = [
        s.strip(" .:-")
        for s in re.split(r"[\r\n!?。！？]+|\.(?!\d)", before_masked)
    ]
    raw_non_empty = [
        s for s in raw_segments
        if placeholder_re.sub(" ", s).strip(" .:-") or placeholder_re.search(s)
    ]
    while raw_non_empty and _AMOUNT_LABEL_ONLY_RE.match(
        placeholder_re.sub(" ", raw_non_empty[-1]).strip(" .:-")
    ):
        raw_non_empty.pop()
    if not raw_non_empty:
        return None

    last_raw = raw_non_empty[-1]
    last_no_parens = placeholder_re.sub(" ", last_raw).strip(" .:-")
    if last_no_parens:
        canonical = _canonical_in_segment(last_no_parens)
        if canonical is not None:
            return _apply_paren_variant(canonical, last_raw, paren_contents, placeholder_re)
        if _PURE_MODIFIER_RE.match(last_no_parens) and len(raw_non_empty) >= 2:
            prev_no_parens = placeholder_re.sub(" ", raw_non_empty[-2]).strip(" .:-")
            combined_prev = f"{prev_no_parens} {last_no_parens}".strip()
            combined_canonical = _canonical_in_segment(combined_prev)
            if combined_canonical is not None:
                return combined_canonical

    for idx_str in placeholder_re.findall(last_raw):
        inner = paren_contents[int(idx_str)].strip("()（） ")
        if _PROMO_CLAUSE_RE.search(inner) or re.search(r"\b(?:promo|ad)\b", inner, re.IGNORECASE):
            continue
        paren_canonical = _canonical_in_segment(inner)
        if paren_canonical is not None:
            return paren_canonical

    return None


def _infer_item_name_from_text(clean_subject: str, clean_body: str, raw_body: str = "") -> str:
    for match in _LABELED_ITEM_ONLY_RE.finditer(clean_body):
        raw_labeled = re.sub(
            rf"(?:\s*{_CURRENCY_TOKEN}|\s*(?:(?:next\s+)?billing\s+date|下次扣款日|扣款日|請求日|\d{{4}}[-./]\d{{1,2}}[-./]\d{{1,2}})).*$",
            "",
            match.group(1).strip(),
            flags=re.IGNORECASE,
        ).strip(" .:-:：,，")
        if not raw_labeled or _GARBAGE_ITEM_RE.match(raw_labeled) or SKIP_RECEIPT_ROW_RE.search(raw_labeled):
            continue
        labeled = truncate_labeled_item_text(raw_labeled)
        if (
            not labeled
            or _GARBAGE_ITEM_RE.match(labeled)
            or SKIP_RECEIPT_ROW_RE.search(labeled)
            or re.match(rf"^(?:{_CURRENCY_TOKEN})", labeled, re.IGNORECASE)
        ):
            continue
        canonical = canonicalize_known_service(labeled)
        if canonical is not None:
            return canonical
        normalized = _normalize_item_name(labeled)
        if normalized and normalized != "Google Play":
            return normalized

    if re.search(r"youtube[\s-]+tv", clean_subject, re.IGNORECASE):
        return "YouTube TV"
    if re.search(r"youtube[\s-]+kids", clean_subject, re.IGNORECASE):
        return "YouTube Kids"
    if re.search(r"youtube[\s-]+music", clean_subject, re.IGNORECASE):
        return "YouTube Music"

    segmented = _segment_body_preserving_blocks(raw_body, break_on_span=True) if raw_body else clean_body
    amt_match = re.search(_CURRENCY_TOKEN, segmented, re.IGNORECASE)
    if amt_match:
        canonical = _find_service_before_amount_in_segmented(segmented)
        if canonical is not None:
            return canonical

        if raw_body and "<span" in raw_body.lower():
            segmented_inline_span = _segment_body_preserving_blocks(raw_body, break_on_span=False)
            canonical_inline = _find_service_before_amount_in_segmented(segmented_inline_span)
            if canonical_inline is not None:
                return canonical_inline

        # Fallback 1: check same-line text immediately after the first amount
        after_same_line = segmented[amt_match.end():].split("\n", 1)[0]
        after_no_parens = _PARENS_RE.sub(" ", after_same_line)
        after_first_sentence = re.split(r"[!?。！？]+|\.(?!\d)", after_no_parens, maxsplit=1)[0].strip()
        after_canonical = canonicalize_known_service(after_first_sentence)
        if after_canonical is not None:
            return after_canonical

    # Fallback 2: general service presence in body (matches main order: YouTube -> Spotify -> Google One -> ChatGPT -> Netflix; body ads never decide TV / Kids / Music)
    combined = f"{clean_subject}\n{clean_body}".lower()
    if "youtube" in combined:
        return "YouTube"
    if "spotify" in combined:
        return "Spotify"
    if "google one" in combined:
        return "Google One"
    if "chatgpt" in combined:
        return "ChatGPT"
    if "netflix" in combined:
        return "Netflix"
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


_NON_TABLE_ITEM_HEADER_SINGLE_RE = re.compile(
    r"^(?:品項|項目|商品|item)\s*[/／\s]\s*(?:價格|金額|price|amount)$",
    re.IGNORECASE,
)
_NON_TABLE_ITEM_COL_RE = re.compile(r"^(?:品項|項目|商品|item)$", re.IGNORECASE)
_NON_TABLE_PRICE_COL_RE = re.compile(r"^(?:價格|金額|price|amount)$", re.IGNORECASE)
_NON_TABLE_STOP_RE = re.compile(
    r"^(?:總計|總金額|實付金額|合計|小計|付款方式|付款資訊|お支払い方法|訂單(?:編號)?|"
    r"(?:grand\s+total|subtotal|total(?:\s+amount)?|amount\s+paid|payment\s+method|billing\s+date|order(?:\s+(?:id|number|no\.?))?)\b)",
    re.IGNORECASE,
)
_DEVELOPER_PURCHASE_RE = re.compile(r"向\s*[「『\"].+?[」』\"]\s*購買")
_SENTENCE_LIKE_ITEM_RE = re.compile(r"[。！？]|優惠價(?!(?:專屬)?(?:方案|服務))|將於\s*\d|調整為|系統自動")
_MAX_NON_TABLE_ITEM_LEN = 160


def _is_valid_non_table_item_name(name: str) -> bool:
    return (
        bool(name)
        and len(name) <= _MAX_NON_TABLE_ITEM_LEN
        and not SKIP_RECEIPT_ROW_RE.search(name)
        and not _GARBAGE_ITEM_RE.match(name)
        and not _DEVELOPER_PURCHASE_RE.search(name)
        and not _SENTENCE_LIKE_ITEM_RE.search(name)
    )


def _extract_non_table_item_candidates(segmented_text: str) -> list[tuple[str, str, str]]:
    """Extract (item_name, amount_text, full_text) from div/span/plain-text Google Play item sections."""
    lines = [ln.strip() for ln in segmented_text.splitlines() if ln.strip()]
    header_end: int | None = None
    for i, line in enumerate(lines):
        if _NON_TABLE_ITEM_HEADER_SINGLE_RE.match(line):
            header_end = i + 1
            break
        if (
            i + 1 < len(lines)
            and _NON_TABLE_ITEM_COL_RE.match(line)
            and _NON_TABLE_PRICE_COL_RE.match(lines[i + 1])
        ):
            header_end = i + 2
            break

    if header_end is None:
        return []

    amount_re = re.compile(rf"({_CURRENCY_TOKEN})", re.IGNORECASE)
    candidates: list[tuple[str, str, str]] = []
    idx = header_end
    while idx < len(lines):
        line = lines[idx]
        if _NON_TABLE_STOP_RE.match(line):
            break

        if SKIP_RECEIPT_ROW_RE.search(line):
            if not amount_re.search(line) and idx + 1 < len(lines) and amount_re.match(lines[idx + 1]):
                idx += 2
            else:
                idx += 1
            continue

        amt_match = amount_re.search(line)
        if amt_match:
            raw_name = line[: amt_match.start()].strip(" -:|：")
            if _is_valid_non_table_item_name(raw_name):
                truncated = truncate_labeled_item_text(raw_name)
                if _is_valid_non_table_item_name(truncated):
                    candidates.append((truncated, amt_match.group(1), line))
            idx += 1
            continue

        if idx + 1 < len(lines):
            next_amt = re.match(rf"^\s*({_CURRENCY_TOKEN})", lines[idx + 1], re.IGNORECASE)
            if next_amt:
                raw_name = line.strip(" -:|：")
                if _is_valid_non_table_item_name(raw_name):
                    truncated = truncate_labeled_item_text(raw_name)
                    if _is_valid_non_table_item_name(truncated):
                        candidates.append((truncated, next_amt.group(1), f"{line} {lines[idx + 1]}"))
                        idx += 2
                        continue

        idx += 1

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

    segmented_for_items = _segment_body_preserving_blocks(body, break_on_span=False) if body else clean_body
    label_re = re.compile(r"(?:item|品項|項目|商品|subscription|訂閱)\s*[:：]", re.IGNORECASE)
    item_tuples, has_item_label, valid_labeled_names = extract_labeled_item_tuples(
        segmented_for_items, label_re, _GARBAGE_ITEM_RE
    )

    if not item_tuples:
        item_tuples = _extract_table_item_candidates(body)

    if not item_tuples:
        item_tuples = _extract_non_table_item_candidates(segmented_for_items)

    if has_item_label and not item_tuples and not valid_labeled_names:
        return []

    bare_dollar_currency = infer_bare_dollar_currency(combined, subject=clean_subject)

    if item_tuples:
        records: list[ParsedReceiptRecord] = []
        details_by_key: dict[str, list[str]] = {}
        for raw_item, amount_text, full_text in item_tuples:
            amt_cur = _match_currency_amount(amount_text, bare_dollar_currency=bare_dollar_currency)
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

    amount_currency = extract_amount_and_currency(combined, bare_dollar_currency=bare_dollar_currency)
    if amount_currency is None:
        return []

    amount, currency = amount_currency
    item_name = (
        _normalize_item_name(valid_labeled_names[0])
        if valid_labeled_names
        else _infer_item_name_from_text(clean_subject, clean_body, raw_body=body)
    )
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
