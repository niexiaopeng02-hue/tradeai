from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.database import get_db
from app.models import Customer, CustomerActivity, Inquiry, User
from app.api.auth import get_current_user
from app.schemas.domain import AnalyzeRequest, EmailRequest, InquiryCreate, InquiryOut
from app.services.agent_service import TradeWorkflow
from app.services.knowledge_service import KnowledgeError
from app.services.rag_service import RAGService
from app.services.llm_service import AIServiceError
from app.services.audit_service import record_audit
from app.core.time import utc_now_naive

router = APIRouter(prefix="/inquiries", tags=["inquiries"])


def inquiry_query():
    return select(Inquiry).options(
        selectinload(Inquiry.customer), selectinload(Inquiry.quotations)
    )


async def get_one(inquiry_id: int, user: User, db: AsyncSession) -> Inquiry:
    inquiry = await db.scalar(
        inquiry_query().join(Inquiry.customer).where(
            Inquiry.id == inquiry_id, Customer.owner_user_id == user.id
        )
    )
    if not inquiry:
        raise HTTPException(404, "Inquiry not found")
    return inquiry


@router.get("", response_model=list[InquiryOut])
async def list_inquiries(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    statement = (
        inquiry_query().join(Inquiry.customer)
        .where(Customer.owner_user_id == user.id)
        .order_by(Inquiry.created_at.desc())
    )
    return list((await db.scalars(statement)).unique().all())


@router.get("/{inquiry_id}", response_model=InquiryOut)
async def inquiry_detail(
    inquiry_id: int, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    return await get_one(inquiry_id, user, db)


@router.post("", response_model=InquiryOut)
async def create_inquiry(
    payload: InquiryCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    customer = await db.scalar(select(Customer).where(
        Customer.id == payload.customer_id, Customer.owner_user_id == user.id
    ))
    if not customer:
        raise HTTPException(404, "Customer not found")
    inquiry = Inquiry(**payload.model_dump(), extracted_data={})
    db.add(inquiry)
    await db.commit()
    return await get_one(inquiry.id, user, db)


@router.post("/{inquiry_id}/analyze")
async def analyze(
    inquiry_id: int, payload: AnalyzeRequest,
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    inquiry = await get_one(inquiry_id, user, db)
    if payload.content:
        inquiry.original_content = payload.content
    try:
        data = await TradeWorkflow().analyze(inquiry)
        query = " ".join(filter(None, [
            data.get("product"), data.get("material"), data.get("country"),
        ])) or inquiry.original_content
        matches = await RAGService().search(query, user.id, db)
    except (AIServiceError, KnowledgeError) as exc:
        raise HTTPException(502, str(exc)) from exc
    await db.commit()
    return {"analysis": data, "matches": matches.model_dump()["matches"], "status": inquiry.status}


@router.post("/{inquiry_id}/email")
async def email(
    inquiry_id: int, payload: EmailRequest, request: Request,
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    inquiry = await get_one(inquiry_id, user, db)
    if not inquiry.extracted_data:
        await TradeWorkflow().analyze(inquiry)
    try:
        reply = await TradeWorkflow().reply(inquiry, payload.tone, db)
    except AIServiceError as exc:
        raise HTTPException(502, str(exc)) from exc
    record_audit(
        db, user, "AI_EMAIL_DRAFT_GENERATED", "inquiry", inquiry.id,
        after={"tone": payload.tone, "status": inquiry.status}, request=request,
    )
    await db.commit()
    return {"reply": reply, "tone": payload.tone, "status": inquiry.status}


@router.post("/{inquiry_id}/email/confirm-sent")
async def confirm_email_sent(
    inquiry_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    inquiry = await get_one(inquiry_id, user, db)
    if not inquiry.ai_reply:
        raise HTTPException(422, "Generate and review an email draft before confirming it sent")
    before_status = inquiry.status
    inquiry.status = "replied"
    inquiry.customer.last_contact_time = utc_now_naive()
    db.add(CustomerActivity(
        customer_id=inquiry.customer_id,
        activity_type="EMAIL",
        content=f"业务员确认已发送询盘回复：{inquiry.subject}",
        related_id=inquiry.id,
    ))
    record_audit(
        db, user, "INQUIRY_REPLY_CONFIRMED_SENT", "inquiry", inquiry.id,
        before={"status": before_status}, after={"status": inquiry.status}, request=request,
    )
    await db.commit()
    return {"status": inquiry.status, "confirmed_sent": True}
