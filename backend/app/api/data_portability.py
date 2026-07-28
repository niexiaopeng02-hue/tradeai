from pathlib import Path
from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.auth import get_current_user
from app.config import get_settings
from app.database import get_db
from app.models import AuditLog, Customer, Inquiry, QuotationHistory, SalesTask, User
from app.schemas.domain import ImportResult
from app.services.audit_service import record_audit
from app.services.import_export_service import ImportService, workbook_bytes

router = APIRouter(tags=["data-portability"])
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


async def safe_import_bytes(file: UploadFile, allowed: set[str]) -> bytes:
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in allowed:
        raise HTTPException(400, f"Allowed file types: {', '.join(sorted(allowed))}")
    data = await file.read()
    if len(data) > get_settings().upload_max_bytes:
        raise HTTPException(400, "File exceeds the configured upload limit")
    if suffix == ".xlsx":
        if not data.startswith(b"PK"):
            raise HTTPException(400, "Invalid Excel file signature")
        if (file.content_type or "").lower() not in {
            XLSX_MIME, "application/zip", "application/octet-stream",
        }:
            raise HTTPException(400, "Invalid Excel MIME type")
    elif suffix == ".csv":
        if (file.content_type or "").lower() not in {
            "text/csv", "application/csv", "text/plain", "application/octet-stream",
        }:
            raise HTTPException(400, "Invalid CSV MIME type")
    return data


@router.post("/import/products", response_model=ImportResult)
async def import_products(
    request: Request,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if user.role != "ADMIN":
        raise HTTPException(403, "Administrator permission required")
    data = await safe_import_bytes(file, {".xlsx"})
    result = await ImportService().products(db, user.id, data, file.filename or "products.xlsx")
    record_audit(
        db, user, "PRODUCTS_IMPORTED", "product", None,
        after=result.model_dump(), request=request,
    )
    await db.commit()
    return result


@router.post("/import/customers", response_model=ImportResult)
async def import_customers(
    request: Request,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    data = await safe_import_bytes(file, {".xlsx", ".csv"})
    result = await ImportService().customers(db, user.id, data, file.filename or "customers.xlsx")
    record_audit(
        db, user, "CUSTOMERS_IMPORTED", "customer", None,
        after=result.model_dump(), request=request,
    )
    await db.commit()
    return result


def download(stream, filename: str):
    return StreamingResponse(
        stream,
        media_type=XLSX_MIME,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/export/customers")
async def export_customers(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = list((await db.scalars(select(Customer).where(
        Customer.owner_user_id == user.id
    ).order_by(Customer.id))).all())
    return download(workbook_bytes("Customers", [
        "ID", "Company", "Country", "Contact", "Email", "Phone", "Level", "Status",
    ], [[x.id, x.company_name, x.country, x.contact_name, x.email, x.phone, x.customer_level, x.status] for x in rows]), "tradeai-customers.xlsx")


@router.get("/export/inquiries")
async def export_inquiries(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = list((await db.scalars(
        select(Inquiry).join(Inquiry.customer).where(Customer.owner_user_id == user.id)
    )).all())
    return download(workbook_bytes("Inquiries", [
        "ID", "Customer ID", "Subject", "Status", "Source", "Created At",
    ], [[x.id, x.customer_id, x.subject, x.status, x.source, x.created_at.isoformat()] for x in rows]), "tradeai-inquiries.xlsx")


@router.get("/export/quotations")
async def export_quotations(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = list((await db.scalars(
        select(QuotationHistory).join(QuotationHistory.customer).where(Customer.owner_user_id == user.id)
    )).all())
    return download(workbook_bytes("Quotations", [
        "ID", "Customer ID", "Product ID", "Quantity", "Unit Price", "Currency", "Status",
    ], [[x.id, x.customer_id, x.product_id, x.quantity, float(x.unit_price), x.currency, x.status] for x in rows]), "tradeai-quotations.xlsx")


@router.get("/export/tasks")
async def export_tasks(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = list((await db.scalars(
        select(SalesTask).join(SalesTask.customer).where(Customer.owner_user_id == user.id)
    )).all())
    return download(workbook_bytes("Sales Tasks", [
        "ID", "Customer ID", "Type", "Priority", "Content", "Status", "Due Date",
    ], [[x.id, x.customer_id, x.task_type, x.priority, x.content, x.status, x.due_date.isoformat()] for x in rows]), "tradeai-sales-tasks.xlsx")


@router.get("/export/audit-logs")
async def export_audit_logs(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    statement = select(AuditLog).where(AuditLog.user_id == user.id)
    rows = list((await db.scalars(statement.order_by(AuditLog.created_at.desc()))).all())
    return download(workbook_bytes("Audit Logs", [
        "ID", "User ID", "Action", "Resource Type", "Resource ID", "IP", "Created At",
    ], [[x.id, x.user_id, x.action, x.resource_type, x.resource_id, x.ip_address, x.created_at.isoformat()] for x in rows]), "tradeai-audit-logs.xlsx")
