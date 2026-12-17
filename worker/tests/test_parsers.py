from __future__ import annotations

from datetime import date
from decimal import Decimal
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

import psycopg
import pytest

WORKER_ROOT = Path(__file__).resolve().parents[1]
if str(WORKER_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKER_ROOT))

from db import (
    INSERT_PENDING_RECEIPT_SQL,
    build_insert_params,
    insert_pending_receipts_batch,
)
from gmail_worker import main as worker_main, process_messages
from parsers import ParsedReceiptRecord, parse_email_by_sender


def test_parse_netflix_tw_en_jp_with_next_billing_date() -> None:
    tw = parse_email_by_sender(
        sender="Netflix <info@account.netflix.com>",
        subject="您的 Netflix 付款收據",
        body="感謝您使用 Netflix 標準方案。扣款日：2026 年 12 月 15 日，下次扣款日：2027 年 1 月 15 日，金額 NT$390。",
        gmail_message_id="msg-nf-tw-001",
    )
    en = parse_email_by_sender(
        sender="info@account.netflix.com",
        subject="Your Netflix billing receipt",
        body="Netflix Premium billed $22.99. Billing date: December 14, 2026. Next billing date: January 14, 2027.",
        gmail_message_id="msg-nf-en-001",
    )
    jp = parse_email_by_sender(
        sender="info@account.netflix.com",
        subject="Netflix お支払い領収書",
        body="ベーシックプラン ¥890。請求日: 2026/12/10、次回請求日: 2027/01/10。",
        gmail_message_id="msg-nf-jp-001",
    )

    assert len(tw) == 1
    assert tw[0].provider == "netflix"
    assert tw[0].item_name == "Netflix"
    assert "標準方案" in tw[0].raw_snippet
    assert tw[0].amount == Decimal("390.00")
    assert tw[0].currency == "TWD"
    assert tw[0].billing_date == date(2026, 12, 15)
    assert tw[0].next_billing_date == date(2027, 1, 15)
    assert tw[0].category == "影音"
    assert tw[0].status == "pending"

    assert len(en) == 1
    assert en[0].item_name == "Netflix"
    assert en[0].amount == Decimal("22.99")
    assert en[0].currency == "USD"
    assert en[0].billing_date == date(2026, 12, 14)
    assert en[0].next_billing_date == date(2027, 1, 14)

    assert len(jp) == 1
    assert jp[0].item_name == "Netflix"
    assert jp[0].amount == Decimal("890.00")
    assert jp[0].currency == "JPY"
    assert jp[0].billing_date == date(2026, 12, 10)
    assert jp[0].next_billing_date == date(2027, 1, 10)


def test_parse_spotify_tw_en_jp_with_next_billing_date() -> None:
    tw = parse_email_by_sender(
        sender="Spotify <no-reply@spotify.com>",
        subject="Spotify 訂閱收據",
        body="您的 Spotify 個人方案扣款日期：2026-12-20，下次扣款日期：2027-01-20，金額 NT$149。",
        gmail_message_id="msg-sp-tw-001",
    )
    en = parse_email_by_sender(
        sender="no-reply@spotify.com",
        subject="Your Spotify receipt",
        body="Spotify Family invoice $19.99. Billing date: 2026-12-20. Next billing date: 2027-01-20.",
        gmail_message_id="msg-sp-en-001",
    )
    jp = parse_email_by_sender(
        sender="no-reply@spotify.com",
        subject="Spotify 領収書",
        body="Spotify 学割プラン ¥580 請求日 2026年12月20日 次回請求日 2027年1月20日。",
        gmail_message_id="msg-sp-jp-001",
    )

    assert len(tw) == 1
    assert tw[0].provider == "spotify"
    assert tw[0].item_name == "Spotify"
    assert tw[0].amount == Decimal("149.00")
    assert tw[0].currency == "TWD"
    assert tw[0].billing_date == date(2026, 12, 20)
    assert tw[0].next_billing_date == date(2027, 1, 20)
    assert tw[0].category == "音樂"
    assert tw[0].status == "pending"

    assert len(en) == 1
    assert en[0].item_name == "Spotify"
    assert "Family" in en[0].raw_snippet
    assert en[0].amount == Decimal("19.99")
    assert en[0].currency == "USD"
    assert en[0].billing_date == date(2026, 12, 20)
    assert en[0].next_billing_date == date(2027, 1, 20)

    assert len(jp) == 1
    assert jp[0].item_name == "Spotify"
    assert jp[0].amount == Decimal("580.00")
    assert jp[0].currency == "JPY"
    assert jp[0].billing_date == date(2026, 12, 20)
    assert jp[0].next_billing_date == date(2027, 1, 20)


def test_date_edge_cases_31st_reversed_order_and_missing_next_billing_date() -> None:
    day_31 = parse_email_by_sender(
        sender="info@account.netflix.com",
        subject="Netflix 收據",
        body="扣款日：2026-12-31，下次扣款日：2027-01-31，金額 NT$390。",
        gmail_message_id="msg-31st",
    )
    assert len(day_31) == 1
    assert day_31[0].billing_date == date(2026, 12, 31)
    assert day_31[0].next_billing_date == date(2027, 1, 31)

    next_first = parse_email_by_sender(
        sender="no-reply@spotify.com",
        subject="Spotify 收據",
        body="下次扣款日：2027-02-01，扣款日：2027-01-01，金額 NT$149。",
        gmail_message_id="msg-next-first",
    )
    assert len(next_first) == 1
    assert next_first[0].billing_date == date(2027, 1, 1)
    assert next_first[0].next_billing_date == date(2027, 2, 1)

    no_next = parse_email_by_sender(
        sender="info@account.netflix.com",
        subject="Netflix 收據",
        body="2026-12-15 已扣款 NT$390。",
        gmail_message_id="msg-no-next",
    )
    assert len(no_next) == 1
    assert no_next[0].billing_date == date(2026, 12, 15)
    assert no_next[0].next_billing_date is None


def test_html_only_emails_split_tags_and_entities() -> None:
    split_tags = parse_email_by_sender(
        sender="info@account.netflix.com",
        subject="<span>Netflix</span> 收據",
        body=(
            "<html><body><div><p>扣款日：2026-12-15</p>"
            "<p>金額：<span>NT$</span><strong>390</strong></p>"
            "<p>下次扣款日：2027-01-15</p></div></body></html>"
        ),
        gmail_message_id="msg-html-split",
    )
    assert len(split_tags) == 1
    assert split_tags[0].amount == Decimal("390.00")
    assert split_tags[0].currency == "TWD"
    assert split_tags[0].billing_date == date(2026, 12, 15)
    assert split_tags[0].next_billing_date == date(2027, 1, 15)
    assert "<" not in split_tags[0].raw_snippet
    assert ">" not in split_tags[0].raw_snippet

    entity_email = parse_email_by_sender(
        sender="no-reply@spotify.com",
        subject="Your Spotify Receipt",
        body="<div>Billing date: 2026-12-20<br/>Total: &#36;15.99</div>",
        gmail_message_id="msg-html-entity",
    )
    assert len(entity_email) == 1
    assert entity_email[0].amount == Decimal("15.99")
    assert entity_email[0].currency == "USD"
    assert "$15.99" in entity_email[0].raw_snippet


def test_bad_emails_gracefully_skipped_without_raising() -> None:
    # Missing date and no received_date -> must NOT fall back to date.today()
    assert (
        parse_email_by_sender(
            sender="info@account.netflix.com",
            subject="Netflix 收據",
            body="金額 NT$390",
            gmail_message_id="msg-no-date",
        )
        == []
    )
    # Out-of-range amount (> 999,999,999.99)
    assert (
        parse_email_by_sender(
            sender="info@account.netflix.com",
            subject="Netflix 收據",
            body="2026-12-15 金額 NT$1000000000.00",
            gmail_message_id="msg-huge-amt",
        )
        == []
    )
    # Out-of-range date (1999 / 2101)
    assert (
        parse_email_by_sender(
            sender="info@account.netflix.com",
            subject="Netflix 收據",
            body="1999-12-31 金額 NT$390",
            gmail_message_id="msg-old-date",
        )
        == []
    )
    # Empty gmail_message_id
    assert (
        parse_email_by_sender(
            sender="info@account.netflix.com",
            subject="Netflix 收據",
            body="2026-12-15 金額 NT$390",
            gmail_message_id="   ",
        )
        == []
    )

    with pytest.raises(ValueError):
        ParsedReceiptRecord(
            provider="netflix",
            item_name="Netflix",
            amount=Decimal("0.00"),
            currency="TWD",
            billing_date=date(2026, 12, 15),
            gmail_message_id="msg-0",
            raw_snippet="test",
        )


def test_process_messages_handles_non_dict_and_bad_received_date() -> None:
    parsed = process_messages(
        [
            "not-a-dict",
            123,
            {
                "sender": "info@account.netflix.com",
                "subject": "Netflix 收據",
                "body": "金額 NT$390",
                "gmail_message_id": "msg-bad-recv-date",
                "received_date": "not-a-date",
            },
            {
                "sender": "no-reply@spotify.com",
                "subject": "Spotify 收據",
                "body": "2026-12-20 金額 NT$149",
                "gmail_message_id": "msg-valid-after-bad",
                "received_date": "invalid",
            },
        ]
    )
    assert len(parsed) == 1
    assert parsed[0].gmail_message_id == "msg-valid-after-bad"


def test_ignores_unrelated_sender_or_non_billing_email() -> None:
    assert (
        parse_email_by_sender(
            sender="newsletter@example.com",
            subject="Weekly digest",
            body="Here is your weekly update for NT$390 on 2026-12-15.",
            gmail_message_id="msg-other-001",
        )
        == []
    )
    assert (
        parse_email_by_sender(
            sender="info@account.netflix.com",
            subject="Top 10 shows on Netflix this week",
            body="Watch new releases tonight without any charge listed.",
            gmail_message_id="msg-nf-promo-001",
        )
        == []
    )


def test_raw_snippet_is_truncated_to_500_chars() -> None:
    long_body = "2026-12-15 扣款金額 NT$390 " + ("A" * 800)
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

    exit_code = worker_main(
        ["--user-id", str(uuid4()), "--input-json", str(sample_file), "--dry-run"]
    )
    assert exit_code == 0
    captured = capsys.readouterr()
    assert "Parsed 2 pending receipt(s)" in captured.out


@pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"),
    reason="TEST_DATABASE_URL not set; skipping PostgreSQL integration test",
)
def test_postgres_insert_savepoint_and_conflict_dedup() -> None:
    db_url = os.environ["TEST_DATABASE_URL"]
    user_id = uuid4()

    with psycopg.connect(db_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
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
                    raw_snippet varchar(500) NOT NULL,
                    cycle varchar(20) NOT NULL CHECK (cycle IN ('monthly','quarterly','yearly')),
                    category varchar(32) NULL,
                    status varchar(20) NOT NULL CHECK (status IN ('pending','confirmed','dismissed')),
                    created_at timestamptz NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS ix_parsed_receipts_dedup
                    ON parsed_receipts (user_id, gmail_message_id, item_name);
                """
            )
        conn.commit()

    valid_record = ParsedReceiptRecord(
        provider="netflix",
        item_name="Netflix",
        amount=Decimal("390.00"),
        currency="TWD",
        billing_date=date(2026, 12, 15),
        next_billing_date=date(2027, 1, 15),
        gmail_message_id="msg-pg-it-001",
        raw_snippet="Netflix NT$390",
        cycle="monthly",
        category=None,
        status="pending",
    )
    # Row that fails DB constraint (char_length(currency) = 3) to verify per-row savepoint isolation
    bad_db_record = ParsedReceiptRecord(
        provider="spotify",
        item_name="Spotify",
        amount=Decimal("149.00"),
        currency="ABCD",
        billing_date=date(2026, 12, 20),
        gmail_message_id="msg-pg-it-bad",
        raw_snippet="Spotify NT$149",
        cycle="monthly",
        category=None,
        status="pending",
    )

    first = insert_pending_receipts_batch(db_url, user_id, [bad_db_record, valid_record])
    assert first.inserted == 1
    assert first.skipped == 1

    duplicate = insert_pending_receipts_batch(db_url, user_id, [valid_record])
    assert duplicate.inserted == 0
    assert duplicate.skipped == 1

    with psycopg.connect(db_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT item_name, category, status, next_billing_date FROM parsed_receipts WHERE user_id = %s",
                (user_id,),
            )
            rows = cur.fetchall()
            assert rows == [("Netflix", None, "pending", date(2027, 1, 15))]


def test_parse_youtube_tw_en_jp_and_youtube_music() -> None:
    tw = parse_email_by_sender(
        sender="YouTube <noreply@youtube.com>",
        subject="您的 YouTube Premium 收據",
        body="扣款日：2026-12-15，下次扣款日：2027-01-15，總計 NT$199。",
        gmail_message_id="msg-yt-tw-001",
    )
    en_music = parse_email_by_sender(
        sender="noreply@youtube.com",
        subject="Your YouTube Music receipt",
        body="Billing date: 2026-12-15. Next billing date: 2027-01-15. Total: $10.99",
        gmail_message_id="msg-yt-en-music-001",
    )
    jp = parse_email_by_sender(
        sender="noreply@youtube.com",
        subject="YouTube 領収書",
        body="請求日: 2026/12/15 次回請求日: 2027/01/15 合計 ¥1,280",
        gmail_message_id="msg-yt-jp-001",
    )

    assert len(tw) == 1
    assert tw[0].provider == "youtube"
    assert tw[0].item_name == "YouTube"
    assert tw[0].category == "影音"
    assert tw[0].amount == Decimal("199.00")
    assert tw[0].next_billing_date == date(2027, 1, 15)

    assert len(en_music) == 1
    assert en_music[0].item_name == "YouTube Music"
    assert en_music[0].category == "音樂"
    assert en_music[0].amount == Decimal("10.99")

    assert len(jp) == 1
    assert jp[0].item_name == "YouTube"
    assert jp[0].amount == Decimal("1280.00")
    assert jp[0].currency == "JPY"


def test_parse_google_play_and_cross_provider_dedup() -> None:
    gp = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body="Order GPA.1234-5678-9012-34567. Item: YouTube Premium NT$199. Billing date: 2026-12-15. Total: NT$199",
        gmail_message_id="msg-gp-001",
    )
    assert len(gp) == 1
    assert gp[0].provider == "google_play"
    assert gp[0].item_name == "YouTube"
    assert gp[0].amount == Decimal("199.00")
    assert gp[0].category == "影音"

    different_emails_same_provider = process_messages(
        [
            {
                "sender": "Google Play <googleplay-noreply@google.com>",
                "subject": "Your Google Play Order Receipt",
                "body": "Order GPA.1234-5678-9012-34567. Item: YouTube Premium NT$199. Billing date: 2026-12-15.",
                "gmail_message_id": "msg-gp-dup-1",
            },
            {
                "sender": "Google Play <googleplay-noreply@google.com>",
                "subject": "Your Google Play Order Receipt",
                "body": "Order GPA.1234-5678-9012-34567. Item: YouTube Premium NT$199. Billing date: 2026-12-15.",
                "gmail_message_id": "msg-gp-dup-2",
            },
        ]
    )
    assert len(different_emails_same_provider) == 2

    same_email_deduped = process_messages(
        [
            {
                "sender": "Google Play <googleplay-noreply@google.com>",
                "subject": "Your Google Play Order Receipt",
                "body": "Order GPA.1. Item: YouTube Premium NT$199. Billing date: 2026-12-15.",
                "gmail_message_id": "msg-gp-same-1",
            },
            {
                "sender": "Google Play <googleplay-noreply@google.com>",
                "subject": "Your Google Play Order Receipt",
                "body": "Order GPA.1. Item: YouTube Premium NT$199. Billing date: 2026-12-15.",
                "gmail_message_id": "msg-gp-same-1",
            },
        ]
    )
    assert len(same_email_deduped) == 1

    cross_provider_kept = process_messages(
        [
            {
                "sender": "Google Play <googleplay-noreply@google.com>",
                "subject": "Your Google Play Order Receipt",
                "body": "Order GPA.1111. Item: Spotify Premium NT$149. Billing date: 2026-12-20.",
                "gmail_message_id": "msg-gp-sp-1",
            },
            {
                "sender": "Apple <no_reply@email.apple.com>",
                "subject": "Your receipt from Apple",
                "body": "Billing date: 2026-12-20. Item: Spotify Premium NT$149.",
                "gmail_message_id": "msg-apple-sp-1",
            },
        ]
    )
    assert len(cross_provider_kept) == 2
    assert {r.provider for r in cross_provider_kept} == {"google_play", "apple"}


def test_parse_apple_total_priority_and_multi_item_split() -> None:
    subtotal_vs_total = parse_email_by_sender(
        sender="Apple <no_reply@email.apple.com>",
        subject="Your receipt from Apple",
        body=(
            "<div>Apple TV+</div><div>Billing date: 2026-12-15</div>"
            "<div>Subtotal: $9.99</div><div>Total: $10.99</div>"
        ),
        gmail_message_id="msg-apple-total-001",
    )
    assert len(subtotal_vs_total) == 1
    assert subtotal_vs_total[0].provider == "apple"
    assert subtotal_vs_total[0].item_name == "Apple TV"
    assert subtotal_vs_total[0].amount == Decimal("10.99")
    assert subtotal_vs_total[0].category == "影音"

    multi = parse_email_by_sender(
        sender="no_reply@email.apple.com",
        subject="Your receipt from Apple",
        body=(
            "<html><body>"
            "<div>Billing date: 2026-12-10</div>"
            "<div>Item: iCloud+ 200GB (Annual) NT$300</div>"
            "<div>Item: Apple Music NT$165</div>"
            "<div>Subtotal: NT$465</div>"
            "<div>Total: NT$465</div>"
            "</body></html>"
        ),
        gmail_message_id="msg-apple-multi-001",
    )
    assert len(multi) == 2
    assert multi[0].item_name == "iCloud+"
    assert multi[0].amount == Decimal("300.00")
    assert multi[0].cycle == "yearly"
    assert multi[1].item_name == "Apple Music"
    assert multi[1].amount == Decimal("165.00")
    assert multi[1].cycle == "monthly"


def test_db_rejects_oversized_currency_and_gmail_message_id_without_truncating() -> None:
    oversized_currency = ParsedReceiptRecord(
        provider="apple",
        item_name="Apple TV",
        amount=Decimal("250.00"),
        currency="TOOLONGCUR",
        billing_date=date(2026, 12, 15),
        gmail_message_id="msg-ok-id",
        raw_snippet="Apple TV",
    )
    with pytest.raises(ValueError):
        build_insert_params(uuid4(), oversized_currency)

    oversized_id = ParsedReceiptRecord(
        provider="apple",
        item_name="Apple TV",
        amount=Decimal("250.00"),
        currency="TWD",
        billing_date=date(2026, 12, 15),
        gmail_message_id="m" * 129,
        raw_snippet="Apple TV",
    )
    with pytest.raises(ValueError):
        build_insert_params(uuid4(), oversized_id)


def test_google_play_and_apple_strip_storage_and_cycle_suffixes() -> None:
    gp = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body="Order GPA.9999-0001. Item: Google One 2 TB NT$330. Billing date: 2026-12-15.",
        gmail_message_id="msg-gp-g1-2tb",
    )
    assert len(gp) == 1
    assert gp[0].item_name == "Google One"
    assert gp[0].category == "雲端"

    apple_yearly = parse_email_by_sender(
        sender="Apple <no_reply@email.apple.com>",
        subject="Your receipt from Apple",
        body="Billing date: 2026-12-10. Item: iCloud+ 年繳 NT$900.",
        gmail_message_id="msg-apple-icloud-yr",
    )
    assert len(apple_yearly) == 1
    assert apple_yearly[0].item_name == "iCloud+"
    assert apple_yearly[0].cycle == "yearly"
    assert apple_yearly[0].category == "雲端"


def test_youtube_premium_family_with_music_promo_stays_youtube_video() -> None:
    records = parse_email_by_sender(
        sender="YouTube <noreply@youtube.com>",
        subject="Your YouTube Premium Family receipt",
        body=(
            "Billing date: 2026-12-15. Total: NT$479. "
            "Enjoy ad-free YouTube and try YouTube Music with your family membership!"
        ),
        gmail_message_id="msg-yt-prem-family",
    )
    assert len(records) == 1
    assert records[0].item_name == "YouTube"
    assert records[0].category == "影音"


def test_apple_html_table_without_item_labels_splits_rows_and_skips_totals() -> None:
    html_table_email = """
    <html><body>
      <table>
        <tr><th>Description</th><th>Price</th></tr>
        <tr><td>iCloud+ 年繳</td><td>NT$900</td></tr>
        <tr><td>Apple Music</td><td>NT$165</td></tr>
        <tr><td>Subtotal</td><td>NT$1,065</td></tr>
        <tr><td>Total</td><td>NT$1,065</td></tr>
      </table>
      <p>Billing date: 2026-12-10</p>
    </body></html>
    """
    records = parse_email_by_sender(
        sender="Apple <no_reply@email.apple.com>",
        subject="Your receipt from Apple",
        body=html_table_email,
        gmail_message_id="msg-apple-table-no-label",
    )
    assert len(records) == 2
    assert records[0].item_name == "iCloud+"
    assert records[0].amount == Decimal("900.00")
    assert records[0].cycle == "yearly"
    assert records[0].category == "雲端"
    assert records[1].item_name == "Apple Music"
    assert records[1].amount == Decimal("165.00")
    assert records[1].cycle == "monthly"
    assert records[1].category == "音樂"


def test_same_normalized_item_in_one_email_sums_amounts_and_keeps_details() -> None:
    html_same_items = """
    <html><body>
      <table>
        <tr><td>iCloud+ 50GB</td><td>NT$30</td></tr>
        <tr><td>iCloud+ 200GB</td><td>NT$90</td></tr>
      </table>
      <p>Billing date: 2026-12-10</p>
    </body></html>
    """
    records = parse_email_by_sender(
        sender="Apple <no_reply@email.apple.com>",
        subject="Your receipt from Apple",
        body=html_same_items,
        gmail_message_id="msg-apple-icloud-sum",
    )
    assert len(records) == 1
    assert records[0].item_name == "iCloud+"
    assert records[0].amount == Decimal("120.00")
    assert "50GB" in records[0].raw_snippet
    assert "200GB" in records[0].raw_snippet


def test_google_play_spotify_category_follows_service() -> None:
    gp_spotify = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body="Order GPA.5555-6666. Item: Spotify Premium NT$149. Billing date: 2026-12-20.",
        gmail_message_id="msg-gp-spotify",
    )
    assert len(gp_spotify) == 1
    assert gp_spotify[0].provider == "google_play"
    assert gp_spotify[0].item_name == "Spotify"
    assert gp_spotify[0].category == "音樂"


def test_youtube_music_premium_subject_is_music() -> None:
    yt_music_prem = parse_email_by_sender(
        sender="YouTube <noreply@youtube.com>",
        subject="Your YouTube Music Premium receipt",
        body="Billing date: 2026-12-15. Total: NT$149.",
        gmail_message_id="msg-yt-music-prem",
    )
    assert len(yt_music_prem) == 1
    assert yt_music_prem[0].item_name == "YouTube Music"
    assert yt_music_prem[0].category == "音樂"


def test_html_table_skips_multilang_tax_shipping_payment_and_keeps_first_cell_only() -> None:
    html_email = """
    <html><body>
      <table>
        <tr><th>Item</th><th>Plan</th><th>Amount</th></tr>
        <tr><td>iCloud+ with 200GB storage</td><td>Monthly plan</td><td>NT$90</td></tr>
        <tr><td>iCloud+</td><td>Annual subscription</td><td>NT$900</td></tr>
        <tr><td>營業稅</td><td></td><td>NT$45</td></tr>
        <tr><td>稅額</td><td></td><td>NT$10</td></tr>
        <tr><td>實付金額</td><td></td><td>NT$990</td></tr>
        <tr><td>消費税</td><td></td><td>¥100</td></tr>
        <tr><td>消費稅</td><td></td><td>¥100</td></tr>
        <tr><td>税</td><td></td><td>¥50</td></tr>
        <tr><td>Estimated VAT (5%)</td><td></td><td>$1.00</td></tr>
        <tr><td>GST</td><td></td><td>$1.00</td></tr>
        <tr><td>Sales Tax</td><td></td><td>$1.50</td></tr>
        <tr><td>Shipping &amp; Handling</td><td></td><td>$5.00</td></tr>
        <tr><td>Amount Paid</td><td></td><td>NT$990</td></tr>
        <tr><td>Payment</td><td>Visa 1234</td><td>NT$990</td></tr>
      </table>
      <p>Billing date: 2026-12-10</p>
    </body></html>
    """
    records = parse_email_by_sender(
        sender="Apple <no_reply@email.apple.com>",
        subject="Your receipt from Apple",
        body=html_email,
        gmail_message_id="msg-apple-tax-and-first-cell",
    )
    assert len(records) == 1
    assert records[0].item_name == "iCloud+"
    assert records[0].amount == Decimal("990.00")
    assert records[0].category == "雲端"

    # Separate single-item check for Plan column not merging into name & setting cycle=yearly
    plan_col_email = """
    <html><body>
      <table>
        <tr><td>iCloud+</td><td>Annual subscription</td><td>NT$900</td></tr>
        <tr><td>VAT</td><td></td><td>NT$45</td></tr>
      </table>
      <p>Billing date: 2026-12-10</p>
    </body></html>
    """
    plan_records = parse_email_by_sender(
        sender="Apple <no_reply@email.apple.com>",
        subject="Your receipt from Apple",
        body=plan_col_email,
        gmail_message_id="msg-apple-plan-col",
    )
    assert len(plan_records) == 1
    assert plan_records[0].item_name == "iCloud+"
    assert plan_records[0].cycle == "yearly"
    assert plan_records[0].amount == Decimal("900.00")


def test_youtube_item_line_stops_before_amount_and_ignores_trailing_music_promo() -> None:
    records = parse_email_by_sender(
        sender="YouTube <noreply@youtube.com>",
        subject="Your YouTube receipt",
        body=(
            "<p>Billing date: 2026-12-15</p>"
            "<p>Item: YouTube Premium NT$199</p>"
            "<p>Also try YouTube Music Premium free.</p>"
        ),
        gmail_message_id="msg-yt-item-trailing-promo",
    )
    assert len(records) == 1
    assert records[0].item_name == "YouTube"
    assert records[0].category == "影音"
    assert records[0].amount == Decimal("199.00")


def test_youtube_item_line_with_promo_between_item_and_amount_stays_youtube_video() -> None:
    paragraph_html = parse_email_by_sender(
        sender="YouTube <noreply@youtube.com>",
        subject="Your YouTube receipt",
        body=(
            "<p>Billing date: 2026-12-16</p>"
            "<p>Item: YouTube Premium</p>"
            "<p>Also try YouTube Music Premium free.</p>"
            "<p>Amount NT$199</p>"
        ),
        gmail_message_id="msg-yt-item-para-promo",
    )
    assert len(paragraph_html) == 1
    assert paragraph_html[0].item_name == "YouTube"
    assert paragraph_html[0].category == "影音"
    assert paragraph_html[0].amount == Decimal("199.00")

    sentence_text = parse_email_by_sender(
        sender="YouTube <noreply@youtube.com>",
        subject="Your YouTube receipt",
        body=(
            "Item: YouTube Premium. Also try YouTube Music Premium free. "
            "Billing date: 2026-12-16. Amount NT$199."
        ),
        gmail_message_id="msg-yt-item-sentence-promo",
    )
    assert len(sentence_text) == 1
    assert sentence_text[0].item_name == "YouTube"
    assert sentence_text[0].category == "影音"
    assert sentence_text[0].amount == Decimal("199.00")


def test_youtube_tv_and_youtube_kids_remain_separate_from_youtube() -> None:
    html_table = """
    <html><body>
      <table>
        <tr><td>YouTube TV</td><td>NT$2,500</td></tr>
        <tr><td>YouTube Kids</td><td>NT$120</td></tr>
        <tr><td>YouTube Premium</td><td>NT$199</td></tr>
      </table>
      <p>Billing date: 2026-12-15</p>
    </body></html>
    """
    records = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body=html_table,
        gmail_message_id="msg-gp-yt-variants",
    )
    assert len(records) == 3
    by_name = {r.item_name: r for r in records}
    assert set(by_name.keys()) == {"YouTube TV", "YouTube Kids", "YouTube"}
    assert by_name["YouTube TV"].amount == Decimal("2500.00")
    assert by_name["YouTube Kids"].amount == Decimal("120.00")
    assert by_name["YouTube"].amount == Decimal("199.00")


def test_youtube_sender_tv_and_kids_stay_distinct_from_youtube() -> None:
    tv = parse_email_by_sender(
        sender="YouTube <noreply@youtube.com>",
        subject="Your YouTube TV receipt",
        body="Billing date: 2026-12-15. Item: YouTube TV NT$2,500.",
        gmail_message_id="msg-yt-sender-tv",
    )
    assert len(tv) == 1
    assert tv[0].provider == "youtube"
    assert tv[0].item_name == "YouTube TV"
    assert tv[0].category == "影音"
    assert tv[0].amount == Decimal("2500.00")

    kids = parse_email_by_sender(
        sender="YouTube <noreply@youtube.com>",
        subject="Your YouTube receipt",
        body="Billing date: 2026-12-15. Item: YouTube Kids NT$149.",
        gmail_message_id="msg-yt-sender-kids",
    )
    assert len(kids) == 1
    assert kids[0].provider == "youtube"
    assert kids[0].item_name == "YouTube Kids"
    assert kids[0].category == "影音"
    assert kids[0].amount == Decimal("149.00")


def test_google_play_and_apple_item_lines_ignore_promo_between_item_and_amount() -> None:
    gp = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body=(
            "<p>Order GPA.1111-2222</p><p>Billing date: 2026-12-16</p>"
            "<p>Item: YouTube Premium</p><p>Also try YouTube Music Premium free.</p>"
            "<p>Amount NT$199</p>"
        ),
        gmail_message_id="msg-gp-item-promo",
    )
    assert len(gp) == 1
    assert gp[0].item_name == "YouTube"
    assert gp[0].category == "影音"
    assert gp[0].amount == Decimal("199.00")

    apple = parse_email_by_sender(
        sender="Apple <no_reply@email.apple.com>",
        subject="Your receipt from Apple",
        body=(
            "<p>Billing date: 2026-12-16</p>"
            "<p>Item: YouTube Premium</p><p>Also try YouTube Music Premium free.</p>"
            "<p>Amount NT$199</p>"
        ),
        gmail_message_id="msg-apple-item-promo",
    )
    assert len(apple) == 1
    assert apple[0].item_name == "YouTube"
    assert apple[0].category == "影音"
    assert apple[0].amount == Decimal("199.00")


def test_google_play_unlabeled_body_ignores_tv_and_kids_ads() -> None:
    records = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body=(
            "Order GPA.3333-4444. Billing date: 2026-12-16. "
            "YouTube Premium NT$199. Watch live TV with YouTube TV or Kids love YouTube Kids."
        ),
        gmail_message_id="msg-gp-unlabeled-promo",
    )
    assert len(records) == 1
    assert records[0].item_name == "YouTube"
    assert records[0].category == "影音"


def test_apple_subject_only_youtube_tv_and_kids() -> None:
    tv = parse_email_by_sender(
        sender="Apple <no_reply@email.apple.com>",
        subject="Your YouTube TV receipt",
        body="Billing date: 2026-12-16. Total: NT$2,500.",
        gmail_message_id="msg-apple-subj-tv",
    )
    assert len(tv) == 1
    assert tv[0].item_name == "YouTube TV"
    assert tv[0].category == "影音"

    kids = parse_email_by_sender(
        sender="Apple <no_reply@email.apple.com>",
        subject="Your YouTube Kids receipt",
        body="Billing date: 2026-12-16. Total: NT$149.",
        gmail_message_id="msg-apple-subj-kids",
    )
    assert len(kids) == 1
    assert kids[0].item_name == "YouTube Kids"
    assert kids[0].category == "影音"


def test_google_play_unlabeled_product_next_to_amount_distinguishes_tv_and_kids() -> None:
    tv = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body="Order GPA.1. YouTube TV NT$2,500. Billing date: 2026-12-16.",
        gmail_message_id="msg-gp-unlabeled-tv",
    )
    assert len(tv) == 1
    assert tv[0].item_name == "YouTube TV"
    assert tv[0].category == "影音"
    assert tv[0].amount == Decimal("2500.00")

    kids = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body="YouTube Kids NT$149. Billing date: 2026-12-16.",
        gmail_message_id="msg-gp-unlabeled-kids",
    )
    assert len(kids) == 1
    assert kids[0].item_name == "YouTube Kids"
    assert kids[0].category == "影音"
    assert kids[0].amount == Decimal("149.00")

    prem_with_tv_ad = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body="YouTube Premium NT$199. Billing date: 2026-12-16. Watch live TV with YouTube TV.",
        gmail_message_id="msg-gp-unlabeled-prem-tv-ad",
    )
    assert len(prem_with_tv_ad) == 1
    assert prem_with_tv_ad[0].item_name == "YouTube"
    assert prem_with_tv_ad[0].category == "影音"
    assert prem_with_tv_ad[0].amount == Decimal("199.00")


def test_google_play_unlabeled_ignores_leading_ads_and_greetings_before_amount() -> None:
    cases = [
        (
            "Thanks for trying YouTube Music! Order GPA.1. YouTube Premium NT$199. Billing date: 2026-12-16.",
            "YouTube",
            "影音",
            Decimal("199.00"),
            "msg-gp-lead-ad-1",
        ),
        (
            "Watch YouTube TV. Order GPA.1. YouTube Premium NT$199. Billing date: 2026-12-16.",
            "YouTube",
            "影音",
            Decimal("199.00"),
            "msg-gp-lead-ad-2",
        ),
        (
            "Thanks for trying YouTube Music! Order GPA.1. ChatGPT Plus NT$650. Billing date: 2026-12-16.",
            "ChatGPT",
            "工具",
            Decimal("650.00"),
            "msg-gp-lead-ad-3",
        ),
        (
            "Watch YouTube TV. Order GPA.1. Spotify Premium NT$149. Billing date: 2026-12-16.",
            "Spotify",
            "音樂",
            Decimal("149.00"),
            "msg-gp-lead-ad-4",
        ),
        (
            "<p>Try YouTube Music Premium free</p><p>YouTube Premium NT$199</p><p>Billing date: 2026-12-16</p>",
            "YouTube",
            "影音",
            Decimal("199.00"),
            "msg-gp-lead-ad-html",
        ),
    ]

    for body, expected_name, expected_cat, expected_amt, msg_id in cases:
        records = parse_email_by_sender(
            sender="Google Play <googleplay-noreply@google.com>",
            subject="Your Google Play Order Receipt",
            body=body,
            gmail_message_id=msg_id,
        )
        assert len(records) == 1
        assert records[0].item_name == expected_name
        assert records[0].category == expected_cat
        assert records[0].amount == expected_amt


def test_pr10a_unknown_services_trailing_currency_and_sales_tax_whole_row() -> None:
    disney_unlabeled = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body="Order GPA.7777. Disney+ NT$270. Billing date: 2026-12-16.",
        gmail_message_id="msg-gp-disney-unlabeled",
    )
    assert len(disney_unlabeled) == 1
    assert disney_unlabeled[0].item_name == "Google Play"

    disney = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body="Order GPA.7777. Item: Disney+ NT$270. Billing date: 2026-12-16.",
        gmail_message_id="msg-gp-disney",
    )
    assert len(disney) == 1
    assert disney[0].item_name == "Disney+"
    assert disney[0].category == "影音"

    duolingo = parse_email_by_sender(
        sender="Apple <no_reply@email.apple.com>",
        subject="Your receipt from Apple",
        body="Billing date: 2026-12-16. Item: Duolingo Super 165 TWD.",
        gmail_message_id="msg-apple-duolingo-twd",
    )
    assert len(duolingo) == 1
    assert duolingo[0].item_name == "Duolingo Super"
    assert duolingo[0].category is None
    assert duolingo[0].amount == Decimal("165.00")
    assert duolingo[0].currency == "TWD"

    sales_tax_item = parse_email_by_sender(
        sender="Apple <no_reply@email.apple.com>",
        subject="Your receipt from Apple",
        body=(
            "<html><body><table>"
            "<tr><td>Sales Tax Helper</td><td>NT$199</td></tr>"
            "<tr><td>Sales Tax</td><td>NT$10</td></tr>"
            "</table><p>Billing date: 2026-12-16</p></body></html>"
        ),
        gmail_message_id="msg-apple-sales-tax-item",
    )
    assert len(sales_tax_item) == 1
    assert sales_tax_item[0].item_name == "Sales Tax Helper"
    assert sales_tax_item[0].amount == Decimal("199.00")


def test_pr10a_round14_deferred_boundary_cases() -> None:
    cases = [
        ("YouTube Premium - try YouTube TV NT$199. Billing date: 2026-12-16.", "YouTube", "影音", Decimal("199.00"), "msg-b1"),
        ("YouTube Premium: watch YouTube Kids NT$199. Billing date: 2026-12-16.", "YouTube", "影音", Decimal("199.00"), "msg-b2"),
        ("<span>Try YouTube TV</span> Your <span>YouTube Premium</span> membership NT$199. Billing date: 2026-12-16.", "YouTube", "影音", Decimal("199.00"), "msg-b3"),
        ("YouTube-TV NT$2,500. Billing date: 2026-12-16.", "YouTube TV", "影音", Decimal("2500.00"), "msg-b4"),
        ("YouTube Music? Premium NT$149. Billing date: 2026-12-16.", "YouTube Music", "音樂", Decimal("149.00"), "msg-b5"),
        ("YouTube (Kids) NT$149. Billing date: 2026-12-16.", "YouTube Kids", "影音", Decimal("149.00"), "msg-b6a"),
        ("YouTube (Music) NT$149. Billing date: 2026-12-16.", "YouTube Music", "音樂", Decimal("149.00"), "msg-b6b"),
        ("(promo: YouTube TV) (YouTube Premium) NT$199. Billing date: 2026-12-16.", "YouTube", "影音", Decimal("199.00"), "msg-b7"),
        ("<p>Netflix</p><p>Standard</p><p>NT$390</p><p>Billing date: 2026-12-16</p>", "Netflix", "影音", Decimal("390.00"), "msg-b8"),
        ("Thanks for trying YouTube Music, YouTube Premium NT$199. Billing date: 2026-12-16.", "YouTube", "影音", Decimal("199.00"), "msg-b9"),
    ]
    for body, expected_name, expected_cat, expected_amt, msg_id in cases:
        records = parse_email_by_sender(
            sender="Google Play <googleplay-noreply@google.com>",
            subject="Your Google Play Order Receipt",
            body=body,
            gmail_message_id=msg_id,
        )
        assert len(records) == 1, f"Failed for {msg_id}: {records}"
        assert records[0].item_name == expected_name
        assert records[0].category == expected_cat
        assert records[0].amount == expected_amt

    garbage = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body="Order GPA.1. Item: Item: NT$100. Billing date: 2026-12-16.",
        gmail_message_id="msg-garbage-item",
    )
    assert garbage == []

    # Merged raw_snippet over 1000 chars truncates with ellipsis
    long_note = "A" * 600
    merged_long = parse_email_by_sender(
        sender="Apple <no_reply@email.apple.com>",
        subject="Your receipt from Apple",
        body=(
            f"<html><body><table>"
            f"<tr><td>iCloud+ 50GB {long_note}</td><td>NT$30</td></tr>"
            f"<tr><td>iCloud+ 200GB {long_note}</td><td>NT$90</td></tr>"
            f"</table><p>Billing date: 2026-12-16</p></body></html>"
        ),
        gmail_message_id="msg-apple-merge-1000",
    )
    assert len(merged_long) == 1
    assert merged_long[0].amount == Decimal("120.00")
    assert len(merged_long[0].raw_snippet) == 1000
    assert merged_long[0].raw_snippet.endswith("...")


def test_pr10a_round1_fixes_unknown_trailing_punct_tax_rows_paren_and_year_amount() -> None:
    # 3. Labeled unknown services are not hijacked by body ads (plan words preserved)
    unknown_cases = [
        ("Item: Disney+ Premium NT$270. Also watch Netflix. Billing date: 2026-12-16.", "Disney+ Premium", "msg-unk-1"),
        ("Thanks for trying YouTube! Billing date: 2026-12-16. Item: Duolingo Super NT$300.", "Duolingo Super", "msg-unk-2"),
        ("Try Spotify Premium. Billing date: 2026-12-16. Item: Disney+ Premium NT$270.", "Disney+ Premium", "msg-unk-3"),
        # 4. Trailing punctuation stripped after cycle removal
        ("Item: Disney+ - Annual NT$270. Billing date: 2026-12-16.", "Disney+", "msg-unk-4"),
        ("Item: Disney+: Annual NT$270. Billing date: 2026-12-16.", "Disney+", "msg-unk-5"),
    ]
    for body, expected_name, msg_id in unknown_cases:
        records = parse_email_by_sender(
            sender="Google Play <googleplay-noreply@google.com>",
            subject="Your Google Play Order Receipt",
            body=body,
            gmail_message_id=msg_id,
        )
        assert len(records) == 1, f"Failed for {msg_id}"
        assert records[0].item_name == expected_name

    # 5. Tax/payment/order rows skipped while "Sales Tax Helper" is kept
    tax_html = """
    <html><body><table>
      <tr><td>Sales Tax Helper</td><td>NT$199</td></tr>
      <tr><td>Sales Tax 5%</td><td>NT$10</td></tr>
      <tr><td>Tax 5%</td><td>NT$10</td></tr>
      <tr><td>營業稅 5%</td><td>NT$10</td></tr>
      <tr><td>VAT 10%</td><td>NT$10</td></tr>
      <tr><td>Total tax</td><td>NT$10</td></tr>
      <tr><td>税込合計</td><td>NT$10</td></tr>
      <tr><td>Subtotal before tax</td><td>NT$199</td></tr>
      <tr><td>Payment method: Visa</td><td>NT$199</td></tr>
      <tr><td>Order number GPA.1</td><td>NT$199</td></tr>
    </table><p>Billing date: 2026-12-16</p></body></html>
    """
    tax_records = parse_email_by_sender(
        sender="Apple <no_reply@email.apple.com>",
        subject="Your receipt from Apple",
        body=tax_html,
        gmail_message_id="msg-tax-rows-and-helper",
    )
    assert len(tax_records) == 1
    assert tax_records[0].item_name == "Sales Tax Helper"

    # 6. Descriptive parenthetical text must not override YouTube
    for body, msg_id in [
        ("YouTube Premium (includes YouTube Music) NT$199. Billing date: 2026-12-16.", "msg-p-desc-1"),
        ("YouTube Premium Family (Kids profiles supported) NT$479. Billing date: 2026-12-16.", "msg-p-desc-2"),
        ("YouTube Premium (YouTube TV bundle) NT$199. Billing date: 2026-12-16.", "msg-p-desc-3"),
    ]:
        recs = parse_email_by_sender(
            sender="Google Play <googleplay-noreply@google.com>",
            subject="Your Google Play Order Receipt",
            body=body,
            gmail_message_id=msg_id,
        )
        assert len(recs) == 1
        assert recs[0].item_name == "YouTube"

    # 7. Merged raw_snippet keeps full original item line including date
    merged_dated = parse_email_by_sender(
        sender="Apple <no_reply@email.apple.com>",
        subject="Your receipt from Apple",
        body=(
            "Item: iCloud+ 50GB NT$30 2026-12-10\n"
            "Item: iCloud+ 200GB NT$90 2026-12-10"
        ),
        gmail_message_id="msg-apple-dated-lines",
    )
    assert len(merged_dated) == 1
    assert merged_dated[0].amount == Decimal("120.00")
    assert "2026-12-10" in merged_dated[0].raw_snippet
    assert "50GB" in merged_dated[0].raw_snippet
    assert "200GB" in merged_dated[0].raw_snippet

    # 8. "390 TWD 2026-12-15" parses 390.00, NOT 2026.00
    nf_trailing_twd = parse_email_by_sender(
        sender="Netflix <info@account.netflix.com>",
        subject="Your Netflix receipt",
        body="Netflix Standard 390 TWD 2026-12-15",
        gmail_message_id="msg-nf-390-twd-date",
    )
    assert len(nf_trailing_twd) == 1
    assert nf_trailing_twd[0].amount == Decimal("390.00")
    assert nf_trailing_twd[0].currency == "TWD"

    # Nice-to-have: "Item: NT$199" must never use amount as item_name
    amt_only_item = parse_email_by_sender(
        sender="Apple <no_reply@email.apple.com>",
        subject="Your receipt from Apple",
        body="Billing date: 2026-12-16. Item: NT$199",
        gmail_message_id="msg-apple-amt-only-item",
    )
    assert amt_only_item == []


def test_pr10a_round2_boilerplate_unknown_date_trailing_currency_and_empty_item_label() -> None:
    # 1. Boilerplate phrases must not hijack known services
    boilerplate_cases = [
        (
            "Your Google Play Order Receipt",
            "Order GPA.1. Thank you for your purchase. Total: NT$199. YouTube Premium monthly. Billing date: 2026-12-16.",
            "YouTube",
            "msg-bp-1",
        ),
        (
            "Your YouTube Premium receipt from Google Play",
            "Thank you for your purchase NT$199. Billing date: 2026-12-16.",
            "YouTube",
            "msg-bp-2",
        ),
        (
            "Your Google Play Order Receipt",
            "Your subscription has renewed. Total: NT$390. Netflix Standard. Billing date: 2026-12-16.",
            "Netflix",
            "msg-bp-3",
        ),
        (
            "Your Google Play Order Receipt",
            "Your subscription renewed for NT$149. Spotify. Billing date: 2026-12-16.",
            "Spotify",
            "msg-bp-4",
        ),
        (
            "您的 Google Play 訂單收據",
            "您的訂閱已續訂 NT$199 + YouTube Premium。扣款日：2026-12-16",
            "YouTube",
            "msg-bp-5",
        ),
        (
            "Your Google Play Order Receipt",
            "Payment received NT$199. Google One. Billing date: 2026-12-16.",
            "Google One",
            "msg-bp-6",
        ),
        (
            "Your Google Play Order Receipt",
            "Subscription renewal NT$65. Google One 100 GB. Billing date: 2026-12-16.",
            "Google One",
            "msg-bp-7",
        ),
    ]
    for subject, body, expected_name, msg_id in boilerplate_cases:
        records = parse_email_by_sender(
            sender="Google Play <googleplay-noreply@google.com>",
            subject=subject,
            body=body,
            gmail_message_id=msg_id,
        )
        assert len(records) == 1, f"Failed for {msg_id}"
        assert records[0].item_name == expected_name

    # 2. Earliest prefix/trailing currency match without eating dates
    currency_cases = [
        ("Spotify", "Billing date 2026-12-20 TWD 165", Decimal("165.00"), "TWD", "msg-cur-1"),
        ("Spotify", "Billing date 2026/12/20 USD 13.99", Decimal("13.99"), "USD", "msg-cur-2"),
        ("Spotify", "20/12 TWD 165. Billing date: 2026-12-20", Decimal("165.00"), "TWD", "msg-cur-3"),
        ("Spotify", "Spotify Premium NT$149 (tax 7 TWD). Billing date: 2026-12-20", Decimal("149.00"), "TWD", "msg-cur-4"),
        ("Spotify", "NT$149 including 7 TWD tax. Billing date: 2026-12-20", Decimal("149.00"), "TWD", "msg-cur-5"),
        ("Spotify", "USD 13.99 (tax 1 TWD). Billing date: 2026-12-20", Decimal("13.99"), "USD", "msg-cur-6"),
    ]
    for _svc, body, expected_amt, expected_cur, msg_id in currency_cases:
        recs = parse_email_by_sender(
            sender="Spotify <no-reply@spotify.com>",
            subject="Your Spotify receipt",
            body=body,
            gmail_message_id=msg_id,
        )
        assert len(recs) == 1, f"Failed for {msg_id}"
        assert recs[0].amount == expected_amt
        assert recs[0].currency == expected_cur

    # 3. Amount-only labeled items must be skipped
    for sender, subject, body, msg_id in [
        ("Google Play <googleplay-noreply@google.com>", "Your Google Play Order Receipt", "Order GPA.1. Billing date: 2026-12-16. Item: NT$199", "msg-amt-gp-1"),
        ("Google Play <googleplay-noreply@google.com>", "Your Google Play Order Receipt", "Order GPA.1. Billing date: 2026-12-16. Item: TWD 199", "msg-amt-gp-2"),
        ("Google Play <googleplay-noreply@google.com>", "Your Google Play Order Receipt", "Order GPA.1. Billing date: 2026-12-16. 品項：199 TWD", "msg-amt-gp-3"),
        ("Apple <no_reply@email.apple.com>", "Your receipt from Apple", "Billing date: 2026-12-16. Item: NT$199. Total: NT$199", "msg-amt-ap-1"),
    ]:
        assert parse_email_by_sender(sender=sender, subject=subject, body=body, gmail_message_id=msg_id) == []

    mixed_amt_and_real = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body="Order GPA.1. Billing date: 2026-12-16.\nItem: NT$199\nItem: Spotify NT$149",
        gmail_message_id="msg-amt-plus-real",
    )
    assert len(mixed_amt_and_real) == 1
    assert mixed_amt_and_real[0].item_name == "Spotify"


def test_pr10a_round3_billing_date_candidate_long_names_english_dates_and_inline_empty_item() -> None:
    # 1. Billing date after amount must not become item_name
    gp_billing_after = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body="Subscription renewal NT$65 Billing date: 2026-12-16. Google One 100 GB",
        gmail_message_id="msg-r3-1",
    )
    assert len(gp_billing_after) == 1
    assert gp_billing_after[0].item_name == "Google One"

    # 2. Normal 4+ word names and names containing payment/purchase/receipt/etc. are preserved when labeled
    preserved_names = [
        ("Item: Total War: Warhammer III NT$1,290. Billing date: 2026-12-16.", "Total War: Warhammer III", "msg-r3-n1"),
        ("Item: The New York Times NT$150. Billing date: 2026-12-16.", "The New York Times", "msg-r3-n2"),
        ("Item: Payment Manager NT$90. Billing date: 2026-12-16.", "Payment Manager", "msg-r3-n3"),
        ("Item: Invoice Maker NT$120. Billing date: 2026-12-16.", "Invoice Maker", "msg-r3-n4"),
        ("Item: Receipt Scanner NT$90. Billing date: 2026-12-16.", "Receipt Scanner", "msg-r3-n5"),
        ("Item: Purchase Tracker NT$90. Billing date: 2026-12-16.", "Purchase Tracker", "msg-r3-n6"),
        ("Item: Renewal Reminder NT$60. Billing date: 2026-12-16.", "Renewal Reminder", "msg-r3-n7"),
        ("Item: Subscribing Club NT$150. Billing date: 2026-12-16.", "Subscribing Club", "msg-r3-n8"),
        ("品項：付款管家 NT$90，扣款日：2026-12-16", "付款管家", "msg-r3-n9"),
        ("品項：感謝祭 NT$300，扣款日：2026-12-16", "感謝祭", "msg-r3-n10"),
        ("品項：您的健身 NT$499，扣款日：2026-12-16", "您的健身", "msg-r3-n11"),
    ]
    for body, expected_name, msg_id in preserved_names:
        recs = parse_email_by_sender(
            sender="Google Play <googleplay-noreply@google.com>",
            subject="Your Google Play Order Receipt",
            body=body,
            gmail_message_id=msg_id,
        )
        assert len(recs) == 1, f"Failed for {msg_id}"
        assert recs[0].item_name == expected_name

    try_spotify = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body="Try Spotify Premium NT$149. Also watch Netflix. Billing date: 2026-12-16.",
        gmail_message_id="msg-r3-try-sp",
    )
    assert len(try_spotify) == 1
    assert try_spotify[0].item_name == "Spotify"

    # 3. English date years and dot-separated dates must not be parsed as amounts
    eng_date_cases = [
        ("Dec 20, 2026 TWD 165", Decimal("165.00"), "TWD", "msg-r3-d1"),
        ("December 20, 2026 USD 13.99", Decimal("13.99"), "USD", "msg-r3-d2"),
        ("20 Dec 2026 TWD 165", Decimal("165.00"), "TWD", "msg-r3-d3"),
        ("2026.12.20 TWD 165", Decimal("165.00"), "TWD", "msg-r3-d4"),
    ]
    for body, expected_amt, expected_cur, msg_id in eng_date_cases:
        recs = parse_email_by_sender(
            sender="Spotify <no-reply@spotify.com>",
            subject="Your Spotify receipt",
            body=f"Spotify {body}",
            gmail_message_id=msg_id,
            received_date=date(2026, 12, 20),
        )
        assert len(recs) == 1, f"Failed for {msg_id}"
        assert recs[0].amount == expected_amt
        assert recs[0].currency == expected_cur

    # 4. Same-line empty Item: NT$199 followed by real Item:
    for body, msg_id in [
        ("Order GPA.1. Billing date: 2026-12-16. Item: NT$199. Item: Spotify Premium NT$149.", "msg-r3-inline-1"),
        ("Order GPA.1. Billing date: 2026-12-16. Item: NT$199 Item: Spotify Premium NT$149", "msg-r3-inline-2"),
    ]:
        recs = parse_email_by_sender(
            sender="Google Play <googleplay-noreply@google.com>",
            subject="Your Google Play Order Receipt",
            body=body,
            gmail_message_id=msg_id,
        )
        assert len(recs) == 1
        assert recs[0].item_name == "Spotify"
        assert recs[0].amount == Decimal("149.00")

    apple_inline = parse_email_by_sender(
        sender="Apple <no_reply@email.apple.com>",
        subject="Your receipt from Apple",
        body="Billing date: 2026-12-16. Item: NT$199. Item: Apple Music NT$165.",
        gmail_message_id="msg-r3-apple-inline",
    )
    assert len(apple_inline) == 1
    assert apple_inline[0].item_name == "Apple Music"
    assert apple_inline[0].amount == Decimal("165.00")


def test_pr10a_round4_option_a_unlabeled_fallback_and_month_dots() -> None:
    # Unlabeled free-text only matches known services; unknown falls back to provider
    unlabeled_cases = [
        ("Your Google Play Order Receipt", "Order GPA.7777. Disney+ NT$270. Billing date: 2026-12-16.", "Google Play", "msg-r4-u1"),
        ("Your YouTube Premium receipt from Google Play", "Thanks for your order! NT$199. Billing date: 2026-12-16.", "YouTube", "msg-r4-u2"),
        ("Your Google Play Order Receipt", "Payment confirmation NT$199. Spotify. Billing date: 2026-12-16.", "Spotify", "msg-r4-u3"),
        ("Google Play 訂單收據", "付款成功 NT$199 + YouTube Premium。扣款日：2026-12-16", "YouTube", "msg-r4-u4"),
    ]
    for subject, body, expected_name, msg_id in unlabeled_cases:
        recs = parse_email_by_sender(
            sender="Google Play <googleplay-noreply@google.com>",
            subject=subject,
            body=body,
            gmail_message_id=msg_id,
        )
        assert len(recs) == 1, f"Failed for {msg_id}"
        assert recs[0].item_name == expected_name

    # Labeled unknown services preserve original names (including plan words)
    labeled_cases = [
        ("Item: Disney+ Premium NT$270. Billing date: 2026-12-16.", "Disney+ Premium", "msg-r4-l1"),
        ("Item: Payment Manager NT$90. Billing date: 2026-12-16.", "Payment Manager", "msg-r4-l2"),
        ("<table><tr><td>Total War: Warhammer III</td><td>NT$1,290</td></tr></table><p>Billing date: 2026-12-16</p>", "Total War: Warhammer III", "msg-r4-l3"),
    ]
    for body, expected_name, msg_id in labeled_cases:
        recs = parse_email_by_sender(
            sender="Google Play <googleplay-noreply@google.com>",
            subject="Your Google Play Order Receipt",
            body=body,
            gmail_message_id=msg_id,
        )
        assert len(recs) == 1, f"Failed for {msg_id}"
        assert recs[0].item_name == expected_name

    # Dec. and Sept date formats must not be parsed as amounts
    for date_str, msg_id in [
        ("Spotify Dec. 20, 2026 TWD 165", "msg-r4-d1"),
        ("Spotify Sept 20, 2026 TWD 165", "msg-r4-d2"),
    ]:
        recs = parse_email_by_sender(
            sender="Spotify <no-reply@spotify.com>",
            subject="Your Spotify receipt",
            body=date_str,
            gmail_message_id=msg_id,
            received_date=date(2026, 12, 20),
        )
        assert len(recs) == 1, f"Failed for {msg_id}"
        assert recs[0].amount == Decimal("165.00")
        assert recs[0].currency == "TWD"



def test_google_play_unlabeled_parens_only_service_and_span_block_break() -> None:
    parens_only = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body="Google Play 訂閱（YouTube TV）NT$2,500，扣款日：2026-12-16",
        gmail_message_id="msg-gp-parens-only-tv",
    )
    assert len(parens_only) == 1
    assert parens_only[0].item_name == "YouTube TV"
    assert parens_only[0].category == "影音"
    assert parens_only[0].amount == Decimal("2500.00")

    span_ad = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body="<span>Try YouTube TV</span> <span>YouTube Premium NT$199</span><p>Billing date: 2026-12-16</p>",
        gmail_message_id="msg-gp-span-block-ad",
    )
    assert len(span_ad) == 1
    assert span_ad[0].item_name == "YouTube"
    assert span_ad[0].category == "影音"
    assert span_ad[0].amount == Decimal("199.00")


def test_google_play_unlabeled_inline_span_service_names_two_pass() -> None:
    cases = [
        ("Your <span>YouTube TV</span> membership NT$2,500. Billing date: 2026-12-16.", "YouTube TV", "影音", Decimal("2500.00"), "msg-gp-span-1"),
        ("Your <span>YouTube Kids</span> subscription NT$149. Billing date: 2026-12-16.", "YouTube Kids", "影音", Decimal("149.00"), "msg-gp-span-2"),
        ('<p>Your <span style="font-weight:bold">YouTube Music</span> Premium NT$149</p><p>Billing date: 2026-12-16</p>', "YouTube Music", "音樂", Decimal("149.00"), "msg-gp-span-3"),
        ("<span>YouTube</span> <span>TV</span> NT$2,500. Billing date: 2026-12-16.", "YouTube TV", "影音", Decimal("2500.00"), "msg-gp-span-4"),
        ("<span>YouTube TV</span> <span>Base Plan</span> <span>NT$2,500</span><p>Billing date: 2026-12-16</p>", "YouTube TV", "影音", Decimal("2500.00"), "msg-gp-span-5"),
        ("<span>Netflix</span> <span>Standard</span> <span>NT$390</span><p>Billing date: 2026-12-16</p>", "Netflix", "影音", Decimal("390.00"), "msg-gp-span-6"),
        ("<span>Try YouTube TV</span> <span>YouTube Premium NT$199</span><p>Billing date: 2026-12-16</p>", "YouTube", "影音", Decimal("199.00"), "msg-gp-span-7"),
    ]
    for body, expected_name, expected_cat, expected_amt, msg_id in cases:
        records = parse_email_by_sender(
            sender="Google Play <googleplay-noreply@google.com>",
            subject="Your Google Play Order Receipt",
            body=body,
            gmail_message_id=msg_id,
        )
        assert len(records) == 1
        assert records[0].item_name == expected_name
        assert records[0].category == expected_cat
        assert records[0].amount == expected_amt


def test_google_play_unlabeled_skips_amount_labels_and_splits_colon_dash_question_ads() -> None:
    amount_label_cases = [
        ("YouTube TV\nPrice: NT$2,500\nBilling date: 2026-12-16", "YouTube TV", "影音", Decimal("2500.00"), "msg-gp-lbl-nl-price"),
        ("YouTube TV<br>Total: NT$2,500<br>Billing date: 2026-12-16", "YouTube TV", "影音", Decimal("2500.00"), "msg-gp-lbl-br-total"),
        ("<p>YouTube Kids</p><p>價格：NT$149</p><p>Billing date: 2026-12-16</p>", "YouTube Kids", "影音", Decimal("149.00"), "msg-gp-lbl-p-zh"),
        ("YouTube Music\nPrice: NT$149\nBilling date: 2026-12-16", "YouTube Music", "音樂", Decimal("149.00"), "msg-gp-lbl-music"),
        ("YouTube TV\n金額 NT$2,500\nBilling date: 2026-12-16", "YouTube TV", "影音", Decimal("2500.00"), "msg-gp-lbl-amt"),
        ("YouTube TV (1 mo.)\nPrice: NT$2,500\nBilling date: 2026-12-16", "YouTube TV", "影音", Decimal("2500.00"), "msg-gp-lbl-1mo"),
    ]
    for body, expected_name, expected_cat, expected_amt, msg_id in amount_label_cases:
        records = parse_email_by_sender(
            sender="Google Play <googleplay-noreply@google.com>",
            subject="Your Google Play Order Receipt",
            body=body,
            gmail_message_id=msg_id,
        )
        assert len(records) == 1
        assert records[0].item_name == expected_name
        assert records[0].category == expected_cat
        assert records[0].amount == expected_amt


def test_google_play_unlabeled_colon_after_name_and_total_price_and_span_ads() -> None:
    cases = [
        ("YouTube TV: annual US$82.99. Billing date: 2026-12-16.", "YouTube TV", "影音", "yearly", Decimal("82.99"), "msg-gp-col-tv-yr"),
        ("YouTube TV: monthly NT$2,500. Billing date: 2026-12-16.", "YouTube TV", "影音", "monthly", Decimal("2500.00"), "msg-gp-col-tv-mo"),
        ("YouTube Music: Premium NT$149. Billing date: 2026-12-16.", "YouTube Music", "音樂", "monthly", Decimal("149.00"), "msg-gp-col-music"),
        ("YouTube Kids：月繳 NT$149. Billing date: 2026-12-16.", "YouTube Kids", "影音", "monthly", Decimal("149.00"), "msg-gp-col-kids"),
        ("Netflix: Standard NT$390. Billing date: 2026-12-16.", "Netflix", "影音", "monthly", Decimal("390.00"), "msg-gp-col-nf"),
        ("YouTube TV\nTotal Price: NT$2,500\nBilling date: 2026-12-16", "YouTube TV", "影音", "monthly", Decimal("2500.00"), "msg-gp-tot-price"),
        ("YouTube TV\nPrice: (1 mo.) NT$2,500\nBilling date: 2026-12-16", "YouTube TV", "影音", "monthly", Decimal("2500.00"), "msg-gp-price-1mo"),
        ("YouTube Premium - Family NT$479. Billing date: 2026-12-16.", "YouTube", "影音", "monthly", Decimal("479.00"), "msg-gp-prem-fam"),
        ("<span>Try YouTube Music.</span> YouTube Premium NT$199. Billing date: 2026-12-16.", "YouTube", "影音", "monthly", Decimal("199.00"), "msg-gp-span-ad"),
    ]
    for body, expected_name, expected_cat, expected_cycle, expected_amt, msg_id in cases:
        records = parse_email_by_sender(
            sender="Google Play <googleplay-noreply@google.com>",
            subject="Your Google Play Order Receipt",
            body=body,
            gmail_message_id=msg_id,
        )
        assert len(records) == 1
        assert records[0].item_name == expected_name
        assert records[0].category == expected_cat
        assert records[0].cycle == expected_cycle
        assert records[0].amount == expected_amt


def test_google_play_unlabeled_diverse_modifiers_parens_and_amount_first_fallback() -> None:
    cases = [
        ("YouTube TV (Base Plan) NT$2,500. Billing date: 2026-12-16.", "YouTube TV", "影音", Decimal("2500.00"), "msg-gp-reg-1"),
        ("YouTube TV Base Plan NT$2,500. Billing date: 2026-12-16.", "YouTube TV", "影音", Decimal("2500.00"), "msg-gp-reg-2"),
        ("YouTube TV（基本方案）NT$2,500. Billing date: 2026-12-16.", "YouTube TV", "影音", Decimal("2500.00"), "msg-gp-reg-3"),
        ("YouTube TV 1 個月 NT$2,500. Billing date: 2026-12-16.", "YouTube TV", "影音", Decimal("2500.00"), "msg-gp-reg-4"),
        ("YouTube TV membership NT$2,500. Billing date: 2026-12-16.", "YouTube TV", "影音", Decimal("2500.00"), "msg-gp-reg-5"),
        ("YouTube Premium Family plan billed monthly NT$479. Billing date: 2026-12-16.", "YouTube", "影音", Decimal("479.00"), "msg-gp-reg-6"),
        ("YouTube Premium for 1 month NT$199. Billing date: 2026-12-16.", "YouTube", "影音", Decimal("199.00"), "msg-gp-reg-7"),
        ("ChatGPT Plus subscription renewal NT$650. Billing date: 2026-12-16.", "ChatGPT", "工具", Decimal("650.00"), "msg-gp-reg-8"),
        ("訂單號碼：GPA.1，YouTube TV，NT$2,500，扣款日：2026-12-16", "YouTube TV", "影音", Decimal("2500.00"), "msg-gp-reg-9"),
        ("YouTube Kids、NT$149，扣款日：2026-12-16", "YouTube Kids", "影音", Decimal("149.00"), "msg-gp-reg-10"),
        ("YouTube Premium (try YouTube Music free) NT$199. Billing date: 2026-12-16.", "YouTube", "影音", Decimal("199.00"), "msg-gp-reg-11"),
        ("YouTube Premium (watch YouTube TV) NT$199. Billing date: 2026-12-16.", "YouTube", "影音", Decimal("199.00"), "msg-gp-reg-12"),
        ("Order GPA.1. NT$199 YouTube Premium. Billing date: 2026-12-16.", "YouTube", "影音", Decimal("199.00"), "msg-gp-reg-13"),
        ("NT$650 ChatGPT Plus. Billing date: 2026-12-16.", "ChatGPT", "工具", Decimal("650.00"), "msg-gp-reg-14"),
    ]
    for body, expected_name, expected_cat, expected_amt, msg_id in cases:
        records = parse_email_by_sender(
            sender="Google Play <googleplay-noreply@google.com>",
            subject="Your Google Play Order Receipt",
            body=body,
            gmail_message_id=msg_id,
        )
        assert len(records) == 1
        assert records[0].item_name == expected_name
        assert records[0].category == expected_cat
        assert records[0].amount == expected_amt


def test_pr10a_round5_fallback_order_labeled_truncation_and_unknown_plan_preservation() -> None:
    # 1. Fallback 2 priority: Spotify beats Netflix ad
    nf_vs_sp = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body="Try Netflix Standard. Payment received NT$199… Spotify Premium. Billing date: 2026-12-16.",
        gmail_message_id="msg-r5-fb-nf-sp",
    )
    assert len(nf_vs_sp) == 1
    assert nf_vs_sp[0].item_name == "Spotify"

    # 2. Labeled item truncation before Total / sentence break / newline (Google Play & Apple)
    gp_trunc_cases = [
        ("Item: Disney+ Premium. Total: NT$270. Billing date: 2026-12-16.", "Disney+ Premium", Decimal("270.00"), "msg-r5-t1"),
        ("Item: Disney+ Premium, Total NT$270. Billing date: 2026-12-16.", "Disney+ Premium", Decimal("270.00"), "msg-r5-t2"),
        ("Item: Disney+ Premium\nNT$270\nBilling date: 2026-12-16", "Disney+ Premium", Decimal("270.00"), "msg-r5-t3"),
        ("品項：迪士尼+ 方案。總計 NT$270，扣款日：2026-12-16", "迪士尼+ 方案", Decimal("270.00"), "msg-r5-t4"),
    ]
    for body, expected_name, expected_amt, msg_id in gp_trunc_cases:
        recs = parse_email_by_sender(
            sender="Google Play <googleplay-noreply@google.com>",
            subject="Your Google Play Order Receipt",
            body=body,
            gmail_message_id=msg_id,
        )
        assert len(recs) == 1, f"Failed for {msg_id}"
        assert recs[0].item_name == expected_name
        assert recs[0].amount == expected_amt

    apple_trunc = parse_email_by_sender(
        sender="Apple <no_reply@email.apple.com>",
        subject="Your receipt from Apple",
        body="Billing date: 2026-12-16. Item: Disney+ Premium. Total: NT$270.",
        gmail_message_id="msg-r5-apple-trunc",
    )
    assert len(apple_trunc) == 1
    assert apple_trunc[0].item_name == "Disney+ Premium"
    assert apple_trunc[0].amount == Decimal("270.00")

    # Apple unlabeled unknown service falls back to "Apple"
    apple_unlabeled = parse_email_by_sender(
        sender="Apple <no_reply@email.apple.com>",
        subject="Your receipt from Apple",
        body="Thank you for your Apple purchase. Disney+ Premium NT$270. Billing date: 2026-12-16.",
        gmail_message_id="msg-r5-apple-unlabeled",
    )
    assert len(apple_unlabeled) == 1
    assert apple_unlabeled[0].item_name == "Apple"

    # 4. Labeled unknown keeps plan words; known services still canonicalize (Google Play & Apple)
    plan_cases = [
        ("Item: Duolingo Super NT$300. Billing date: 2026-12-16.", "Duolingo Super", "msg-r5-p1"),
        ("Item: Disney+ Premium NT$270. Billing date: 2026-12-16.", "Disney+ Premium", "msg-r5-p2"),
        ("Item: Paytm Plus NT$150. Billing date: 2026-12-16.", "Paytm Plus", "msg-r5-p3"),
        ("Item: Spotify Premium NT$149. Billing date: 2026-12-16.", "Spotify", "msg-r5-p4"),
        ("Item: Netflix Standard NT$390. Billing date: 2026-12-16.", "Netflix", "msg-r5-p5"),
    ]
    for body, expected_name, msg_id in plan_cases:
        gp_rec = parse_email_by_sender(
            sender="Google Play <googleplay-noreply@google.com>",
            subject="Your Google Play Order Receipt",
            body=body,
            gmail_message_id=f"{msg_id}-gp",
        )
        assert len(gp_rec) == 1 and gp_rec[0].item_name == expected_name
        ap_rec = parse_email_by_sender(
            sender="Apple <no_reply@email.apple.com>",
            subject="Your receipt from Apple",
            body=body,
            gmail_message_id=f"{msg_id}-ap",
        )
        assert len(ap_rec) == 1 and ap_rec[0].item_name == expected_name


def test_pr10a_round6_abbreviations_clean_snippet_and_tax_before_total() -> None:
    # 1. Abbreviations and commas inside labeled item names must not be truncated
    abbr_cases = [
        ("Item: Dr. Panda NT$100. Billing date: 2026-12-16.", "Dr. Panda", "msg-r6-a1"),
        ("Item: Mr. Bean Pro NT$100. Billing date: 2026-12-16.", "Mr. Bean Pro", "msg-r6-a2"),
        ("Item: St. Louis Times NT$100. Billing date: 2026-12-16.", "St. Louis Times", "msg-r6-a3"),
        ("Item: Vol. 2 Reader NT$100. Billing date: 2026-12-16.", "Vol. 2 Reader", "msg-r6-a4"),
        ("Item: A.B.C. Reader NT$100. Billing date: 2026-12-16.", "A.B.C. Reader", "msg-r6-a5"),
        ("Item: Acme Corp. Pro NT$100. Billing date: 2026-12-16.", "Acme Corp. Pro", "msg-r6-a6"),
        ("Item: Hello, World Pro NT$100. Billing date: 2026-12-16.", "Hello, World Pro", "msg-r6-a7"),
        ("Item: Foo Bar, Inc. Plus NT$100. Billing date: 2026-12-16.", "Foo Bar, Inc. Plus", "msg-r6-a8"),
    ]
    for body, expected_name, msg_id in abbr_cases:
        recs = parse_email_by_sender(
            sender="Google Play <googleplay-noreply@google.com>",
            subject="Your Google Play Order Receipt",
            body=body,
            gmail_message_id=msg_id,
        )
        assert len(recs) == 1, f"Failed for {msg_id}"
        assert recs[0].item_name == expected_name

    # 2a. Merged same-name items must keep only item lines in raw_snippet (exclude payment/address/footer)
    footer_body = (
        "Item: Foo Pro NT$100\n"
        "Item: Foo Pro NT$150\n"
        "Billing date: 2026-12-16\n"
        "Payment method: Visa ending 1234\n"
        "123 Main Street, Taipei, Taiwan\n"
        "Google LLC, 1600 Amphitheatre Parkway, Mountain View, CA 94043"
    )
    merged_gp = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body=footer_body,
        gmail_message_id="msg-r6-footer-gp",
    )
    assert len(merged_gp) == 1
    assert merged_gp[0].item_name == "Foo Pro"
    assert merged_gp[0].amount == Decimal("250.00")
    assert merged_gp[0].raw_snippet == "Item: Foo Pro NT$100 | Item: Foo Pro NT$150"
    assert "Visa" not in merged_gp[0].raw_snippet
    assert "Amphitheatre" not in merged_gp[0].raw_snippet

    # 2b. Tax line between item and Total must pick Total (270), not Tax (13)
    tax_before_total = "Item: Foo Pro\nTax: NT$13\nTotal: NT$270\nBilling date: 2026-12-16"
    tax_gp = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body=tax_before_total,
        gmail_message_id="msg-r6-tax-gp",
    )
    assert len(tax_gp) == 1
    assert tax_gp[0].item_name == "Foo Pro"
    assert tax_gp[0].amount == Decimal("270.00")

    tax_ap = parse_email_by_sender(
        sender="Apple <no_reply@email.apple.com>",
        subject="Your receipt from Apple",
        body=tax_before_total,
        gmail_message_id="msg-r6-tax-ap",
    )
    assert len(tax_ap) == 1
    assert tax_ap[0].item_name == "Foo Pro"
    assert tax_ap[0].amount == Decimal("270.00")


def test_pr10a_round7_labeled_tax_rows_skipped_and_tax_named_apps_kept() -> None:
    tax_rows = [
        ("Item: Sales Tax NT$7", "sales-tax"),
        ("Item: Sales Tax 5% NT$7", "sales-tax-pct"),
        ("Item: Estimated Tax NT$7", "est-tax"),
        ("Item: Estimated VAT NT$7", "est-vat"),
        ("Item: Subtotal before tax NT$7", "sub-before-tax"),
    ]
    providers = [
        ("Google Play <googleplay-noreply@google.com>", "Your Google Play Order Receipt", "gp"),
        ("Apple <no_reply@email.apple.com>", "Your receipt from Apple", "ap"),
    ]
    for tax_line, tag in tax_rows:
        body = f"Item: Spotify Premium NT$149\n{tax_line}\nBilling date: 2026-12-16"
        for sender, subject, pfx in providers:
            recs = parse_email_by_sender(
                sender=sender,
                subject=subject,
                body=body,
                gmail_message_id=f"msg-r7-{pfx}-{tag}",
            )
            assert len(recs) == 1, f"Expected 1 record for {pfx} {tax_line}, got {recs}"
            assert recs[0].item_name == "Spotify"
            assert recs[0].amount == Decimal("149.00")

    app_names = [
        ("Item: TaxAct Deluxe NT$300. Billing date: 2026-12-16.", "TaxAct Deluxe", "taxact"),
        ("Item: VATman NT$200. Billing date: 2026-12-16.", "VATman", "vatman"),
        ("Item: GST Calculator NT$150. Billing date: 2026-12-16.", "GST Calculator", "gstcalc"),
        ("Item: Disney+ Premium Tax NT$270. Billing date: 2026-12-16.", "Disney+ Premium Tax", "disney-tax"),
    ]
    for body, expected_name, tag in app_names:
        for sender, subject, pfx in providers:
            recs = parse_email_by_sender(
                sender=sender,
                subject=subject,
                body=body,
                gmail_message_id=f"msg-r7-{pfx}-{tag}",
            )
            assert len(recs) == 1, f"Failed for {pfx} {tag}"
            assert recs[0].item_name == expected_name


def test_pr10a_round8_tax_only_labeled_emails_and_same_line_tax_total() -> None:
    providers = [
        ("Google Play <googleplay-noreply@google.com>", "Your Google Play Order Receipt", "gp"),
        ("Apple <no_reply@email.apple.com>", "Your receipt from Apple", "ap"),
    ]

    # 1. Emails whose only labeled line is a tax/subtotal row must return [] (no fake name)
    tax_only_bodies = [
        ("Item: Sales Tax NT$7 Billing date: 2026-12-16", "only-sales-tax"),
        ("Item: Sales Tax 5% NT$7 Billing date: 2026-12-16", "only-sales-tax-pct"),
        ("Item: Estimated Tax NT$7 Billing date: 2026-12-16", "only-est-tax"),
        ("Item: Estimated VAT NT$7 Billing date: 2026-12-16", "only-est-vat"),
        ("Item: Subtotal before tax NT$7 Billing date: 2026-12-16", "only-subtotal-before-tax"),
        ("Item: Sales Tax NT$7. Billing date: 2026-12-16.", "only-sales-tax-period"),
    ]
    for body, tag in tax_only_bodies:
        for sender, subject, pfx in providers:
            recs = parse_email_by_sender(
                sender=sender,
                subject=subject,
                body=body,
                gmail_message_id=f"msg-r8-{pfx}-{tag}",
            )
            assert recs == [], f"Expected [] for {pfx} {body!r}, got {recs}"

    # 2. Same-line tax + Total picks Total (270) and clean item name
    same_line_cases = [
        ("Item: Foo Pro Tax: NT$13 Total: NT$270\nBilling date: 2026-12-16", "Foo Pro", Decimal("270.00"), "colon"),
        ("Item: Foo Pro Tax NT$13 Total NT$270\nBilling date: 2026-12-16", "Foo Pro", Decimal("270.00"), "bare"),
        ("Item: Foo Pro VAT: NT$13 Total: NT$270\nBilling date: 2026-12-16", "Foo Pro", Decimal("270.00"), "vat-colon"),
        ("Item: Foo Pro GST NT$13 Total NT$270\nBilling date: 2026-12-16", "Foo Pro", Decimal("270.00"), "gst-bare"),
        ("Item: Foo Pro Subtotal: NT$257 Tax: NT$13 Total: NT$270\nBilling date: 2026-12-16", "Foo Pro", Decimal("270.00"), "sub-tax-tot"),
        ("Item: Foo Pro 稅額：NT$13 總計：NT$270\n扣款日：2026-12-16", "Foo Pro", Decimal("270.00"), "zh-tax-tot"),
        ("Item: Foo Pro Tax: NT$13\nTotal: NT$270\nBilling date: 2026-12-16", "Foo Pro", Decimal("270.00"), "multiline-colon"),
        ("Item: Foo Pro Tax NT$13\nTotal NT$270\nBilling date: 2026-12-16", "Foo Pro", Decimal("270.00"), "multiline-bare"),
    ]
    for body, expected_name, expected_amt, tag in same_line_cases:
        for sender, subject, pfx in providers:
            recs = parse_email_by_sender(
                sender=sender,
                subject=subject,
                body=body,
                gmail_message_id=f"msg-r8-{pfx}-{tag}",
            )
            assert len(recs) == 1, f"Failed for {pfx} {tag}: {recs}"
            assert recs[0].item_name == expected_name
            assert recs[0].amount == expected_amt


def test_google_play_tw_order_date_label_parsed() -> None:
    recs = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="您的 Google Play 訂單收據 (下單日期：2026年12月2日)",
        body=(
            "感謝您\n"
            "您在 Google Play 向 LY Corporation 訂閱的項目已續訂。\n"
            "訂單號碼：GPA.3386-7639-1801-55161..7\n"
            "訂單日期：2026年12月2日 上午10:18:43 [GMT+8]\n"
            "品項：LINE貼圖超值方案 NT$80"
        ),
        gmail_message_id="msg-gp-tw-order-date",
    )
    assert len(recs) == 1
    assert recs[0].provider == "google_play"
    assert recs[0].item_name == "LINE貼圖超值方案"
    assert recs[0].amount == Decimal("80.00")
    assert recs[0].billing_date == date(2026, 12, 2)

    # Subject order date must NOT override explicit Billing date in body
    billing_wins = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="您的 Google Play 訂單收據 (下單日期：2026年11月16日)",
        body="Item: LINE貼圖超值方案 NT$80. Billing date: 2026-12-02.",
        gmail_message_id="msg-gp-tw-billing-over-order",
    )
    assert len(billing_wins) == 1
    assert billing_wins[0].billing_date == date(2026, 12, 2)


def test_bare_dollar_currency_and_non_table_tw_google_play() -> None:
    # 1. Traditional Chinese <div> item row $1,090.00 + Total $1,090.00 -> TWD + product name (not developer)
    div_recs = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="您的 Google Play 訂單收據 (下單日期：2026年11月30日)",
        body=(
            "<div>您在 Google Play 向「SpaceXAI LLC」購買了訂閱方案。</div>"
            "<div>訂單號碼：GPA.3386-1111-2222-33333</div>"
            "<div>訂單日期：2026年11月30日</div>"
            "<div>品項</div><div>價格</div>"
            "<div>SuperGrok 方案</div><div>$1,090.00</div>"
            "<div>總計</div><div>$1,090.00</div>"
            "<div>付款方式：Visa-1234</div>"
        ),
        gmail_message_id="msg-gp-tw-div-1090",
    )
    assert len(div_recs) == 1
    assert div_recs[0].currency == "TWD"
    assert div_recs[0].amount == Decimal("1090.00")
    assert div_recs[0].item_name == "SuperGrok 方案"
    assert "SpaceXAI" not in div_recs[0].item_name

    # 2. Traditional Chinese explanatory text only: 優惠價 ($1,090.00) -> 1090.00 TWD
    promo_recs = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="您的 Google Play 訂單收據 (下單日期：2026年11月30日)",
        body=(
            "Google Play 感謝您 你在 Google Play 向「SpaceXAI LLC」購買了訂閱方案。"
            "系統自動向你收取的新用戶 優惠價 ($1,090.00) 將於 2 個月後結束。"
            "訂單日期：2026年11月30日"
        ),
        gmail_message_id="msg-gp-tw-promo-only",
    )
    assert len(promo_recs) == 1
    assert promo_recs[0].amount == Decimal("1090.00")
    assert promo_recs[0].currency == "TWD"
    assert promo_recs[0].item_name == "Google Play"

    # 3. Traditional Chinese <table> LINE貼圖超值方案 $165.00 -> 165.00 TWD
    table_recs = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="您的 Google Play 訂單收據 (下單日期：2026年12月2日)",
        body=(
            "<p>訂單號碼：GPA.3386-7639-1801-55161..7</p>"
            "<p>訂單日期：2026年12月2日</p>"
            "<table><tr><td>LINE貼圖超值方案</td><td>$165.00</td></tr>"
            "<tr><td>總計</td><td>$165.00</td></tr></table>"
        ),
        gmail_message_id="msg-gp-tw-table-165",
    )
    assert len(table_recs) == 1
    assert table_recs[0].item_name == "LINE貼圖超值方案"
    assert table_recs[0].amount == Decimal("165.00")
    assert table_recs[0].currency == "TWD"

    # 4. Same email with both NT$ and bare $ -> TWD
    mixed_recs = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body=(
            "Order number: GPA.1111-2222-3333-44444\n"
            "Billing date: 2026-12-02\n"
            "Item: Spotify Premium NT$149\n"
            "Total: $149.00"
        ),
        gmail_message_id="msg-gp-mixed-nt-bare",
    )
    assert len(mixed_recs) == 1
    assert mixed_recs[0].currency == "TWD"
    assert mixed_recs[0].amount == Decimal("149.00")

    # 5. English email $5.99 / US$5.99 -> USD; Japanese email ¥360 -> JPY
    en_bare_recs = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body="Order GPA.1\nBilling date: 2026-12-02\nItem: Duolingo Super $5.99",
        gmail_message_id="msg-gp-en-bare-usd",
    )
    assert len(en_bare_recs) == 1
    assert en_bare_recs[0].currency == "USD"
    assert en_bare_recs[0].amount == Decimal("5.99")

    en_us_recs = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body="Order GPA.2\nBilling date: 2026-12-02\nItem: Duolingo Super US$5.99",
        gmail_message_id="msg-gp-en-us-usd",
    )
    assert len(en_us_recs) == 1
    assert en_us_recs[0].currency == "USD"
    assert en_us_recs[0].amount == Decimal("5.99")

    jp_recs = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Google Play のご注文領収書",
        body="注文番号: GPA.3\n請求日: 2026-12-02\n項目: LINE スタンプ プレミアム ¥360",
        gmail_message_id="msg-gp-jp-jpy",
    )
    assert len(jp_recs) == 1
    assert jp_recs[0].currency == "JPY"
    assert jp_recs[0].amount == Decimal("360.00")


def test_bare_dollar_with_explicit_currency_suffix_uses_suffix() -> None:
    recs = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body="Hello 王小明\nOrder GPA.4\nBilling date: 2026-12-02\nItem: Duolingo Super $5.99 USD",
        gmail_message_id="msg-gp-dollar-usd-suffix-zh-name",
    )
    assert len(recs) == 1
    assert recs[0].currency == "USD"
    assert recs[0].amount == Decimal("5.99")


def test_google_play_non_table_stops_at_total_and_ignores_promo_between_total_and_payment() -> None:
    # div layout with promo text between 總計 and 付款方式 -> only 1 record
    div_recs = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="您的 Google Play 訂單收據 (下單日期：2026年11月30日)",
        body=(
            "<div>您在 Google Play 向「SpaceXAI LLC」購買了訂閱方案。</div>"
            "<div>訂單號碼：GPA.3386-1111-2222-44444</div>"
            "<div>訂單日期：2026年11月30日</div>"
            "<div>品項</div><div>價格</div>"
            "<div>SuperGrok 方案</div><div>$1,090.00</div>"
            "<div>總計：$1,090.00</div>"
            "<div>系統自動向你收取的新用戶 優惠價 ($1,090.00) 將於 2 個月後結束。如未取消訂閱，費用會調整為 NT$1,090。</div>"
            "<div>付款方式：Visa-1234</div>"
        ),
        gmail_message_id="msg-gp-div-promo-after-total",
    )
    assert len(div_recs) == 1
    assert div_recs[0].item_name == "SuperGrok 方案"
    assert div_recs[0].amount == Decimal("1090.00")
    assert div_recs[0].currency == "TWD"

    # plain-text layout with promo text between 總計 and 付款方式 -> only 1 record
    txt_recs = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="您的 Google Play 訂單收據 (下單日期：2026年11月30日)",
        body=(
            "您在 Google Play 向「SpaceXAI LLC」購買了訂閱方案。\n"
            "訂單號碼：GPA.3386-1111-2222-55555\n"
            "訂單日期：2026年11月30日\n"
            "品項 / 價格\n"
            "SuperGrok 方案 $1,090.00\n"
            "總計 $1,090.00\n"
            "系統自動向你收取的新用戶 優惠價 ($1,090.00) 將於 2 個月後結束。\n"
            "付款方式：Visa-1234"
        ),
        gmail_message_id="msg-gp-txt-promo-after-total",
    )
    assert len(txt_recs) == 1
    assert txt_recs[0].item_name == "SuperGrok 方案"
    assert txt_recs[0].amount == Decimal("1090.00")
    assert txt_recs[0].currency == "TWD"


def test_infer_bare_dollar_currency_subject_kana_and_cjk_ratio() -> None:
    # English subject + body containing Chinese name "Hello 王小明" -> USD
    en_name_recs = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body="Hello 王小明\nOrder GPA.5\nBilling date: 2026-12-02\nItem: Duolingo Super $5.99",
        gmail_message_id="msg-gp-en-subj-zh-name",
    )
    assert len(en_name_recs) == 1
    assert en_name_recs[0].currency == "USD"
    assert en_name_recs[0].amount == Decimal("5.99")

    # English subject + English item containing "LINE貼圖" with bare $5.99 -> USD
    en_item_recs = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body="Order GPA.6\nBilling date: 2026-12-02\nItem: LINE貼圖 $5.99",
        gmail_message_id="msg-gp-en-subj-zh-item",
    )
    assert len(en_item_recs) == 1
    assert en_item_recs[0].currency == "USD"
    assert en_item_recs[0].amount == Decimal("5.99")

    # Japanese email (with kana) and bare $9.99 -> USD; ¥360 -> JPY
    jp_dollar_recs = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Google Play のご注文領収書",
        body="注文番号: GPA.7\n請求日: 2026-12-02\n項目: Duolingo Super $9.99",
        gmail_message_id="msg-gp-jp-bare-usd",
    )
    assert len(jp_dollar_recs) == 1
    assert jp_dollar_recs[0].currency == "USD"
    assert jp_dollar_recs[0].amount == Decimal("9.99")

    jp_yen_recs = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Google Play のご注文領収書",
        body="注文番号: GPA.8\n請求日: 2026-12-02\n項目: LINE スタンプ プレミアム ¥360",
        gmail_message_id="msg-gp-jp-explicit-jpy",
    )
    assert len(jp_yen_recs) == 1
    assert jp_yen_recs[0].currency == "JPY"
    assert jp_yen_recs[0].amount == Decimal("360.00")

    # Traditional Chinese subject Google Play $1,090.00 -> TWD
    tw_recs = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="您的 Google Play 訂單收據 (下單日期：2026年11月30日)",
        body="訂單日期：2026年11月30日\n<div>品項</div><div>價格</div><div>SuperGrok</div><div>$1,090.00</div><div>總計：$1,090.00</div>",
        gmail_message_id="msg-gp-tw-subj-1090",
    )
    assert len(tw_recs) == 1
    assert tw_recs[0].currency == "TWD"
    assert tw_recs[0].amount == Decimal("1090.00")


def test_bare_dollar_thousands_with_explicit_currency_suffix() -> None:
    cases = [
        ("Item: Plan A $1,090.00 USD", Decimal("1090.00"), "USD"),
        ("Item: Plan B $1,090.00 TWD", Decimal("1090.00"), "TWD"),
        ("Item: Plan C $1,090 TWD", Decimal("1090.00"), "TWD"),
        ("Item: Plan D $1,234,567.00 USD", Decimal("1234567.00"), "USD"),
    ]
    for idx, (line, expected_amt, expected_cur) in enumerate(cases):
        recs = parse_email_by_sender(
            sender="Google Play <googleplay-noreply@google.com>",
            subject="Your Google Play Order Receipt",
            body=f"Order GPA.9{idx}\nBilling date: 2026-12-02\n{line}",
            gmail_message_id=f"msg-gp-thousands-suffix-{idx}",
        )
        assert len(recs) == 1, f"Failed for {line}: {recs}"
        assert recs[0].amount == expected_amt
        assert recs[0].currency == expected_cur


def test_infer_bare_dollar_currency_subject_first_priority() -> None:
    # Traditional Chinese subject + body containing Japanese kana phrase -> TWD
    tw_with_jp_body = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="您的 Google Play 訂單收據 (下單日期：2026年11月30日)",
        body=(
            "ご利用ありがとうございます。\n"
            "訂單日期：2026年11月30日\n"
            "<div>品項</div><div>價格</div><div>SuperGrok</div><div>$1,090.00</div>"
            "<div>總計：$1,090.00</div>"
        ),
        gmail_message_id="msg-gp-tw-subj-jp-body",
    )
    assert len(tw_with_jp_body) == 1
    assert tw_with_jp_body[0].currency == "TWD"
    assert tw_with_jp_body[0].amount == Decimal("1090.00")

    # Kanji-only Japanese subject "領収書" / "Apple 領収書" -> USD for bare $
    for idx, subj in enumerate(("領収書", "Apple 領収書")):
        apple_jp = parse_email_by_sender(
            sender="no_reply@email.apple.com",
            subject=subj,
            body="Billing date: 2026-12-02\nItem: iCloud+ $9.99",
            gmail_message_id=f"msg-apple-jp-kanji-subj-{idx}",
        )
        assert len(apple_jp) == 1
        assert apple_jp[0].currency == "USD"
        assert apple_jp[0].amount == Decimal("9.99")

    # Empty subject + body containing kana -> USD for bare $
    empty_subj_jp = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="",
        body="Google Play ご利用ありがとうございます。\n請求日: 2026-12-02\nItem: Duolingo Super $9.99",
        gmail_message_id="msg-gp-empty-subj-jp-body",
    )
    assert len(empty_subj_jp) == 1
    assert empty_subj_jp[0].currency == "USD"
    assert empty_subj_jp[0].amount == Decimal("9.99")

    # English subject containing a few Han chars must still be USD (ratio < 0.15)
    en_subj_han_item = parse_email_by_sender(
        sender="no_reply@email.apple.com",
        subject="Your receipt for LINE貼圖",
        body="Billing date: 2026-12-02\nItem: LINE貼圖 $5.99",
        gmail_message_id="msg-apple-en-subj-han-item",
    )
    assert len(en_subj_han_item) == 1
    assert en_subj_han_item[0].currency == "USD"

    en_subj_han_name = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt from 王小明",
        body="Order GPA.99\nBilling date: 2026-12-02\nItem: Duolingo Super $5.99",
        gmail_message_id="msg-gp-en-subj-han-name",
    )
    assert len(en_subj_han_name) == 1
    assert en_subj_han_name[0].currency == "USD"

    # Traditional Chinese subjects remain TWD
    apple_tw = parse_email_by_sender(
        sender="no_reply@email.apple.com",
        subject="來自 Apple 的收據",
        body="扣款日：2026-12-02\nItem: iCloud+ $90.00",
        gmail_message_id="msg-apple-tw-subj",
    )
    assert len(apple_tw) == 1
    assert apple_tw[0].currency == "TWD"

    gp_tw = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="您的 Google Play 訂單收據",
        body="訂單日期：2026年12月2日\nItem: SuperGrok $1,090.00",
        gmail_message_id="msg-gp-tw-subj-mixed",
    )
    assert len(gp_tw) == 1
    assert gp_tw[0].currency == "TWD"

    # Short Traditional Chinese subjects with long English brand names -> TWD via TW keywords
    short_tw_cases = [
        ("YouTube <noreply@youtube.com>", "YouTube Premium 收據", "Billing date: 2026-12-02\nItem: YouTube Premium $199"),
        ("Spotify <no-reply@spotify.com>", "Spotify Premium 收據", "Billing date: 2026-12-02\n$149"),
        ("Google Play <googleplay-noreply@google.com>", "Google Play 收據", "Billing date: 2026-12-02\nItem: App $165"),
        ("Google Play <googleplay-noreply@google.com>", "SpaceXAI LLC Grok 訂單", "Billing date: 2026-12-02\nItem: Grok $1,090"),
    ]
    for idx, (sender, subj, body) in enumerate(short_tw_cases):
        recs = parse_email_by_sender(
            sender=sender,
            subject=subj,
            body=body,
            gmail_message_id=f"msg-short-tw-subj-{idx}",
        )
        assert len(recs) == 1, f"Failed for {subj}: {recs}"
        assert recs[0].currency == "TWD"


def test_post_v1_parser_issues_resolved() -> None:
    # 1. Kanji-only Japanese subjects (注文確認, 請求書) -> USD for bare $
    for idx, subj in enumerate(("注文確認", "請求書")):
        jp_recs = parse_email_by_sender(
            sender="no_reply@email.apple.com",
            subject=subj,
            body="Billing date: 2026-12-02\nItem: iCloud+ $9.99",
            gmail_message_id=f"msg-postv1-jp-kanji-{idx}",
        )
        assert len(jp_recs) == 1
        assert jp_recs[0].currency == "USD"

    # 2. English receipt subject with Chinese item name containing 訂閱 -> USD
    en_tw_item_recs = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your receipt for 訂閱管家",
        body="Order GPA.101\nBilling date: 2026-12-02\nItem: 訂閱管家 $5.99",
        gmail_message_id="msg-postv1-en-subj-tw-kw",
    )
    assert len(en_tw_item_recs) == 1
    assert en_tw_item_recs[0].currency == "USD"

    # 3. English email mentioning "Prices shown in TWD" in prose -> bare $5.99 stays USD
    en_twd_prose_recs = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body="Order GPA.102\nBilling date: 2026-12-02\nPrices shown in TWD.\nItem: Duolingo Super $5.99",
        gmail_message_id="msg-postv1-en-twd-prose",
    )
    assert len(en_twd_prose_recs) == 1
    assert en_twd_prose_recs[0].currency == "USD"

    # 4. Non-table item name containing 新用戶 or > 80 chars -> preserved, not "Google Play"
    long_name = "SuperGrok Enterprise Edition Annual Subscription with Priority Access and Unlimited Queries"
    assert len(long_name) > 80
    for idx, name in enumerate(("新用戶方案", long_name)):
        gp_recs = parse_email_by_sender(
            sender="Google Play <googleplay-noreply@google.com>",
            subject="您的 Google Play 訂單收據",
            body=(
                "訂單日期：2026年12月2日\n"
                f"<div>品項</div><div>價格</div><div>{name}</div><div>$1,090.00</div>"
                "<div>總計：$1,090.00</div>"
            ),
            gmail_message_id=f"msg-postv1-long-newuser-{idx}",
        )
        assert len(gp_recs) == 1
        assert gp_recs[0].item_name == name
        assert gp_recs[0].currency == "TWD"

    # 5 & 6. Space after NT ("NT $165") doesn't leave "NT", and fullwidth ＄ is supported
    nt_space_recs = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="您的 Google Play 訂單收據",
        body="訂單日期：2026年12月2日\n<div>品項</div><div>價格</div><div>LINE貼圖 NT $165</div><div>總計：NT $165</div>",
        gmail_message_id="msg-postv1-nt-space",
    )
    assert len(nt_space_recs) == 1
    assert nt_space_recs[0].item_name == "LINE貼圖"
    assert nt_space_recs[0].amount == Decimal("165.00")
    assert nt_space_recs[0].currency == "TWD"

    fw_dollar_recs = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="您的 Google Play 訂單收據",
        body="訂單日期：2026年12月2日\n<div>品項</div><div>價格</div><div>SuperGrok 方案 ＄1,090.00</div><div>總計：＄1,090.00</div>",
        gmail_message_id="msg-postv1-fullwidth-dollar",
    )
    assert len(fw_dollar_recs) == 1
    assert fw_dollar_recs[0].item_name == "SuperGrok 方案"
    assert fw_dollar_recs[0].amount == Decimal("1090.00")
    assert fw_dollar_recs[0].currency == "TWD"


def test_mixed_en_tw_subjects_stay_twd_while_en_sentence_with_tw_item_stays_usd() -> None:
    mixed_tw_cases = [
        ("Google Play <googleplay-noreply@google.com>", "Google Play Order 收據", "Billing date: 2026-12-02\nItem: SuperGrok $1,090"),
        ("Google Play <googleplay-noreply@google.com>", "您的 Google Play Order 收據", "Billing date: 2026-12-02\nItem: SuperGrok $1,090"),
        ("no_reply@email.apple.com", "Apple Invoice 發票", "Billing date: 2026-12-02\nItem: iCloud+ $90"),
        ("info@mailer.netflix.com", "Netflix Billing 帳單", "Billing date: 2026-12-02\nNetflix $390"),
    ]
    for idx, (sender, subj, body) in enumerate(mixed_tw_cases):
        recs = parse_email_by_sender(
            sender=sender,
            subject=subj,
            body=body,
            gmail_message_id=f"msg-pr15-r1-mixed-tw-{idx}",
        )
        assert len(recs) == 1, f"Failed for {subj}: {recs}"
        assert recs[0].currency == "TWD"

    en_from_tw = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt from 收據王",
        body="Order GPA.201\nBilling date: 2026-12-02\nItem: Duolingo Super $5.99",
        gmail_message_id="msg-pr15-r1-en-from-tw",
    )
    assert len(en_from_tw) == 1
    assert en_from_tw[0].currency == "USD"


def test_twd_dollar_prefix_variants_in_english_email_stay_twd() -> None:
    for idx, amt_expr in enumerate(("TWD$1,090", "TWD$ 1,090.00", "TWD＄1,090")):
        recs = parse_email_by_sender(
            sender="Google Play <googleplay-noreply@google.com>",
            subject="Your Google Play Order Receipt",
            body=f"Order GPA.30{idx}\nBilling date: 2026-12-02\nItem: SuperGrok {amt_expr}",
            gmail_message_id=f"msg-pr15-r1-twd-dollar-{idx}",
        )
        assert len(recs) == 1, f"Failed for {amt_expr}: {recs}"
        assert recs[0].currency == "TWD"
        assert recs[0].amount == Decimal("1090.00")

    prose_recs = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="Your Google Play Order Receipt",
        body="Order GPA.309\nBilling date: 2026-12-02\nPrices shown in TWD.\nItem: Duolingo Super $5.99",
        gmail_message_id="msg-pr15-r1-twd-prose-bare-usd",
    )
    assert len(prose_recs) == 1
    assert prose_recs[0].currency == "USD"
    assert prose_recs[0].amount == Decimal("5.99")


def test_google_play_non_table_skips_promo_sentences_while_keeping_new_user_plans() -> None:
    # Promo sentences in div layout must not become item names; only the real item row is extracted
    promo_div_recs = parse_email_by_sender(
        sender="Google Play <googleplay-noreply@google.com>",
        subject="您的 Google Play 訂單收據",
        body=(
            "<div>訂單日期：2026年12月2日</div>"
            "<div>品項</div><div>價格</div>"
            "<div>優惠價 NT$1,090</div>"
            "<div>此優惠價僅限新用戶 NT$1,090</div>"
            "<div>系統自動續訂，除非取消 NT$1,090</div>"
            "<div>SuperGrok 方案</div><div>NT$1,090</div>"
            "<div>總計：NT$1,090</div>"
        ),
        gmail_message_id="msg-pr15-r1-div-promo-skip",
    )
    assert len(promo_div_recs) == 1
    assert promo_div_recs[0].item_name == "SuperGrok 方案"
    assert promo_div_recs[0].amount == Decimal("1090.00")

    # Legitimate product names with 新用戶 are preserved
    for idx, name in enumerate(("新用戶方案", "新用戶專屬方案")):
        recs = parse_email_by_sender(
            sender="Google Play <googleplay-noreply@google.com>",
            subject="您的 Google Play 訂單收據",
            body=(
                "<div>訂單日期：2026年12月2日</div>"
                f"<div>品項</div><div>價格</div><div>{name}</div><div>$1,090.00</div>"
                "<div>總計：$1,090.00</div>"
            ),
            gmail_message_id=f"msg-pr15-r1-new-user-plan-{idx}",
        )
        assert len(recs) == 1
        assert recs[0].item_name == name
        assert recs[0].currency == "TWD"




