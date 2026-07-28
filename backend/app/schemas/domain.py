from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class LoginRequest(BaseModel):
    email: str
    password: str


class InquiryCreate(BaseModel):
    customer_id: int
    subject: str
    original_content: str = Field(min_length=10)


class AnalyzeRequest(BaseModel):
    content: str | None = None


class EmailRequest(BaseModel):
    tone: str = Field(default="formal", pattern="^(formal|concise|follow_up)$")


class EmailConnectRequest(BaseModel):
    provider: str = Field(pattern="^(gmail|outlook)$")
    email: str
    access_token: str = Field(min_length=8)
    refresh_token: str | None = None


class EmailSyncRequest(BaseModel):
    account_id: int | None = None


class EmailAccountOut(ORMModel):
    id: int
    provider: str
    email: str
    status: str
    last_sync_at: datetime | None
    last_error: str | None
    created_at: datetime


class EmailSyncResult(BaseModel):
    accounts_synced: int
    messages_fetched: int
    inquiries_created: int
    duplicates_skipped: int
    messages_filtered: int
    ai_analysis_pending: int
    failed_accounts: int


class InquiryAnalysis(BaseModel):
    product: str | None = None
    quantity: int | None = None
    material: str | None = None
    country: str | None = None
    delivery_requirement: str | None = None
    intent: str | None = None
    requirements: list[str]
    confidence: float


class ProductOut(ORMModel):
    id: int
    product_name: str
    product_code: str
    material: str
    specification: str
    price: float
    moq: int
    lead_time: str


class KnowledgeDocumentOut(ORMModel):
    id: int
    filename: str
    content_type: str
    size_bytes: int
    product_code: str | None
    status: str
    embedding_model: str
    chunk_count: int
    created_at: datetime
    updated_at: datetime


class KnowledgeSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=4000)
    limit: int = Field(default=5, ge=1, le=20)


class KnowledgeSource(BaseModel):
    filename: str
    page: str | None
    chunk_text: str


class ProductMatch(BaseModel):
    product_id: int | None
    product_code: str | None
    match_score: float = Field(ge=0, le=1)
    sources: list[KnowledgeSource]


class KnowledgeSearchResult(BaseModel):
    matches: list[ProductMatch]
    query: str


class KnowledgeStats(BaseModel):
    document_count: int
    chunk_count: int
    last_updated_at: datetime | None
    embedding_model: str
    vector_store: str
    vector_store_status: str


class AIStatus(BaseModel):
    mode: Literal["mock", "real"]
    provider: str
    model: str
    embedding_model: str
    configured: bool


class CustomerOut(ORMModel):
    id: int
    company_name: str
    country: str
    contact_name: str
    email: str
    status: str
    customer_level: str
    last_contact_time: datetime | None
    next_follow_up_time: datetime | None
    customer_notes: str | None
    ai_summary: str | None
    total_inquiries: int
    total_quotations: int
    updated_at: datetime
    opportunity_score: int
    opportunity_level: str
    last_ai_analysis_time: datetime | None


class CustomerCreate(BaseModel):
    company_name: str = Field(min_length=2, max_length=255)
    country: str = Field(min_length=2, max_length=100)
    contact_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=255)
    customer_level: Literal["A", "B", "C"] = "C"
    customer_notes: str | None = Field(default=None, max_length=5000)


class CustomerStatusUpdate(BaseModel):
    status: Literal["NEW", "CONTACTED", "QUOTED", "NEGOTIATING", "WON", "LOST"]


class CustomerActivityOut(ORMModel):
    id: int
    activity_type: str
    content: str
    related_id: int | None
    created_at: datetime


class CustomerAIProfile(BaseModel):
    summary: str
    interest: str
    purchase_intent: Literal["low", "medium", "high"]
    conversion_probability: int = Field(ge=0, le=100)
    next_action: str


class FollowUpSuggestion(BaseModel):
    suggestion: str
    email_template: str
    days_since_contact: int
    recommended_date: datetime


class CustomerProfile(BaseModel):
    customer: CustomerOut
    inquiries: list[dict]
    quotations: list[dict]
    emails: list[dict]
    activities: list[CustomerActivityOut]
    ai_profile: CustomerAIProfile | None


class OpportunityResult(BaseModel):
    score: int = Field(ge=0, le=100)
    level: Literal["HIGH", "MEDIUM", "LOW"]
    reason: str
    factors: dict[str, int | float | str]


class FollowUpEmailRequest(BaseModel):
    purpose: Literal[
        "quotation_follow_up",
        "product_recommendation",
        "relationship_maintenance",
    ] = "quotation_follow_up"


class EmailDraft(BaseModel):
    subject: str
    content: str
    purpose: str


class SalesTaskOut(ORMModel):
    id: int
    customer_id: int
    task_type: str
    priority: str
    content: str
    status: str
    due_date: datetime
    created_at: datetime
    customer: CustomerOut | None = None


class SalesTaskStatusUpdate(BaseModel):
    status: Literal["TODO", "DONE", "IGNORED"]


class CopilotRunResult(BaseModel):
    customers_analyzed: int
    tasks_created: int
    tasks_skipped: int
    high_value_customers: int


class PricingRequest(BaseModel):
    customer_id: int
    product_id: int
    quantity: int = Field(ge=1, le=10_000_000)


class PriceRange(BaseModel):
    min: float
    max: float


class PricingRecommendation(BaseModel):
    customer_id: int
    product_id: int
    quantity: int
    base_price: float
    recommended_price: float
    price_range: PriceRange
    confidence: float = Field(ge=0, le=1)
    reason: str
    calculation: dict[str, float | int | str]


class QuoteAnalyzeRequest(PricingRequest):
    current_price: float = Field(gt=0)
    currency: str = Field(default="USD", max_length=10)


class QuoteAnalyzerResult(BaseModel):
    quotation_history_id: int
    current_price: float
    recommended_price: float
    historical_accepted_range: PriceRange | None
    deviation_percent: float
    risk_level: Literal["HIGH", "MEDIUM", "LOW"]
    analysis: str
    comparable_quotes: int


class WinProbabilityRequest(PricingRequest):
    quoted_price: float = Field(gt=0)
    product_match: float = Field(default=0.8, ge=0, le=1)


class WinProbabilityResult(BaseModel):
    win_probability: float = Field(ge=0, le=1)
    level: Literal["HIGH", "MEDIUM", "LOW"]
    reason: str
    factors: dict[str, float | int | str]


class QuotationHistoryCreate(BaseModel):
    quotation_id: int | None = None
    customer_id: int
    product_id: int
    quantity: int = Field(ge=1, le=10_000_000)
    unit_price: float = Field(gt=0)
    currency: str = Field(default="USD", max_length=10)
    status: Literal["DRAFT", "SENT", "ACCEPTED", "REJECTED", "EXPIRED"] = "DRAFT"


class QuotationHistoryOut(ORMModel):
    id: int
    customer_id: int
    product_id: int
    quantity: int
    unit_price: float
    currency: str
    status: str
    created_at: datetime


class RevenueDashboard(BaseModel):
    today_quotes: int
    quoted_amount: float
    expected_revenue: float
    high_risk_quotes: int
    recent_analyses: list[dict]


class QuoteIntelligenceResult(BaseModel):
    pricing: PricingRecommendation
    quote_analysis: QuoteAnalyzerResult
    win_prediction: WinProbabilityResult


class AuditLogOut(ORMModel):
    id: int
    user_id: int
    action: str
    resource_type: str
    resource_id: str | None
    before_data: dict | None
    after_data: dict | None
    ip_address: str | None
    created_at: datetime


class QuotationVersionCreate(BaseModel):
    unit_price: float = Field(gt=0)
    quantity: int = Field(ge=1)
    currency: str = Field(default="USD", max_length=10)
    payment_term: str = Field(min_length=2, max_length=255)
    delivery_time: str = Field(min_length=2, max_length=120)
    change_reason: str = Field(min_length=3, max_length=2000)


class QuotationVersionOut(ORMModel):
    id: int
    quotation_history_id: int
    version_number: int
    unit_price: float
    quantity: int
    currency: str
    payment_term: str
    delivery_time: str
    change_reason: str
    created_by: int
    created_at: datetime


class QuotationVersionDiff(BaseModel):
    version: QuotationVersionOut
    differences: dict[str, dict[str, str | int | float | None]]


class SystemSettingsUpdate(BaseModel):
    company_name: str | None = Field(default=None, max_length=255)
    logo_url: str | None = Field(default=None, max_length=1000)
    default_currency: str | None = Field(default=None, max_length=10)
    default_payment_term: str | None = Field(default=None, max_length=255)
    default_delivery_time: str | None = Field(default=None, max_length=120)
    quote_validity_days: int | None = Field(default=None, ge=1, le=365)
    default_email_signature: str | None = Field(default=None, max_length=5000)
    minimum_margin_rate: float | None = Field(default=None, ge=0, le=0.9)
    ai_mode: Literal["mock", "real"] | None = None
    ai_model: str | None = Field(default=None, max_length=120)
    ai_api_key: str | None = Field(default=None, max_length=1000)
    onboarding_step: int | None = Field(default=None, ge=0, le=6)
    onboarding_skipped: bool | None = None
    onboarding_completed: bool | None = None


class SystemSettingsOut(BaseModel):
    values: dict[str, str | int | float | bool | None]
    sensitive_configured: dict[str, bool]


class ImportRowError(BaseModel):
    row: int
    reason: str


class ImportResult(BaseModel):
    success_count: int
    failed_count: int
    errors: list[ImportRowError]


class DemoResetResult(BaseModel):
    reset: bool
    customers: int
    products: int
    inquiries: int
    quotations: int
    tasks: int


class InquiryOut(ORMModel):
    id: int
    customer_id: int
    subject: str
    original_content: str
    extracted_data: dict
    status: str
    ai_reply: str | None
    created_at: datetime
    customer: CustomerOut


class QuotationOut(ORMModel):
    id: int
    inquiry_id: int
    product_id: int
    quantity: int
    unit_price: float
    delivery_time: str
    currency: str
    total_price: float
    status: str
