from collections import Counter
from datetime import datetime, timezone
from app.config import get_settings
from app.models import Customer, Inquiry
from app.schemas.domain import CustomerAIProfile, FollowUpSuggestion


class CustomerAIService:
    """Structured customer intelligence built only from owned CRM records."""

    async def analyze(self, customer: Customer, inquiries: list[Inquiry]) -> CustomerAIProfile:
        interests = [
            item.extracted_data.get("product")
            for item in inquiries
            if item.extracted_data and item.extracted_data.get("product")
        ]
        top_interest = Counter(interests).most_common(1)[0][0] if interests else "尚未识别"
        quotations = sum(len(item.quotations) for item in inquiries)
        intent = "high" if customer.status in {"QUOTED", "NEGOTIATING", "WON"} or quotations else "medium" if inquiries else "low"
        probability = {
            "NEW": 15, "CONTACTED": 30, "QUOTED": 55,
            "NEGOTIATING": 75, "WON": 100, "LOST": 5,
        }[customer.status]
        mock_profile = CustomerAIProfile(
            summary=(
                f"{customer.country}客户，主要关注{top_interest}；"
                f"累计询盘{len(inquiries)}次、报价{quotations}次，当前处于{customer.status}阶段。"
            ),
            interest=top_interest,
            purchase_intent=intent,
            conversion_probability=probability,
            next_action=self._next_action(customer.status),
        )
        settings = get_settings()
        if settings.ai_mode == "mock":
            return mock_profile
        if not settings.openai_api_key:
            raise RuntimeError("Real AI mode is not configured: OPENAI_API_KEY is missing")
        from langchain_openai import ChatOpenAI
        llm = ChatOpenAI(
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url,
            model=settings.openai_model,
            temperature=0,
        ).with_structured_output(CustomerAIProfile)
        evidence = "\n".join(
            f"- {item.subject}: {item.original_content[:600]} | extracted={item.extracted_data}"
            for item in inquiries
        )
        return await llm.ainvoke(
            "You are a foreign-trade CRM analyst. Return a concise customer profile using only the evidence. "
            "conversion_probability must be 0-100.\n"
            f"Customer: {customer.company_name}, {customer.country}, stage={customer.status}\n{evidence}"
        )

    async def follow_up(self, customer: Customer, inquiries: list[Inquiry]) -> FollowUpSuggestion:
        now = datetime.now(timezone.utc)
        last_contact = customer.last_contact_time or max(
            (self._aware(item.created_at) for item in inquiries),
            default=now,
        )
        days = max(0, (now - self._aware(last_contact)).days)
        quoted = customer.status in {"QUOTED", "NEGOTIATING"} or any(item.quotations for item in inquiries)
        reason = (
            f"客户报价后已{days}天未回复，建议发送项目进度跟进邮件"
            if quoted else
            f"客户已{days}天未联系，建议确认当前采购计划和技术要求"
        )
        product = next(
            (item.extracted_data.get("product") for item in inquiries if item.extracted_data.get("product")),
            "your project",
        )
        template = (
            f"Dear {customer.contact_name},\n\n"
            f"I hope you are doing well. I am following up regarding {product}. "
            "Please let us know if you have any feedback on our proposal or if we can provide "
            "samples, updated specifications, or delivery options.\n\n"
            "Best regards,\nTradeAI Sales Team"
        )
        return FollowUpSuggestion(
            suggestion=reason,
            email_template=template,
            days_since_contact=days,
            recommended_date=now,
        )

    @staticmethod
    def _next_action(status: str) -> str:
        return {
            "NEW": "确认需求并建立首次联系",
            "CONTACTED": "补充技术参数并准备报价",
            "QUOTED": "报价后 7 天内发送跟进邮件",
            "NEGOTIATING": "确认价格异议和目标交期",
            "WON": "安排生产交接并维护复购机会",
            "LOST": "记录丢单原因并在季度后重新激活",
        }[status]

    @staticmethod
    def _aware(value: datetime) -> datetime:
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
