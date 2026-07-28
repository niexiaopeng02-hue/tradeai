from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import get_current_user
from app.config import get_settings
from app.database import get_db
from app.models import KnowledgeDocument, User
from app.schemas.domain import (
    KnowledgeDocumentOut, KnowledgeSearchRequest, KnowledgeSearchResult, KnowledgeStats,
)
from app.services.audit_service import record_audit
from app.services.knowledge_service import KnowledgeError, KnowledgeService

router = APIRouter(prefix="/knowledge", tags=["knowledge"])
ALLOWED_MIME = {
    ".pdf": {"application/pdf"},
    ".docx": {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/zip",
    },
    ".xlsx": {
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/zip",
    },
}


def validate_signature(suffix: str, data: bytes) -> None:
    if suffix == ".pdf" and not data.startswith(b"%PDF"):
        raise HTTPException(400, "Invalid PDF signature")
    if suffix in {".docx", ".xlsx"} and not data.startswith(b"PK"):
        raise HTTPException(400, "Invalid Office file signature")


@router.post("/documents", response_model=KnowledgeDocumentOut, status_code=201)
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    product_code: str | None = Form(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    suffix = Path(file.filename or "").suffix.lower()
    content_type = (file.content_type or "").lower()
    if suffix not in ALLOWED_MIME:
        raise HTTPException(400, "Only PDF, DOCX and XLSX files are supported")
    if content_type not in ALLOWED_MIME[suffix]:
        raise HTTPException(400, "File MIME type does not match its extension")
    data = await file.read()
    if not data:
        raise HTTPException(400, "File is empty")
    if len(data) > get_settings().upload_max_bytes:
        raise HTTPException(400, "File exceeds the configured upload limit")
    validate_signature(suffix, data)
    root = Path(get_settings().knowledge_upload_dir).resolve()
    owner_root = (root / str(user.id)).resolve()
    owner_root.mkdir(parents=True, exist_ok=True)
    target = owner_root / f"{uuid4().hex}{suffix}"
    target.write_bytes(data)
    try:
        document = await KnowledgeService().ingest(
            db, user.id, file.filename or target.name, content_type, data,
            product_code.strip() if product_code else None, str(target),
        )
        record_audit(
            db, user, "KNOWLEDGE_DOCUMENT_UPLOADED", "knowledge_document",
            document.id, after={"filename": document.filename, "chunks": document.chunk_count},
            request=request,
        )
        await db.commit()
        await db.refresh(document)
        return document
    except KnowledgeError as exc:
        target.unlink(missing_ok=True)
        await db.rollback()
        raise HTTPException(422, str(exc)) from exc


@router.get("/documents", response_model=list[KnowledgeDocumentOut])
async def list_documents(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    return list((await db.scalars(
        select(KnowledgeDocument)
        .where(KnowledgeDocument.owner_user_id == user.id)
        .order_by(KnowledgeDocument.updated_at.desc())
    )).all())


@router.delete("/documents/{document_id}")
async def delete_document(
    document_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    document = await db.scalar(select(KnowledgeDocument).where(
        KnowledgeDocument.id == document_id,
        KnowledgeDocument.owner_user_id == user.id,
    ))
    if not document:
        raise HTTPException(404, "Knowledge document not found")
    path = Path(document.storage_path)
    await KnowledgeService().delete_document(db, document)
    record_audit(
        db, user, "KNOWLEDGE_DOCUMENT_DELETED", "knowledge_document",
        document_id, before={"filename": document.filename}, request=request,
    )
    await db.commit()
    path.unlink(missing_ok=True)
    return {"deleted": True}


@router.post("/search", response_model=KnowledgeSearchResult)
async def search_knowledge(
    payload: KnowledgeSearchRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await KnowledgeService().search(db, user.id, payload.query, payload.limit)
    except KnowledgeError as exc:
        raise HTTPException(502, str(exc)) from exc


@router.get("/stats", response_model=KnowledgeStats)
async def knowledge_stats(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    return await KnowledgeService().stats(db, user.id)
