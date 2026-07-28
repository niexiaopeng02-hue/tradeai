from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import Customer, Product, QuotationHistory, QuoteAnalysis
from app.schemas.domain import (
    PricingRecommendation, QuoteAnalyzerResult, WinProbabilityResult,
)
from app.services.revenue_engine.pricing_agent import PricingAgent
from app.services.revenue_engine.quote_analyzer import QuoteAnalyzerAgent
from app.services.revenue_engine.win_probability_agent import WinProbabilityAgent


class RevenueService:
    async def history(
        self,
        db: AsyncSession,
        owner_user_id: int,
        product_id: int,
        quantity: int,
    ) -> list[QuotationHistory]:
        return list((await db.scalars(
            select(QuotationHistory)
            .join(QuotationHistory.customer)
            .where(
                Customer.owner_user_id == owner_user_id,
                QuotationHistory.product_id == product_id,
                QuotationHistory.quantity >= max(1, quantity // 2),
                QuotationHistory.quantity <= quantity * 2,
            )
            .order_by(QuotationHistory.created_at.desc())
        )).all())

    async def pricing(
        self,
        db: AsyncSession,
        customer: Customer,
        product: Product,
        quantity: int,
    ) -> PricingRecommendation:
        return await PricingAgent().recommend(db, customer, product, quantity)

    async def analyze_quote(
        self,
        db: AsyncSession,
        customer: Customer,
        product: Product,
        quantity: int,
        current_price: float,
        currency: str,
    ) -> tuple[PricingRecommendation, QuoteAnalyzerResult, WinProbabilityResult]:
        recommendation = await self.pricing(db, customer, product, quantity)
        history = await self.history(db, customer.owner_user_id, product.id, quantity)
        quotation = QuotationHistory(
            customer_id=customer.id,
            product_id=product.id,
            quantity=quantity,
            unit_price=Decimal(str(current_price)),
            currency=currency.upper(),
            status="DRAFT",
        )
        db.add(quotation)
        await db.flush()
        analysis = QuoteAnalyzerAgent().analyze(
            quotation.id, current_price, recommendation, history
        )
        product_match = self._product_match(customer, product.id)
        win = WinProbabilityAgent().predict(
            customer, current_price, product_match, recommendation, history
        )
        db.add(QuoteAnalysis(
            quotation_id=quotation.id,
            recommended_price=Decimal(str(recommendation.recommended_price)),
            win_probability=Decimal(str(win.win_probability)),
            analysis_result={"quote": analysis.model_dump(), "win": win.model_dump()},
        ))
        await db.flush()
        return recommendation, analysis, win

    @staticmethod
    def _product_match(customer: Customer, product_id: int) -> float:
        matches = [
            float(inquiry.extracted_data.get("confidence", 0) or 0)
            for inquiry in customer.inquiries
            if inquiry.extracted_data and inquiry.extracted_data.get("product_id") in {None, product_id}
        ]
        return max(matches, default=0.8)
