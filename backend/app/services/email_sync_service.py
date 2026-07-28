import re
from pathlib import Path
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.config import get_settings
from app.models import Customer, CustomerActivity, EmailAccount, Inquiry
from app.services.agent_service import TradeWorkflow
from app.services.email_connector import IncomingEmail, create_connector
from app.services.email_connector.base import AuthenticationError
from app.services.llm_service import AIServiceError
from app.services.oauth_service import refresh_access_token
from app.services.token_crypto import decrypt_token, encrypt_token
from app.core.time import to_utc_naive, utc_now_naive

SAFE_ATTACHMENT_EXTENSIONS = {
    ".pdf", ".docx", ".doc", ".xlsx", ".xls", ".csv", ".txt",
    ".png", ".jpg", ".jpeg", ".webp", ".zip",
}
INQUIRY_SIGNALS = (
    "rfq", "request for quote", "request for quotation", "quotation", "quote",
    "inquiry", "enquiry", "price request", "pricing", "purchase order", "moq",
    " pcs", "pieces", " units", "delivery requirement", "lead time", "drawing",
)


def strip_quoted_reply(body: str) -> str:
    """Keep only the newest message and remove common quoted-thread blocks."""
    text = (body or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.splitlines()
    cut_at = len(lines)
    for index, line in enumerate(lines):
        stripped = line.strip()
        lower = stripped.lower()
        window = "\n".join(item.strip() for item in lines[index:index + 6]).lower()
        if re.match(r"^-{2,}\s*original message\s*-{2,}$", lower):
            cut_at = index
            break
        if re.match(r"^on .+ wrote:$", lower):
            cut_at = index
            break
        if re.match(r"^发件人\s*[:：]", stripped) and any(
            marker in window for marker in ("发送时间:", "发送时间：", "收件人:", "收件人：", "主题:", "主题：")
        ):
            cut_at = index
            break
        if lower.startswith("from:") and any(
            marker in window for marker in ("\nsent:", "\nto:", "\nsubject:")
        ):
            cut_at = index
            break
    newest = "\n".join(lines[:cut_at]).strip()
    return newest or text.strip()


def is_likely_inquiry(message: IncomingEmail) -> bool:
    searchable = f"{message.subject}\n{strip_quoted_reply(message.body)}".lower()
    if any(signal in searchable for signal in INQUIRY_SIGNALS):
        return True
    return any(
        Path(attachment.filename).suffix.lower()
        in {".pdf", ".docx", ".xlsx", ".xls"}
        for attachment in message.attachments
    )


class EmailSyncService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.settings = get_settings()

    async def sync_account(self, account: EmailAccount) -> dict[str, int]:
        access_token = decrypt_token(account.access_token)
        connector = create_connector(account.provider, access_token or "")
        try:
            messages, cursor = await connector.fetch_messages(
                account.sync_cursor, self.settings.email_sync_max_messages
            )
        except AuthenticationError:
            refresh_token = decrypt_token(account.refresh_token)
            if not refresh_token:
                raise
            new_access, new_refresh = await refresh_access_token(account.provider, refresh_token)
            account.access_token = encrypt_token(new_access)
            if new_refresh:
                account.refresh_token = encrypt_token(new_refresh)
            messages, cursor = await create_connector(account.provider, new_access).fetch_messages(
                account.sync_cursor, self.settings.email_sync_max_messages
            )

        created = 0
        duplicates = 0
        filtered = 0
        analysis_pending = 0
        analysis_attempted = 0
        for message in messages:
            if not message.sender_email or message.sender_email == account.email.lower():
                continue
            exists = await self.db.scalar(
                select(Inquiry.id).where(Inquiry.external_message_id == message.external_id)
            )
            if exists:
                duplicates += 1
                continue
            if (
                self.settings.email_inquiry_filter_enabled
                and not is_likely_inquiry(message)
            ):
                filtered += 1
                continue
            inquiry = await self._create_inquiry(account, message)
            if analysis_attempted >= self.settings.email_sync_ai_max_messages:
                inquiry.status = "analysis_pending"
                inquiry.extracted_data = {}
                analysis_pending += 1
            else:
                analysis_attempted += 1
                try:
                    await TradeWorkflow().analyze(inquiry)
                except AIServiceError:
                    # Mail ingestion must remain reliable when an external model is
                    # unavailable or rate limited. No synthetic analysis is stored.
                    inquiry.status = "analysis_pending"
                    inquiry.extracted_data = {}
                    analysis_pending += 1
            created += 1

        account.sync_cursor = cursor
        account.status = "connected"
        account.last_sync_at = utc_now_naive()
        account.last_error = None
        await self.db.commit()
        return {
            "fetched": len(messages),
            "created": created,
            "duplicates": duplicates,
            "filtered": filtered,
            "analysis_pending": analysis_pending,
        }

    async def _create_inquiry(self, account: EmailAccount, message: IncomingEmail) -> Inquiry:
        customer = await self.db.scalar(
            select(Customer).where(
                Customer.email == message.sender_email,
                Customer.owner_user_id == account.user_id,
            )
        )
        if not customer:
            domain = message.sender_email.split("@")[-1].split(".")[0]
            company = re.sub(r"[-_]+", " ", domain).title()
            customer = Customer(
                owner_user_id=account.user_id,
                company_name=company or message.sender_name,
                country="Unknown",
                contact_name=message.sender_name[:120],
                email=message.sender_email[:255],
                status="NEW",
                customer_level="C",
            )
            self.db.add(customer)
            await self.db.flush()
        attachment_metadata = self._save_attachments(account.id, message)
        newest_body = strip_quoted_reply(message.body)
        inquiry = Inquiry(
            customer_id=customer.id,
            subject=message.subject,
            original_content=newest_body or "(Email contained attachments only)",
            extracted_data={},
            status="pending",
            source=account.provider,
            external_message_id=message.external_id,
            email_account_id=account.id,
            attachments=attachment_metadata,
            created_at=to_utc_naive(message.received_at),
        )
        self.db.add(inquiry)
        await self.db.flush()
        customer.total_inquiries += 1
        customer.last_contact_time = to_utc_naive(message.received_at)
        self.db.add(CustomerActivity(
            customer_id=customer.id,
            activity_type="EMAIL",
            content=f"收到邮件：{message.subject}",
            related_id=inquiry.id,
            created_at=to_utc_naive(message.received_at),
        ))
        return inquiry

    def _save_attachments(self, account_id: int, message: IncomingEmail) -> list[dict]:
        saved: list[dict] = []
        message_key = re.sub(r"[^A-Za-z0-9_-]", "_", message.external_id)[-100:]
        root = Path(self.settings.email_upload_dir).resolve()
        target = (root / str(account_id) / message_key).resolve()
        if root not in target.parents:
            raise ValueError("Unsafe attachment target")
        for attachment in message.attachments:
            suffix = Path(attachment.filename).suffix.lower()
            if suffix not in SAFE_ATTACHMENT_EXTENSIONS:
                saved.append({"filename": attachment.filename[:200], "status": "blocked_type"})
                continue
            if len(attachment.content) > self.settings.email_attachment_max_bytes:
                saved.append({"filename": attachment.filename[:200], "status": "blocked_size"})
                continue
            safe_name = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(attachment.filename).name)[:200]
            target.mkdir(parents=True, exist_ok=True)
            file_path = (target / safe_name).resolve()
            if target not in file_path.parents:
                raise ValueError("Unsafe attachment filename")
            file_path.write_bytes(attachment.content)
            saved.append({
                "filename": safe_name,
                "content_type": attachment.content_type[:120],
                "size": len(attachment.content),
                "path": str(file_path.relative_to(root)),
                "status": "saved",
            })
        return saved
