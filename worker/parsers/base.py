from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import re

VALID_CYCLES = frozenset({"monthly", "quarterly", "yearly"})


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
        if not isinstance(self.amount, Decimal) or self.amount <= Decimal("0"):
            raise ValueError(f"Amount must be a positive Decimal, got: {self.amount!r}")


_CURRENCY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("TWD", re.compile(r"(?:NT\$|TWD)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", re.IGNORECASE)),
    ("JPY", re.compile(r"(?:¥|￥|JPY)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", re.IGNORECASE)),
    ("USD", re.compile(r"(?:US\$|USD|\$)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", re.IGNORECASE)),
    ("EUR", re.compile(r"(?:€|EUR)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", re.IGNORECASE)),
)


def extract_amount_and_currency(text: str) -> tuple[Decimal, str] | None:
    """Extract billing amount as Decimal and 3-letter ISO currency code."""
    for currency, pattern in _CURRENCY_PATTERNS:
        match = pattern.search(text)
        if match:
            raw_number = match.group(1).replace(",", "")
            try:
                value = Decimal(raw_number).quantize(Decimal("0.01"))
            except InvalidOperation:
                continue
            if value > Decimal("0"):
                return value, currency
    return None


_DATE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(\d{4})[-/](\d{1,2})[-/](\d{1,2})\b"),
    re.compile(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日"),
)

_EN_MONTH_DATE_PATTERN = re.compile(
    r"\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2}),?\s+(\d{4})\b",
    re.IGNORECASE,
)


def extract_date(text: str, fallback: date | None = None) -> date | None:
    """Extract first valid calendar date from TW/EN/JP or ISO text."""
    for pattern in _DATE_PATTERNS:
        match = pattern.search(text)
        if match:
            try:
                return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
            except ValueError:
                continue

    en_match = _EN_MONTH_DATE_PATTERN.search(text)
    if en_match:
        try:
            parsed = datetime.strptime(
                f"{en_match.group(1)} {en_match.group(2)} {en_match.group(3)}",
                "%B %d %Y",
            )
            return parsed.date()
        except ValueError:
            pass

    return fallback


def build_snippet(subject: str, body: str, limit: int = 500) -> str:
    """Collapse whitespace and truncate raw snippet to column limit."""
    combined = f"{subject.strip()} — {body.strip()}".strip(" —")
    collapsed = re.sub(r"\s+", " ", combined).strip()
    return collapsed[:limit]
