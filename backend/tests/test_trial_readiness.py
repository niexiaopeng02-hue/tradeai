from datetime import datetime, timezone
from io import BytesIO

import httpx
import pytest
import pytest_asyncio
from pydantic import ValidationError
from docx import Document
from jose import jwt
from openpyxl import Workbook
from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings
from app.database import get_db
from app.main import app
from app.models import (
    Customer, Inquiry, KnowledgeChunk, KnowledgeDocument, Product, Quotation, User,
)
from app.schemas.domain import InquiryAnalysis
from app.database.session import Base
from app.services.knowledge_service import (
    EmbeddingService, KnowledgeService, parse_document, split_sections,
)
from app.services.llm_service import AIServiceError, LLMService
from app.core.time import to_utc_naive, utc_now_naive


def minimal_pdf(text_value: str) -> bytes:
    stream = f"BT /F1 12 Tf 72 720 Td ({text_value}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    result = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(result))
        result.extend(f"{index} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(result)
    result.extend(f"xref\n0 {len(objects)+1}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        result.extend(f"{offset:010d} 00000 n \n".encode())
    result.extend(
        f"trailer << /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    )
    return bytes(result)


def docx_bytes() -> bytes:
    document = Document()
    document.add_paragraph("AB-001 Aluminum 6061 bracket, black anodized.")
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


def xlsx_bytes() -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Products"
    sheet.append(["product_code", "material", "specification"])
    sheet.append(["AB-001", "Aluminum 6061", "Black anodized bracket"])
    stream = BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def test_pdf_docx_xlsx_parsing_and_chunking():
    assert "Aluminum bracket" in parse_document(minimal_pdf("Aluminum bracket AB-001"), ".pdf")[0].text
    assert "AB-001" in parse_document(docx_bytes(), ".docx")[0].text
    assert parse_document(xlsx_bytes(), ".xlsx")[0].location == "Products"
    chunks = split_sections(parse_document(docx_bytes(), ".docx"), chunk_size=40, overlap=8)
    assert len(chunks) >= 1
    assert all(chunk.text for chunk in chunks)


def test_database_timestamps_are_normalized_to_naive_utc():
    aware = datetime.now(timezone.utc)
    assert utc_now_naive().tzinfo is None
    assert to_utc_naive(aware).tzinfo is None
    assert to_utc_naive(aware) == aware.replace(tzinfo=None)


@pytest.mark.asyncio
async def test_mock_embedding_is_stable_and_does_not_invent_fields():
    first = await EmbeddingService().embed(["AB-001 aluminum bracket"])
    second = await EmbeddingService().embed(["AB-001 aluminum bracket"])
    assert first == second
    result = await LLMService().analyze("Hello, please send more information.")
    assert result.quantity is None
    assert result.material is None
    assert result.delivery_requirement is None
    assert result.country is None


@pytest.mark.asyncio
async def test_real_embedding_requests_configured_dimensions(monkeypatch):
    captured = {}

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"data": [{"embedding": [0.0] * 1536}]}

    class Client:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, _url, **kwargs):
            captured.update(kwargs["json"])
            return Response()

    settings = get_settings()
    previous = (
        settings.ai_mode, settings.openai_api_key, settings.embedding_model,
        settings.embedding_dimensions,
    )
    settings.ai_mode = "real"
    settings.openai_api_key = "test-key"
    settings.embedding_model = "gemini-embedding-001"
    settings.embedding_dimensions = 1536
    monkeypatch.setattr("app.services.knowledge_service.httpx.AsyncClient", Client)
    try:
        vectors = await EmbeddingService().embed(["AB-001"])
        assert len(vectors[0]) == 1536
        assert captured["dimensions"] == 1536
        assert captured["model"] == "gemini-embedding-001"
    finally:
        (
            settings.ai_mode, settings.openai_api_key, settings.embedding_model,
            settings.embedding_dimensions,
        ) = previous


@pytest.mark.asyncio
async def test_real_mode_missing_config_returns_explicit_error():
    settings = get_settings()
    previous_mode, previous_key = settings.ai_mode, settings.openai_api_key
    settings.ai_mode, settings.openai_api_key = "real", ""
    try:
        with pytest.raises(AIServiceError, match="OPENAI_API_KEY"):
            await LLMService().analyze("Please quote 100 pcs.")
    finally:
        settings.ai_mode, settings.openai_api_key = previous_mode, previous_key


def test_inquiry_output_is_pydantic_validated():
    with pytest.raises(ValidationError):
        InquiryAnalysis.model_validate({
            "product": "Bracket",
            "quantity": "not-a-number",
            "requirements": [],
            "confidence": 0.8,
        })


@pytest.mark.asyncio
async def test_real_mode_invalid_provider_output_is_not_silently_accepted(monkeypatch):
    class InvalidStructured:
        async def ainvoke(self, _prompt):
            raise ValueError("provider returned malformed JSON")

    class InvalidModel:
        def with_structured_output(self, _schema):
            return InvalidStructured()

    settings = get_settings()
    previous_mode, previous_key = settings.ai_mode, settings.openai_api_key
    settings.ai_mode, settings.openai_api_key = "real", "test-key"
    monkeypatch.setattr(LLMService, "_real_llm", lambda *_args, **_kwargs: InvalidModel())
    try:
        with pytest.raises(AIServiceError, match="AI inquiry analysis failed"):
            await LLMService().analyze("Please quote 100 pcs.")
    finally:
        settings.ai_mode, settings.openai_api_key = previous_mode, previous_key


@pytest_asyncio.fixture
async def trial_db(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path/'trial.db'}")
    @event.listens_for(engine.sync_engine, "connect")
    def enable_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        yield session
    await engine.dispose()


@pytest.mark.asyncio
async def test_ingest_search_sources_and_delete_chunks(trial_db, monkeypatch, tmp_path):
    settings = get_settings()
    previous_store = settings.vector_store
    settings.vector_store = "chroma"
    async def no_chroma(*_args, **_kwargs):
        return None
    monkeypatch.setattr(KnowledgeService, "_chroma_upsert", no_chroma)
    monkeypatch.setattr(KnowledgeService, "_chroma_delete", no_chroma)
    user = User(email="rag@example.com", name="RAG", password_hash="x")
    trial_db.add(user)
    await trial_db.flush()
    product = Product(
        owner_user_id=user.id, product_name="Aluminum Bracket", product_code="AB-001",
        material="Aluminum 6061", specification="Black anodized", price=5.2,
        moq=100, lead_time="20 days",
    )
    trial_db.add(product)
    await trial_db.flush()
    service = KnowledgeService()
    document = await service.ingest(
        trial_db, user.id, "catalog.docx",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        docx_bytes(), "AB-001", str(tmp_path/"catalog.docx"),
    )
    await trial_db.commit()
    assert document.chunk_count > 0
    result = await service.search(trial_db, user.id, "aluminum bracket", 5)
    assert result.matches[0].product_code == "AB-001"
    assert result.matches[0].sources[0].filename == "catalog.docx"
    await service.delete_document(trial_db, document)
    await trial_db.commit()
    assert await trial_db.scalar(select(func.count(KnowledgeChunk.id))) == 0
    settings.vector_store = previous_store


@pytest.mark.asyncio
async def test_jwt_and_cross_user_isolation(trial_db):
    owner = User(email="a@example.com", name="A", password_hash="a")
    outsider = User(email="b@example.com", name="B", password_hash="b")
    trial_db.add_all([owner, outsider])
    await trial_db.flush()
    customer_a = Customer(
        owner_user_id=owner.id, company_name="A Co", country="DE",
        contact_name="Alice", email="alice@example.com",
    )
    customer_b = Customer(
        owner_user_id=outsider.id, company_name="B Co", country="US",
        contact_name="Bob", email="bob@example.com",
    )
    product_b = Product(
        owner_user_id=outsider.id, product_name="Secret", product_code="B-001",
        material="Steel", specification="Private", price=9, moq=1, lead_time="1 day",
    )
    trial_db.add_all([customer_a, customer_b, product_b])
    await trial_db.flush()
    inquiry_b = Inquiry(
        customer_id=customer_b.id, subject="Private RFQ",
        original_content="Please quote 100 pcs private product.",
    )
    trial_db.add(inquiry_b)
    await trial_db.flush()
    quote_b = Quotation(
        inquiry_id=inquiry_b.id, product_id=product_b.id, quantity=100,
        unit_price=9, total_price=900, delivery_time="1 day",
    )
    trial_db.add(quote_b)
    document_b = KnowledgeDocument(
        owner_user_id=outsider.id, filename="private.pdf", content_type="application/pdf",
        size_bytes=100, product_code="B-001", status="ready",
        embedding_model="local-deterministic-v1", chunk_count=1,
        storage_path="/private/private.pdf",
    )
    trial_db.add(document_b)
    await trial_db.flush()
    trial_db.add(KnowledgeChunk(
        document_id=document_b.id, owner_user_id=outsider.id, product_id=product_b.id,
        filename="private.pdf", product_code="B-001", page_or_sheet="1",
        chunk_index=0, text="Confidential product information", embedding=[1.0],
        embedding_model="local-deterministic-v1",
    ))
    await trial_db.commit()

    async def override_db():
        yield trial_db
    app.dependency_overrides[get_db] = override_db
    token = jwt.encode({"sub": owner.email}, get_settings().secret_key, algorithm="HS256")
    headers = {"Authorization": f"Bearer {token}"}
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            protected = [
                "/api/inquiries", "/api/products", "/api/dashboard",
                "/api/knowledge/documents", "/api/quotations", "/api/revenue/dashboard",
                "/api/customers", "/api/sales/tasks", "/api/email/status",
                "/api/settings", "/api/audit-logs",
            ]
            for path in protected:
                assert (await client.get(path)).status_code == 401, path
            assert (await client.get(f"/api/customers/{customer_b.id}/profile", headers=headers)).status_code == 404
            assert (await client.get(f"/api/inquiries/{inquiry_b.id}", headers=headers)).status_code == 404
            assert (await client.get(f"/api/quotations/{quote_b.id}/excel", headers=headers)).status_code == 404
            assert (await client.delete(f"/api/products/{product_b.id}", headers=headers)).status_code == 404
            assert (await client.get("/api/products", headers=headers)).json() == []
            assert (await client.get("/api/quotations", headers=headers)).json() == []
            assert (await client.get("/api/knowledge/documents", headers=headers)).json() == []
            knowledge = await client.post(
                "/api/knowledge/search", headers=headers, json={"query": "confidential"}
            )
            assert knowledge.json()["matches"] == []
            dashboard = (await client.get("/api/dashboard", headers=headers)).json()
            assert dashboard["customers"] == 1
            status_payload = (await client.get("/api/ai/status", headers=headers)).json()
            assert "api_key" not in str(status_payload).lower()
    finally:
        app.dependency_overrides.clear()
