from decimal import Decimal
from io import BytesIO

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from openpyxl import Workbook
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.health import health_snapshot
from app.api import auth, demo, settings
from app.config import get_settings
from app.database import get_db
from app.database.session import Base
from app.models import (
    AuditLog, Customer, Product, QuotationHistory, QuotationVersion, SystemSetting, User,
)
from app.schemas.domain import QuotationVersionCreate, SystemSettingsUpdate
from app.services.audit_service import record_audit, sanitize
from app.services.demo_reset_service import DemoResetService
from app.services.import_export_service import ImportService
from app.services.quotation_version_service import QuotationVersionService
from app.services.settings_service import SettingsService


@pytest_asyncio.fixture
async def phase5_db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with sessions() as db:
        yield db
    await engine.dispose()


async def create_user(db, role="ADMIN"):
    user = User(
        email=f"{role.lower()}@tradeai.test", name=role,
        password_hash="demo", role=role,
    )
    db.add(user)
    await db.flush()
    return user


@pytest.mark.asyncio
async def test_audit_log_is_written_and_sensitive_fields_are_redacted(phase5_db):
    user = await create_user(phase5_db)
    record_audit(
        phase5_db, user, "SYSTEM_SETTINGS_UPDATED", "settings", user.id,
        before={"ai_api_key": "old-secret"},
        after={"access_token": "token", "company_name": "TradeAI"},
    )
    await phase5_db.commit()
    log = await phase5_db.scalar(select(AuditLog))
    assert log.before_data["ai_api_key"] == "***REDACTED***"
    assert log.after_data["access_token"] == "***REDACTED***"
    assert log.after_data["company_name"] == "TradeAI"
    assert sanitize({"password": "unsafe"})["password"] == "***REDACTED***"


@pytest.mark.asyncio
async def test_quotation_versions_create_diff_restore_and_lock_accepted(phase5_db):
    user = await create_user(phase5_db)
    customer = Customer(
        owner_user_id=user.id, company_name="Buyer", country="DE",
        contact_name="John", email="john@example.com",
    )
    product = Product(
        owner_user_id=user.id,
        product_name="Bracket", product_code="P5-BRACKET", price=Decimal("5.80"),
        minimum_price=Decimal("5.00"), material="Aluminum 6061",
        specification="Black anodized", moq=100, lead_time="20 days",
    )
    phase5_db.add_all([customer, product])
    await phase5_db.flush()
    quote = QuotationHistory(
        customer_id=customer.id, product_id=product.id, quantity=500,
        unit_price=Decimal("5.80"), currency="USD", status="DRAFT",
        payment_term="T/T", delivery_time="20 days",
    )
    phase5_db.add(quote)
    await phase5_db.flush()
    service = QuotationVersionService()
    first = await service.snapshot_initial(phase5_db, quote, user)
    second = await service.create(
        phase5_db, quote,
        QuotationVersionCreate(
            unit_price=5.4, quantity=1000, currency="USD",
            payment_term="T/T", delivery_time="25 days", change_reason="Quantity discount",
        ), user,
    )
    assert second.version_number == 2
    assert service.differences(second, first)["unit_price"] == {"before": 5.8, "after": 5.4}

    restored = await service.create(
        phase5_db, quote,
        QuotationVersionCreate(
            unit_price=float(first.unit_price), quantity=first.quantity,
            currency=first.currency, payment_term=first.payment_term,
            delivery_time=first.delivery_time, change_reason="Restore v1",
        ), user,
    )
    assert restored.version_number == 3
    assert quote.unit_price == Decimal("5.80")
    quote.status = "ACCEPTED"
    with pytest.raises(ValueError, match="cannot be modified"):
            await service.create(
                phase5_db, quote,
                QuotationVersionCreate(
                    unit_price=5.1, quantity=500, currency="USD",
                    payment_term="T/T", delivery_time="20 days",
                    change_reason="Forbidden edit",
                ),
                user,
            )


@pytest.mark.asyncio
async def test_settings_never_return_plaintext_sensitive_value(phase5_db):
    user = await create_user(phase5_db)
    service = SettingsService()
    result = await service.update(
        phase5_db, user.id,
        SystemSettingsUpdate(company_name="Acme Export", ai_api_key="sk-private"),
    )
    assert "ai_api_key" not in result.values
    assert result.sensitive_configured["ai_api_key"] is True
    row = await phase5_db.scalar(select(SystemSetting).where(
        SystemSetting.setting_key == "ai_api_key"
    ))
    assert row.setting_value != "sk-private"
    assert await service.sensitive_value(phase5_db, user.id, "ai_api_key") == "sk-private"


def product_workbook() -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.append([
        "product_code", "product_name", "material", "specification",
        "base_price", "minimum_price", "moq", "lead_time",
    ])
    sheet.append(["OK-001", "Valid bracket", "6061", "Black", 6, 5, 100, "20 days"])
    sheet.append(["BAD-001", "Invalid price", "6061", "Black", 4, 5, 100, "20 days"])
    stream = BytesIO()
    workbook.save(stream)
    return stream.getvalue()


@pytest.mark.asyncio
async def test_excel_import_reports_success_and_error_rows(phase5_db):
    user = await create_user(phase5_db)
    result = await ImportService().products(
        phase5_db, user.id, product_workbook(), "products.xlsx"
    )
    assert result.success_count == 1
    assert result.failed_count == 1
    assert result.errors[0].row == 3
    assert "minimum_price" in result.errors[0].reason
    assert await phase5_db.scalar(select(func.count(Product.id))) == 1


@pytest.mark.asyncio
async def test_demo_reset_recreates_data_without_deleting_user(phase5_db):
    user = await create_user(phase5_db)
    result = await DemoResetService().reset(phase5_db, user)
    await phase5_db.commit()
    assert result.customers == 3
    assert result.products == 3
    assert await phase5_db.get(User, user.id) is not None
    assert await phase5_db.scalar(select(func.count(QuotationVersion.id))) >= 1


@pytest.mark.asyncio
async def test_health_payload_has_no_secrets():
    result = await health_snapshot(check_database=False)
    serialized = str(result).lower()
    assert result["api"] == "ok"
    assert "password" not in serialized
    assert "token" not in serialized
    assert "postgresql://" not in serialized


@pytest.mark.asyncio
async def test_settings_and_demo_reset_require_admin_role():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with sessions() as db:
        admin = User(email="admin@test.com", name="Admin", password_hash="admin-pass", role="ADMIN")
        sales_user = User(email="demo@tradeai.com", name="Sales", password_hash="demo123", role="SALES")
        db.add_all([admin, sales_user])
        await db.commit()

    test_app = FastAPI()
    test_app.include_router(auth.router, prefix="/api")
    test_app.include_router(settings.router, prefix="/api")
    test_app.include_router(demo.router, prefix="/api")

    async def override_db():
        async with sessions() as db:
            yield db

    test_app.dependency_overrides[get_db] = override_db
    original_demo_mode = get_settings().demo_mode
    get_settings().demo_mode = True
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=test_app), base_url="http://test",
        ) as client:
            login = await client.post("/api/auth/login", json={
                "email": "demo@tradeai.com", "password": "demo123",
            })
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
            settings_response = await client.patch(
                "/api/settings", headers=headers, json={"company_name": "Forbidden"},
            )
            reset_response = await client.post("/api/demo/reset", headers=headers)
            assert settings_response.status_code == 403
            assert reset_response.status_code == 403
    finally:
        get_settings().demo_mode = original_demo_mode
        await engine.dispose()
