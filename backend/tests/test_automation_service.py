import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database.session import Base
from app.models import Customer, Inquiry, User
from app.services.automation_service import AIAnalysisRetryService


@pytest.mark.asyncio
async def test_pending_analysis_retry_is_scoped_to_current_user(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as db:
        first_user = User(email="first@example.com", name="First", password_hash="x")
        second_user = User(email="second@example.com", name="Second", password_hash="x")
        db.add_all([first_user, second_user])
        await db.flush()
        first_customer = Customer(
            owner_user_id=first_user.id,
            company_name="First Buyer",
            country="Germany",
            contact_name="One",
            email="one@example.com",
        )
        second_customer = Customer(
            owner_user_id=second_user.id,
            company_name="Second Buyer",
            country="USA",
            contact_name="Two",
            email="two@example.com",
        )
        db.add_all([first_customer, second_customer])
        await db.flush()
        first_inquiry = Inquiry(
            customer_id=first_customer.id,
            subject="RFQ one",
            original_content="Please quote 500 pcs aluminum brackets.",
            status="analysis_pending",
            extracted_data={},
        )
        second_inquiry = Inquiry(
            customer_id=second_customer.id,
            subject="RFQ two",
            original_content="Please quote 200 pcs shafts.",
            status="analysis_pending",
            extracted_data={},
        )
        db.add_all([first_inquiry, second_inquiry])
        await db.commit()
        first_id = first_inquiry.id
        second_id = second_inquiry.id

    monkeypatch.setattr(
        "app.services.automation_service.SessionLocal", sessions
    )

    async def deterministic_analysis(_workflow, inquiry):
        inquiry.extracted_data = {"product": "Test Product"}
        inquiry.status = "analyzed"
        return inquiry.extracted_data

    monkeypatch.setattr(
        "app.services.automation_service.TradeWorkflow.analyze",
        deterministic_analysis,
    )
    result = await AIAnalysisRetryService().run(user_id=first_user.id, limit=10)

    assert result == {
        "attempted": 1,
        "analyzed": 1,
        "remaining": 0,
        "stopped_reason": None,
    }
    async with sessions() as db:
        assert (await db.get(Inquiry, first_id)).status == "analyzed"
        assert (await db.get(Inquiry, second_id)).status == "analysis_pending"
    await engine.dispose()
