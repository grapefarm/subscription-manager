from __future__ import annotations

import base64
from datetime import date, datetime, timezone
import json
import logging
import os
from pathlib import Path
import sys
from uuid import UUID, uuid4

import httpx
import psycopg
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crypto import decrypt_refresh_token, encrypt_refresh_token  # noqa: E402
from db import fetch_active_gmail_tokens, insert_pending_receipts_batch  # noqa: E402
from gmail_client import FIVE_PROVIDER_QUERIES  # noqa: E402
from gmail_worker import scan_all_active_users  # noqa: E402


TEST_KEY_B64 = "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8="


def _b64url(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii").rstrip("=")


def _make_gmail_message(msg_id: str, sender: str, subject: str, body_text: str, mime: str = "text/plain") -> dict:
    return {
        "id": msg_id,
        "payload": {
            "mimeType": mime,
            "headers": [
                {"name": "From", "value": sender},
                {"name": "Subject", "value": subject},
                {"name": "Date", "value": "Tue, 15 Dec 2026 02:00:00 +0800"},
            ],
            "body": {"data": _b64url(body_text)},
        },
    }


def test_cross_language_aes_gcm_roundtrip_and_aad_isolation() -> None:
    user_a = UUID("11111111-2222-3333-4444-555555555555")
    user_b = UUID("99999999-2222-3333-4444-555555555555")
    secret = "1//cross-lang-refresh-token"

    # Decrypt exact vector compatible with C# AesGcm(nonce=0..11, aad=str(user_a))
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    key = base64.b64decode(TEST_KEY_B64)
    nonce = bytes(range(12))
    ct_tag = AESGCM(key).encrypt(nonce, secret.encode("utf-8"), str(user_a).encode("utf-8"))
    csharp_payload = base64.b64encode(nonce + ct_tag).decode("ascii")

    assert decrypt_refresh_token(csharp_payload, user_a, TEST_KEY_B64) == secret
    with pytest.raises(Exception):
        decrypt_refresh_token(csharp_payload, user_b, TEST_KEY_B64)

    py_payload = encrypt_refresh_token(secret, user_a, TEST_KEY_B64)
    assert decrypt_refresh_token(py_payload, user_a, TEST_KEY_B64) == secret


def test_five_provider_queries_contain_newer_than_35d() -> None:
    assert len(FIVE_PROVIDER_QUERIES) == 5
    queries = dict(FIVE_PROVIDER_QUERIES)
    for _, q in FIVE_PROVIDER_QUERIES:
        assert "newer_than:35d" in q
    assert (
        queries["youtube"]
        == "from:youtube.com subject:(receipt OR payment OR subscription OR Premium OR 收據 OR 付款 OR 訂閱) newer_than:35d"
    )
    assert "收據" in queries["google_play"] and "訂單" in queries["google_play"]
    assert (
        queries["apple"]
        == "from:no_reply@email.apple.com subject:((Your receipt from Apple) OR 收據 OR 領収書) newer_than:35d"
    )


def test_gmail_scan_five_providers_dedup_refresh_invalid_grant_demo_exclusion_and_safe_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    db_url = os.environ.get("TEST_DATABASE_URL")
    if not db_url:
        pytest.skip("TEST_DATABASE_URL is not set; skipping Postgres Gmail scan integration test.")

    user_ok = uuid4()
    user_revoked = uuid4()
    user_demo = uuid4()
    now = datetime.now(timezone.utc)

    secret_ok = "1//secret-refresh-token-user-ok"
    secret_revoked = "1//secret-refresh-token-user-revoked"
    secret_demo = "1//secret-refresh-token-demo"

    enc_ok = encrypt_refresh_token(secret_ok, user_ok, TEST_KEY_B64)
    enc_revoked = encrypt_refresh_token(secret_revoked, user_revoked, TEST_KEY_B64)
    enc_demo = encrypt_refresh_token(secret_demo, user_demo, TEST_KEY_B64)

    with psycopg.connect(db_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS "AspNetUsers" (
                    "Id" uuid PRIMARY KEY,
                    "UserName" varchar(256) NULL,
                    "NormalizedUserName" varchar(256) NULL,
                    "Email" varchar(256) NULL,
                    "NormalizedEmail" varchar(256) NULL,
                    "EmailConfirmed" boolean NOT NULL DEFAULT TRUE,
                    "SecurityStamp" text NULL,
                    "ConcurrencyStamp" text NULL,
                    "PhoneNumberConfirmed" boolean NOT NULL DEFAULT FALSE,
                    "TwoFactorEnabled" boolean NOT NULL DEFAULT FALSE,
                    "LockoutEnabled" boolean NOT NULL DEFAULT FALSE,
                    "AccessFailedCount" integer NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS gmail_tokens (
                    id uuid PRIMARY KEY,
                    user_id uuid NOT NULL UNIQUE REFERENCES "AspNetUsers"("Id") ON DELETE CASCADE,
                    encrypted_refresh_token varchar(2048) NOT NULL,
                    access_token_expires_at timestamptz NULL,
                    updated_at timestamptz NOT NULL,
                    status varchar(20) NOT NULL CHECK (status IN ('active','revoked')),
                    last_scanned_at timestamptz NULL,
                    last_error_code varchar(64) NULL
                );
                CREATE TABLE IF NOT EXISTS parsed_receipts (
                    id uuid PRIMARY KEY,
                    user_id uuid NOT NULL,
                    provider varchar(32) NOT NULL,
                    item_name varchar(120) NOT NULL,
                    amount numeric(18,2) NOT NULL,
                    currency varchar(8) NOT NULL CHECK (char_length(currency) = 3),
                    billing_date date NOT NULL,
                    next_billing_date date NULL,
                    gmail_message_id varchar(128) NOT NULL,
                    raw_snippet varchar(1000) NOT NULL,
                    cycle varchar(20) NOT NULL CHECK (cycle IN ('monthly','quarterly','yearly')),
                    category varchar(32) NULL,
                    status varchar(20) NOT NULL CHECK (status IN ('pending','confirmed','dismissed')),
                    created_at timestamptz NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS ix_parsed_receipts_dedup
                    ON parsed_receipts (user_id, gmail_message_id, item_name);
                """
            )
            for uid, email in [
                (user_ok, f"ok_{user_ok.hex[:8]}@example.com"),
                (user_revoked, f"rev_{user_revoked.hex[:8]}@example.com"),
                (user_demo, "demo@subman.app"),
            ]:
                # Ensure clean demo@subman.app row if another test seeded it
                cur.execute('DELETE FROM "AspNetUsers" WHERE LOWER("Email") = LOWER(%s)', (email,))
                cur.execute(
                    """
                    INSERT INTO "AspNetUsers" (
                        "Id", "UserName", "NormalizedUserName", "Email", "NormalizedEmail",
                        "EmailConfirmed", "SecurityStamp", "ConcurrencyStamp", "PhoneNumberConfirmed",
                        "TwoFactorEnabled", "LockoutEnabled", "AccessFailedCount"
                    ) VALUES (%s, %s, %s, %s, %s, TRUE, 's', 'c', FALSE, FALSE, FALSE, 0)
                    """,
                    (uid, email, email.upper(), email, email.upper()),
                )

            cur.execute(
                """
                INSERT INTO gmail_tokens (id, user_id, encrypted_refresh_token, updated_at, status)
                VALUES (%s, %s, %s, %s, 'active'),
                       (%s, %s, %s, %s, 'active'),
                       (%s, %s, %s, %s, 'active')
                """,
                (
                    uuid4(), user_ok, enc_ok, now,
                    uuid4(), user_revoked, enc_revoked, now,
                    uuid4(), user_demo, enc_demo, now,
                ),
            )

            # Seed one dismissed receipt that MUST NOT revert to pending when re-scanned
            cur.execute(
                """
                INSERT INTO parsed_receipts (
                    id, user_id, provider, item_name, amount, currency,
                    billing_date, next_billing_date, gmail_message_id, raw_snippet,
                    cycle, category, status, created_at
                ) VALUES (%s, %s, 'netflix', 'Netflix', 390.00, 'TWD', %s, NULL, %s, 'old', 'monthly', '影音', 'dismissed', %s)
                """,
                (uuid4(), user_ok, date(2026, 12, 15), "msg-dismissed-1", now),
            )
        conn.commit()

    # Verify demo@subman.app is excluded by fetch_active_gmail_tokens
    active_ids = {t.user_id for t in fetch_active_gmail_tokens(db_url)}
    assert user_ok in active_ids
    assert user_revoked in active_ids
    assert user_demo not in active_ids

    messages_by_id = {
        "msg-nf-1": _make_gmail_message(
            "msg-nf-1",
            "Netflix <info@mailer.netflix.com>",
            "Your Netflix payment receipt",
            "Amount NT$390. Billing date: 2026-12-15. Next billing date: 2027-01-15. SENSITIVE_BODY_MARKER",
        ),
        "msg-sp-1": _make_gmail_message(
            "msg-sp-1",
            "Spotify <no-reply@spotify.com>",
            "Your Spotify receipt",
            "Spotify Premium NT$149. Billing date: 2026-12-16.",
        ),
        # Same message ID returned by both youtube and google_play queries
        "msg-yt-overlap": _make_gmail_message(
            "msg-yt-overlap",
            "YouTube <no-reply@youtube.com>",
            "Your YouTube Premium receipt",
            "YouTube Premium NT$199. Billing date: 2026-12-16.",
        ),
        "msg-gp-1": _make_gmail_message(
            "msg-gp-1",
            "Google Play <googleplay-noreply@google.com>",
            "Your Google Play Order Receipt",
            "Order GPA.1234. Item: Google One 100 GB NT$65. Billing date: 2026-12-16.",
        ),
        "msg-ap-1": _make_gmail_message(
            "msg-ap-1",
            "Apple <no_reply@email.apple.com>",
            "Your receipt from Apple",
            "Billing date: 2026-12-16. Item: Apple Music NT$165.",
        ),
        "msg-bad-1": _make_gmail_message(
            "msg-bad-1",
            "Unknown <noreply@example.com>",
            "Random newsletter",
            "No billing info here.",
        ),
        "msg-dismissed-1": _make_gmail_message(
            "msg-dismissed-1",
            "Netflix <info@mailer.netflix.com>",
            "Your Netflix payment receipt",
            "Amount NT$390. Billing date: 2026-12-15.",
        ),
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/token":
            body = request.content.decode("utf-8")
            if "secret-refresh-token-user-revoked" in body:
                return httpx.Response(400, json={"error": "invalid_grant"})
            if "secret-refresh-token-demo" in body:
                raise AssertionError("Demo user must never call Google token endpoint!")
            return httpx.Response(
                200,
                json={
                    "access_token": "ya29.mock-access-token",
                    "expires_in": 3600,
                    "refresh_token": "1//rotated-refresh-token-ok",
                },
            )

        if request.url.path == "/gmail/v1/users/me/messages":
            q = request.url.params.get("q", "")
            if "netflix.com" in q:
                ids = ["msg-nf-1", "msg-dismissed-1"]
            elif "spotify.com" in q:
                ids = ["msg-sp-1"]
            elif "youtube.com" in q:
                ids = ["msg-yt-overlap"]
            elif "googleplay-noreply@google.com" in q:
                ids = ["msg-yt-overlap", "msg-gp-1", "msg-bad-1"]
            elif "email.apple.com" in q:
                ids = ["msg-ap-1"]
            else:
                ids = []
            return httpx.Response(200, json={"messages": [{"id": mid} for mid in ids]})

        if request.url.path.startswith("/gmail/v1/users/me/messages/"):
            mid = request.url.path.rsplit("/", 1)[-1]
            return httpx.Response(200, json=messages_by_id[mid])

        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    with caplog.at_level(logging.INFO):
        with httpx.Client(transport=transport) as client:
            summary1 = scan_all_active_users(
                database_url=db_url,
                encryption_key_b64=TEST_KEY_B64,
                client_id="test-client-id",
                client_secret="test-client-secret-never-logged",
                http_client=client,
            )

            assert summary1.scanned_users == 1
            assert summary1.revoked_users == 1
            assert summary1.failed_users == 0
            assert summary1.inserted_receipts == 5

            # Re-run: 0 new rows inserted, dismissed row stays dismissed
            summary2 = scan_all_active_users(
                database_url=db_url,
                encryption_key_b64=TEST_KEY_B64,
                client_id="test-client-id",
                client_secret="test-client-secret-never-logged",
                http_client=client,
            )
            assert summary2.inserted_receipts == 0

    # Verify DB state
    with psycopg.connect(db_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT status, encrypted_refresh_token, access_token_expires_at, last_scanned_at FROM gmail_tokens WHERE user_id = %s",
                (user_ok,),
            )
            row_ok = cur.fetchone()
            assert row_ok is not None
            assert row_ok[0] == "active"
            assert decrypt_refresh_token(row_ok[1], user_ok, TEST_KEY_B64) == "1//rotated-refresh-token-ok"
            assert row_ok[2] is not None
            assert row_ok[3] is not None

            cur.execute(
                "SELECT status, last_error_code FROM gmail_tokens WHERE user_id = %s",
                (user_revoked,),
            )
            row_rev = cur.fetchone()
            assert row_rev == ("revoked", "invalid_grant")

            cur.execute(
                "SELECT status FROM parsed_receipts WHERE user_id = %s AND gmail_message_id = 'msg-dismissed-1'",
                (user_ok,),
            )
            assert cur.fetchone() == ("dismissed",)

            cur.execute(
                "SELECT COUNT(*) FROM parsed_receipts WHERE user_id = %s AND status = 'pending'",
                (user_ok,),
            )
            assert cur.fetchone() == (5,)

            # Cleanup test users
            cur.execute('DELETE FROM "AspNetUsers" WHERE "Id" IN (%s, %s, %s)', (user_ok, user_revoked, user_demo))
        conn.commit()

    # Verify logs contain NO body text, NO raw_snippet, NO tokens, NO client secret
    log_text = caplog.text
    assert "SENSITIVE_BODY_MARKER" not in log_text
    assert "secret-refresh-token" not in log_text
    assert "rotated-refresh-token-ok" not in log_text
    assert "ya29.mock-access-token" not in log_text
    assert "test-client-secret-never-logged" not in log_text


def test_scan_all_active_users_unit_mocked(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    import gmail_worker
    from db import ActiveGmailToken, InsertBatchResult

    user_ok = uuid4()
    user_revoked = uuid4()
    tokens = [
        ActiveGmailToken(user_ok, encrypt_refresh_token("1//rt-ok", user_ok, TEST_KEY_B64), None),
        ActiveGmailToken(user_revoked, encrypt_refresh_token("1//rt-rev", user_revoked, TEST_KEY_B64), None),
    ]

    inserted_records = []
    revoked_calls: list[tuple[UUID, str]] = []
    updated_calls: list[tuple[UUID, str]] = []
    scanned_at_calls: list[UUID] = []

    monkeypatch.setattr(gmail_worker, "fetch_active_gmail_tokens", lambda _url: tokens)
    monkeypatch.setattr(
        gmail_worker,
        "mark_gmail_token_revoked",
        lambda _url, uid, err: revoked_calls.append((uid, err)),
    )
    monkeypatch.setattr(
        gmail_worker,
        "update_refreshed_gmail_token",
        lambda **kw: updated_calls.append((kw["user_id"], kw["encrypted_refresh_token"])),
    )
    monkeypatch.setattr(
        gmail_worker,
        "update_gmail_token_last_scanned",
        lambda **kw: scanned_at_calls.append(kw["user_id"]),
    )

    def fake_insert(_url: str, _uid: UUID, recs):
        rec_list = list(recs)
        inserted_records.extend(rec_list)
        return InsertBatchResult(inserted=len(rec_list), skipped=0)

    monkeypatch.setattr(gmail_worker, "insert_pending_receipts_batch", fake_insert)

    messages_by_id = {
        "m-nf": _make_gmail_message("m-nf", "Netflix <info@mailer.netflix.com>", "Netflix receipt", "NT$390 Billing date: 2026-12-15"),
        "m-sp": _make_gmail_message("m-sp", "Spotify <no-reply@spotify.com>", "Spotify receipt", "Spotify Premium NT$149 Billing date: 2026-12-15"),
        "m-yt": _make_gmail_message("m-yt", "YouTube <no-reply@youtube.com>", "YouTube receipt", "YouTube Premium NT$199 Billing date: 2026-12-15"),
        "m-gp": _make_gmail_message("m-gp", "Google Play <googleplay-noreply@google.com>", "Order Receipt", "Order GPA.1. Google One 100 GB NT$65. Billing date: 2026-12-15."),
        "m-ap": _make_gmail_message("m-ap", "Apple <no_reply@email.apple.com>", "Your receipt from Apple", "Billing date: 2026-12-15. Item: Apple Music NT$165."),
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/token":
            if "1%2F%2Frt-rev" in request.content.decode("utf-8"):
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"access_token": "ya29.ok", "expires_in": 3600})
        if request.url.path == "/gmail/v1/users/me/messages":
            q = request.url.params.get("q", "")
            if "netflix.com" in q:
                return httpx.Response(200, json={"messages": [{"id": "m-nf"}]})
            if "spotify.com" in q:
                return httpx.Response(200, json={"messages": [{"id": "m-sp"}]})
            if "youtube.com" in q:
                return httpx.Response(200, json={"messages": [{"id": "m-yt"}]})
            if "googleplay-noreply@google.com" in q:
                return httpx.Response(200, json={"messages": [{"id": "m-yt"}, {"id": "m-gp"}]})
            if "email.apple.com" in q:
                return httpx.Response(200, json={"messages": [{"id": "m-ap"}]})
        if request.url.path.startswith("/gmail/v1/users/me/messages/"):
            mid = request.url.path.rsplit("/", 1)[-1]
            return httpx.Response(200, json=messages_by_id[mid])
        return httpx.Response(404)

    with caplog.at_level(logging.INFO):
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            summary = scan_all_active_users(
                database_url="postgresql://unused",
                encryption_key_b64=TEST_KEY_B64,
                client_id="cid",
                client_secret="csec",
                http_client=client,
            )

    assert summary.scanned_users == 1
    assert summary.revoked_users == 1
    assert summary.inserted_receipts == 5
    assert len(inserted_records) == 5
    assert revoked_calls == [(user_revoked, "invalid_grant")]
    assert len(updated_calls) == 1
    assert scanned_at_calls == [user_ok]
    assert decrypt_refresh_token(updated_calls[0][1], user_ok, TEST_KEY_B64) == "1//rt-ok"
    assert "csec" not in caplog.text
    assert "ya29.ok" not in caplog.text


def test_bad_messages_counted_for_http_500_and_corrupt_base64(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    import gmail_worker
    from db import ActiveGmailToken, InsertBatchResult

    user_ok = uuid4()
    tokens = [ActiveGmailToken(user_ok, encrypt_refresh_token("1//rt-ok", user_ok, TEST_KEY_B64), None)]
    monkeypatch.setattr(gmail_worker, "fetch_active_gmail_tokens", lambda _url: tokens)
    monkeypatch.setattr(gmail_worker, "update_refreshed_gmail_token", lambda **_kw: None)
    monkeypatch.setattr(gmail_worker, "update_gmail_token_last_scanned", lambda **_kw: None)
    monkeypatch.setattr(
        gmail_worker,
        "insert_pending_receipts_batch",
        lambda _u, _uid, recs: InsertBatchResult(inserted=len(list(recs)), skipped=0),
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/token":
            return httpx.Response(200, json={"access_token": "ya29.ok", "expires_in": 3600})
        if request.url.path == "/gmail/v1/users/me/messages":
            q = request.url.params.get("q", "")
            if "netflix.com" in q:
                return httpx.Response(
                    200,
                    json={"messages": [{"id": "m-good"}, {"id": "m-500"}, {"id": "m-bad64"}]},
                )
            return httpx.Response(200, json={"messages": []})
        if request.url.path == "/gmail/v1/users/me/messages/m-good":
            return httpx.Response(
                200,
                json=_make_gmail_message(
                    "m-good",
                    "Netflix <info@mailer.netflix.com>",
                    "Netflix receipt",
                    "NT$390 Billing date: 2026-12-15",
                ),
            )
        if request.url.path == "/gmail/v1/users/me/messages/m-500":
            return httpx.Response(500, json={"error": "server_error"})
        if request.url.path == "/gmail/v1/users/me/messages/m-bad64":
            return httpx.Response(
                200,
                json={
                    "id": "m-bad64",
                    "payload": {
                        "mimeType": "text/plain",
                        "headers": [
                            {"name": "From", "value": "Netflix <info@mailer.netflix.com>"},
                            {"name": "Subject", "value": "Netflix receipt"},
                        ],
                        "body": {"data": "!!!not-valid-base64!!!"},
                    },
                },
            )
        return httpx.Response(404)

    with caplog.at_level(logging.WARNING):
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            summary = scan_all_active_users(
                database_url="postgresql://unused",
                encryption_key_b64=TEST_KEY_B64,
                client_id="cid",
                client_secret="csec",
                http_client=client,
            )

    assert summary.scanned_users == 1
    assert summary.inserted_receipts == 1
    assert summary.bad_messages == 2
    assert "m-500" in caplog.text
    assert "m-bad64" in caplog.text


def test_token_persisted_immediately_after_refresh_even_when_gmail_list_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import gmail_worker
    from db import ActiveGmailToken

    user_ok = uuid4()
    tokens = [ActiveGmailToken(user_ok, encrypt_refresh_token("1//old-rt", user_ok, TEST_KEY_B64), None)]
    refreshed_writes: list[tuple[UUID, str, datetime | None]] = []
    last_scanned_writes: list[UUID] = []

    monkeypatch.setattr(gmail_worker, "fetch_active_gmail_tokens", lambda _url: tokens)
    monkeypatch.setattr(
        gmail_worker,
        "update_refreshed_gmail_token",
        lambda **kw: refreshed_writes.append(
            (kw["user_id"], kw["encrypted_refresh_token"], kw["access_token_expires_at"])
        ),
    )
    monkeypatch.setattr(
        gmail_worker,
        "update_gmail_token_last_scanned",
        lambda **kw: last_scanned_writes.append(kw["user_id"]),
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/token":
            return httpx.Response(
                200,
                json={
                    "access_token": "ya29.ok",
                    "expires_in": 3600,
                    "refresh_token": "1//rotated-rt",
                },
            )
        if request.url.path == "/gmail/v1/users/me/messages":
            return httpx.Response(500, json={"error": "gmail_down"})
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        summary = scan_all_active_users(
            database_url="postgresql://unused",
            encryption_key_b64=TEST_KEY_B64,
            client_id="cid",
            client_secret="csec",
            http_client=client,
        )

    assert summary.failed_users == 1
    assert summary.scanned_users == 0
    assert len(refreshed_writes) == 1
    assert decrypt_refresh_token(refreshed_writes[0][1], user_ok, TEST_KEY_B64) == "1//rotated-rt"
    assert refreshed_writes[0][2] is not None
    assert last_scanned_writes == []


def test_scan_gmail_cli_returns_nonzero_when_all_users_fail_and_quiets_httpx_logger(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import gmail_worker

    monkeypatch.setenv("DATABASE_URL", "postgresql://unused")
    monkeypatch.setenv("GMAIL_TOKEN_ENCRYPTION_KEY", TEST_KEY_B64)
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "cid")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "csec")
    monkeypatch.setattr(
        gmail_worker,
        "scan_all_active_users",
        lambda **_kw: gmail_worker.GmailScanSummary(
            scanned_users=0,
            revoked_users=0,
            failed_users=1,
            inserted_receipts=0,
            skipped_receipts=0,
            bad_messages=0,
        ),
    )

    exit_code = gmail_worker.main(["--scan-gmail"])
    assert exit_code == 1
    assert logging.getLogger("httpx").level == logging.WARNING
    assert logging.getLogger("httpcore").level == logging.WARNING
