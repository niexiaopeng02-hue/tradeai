from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from app.models import Customer, Inquiry


@dataclass(frozen=True)
class TaskCandidate:
    task_type: str
    priority: str
    content: str
    due_date: datetime


class FollowUpAgent:
    """Evaluates explicit sales SLAs and proposes actions; it never sends email."""

    def recommend(self, customer: Customer, inquiries: list[Inquiry]) -> list[TaskCandidate]:
        now = datetime.now(timezone.utc)
        candidates: list[TaskCandidate] = []
        latest_inquiry = max(inquiries, key=lambda item: item.created_at, default=None)
        if latest_inquiry:
            inquiry_age = now - self._aware(latest_inquiry.created_at)
            awaiting_reply = latest_inquiry.status in {"pending", "analyzed"} and not latest_inquiry.ai_reply
            if awaiting_reply and inquiry_age > timedelta(hours=24):
                candidates.append(TaskCandidate(
                    "REPLY_INQUIRY",
                    "HIGH" if inquiry_age > timedelta(hours=48) else "MEDIUM",
                    f"回复客户询盘：{latest_inquiry.subject}（已等待 {inquiry_age.days or 1} 天）",
                    now,
                ))

        quotes = [quote for inquiry in inquiries for quote in inquiry.quotations]
        latest_quote = max(quotes, key=lambda item: item.created_at, default=None)
        if latest_quote and customer.status in {"QUOTED", "NEGOTIATING"}:
            quote_age = now - self._aware(latest_quote.created_at)
            if quote_age > timedelta(days=7):
                candidates.append(TaskCandidate(
                    "FOLLOW_UP_QUOTATION",
                    "HIGH" if customer.opportunity_level == "HIGH" else "MEDIUM",
                    f"跟进报价 QT-{latest_quote.id:04d}（客户已 {quote_age.days} 天未反馈）",
                    now,
                ))

        last_contact = customer.last_contact_time
        if customer.opportunity_level == "HIGH" and last_contact:
            inactive_days = (now - self._aware(last_contact)).days
            if inactive_days > 30:
                candidates.append(TaskCandidate(
                    "CUSTOMER_REACTIVATE",
                    "HIGH",
                    f"重新激活高价值客户，已 {inactive_days} 天无联系",
                    now + timedelta(days=1),
                ))
        return candidates

    @staticmethod
    def _aware(value: datetime) -> datetime:
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
