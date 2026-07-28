from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.api.auth import get_current_user
from app.database import get_db
from app.models import Customer, CustomerActivity, Inquiry, User
from app.schemas.domain import (
    CustomerAIProfile, CustomerCreate, CustomerOut, CustomerProfile,
    CustomerStatusUpdate, FollowUpSuggestion,
)
from app.services.customer_ai_service import CustomerAIService
from app.services.audit_service import record_audit
from app.core.time import to_utc_naive, utc_now_naive

router = APIRouter(prefix="/customers", tags=["customers"])


def profile_options():
    return (
        selectinload(Customer.inquiries).selectinload(Inquiry.quotations)
    )


async def owned_customer(customer_id: int, user: User, db: AsyncSession) -> Customer:
    customer = await db.scalar(
        select(Customer)
        .where(Customer.id == customer_id, Customer.owner_user_id == user.id)
        .options(profile_options(), selectinload(Customer.activities))
    )
    if not customer:
        raise HTTPException(404, "Customer not found")
    return customer


@router.get("", response_model=list[CustomerOut])
async def list_customers(
    status: Literal["NEW", "CONTACTED", "QUOTED", "NEGOTIATING", "WON", "LOST"] | None = None,
    level: Literal["A", "B", "C"] | None = None,
    keyword: str | None = Query(default=None, max_length=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    statement = select(Customer).where(Customer.owner_user_id == user.id)
    if status:
        statement = statement.where(Customer.status == status)
    if level:
        statement = statement.where(Customer.customer_level == level)
    if keyword:
        pattern = f"%{keyword.strip()}%"
        statement = statement.where(or_(
            Customer.company_name.ilike(pattern),
            Customer.country.ilike(pattern),
            Customer.email.ilike(pattern),
        ))
    return list((await db.scalars(statement.order_by(Customer.updated_at.desc()))).all())


@router.post("", response_model=CustomerOut, status_code=201)
async def create_customer(
    payload: CustomerCreate,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    exists = await db.scalar(select(Customer.id).where(
        Customer.owner_user_id == user.id,
        Customer.email == payload.email.lower(),
    ))
    if exists:
        raise HTTPException(409, "Customer email already exists")
    customer = Customer(
        owner_user_id=user.id,
        **payload.model_dump(exclude={"email"}),
        email=payload.email.lower(),
        status="NEW",
    )
    db.add(customer)
    await db.flush()
    db.add(CustomerActivity(
        customer_id=customer.id,
        activity_type="NOTE",
        content="创建客户档案",
    ))
    record_audit(db, user, "CUSTOMER_CREATED", "customer", customer.id, after=customer, request=request)
    await db.commit()
    await db.refresh(customer)
    return customer


@router.get("/{customer_id}/profile", response_model=CustomerProfile)
async def customer_profile(
    customer_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    customer = await owned_customer(customer_id, user, db)
    inquiries = sorted(customer.inquiries, key=lambda item: item.created_at, reverse=True)
    quotes = [
        {
            "id": quote.id,
            "inquiry_id": item.id,
            "subject": item.subject,
            "quantity": quote.quantity,
            "currency": quote.currency,
            "total_price": float(quote.total_price),
            "status": quote.status,
            "created_at": quote.created_at.isoformat(),
        }
        for item in inquiries for quote in item.quotations
    ]
    inquiry_data = [
        {
            "id": item.id, "subject": item.subject, "status": item.status,
            "source": item.source, "created_at": item.created_at.isoformat(),
            "product": item.extracted_data.get("product") if item.extracted_data else None,
        }
        for item in inquiries
    ]
    ai_profile = None
    if customer.ai_summary:
        generated = await CustomerAIService().analyze(customer, inquiries)
        ai_profile = generated.model_copy(update={"summary": customer.ai_summary})
    return CustomerProfile(
        customer=customer,
        inquiries=inquiry_data,
        quotations=quotes,
        emails=[item for item in inquiry_data if item["source"] in {"gmail", "outlook"}],
        activities=sorted(customer.activities, key=lambda item: item.created_at, reverse=True),
        ai_profile=ai_profile,
    )


@router.patch("/{customer_id}/status", response_model=CustomerOut)
async def update_customer_status(
    customer_id: int,
    payload: CustomerStatusUpdate,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    customer = await owned_customer(customer_id, user, db)
    previous = customer.status
    before = {"status": previous}
    customer.status = payload.status
    customer.updated_at = utc_now_naive()
    db.add(CustomerActivity(
        customer_id=customer.id,
        activity_type="NOTE",
        content=f"客户阶段从 {previous} 更新为 {payload.status}",
    ))
    record_audit(
        db, user, "CUSTOMER_STATUS_CHANGED", "customer", customer.id,
        before=before, after={"status": payload.status}, request=request,
    )
    await db.commit()
    await db.refresh(customer)
    return customer


@router.post("/{customer_id}/analyze", response_model=CustomerAIProfile)
async def analyze_customer(
    customer_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    customer = await owned_customer(customer_id, user, db)
    profile = await CustomerAIService().analyze(customer, customer.inquiries)
    customer.ai_summary = profile.summary
    customer.updated_at = utc_now_naive()
    record_audit(
        db, user, "AI_CUSTOMER_ANALYSIS_TRIGGERED", "customer", customer.id,
        after=profile.model_dump(), request=request,
    )
    await db.commit()
    return profile


@router.post("/{customer_id}/follow-up", response_model=FollowUpSuggestion)
async def customer_follow_up(
    customer_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    customer = await owned_customer(customer_id, user, db)
    suggestion = await CustomerAIService().follow_up(customer, customer.inquiries)
    customer.next_follow_up_time = to_utc_naive(suggestion.recommended_date)
    db.add(CustomerActivity(
        customer_id=customer.id,
        activity_type="FOLLOW_UP",
        content=suggestion.suggestion,
    ))
    record_audit(
        db, user, "AI_FOLLOW_UP_TRIGGERED", "customer", customer.id,
        after={"suggestion": suggestion.suggestion}, request=request,
    )
    await db.commit()
    return suggestion
