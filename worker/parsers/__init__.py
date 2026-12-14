from __future__ import annotations

from datetime import date

from .base import ParsedReceiptRecord
from .netflix import parse_netflix_email
from .spotify import parse_spotify_email


def parse_email_by_sender(
    *,
    sender: str,
    subject: str,
    body: str,
    gmail_message_id: str,
    received_date: date | None = None,
) -> list[ParsedReceiptRecord]:
    """Dispatch an incoming receipt email to the matching provider parser."""
    normalized_sender = sender.lower()
    if "netflix" in normalized_sender:
        return parse_netflix_email(
            sender=sender,
            subject=subject,
            body=body,
            gmail_message_id=gmail_message_id,
            received_date=received_date,
        )
    if "spotify" in normalized_sender:
        return parse_spotify_email(
            sender=sender,
            subject=subject,
            body=body,
            gmail_message_id=gmail_message_id,
            received_date=received_date,
        )
    return []


__all__ = [
    "ParsedReceiptRecord",
    "parse_email_by_sender",
    "parse_netflix_email",
    "parse_spotify_email",
]
