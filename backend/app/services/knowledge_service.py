import hashlib
import math
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

import httpx
from docx import Document
from openpyxl import load_workbook
from pypdf import PdfReader
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import KnowledgeChunk, KnowledgeDocument, Product
from app.schemas.domain import (
    KnowledgeSearchResult, KnowledgeSource, KnowledgeStats, ProductMatch,
)


class KnowledgeError(RuntimeError):
    pass


@dataclass
class ParsedSection:
    location: str | None
    text: str


def clean_text(value: str) -> str:
    value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", value)
    value = re.sub(r"[ \t]+", " ", value)
    return re.sub(r"\n{3,}", "\n\n", value).strip()


def parse_document(data: bytes, suffix: str) -> list[ParsedSection]:
    try:
        if suffix == ".pdf":
            reader = PdfReader(BytesIO(data))
            return [
                ParsedSection(str(index), clean_text(page.extract_text() or ""))
                for index, page in enumerate(reader.pages, start=1)
                if clean_text(page.extract_text() or "")
            ]
        if suffix == ".docx":
            document = Document(BytesIO(data))
            paragraphs = [clean_text(item.text) for item in document.paragraphs]
            text_value = "\n\n".join(item for item in paragraphs if item)
            return [ParsedSection("document", text_value)] if text_value else []
        if suffix == ".xlsx":
            workbook = load_workbook(BytesIO(data), read_only=True, data_only=True)
            sections = []
            for sheet in workbook.worksheets:
                rows = [
                    " | ".join(str(cell).strip() for cell in row if cell not in (None, ""))
                    for row in sheet.iter_rows(values_only=True)
                ]
                value = clean_text("\n".join(row for row in rows if row))
                if value:
                    sections.append(ParsedSection(sheet.title, value))
            return sections
    except Exception as exc:
        raise KnowledgeError(f"Unable to parse {suffix} document: {exc}") from exc
    raise KnowledgeError("Unsupported document format")


def split_sections(
    sections: list[ParsedSection], chunk_size: int = 900, overlap: int = 140
) -> list[ParsedSection]:
    chunks: list[ParsedSection] = []
    for section in sections:
        paragraphs = [item.strip() for item in section.text.splitlines() if item.strip()]
        buffer = ""
        for paragraph in paragraphs:
            candidate = f"{buffer}\n{paragraph}".strip()
            if buffer and len(candidate) > chunk_size:
                chunks.append(ParsedSection(section.location, buffer))
                buffer = f"{buffer[-overlap:]}\n{paragraph}".strip()
                while len(buffer) > chunk_size:
                    chunks.append(ParsedSection(section.location, buffer[:chunk_size]))
                    buffer = buffer[chunk_size - overlap:]
            else:
                buffer = candidate
        if buffer:
            chunks.append(ParsedSection(section.location, buffer))
    return chunks


class EmbeddingService:
    def __init__(self):
        self.settings = get_settings()

    @property
    def model_name(self) -> str:
        if self.settings.ai_mode == "mock":
            return "local-deterministic-v1"
        return self.settings.embedding_model

    async def embed(self, values: list[str]) -> list[list[float]]:
        if self.settings.ai_mode == "mock":
            return [self._deterministic(value) for value in values]
        if not self.settings.openai_api_key:
            raise KnowledgeError("Real AI mode requires OPENAI_API_KEY for embeddings")
        url = f"{self.settings.openai_base_url.rstrip('/')}/embeddings"
        try:
            async with httpx.AsyncClient(timeout=self.settings.llm_timeout_seconds) as client:
                response = await client.post(
                    url,
                    headers={"Authorization": f"Bearer {self.settings.openai_api_key}"},
                    json={
                        "model": self.settings.embedding_model,
                        "input": values,
                        "dimensions": self.settings.embedding_dimensions,
                    },
                )
                response.raise_for_status()
                payload = response.json()
            # Gemini's OpenAI-compatible endpoint currently omits ``index``.
            # Preserve provider order in that case; OpenAI responses still sort by index.
            vectors = [
                item["embedding"]
                for item in sorted(payload["data"], key=lambda item: item.get("index", 0))
            ]
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
            raise KnowledgeError(f"Embedding request failed: {exc}") from exc
        if len(vectors) != len(values):
            raise KnowledgeError("Embedding provider returned an unexpected vector count")
        return [self._normalize_dimensions(vector) for vector in vectors]

    def _deterministic(self, value: str) -> list[float]:
        dimensions = self.settings.embedding_dimensions
        vector = [0.0] * dimensions
        tokens = re.findall(r"[\w.-]+", value.lower())
        for token in tokens:
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % dimensions
            sign = 1.0 if digest[4] % 2 else -1.0
            vector[index] += sign * (1 + digest[5] / 255)
        magnitude = math.sqrt(sum(item * item for item in vector)) or 1.0
        return [item / magnitude for item in vector]

    def _normalize_dimensions(self, vector: list[float]) -> list[float]:
        expected = self.settings.embedding_dimensions
        if len(vector) != expected:
            raise KnowledgeError(
                f"Embedding dimensions mismatch: expected {expected}, received {len(vector)}"
            )
        return [float(item) for item in vector]


def cosine_similarity(left: list[float], right: list[float]) -> float:
    numerator = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    return numerator / (left_norm * right_norm) if left_norm and right_norm else 0.0


class KnowledgeService:
    async def ingest(
        self,
        db: AsyncSession,
        user_id: int,
        filename: str,
        content_type: str,
        data: bytes,
        product_code: str | None,
        storage_path: str,
    ) -> KnowledgeDocument:
        sections = parse_document(data, Path(filename).suffix.lower())
        pieces = split_sections(sections)
        if not pieces:
            raise KnowledgeError("The document contains no extractable text")
        product = None
        if product_code:
            product = await db.scalar(select(Product).where(
                Product.owner_user_id == user_id, Product.product_code == product_code
            ))
            if not product:
                raise KnowledgeError("Product code does not belong to the current user")
        embeddings = await EmbeddingService().embed([item.text for item in pieces])
        document = KnowledgeDocument(
            owner_user_id=user_id,
            filename=filename,
            content_type=content_type,
            size_bytes=len(data),
            product_code=product_code,
            status="ready",
            embedding_model=EmbeddingService().model_name,
            chunk_count=len(pieces),
            storage_path=storage_path,
            updated_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )
        db.add(document)
        await db.flush()
        rows = []
        for index, (piece, embedding) in enumerate(zip(pieces, embeddings)):
            rows.append(KnowledgeChunk(
                document_id=document.id,
                owner_user_id=user_id,
                product_id=product.id if product else None,
                filename=filename,
                product_code=product_code,
                page_or_sheet=piece.location,
                chunk_index=index,
                text=piece.text,
                embedding=embedding,
                embedding_model=document.embedding_model,
            ))
        db.add_all(rows)
        await db.flush()
        if db.bind and db.bind.dialect.name == "postgresql":
            for row in rows:
                vector_literal = "[" + ",".join(f"{value:.10g}" for value in row.embedding) + "]"
                await db.execute(
                    text("UPDATE knowledge_chunks SET embedding_vector = CAST(:vector AS vector) WHERE id = :id"),
                    {"vector": vector_literal, "id": row.id},
                )
        await self._chroma_upsert(rows)
        return document

    async def search(
        self, db: AsyncSession, user_id: int, query: str, limit: int
    ) -> KnowledgeSearchResult:
        query_vector = (await EmbeddingService().embed([query]))[0]
        if get_settings().vector_store == "pgvector" and db.bind and db.bind.dialect.name == "postgresql":
            vector_literal = "[" + ",".join(f"{value:.10g}" for value in query_vector) + "]"
            rows = list((await db.scalars(
                select(KnowledgeChunk)
                .where(KnowledgeChunk.owner_user_id == user_id)
                .order_by(text("embedding_vector <=> CAST(:query_vector AS vector)"))
                .params(query_vector=vector_literal)
                .limit(limit)
            )).all())
            scored = [(row, cosine_similarity(query_vector, row.embedding)) for row in rows]
        else:
            rows = list((await db.scalars(
                select(KnowledgeChunk).where(KnowledgeChunk.owner_user_id == user_id)
            )).all())
            scored = sorted(
                ((row, cosine_similarity(query_vector, row.embedding)) for row in rows),
                key=lambda item: item[1],
                reverse=True,
            )[:limit]
        grouped: dict[tuple[int | None, str | None], list[tuple[KnowledgeChunk, float]]] = {}
        for row, score in scored:
            grouped.setdefault((row.product_id, row.product_code), []).append((row, score))
        matches = [
            ProductMatch(
                product_id=key[0],
                product_code=key[1],
                match_score=round(max(score for _, score in items), 4),
                sources=[
                    KnowledgeSource(
                        filename=row.filename,
                        page=row.page_or_sheet,
                        chunk_text=row.text,
                    )
                    for row, _ in items
                ],
            )
            for key, items in grouped.items()
        ]
        matches.sort(key=lambda item: item.match_score, reverse=True)
        return KnowledgeSearchResult(matches=matches, query=query)

    async def delete_document(
        self, db: AsyncSession, document: KnowledgeDocument
    ) -> None:
        chunk_ids = list((await db.scalars(
            select(KnowledgeChunk.id).where(KnowledgeChunk.document_id == document.id)
        )).all())
        await self._chroma_delete(chunk_ids)
        await db.delete(document)

    async def stats(self, db: AsyncSession, user_id: int) -> KnowledgeStats:
        document_count = await db.scalar(select(func.count(KnowledgeDocument.id)).where(
            KnowledgeDocument.owner_user_id == user_id
        )) or 0
        chunk_count = await db.scalar(select(func.count(KnowledgeChunk.id)).where(
            KnowledgeChunk.owner_user_id == user_id
        )) or 0
        last_updated = await db.scalar(select(func.max(KnowledgeDocument.updated_at)).where(
            KnowledgeDocument.owner_user_id == user_id
        ))
        settings = get_settings()
        vector_status = await self.vector_status()
        if settings.vector_store == "pgvector" and db.bind and db.bind.dialect.name == "postgresql":
            try:
                extension = await db.scalar(
                    text("SELECT extversion FROM pg_extension WHERE extname='vector'")
                )
                vector_status = "ok" if extension else "not_initialized"
            except Exception:
                vector_status = "error"
        return KnowledgeStats(
            document_count=document_count,
            chunk_count=chunk_count,
            last_updated_at=last_updated,
            embedding_model=EmbeddingService().model_name,
            vector_store=settings.vector_store,
            vector_store_status=vector_status,
        )

    async def vector_status(self) -> str:
        settings = get_settings()
        if settings.vector_store == "pgvector":
            return "configured"
        if settings.vector_store != "chroma":
            return "unsupported"
        try:
            import chromadb
            chromadb.PersistentClient(path=settings.chroma_path).get_or_create_collection(
                "tradeai_knowledge"
            )
            return "ok"
        except Exception:
            return "unavailable"

    async def _chroma_upsert(self, rows: list[KnowledgeChunk]) -> None:
        if get_settings().vector_store != "chroma" or not rows:
            return
        try:
            import chromadb
            collection = chromadb.PersistentClient(
                path=get_settings().chroma_path
            ).get_or_create_collection("tradeai_knowledge")
            collection.upsert(
                ids=[str(row.id) for row in rows],
                embeddings=[row.embedding for row in rows],
                documents=[row.text for row in rows],
                metadatas=[{
                    "owner_user_id": row.owner_user_id,
                    "document_id": row.document_id,
                    "filename": row.filename,
                    "chunk_index": row.chunk_index,
                    "page_or_sheet": row.page_or_sheet or "",
                    "product_code": row.product_code or "",
                } for row in rows],
            )
        except Exception as exc:
            raise KnowledgeError(f"Chroma write failed: {exc}") from exc

    async def _chroma_delete(self, chunk_ids: list[int]) -> None:
        if get_settings().vector_store != "chroma" or not chunk_ids:
            return
        try:
            import chromadb
            collection = chromadb.PersistentClient(
                path=get_settings().chroma_path
            ).get_or_create_collection("tradeai_knowledge")
            collection.delete(ids=[str(item) for item in chunk_ids])
        except Exception as exc:
            raise KnowledgeError(f"Chroma delete failed: {exc}") from exc
