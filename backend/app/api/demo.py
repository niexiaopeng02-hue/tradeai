from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.auth import get_current_user
from app.config import get_settings
from app.database import get_db
from app.models import User
from app.schemas.domain import DemoResetResult
from app.services.audit_service import record_audit
from app.services.demo_reset_service import DemoResetService

router = APIRouter(prefix="/demo", tags=["demo"])


@router.post("/reset", response_model=DemoResetResult)
async def reset_demo(
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not get_settings().demo_mode:
        raise HTTPException(404, "Demo reset is not available")
    if user.role != "ADMIN":
        raise HTTPException(403, "Administrator permission required")
    result = await DemoResetService().reset(db, user)
    record_audit(
        db, user, "DEMO_DATA_RESET", "demo_environment", None,
        after=result.model_dump(), request=request,
    )
    await db.commit()
    return result
