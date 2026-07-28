from app.models import Customer, QuotationHistory
from app.schemas.domain import PricingRecommendation, WinProbabilityResult


class WinProbabilityAgent:
    """Deterministic calibrated estimate; no LLM-generated probabilities."""

    def predict(
        self,
        customer: Customer,
        quoted_price: float,
        product_match: float,
        recommendation: PricingRecommendation,
        history: list[QuotationHistory],
    ) -> WinProbabilityResult:
        factors: dict[str, float | int | str] = {
            "opportunity_score": customer.opportunity_score,
            "customer_level": customer.customer_level,
            "product_match": round(product_match, 2),
        }
        probability = 0.20 + customer.opportunity_score * 0.004
        probability += {"A": 0.10, "B": 0.05, "C": 0}[customer.customer_level]
        probability += product_match * 0.10
        deviation = abs(quoted_price - recommendation.recommended_price) / recommendation.recommended_price
        price_effect = 0.15 if deviation <= 0.03 else 0.08 if deviation <= 0.08 else -0.12 if deviation > 0.15 else 0
        probability += price_effect
        decided = [item for item in history if item.status in {"ACCEPTED", "REJECTED"}]
        accepted = sum(1 for item in decided if item.status == "ACCEPTED")
        acceptance_rate = accepted / len(decided) if decided else 0.5
        probability += (acceptance_rate - 0.5) * 0.12
        probability = max(0.05, min(0.95, probability))
        level = "HIGH" if probability >= 0.75 else "MEDIUM" if probability >= 0.45 else "LOW"
        factors.update({
            "price_deviation": round(deviation, 4),
            "price_effect": price_effect,
            "historical_acceptance_rate": round(acceptance_rate, 2),
        })
        reason_parts = [
            f"客户机会分 {customer.opportunity_score}",
            f"产品匹配度 {product_match:.0%}",
            "报价接近推荐区间" if deviation <= 0.08 else "报价偏离推荐区间",
        ]
        if decided:
            reason_parts.append(f"历史报价接受率 {acceptance_rate:.0%}")
        return WinProbabilityResult(
            win_probability=round(probability, 2),
            level=level,
            reason="；".join(reason_parts),
            factors=factors,
        )
