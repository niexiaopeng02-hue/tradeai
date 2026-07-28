from decimal import Decimal
from statistics import median
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import Customer, Product, QuotationHistory
from app.schemas.domain import PriceRange, PricingRecommendation
from app.services.revenue_engine.pricing_rules import money, resolve_rule


class PricingAgent:
    """Calculates prices from stored rules and owned history; AI only explains evidence."""

    async def recommend(
        self,
        db: AsyncSession,
        customer: Customer,
        product: Product,
        quantity: int,
    ) -> PricingRecommendation:
        rule = await resolve_rule(
            db, product.id, quantity, customer.country, customer.customer_level
        )
        history = list((await db.scalars(
            select(QuotationHistory)
            .join(QuotationHistory.customer)
            .where(
                Customer.owner_user_id == customer.owner_user_id,
                QuotationHistory.product_id == product.id,
                QuotationHistory.quantity >= max(1, quantity // 2),
                QuotationHistory.quantity <= quantity * 2,
            )
        )).all())
        accepted = [Decimal(item.unit_price) for item in history if item.status == "ACCEPTED"]
        base = Decimal(product.price)
        calculated = base * (Decimal("1") - rule.discount_rate) * rule.country_factor * rule.customer_factor
        historical_price = Decimal(str(median([float(value) for value in accepted]))) if accepted else None
        recommended = calculated
        if historical_price is not None:
            recommended = calculated * Decimal("0.75") + historical_price * Decimal("0.25")
        price_floor = base * Decimal("0.72")
        recommended = max(recommended, price_floor)
        recommended = money(recommended)
        minimum = money(max(price_floor, recommended * Decimal("0.96")))
        maximum = money(recommended * Decimal("1.04"))
        confidence = min(0.95, 0.66 + (0.08 if rule.source.startswith("pricing_rule") else 0) + min(0.18, len(history) * 0.03))

        reasons = [
            f"{customer.customer_level}级客户系数 {float(rule.customer_factor):.3f}",
            f"{quantity}pcs 数量折扣 {float(rule.discount_rate) * 100:.1f}%",
            f"{customer.country}市场系数 {float(rule.country_factor):.3f}",
        ]
        if historical_price is not None:
            reasons.append(f"类似订单历史成交中位价 USD {money(historical_price)}")
        else:
            reasons.append("暂无可比成交记录，主要依据定价规则")
        return PricingRecommendation(
            customer_id=customer.id,
            product_id=product.id,
            quantity=quantity,
            base_price=float(money(base)),
            recommended_price=float(recommended),
            price_range=PriceRange(min=float(minimum), max=float(maximum)),
            confidence=round(confidence, 2),
            reason="；".join(reasons),
            calculation={
                "base_price": float(money(base)),
                "discount_rate": float(rule.discount_rate),
                "country_factor": float(rule.country_factor),
                "customer_level_factor": float(rule.customer_factor),
                "historical_accepted_count": len(accepted),
                "rule_source": rule.source,
                "price_floor": float(money(price_floor)),
            },
        )
