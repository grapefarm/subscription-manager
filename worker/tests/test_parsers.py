from __future__ import annotations

from datetime import date
from decimal import Decimal
import json
from pathlib import Path
import sys
from uuid import uuid4

WORKER_ROOT = Path(__file__).resolve().parents[1]
if str(WORKER_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKER_ROOT))

from db import INSERT_PENDING_RECEIPT_SQL, build_insert_params
from gmail_worker import main as worker_main, process_messages
from parsers import parse_email_by_sender


def test_parse_netflix_tw_receipt() -> None:
    records = parse_email_by_sender(
        sender="Netflix <info@account.netflix.com>",
        subject="您的 Netflix 付款收據",
        body="感謝您使用 Netflix 標準方案。扣款日期：2026 年 12 月 15 日，金額 NT$390。",
        gmail_message_id="msg-nf-tw-001",
    )

    assert len(records) == 1
    rec = records[0]
    assert rec.provider == "netflix"
    assert rec.item_name == "Netflix Standard"
    assert isinstance(rec.amount, Decimal)
    assert rec.amount == Decimal("390.00")
    assert rec.currency == "TWD"
    assert rec.billing_date == date(2026, 12, 15)
    assert rec.cycle == "monthly"
    assert rec.category == "影音"
    assert rec.status == "pending"
    assert len(rec.raw_snippet) <= 500


def test_parse_netflix_en_receipt() -> None:
    records = parse_email_by_sender(
        sender="info@account.netflix.com",
        subject="Your Netflix billing receipt",
        body="Your Netflix Premium membership was billed $22.99 on December 14, 2026.",
        gmail_message_id="msg-nf-en-001",
    )

    assert len(records) == 1
    rec = records[0]
    assert rec.provider == "netflix"
    assert rec.item_name == "Netflix Premium"
    assert rec.amount == Decimal("22.99")
    assert rec.currency == "USD"
    assert rec.billing_date == date(2026, 12, 14)
    assert rec.status == "pending"


def test_parse_netflix_jp_receipt() -> None:
    records = parse_email_by_sender(
        sender="info@account.netflix.com",
        subject="Netflix お支払い領収書",
        body="ベーシックプランのご請求金額 ¥890、請求日 2026/12/10。",
        gmail_message_id="msg-nf-jp-001",
    )

    assert len(records) == 1
    rec = records[0]
    assert rec.provider == "netflix"
    assert rec.item_name == "Netflix Basic"
    assert rec.amount == Decimal("890.00")
    assert rec.currency == "JPY"
    assert rec.billing_date == date(2026, 12, 10)


def test_parse_spotify_tw_and_en_and_jp_receipts() -> None:
    tw = parse_email_by_sender(
        sender="Spotify <no-reply@spotify.com>",
        subject="Spotify 訂閱收據",
        body="您的 Spotify 個人方案已於 2026-12-20 扣款 NT$149。",
        gmail_message_id="msg-sp-tw-001",
    )
    en = parse_email_by_sender(
        sender="no-reply@spotify.com",
        subject="Your Spotify receipt",
        body="Spotify Family plan invoice for $19.99 on 2026-12-20.",
        gmail_message_id="msg-sp-en-001",
    )
    jp = parse_email_by_sender(
        sender="no-reply@spotify.com",
        subject="Spotify 領収書",
        body="Spotify 学割プランのお支払い ¥580 (2026年12月20日)。",
        gmail_message_id="msg-sp-jp-001",
    )

    assert len(tw) == 1
    assert tw[0].provider == "spotify"
    assert tw[0].item_name == "Spotify Premium"
    assert tw[0].amount == Decimal("149.00")
    assert tw[0].currency == "TWD"
    assert tw[0].category == "音樂"
    assert tw[0].cycle == "monthly"
    assert tw[0].status == "pending"

    assert len(en) == 1
    assert en[0].item_name == "Spotify Family"
    assert en[0].amount == Decimal("19.99")
    assert en[0].currency == "USD"

    assert len(jp) == 1
    assert jp[0].item_name == "Spotify Student"
    assert jp[0].amount == Decimal("580.00")
    assert jp[0].currency == "JPY"


def test_ignores_unrelated_sender_or_non_billing_email() -> None:
    unrelated = parse_email_by_sender(
        sender="newsletter@example.com",
        subject="Weekly digest",
        body="Here is your weekly update for NT$390.",
        gmail_message_id="msg-other-001",
    )
    promo = parse_email_by_sender(
        sender="info@account.netflix.com",
        subject="Top 10 shows on Netflix this week",
        body="Watch new releases tonight without any charge listed.",
        gmail_message_id="msg-nf-promo-001",
    )

    assert unrelated == []
    assert promo == []


def test_raw_snippet_is_truncated_to_500_chars() -> None:
    long_body = "扣款金額 NT$390 日期 2026-12-15 " + ("A" * 800)
    records = parse_email_by_sender(
        sender="info@account.netflix.com",
        subject="Netflix 收據",
        body=long_body,
        gmail_message_id="msg-nf-long-001",
    )

    assert len(records) == 1
    assert len(records[0].raw_snippet) == 500


def test_db_contract_targets_parsed_receipts_with_snake_case_and_conflict_key() -> None:
    sql_normalized = " ".join(INSERT_PENDING_RECEIPT_SQL.split())
    assert "INSERT INTO parsed_receipts" in sql_normalized
    assert "ON CONFLICT (user_id, gmail_message_id, item_name) DO NOTHING" in sql_normalized
    assert "Subscriptions" not in sql_normalized

    records = parse_email_by_sender(
        sender="info@account.netflix.com",
        subject="Netflix 收據",
        body="2026-12-15 扣款 NT$390",
        gmail_message_id="msg-nf-db-001",
    )
    params = build_insert_params(uuid4(), records[0])
    assert params["status"] == "pending"
    assert params["cycle"] == "monthly"
    assert params["amount"] == Decimal("390.00")
    assert isinstance(params["amount"], Decimal)


def test_worker_cli_dry_run(tmp_path: Path, capsys) -> None:
    sample_file = tmp_path / "messages.json"
    sample_file.write_text(
        json.dumps(
            [
                {
                    "sender": "info@account.netflix.com",
                    "subject": "Netflix 收據",
                    "body": "2026-12-15 扣款 NT$390",
                    "gmail_message_id": "msg-cli-1",
                },
                {
                    "sender": "no-reply@spotify.com",
                    "subject": "Spotify 收據",
                    "body": "2026-12-20 扣款 NT$149",
                    "gmail_message_id": "msg-cli-2",
                },
            ]
        ),
        encoding="utf-8",
    )

    parsed = process_messages(json.loads(sample_file.read_text(encoding="utf-8")))
    assert len(parsed) == 2

    exit_code = worker_main(
        ["--user-id", str(uuid4()), "--input-json", str(sample_file), "--dry-run"]
    )
    assert exit_code == 0
    captured = capsys.readouterr()
    assert "Parsed 2 pending receipt(s)" in captured.out
