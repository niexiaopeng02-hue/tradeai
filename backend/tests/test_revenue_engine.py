from decimal import Decimal
import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import selectinload
from app.api import auth, revenue
from app.database import get_db
from app.database.session import Base
from app.models import (
    Customer, PricingRule, Product, QuotationHistory, QuoteAnalysis, User,
)
from app.services.revenue_engine import PricingAgent, QuoteAnalyzerAgent, WinProbabilityAgent


async def seed_revenue_data(db):
    owner = User(email="demo@tradeai.com", name="Alex Chen", password_hash="demo123")
    outsider = User(email="other@tradeai.com", name="Other", password_hash="x")
    db.add_all([owner, outsider])
    await db.flush()
    customer = Customer(
        owner_user_id=owner.id,
        company_name="Kraftwerk Maschinenbau GmbH",
        country="Germany",
        contact_name="Thomas Müller",
        email="thomas@kraftwerk.de",
        status="QUOTED",
        customer_level="A",
        opportunity_score=85,
        opportunity_level="HIGH",
    )
    hidden = Customer(
        owner_user_id=outsider.id,
        company_name="Hidden Buyer",
        country="France",
        contact_name="Private",
        email="private@hidden.fr",
    )
    product = Product(
        owner_user_id=owner.id,
        product_name="Aluminum Bracket",
        product_code="REV-ALB",
        material="Aluminum 6061",
        specification="Black anodized",
        price=Decimal("10.00"),
        moq=100,
        lead_time="20 days",
    )
    db.add_all([customer, hidden, product])
    await db.flush()
    db.add_all([
        PricingRule(
            product_id=product.id, min_quantity=1, max_quantity=499,
            discount_rate=Decimal("0.00"),
        ),
        PricingRule(
            product_id=product.id, min_quantity=500, max_quantity=999,
            discount_rate=Decimal("0.05"),
        ),
        PricingRule(
            product_id=product.id, min_quantity=1000, max_quantity=999999,
            discount_rate=Decimal("0.10"),
        ),
        QuotationHistory(
            customer_id=customer.id, product_id=product.id, quantity=1000,
            unit_price=Decimal("8.70"), currency="USD", status="ACCEPTED",
        ),
        QuotationHistory(
            customer_id=customer.id, product_id=product.id, quantity=1200,
            unit_price=Decimal("8.90"), currency="USD", status="ACCEPTED",
        ),
        QuotationHistory(
            customer_id=customer.id, product_id=product.id, quantity=1000,
            unit_price=Decimal("10.20"), currency="USD", status="REJECTED",
        ),
    ])
    await db.commit()
    return customer.id, hidden.id, product.id


@pytest.mark.asyncio
async def test_pricing_history_analysis_and_win_probability_are_deterministic():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with sessions() as db:
        customer_id, _, product_id = await seed_revenue_data(db)
        customer = await db.scalar(
            select(Customer)
            .where(Customer.id == customer_id)
            .options(selectinload(Customer.inquiries))
        )
        product = await db.get(Product, product_id)
        low_quantity = await PricingAgent().recommend(db, customer, product, 100)
        high_quantity = await PricingAgent().recommend(db, customer, product, 1000)

        assert low_quantity.calculation["discount_rate"] == 0.0
        assert high_quantity.calculation["discount_rate"] == 0.1
        assert high_quantity.recommended_price < low_quantity.recommended_price
        assert high_quantity.calculation["historical_accepted_count"] == 2
        assert high_quantity.price_range.min <= high_quantity.recommended_price <= high_quantity.price_range.max

        history = list((await db.scalars(select(QuotationHistory))).all())
        analysis = QuoteAnalyzerAgent().analyze(99, 10.0, high_quantity, history)
        assert analysis.risk_level == "HIGH"
        assert analysis.historical_accepted_range.min == 8.7
        assert analysis.historical_accepted_range.max == 8.9
        assert "历史成交范围" in analysis.analysis

        win = WinProbabilityAgent().predict(customer, high_quantity.recommended_price, 0.95, high_quantity, history)
        assert win.win_probability >= 0.75
        assert win.level == "HIGH"
        assert win.factors["opportunity_score"] == 85
    await engine.dispose()


@pytest.mark.asyncio
async def test_revenue_api_persists_analysis_and_enforces_jwt_ownership():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with sessions() as db:
        customer_id, hidden_id, product_id = await seed_revenue_data(db)

    test_app = FastAPI()
    test_app.include_router(auth.router, prefix="/api")
    test_app.include_router(revenue.router, prefix="/api")

    async def override_db():
        async with sessions() as db:
            yield db

    test_app.dependency_overrides[get_db] = override_db
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=test_app), base_url="http://test",
    ) as client:
        login = await client.post("/api/auth/login", json={
            "email": "demo@tradeai.com", "password": "demo123",
        })
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        request = {"customer_id": customer_id, "product_id": product_id, "quantity": 1000}

        pricing = await client.post("/api/revenue/pricing", headers=headers, json=request)
        assert pricing.status_code == 200
        assert pricing.json()["calculation"]["discount_rate"] == 0.1

        intelligence = await client.post("/api/revenue/analyze-quote", headers=headers, json={
            **request, "current_price": 10.0, "currency": "USD",
        })
        assert intelligence.status_code == 200
        assert intelligence.json()["quote_analysis"]["risk_level"] == "HIGH"
        assert intelligence.json()["win_prediction"]["win_probability"] > 0

        probability = await client.post("/api/revenue/win-probability", headers=headers, json={
            **request, "quoted_price": 8.85, "product_match": 0.95,
        })
        assert probability.status_code == 200
        assert probability.json()["level"] == "HIGH"

        saved = await client.post("/api/quotations/history", headers=headers, json={
            **request, "unit_price": 8.85, "currency": "USD", "status": "ACCEPTED",
        })
        assert saved.status_code == 201

        dashboard = await client.get("/api/revenue/dashboard", headers=headers)
        assert dashboard.status_code == 200
        assert dashboard.json()["today_quotes"] >= 2
        assert len(dashboard.json()["recent_analyses"]) == 1

        hidden = await client.post("/api/revenue/pricing", headers=headers, json={
            "customer_id": hidden_id, "product_id": product_id, "quantity": 1000,
        })
        assert hidden.status_code == 404

    async with sessions() as db:
        assert await db.scalar(select(func.count(QuoteAnalysis.id))) == 1
        won = await db.get(Customer, customer_id)
        assert won.status == "WON"
    await engine.dispose()
