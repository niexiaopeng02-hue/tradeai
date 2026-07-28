from decimal import Decimal
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import QuotationHistory, QuotationVersion, User
from app.schemas.domain import QuotationVersionCreate


class QuotationVersionService:
    async def create(
        self,
        db: AsyncSession,
        quotation: QuotationHistory,
        payload: QuotationVersionCreate,
        user: User,
    ) -> QuotationVersion:
        if quotation.status == "ACCEPTED":
            raise ValueError("Accepted quotations cannot be modified")
        latest = await db.scalar(select(func.max(QuotationVersion.version_number)).where(
            QuotationVersion.quotation_history_id == quotation.id
        ))
        version = QuotationVersion(
            quotation_history_id=quotation.id,
            version_number=(latest or 0) + 1,
            unit_price=Decimal(str(payload.unit_price)),
            quantity=payload.quantity,
            currency=payload.currency.upper(),
            payment_term=payload.payment_term,
            delivery_time=payload.delivery_time,
            change_reason=payload.change_reason,
            created_by=user.id,
        )
        quotation.unit_price = version.unit_price
        quotation.quantity = version.quantity
        quotation.currency = version.currency
        quotation.payment_term = version.payment_term
        quotation.delivery_time = version.delivery_time
        db.add(version)
        await db.flush()
        return version

    async def snapshot_initial(
        self,
        db: AsyncSession,
        quotation: QuotationHistory,
        user: User,
        reason: str = "Initial quotation",
    ) -> QuotationVersion:
        existing = await db.scalar(select(func.count(QuotationVersion.id)).where(
            QuotationVersion.quotation_history_id == quotation.id
        ))
        if existing:
            raise ValueError("Initial quotation version already exists")
        version = QuotationVersion(
            quotation_history_id=quotation.id,
            version_number=1,
            unit_price=quotation.unit_price,
            quantity=quotation.quantity,
            currency=quotation.currency,
            payment_term=quotation.payment_term,
            delivery_time=quotation.delivery_time,
            change_reason=reason,
            created_by=user.id,
        )
        db.add(version)
        await db.flush()
        return version

    @staticmethod
    def differences(
        version: QuotationVersion,
        previous: QuotationVersion | None,
    ) -> dict[str, dict[str, str | int | float | None]]:
        fields = ["unit_price", "quantity", "currency", "payment_term", "delivery_time"]
        result = {}
        for field in fields:
            before = getattr(previous, field) if previous else None
            after = getattr(version, field)
            if isinstance(before, Decimal):
                before = float(before)
            if isinstance(after, Decimal):
                after = float(after)
            if before != after:
                result[field] = {"before": before, "after": after}
        return result
