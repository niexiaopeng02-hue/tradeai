import asyncio
import logging

import httpx
from sqlalchemy import func, select

from app.config import get_settings
from app.database.session import SessionLocal
from app.models import Customer, EmailAccount, Inquiry
from app.services.agent_service import TradeWorkflow
from app.services.email_connector.base import EmailConnectorError
from app.services.email_sync_service import EmailSyncService
from app.services.llm_service import AIServiceError

logger = logging.getLogger(__name__)


class AIAnalysisRetryService:
    async def run(
        self, user_id: int | None = None, limit: int | None = None
    ) -> dict[str, int | str | None]:
        batch_size = limit or get_settings().ai_retry_batch_size
        async with SessionLocal() as db:
            statement = (
                select(Inquiry.id)
                .join(Inquiry.customer)
                .where(Inquiry.status == "analysis_pending")
                .order_by(Inquiry.created_at)
                .limit(batch_size)
            )
            if user_id is not None:
                statement = statement.where(Customer.owner_user_id == user_id)
            inquiry_ids = list((await db.scalars(statement)).all())

        analyzed = 0
        attempted = 0
        stopped_reason: str | None = None
        for inquiry_id in inquiry_ids:
            attempted += 1
            async with SessionLocal() as db:
                inquiry = await db.get(Inquiry, inquiry_id)
                if not inquiry or inquiry.status != "analysis_pending":
                    continue
                try:
                    await TradeWorkflow().analyze(inquiry)
                    await db.commit()
                    analyzed += 1
                except AIServiceError as exc:
                    await db.rollback()
                    stopped_reason = str(exc)
                    logger.warning(
                        "Pending inquiry analysis paused: inquiry_id=%s reason=%s",
                        inquiry_id,
                        stopped_reason,
                    )
                    break

        async with SessionLocal() as db:
            remaining_statement = (
                select(func.count(Inquiry.id))
                .join(Inquiry.customer)
                .where(Inquiry.status == "analysis_pending")
            )
            if user_id is not None:
                remaining_statement = remaining_statement.where(
                    Customer.owner_user_id == user_id
                )
            remaining = int(await db.scalar(remaining_statement) or 0)
        return {
            "attempted": attempted,
            "analyzed": analyzed,
            "remaining": remaining,
            "stopped_reason": stopped_reason,
        }


class EmailAutomationService:
    async def run_once(self) -> dict[str, int]:
        async with SessionLocal() as db:
            account_ids = list((await db.scalars(
                select(EmailAccount.id).where(EmailAccount.status == "connected")
            )).all())

        synced = 0
        failed = 0
        for account_id in account_ids:
            async with SessionLocal() as db:
                account = await db.get(EmailAccount, account_id)
                if not account:
                    continue
                try:
                    await EmailSyncService(db).sync_account(account)
                    synced += 1
                except (EmailConnectorError, httpx.HTTPError, ValueError) as exc:
                    await db.rollback()
                    account = await db.get(EmailAccount, account_id)
                    if account:
                        account.status = "error"
                        account.last_error = str(exc)[:500]
                        await db.commit()
                    failed += 1
                    logger.warning(
                        "Automatic email sync failed: account_id=%s reason=%s",
                        account_id,
                        str(exc),
                    )
                except Exception:
                    await db.rollback()
                    failed += 1
                    logger.exception(
                        "Unexpected automatic email sync failure: account_id=%s",
                        account_id,
                    )

        retry = await AIAnalysisRetryService().run()
        logger.info(
            "Email automation completed: accounts=%s failed=%s retry_analyzed=%s "
            "retry_remaining=%s",
            synced,
            failed,
            retry["analyzed"],
            retry["remaining"],
        )
        return {
            "accounts_synced": synced,
            "failed_accounts": failed,
            "retry_analyzed": int(retry["analyzed"]),
            "retry_remaining": int(retry["remaining"]),
        }


async def email_automation_loop(stop_event: asyncio.Event) -> None:
    interval = max(get_settings().email_auto_sync_interval_seconds, 30)
    while not stop_event.is_set():
        try:
            await EmailAutomationService().run_once()
        except Exception:
            logger.exception("Email automation cycle failed")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
        except TimeoutError:
            continue
