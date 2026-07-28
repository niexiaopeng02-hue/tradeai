from datetime import timedelta
from decimal import Decimal
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import (
    Customer, CustomerActivity, Inquiry, PricingRule, Product, Quotation,
    QuotationHistory, QuotationVersion, QuoteAnalysis, SalesTask, User,
)
from app.schemas.domain import DemoResetResult
from app.core.time import utc_now_naive


class DemoResetService:
    async def reset(self, db: AsyncSession, user: User) -> DemoResetResult:
        customer_ids = select(Customer.id).where(Customer.owner_user_id == user.id)
        inquiry_ids = select(Inquiry.id).where(Inquiry.customer_id.in_(customer_ids))
        history_ids = select(QuotationHistory.id).where(
            QuotationHistory.customer_id.in_(customer_ids)
        )
        product_ids = select(Product.id).where(Product.owner_user_id == user.id)
        await db.execute(delete(QuoteAnalysis).where(QuoteAnalysis.quotation_id.in_(history_ids)))
        await db.execute(delete(QuotationVersion).where(
            QuotationVersion.quotation_history_id.in_(history_ids)
        ))
        await db.execute(delete(QuotationHistory).where(
            QuotationHistory.customer_id.in_(customer_ids)
        ))
        await db.execute(delete(SalesTask).where(SalesTask.customer_id.in_(customer_ids)))
        await db.execute(delete(CustomerActivity).where(
            CustomerActivity.customer_id.in_(customer_ids)
        ))
        await db.execute(delete(Quotation).where(Quotation.inquiry_id.in_(inquiry_ids)))
        await db.execute(delete(Inquiry).where(Inquiry.customer_id.in_(customer_ids)))
        await db.execute(delete(Customer).where(Customer.owner_user_id == user.id))
        await db.execute(delete(PricingRule).where(PricingRule.product_id.in_(product_ids)))
        await db.execute(delete(Product).where(Product.owner_user_id == user.id))
        await db.flush()
        return await self._create_demo(db, user)

    async def _create_demo(self, db: AsyncSession, user: User) -> DemoResetResult:
        now = utc_now_naive()
        customers = [
            Customer(
                owner_user_id=user.id, company_name="Kraftwerk Maschinenbau GmbH",
                country="Germany", contact_name="Thomas Müller", email="thomas@kraftwerk.de",
                phone="+49 711 555 0101", status="QUOTED", customer_level="A",
                opportunity_score=85, opportunity_level="HIGH", total_inquiries=1,
                total_quotations=1, last_contact_time=now - timedelta(days=8),
                ai_summary="德国机械行业客户，主要采购铝制精密零件，报价后建议持续跟进。",
            ),
            Customer(
                owner_user_id=user.id, company_name="Pacific Bridge Trading LLC",
                country="USA", contact_name="Emily Carter", email="emily@pacificbridge.com",
                status="CONTACTED", customer_level="B", opportunity_score=62,
                opportunity_level="MEDIUM", total_inquiries=1,
            ),
            Customer(
                owner_user_id=user.id, company_name="Sakura Precision Co., Ltd.",
                country="Japan", contact_name="Hiroshi Tanaka",
                email="tanaka@sakura-precision.jp", status="NEW", customer_level="B",
                opportunity_score=41, opportunity_level="LOW", total_inquiries=1,
            ),
        ]
        products = [
            Product(
                owner_user_id=user.id,
                product_name="Aluminum Bracket", product_code="AB-001",
                material="Aluminum 6061", specification="80×45×6 mm, black anodized",
                price=Decimal("12.80"), minimum_price=Decimal("9.22"), moq=100,
                lead_time="18–22 days",
            ),
            Product(
                owner_user_id=user.id,
                product_name="Custom Heat Sink", product_code="TA-CHS-06",
                material="Aluminum 6063", specification="Extruded, clear anodized",
                price=Decimal("8.40"), minimum_price=Decimal("6.20"), moq=500,
                lead_time="15–18 days",
            ),
            Product(
                owner_user_id=user.id,
                product_name="Stainless Steel Shaft", product_code="TA-SSS-03",
                material="Stainless Steel 304", specification="Ø16×120 mm, Ra 0.8",
                price=Decimal("9.60"), minimum_price=Decimal("7.10"), moq=200,
                lead_time="16–20 days",
            ),
        ]
        db.add_all(customers + products)
        await db.flush()
        inquiries = [
            Inquiry(
                customer_id=customers[0].id, subject="RFQ – 500 pcs aluminum brackets",
                original_content="Please quote 500 pcs Aluminum 6061 brackets for Germany.",
                extracted_data={"product": "Aluminum Bracket", "quantity": 500, "confidence": 0.97},
                status="analyzed", source="gmail", attachments=[],
            ),
            Inquiry(
                customer_id=customers[1].id, subject="Price request for custom heat sinks",
                original_content="We need 2,000 custom heat sinks for the USA.",
                extracted_data={"product": "Custom Heat Sink", "quantity": 2000, "confidence": 0.91},
                status="analyzed", source="outlook", attachments=[],
            ),
            Inquiry(
                customer_id=customers[2].id, subject="Inquiry: stainless shaft",
                original_content="Please quote 1,000 SUS304 shafts for Japan.",
                extracted_data={"product": "Stainless Steel Shaft", "quantity": 1000, "confidence": 0.93},
                status="analyzed", source="gmail", attachments=[],
            ),
        ]
        db.add_all(inquiries)
        await db.flush()
        db.add_all([
            PricingRule(
                product_id=products[0].id, min_quantity=1, max_quantity=499,
                discount_rate=Decimal("0.02"),
            ),
            PricingRule(
                product_id=products[0].id, min_quantity=500, max_quantity=999,
                discount_rate=Decimal("0.06"),
            ),
            PricingRule(
                product_id=products[0].id, min_quantity=1000, max_quantity=999999,
                discount_rate=Decimal("0.10"),
            ),
        ])
        history = QuotationHistory(
            customer_id=customers[0].id, product_id=products[0].id,
            quantity=500, unit_price=Decimal("12.29"), currency="USD", status="SENT",
            payment_term="30% deposit, 70% before shipment", delivery_time="20 days",
        )
        db.add(history)
        await db.flush()
        db.add(QuotationVersion(
            quotation_history_id=history.id, version_number=1,
            unit_price=history.unit_price, quantity=history.quantity, currency=history.currency,
            payment_term=history.payment_term, delivery_time=history.delivery_time,
            change_reason="Demo initial quotation", created_by=user.id,
        ))
        db.add_all([
            SalesTask(
                customer_id=customers[0].id, task_type="FOLLOW_UP_QUOTATION",
                priority="HIGH", content="跟进报价 QT-0001（客户已 8 天未反馈）",
                due_date=now,
            ),
            SalesTask(
                customer_id=customers[1].id, task_type="REPLY_INQUIRY",
                priority="MEDIUM", content="回复定制散热器询盘并确认图纸",
                due_date=now,
            ),
        ])
        await db.flush()
        return DemoResetResult(
            reset=True, customers=len(customers), products=len(products),
            inquiries=len(inquiries), quotations=1, tasks=2,
        )
