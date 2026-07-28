from decimal import Decimal
from typing import Any, TypedDict
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import CustomerActivity, Inquiry, Quotation
from app.services.email_service import EmailService
from app.services.llm_service import LLMService
from app.services.rag_service import RAGService


class WorkflowState(TypedDict, total=False):
    inquiry: Inquiry
    db: AsyncSession
    tone: str
    analysis: dict
    matches: list
    quotation: Quotation
    reply: str


class TradeWorkflow:
    """Explicit four-agent workflow: analyze -> retrieve -> price -> compose."""

    async def analyze(self, inquiry: Inquiry) -> dict:
        result = await LLMService().analyze(inquiry.original_content)
        inquiry.extracted_data = result.model_dump()
        inquiry.status = "analyzed"
        return inquiry.extracted_data

    async def quote(self, inquiry: Inquiry, db: AsyncSession) -> Quotation:
        if not inquiry.extracted_data:
            await self.analyze(inquiry)
        matches = await RAGService().match_products(
            f"{inquiry.extracted_data.get('product') or ''} {inquiry.extracted_data.get('material') or ''}",
            inquiry.customer.owner_user_id,
            db,
        )
        if not matches:
            raise ValueError("No owned product matched indexed knowledge sources")
        product = matches[0]
        if inquiry.extracted_data.get("quantity") is None:
            raise ValueError("Inquiry quantity is missing; quotation requires human input")
        quantity = max(int(inquiry.extracted_data["quantity"]), product.moq)
        discount = Decimal("0.92") if quantity >= 1000 else Decimal("0.96") if quantity >= 500 else Decimal("1")
        unit_price = (product.price * discount).quantize(Decimal("0.01"))
        quote = Quotation(
            inquiry_id=inquiry.id,
            product_id=product.id,
            quantity=quantity,
            unit_price=unit_price,
            total_price=unit_price * quantity,
            delivery_time=product.lead_time,
        )
        db.add(quote)
        await db.flush()
        inquiry.status = "quoted"
        inquiry.customer.status = "QUOTED"
        inquiry.customer.total_quotations += 1
        db.add(CustomerActivity(
            customer_id=inquiry.customer_id,
            activity_type="QUOTATION",
            content=f"生成报价 QT-{quote.id:04d}，金额 {quote.currency} {quote.total_price}",
            related_id=quote.id,
        ))
        return quote

    async def reply(
        self, inquiry: Inquiry, tone: str, db: AsyncSession | None = None
    ) -> str:
        quote = inquiry.quotations[-1] if inquiry.quotations else None
        quote_data = None if not quote else {
            "unit_price": float(quote.unit_price),
            "total_price": float(quote.total_price),
            "delivery_time": quote.delivery_time,
        }
        context: list[str] = []
        if db:
            query = " ".join(filter(None, [
                inquiry.extracted_data.get("product"),
                inquiry.extracted_data.get("material"),
            ])) or inquiry.original_content
            retrieval = await RAGService().search(
                query, inquiry.customer.owner_user_id, db, limit=4
            )
            context = [
                source.chunk_text
                for match in retrieval.matches for source in match.sources
            ]
        inquiry.ai_reply = await EmailService().generate(
            inquiry.extracted_data, inquiry.customer.contact_name, quote_data, tone, context
        )
        inquiry.status = "reply_draft"
        return inquiry.ai_reply

    def build_graph(self):
        """Build the auditable LangGraph used for one-click end-to-end processing."""
        from langgraph.graph import END, StateGraph

        async def analyze_node(state: WorkflowState) -> dict[str, Any]:
            return {"analysis": await self.analyze(state["inquiry"])}

        async def match_node(state: WorkflowState) -> dict[str, Any]:
            analysis = state["analysis"]
            matches = await RAGService().match_products(
                f"{analysis.get('product') or ''} {analysis.get('material') or ''}",
                state["inquiry"].customer.owner_user_id,
                state["db"],
            )
            return {"matches": matches}

        async def quote_node(state: WorkflowState) -> dict[str, Any]:
            return {"quotation": await self.quote(state["inquiry"], state["db"])}

        async def email_node(state: WorkflowState) -> dict[str, Any]:
            return {"reply": await self.reply(
                state["inquiry"], state.get("tone", "formal"), state["db"]
            )}

        graph = StateGraph(WorkflowState)
        graph.add_node("inquiry_analyzer", analyze_node)
        graph.add_node("product_matching", match_node)
        graph.add_node("quotation_agent", quote_node)
        graph.add_node("email_agent", email_node)
        graph.set_entry_point("inquiry_analyzer")
        graph.add_edge("inquiry_analyzer", "product_matching")
        graph.add_edge("product_matching", "quotation_agent")
        graph.add_edge("quotation_agent", "email_agent")
        graph.add_edge("email_agent", END)
        return graph.compile()

    async def run(self, inquiry: Inquiry, db: AsyncSession, tone: str = "formal") -> WorkflowState:
        return await self.build_graph().ainvoke({"inquiry": inquiry, "db": db, "tone": tone})
