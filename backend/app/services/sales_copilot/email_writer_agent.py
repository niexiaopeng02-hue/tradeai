from collections import Counter
from app.config import get_settings
from app.models import Customer, Inquiry
from app.schemas.domain import EmailDraft


class EmailWriterAgent:
    """Creates evidence-grounded sales drafts; sending always requires user confirmation."""

    async def write(self, customer: Customer, inquiries: list[Inquiry], purpose: str) -> EmailDraft:
        products = [
            inquiry.extracted_data.get("product")
            for inquiry in inquiries
            if inquiry.extracted_data and inquiry.extracted_data.get("product")
        ]
        product = Counter(products).most_common(1)[0][0] if products else "your current sourcing project"
        quotes = [quote for inquiry in inquiries for quote in inquiry.quotations]
        mock_draft = self._mock_draft(customer, product, quotes, purpose)
        settings = get_settings()
        if settings.ai_mode == "mock":
            return mock_draft
        if not settings.openai_api_key:
            raise RuntimeError("Real AI mode is not configured: OPENAI_API_KEY is missing")
        from langchain_openai import ChatOpenAI
        llm = ChatOpenAI(
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url,
            model=settings.openai_model,
            temperature=0.3,
        ).with_structured_output(EmailDraft)
        history = "\n".join(
            f"- {item.subject}: {item.original_content[:400]}" for item in inquiries[:8]
        )
        return await llm.ainvoke(
            "Write a concise personalized B2B foreign-trade email. Use only supplied facts; "
            "do not invent prices, certifications or delivery promises.\n"
            f"Purpose={purpose}; Customer={customer.company_name}; Country={customer.country}; "
            f"Contact={customer.contact_name}; Interest={product}\nHistory:\n{history}"
        )

    def _mock_draft(self, customer: Customer, product: str, quotes: list, purpose: str) -> EmailDraft:
        first_name = customer.contact_name.split()[0]
        if purpose == "product_recommendation":
            subject = f"New product options for your {product} sourcing"
            body = (
                f"Dear {first_name},\n\nBased on your previous interest in {product}, we have prepared "
                "several related manufacturing options that may help reduce lead time and simplify sourcing. "
                "Would you like us to send specifications and sample availability?\n\n"
                "Best regards,\nTradeAI Sales Team"
            )
        elif purpose == "relationship_maintenance":
            subject = "Checking in — support for your upcoming projects"
            body = (
                f"Dear {first_name},\n\nI hope all is well at {customer.company_name}. "
                f"We appreciate our conversations regarding {product} and would be glad to support any "
                "upcoming requirements, samples, or technical reviews.\n\n"
                "Best regards,\nTradeAI Sales Team"
            )
        else:
            quote_ref = f" quotation QT-{quotes[-1].id:04d}" if quotes else " proposal"
            subject = f"Follow-up regarding {product}"
            body = (
                f"Dear {first_name},\n\nI am following up on our{quote_ref} for {product}. "
                "Please let us know if you have feedback on the specification, quantity, or delivery plan. "
                "We would be happy to review any adjustments with your team.\n\n"
                "Best regards,\nTradeAI Sales Team"
            )
        return EmailDraft(subject=subject, content=body, purpose=purpose)
