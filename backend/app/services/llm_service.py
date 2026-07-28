import re

from pydantic import ValidationError

from app.config import get_settings
from app.schemas.domain import EmailDraft, InquiryAnalysis


class AIServiceError(RuntimeError):
    pass


class LLMService:
    """Explicit Mock/Real boundary. Real-mode failures never become mock successes."""

    def _real_llm(self, temperature: float = 0):
        settings = get_settings()
        if not settings.openai_api_key:
            raise AIServiceError("Real AI mode is not configured: OPENAI_API_KEY is missing")
        try:
            from langchain_openai import ChatOpenAI
            return ChatOpenAI(
                api_key=settings.openai_api_key,
                base_url=settings.openai_base_url,
                model=settings.openai_model,
                temperature=temperature,
                timeout=settings.llm_timeout_seconds,
                max_retries=0,
            )
        except Exception as exc:
            raise AIServiceError(f"Unable to initialize the configured AI model: {exc}") from exc

    async def analyze(self, content: str) -> InquiryAnalysis:
        settings = get_settings()
        if settings.ai_mode == "mock":
            return self._mock_analysis(content)
        try:
            return await self._real_llm().with_structured_output(InquiryAnalysis).ainvoke(
                "Extract only facts explicitly present in this foreign-trade inquiry. "
                "Use null for every missing product, quantity, material, country, delivery requirement, "
                "or intent. Do not infer certifications or requirements.\nEMAIL:\n" + content
            )
        except ValidationError as exc:
            raise AIServiceError(f"AI returned invalid structured inquiry data: {exc}") from exc
        except AIServiceError:
            raise
        except Exception as exc:
            raise AIServiceError(f"AI inquiry analysis failed: {type(exc).__name__}") from exc

    def _mock_analysis(self, content: str) -> InquiryAnalysis:
        lowered = content.lower()
        quantity_match = re.search(r"\b(\d[\d,]{0,8})\s*(?:pcs|pieces|units)\b", content, re.I)
        country = next(
            (country for country in ["Germany", "USA", "Japan", "France", "Canada"]
             if country.lower() in lowered),
            None,
        )
        material = next(
            (material for material in [
                "Aluminum 6061", "Aluminum 6063", "Stainless Steel 304",
                "Brass", "Carbon Steel",
            ] if material.lower() in lowered),
            None,
        )
        product = None
        for keyword, name in [
            ("bracket", "Aluminum Bracket"),
            ("heat sink", "Custom Heat Sink"),
            ("shaft", "Stainless Steel Shaft"),
            ("enclosure", "Sheet Metal Enclosure"),
        ]:
            if keyword in lowered:
                product = name
                break
        delivery_match = re.search(
            r"(?:delivery|lead time)[^\n.]{0,30}?(?:within\s+)?(\d+\s+(?:days?|weeks?))",
            content,
            re.I,
        )
        requirements = [
            phrase for needle, phrase in [
                ("rohs", "RoHS"),
                ("sample", "Samples requested"),
                ("black anod", "Black anodized"),
            ] if needle in lowered
        ]
        return InquiryAnalysis(
            product=product,
            quantity=int(quantity_match.group(1).replace(",", "")) if quantity_match else None,
            material=material,
            country=country,
            delivery_requirement=delivery_match.group(1) if delivery_match else None,
            intent="quotation" if any(word in lowered for word in ["quote", "quotation", "rfq"]) else None,
            requirements=requirements,
            confidence=1.0 if any([product, quantity_match, material, country]) else 0.0,
        )

    async def email(
        self, analysis: dict, customer_name: str, quote: dict | None, tone: str,
        context: list[str] | None = None,
    ) -> str:
        settings = get_settings()
        if settings.ai_mode == "mock":
            return self._mock_email(analysis, customer_name, quote, tone)
        evidence = {
            "analysis": analysis,
            "quote": quote,
            "retrieved_context": context or [],
        }
        try:
            result = await self._real_llm(temperature=0.2).with_structured_output(EmailDraft).ainvoke(
                "Write a concise English B2B email using only the supplied evidence. "
                "Do not invent prices, quantities, specifications, certifications, delivery dates, "
                "or customer facts. The draft requires human review before sending.\n"
                f"Tone={tone}; Contact={customer_name}; Evidence={evidence}"
            )
            return result.content
        except ValidationError as exc:
            raise AIServiceError(f"AI returned an invalid email structure: {exc}") from exc
        except AIServiceError:
            raise
        except Exception as exc:
            raise AIServiceError(f"AI email generation failed: {type(exc).__name__}") from exc

    def _mock_email(
        self, analysis: dict, customer_name: str, quote: dict | None, tone: str
    ) -> str:
        product = analysis.get("product") or "your requested product"
        quantity = analysis.get("quantity")
        quantity_text = f"{quantity} pcs of " if quantity is not None else ""
        if tone == "follow_up":
            return (
                f"Dear {customer_name},\n\nI am following up regarding {quantity_text}{product}. "
                "Please let us know if you have feedback or additional confirmed requirements.\n\n"
                "Best regards,\nTradeAI Sales Team\n\n[Mock AI draft — human review required]"
            )
        price_line = (
            f"Our recorded draft offer is USD {quote['unit_price']:.2f}/pc, total "
            f"USD {quote['total_price']:.2f}, with {quote['delivery_time']} lead time."
            if quote else
            "We will prepare an offer after the missing commercial details are confirmed."
        )
        return (
            f"Dear {customer_name},\n\nThank you for your inquiry regarding "
            f"{quantity_text}{product}. {price_line}\n\nPlease confirm any missing drawing revision "
            "or delivery details before quotation approval.\n\nBest regards,\nTradeAI Sales Team\n\n"
            "[Mock AI draft — human review required]"
        )
