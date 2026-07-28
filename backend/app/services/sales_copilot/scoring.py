from dataclasses import dataclass
from datetime import datetime, timezone
from app.models import Customer, Inquiry


@dataclass(frozen=True)
class ScoreBreakdown:
    score: int
    level: str
    reason: str
    factors: dict[str, int | float | str]


def score_opportunity(customer: Customer, inquiries: list[Inquiry]) -> ScoreBreakdown:
    now = datetime.now(timezone.utc)
    quotes = [quote for inquiry in inquiries for quote in inquiry.quotations]
    quantities = [
        int(inquiry.extracted_data.get("quantity", 0) or 0)
        for inquiry in inquiries if inquiry.extracted_data
    ]
    confidences = [
        float(inquiry.extracted_data.get("confidence", 0) or 0)
        for inquiry in inquiries if inquiry.extracted_data
    ]
    replies = sum(1 for inquiry in inquiries if inquiry.ai_reply)
    last_interaction = customer.last_contact_time or max(
        (_aware(inquiry.created_at) for inquiry in inquiries), default=None
    )
    days_since_contact = (now - _aware(last_interaction)).days if last_interaction else 365

    inquiry_points = min(20, len(inquiries) * 7)
    quotation_points = min(20, len(quotes) * 12)
    recency_points = 15 if days_since_contact <= 7 else 10 if days_since_contact <= 30 else 0
    quantity_points = min(10, sum(quantities) // 100)
    match_points = round(min(10, (max(confidences, default=0) * 10)))
    stage_points = {
        "NEW": 0, "CONTACTED": 5, "QUOTED": 12,
        "NEGOTIATING": 18, "WON": 25, "LOST": -20,
    }[customer.status]
    level_points = {"A": 5, "B": 2, "C": 0}[customer.customer_level]
    reply_points = min(5, replies * 2)
    score = max(0, min(100, 10 + inquiry_points + quotation_points + recency_points +
                       quantity_points + match_points + stage_points + level_points + reply_points))
    level = "HIGH" if score >= 80 else "MEDIUM" if score >= 50 else "LOW"
    reasons = []
    if len(inquiries) >= 2:
        reasons.append("客户多次询价")
    if quotes:
        reasons.append(f"已有{len(quotes)}次报价")
    if sum(quantities):
        reasons.append(f"明确采购数量{sum(quantities)}pcs")
    if max(confidences, default=0) >= 0.8:
        reasons.append("产品匹配度高")
    if days_since_contact <= 7:
        reasons.append("近期互动活跃")
    if not reasons:
        reasons.append("当前有效业务信号较少")
    return ScoreBreakdown(
        score=score,
        level=level,
        reason="，".join(reasons),
        factors={
            "inquiry_count": len(inquiries),
            "quotation_count": len(quotes),
            "reply_count": replies,
            "days_since_contact": days_since_contact,
            "total_quantity": sum(quantities),
            "max_product_match": round(max(confidences, default=0), 2),
            "crm_stage": customer.status,
        },
    )


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
