from datetime import datetime, timezone
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from app.database.session import Base
from app.models import Customer, EmailAccount, Inquiry, User
from app.services.email_connector.models import AttachmentData, IncomingEmail
from app.services.email_sync_service import (
    EmailSyncService,
    is_likely_inquiry,
    strip_quoted_reply,
)
from app.services.llm_service import AIServiceError
from app.services.token_crypto import decrypt_token, encrypt_token


class FakeConnector:
    async def fetch_messages(self, cursor, limit):
        return [
            IncomingEmail(
                external_id="gmail:msg-001",
                sender_email="buyer@acme-machining.de",
                sender_name="Maria Fischer",
                subject="RFQ for 500 aluminum brackets",
                body="Please quote 500 pcs Aluminum 6061 brackets for Germany within 4 weeks.",
                received_at=datetime.now(timezone.utc),
                attachments=[
                    AttachmentData("bracket drawing.pdf", "application/pdf", b"%PDF-demo"),
                    AttachmentData("unsafe.exe", "application/octet-stream", b"blocked"),
                ],
            )
        ], "1700000000000"


@pytest.mark.asyncio
async def test_sync_creates_customer_inquiry_and_deduplicates(monkeypatch, tmp_path):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as db:
        user = User(email="owner@tradeai.com", name="Owner", password_hash="x")
        db.add(user)
        await db.flush()
        account = EmailAccount(
            user_id=user.id,
            provider="gmail",
            email="owner@tradeai.com",
            access_token=encrypt_token("access-token-value"),
        )
        db.add(account)
        await db.commit()
        service = EmailSyncService(db)
        service.settings.email_upload_dir = str(tmp_path / "email")
        monkeypatch.setattr("app.services.email_sync_service.create_connector", lambda *_: FakeConnector())

        first = await service.sync_account(account)
        second = await service.sync_account(account)

        assert first == {
            "fetched": 1, "created": 1, "duplicates": 0, "filtered": 0,
            "analysis_pending": 0
        }
        assert second == {
            "fetched": 1, "created": 0, "duplicates": 1, "filtered": 0,
            "analysis_pending": 0
        }
        assert await db.scalar(select(func.count(Customer.id))) == 1
        inquiry = await db.scalar(select(Inquiry))
        assert inquiry.status == "analyzed"
        assert inquiry.source == "gmail"
        assert inquiry.extracted_data["quantity"] == 500
        assert inquiry.attachments[0]["status"] == "saved"
        assert inquiry.attachments[1]["status"] == "blocked_type"
        assert (tmp_path / "email").exists()
    await engine.dispose()


@pytest.mark.asyncio
async def test_sync_keeps_inquiry_when_ai_is_rate_limited(monkeypatch, tmp_path):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as db:
        user = User(email="owner@tradeai.com", name="Owner", password_hash="x")
        db.add(user)
        await db.flush()
        account = EmailAccount(
            user_id=user.id,
            provider="gmail",
            email="owner@tradeai.com",
            access_token=encrypt_token("access-token-value"),
        )
        db.add(account)
        await db.commit()
        service = EmailSyncService(db)
        service.settings.email_upload_dir = str(tmp_path / "email")
        monkeypatch.setattr(
            "app.services.email_sync_service.create_connector", lambda *_: FakeConnector()
        )

        async def rate_limited(*_args, **_kwargs):
            raise AIServiceError("AI inquiry analysis failed: RateLimitError")

        monkeypatch.setattr(
            "app.services.email_sync_service.TradeWorkflow.analyze", rate_limited
        )
        result = await service.sync_account(account)

        assert result == {
            "fetched": 1, "created": 1, "duplicates": 0, "filtered": 0,
            "analysis_pending": 1
        }
        inquiry = await db.scalar(select(Inquiry))
        assert inquiry is not None
        assert inquiry.status == "analysis_pending"
        assert inquiry.extracted_data == {}
        assert account.status == "connected"
        assert account.last_sync_at is not None
    await engine.dispose()


def test_tokens_are_encrypted_at_rest():
    encrypted = encrypt_token("provider-secret-token")
    assert encrypted != "provider-secret-token"
    assert "provider-secret-token" not in encrypted
    assert decrypt_token(encrypted) == "provider-secret-token"


def test_inquiry_filter_is_deterministic_and_does_not_need_ai():
    base = {
        "external_id": "gmail:filter-test",
        "sender_email": "buyer@example.com",
        "sender_name": "Buyer",
        "received_at": datetime.now(timezone.utc),
        "attachments": [],
    }
    inquiry = IncomingEmail(
        **base,
        subject="RFQ for 500 brackets",
        body="Please quote 500 pcs for delivery in Germany.",
    )
    newsletter = IncomingEmail(
        **{**base, "external_id": "gmail:newsletter"},
        subject="Weekly company news",
        body="Read the latest stories from our team.",
    )
    drawing_request = IncomingEmail(
        **{
            key: value
            for key, value in {**base, "external_id": "gmail:drawing"}.items()
            if key != "attachments"
        },
        subject="Project file",
        body="Please review the attached specification.",
        attachments=[
            AttachmentData("part-drawing.pdf", "application/pdf", b"%PDF-demo")
        ],
    )
    assert is_likely_inquiry(inquiry) is True
    assert is_likely_inquiry(newsletter) is False
    assert is_likely_inquiry(drawing_request) is True


def test_strip_quoted_reply_removes_chinese_outlook_thread():
    body = """Please quote 250 pcs of TEST-AL-001.

Material: Aluminum 6061

发件人: previous@example.com
发送时间: 2026年7月28日 14:41
收件人: buyer@example.com
主题: Inquiry for Aluminum Brackets

Please quote 500 pcs of AB-001.
"""
    assert strip_quoted_reply(body) == (
        "Please quote 250 pcs of TEST-AL-001.\n\nMaterial: Aluminum 6061"
    )


def test_strip_quoted_reply_removes_english_gmail_thread():
    body = """New product update for your team.

On Tue, Jul 28, 2026 at 2:41 PM Buyer <buyer@example.com> wrote:
Please quote 500 pcs.
"""
    assert strip_quoted_reply(body) == "New product update for your team."


def test_inquiry_filter_ignores_signals_only_present_in_quoted_thread():
    message = IncomingEmail(
        external_id="gmail:quoted-newsletter",
        sender_email="news@example.com",
        sender_name="News",
        subject="Weekly company update",
        body="""Read our latest company news.

发件人: buyer@example.com
发送时间: 2026年7月28日 14:41
收件人: sales@example.com
主题: RFQ for 500 brackets

Please quote 500 pcs.
""",
        received_at=datetime.now(timezone.utc),
        attachments=[],
    )
    assert is_likely_inquiry(message) is False
