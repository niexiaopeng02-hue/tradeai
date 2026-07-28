from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.auth import get_current_user
from app.config import get_settings
from app.database import get_db
from app.models import User
from app.schemas.domain import SystemSettingsOut, SystemSettingsUpdate
from app.services.audit_service import record_audit
from app.services.settings_service import SettingsService

router = APIRouter(tags=["settings"])


@router.get("/settings", response_model=SystemSettingsOut)
async def get_system_settings(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await SettingsService().get(db, user.id)


@router.patch("/settings", response_model=SystemSettingsOut)
async def update_system_settings(
    payload: SystemSettingsUpdate,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if user.role != "ADMIN":
        raise HTTPException(403, "Administrator permission required")
    before = await SettingsService().get(db, user.id)
    result = await SettingsService().update(db, user.id, payload)
    if payload.ai_mode:
        get_settings().ai_mode = payload.ai_mode
    if payload.ai_model:
        get_settings().openai_model = payload.ai_model
    if payload.ai_api_key:
        get_settings().openai_api_key = payload.ai_api_key
    record_audit(
        db, user, "SYSTEM_SETTINGS_UPDATED", "system_settings", user.id,
        before=before.model_dump(), after=payload.model_dump(exclude_none=True), request=request,
    )
    await db.commit()
    return result


@router.get("/onboarding", response_model=SystemSettingsOut)
async def get_onboarding(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    settings = await SettingsService().get(db, user.id)
    keys = {"onboarding_step", "onboarding_skipped", "onboarding_completed", "company_name"}
    return SystemSettingsOut(
        values={key: settings.values.get(key) for key in keys},
        sensitive_configured={},
    )


@router.patch("/onboarding", response_model=SystemSettingsOut)
async def update_onboarding(
    payload: SystemSettingsUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    allowed = {"onboarding_step", "onboarding_skipped", "onboarding_completed", "company_name"}
    data = payload.model_dump(exclude_none=True)
    if set(data) - allowed:
        raise HTTPException(400, "Only onboarding fields are allowed")
    filtered = SystemSettingsUpdate(**data)
    await SettingsService().update(db, user.id, filtered)
    await db.commit()
    return await get_onboarding(user, db)
