from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import html
from html.parser import HTMLParser
import re

VALID_CYCLES = frozenset({"monthly", "quarterly", "yearly"})
MIN_AMOUNT = Decimal("0.01")
MAX_AMOUNT = Decimal("999999999.99")
MIN_DATE = date(2000, 1, 1)
MAX_DATE = date(2100, 12, 31)

_BLOCK_TAGS = frozenset(
    {
        "address",
        "article",
        "aside",
        "blockquote",
        "br",
        "dd",
        "div",
        "dl",
        "dt",
        "fieldset",
        "figcaption",
        "figure",
        "footer",
        "form",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hr",
        "li",
        "main",
        "nav",
        "ol",
        "p",
        "pre",
        "section",
        "table",
        "td",
        "th",
        "tr",
        "ul",
    }
)
_IGNORED_TAGS = frozenset({"script", "style", "head"})
_HTML_TAG_HINT = re.compile(r"<[a-zA-Z!/][^>]*>")


class _PlainTextHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self._parts: list[str] = []
        self._ignored_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lower = tag.lower()
        if lower in _IGNORED_TAGS:
            self._ignored_depth += 1
            return
        if self._ignored_depth == 0 and lower in _BLOCK_TAGS:
            self._parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        lower = tag.lower()
        if lower in _IGNORED_TAGS:
            if self._ignored_depth > 0:
                self._ignored_depth -= 1
            return
        if self._ignored_depth == 0 and lower in _BLOCK_TAGS:
            self._parts.append(" ")

    def handle_data(self, data: str) -> None:
        if self._ignored_depth == 0:
            self._parts.append(data)

    def handle_entityref(self, name: str) -> None:
        if self._ignored_depth == 0:
            self._parts.append(html.unescape(f"&{name};"))

    def handle_charref(self, name: str) -> None:
        if self._ignored_depth == 0:
            self._parts.append(html.unescape(f"&#{name};"))

    def get_text(self) -> str:
        return "".join(self._parts)


def html_to_text(raw: str) -> str:
    """Strip HTML tags using stdlib html.parser and unescape HTML entities."""
    if not raw:
        return ""
    if _HTML_TAG_HINT.search(raw):
        parser = _PlainTextHTMLParser()
        parser.feed(raw)
        parser.close()
        text = parser.get_text()
    else:
        text = raw
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


class _TableRowHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.rows: list[list[str]] = []
        self._in_row = False
        self._in_cell = False
        self._current_cells: list[str] = []
        self._current_cell_parts: list[str] = []
        self._ignored_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lower = tag.lower()
        if lower in _IGNORED_TAGS:
            self._ignored_depth += 1
            return
        if self._ignored_depth > 0:
            return
        if lower == "tr":
            self._in_row = True
            self._current_cells = []
        elif self._in_row and lower in {"td", "th"}:
            self._in_cell = True
            self._current_cell_parts = []
        elif self._in_cell and lower in {"br", "div", "p"}:
            self._current_cell_parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        lower = tag.lower()
        if lower in _IGNORED_TAGS:
            if self._ignored_depth > 0:
                self._ignored_depth -= 1
            return
        if self._ignored_depth > 0:
            return
        if lower in {"td", "th"} and self._in_cell:
            cell_text = re.sub(r"\s+", " ", html.unescape("".join(self._current_cell_parts))).strip()
            if cell_text:
                self._current_cells.append(cell_text)
            self._in_cell = False
            self._current_cell_parts = []
        elif lower == "tr" and self._in_row:
            if self._in_cell:
                cell_text = re.sub(r"\s+", " ", html.unescape("".join(self._current_cell_parts))).strip()
                if cell_text:
                    self._current_cells.append(cell_text)
                self._in_cell = False
                self._current_cell_parts = []
            if self._current_cells:
                self.rows.append(self._current_cells)
            self._in_row = False
            self._current_cells = []
        elif self._in_cell and lower in {"div", "p"}:
            self._current_cell_parts.append(" ")

    def handle_data(self, data: str) -> None:
        if self._ignored_depth == 0 and self._in_cell:
            self._current_cell_parts.append(data)

    def handle_entityref(self, name: str) -> None:
        if self._ignored_depth == 0 and self._in_cell:
            self._current_cell_parts.append(html.unescape(f"&{name};"))

    def handle_charref(self, name: str) -> None:
        if self._ignored_depth == 0 and self._in_cell:
            self._current_cell_parts.append(html.unescape(f"&#{name};"))


def extract_html_table_cells(raw: str) -> list[list[str]]:
    """Extract per-row cell lists from HTML <tr>/<td>/<th> tables using stdlib html.parser."""
    if not raw or "<tr" not in raw.lower():
        return []
    parser = _TableRowHTMLParser()
    parser.feed(raw)
    parser.close()
    return parser.rows


def extract_html_table_rows(raw: str) -> list[str]:
    """Extract normalized plain-text lines from HTML <tr> table rows using stdlib html.parser."""
    return [" ".join(cells) for cells in extract_html_table_cells(raw)]


SKIP_RECEIPT_ROW_RE = re.compile(
    r"^(?:"
    r"(?:subtotal|total\s+tax|estimated\s+(?:tax|vat|gst)|sales\s+tax|tax|vat|gst|"
    r"shipping(?:\s+&\s+handling)?|amount\s+paid|payment(?:\s+method)?|total|grand\s+total|discount|"
    r"billing\s+date|next\s+billing\s+date|order(?:\s+(?:id|number|no\.?))?|"
    r"小計|稅金|稅額|營業稅|實付金額|總計|總金額|合計|折扣|扣款日|下次扣款日|訂單(?:編號)?|消費稅|消費税|税込(?:合計)?|税)"
    r"(?:\s*$|\s*\d+(?:\.\d+)?%|\s*\([^)]*\)|\s*[:：#].*|\s+(?:before\s+tax|due|paid|gpa\..*))"
    r"|(?:payment\s+method|order\s+(?:number|id))\b.*"
    r")$",
    re.IGNORECASE,
)

_KNOWN_SERVICE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bicloud\b", re.IGNORECASE), "iCloud+"),
    (re.compile(r"\bapple[\s-]+music\b", re.IGNORECASE), "Apple Music"),
    (re.compile(r"\bapple[\s-]+tv\b", re.IGNORECASE), "Apple TV"),
    (re.compile(r"\bapple[\s-]+one\b", re.IGNORECASE), "Apple One"),
    (re.compile(r"\bapple[\s-]+arcade\b", re.IGNORECASE), "Apple Arcade"),
    (re.compile(r"\byoutube[\s-]+tv\b", re.IGNORECASE), "YouTube TV"),
    (re.compile(r"\byoutube[\s-]+kids\b", re.IGNORECASE), "YouTube Kids"),
    (re.compile(r"\byoutube[\s-]+music\b", re.IGNORECASE), "YouTube Music"),
    (re.compile(r"\byoutube\b(?!\s*[-\s]\s*(?:tv|kids|music))", re.IGNORECASE), "YouTube"),
    (re.compile(r"\bspotify\b", re.IGNORECASE), "Spotify"),
    (re.compile(r"\bnetflix\b", re.IGNORECASE), "Netflix"),
    (re.compile(r"\bgoogle[\s-]+one\b", re.IGNORECASE), "Google One"),
    (re.compile(r"\bchatgpt\b", re.IGNORECASE), "ChatGPT"),
)


def canonicalize_known_service(name: str) -> str | None:
    """Second-layer service name normalization choosing earliest (then longest) match."""
    best: tuple[int, int, str] | None = None
    for pattern, canonical in _KNOWN_SERVICE_PATTERNS:
        match = pattern.search(name)
        if match is None:
            continue
        candidate = (match.start(), -len(canonical), canonical)
        if best is None or candidate < best:
            best = candidate
    return best[2] if best is not None else None


@dataclass(frozen=True, slots=True)
class ParsedReceiptRecord:
    """Normalized receipt record targeting the shared parsed_receipts table."""

    provider: str
    item_name: str
    amount: Decimal
    currency: str
    billing_date: date
    gmail_message_id: str
    raw_snippet: str
    cycle: str = "monthly"
    category: str | None = None
    next_billing_date: date | None = None
    status: str = "pending"

    def __post_init__(self) -> None:
        if self.cycle not in VALID_CYCLES:
            raise ValueError(f"Unsupported cycle: {self.cycle}")
        if self.status != "pending":
            raise ValueError(f"Worker must only emit pending status, got: {self.status}")
        if not isinstance(self.amount, Decimal) or not (MIN_AMOUNT <= self.amount <= MAX_AMOUNT):
            raise ValueError(
                f"Amount must be a Decimal between {MIN_AMOUNT} and {MAX_AMOUNT}, got: {self.amount!r}"
            )
        if not isinstance(self.billing_date, date) or not (MIN_DATE <= self.billing_date <= MAX_DATE):
            raise ValueError(
                f"billing_date must be between {MIN_DATE} and {MAX_DATE}, got: {self.billing_date!r}"
            )
        if self.next_billing_date is not None and (
            not isinstance(self.next_billing_date, date)
            or not (MIN_DATE <= self.next_billing_date <= MAX_DATE)
        ):
            raise ValueError(
                f"next_billing_date must be between {MIN_DATE} and {MAX_DATE}, got: {self.next_billing_date!r}"
            )
        if not self.gmail_message_id or not self.gmail_message_id.strip():
            raise ValueError("gmail_message_id cannot be empty")


_CURRENCY_TOKEN = (
    r"(?:"
    r"(?:NT\s*[\$＄]|TWD\s*[\$＄]?|US\s*[\$＄]|USD\s*[\$＄]?|JPY|EUR|¥|￥|[\$＄]|€)\s*[0-9][0-9,]*(?:\.[0-9]{1,2})?(?:\s*(?:TWD|USD|JPY|EUR\b|円))?"
    r"|[0-9][0-9,]*(?:\.[0-9]{1,2})?\s*(?:TWD|USD|JPY|EUR\b|円)"
    r")"
)
_TOTAL_AMOUNT_RE = re.compile(
    rf"(?:grand\s+total|\btotal(?:\s+amount)?\b|\bamount\s+paid\b|\bbilled\b|總計|總金額|實付金額|合計|お支払い金額|請求金額)\s*[:：]?\s*({_CURRENCY_TOKEN})",
    re.IGNORECASE,
)

_CURRENCY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("TWD", re.compile(r"(?:NT\s*[\$＄]|TWD\s*[\$＄]?)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)(?!\s*[-/]\d|\s*年)", re.IGNORECASE)),
    ("JPY", re.compile(r"(?:¥|￥|JPY)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)(?!\s*[-/]\d|\s*年)", re.IGNORECASE)),
    ("USD", re.compile(r"(?:US\s*[\$＄]|USD\s*[\$＄]?)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)(?!\s*[-/]\d|\s*年)", re.IGNORECASE)),
    ("EUR", re.compile(r"(?:€|EUR)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)(?!\s*[-/]\d|\s*年)", re.IGNORECASE)),
)
_BARE_DOLLAR_RE = re.compile(
    r"(?<![A-Za-z])(?<!NT )(?<!US )[\$＄](?!\s*[-/]\d|\s*年)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)"
    r"(?![,\d]|\.\d|\s*[-/]\d|\s*年|\s*(?:TWD|USD|JPY|EUR\b|円))",
    re.IGNORECASE,
)
_TRAILING_CURRENCY_RE = re.compile(
    r"(?<![\d/\-.])([0-9][0-9,]*(?:\.[0-9]{1,2})?)\s*(TWD|USD|JPY|EUR\b|円)(?!\s*[-/]\d|\s*年)",
    re.IGNORECASE,
)
_MONTH_BEFORE_YEAR_RE = re.compile(
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
    r"(?:\s+\d{1,2},?)?\s*$",
    re.IGNORECASE,
)


_BARE_DOLLAR_CJK_RATIO_THRESHOLD = 0.15
_EN_SUBJECT_CJK_OVERRIDE_MAX_RATIO = 0.35
_KANA_RE = re.compile(r"[\u3040-\u309f\u30a0-\u30ff]")
_CJK_HAN_RE = re.compile(r"[\u4e00-\u9fff]")
_JP_SUBJECT_KANJI_RE = re.compile(r"(?:領収書|注文|請求書|定期購読|購読)")
_TW_SUBJECT_KEYWORDS_RE = re.compile(r"(?:收據|訂單|帳單|付款|訂閱|扣款|發票|年繳|月繳)")
_EN_SUBJECT_KEYWORDS_RE = re.compile(
    r"^\s*your\s+|\b(?:receipt|order|invoice|subscription|billing|statement)\b\s+(?:for|from)\b",
    re.IGNORECASE,
)
_EXPLICIT_TWD_AMOUNT_RE = re.compile(r"(?:NT\s*[\$＄]|\bTWD\s*[\$＄]?)\s*[0-9]|[0-9]\s*TWD\b", re.IGNORECASE)


def _cjk_ratio(segment: str) -> float | None:
    cjk_count = len(_CJK_HAN_RE.findall(segment))
    latin_count = len(re.findall(r"[A-Za-z]", segment))
    total = cjk_count + latin_count
    if total == 0:
        return None
    return cjk_count / total


def _cjk_ratio_currency(segment: str) -> str | None:
    ratio = _cjk_ratio(segment)
    if ratio is None:
        return None
    return "TWD" if ratio >= _BARE_DOLLAR_CJK_RATIO_THRESHOLD else "USD"


def infer_bare_dollar_currency(text: str, *, subject: str = "") -> str:
    """Resolve bare '$' currency per SPEC:347 (amount-adjacent NT$/TWD -> TWD; subject JP/EN/TW; else body)."""
    if _EXPLICIT_TWD_AMOUNT_RE.search(text):
        return "TWD"
    if subject:
        if _KANA_RE.search(subject) or _JP_SUBJECT_KANJI_RE.search(subject):
            return "USD"
        if _EN_SUBJECT_KEYWORDS_RE.search(subject):
            ratio = _cjk_ratio(subject)
            if ratio is not None and ratio < _EN_SUBJECT_CJK_OVERRIDE_MAX_RATIO:
                return "USD"
        if _TW_SUBJECT_KEYWORDS_RE.search(subject):
            return "TWD"
        subj_currency = _cjk_ratio_currency(subject)
        if subj_currency is not None:
            return subj_currency
    if _KANA_RE.search(text):
        return "USD"
    body_currency = _cjk_ratio_currency(text)
    if body_currency is not None:
        return body_currency
    return "TWD"


def _match_currency_amount(text: str, *, bare_dollar_currency: str | None = None) -> tuple[Decimal, str] | None:
    resolved_bare_currency = bare_dollar_currency or infer_bare_dollar_currency(text)
    candidates: list[tuple[int, Decimal, str]] = []

    for currency, pattern in _CURRENCY_PATTERNS:
        for match in pattern.finditer(text):
            raw_number = match.group(1).replace(",", "")
            try:
                value = Decimal(raw_number).quantize(Decimal("0.01"))
            except InvalidOperation:
                continue
            if MIN_AMOUNT <= value <= MAX_AMOUNT:
                candidates.append((match.start(), value, currency))
                break

    for match in _BARE_DOLLAR_RE.finditer(text):
        raw_number = match.group(1).replace(",", "")
        try:
            value = Decimal(raw_number).quantize(Decimal("0.01"))
        except InvalidOperation:
            continue
        if MIN_AMOUNT <= value <= MAX_AMOUNT:
            candidates.append((match.start(), value, resolved_bare_currency))
            break

    for trailing in _TRAILING_CURRENCY_RE.finditer(text):
        raw_number = trailing.group(1).replace(",", "")
        if re.fullmatch(r"(?:19|20)\d{2}", raw_number) and _MONTH_BEFORE_YEAR_RE.search(
            text[: trailing.start()]
        ):
            continue
        raw_cur = trailing.group(2).upper()
        currency = "JPY" if raw_cur == "円" else raw_cur
        try:
            value = Decimal(raw_number).quantize(Decimal("0.01"))
            if MIN_AMOUNT <= value <= MAX_AMOUNT:
                candidates.append((trailing.start(), value, currency))
                break
        except InvalidOperation:
            continue

    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0])
    _, best_value, best_currency = candidates[0]
    return best_value, best_currency


def extract_amount_and_currency(
    text: str, *, bare_dollar_currency: str | None = None, subject: str = ""
) -> tuple[Decimal, str] | None:
    """Extract billing amount as Decimal and 3-letter ISO currency code, prioritizing Total."""
    resolved_bare_currency = bare_dollar_currency or infer_bare_dollar_currency(text, subject=subject)
    for total_match in _TOTAL_AMOUNT_RE.finditer(text):
        parsed = _match_currency_amount(total_match.group(1), bare_dollar_currency=resolved_bare_currency)
        if parsed is not None:
            return parsed
    return _match_currency_amount(text, bare_dollar_currency=resolved_bare_currency)


def extract_cycle(text: str, default: str = "monthly") -> str:
    """Detect billing cycle from TW/EN/JP keywords, defaulting to monthly."""
    lower = text.lower()
    if re.search(r"(年繳|年額|年間|annual|yearly|per\s+year|/\s*year|/\s*yr|1\s*year)", lower):
        return "yearly"
    if re.search(r"(季繳|quarterly|per\s+quarter|/\s*quarter)", lower):
        return "quarterly"
    return default


_DATE_FRAGMENT = (
    r"(?:"
    r"\d{4}[-/]\d{1,2}[-/]\d{1,2}"
    r"|\d{4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日"
    r"|(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}"
    r")"
)

_NEXT_BILLING_LABEL_RE = re.compile(
    rf"(?:next\s+billing\s+date|下次扣款日(?:期)?|次回請求日)\s*[:：]?\s*({_DATE_FRAGMENT})",
    re.IGNORECASE,
)
_BILLING_LABEL_RE = re.compile(
    rf"(?:billing\s+date|扣款日(?:期)?|請求日)\s*[:：]?\s*({_DATE_FRAGMENT})",
    re.IGNORECASE,
)
_ORDER_DATE_LABEL_RE = re.compile(
    rf"(?:訂單日期|下單日期)\s*[:：]?\s*({_DATE_FRAGMENT})",
    re.IGNORECASE,
)
_ANY_DATE_RE = re.compile(_DATE_FRAGMENT, re.IGNORECASE)

_NUMERIC_DATE_RE = re.compile(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$")
_CJK_DATE_RE = re.compile(r"^(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日$")
_EN_MONTH_DATE_RE = re.compile(
    r"^(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2}),?\s+(\d{4})$",
    re.IGNORECASE,
)


def _parse_date_fragment(fragment: str) -> date | None:
    cleaned = fragment.strip()
    num = _NUMERIC_DATE_RE.match(cleaned)
    if num:
        try:
            return date(int(num.group(1)), int(num.group(2)), int(num.group(3)))
        except ValueError:
            return None

    cjk = _CJK_DATE_RE.match(cleaned)
    if cjk:
        try:
            return date(int(cjk.group(1)), int(cjk.group(2)), int(cjk.group(3)))
        except ValueError:
            return None

    en = _EN_MONTH_DATE_RE.match(cleaned)
    if en:
        try:
            return datetime.strptime(f"{en.group(1)} {en.group(2)} {en.group(3)}", "%B %d %Y").date()
        except ValueError:
            return None

    return None


def _overlaps(span: tuple[int, int], spans: list[tuple[int, int]]) -> bool:
    return any(span[0] < s[1] and span[1] > s[0] for s in spans)


def extract_billing_dates(
    text: str,
    fallback: date | None = None,
) -> tuple[date | None, date | None]:
    """Extract (billing_date, next_billing_date) by label; never guesses next_billing_date."""
    next_billing_date: date | None = None
    next_spans: list[tuple[int, int]] = []
    for match in _NEXT_BILLING_LABEL_RE.finditer(text):
        parsed = _parse_date_fragment(match.group(1))
        if parsed is not None:
            next_billing_date = parsed
            next_spans.append(match.span())
            break

    billing_date: date | None = None
    for match in _BILLING_LABEL_RE.finditer(text):
        if _overlaps(match.span(), next_spans):
            continue
        parsed = _parse_date_fragment(match.group(1))
        if parsed is not None:
            billing_date = parsed
            break

    if billing_date is None:
        for match in _ORDER_DATE_LABEL_RE.finditer(text):
            if _overlaps(match.span(), next_spans):
                continue
            parsed = _parse_date_fragment(match.group(1))
            if parsed is not None:
                billing_date = parsed
                break

    if billing_date is None:
        for match in _ANY_DATE_RE.finditer(text):
            if _overlaps(match.span(), next_spans):
                continue
            parsed = _parse_date_fragment(match.group(0))
            if parsed is not None:
                billing_date = parsed
                break

    if billing_date is None:
        billing_date = fallback

    return billing_date, next_billing_date


def build_snippet(subject: str, body: str, limit: int = 500) -> str:
    """Collapse whitespace and truncate plain-text raw snippet to column limit."""
    clean_subject = html_to_text(subject)
    clean_body = html_to_text(body)
    combined = f"{clean_subject} — {clean_body}".strip(" —")
    collapsed = re.sub(r"\s+", " ", combined).strip()
    return collapsed[:limit]


def infer_category_by_service(item_name: str, provider: str) -> str | None:
    """Infer subscription category from service name first, falling back to provider."""
    lower = item_name.strip().lower()
    if any(k in lower for k in ("youtube music", "spotify", "apple music")):
        return "音樂"
    if any(k in lower for k in ("netflix", "youtube", "apple tv", "disney")):
        return "影音"
    if any(k in lower for k in ("icloud", "google one", "dropbox")):
        return "雲端"
    if any(k in lower for k in ("chatgpt", "notion", "github", "microsoft 365")):
        return "工具"
    if any(k in lower for k in ("arcade", "xbox", "playstation", "nintendo")):
        return "遊戲"

    prov = provider.strip().lower()
    if prov in ("netflix", "youtube"):
        return "影音"
    if prov == "spotify":
        return "音樂"
    return None


def merge_same_item_records(
    records: list[ParsedReceiptRecord],
    detail_lines_by_key: dict[str, list[str]] | None = None,
) -> list[ParsedReceiptRecord]:
    """Merge records with the same normalized item_name in one receipt by summing amounts."""
    grouped: dict[str, list[ParsedReceiptRecord]] = {}
    for rec in records:
        grouped.setdefault(rec.item_name.lower(), []).append(rec)

    merged: list[ParsedReceiptRecord] = []
    for key, group in grouped.items():
        if len(group) == 1:
            merged.append(group[0])
            continue

        first = group[0]
        total_amount = sum((r.amount for r in group), Decimal("0.00"))
        if total_amount > MAX_AMOUNT:
            continue

        details = (detail_lines_by_key or {}).get(key)
        if details:
            joined = " | ".join(details)
            snippet = f"{joined[:997]}..." if len(joined) > 1000 else joined
        else:
            snippet = first.raw_snippet
        try:
            merged.append(
                ParsedReceiptRecord(
                    provider=first.provider,
                    item_name=first.item_name,
                    amount=total_amount,
                    currency=first.currency,
                    billing_date=first.billing_date,
                    next_billing_date=first.next_billing_date,
                    gmail_message_id=first.gmail_message_id,
                    raw_snippet=snippet,
                    cycle=first.cycle,
                    category=first.category,
                    status="pending",
                )
            )
        except ValueError:
            continue
    return merged


_LABELED_ITEM_BREAK_RE = re.compile(
    rf"(?:\r?\n"
    rf"|。"
    rf"|，"
    rf"|{_CURRENCY_TOKEN}"
    rf"|\d{{4}}[-./]\d{{1,2}}[-./]\d{{1,2}}"
    rf"|\d{{4}}\s*年\s*\d{{1,2}}\s*月\s*\d{{1,2}}\s*日"
    rf"|\s+(?:total|subtotal|amount|price)(?=\s*[:：]|\s+(?:nt\$|us\$|\$|¥|twd|usd|jpy|\d)|$)"
    rf"|\s+(?:(?:sales|estimated|total)\s+)?(?:tax|vat|gst)(?:\s*(?:\d+(?:\.\d+)?%|\([^)]*\)))?(?=\s*[:：]|\s+(?:nt\$|us\$|\$|¥|￥|€|twd|usd|jpy|eur|\d))"
    rf"|(?:\s+|[,，。.;；\-]+)(?:稅額|營業稅|消費稅|消費税|稅金|稅|税|小計)(?:\s*(?:\d+(?:\.\d+)?%|\([^)]*\)|（[^）]*）))?(?=\s*[:：]|\s+(?:nt\$|us\$|\$|¥|￥|€|twd|usd|jpy|eur|\d))"
    rf"|\s+(?:總計|合計|金額|價格|料金|billing\s+date|扣款日)(?=\s*[:：]|\s|$))",
    re.IGNORECASE,
)

_KNOWN_PLAN_STRIP_RE = re.compile(
    r"(?:\s*(?:\d+\s*(?:gb|tb)|premium|standard|basic|family|duo|student|individual|"
    r"plus|pro|plan|annual|yearly|monthly|quarterly|subscription|storage|super|"
    r"(?:個人|家庭|雙人|學生|高級|標準|基本)?方案|年繳|年額|月繳|季繳))\s*$",
    re.IGNORECASE,
)

_UNKNOWN_CYCLE_STORAGE_STRIP_RE = re.compile(
    r"(?:\s*(?:with\s+)?(?:\d+\s*(?:gb|tb)(?:\s+storage)?|annual|yearly|monthly|quarterly|subscription|年繳|年額|月繳|季繳))\s*$",
    re.IGNORECASE,
)


def truncate_labeled_item_text(text: str) -> str:
    """Truncate labeled item text at the first sentence break, currency, date, or total label."""
    stripped = text.strip()
    if not stripped:
        return ""
    m = _LABELED_ITEM_BREAK_RE.search(stripped)
    if m:
        stripped = stripped[: m.start()]
    return stripped.strip(" .:-:：,，")


def normalize_labeled_item_name(raw_name: str, fallback: str) -> str:
    """Canonicalize known services; for unknown labeled services keep plan words and strip only cycle/storage/trailing punct."""
    no_parens = re.sub(r"\([^)]*\)|（[^）]*）", "", raw_name).strip()

    known_candidate = no_parens
    while True:
        stripped = re.sub(r"[\s\-:：,，]+$", "", known_candidate)
        stripped = _KNOWN_PLAN_STRIP_RE.sub("", stripped).strip()
        stripped = re.sub(r"[\s\-:：,，]+$", "", stripped)
        if stripped == known_candidate or not stripped:
            break
        known_candidate = stripped
    canonical = canonicalize_known_service(known_candidate)
    if canonical is not None:
        return canonical

    unknown_candidate = no_parens
    while True:
        stripped = re.sub(r"[\s\-:：,，.。]+$", "", unknown_candidate)
        stripped = _UNKNOWN_CYCLE_STORAGE_STRIP_RE.sub("", stripped).strip()
        stripped = re.sub(r"[\s\-:：,，.。]+$", "", stripped)
        if stripped == unknown_candidate or not stripped:
            break
        unknown_candidate = stripped
    return unknown_candidate[:120] or fallback


_TAX_SUBTOTAL_COLON_SUFFIX_RE = re.compile(
    r"(?:"
    r"(?:\s+|[,，。.;；\-+(（]+)(?:(?:sales|estimated|total)\s+)?(?:tax|vat|gst)(?:\s*(?:\d+(?:\.\d+)?%|\([^)]*\)))?"
    r"|(?:\s+|[,，。.;；\-+(（]+)subtotal(?:\s+before\s+tax)?"
    r"|(?:\s*|[,，。.;；\-+(（]+)(?:稅額|營業稅|消費稅|消費税|稅金|小計)(?:\s*(?:\d+(?:\.\d+)?%|\([^)]*\)|（[^）]*）))?"
    r"|(?:\s+|[,，。.;；\-+(（]+)(?:稅|税)(?:\s*(?:\d+(?:\.\d+)?%|\([^)]*\)|（[^）]*）))?"
    r")\s*[:：]\s*$",
    re.IGNORECASE,
)

_TAX_SUBTOTAL_BARE_SUFFIX_RE = re.compile(
    r"(?:"
    r"(?:\s+|[,，。.;；\-+(（]+)(?:(?:sales|estimated|total)\s+)?(?:tax|vat|gst)(?:\s*(?:\d+(?:\.\d+)?%|\([^)]*\)))?"
    r"|(?:\s+|[,，。.;；\-+(（]+)subtotal(?:\s+before\s+tax)?"
    r"|(?:\s*|[,，。.;；\-+(（]+)(?:稅額|營業稅|消費稅|消費税|稅金|小計)(?:\s*(?:\d+(?:\.\d+)?%|\([^)]*\)|（[^）]*）))?"
    r"|(?:\s+|[,，。.;；\-+(（]+)(?:稅|税)(?:\s*(?:\d+(?:\.\d+)?%|\([^)]*\)|（[^）]*）))?"
    r")\s*$",
    re.IGNORECASE,
)

_INCL_TAX_BEFORE_RE = re.compile(r"\b(?:incl\.?|including|with)\s*$", re.IGNORECASE)
_TRAILING_DATE_CLAUSE_RE = re.compile(
    r"\s*(?:(?:next\s+)?billing\s+date|下次扣款日|扣款日|請求日|\d{4}[-./]\d{1,2}[-./]\d{1,2}|\d{4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日).*$",
    re.IGNORECASE,
)


def _match_tax_or_subtotal_suffix(prefix: str, *, allow_bare: bool) -> re.Match[str] | None:
    m = _TAX_SUBTOTAL_COLON_SUFFIX_RE.search(prefix)
    if m is None and allow_bare:
        m = _TAX_SUBTOTAL_BARE_SUFFIX_RE.search(prefix)
    if m is not None and _INCL_TAX_BEFORE_RE.search(prefix[: m.start()]):
        return None
    return m


def extract_labeled_item_tuples(
    segmented_text: str,
    label_re: re.Pattern[str],
    garbage_re: re.Pattern[str],
) -> tuple[list[tuple[str, str, str]], bool, list[str]]:
    """Extract (raw_item, amount_text, snippet_lines) and valid labeled names.

    Only checks the label line itself or an immediately following line that starts
    with a currency amount (skipping Tax/Total/footer lines so raw_snippet stays clean),
    and returns valid_labeled_names computed under the exact same pre-truncation skip rules.
    """
    label_matches = list(label_re.finditer(segmented_text))
    has_item_label = bool(label_matches)
    email_has_total = bool(_TOTAL_AMOUNT_RE.search(segmented_text))
    item_tuples: list[tuple[str, str, str]] = []
    valid_labeled_names: list[str] = []

    def _is_invalid_name(val: str) -> bool:
        return (
            not val
            or bool(garbage_re.match(val))
            or bool(SKIP_RECEIPT_ROW_RE.search(val))
            or bool(re.match(rf"^(?:{_CURRENCY_TOKEN})", val, re.IGNORECASE))
        )

    for idx, lbl_match in enumerate(label_matches):
        chunk_start = lbl_match.start()
        chunk_end = label_matches[idx + 1].start() if idx + 1 < len(label_matches) else len(segmented_text)
        lines = [ln.strip() for ln in segmented_text[chunk_start:chunk_end].splitlines() if ln.strip()]
        if not lines:
            continue

        first_line = lines[0]
        after_label_first = first_line[lbl_match.end() - chunk_start :].strip()
        amt_matches = list(re.finditer(rf"({_CURRENCY_TOKEN})", after_label_first, re.IGNORECASE))

        raw_before_amt = (
            after_label_first[: amt_matches[0].start()]
            if amt_matches
            else _TRAILING_DATE_CLAUSE_RE.sub("", after_label_first)
        )
        raw_before_truncate = raw_before_amt.strip(" .:-:：,，")
        if _is_invalid_name(raw_before_truncate):
            continue

        if amt_matches:
            prefix_0 = after_label_first[: amt_matches[0].start()]
            tax_suffix = _match_tax_or_subtotal_suffix(
                prefix_0, allow_bare=(len(amt_matches) >= 2 or email_has_total)
            )
            if tax_suffix is not None:
                raw_item = truncate_labeled_item_text(prefix_0[: tax_suffix.start()]).strip(" .:-:：,，+(（")
                if _is_invalid_name(raw_item):
                    continue
                valid_labeled_names.append(raw_item)
                total_m = _TOTAL_AMOUNT_RE.search(after_label_first)
                if total_m is not None:
                    item_tuples.append((raw_item, total_m.group(1), first_line))
                else:
                    for cand_m in amt_matches[1:]:
                        if _match_tax_or_subtotal_suffix(after_label_first[: cand_m.start()], allow_bare=True) is None:
                            item_tuples.append((raw_item, cand_m.group(1), first_line))
                            break
            else:
                raw_item = truncate_labeled_item_text(prefix_0)
                if _is_invalid_name(raw_item):
                    continue
                valid_labeled_names.append(raw_item)
                item_tuples.append((raw_item, amt_matches[0].group(1), first_line))
        else:
            raw_item = truncate_labeled_item_text(after_label_first)
            if _is_invalid_name(raw_item):
                continue
            valid_labeled_names.append(raw_item)
            if len(lines) >= 2 and not SKIP_RECEIPT_ROW_RE.search(lines[1]):
                next_amt = re.match(rf"^\s*({_CURRENCY_TOKEN})", lines[1], re.IGNORECASE)
                if next_amt:
                    item_tuples.append((raw_item, next_amt.group(1), f"{first_line} {lines[1]}"))

    return item_tuples, has_item_label, valid_labeled_names
