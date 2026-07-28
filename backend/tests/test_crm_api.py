from datetime import datetime, timedelta, timezone
import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from app.api import auth, customers
from app.database import get_db
from app.database.session import Base
from app.models import Customer, Inquiry, User


@pytest.mark.asyncio
async def test_crm_api_lifecycle_ai_and_user_isolation():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with sessions() as db:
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
            last_contact_time=datetime.now(timezone.utc) - timedelta(days=9),
            total_inquiries=1,
            total_quotations=1,
        )
        hidden = Customer(
            owner_user_id=outsider.id,
            company_name="Hidden Customer",
            country="France",
            contact_name="Private User",
            email="private@example.fr",
        )
        db.add_all([customer, hidden])
        await db.flush()
        db.add(Inquiry(
            customer_id=customer.id,
            subject="RFQ for aluminum brackets",
            original_content="Please quote 500 pcs Aluminum 6061 brackets for Germany.",
            extracted_data={"product": "Aluminum Bracket", "quantity": 500},
            status="analyzed",
            source="gmail",
            attachments=[],
        ))
        await db.commit()

    test_app = FastAPI()
    test_app.include_router(auth.router, prefix="/api")
    test_app.include_router(customers.router, prefix="/api")

    async def override_db():
        async with sessions() as db:
            yield db

    test_app.dependency_overrides[get_db] = override_db
    transport = httpx.ASGITransport(app=test_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        login = await client.post("/api/auth/login", json={
            "email": "demo@tradeai.com", "password": "demo123",
        })
        assert login.status_code == 200
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        listing = await client.get("/api/customers", headers=headers)
        assert listing.status_code == 200
        assert [row["company_name"] for row in listing.json()] == ["Kraftwerk Maschinenbau GmbH"]
        assert listing.json()[0]["status"] == "QUOTED"
        assert listing.json()[0]["customer_level"] == "A"

        filtered = await client.get(
            "/api/customers", params={"status": "QUOTED", "level": "A", "keyword": "Germany"}, headers=headers
        )
        assert len(filtered.json()) == 1

        created = await client.post("/api/customers", headers=headers, json={
            "company_name": "New Industrial Buyer",
            "country": "Canada",
            "contact_name": "John Smith",
            "email": "john@newbuyer.ca",
            "customer_level": "B",
        })
        assert created.status_code == 201
        assert created.json()["status"] == "NEW"

        profile = await client.get(f"/api/customers/{customer.id}/profile", headers=headers)
        assert profile.status_code == 200
        assert len(profile.json()["inquiries"]) == 1
        assert len(profile.json()["emails"]) == 1

        updated = await client.patch(
            f"/api/customers/{customer.id}/status",
            headers=headers,
            json={"status": "NEGOTIATING"},
        )
        assert updated.status_code == 200
        assert updated.json()["status"] == "NEGOTIATING"

        analysis = await client.post(f"/api/customers/{customer.id}/analyze", headers=headers)
        assert analysis.status_code == 200
        assert analysis.json() == {
            "summary": "Germany客户，主要关注Aluminum Bracket；累计询盘1次、报价0次，当前处于NEGOTIATING阶段。",
            "interest": "Aluminum Bracket",
            "purchase_intent": "high",
            "conversion_probability": 75,
            "next_action": "确认价格异议和目标交期",
        }

        follow_up = await client.post(f"/api/customers/{customer.id}/follow-up", headers=headers)
        assert follow_up.status_code == 200
        assert follow_up.json()["days_since_contact"] >= 9
        assert "Dear Thomas Müller" in follow_up.json()["email_template"]

        unauthorized = await client.get(f"/api/customers/{hidden.id}/profile", headers=headers)
        assert unauthorized.status_code == 404

    await engine.dispose()
