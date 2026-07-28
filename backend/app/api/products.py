from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.models import Product, User
from app.schemas.domain import ProductOut
from app.api.auth import get_current_user
from app.services.audit_service import record_audit

router = APIRouter(prefix="/products", tags=["products"])
ALLOWED = {".pdf", ".xlsx", ".xls", ".docx"}
ALLOWED_MIME = {
    ".pdf": {"application/pdf"},
    ".xlsx": {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "application/zip"},
    ".xls": {"application/vnd.ms-excel", "application/octet-stream"},
    ".docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document", "application/zip"},
}


@router.get("", response_model=list[ProductOut])
async def products(
    q: str = "",
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    statement = select(Product).where(Product.owner_user_id == user.id).order_by(Product.id)
    if q:
        statement = statement.where(Product.product_name.ilike(f"%{q}%"))
    return list((await db.scalars(statement)).all())


@router.post("/upload")
async def upload_catalog(
    request: Request,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    raise HTTPException(
        410,
        "This legacy upload route is disabled; use POST /api/knowledge/documents for real indexing",
    )


@router.delete("/{product_id}")
async def delete_product(
    product_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if user.role != "ADMIN":
        raise HTTPException(403, "Administrator permission required")
    product = await db.scalar(select(Product).where(
        Product.id == product_id, Product.owner_user_id == user.id
    ))
    if not product:
        raise HTTPException(404, "Product not found")
    record_audit(
        db, user, "PRODUCT_DELETED", "product", product.id, before=product, request=request,
    )
    await db.delete(product)
    await db.commit()
    return {"deleted": True}
