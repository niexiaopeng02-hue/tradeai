from statistics import mean
from app.models import QuotationHistory
from app.schemas.domain import PriceRange, PricingRecommendation, QuoteAnalyzerResult


class QuoteAnalyzerAgent:
    def analyze(
        self,
        quotation_id: int,
        current_price: float,
        recommendation: PricingRecommendation,
        history: list[QuotationHistory],
    ) -> QuoteAnalyzerResult:
        accepted = [float(item.unit_price) for item in history if item.status == "ACCEPTED"]
        comparable = len(history)
        historical_range = PriceRange(min=min(accepted), max=max(accepted)) if accepted else None
        deviation = ((current_price - recommendation.recommended_price) / recommendation.recommended_price) * 100
        if current_price > recommendation.price_range.max:
            risk = "HIGH" if deviation > 8 else "MEDIUM"
            message = f"当前报价比推荐价高 {abs(deviation):.1f}%，可能降低成交概率"
        elif current_price < recommendation.price_range.min:
            risk = "HIGH" if deviation < -8 else "MEDIUM"
            message = f"当前报价比推荐价低 {abs(deviation):.1f}%，需检查利润空间"
        else:
            risk = "LOW"
            message = "当前报价位于建议区间，价格风险较低"
        if accepted:
            message += f"；历史成交范围 USD {min(accepted):.2f}–{max(accepted):.2f}"
        rejected = [float(item.unit_price) for item in history if item.status == "REJECTED"]
        if rejected:
            message += f"；历史失败报价均价 USD {mean(rejected):.2f}"
        return QuoteAnalyzerResult(
            quotation_history_id=quotation_id,
            current_price=round(current_price, 2),
            recommended_price=recommendation.recommended_price,
            historical_accepted_range=historical_range,
            deviation_percent=round(deviation, 2),
            risk_level=risk,
            analysis=message,
            comparable_quotes=comparable,
        )
