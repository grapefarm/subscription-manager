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

_GARBAGE_ITEM_RE = re.compile(
    r"^(?:item|品項|項目|商品|訂閱項目|subscription)\s*[:：]?$",
    re.IGNORECASE,
)

_PLAN_STRIP_RE = re.compile(
    r"(?:\s*(?:\d+\s*(?:gb|tb)|premium|standard|basic|family|duo|student|individual|"
    r"plus|pro|plan|annual|yearly|monthly|quarterly|subscription|storage|super|"
    r"(?:個人|家庭|雙人|學生|高級|標準|基本)?方案|年繳|年額|月繳|季繳))\s*$",
    re.IGNORECASE,
)


def _normalize_item_name(raw_name: str) -> str:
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
    return cleaned[:120] or "Google Play"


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
_BOILERPLATE_UNKNOWN_RE = re.compile(
    r"^(?:"
    r"thank(?:s)?\s+you(?:\s|$)"
    r"|your\s+(?:google\s+play\s+)?(?:subscription|purchase|order|payment)(?:\s|$)"
    r"|payment\s+(?:received|confirmed|successful)(?:\s|$)"
    r"|subscription\s+(?:renewal|renewed|confirmed)(?:\s|$)"
    r"|your\s+google\s+play\s+order(?:\s+receipt)?$"
    r"|google\s+play(?:\s+order|\s+receipt)?$"
    r"|order(?:\s+receipt)?$"
    r"|receipt$|invoice$"
    r"|感謝您|您的訂閱|已續訂|收據$|訂單$|領収書$"
    r")",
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


def _find_service_before_amount_in_segmented(segmented: str) -> tuple[str | None, str | None]:
    amt_match = re.search(_CURRENCY_TOKEN, segmented, re.IGNORECASE)
    if not amt_match:
        return None, None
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
        return None, None

    last_raw = raw_non_empty[-1]
    last_no_parens = placeholder_re.sub(" ", last_raw).strip(" .:-")
    if last_no_parens:
        canonical = _canonical_in_segment(last_no_parens)
        if canonical is not None:
            return _apply_paren_variant(canonical, last_raw, paren_contents, placeholder_re), last_no_parens
        if _PURE_MODIFIER_RE.match(last_no_parens) and len(raw_non_empty) >= 2:
            prev_no_parens = placeholder_re.sub(" ", raw_non_empty[-2]).strip(" .:-")
            combined_prev = f"{prev_no_parens} {last_no_parens}".strip()
            combined_canonical = _canonical_in_segment(combined_prev)
            if combined_canonical is not None:
                return combined_canonical, last_no_parens

    for idx_str in placeholder_re.findall(last_raw):
        inner = paren_contents[int(idx_str)].strip("()（） ")
        if _PROMO_CLAUSE_RE.search(inner) or re.search(r"\b(?:promo|ad)\b", inner, re.IGNORECASE):
            continue
        paren_canonical = _canonical_in_segment(inner)
        if paren_canonical is not None:
            return paren_canonical, last_no_parens

    return None, last_no_parens


_DATE_OR_LABEL_CANDIDATE_RE = re.compile(
    r"(?:\d{4}[-/年.]\d|^(?:billing|next|date|扣款|下次)\b)",
    re.IGNORECASE,
)


def _clean_unknown_candidate(raw_candidate: str | None) -> str | None:
    if not raw_candidate:
        return None
    cleaned = raw_candidate.strip(" ,，.。:-：")
    cleaned = re.sub(r"^(?:order|訂單)\s*(?:number|id|號碼)?\s*[:：]?\s*", "", cleaned, flags=re.IGNORECASE).strip()
    if (
        not cleaned
        or _GARBAGE_ITEM_RE.match(cleaned)
        or _BOILERPLATE_UNKNOWN_RE.search(cleaned)
        or _PURE_MODIFIER_RE.match(cleaned)
        or _DATE_OR_LABEL_CANDIDATE_RE.search(cleaned)
        or SKIP_RECEIPT_ROW_RE.search(cleaned)
        or re.match(rf"^(?:{_CURRENCY_TOKEN})", cleaned, re.IGNORECASE)
    ):
        return None
    normalized = _normalize_item_name(cleaned)
    if (
        _BOILERPLATE_UNKNOWN_RE.search(normalized)
        or _PURE_MODIFIER_RE.match(normalized)
        or _DATE_OR_LABEL_CANDIDATE_RE.search(normalized)
        or SKIP_RECEIPT_ROW_RE.search(normalized)
        or normalized == "Google Play"
        or len(normalized.split()) > 6
        or re.match(rf"^(?:{_CURRENCY_TOKEN})", normalized, re.IGNORECASE)
    ):
        return None
    return normalized


def _infer_item_name_from_text(clean_subject: str, clean_body: str, raw_body: str = "") -> str:
    for match in _LABELED_ITEM_ONLY_RE.finditer(clean_body):
        labeled = match.group(1).strip()
        if _GARBAGE_ITEM_RE.match(labeled) or SKIP_RECEIPT_ROW_RE.search(labeled):
            continue
        canonical = canonicalize_known_service(labeled)
        if canonical is not None:
            return canonical
        unknown = _clean_unknown_candidate(labeled)
        if unknown is not None:
            return unknown

    if re.search(r"youtube[\s-]+tv", clean_subject, re.IGNORECASE):
        return "YouTube TV"
    if re.search(r"youtube[\s-]+kids", clean_subject, re.IGNORECASE):
        return "YouTube Kids"
    if re.search(r"youtube[\s-]+music", clean_subject, re.IGNORECASE):
        return "YouTube Music"

    segmented = _segment_body_preserving_blocks(raw_body, break_on_span=True) if raw_body else clean_body
    amt_match = re.search(_CURRENCY_TOKEN, segmented, re.IGNORECASE)
    unknown_candidate: str | None = None
    if amt_match:
        canonical, last_no_parens = _find_service_before_amount_in_segmented(segmented)
        if canonical is not None:
            return canonical
        unknown_candidate = _clean_unknown_candidate(last_no_parens)

        if raw_body and "<span" in raw_body.lower():
            segmented_inline_span = _segment_body_preserving_blocks(raw_body, break_on_span=False)
            canonical_inline, inline_last = _find_service_before_amount_in_segmented(segmented_inline_span)
            if canonical_inline is not None:
                return canonical_inline
            if unknown_candidate is None:
                unknown_candidate = _clean_unknown_candidate(inline_last)

        # Fallback 1: check same-line text immediately after the first amount
        after_same_line = segmented[amt_match.end():].split("\n", 1)[0]
        after_no_parens = _PARENS_RE.sub(" ", after_same_line)
        after_first_sentence = re.split(r"[!?。！？]+|\.(?!\d)", after_no_parens, maxsplit=1)[0].strip()
        after_canonical = canonicalize_known_service(after_first_sentence)
        if after_canonical is not None:
            return after_canonical
        if unknown_candidate is None:
            unknown_candidate = _clean_unknown_candidate(after_first_sentence)

    if unknown_candidate is not None:
        return unknown_candidate

    # Fallback 2: earliest general service presence in body (body ads never decide TV / Kids / Music)
    combined = f"{clean_subject}\n{clean_body}".lower()
    fallback_hits: list[tuple[int, str]] = []
    for needle, label in (
        ("youtube", "YouTube"),
        ("netflix", "Netflix"),
        ("spotify", "Spotify"),
        ("google one", "Google One"),
        ("chatgpt", "ChatGPT"),
    ):
        pos = combined.find(needle)
        if pos != -1:
            fallback_hits.append((pos, label))
    if fallback_hits:
        fallback_hits.sort(key=lambda item: item[0])
        return fallback_hits[0][1]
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

    segmented_for_items = _segment_body_preserving_blocks(body, break_on_span=False) if body else clean_body
    label_re = re.compile(r"(?:item|品項|項目|商品|subscription|訂閱)\s*[:：]", re.IGNORECASE)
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
            or _GARBAGE_ITEM_RE.match(raw_item)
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
                r"^(?:(?:item|品項|項目|商品|訂閱項目|subscription)\s*[:：]\s*)+",
                "",
                val.strip(),
                flags=re.IGNORECASE,
            ).strip()
            return bool(
                stripped
                and not _GARBAGE_ITEM_RE.match(stripped)
                and not SKIP_RECEIPT_ROW_RE.search(stripped)
                and not re.match(rf"^(?:{_CURRENCY_TOKEN})", stripped, re.IGNORECASE)
            )

        has_valid_labeled_name = any(
            _is_valid_labeled_text(m.group(1))
            for m in _LABELED_ITEM_ONLY_RE.finditer(segmented_for_items)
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
    item_name = _infer_item_name_from_text(clean_subject, clean_body, raw_body=body)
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
