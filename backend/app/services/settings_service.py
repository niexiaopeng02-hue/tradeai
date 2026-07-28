import json
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import SystemSetting
from app.schemas.domain import SystemSettingsOut, SystemSettingsUpdate
from app.services.token_crypto import decrypt_token, encrypt_token

SENSITIVE_KEYS = {"ai_api_key"}
DEFAULTS = {
    "company_name": "TradeAI Demo Trading Co.",
    "logo_url": "",
    "default_currency": "USD",
    "default_payment_term": "30% deposit, 70% before shipment",
    "default_delivery_time": "20–25 days",
    "quote_validity_days": 30,
    "default_email_signature": "Best regards,\nTradeAI Sales Team",
    "minimum_margin_rate": 0.18,
    "ai_mode": "mock",
    "ai_model": "gpt-4.1-mini",
    "onboarding_step": 0,
    "onboarding_skipped": False,
    "onboarding_completed": False,
}


class SettingsService:
    async def get(self, db: AsyncSession, user_id: int) -> SystemSettingsOut:
        rows = list((await db.scalars(
            select(SystemSetting).where(SystemSetting.user_id == user_id)
        )).all())
        values = dict(DEFAULTS)
        sensitive = {key: False for key in SENSITIVE_KEYS}
        for row in rows:
            if row.setting_key in SENSITIVE_KEYS:
                sensitive[row.setting_key] = bool(row.setting_value)
                continue
            try:
                values[row.setting_key] = json.loads(row.setting_value)
            except json.JSONDecodeError:
                values[row.setting_key] = row.setting_value
        return SystemSettingsOut(values=values, sensitive_configured=sensitive)

    async def update(
        self,
        db: AsyncSession,
        user_id: int,
        payload: SystemSettingsUpdate,
    ) -> SystemSettingsOut:
        updates = payload.model_dump(exclude_none=True)
        for key, value in updates.items():
            row = await db.scalar(select(SystemSetting).where(
                SystemSetting.user_id == user_id,
                SystemSetting.setting_key == key,
            ))
            stored = encrypt_token(str(value)) if key in SENSITIVE_KEYS else json.dumps(value)
            if row:
                row.setting_value = stored or ""
            else:
                db.add(SystemSetting(
                    user_id=user_id, setting_key=key, setting_value=stored or "",
                ))
        await db.flush()
        return await self.get(db, user_id)

    async def sensitive_value(
        self, db: AsyncSession, user_id: int, key: str,
    ) -> str | None:
        if key not in SENSITIVE_KEYS:
            raise ValueError("Setting is not sensitive")
        row = await db.scalar(select(SystemSetting).where(
            SystemSetting.user_id == user_id,
            SystemSetting.setting_key == key,
        ))
        return decrypt_token(row.setting_value) if row and row.setting_value else None
