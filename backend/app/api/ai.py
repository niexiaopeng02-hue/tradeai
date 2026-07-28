from fastapi import APIRouter, Depends, Request

from app.config import get_settings
from app.schemas.domain import AIStatus
from app.api.auth import get_current_user
from app.models import User
from app.services.audit_service import record_audit
from app.services.automation_service import AIAnalysisRetryService
from app.database import get_db
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/ai", tags=["ai"])


@router.get("/status", response_model=AIStatus)
async def ai_status(_: User = Depends(get_current_user)):
    settings = get_settings()
    return AIStatus(
        mode=settings.ai_mode,
        provider=settings.llm_provider,
        model=settings.openai_model,
        embedding_model=(
            "local-deterministic-v1" if settings.ai_mode == "mock"
            else settings.embedding_model
        ),
        configured=settings.ai_mode == "mock" or bool(settings.openai_api_key),
    )


@router.post("/retry-pending")
async def retry_pending_analysis(
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await AIAnalysisRetryService().run(user_id=user.id)
    record_audit(
        db, user, "AI_PENDING_ANALYSIS_RETRY", "inquiry", None,
        after=result, request=request,
    )
    await db.commit()
    return result
