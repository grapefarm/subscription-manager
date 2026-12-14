from __future__ import annotations

from datetime import date

from .apple import parse_apple_email
from .base import ParsedReceiptRecord
from .google_play import parse_google_play_email
from .netflix import parse_netflix_email
from .spotify import parse_spotify_email
from .youtube import parse_youtube_email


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
    if "googleplay" in normalized_sender or (
        "google.com" in normalized_sender
        and ("google play" in subject.lower() or "gpa." in body.lower())
    ):
        return parse_google_play_email(
            sender=sender,
            subject=subject,
            body=body,
            gmail_message_id=gmail_message_id,
            received_date=received_date,
        )
    if "youtube" in normalized_sender or (
        "google.com" in normalized_sender and "youtube" in subject.lower()
    ):
        return parse_youtube_email(
            sender=sender,
            subject=subject,
            body=body,
            gmail_message_id=gmail_message_id,
            received_date=received_date,
        )
    if "apple" in normalized_sender:
        return parse_apple_email(
            sender=sender,
            subject=subject,
            body=body,
            gmail_message_id=gmail_message_id,
            received_date=received_date,
        )
    return []


__all__ = [
    "ParsedReceiptRecord",
    "parse_apple_email",
    "parse_email_by_sender",
    "parse_google_play_email",
    "parse_netflix_email",
    "parse_spotify_email",
    "parse_youtube_email",
]
