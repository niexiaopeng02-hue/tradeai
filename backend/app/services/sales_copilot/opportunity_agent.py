from app.models import Customer, Inquiry
from app.schemas.domain import OpportunityResult
from app.services.sales_copilot.scoring import score_opportunity
from app.core.time import utc_now_naive


class OpportunityAgent:
    """Auditable hybrid agent: deterministic features and a bounded 0-100 score."""

    async def analyze(self, customer: Customer, inquiries: list[Inquiry]) -> OpportunityResult:
        result = score_opportunity(customer, inquiries)
        customer.opportunity_score = result.score
        customer.opportunity_level = result.level
        customer.last_ai_analysis_time = utc_now_naive()
        return OpportunityResult(
            score=result.score,
            level=result.level,
            reason=result.reason,
            factors=result.factors,
        )
