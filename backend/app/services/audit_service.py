from datetime import date, datetime
from decimal import Decimal
from typing import Any
from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import AuditLog, User

SENSITIVE_KEYS = {
    "access_token", "refresh_token", "password", "password_hash", "secret",
    "api_key", "ai_api_key", "authorization",
}


def sanitize(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {
            str(key): "***REDACTED***" if str(key).lower() in SENSITIVE_KEYS else sanitize(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple, set)):
        return [sanitize(item) for item in value]
    if hasattr(value, "__table__"):
        return {
            column.name: (
                "***REDACTED***" if column.name.lower() in SENSITIVE_KEYS
                else sanitize(getattr(value, column.name))
            )
            for column in value.__table__.columns
        }
    return str(value)


def client_ip(request: Request | None) -> str | None:
    if not request:
        return None
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return request.client.host[:64] if request.client else None


def record_audit(
    db: AsyncSession,
    user: User,
    action: str,
    resource_type: str,
    resource_id: str | int | None,
    before: Any = None,
    after: Any = None,
    request: Request | None = None,
) -> AuditLog:
    log = AuditLog(
        user_id=user.id,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        before_data=sanitize(before),
        after_data=sanitize(after),
        ip_address=client_ip(request),
    )
    db.add(log)
    return log
