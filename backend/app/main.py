import asyncio
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from uuid import uuid4
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from app.api import ai, audit, auth, customers, data_portability, demo, email, inquiry, knowledge, products, quotation, quotation_versions, revenue, sales, settings
from app.api.auth import get_current_user
from app.database import get_db
from app.database.session import Base, SessionLocal, engine
from app.models import Customer, Inquiry, QuotationHistory, User
from sqlalchemy.ext.asyncio import AsyncSession
from app.seed import seed
from app.config import get_settings
from app.core.errors import (
    http_exception_handler, unhandled_exception_handler, validation_exception_handler,
)
from app.core.security import RateLimiter, request_ip
from app.api.health import health_snapshot
from app.core.time import utc_now_naive
from app.services.automation_service import email_automation_loop


@asynccontextmanager
async def lifespan(_: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    if engine.dialect.name == "postgresql":
        import asyncpg
        database_url = get_settings().database_url.replace("postgresql+asyncpg://", "postgresql://")
        connection = await asyncpg.connect(database_url)
        try:
            migration = Path("migrations/007_trial_readiness_hardening.sql").read_text(
                encoding="utf-8"
            )
            await connection.execute(migration)
        finally:
            await connection.close()
    async with SessionLocal() as db:
        await seed(db)
    stop_event = asyncio.Event()
    automation_task = None
    if get_settings().email_auto_sync_enabled:
        automation_task = asyncio.create_task(email_automation_loop(stop_event))
    try:
        yield
    finally:
        if automation_task:
            stop_event.set()
            await automation_task


settings_config = get_settings()
app = FastAPI(
    title="TradeAI API", version="1.0.0", lifespan=lifespan,
    debug=settings_config.debug,
)
app.add_exception_handler(HTTPException, http_exception_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(Exception, unhandled_exception_handler)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings_config.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
)
rate_limiter = RateLimiter()


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    request.state.request_id = request.headers.get("x-request-id") or str(uuid4())
    path = request.url.path
    limit = (
        settings_config.login_attempts_per_minute
        if path == "/api/auth/login"
        else settings_config.rate_limit_per_minute
    )
    key = f"{request_ip(request)}:{path if path == '/api/auth/login' else 'api'}"
    if not rate_limiter.allow(key, limit):
        response = JSONResponse(
            status_code=429,
            content={
                "code": "RATE_LIMIT_EXCEEDED",
                "message": "Too many requests",
                "request_id": request.state.request_id,
            },
        )
    else:
        response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
    return response
app.include_router(auth.router, prefix="/api")
app.include_router(ai.router, prefix="/api")
app.include_router(knowledge.router, prefix="/api")
app.include_router(inquiry.router, prefix="/api")
app.include_router(products.router, prefix="/api")
app.include_router(quotation.router, prefix="/api")
app.include_router(email.router, prefix="/api")
app.include_router(customers.router, prefix="/api")
app.include_router(sales.router, prefix="/api")
app.include_router(revenue.router, prefix="/api")
app.include_router(quotation_versions.router, prefix="/api")
app.include_router(audit.router, prefix="/api")
app.include_router(settings.router, prefix="/api")
app.include_router(data_portability.router, prefix="/api")
app.include_router(demo.router, prefix="/api")


@app.get("/api/health")
async def health():
    return await health_snapshot(check_database=False)


@app.get("/api/health/ready")
async def readiness():
    result = await health_snapshot(check_database=True)
    if result["status"] != "healthy":
        raise HTTPException(503, "Service is not ready")
    return result


@app.get("/api/dashboard")
async def dashboard(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    today_start = utc_now_naive().replace(hour=0, minute=0, second=0, microsecond=0)
    tomorrow = today_start + timedelta(days=1)
    return {
        "today_inquiries": await db.scalar(
            select(func.count(Inquiry.id)).join(Inquiry.customer).where(
                Customer.owner_user_id == user.id,
                Inquiry.created_at >= today_start,
                Inquiry.created_at < tomorrow,
            )
        ) or 0,
        "pending_quotes": await db.scalar(
            select(func.count(QuotationHistory.id))
            .join(QuotationHistory.customer)
            .where(
                Customer.owner_user_id == user.id,
                QuotationHistory.status == "DRAFT",
            )
        ) or 0,
        "customers": await db.scalar(
            select(func.count(Customer.id)).where(Customer.owner_user_id == user.id)
        ) or 0,
        "quoted_value": float(await db.scalar(
            select(func.coalesce(func.sum(
                QuotationHistory.quantity * QuotationHistory.unit_price
            ), 0))
            .join(QuotationHistory.customer)
            .where(
                Customer.owner_user_id == user.id,
                QuotationHistory.created_at >= today_start,
                QuotationHistory.created_at < tomorrow,
            )
        ) or 0),
    }
