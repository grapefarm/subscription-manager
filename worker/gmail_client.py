from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import logging
from typing import Any
from zoneinfo import ZoneInfo

import httpx

logger = logging.getLogger(__name__)

TAIPEI_TZ = ZoneInfo("Asia/Taipei")

GOOGLE_TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
GMAIL_MESSAGES_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages"

FIVE_PROVIDER_QUERIES: tuple[tuple[str, str], ...] = (
    ("netflix", "from:netflix.com subject:(payment OR receipt OR 付款) newer_than:35d"),
    ("spotify", "from:spotify.com subject:(receipt OR 收據) newer_than:35d"),
    ("youtube", "from:youtube.com subject:(receipt OR payment OR subscription OR Premium OR 收據 OR 付款 OR 訂閱) newer_than:35d"),
    ("google_play", "from:googleplay-noreply@google.com subject:(receipt OR order OR 收據 OR 訂單 OR 領収書 OR ご注文) newer_than:35d"),
    ("apple", 'from:no_reply@email.apple.com subject:("Your receipt from Apple" OR 收據 OR 領収書) newer_than:35d'),
)


class InvalidGrantError(Exception):
    """Raised when Google OAuth refresh token is revoked or expired (invalid_grant)."""


@dataclass(frozen=True, slots=True)
class RefreshedToken:
    access_token: str
    refresh_token: str | None
    access_token_expires_at: datetime | None


def refresh_access_token(
    *,
    client_id: str,
    client_secret: str,
    refresh_token: str,
    http_client: httpx.Client | None = None,
) -> RefreshedToken:
    """Exchange a refresh token for a fresh access token via Google OAuth endpoint."""
    owns_client = http_client is None
    client = http_client or httpx.Client(timeout=20.0)
    try:
        resp = client.post(
            GOOGLE_TOKEN_ENDPOINT,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
        )
        data = resp.json() if resp.content else {}
        if resp.status_code >= 400:
            err_code = str(data.get("error") or f"http_{resp.status_code}")
            if err_code == "invalid_grant":
                raise InvalidGrantError("invalid_grant")
            raise RuntimeError(f"Token refresh failed: {err_code}")

        access_token = str(data.get("access_token") or "")
        if not access_token:
            raise RuntimeError("Missing access_token in Google OAuth response.")

        expires_in = data.get("expires_in")
        expires_at: datetime | None = None
        if isinstance(expires_in, (int, float)) and expires_in > 0:
            expires_at = datetime.now(timezone.utc) + timedelta(seconds=int(expires_in))

        new_refresh = data.get("refresh_token")
        return RefreshedToken(
            access_token=access_token,
            refresh_token=str(new_refresh) if isinstance(new_refresh, str) and new_refresh else None,
            access_token_expires_at=expires_at,
        )
    finally:
        if owns_client:
            client.close()


def _decode_base64url(data: str) -> str:
    cleaned = "".join(data.split())
    padded = cleaned + "=" * (-len(cleaned) % 4)
    return base64.b64decode(padded.encode("ascii"), altchars=b"-_", validate=True).decode("utf-8", errors="replace")


def _extract_body_parts(payload: dict[str, Any]) -> tuple[list[str], list[str]]:
    plain_parts: list[str] = []
    html_parts: list[str] = []

    mime = str(payload.get("mimeType") or "").lower()
    body = payload.get("body") or {}
    raw_data = body.get("data")
    if isinstance(raw_data, str) and raw_data:
        decoded = _decode_base64url(raw_data)
        if mime == "text/plain":
            plain_parts.append(decoded)
        elif mime == "text/html":
            html_parts.append(decoded)
        elif not payload.get("parts"):
            plain_parts.append(decoded)

    for child in payload.get("parts") or []:
        if isinstance(child, dict):
            child_plain, child_html = _extract_body_parts(child)
            plain_parts.extend(child_plain)
            html_parts.extend(child_html)

    return plain_parts, html_parts


def _parse_gmail_date(raw_date: str | None) -> str | None:
    if not raw_date:
        return None
    try:
        dt = parsedate_to_datetime(raw_date)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(TAIPEI_TZ).date().isoformat()
    except Exception:
        return None


def decode_gmail_message(raw_message: dict[str, Any]) -> dict[str, Any]:
    """Convert a Gmail API format=full message into our worker message dict."""
    msg_id = str(raw_message.get("id") or "")
    payload = raw_message.get("payload") or {}
    headers = payload.get("headers") or []

    header_map: dict[str, str] = {}
    for hdr in headers:
        if isinstance(hdr, dict):
            name = str(hdr.get("name") or "").lower()
            value = str(hdr.get("value") or "")
            if name and name not in header_map:
                header_map[name] = value

    plain_parts, html_parts = _extract_body_parts(payload)
    body = "\n".join(plain_parts).strip() if plain_parts else "\n".join(html_parts).strip()

    return {
        "gmail_message_id": msg_id,
        "sender": header_map.get("from", ""),
        "subject": header_map.get("subject", ""),
        "body": body,
        "received_date": _parse_gmail_date(header_map.get("date")),
    }


@dataclass(frozen=True, slots=True)
class GmailFetchResult:
    messages: list[dict[str, Any]]
    bad_messages: int


def fetch_five_provider_messages(
    *,
    access_token: str,
    max_per_provider: int = 100,
    http_client: httpx.Client | None = None,
) -> GmailFetchResult:
    """Query Gmail API for the 5 providers (newer_than:35d, max 100 each), deduplicating message IDs."""
    owns_client = http_client is None
    client = http_client or httpx.Client(timeout=20.0)
    headers = {"Authorization": f"Bearer {access_token}"}

    seen_ids: set[str] = set()
    ordered_ids: list[str] = []

    try:
        for _, query in FIVE_PROVIDER_QUERIES:
            collected_for_provider = 0
            page_token: str | None = None

            while collected_for_provider < max_per_provider:
                remaining = max_per_provider - collected_for_provider
                params: dict[str, Any] = {
                    "q": query,
                    "maxResults": min(100, remaining),
                }
                if page_token:
                    params["pageToken"] = page_token

                resp = client.get(GMAIL_MESSAGES_URL, headers=headers, params=params)
                resp.raise_for_status()
                data = resp.json()

                msgs = data.get("messages") or []
                if not msgs:
                    break

                for item in msgs:
                    if not isinstance(item, dict):
                        continue
                    mid = str(item.get("id") or "").strip()
                    if not mid:
                        continue
                    collected_for_provider += 1
                    if mid not in seen_ids:
                        seen_ids.add(mid)
                        ordered_ids.append(mid)
                    if collected_for_provider >= max_per_provider:
                        break

                page_token = data.get("nextPageToken")
                if not page_token:
                    break

        decoded_messages: list[dict[str, Any]] = []
        bad_messages = 0
        for mid in ordered_ids:
            try:
                msg_resp = client.get(
                    f"{GMAIL_MESSAGES_URL}/{mid}",
                    headers=headers,
                    params={"format": "full"},
                )
                msg_resp.raise_for_status()
                decoded_messages.append(decode_gmail_message(msg_resp.json()))
            except Exception as exc:
                bad_messages += 1
                logger.warning(
                    "Skipping bad Gmail message_id=%s error_type=%s",
                    mid,
                    type(exc).__name__,
                )
                continue

        return GmailFetchResult(messages=decoded_messages, bad_messages=bad_messages)
    finally:
        if owns_client:
            client.close()
