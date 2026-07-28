from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import PricingRule


@dataclass(frozen=True)
class EffectiveRule:
    discount_rate: Decimal
    country_factor: Decimal
    customer_factor: Decimal
    source: str


async def resolve_rule(
    db: AsyncSession,
    product_id: int,
    quantity: int,
    country: str,
    customer_level: str,
) -> EffectiveRule:
    stored = await db.scalar(
        select(PricingRule)
        .where(
            PricingRule.product_id == product_id,
            PricingRule.min_quantity <= quantity,
            PricingRule.max_quantity >= quantity,
        )
        .order_by(PricingRule.min_quantity.desc())
    )
    discount = Decimal(stored.discount_rate) if stored else _default_quantity_discount(quantity)
    country_base = Decimal(stored.country_factor) if stored else Decimal("1")
    level_base = Decimal(stored.customer_level_factor) if stored else Decimal("1")
    country_adjustment = {
        "Germany": Decimal("1.0200"),
        "France": Decimal("1.0200"),
        "USA": Decimal("1.0100"),
        "Japan": Decimal("1.0300"),
    }.get(country, Decimal("1"))
    level_adjustment = {
        "A": Decimal("0.9700"),
        "B": Decimal("0.9900"),
        "C": Decimal("1.0000"),
    }[customer_level]
    return EffectiveRule(
        discount_rate=discount,
        country_factor=country_base * country_adjustment,
        customer_factor=level_base * level_adjustment,
        source=f"pricing_rule:{stored.id}" if stored else "default_quantity_rule",
    )


def money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _default_quantity_discount(quantity: int) -> Decimal:
    if quantity >= 5000:
        return Decimal("0.15")
    if quantity >= 1000:
        return Decimal("0.10")
    if quantity >= 500:
        return Decimal("0.06")
    if quantity >= 100:
        return Decimal("0.03")
    return Decimal("0")
