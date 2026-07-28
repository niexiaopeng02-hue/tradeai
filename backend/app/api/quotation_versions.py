from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.auth import get_current_user
from app.database import get_db
from app.models import Customer, QuotationHistory, QuotationVersion, User
from app.schemas.domain import QuotationVersionCreate, QuotationVersionDiff, QuotationVersionOut
from app.services.audit_service import record_audit, sanitize
from app.services.quotation_version_service import QuotationVersionService

router = APIRouter(prefix="/quotations", tags=["quotation-versions"])


async def owned_quotation(quotation_id: int, user: User, db: AsyncSession) -> QuotationHistory:
    quotation = await db.scalar(
        select(QuotationHistory)
        .join(QuotationHistory.customer)
        .where(QuotationHistory.id == quotation_id, Customer.owner_user_id == user.id)
    )
    if not quotation:
        raise HTTPException(404, "Quotation not found")
    return quotation


@router.get("/{quotation_id}/versions", response_model=list[QuotationVersionDiff])
async def list_versions(
    quotation_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await owned_quotation(quotation_id, user, db)
    versions = list((await db.scalars(
        select(QuotationVersion)
        .where(QuotationVersion.quotation_history_id == quotation_id)
        .order_by(QuotationVersion.version_number)
    )).all())
    service = QuotationVersionService()
    return [
        QuotationVersionDiff(
            version=QuotationVersionOut.model_validate(version),
            differences=service.differences(version, versions[index - 1] if index else None),
        )
        for index, version in enumerate(versions)
    ]


@router.post("/{quotation_id}/versions", response_model=QuotationVersionOut, status_code=201)
async def create_version(
    quotation_id: int,
    payload: QuotationVersionCreate,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    quotation = await owned_quotation(quotation_id, user, db)
    before = sanitize(quotation)
    try:
        version = await QuotationVersionService().create(db, quotation, payload, user)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    record_audit(
        db, user, "QUOTATION_VERSION_CREATED", "quotation", quotation.id,
        before=before, after={"quotation": quotation, "version": version}, request=request,
    )
    await db.commit()
    await db.refresh(version)
    return version


@router.post("/{quotation_id}/restore/{version_id}", response_model=QuotationVersionOut)
async def restore_version(
    quotation_id: int,
    version_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    quotation = await owned_quotation(quotation_id, user, db)
    source = await db.scalar(select(QuotationVersion).where(
        QuotationVersion.id == version_id,
        QuotationVersion.quotation_history_id == quotation_id,
    ))
    if not source:
        raise HTTPException(404, "Quotation version not found")
    payload = QuotationVersionCreate(
        unit_price=float(source.unit_price),
        quantity=source.quantity,
        currency=source.currency,
        payment_term=source.payment_term,
        delivery_time=source.delivery_time,
        change_reason=f"Restored from version {source.version_number}",
    )
    before = sanitize(quotation)
    try:
        restored = await QuotationVersionService().create(db, quotation, payload, user)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    record_audit(
        db, user, "QUOTATION_VERSION_RESTORED", "quotation", quotation.id,
        before=before, after={"quotation": quotation, "restored_from": source.id}, request=request,
    )
    await db.commit()
    await db.refresh(restored)
    return restored
