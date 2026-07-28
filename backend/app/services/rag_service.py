import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import Product
from app.schemas.domain import KnowledgeSearchResult
from app.services.knowledge_service import KnowledgeService


class RAGService:
    async def search(
        self, query: str, owner_user_id: int, db: AsyncSession, limit: int = 5
    ) -> KnowledgeSearchResult:
        return await KnowledgeService().search(db, owner_user_id, query, limit)

    async def match_products(
        self, query: str, owner_user_id: int, db: AsyncSession
    ) -> list[Product]:
        result = await self.search(query, owner_user_id, db)
        requested_codes = {
            value.upper()
            for value in re.findall(r"\b[A-Z]{1,6}-[A-Z0-9-]{2,}\b", query.upper())
        }
        exact_matches = [
            item for item in result.matches
            if item.product_id is not None
            and item.product_code
            and item.product_code.upper() in requested_codes
        ]
        candidates = exact_matches or [
            item for item in result.matches
            if item.product_id is not None
            and item.match_score >= get_settings().rag_min_match_score
        ]
        product_ids = [item.product_id for item in candidates if item.product_id is not None]
        if not product_ids:
            return []
        rows = list((await db.scalars(select(Product).where(
            Product.owner_user_id == owner_user_id, Product.id.in_(product_ids)
        ))).all())
        by_id = {row.id: row for row in rows}
        return [by_id[item] for item in product_ids if item in by_id]
