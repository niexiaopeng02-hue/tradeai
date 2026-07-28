from datetime import datetime, timedelta, timezone
from decimal import Decimal
import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import selectinload
from app.api import auth, sales
from app.database import get_db
from app.database.session import Base
from app.models import Customer, Inquiry, Product, Quotation, SalesTask, User
from app.services.sales_copilot import EmailWriterAgent, FollowUpAgent, OpportunityAgent, TaskAgent


async def seed_sales_data(session):
    owner = User(email="demo@tradeai.com", name="Alex Chen", password_hash="demo123")
    outsider = User(email="other@tradeai.com", name="Other", password_hash="x")
    session.add_all([owner, outsider])
    await session.flush()
    now = datetime.now(timezone.utc)
    customer = Customer(
        owner_user_id=owner.id,
        company_name="Kraftwerk Maschinenbau GmbH",
        country="Germany",
        contact_name="Thomas Müller",
        email="thomas@kraftwerk.de",
        status="QUOTED",
        customer_level="A",
        last_contact_time=now - timedelta(days=9),
        total_inquiries=2,
        total_quotations=1,
    )
    hidden = Customer(
        owner_user_id=outsider.id,
        company_name="Hidden Industries",
        country="France",
        contact_name="Private Buyer",
        email="private@hidden.fr",
    )
    product = Product(
        owner_user_id=owner.id,
        product_name="Aluminum Bracket",
        product_code="TEST-ALB",
        material="Aluminum 6061",
        specification="Black anodized",
        price=Decimal("12.80"),
        moq=100,
        lead_time="20 days",
    )
    session.add_all([customer, hidden, product])
    await session.flush()
    inquiry_one = Inquiry(
        customer_id=customer.id,
        subject="RFQ 500 aluminum brackets",
        original_content="Please quote 500 pcs Aluminum 6061 brackets.",
        extracted_data={"product": "Aluminum Bracket", "quantity": 500, "confidence": 0.94},
        status="analyzed",
        source="gmail",
        attachments=[],
        created_at=now - timedelta(days=9),
    )
    inquiry_two = Inquiry(
        customer_id=customer.id,
        subject="Updated quantity 1200 pcs",
        original_content="Our updated demand is 1200 pcs.",
        extracted_data={"product": "Aluminum Bracket", "quantity": 1200, "confidence": 0.97},
        status="analyzed",
        source="gmail",
        attachments=[],
        created_at=now - timedelta(days=8),
    )
    session.add_all([inquiry_one, inquiry_two])
    await session.flush()
    session.add(Quotation(
        inquiry_id=inquiry_one.id,
        product_id=product.id,
        quantity=500,
        unit_price=Decimal("12.29"),
        total_price=Decimal("6145"),
        delivery_time="20 days",
        created_at=now - timedelta(days=8),
    ))
    await session.commit()
    return customer.id, hidden.id


@pytest.mark.asyncio
async def test_agents_score_create_tasks_idempotently_and_write_personalized_email():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with sessions() as db:
        customer_id, _ = await seed_sales_data(db)
        customer = await db.scalar(
            select(Customer)
            .where(Customer.id == customer_id)
            .options(selectinload(Customer.inquiries).selectinload(Inquiry.quotations))
        )
        result = await OpportunityAgent().analyze(customer, customer.inquiries)
        assert result.score >= 80
        assert result.level == "HIGH"
        assert customer.last_ai_analysis_time.tzinfo is None
        assert result.factors["total_quantity"] == 1700
        assert "产品匹配度高" in result.reason

        candidates = FollowUpAgent().recommend(customer, customer.inquiries)
        assert {item.task_type for item in candidates} == {"REPLY_INQUIRY", "FOLLOW_UP_QUOTATION"}
        created, skipped = await TaskAgent().create_missing(db, customer, candidates)
        await db.commit()
        assert len(created) == 2 and skipped == 0
        assert all(task.due_date.tzinfo is None for task in created)
        _, skipped_again = await TaskAgent().create_missing(db, customer, candidates)
        assert skipped_again == 2

        for purpose in [
            "quotation_follow_up", "product_recommendation", "relationship_maintenance",
        ]:
            draft = await EmailWriterAgent().write(customer, customer.inquiries, purpose)
            assert draft.purpose == purpose
            assert "Thomas" in draft.content
            assert "Aluminum Bracket" in draft.content
    await engine.dispose()


@pytest.mark.asyncio
async def test_sales_copilot_api_and_jwt_isolation():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with sessions() as db:
        customer_id, hidden_id = await seed_sales_data(db)

    test_app = FastAPI()
    test_app.include_router(auth.router, prefix="/api")
    test_app.include_router(sales.router, prefix="/api")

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

        opportunity = await client.post(f"/api/customers/{customer_id}/opportunity", headers=headers)
        assert opportunity.status_code == 200
        assert opportunity.json()["level"] == "HIGH"

        email = await client.post(
            f"/api/customers/{customer_id}/follow-up-email",
            headers=headers,
            json={"purpose": "quotation_follow_up"},
        )
        assert email.status_code == 200
        assert "Aluminum Bracket" in email.json()["content"]

        first_run = await client.post("/api/sales/copilot/run", headers=headers)
        second_run = await client.post("/api/sales/copilot/run", headers=headers)
        assert first_run.status_code == 200
        assert first_run.json()["tasks_created"] == 2
        assert second_run.json()["tasks_created"] == 0
        assert second_run.json()["tasks_skipped"] == 2

        tasks = await client.get(
            "/api/sales/tasks", params={"status": "TODO", "priority": "HIGH"}, headers=headers,
        )
        assert tasks.status_code == 200
        assert len(tasks.json()) >= 1
        task_id = tasks.json()[0]["id"]
        completed = await client.patch(
            f"/api/sales/tasks/{task_id}", headers=headers, json={"status": "DONE"},
        )
        assert completed.status_code == 200
        assert completed.json()["status"] == "DONE"

        hidden = await client.post(f"/api/customers/{hidden_id}/opportunity", headers=headers)
        assert hidden.status_code == 404

    async with sessions() as db:
        assert await db.scalar(select(func.count(SalesTask.id))) == 2
    await engine.dispose()
