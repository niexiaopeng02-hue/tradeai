import csv
from io import BytesIO, StringIO
from decimal import Decimal, InvalidOperation
from openpyxl import Workbook, load_workbook
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import Customer, Product
from app.schemas.domain import ImportResult, ImportRowError

PRODUCT_HEADERS = {
    "product_code", "product_name", "material", "specification",
    "base_price", "minimum_price", "moq", "lead_time",
}
CUSTOMER_HEADERS = {
    "company_name", "country", "contact_name", "email",
    "phone", "customer_level", "status",
}


def parse_rows(data: bytes, filename: str) -> list[dict[str, object]]:
    if filename.lower().endswith(".csv"):
        text = data.decode("utf-8-sig")
        return [dict(row) for row in csv.DictReader(StringIO(text))]
    workbook = load_workbook(BytesIO(data), read_only=True, data_only=True)
    sheet = workbook.active
    rows = sheet.iter_rows(values_only=True)
    headers = [str(value or "").strip().lower() for value in next(rows, [])]
    return [
        {headers[index]: value for index, value in enumerate(row) if index < len(headers)}
        for row in rows
    ]


class ImportService:
    async def products(
        self, db: AsyncSession, user_id: int, data: bytes, filename: str
    ) -> ImportResult:
        rows = parse_rows(data, filename)
        errors: list[ImportRowError] = []
        success = 0
        for index, row in enumerate(rows, start=2):
            missing = PRODUCT_HEADERS - set(row)
            if missing:
                errors.append(ImportRowError(row=index, reason=f"Missing columns: {', '.join(sorted(missing))}"))
                continue
            try:
                code = str(row["product_code"] or "").strip()
                name = str(row["product_name"] or "").strip()
                if not code or not name:
                    raise ValueError("Product code and name are required")
                if await db.scalar(select(Product.id).where(
                    Product.owner_user_id == user_id, Product.product_code == code
                )):
                    raise ValueError(f"Duplicate product code: {code}")
                base_price = Decimal(str(row["base_price"]))
                minimum_price = Decimal(str(row["minimum_price"]))
                moq = int(row["moq"])
                if base_price <= 0 or minimum_price <= 0 or minimum_price > base_price:
                    raise ValueError("Prices must be positive and minimum_price cannot exceed base_price")
                if moq < 1:
                    raise ValueError("MOQ must be at least 1")
                db.add(Product(
                    owner_user_id=user_id,
                    product_code=code,
                    product_name=name,
                    material=str(row["material"] or "").strip(),
                    specification=str(row["specification"] or "").strip(),
                    price=base_price,
                    minimum_price=minimum_price,
                    moq=moq,
                    lead_time=str(row["lead_time"] or "").strip(),
                ))
                await db.flush()
                success += 1
            except (ValueError, TypeError, InvalidOperation) as exc:
                errors.append(ImportRowError(row=index, reason=str(exc)))
        return ImportResult(success_count=success, failed_count=len(errors), errors=errors)

    async def customers(
        self, db: AsyncSession, user_id: int, data: bytes, filename: str,
    ) -> ImportResult:
        rows = parse_rows(data, filename)
        errors: list[ImportRowError] = []
        success = 0
        for index, row in enumerate(rows, start=2):
            missing = {"company_name", "country", "contact_name", "email"} - set(row)
            if missing:
                errors.append(ImportRowError(row=index, reason=f"Missing columns: {', '.join(sorted(missing))}"))
                continue
            try:
                email = str(row["email"] or "").strip().lower()
                if "@" not in email:
                    raise ValueError("Invalid email")
                if await db.scalar(select(Customer.id).where(
                    Customer.owner_user_id == user_id, Customer.email == email,
                )):
                    raise ValueError(f"Duplicate customer email: {email}")
                level = str(row.get("customer_level") or "C").upper()
                status = str(row.get("status") or "NEW").upper()
                if level not in {"A", "B", "C"}:
                    raise ValueError("customer_level must be A, B or C")
                if status not in {"NEW", "CONTACTED", "QUOTED", "NEGOTIATING", "WON", "LOST"}:
                    raise ValueError("Invalid customer status")
                db.add(Customer(
                    owner_user_id=user_id,
                    company_name=str(row["company_name"] or "").strip(),
                    country=str(row["country"] or "").strip(),
                    contact_name=str(row["contact_name"] or "").strip(),
                    email=email,
                    phone=str(row.get("phone") or "").strip() or None,
                    customer_level=level,
                    status=status,
                ))
                await db.flush()
                success += 1
            except (ValueError, TypeError) as exc:
                errors.append(ImportRowError(row=index, reason=str(exc)))
        return ImportResult(success_count=success, failed_count=len(errors), errors=errors)


def workbook_bytes(title: str, headers: list[str], rows: list[list[object]]) -> BytesIO:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = title[:31]
    sheet.append(headers)
    for row in rows:
        sheet.append(row)
    for cell in sheet[1]:
        cell.font = cell.font.copy(bold=True)
    stream = BytesIO()
    workbook.save(stream)
    stream.seek(0)
    return stream
