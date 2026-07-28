from app.services.llm_service import LLMService


class EmailService:
    async def generate(
        self, analysis: dict, customer_name: str, quote: dict | None, tone: str,
        context: list[str] | None = None,
    ) -> str:
        return await LLMService().email(analysis, customer_name, quote, tone, context)
