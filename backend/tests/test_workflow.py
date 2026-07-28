import pytest
from app.services.llm_service import LLMService


@pytest.mark.asyncio
async def test_inquiry_analyzer_returns_structured_data():
    result = await LLMService().analyze("Please quote 500 pcs Aluminum 6061 brackets for Germany.")
    assert result.product == "Aluminum Bracket"
    assert result.quantity == 500
    assert result.intent == "quotation"
    assert result.confidence >= 0.9
