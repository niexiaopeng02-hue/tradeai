from io import BytesIO
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.api.auth import get_current_user
from app.database import get_db
from app.models import Customer, Inquiry, Quotation, User
from app.schemas.domain import QuotationOut
from app.services.agent_service import TradeWorkflow
from app.services.audit_service import record_audit
from app.services.knowledge_service import KnowledgeError

router = APIRouter(prefix="/quotations", tags=["quotations"])


@router.get("", response_model=list[QuotationOut])
async def list_quotes(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    statement = (
        select(Quotation).join(Quotation.inquiry).join(Inquiry.customer)
        .where(Customer.owner_user_id == user.id)
        .order_by(Quotation.created_at.desc())
    )
    return list((await db.scalars(statement)).all())


@router.post("/generate/{inquiry_id}", response_model=QuotationOut)
async def generate(
    inquiry_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    inquiry = await db.scalar(
        select(Inquiry)
        .join(Inquiry.customer)
        .options(selectinload(Inquiry.customer), selectinload(Inquiry.quotations))
        .where(Inquiry.id == inquiry_id, Customer.owner_user_id == user.id)
    )
    if not inquiry:
        raise HTTPException(404, "Inquiry not found")
    if inquiry.quotations:
        return max(inquiry.quotations, key=lambda item: item.id)
    try:
        quote = await TradeWorkflow().quote(inquiry, db)
    except (KnowledgeError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc
    record_audit(
        db, user, "QUOTATION_CREATED", "quotation", quote.id,
        after=quote, request=request,
    )
    await db.commit()
    await db.refresh(quote)
    return quote


@router.get("/{quote_id}/excel")
async def export_excel(
    quote_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    quote = await db.scalar(
        select(Quotation)
        .join(Quotation.inquiry).join(Inquiry.customer)
        .options(selectinload(Quotation.product), selectinload(Quotation.inquiry).selectinload(Inquiry.customer))
        .where(Quotation.id == quote_id, Customer.owner_user_id == user.id)
    )
    if not quote:
        raise HTTPException(404, "Quotation not found")
    wb = Workbook()
    ws = wb.active
    ws.title = "Quotation"
    ws.sheet_view.showGridLines = False
    ws.append(["TRADEAI COMMERCIAL QUOTATION"])
    ws.merge_cells("A1:F1")
    ws.append(["DRAFT — HUMAN REVIEW REQUIRED"])
    ws.merge_cells("A2:F2")
    ws.append(["Customer", quote.inquiry.customer.company_name])
    ws.append(["Contact", quote.inquiry.customer.contact_name])
    ws.append(["Email", quote.inquiry.customer.email])
    ws.append(["Product", "Code", "Quantity", "Unit Price", "Total", "Lead Time"])
    ws.append([quote.product.product_name, quote.product.product_code, quote.quantity, float(quote.unit_price), float(quote.total_price), quote.delivery_time])
    ws.append(["Terms", "FOB Shanghai · 30% deposit · Quote valid 30 days"])
    ws.merge_cells("B8:F8")
    dark_fill = PatternFill("solid", fgColor="0B3B32")
    brand_fill = PatternFill("solid", fgColor="178765")
    warning_fill = PatternFill("solid", fgColor="FFF4D6")
    for cell in ws[1]:
        cell.fill = dark_fill
        cell.font = Font(color="FFFFFF", bold=True, size=16)
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for cell in ws[2]:
        cell.fill = warning_fill
        cell.font = Font(color="8A5100", bold=True, size=10)
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for cell in ws[6]:
        cell.fill = brand_fill
        cell.font = Font(color="FFFFFF", bold=True)
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for row in range(3, 6):
        ws.cell(row, 1).font = Font(bold=True, color="0B3B32")
    ws["A8"].font = Font(bold=True, color="0B3B32")
    ws["B8"].alignment = Alignment(wrap_text=True, vertical="center")
    ws["D7"].number_format = '"$"#,##0.00'
    ws["E7"].number_format = '"$"#,##0.00'
    ws.row_dimensions[1].height = 30
    ws.row_dimensions[2].height = 24
    ws.row_dimensions[6].height = 24
    ws.row_dimensions[7].height = 30
    ws.row_dimensions[8].height = 30
    for column, width in {
        "A": 28, "B": 24, "C": 12, "D": 16, "E": 16, "F": 18,
    }.items():
        ws.column_dimensions[column].width = width
    ws.freeze_panes = "A6"
    stream = BytesIO()
    wb.save(stream)
    stream.seek(0)
    return StreamingResponse(
        stream,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="TradeAI-Quotation-{quote.id}.xlsx"'},
    )
