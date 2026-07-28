import logging

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.auth import get_current_user
from app.database import get_db
from app.models import EmailAccount, User
from app.schemas.domain import EmailAccountOut, EmailConnectRequest, EmailSyncRequest, EmailSyncResult
from app.services.email_connector import create_connector
from app.services.email_connector.base import EmailConnectorError
from app.services.email_sync_service import EmailSyncService
from app.services.token_crypto import encrypt_token
from app.services.audit_service import record_audit
from app.core.time import utc_now_naive
from app.config import get_settings
from app.services.oauth_service import (
    decode_gmail_state, exchange_gmail_code, gmail_authorization_url,
)
from app.services.email_connector.base import AuthenticationError

router = APIRouter(prefix="/email", tags=["email"])
logger = logging.getLogger(__name__)


@router.get("/oauth/gmail/start")
async def start_gmail_oauth(user: User = Depends(get_current_user)):
    try:
        return {"authorization_url": gmail_authorization_url(user.id)}
    except AuthenticationError as exc:
        raise HTTPException(503, str(exc)) from exc


@router.get("/oauth/gmail/callback")
async def gmail_oauth_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    frontend = get_settings().frontend_url.rstrip("/")
    if error:
        return RedirectResponse(f"{frontend}/settings?gmail=denied")
    if not code or not state:
        return RedirectResponse(f"{frontend}/settings?gmail=invalid")
    try:
        user_id = decode_gmail_state(state)
        user = await db.get(User, user_id)
        if not user:
            raise AuthenticationError("TradeAI user no longer exists")
        access_token, refresh_token = await exchange_gmail_code(code)
        verified_email = await create_connector("gmail", access_token).account_email()
        account = await db.scalar(select(EmailAccount).where(
            EmailAccount.user_id == user.id,
            EmailAccount.provider == "gmail",
            EmailAccount.email == verified_email,
        ))
        if account:
            account.access_token = encrypt_token(access_token) or ""
            if refresh_token:
                account.refresh_token = encrypt_token(refresh_token)
            account.status = "connected"
            account.last_error = None
        else:
            account = EmailAccount(
                user_id=user.id,
                provider="gmail",
                email=verified_email,
                access_token=encrypt_token(access_token) or "",
                refresh_token=encrypt_token(refresh_token),
                status="connected",
            )
            db.add(account)
        await db.flush()
        record_audit(
            db, user, "EMAIL_ACCOUNT_CONNECTED", "email_account", account.id,
            after={"provider": "gmail", "email": verified_email, "status": "connected"},
            request=request,
        )
        await db.commit()
    except (AuthenticationError, EmailConnectorError, httpx.HTTPError) as exc:
        await db.rollback()
        if isinstance(exc, AuthenticationError):
            error_code = "token_exchange"
        elif isinstance(exc, EmailConnectorError) and "HTTP 403" in str(exc):
            error_code = "api_access"
        elif isinstance(exc, httpx.HTTPError):
            error_code = "provider_unavailable"
        else:
            error_code = "error"
        logger.warning(
            "Gmail OAuth callback failed: error_code=%s exception_type=%s detail=%s",
            error_code,
            type(exc).__name__,
            str(exc),
        )
        return RedirectResponse(f"{frontend}/settings?gmail={error_code}")
    return RedirectResponse(f"{frontend}/settings?gmail=connected")


@router.post("/connect", response_model=EmailAccountOut)
async def connect_email(
    payload: EmailConnectRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        verified_email = await create_connector(payload.provider, payload.access_token).account_email()
    except EmailConnectorError as exc:
        raise HTTPException(400, str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(502, "Email provider is temporarily unavailable") from exc
    if verified_email != payload.email.lower():
        raise HTTPException(400, "The authenticated mailbox does not match the submitted email")
    account = await db.scalar(
        select(EmailAccount).where(
            EmailAccount.user_id == user.id,
            EmailAccount.provider == payload.provider,
            EmailAccount.email == verified_email,
        )
    )
    if account:
        account.access_token = encrypt_token(payload.access_token)
        if payload.refresh_token:
            account.refresh_token = encrypt_token(payload.refresh_token)
        account.status = "connected"
        account.last_error = None
    else:
        account = EmailAccount(
            user_id=user.id,
            provider=payload.provider,
            email=verified_email,
            access_token=encrypt_token(payload.access_token) or "",
            refresh_token=encrypt_token(payload.refresh_token),
        )
        db.add(account)
    await db.commit()
    await db.refresh(account)
    record_audit(
        db, user, "EMAIL_ACCOUNT_CONNECTED", "email_account", account.id,
        after={"provider": account.provider, "email": account.email, "status": account.status},
        request=request,
    )
    await db.commit()
    return account


@router.post("/sync", response_model=EmailSyncResult)
async def sync_email(
    payload: EmailSyncRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    statement = select(EmailAccount).where(EmailAccount.user_id == user.id)
    if payload.account_id:
        statement = statement.where(EmailAccount.id == payload.account_id)
    accounts = list((await db.scalars(statement)).all())
    if payload.account_id and not accounts:
        raise HTTPException(404, "Email account not found")
    result = {
        "accounts_synced": 0,
        "messages_fetched": 0,
        "inquiries_created": 0,
        "duplicates_skipped": 0,
        "messages_filtered": 0,
        "ai_analysis_pending": 0,
        "failed_accounts": 0,
    }
    service = EmailSyncService(db)
    for account in accounts:
        try:
            stats = await service.sync_account(account)
            result["accounts_synced"] += 1
            result["messages_fetched"] += stats["fetched"]
            result["inquiries_created"] += stats["created"]
            result["duplicates_skipped"] += stats["duplicates"]
            result["messages_filtered"] += stats["filtered"]
            result["ai_analysis_pending"] += stats["analysis_pending"]
        except (EmailConnectorError, httpx.HTTPError, ValueError) as exc:
            account_id = account.id
            await db.rollback()
            account = await db.get(EmailAccount, account_id)
            if not account:
                continue
            account.status = "error"
            account.last_error = str(exc)[:500]
            account.last_sync_at = utc_now_naive()
            await db.commit()
            result["failed_accounts"] += 1
    record_audit(
        db, user, "EMAIL_SYNC_COMPLETED", "email_account",
        payload.account_id, after=result, request=request,
    )
    await db.commit()
    return result


@router.get("/status", response_model=list[EmailAccountOut])
async def email_status(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return list((await db.scalars(
        select(EmailAccount)
        .where(EmailAccount.user_id == user.id)
        .order_by(EmailAccount.created_at.desc())
    )).all())
