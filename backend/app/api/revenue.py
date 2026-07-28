from datetime import datetime, timezone
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.api.auth import get_current_user
from app.api.customers import owned_customer
from app.database import get_db
from app.models import Customer, CustomerActivity, Product, QuotationHistory, QuoteAnalysis, User
from app.schemas.domain import (
    PricingRecommendation, PricingRequest, QuotationHistoryCreate, QuotationHistoryOut,
    QuoteAnalyzeRequest, QuoteIntelligenceResult, RevenueDashboard,
    WinProbabilityRequest, WinProbabilityResult,
)
from app.services.revenue_engine import RevenueService, WinProbabilityAgent
from app.services.audit_service import record_audit, sanitize
from app.services.quotation_version_service import QuotationVersionService
from app.schemas.domain import QuotationVersionCreate

router = APIRouter(tags=["revenue-engine"])


async def get_product(product_id: int, user: User, db: AsyncSession) -> Product:
    product = await db.scalar(select(Product).where(
        Product.id == product_id, Product.owner_user_id == user.id
    ))
    if not product:
        raise HTTPException(404, "Product not found")
    return product


@router.post("/revenue/pricing", response_model=PricingRecommendation)
async def pricing_recommendation(
    payload: PricingRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    customer = await owned_customer(payload.customer_id, user, db)
    product = await get_product(payload.product_id, user, db)
    return await RevenueService().pricing(db, customer, product, payload.quantity)


@router.post("/revenue/analyze-quote", response_model=QuoteIntelligenceResult)
async def analyze_quote(
    payload: QuoteAnalyzeRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    customer = await owned_customer(payload.customer_id, user, db)
    product = await get_product(payload.product_id, user, db)
    pricing, analysis, win = await RevenueService().analyze_quote(
        db, customer, product, payload.quantity, payload.current_price, payload.currency
    )
    record_audit(
        db, user, "AI_QUOTE_ANALYSIS_TRIGGERED", "quotation", analysis.quotation_history_id,
        after={"pricing": pricing.model_dump(), "analysis": analysis.model_dump(), "win": win.model_dump()},
        request=request,
    )
    await db.commit()
    return QuoteIntelligenceResult(
        pricing=pricing, quote_analysis=analysis, win_prediction=win
    )


@router.post("/revenue/win-probability", response_model=WinProbabilityResult)
async def win_probability(
    payload: WinProbabilityRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    customer = await owned_customer(payload.customer_id, user, db)
    product = await get_product(payload.product_id, user, db)
    service = RevenueService()
    recommendation = await service.pricing(db, customer, product, payload.quantity)
    history = await service.history(db, user.id, product.id, payload.quantity)
    return WinProbabilityAgent().predict(
        customer, payload.quoted_price, payload.product_match, recommendation, history
    )


@router.post("/quotations/history", response_model=QuotationHistoryOut, status_code=201)
async def save_quotation_history(
    payload: QuotationHistoryCreate,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    customer = await owned_customer(payload.customer_id, user, db)
    await get_product(payload.product_id, user, db)
    history = None
    before = None
    action = "QUOTATION_CREATED"
    if payload.quotation_id:
        history = await db.scalar(select(QuotationHistory).where(
            QuotationHistory.id == payload.quotation_id,
            QuotationHistory.customer_id == customer.id,
        ))
        if not history:
            raise HTTPException(404, "Quotation history not found")
        before = sanitize(history)
        action = "QUOTATION_UPDATED"
        if history.status != payload.status:
            action = "QUOTATION_STATUS_CHANGED"
        if history.status == "ACCEPTED":
            raise HTTPException(409, "Accepted quotations cannot be modified")
        history.product_id = payload.product_id
        history.status = payload.status
        await QuotationVersionService().create(
            db, history,
            QuotationVersionCreate(
                unit_price=payload.unit_price,
                quantity=payload.quantity,
                currency=payload.currency,
                payment_term=history.payment_term,
                delivery_time=history.delivery_time,
                change_reason="Updated via quotation workflow",
            ),
            user,
        )
    else:
        history = QuotationHistory(
            customer_id=customer.id,
            product_id=payload.product_id,
            quantity=payload.quantity,
            unit_price=Decimal(str(payload.unit_price)),
            currency=payload.currency.upper(),
            status=payload.status,
        )
        db.add(history)
        await db.flush()
        await QuotationVersionService().snapshot_initial(db, history, user)
    if payload.status == "ACCEPTED":
        customer.status = "WON"
    db.add(CustomerActivity(
        customer_id=customer.id,
        activity_type="QUOTATION",
        content=f"报价结果记录为 {payload.status}：{payload.currency.upper()} {payload.unit_price:.2f} × {payload.quantity}",
        related_id=history.id,
    ))
    record_audit(
        db, user, action, "quotation", history.id,
        before=before, after=history, request=request,
    )
    await db.commit()
    await db.refresh(history)
    return history


@router.get("/revenue/dashboard", response_model=RevenueDashboard)
async def revenue_dashboard(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    histories = list((await db.scalars(
        select(QuotationHistory)
        .join(QuotationHistory.customer)
        .where(Customer.owner_user_id == user.id)
        .options(selectinload(QuotationHistory.customer), selectinload(QuotationHistory.product))
        .order_by(QuotationHistory.created_at.desc())
    )).unique().all())
    analyses = list((await db.scalars(
        select(QuoteAnalysis)
        .join(QuoteAnalysis.quotation)
        .join(QuotationHistory.customer)
        .where(Customer.owner_user_id == user.id)
        .options(
            selectinload(QuoteAnalysis.quotation).selectinload(QuotationHistory.customer),
            selectinload(QuoteAnalysis.quotation).selectinload(QuotationHistory.product),
        )
        .order_by(QuoteAnalysis.created_at.desc())
    )).unique().all())
    today = datetime.now(timezone.utc).date()
    today_quotes = [item for item in histories if _aware(item.created_at).date() == today]
    quoted_amount = sum(float(item.unit_price) * item.quantity for item in today_quotes)
    latest_probability = {
        analysis.quotation_id: float(analysis.win_probability) for analysis in analyses
    }
    expected = sum(
        float(item.unit_price) * item.quantity * latest_probability.get(item.id, 0.5)
        for item in today_quotes
    )
    high_risk = sum(
        1 for item in analyses
        if item.analysis_result.get("quote", {}).get("risk_level") == "HIGH"
    )
    recent = [
        {
            "quotation_id": item.quotation_id,
            "customer": item.quotation.customer.company_name,
            "product": item.quotation.product.product_name,
            "quoted_price": float(item.quotation.unit_price),
            "recommended_price": float(item.recommended_price),
            "win_probability": float(item.win_probability),
            "risk_level": item.analysis_result.get("quote", {}).get("risk_level", "LOW"),
            "created_at": item.created_at.isoformat(),
        }
        for item in analyses[:6]
    ]
    return RevenueDashboard(
        today_quotes=len(today_quotes),
        quoted_amount=round(quoted_amount, 2),
        expected_revenue=round(expected, 2),
        high_risk_quotes=high_risk,
        recent_analyses=recent,
    )


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
