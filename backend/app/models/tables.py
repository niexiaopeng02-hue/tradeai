from datetime import datetime
from decimal import Decimal
from sqlalchemy import JSON, CheckConstraint, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database.session import Base


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="ADMIN", index=True)
    email_accounts: Mapped[list["EmailAccount"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    customers: Mapped[list["Customer"]] = relationship(back_populates="owner")


class Customer(Base):
    __tablename__ = "customers"
    __table_args__ = (
        CheckConstraint("status IN ('NEW','CONTACTED','QUOTED','NEGOTIATING','WON','LOST')", name="ck_customer_status"),
        CheckConstraint("customer_level IN ('A','B','C')", name="ck_customer_level"),
        CheckConstraint("opportunity_score >= 0 AND opportunity_score <= 100", name="ck_customer_opportunity_score"),
        CheckConstraint("opportunity_level IN ('HIGH','MEDIUM','LOW')", name="ck_customer_opportunity_level"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    company_name: Mapped[str] = mapped_column(String(255), index=True)
    country: Mapped[str] = mapped_column(String(100))
    contact_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(255), index=True)
    phone: Mapped[str | None] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(20), default="NEW", index=True)
    customer_level: Mapped[str] = mapped_column(String(1), default="C", index=True)
    last_contact_time: Mapped[datetime | None] = mapped_column(DateTime)
    next_follow_up_time: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    customer_notes: Mapped[str | None] = mapped_column(Text)
    ai_summary: Mapped[str | None] = mapped_column(Text)
    total_inquiries: Mapped[int] = mapped_column(Integer, default=0)
    total_quotations: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
    opportunity_score: Mapped[int] = mapped_column(Integer, default=0, index=True)
    opportunity_level: Mapped[str] = mapped_column(String(10), default="LOW", index=True)
    last_ai_analysis_time: Mapped[datetime | None] = mapped_column(DateTime)
    owner: Mapped[User] = relationship(back_populates="customers")
    inquiries: Mapped[list["Inquiry"]] = relationship(back_populates="customer")
    activities: Mapped[list["CustomerActivity"]] = relationship(back_populates="customer", cascade="all, delete-orphan")
    sales_tasks: Mapped[list["SalesTask"]] = relationship(back_populates="customer", cascade="all, delete-orphan")


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (UniqueConstraint("owner_user_id", "product_code", name="uq_product_owner_code"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    product_name: Mapped[str] = mapped_column(String(255), index=True)
    product_code: Mapped[str] = mapped_column(String(80), index=True)
    material: Mapped[str] = mapped_column(String(120))
    specification: Mapped[str] = mapped_column(Text)
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    minimum_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    moq: Mapped[int] = mapped_column(Integer)
    lead_time: Mapped[str] = mapped_column(String(80))
    pricing_rules: Mapped[list["PricingRule"]] = relationship(back_populates="product", cascade="all, delete-orphan")


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(160))
    size_bytes: Mapped[int] = mapped_column(Integer)
    product_code: Mapped[str | None] = mapped_column(String(80), index=True)
    status: Mapped[str] = mapped_column(String(30), default="processing", index=True)
    embedding_model: Mapped[str] = mapped_column(String(160))
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    storage_path: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
    chunks: Mapped[list["KnowledgeChunk"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"
    __table_args__ = (
        UniqueConstraint("document_id", "chunk_index", name="uq_knowledge_chunk_index"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_documents.id", ondelete="CASCADE"), index=True
    )
    owner_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[int | None] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"), index=True
    )
    filename: Mapped[str] = mapped_column(String(255))
    product_code: Mapped[str | None] = mapped_column(String(80), index=True)
    page_or_sheet: Mapped[str | None] = mapped_column(String(120))
    chunk_index: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(JSON)
    embedding_model: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    document: Mapped[KnowledgeDocument] = relationship(back_populates="chunks")
    product: Mapped[Product | None] = relationship()


class Inquiry(Base):
    __tablename__ = "inquiries"
    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    subject: Mapped[str] = mapped_column(String(255))
    original_content: Mapped[str] = mapped_column(Text)
    extracted_data: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(40), default="pending", index=True)
    ai_reply: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(40), default="manual")
    external_message_id: Mapped[str | None] = mapped_column(String(255), unique=True, index=True)
    email_account_id: Mapped[int | None] = mapped_column(ForeignKey("email_accounts.id", ondelete="SET NULL"))
    attachments: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    customer: Mapped[Customer] = relationship(back_populates="inquiries")
    quotations: Mapped[list["Quotation"]] = relationship(back_populates="inquiry", cascade="all, delete-orphan")


class Quotation(Base):
    __tablename__ = "quotations"
    id: Mapped[int] = mapped_column(primary_key=True)
    inquiry_id: Mapped[int] = mapped_column(ForeignKey("inquiries.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    delivery_time: Mapped[str] = mapped_column(String(80))
    currency: Mapped[str] = mapped_column(String(10), default="USD")
    total_price: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    status: Mapped[str] = mapped_column(String(40), default="draft")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    inquiry: Mapped[Inquiry] = relationship(back_populates="quotations")
    product: Mapped[Product] = relationship()


class EmailAccount(Base):
    __tablename__ = "email_accounts"
    __table_args__ = (UniqueConstraint("user_id", "provider", "email", name="uq_email_account_identity"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(20), index=True)
    email: Mapped[str] = mapped_column(String(255), index=True)
    access_token: Mapped[str] = mapped_column(Text)
    refresh_token: Mapped[str | None] = mapped_column(Text)
    sync_cursor: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(30), default="connected", index=True)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    user: Mapped[User] = relationship(back_populates="email_accounts")


class CustomerActivity(Base):
    __tablename__ = "customer_activities"
    __table_args__ = (
        CheckConstraint(
            "activity_type IN ('EMAIL','INQUIRY','QUOTATION','FOLLOW_UP','NOTE')",
            name="ck_customer_activity_type",
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"), index=True)
    activity_type: Mapped[str] = mapped_column(String(20), index=True)
    content: Mapped[str] = mapped_column(Text)
    related_id: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)
    customer: Mapped[Customer] = relationship(back_populates="activities")


class SalesTask(Base):
    __tablename__ = "sales_tasks"
    __table_args__ = (
        CheckConstraint(
            "task_type IN ('REPLY_INQUIRY','FOLLOW_UP_QUOTATION','CUSTOMER_REACTIVATE','SEND_UPDATE')",
            name="ck_sales_task_type",
        ),
        CheckConstraint("priority IN ('HIGH','MEDIUM','LOW')", name="ck_sales_task_priority"),
        CheckConstraint("status IN ('TODO','DONE','IGNORED')", name="ck_sales_task_status"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"), index=True)
    task_type: Mapped[str] = mapped_column(String(30), index=True)
    priority: Mapped[str] = mapped_column(String(10), index=True)
    content: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="TODO", index=True)
    due_date: Mapped[datetime] = mapped_column(DateTime, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)
    customer: Mapped[Customer] = relationship(back_populates="sales_tasks")


class QuotationHistory(Base):
    __tablename__ = "quotation_history"
    __table_args__ = (
        CheckConstraint(
            "status IN ('DRAFT','SENT','ACCEPTED','REJECTED','EXPIRED')",
            name="ck_quotation_history_status",
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 4))
    currency: Mapped[str] = mapped_column(String(10), default="USD")
    status: Mapped[str] = mapped_column(String(15), default="DRAFT", index=True)
    payment_term: Mapped[str] = mapped_column(String(255), default="30% deposit, 70% before shipment")
    delivery_time: Mapped[str] = mapped_column(String(120), default="20–25 days")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)
    customer: Mapped[Customer] = relationship()
    product: Mapped[Product] = relationship()
    analyses: Mapped[list["QuoteAnalysis"]] = relationship(back_populates="quotation", cascade="all, delete-orphan")
    versions: Mapped[list["QuotationVersion"]] = relationship(back_populates="quotation", cascade="all, delete-orphan")


class PricingRule(Base):
    __tablename__ = "pricing_rules"
    __table_args__ = (
        CheckConstraint("min_quantity >= 1", name="ck_pricing_rule_min_quantity"),
        CheckConstraint("max_quantity >= min_quantity", name="ck_pricing_rule_quantity_range"),
        CheckConstraint("discount_rate >= 0 AND discount_rate < 1", name="ck_pricing_rule_discount"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    min_quantity: Mapped[int] = mapped_column(Integer)
    max_quantity: Mapped[int] = mapped_column(Integer)
    discount_rate: Mapped[Decimal] = mapped_column(Numeric(6, 4), default=Decimal("0"))
    country_factor: Mapped[Decimal] = mapped_column(Numeric(6, 4), default=Decimal("1"))
    customer_level_factor: Mapped[Decimal] = mapped_column(Numeric(6, 4), default=Decimal("1"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    product: Mapped[Product] = relationship(back_populates="pricing_rules")


class QuoteAnalysis(Base):
    __tablename__ = "quote_analysis"
    id: Mapped[int] = mapped_column(primary_key=True)
    quotation_id: Mapped[int] = mapped_column(ForeignKey("quotation_history.id", ondelete="CASCADE"), index=True)
    recommended_price: Mapped[Decimal] = mapped_column(Numeric(12, 4))
    win_probability: Mapped[Decimal] = mapped_column(Numeric(6, 4))
    analysis_result: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)
    quotation: Mapped[QuotationHistory] = relationship(back_populates="analyses")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    action: Mapped[str] = mapped_column(String(80), index=True)
    resource_type: Mapped[str] = mapped_column(String(80), index=True)
    resource_id: Mapped[str | None] = mapped_column(String(80), index=True)
    before_data: Mapped[dict | None] = mapped_column(JSON)
    after_data: Mapped[dict | None] = mapped_column(JSON)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)


class QuotationVersion(Base):
    __tablename__ = "quotation_versions"
    __table_args__ = (
        UniqueConstraint("quotation_history_id", "version_number", name="uq_quotation_version_number"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    quotation_history_id: Mapped[int] = mapped_column(
        ForeignKey("quotation_history.id", ondelete="CASCADE"), index=True
    )
    version_number: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 4))
    quantity: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(10))
    payment_term: Mapped[str] = mapped_column(String(255))
    delivery_time: Mapped[str] = mapped_column(String(120))
    change_reason: Mapped[str] = mapped_column(Text)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)
    quotation: Mapped[QuotationHistory] = relationship(back_populates="versions")


class SystemSetting(Base):
    __tablename__ = "system_settings"
    __table_args__ = (
        UniqueConstraint("user_id", "setting_key", name="uq_system_setting_user_key"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    setting_key: Mapped[str] = mapped_column(String(120), index=True)
    setting_value: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
