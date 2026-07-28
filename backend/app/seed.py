from decimal import Decimal
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import Customer, Inquiry, PricingRule, Product, QuotationHistory, User
from app.config import get_settings


async def seed(db: AsyncSession):
    if not get_settings().demo_mode:
        return
    if (await db.scalar(select(func.count(Product.id)))) > 0:
        return
    user = User(email="demo@tradeai.com", name="Alex Chen", password_hash="demo123")
    db.add(user)
    await db.flush()
    customers = [
        Customer(owner_user_id=user.id, company_name="Kraftwerk Maschinenbau GmbH", country="Germany", contact_name="Thomas Müller", email="thomas@kraftwerk.de", status="QUOTED", customer_level="A", total_inquiries=2, total_quotations=1, opportunity_score=85, opportunity_level="HIGH", ai_summary="德国机械行业客户，主要采购铝制精密零件，近期询盘积极，建议报价后持续跟进。"),
        Customer(owner_user_id=user.id, company_name="Pacific Bridge Trading LLC", country="USA", contact_name="Emily Carter", email="emily@pacificbridge.com", status="CONTACTED", customer_level="B", total_inquiries=1, opportunity_score=62, opportunity_level="MEDIUM"),
        Customer(owner_user_id=user.id, company_name="Sakura Precision Co., Ltd.", country="Japan", contact_name="Hiroshi Tanaka", email="tanaka@sakura-precision.jp", status="NEW", customer_level="B", total_inquiries=1, opportunity_score=41, opportunity_level="LOW"),
    ]
    db.add_all(customers)
    products = [
        ("Aluminum Bracket", "AB-001", "Aluminum 6061", "CNC milled, anodized black, 80×45×6 mm", "12.80", 100, "18–22 days"),
        ("Precision Mounting Plate", "TA-PMP-02", "Aluminum 6061", "CNC milled, ±0.02 mm tolerance", "18.50", 50, "20–25 days"),
        ("Stainless Steel Shaft", "TA-SSS-03", "Stainless Steel 304", "Ø16×120 mm, Ra 0.8", "9.60", 200, "16–20 days"),
        ("CNC Valve Body", "TA-CVB-04", "Brass", "5-axis machined, leak tested", "32.00", 100, "25–30 days"),
        ("Sheet Metal Enclosure", "TA-SME-05", "Carbon Steel", "1.5 mm, powder coated RAL 7035", "24.50", 100, "20–24 days"),
        ("Custom Heat Sink", "TA-CHS-06", "Aluminum 6063", "Extruded, clear anodized, 150 mm", "8.40", 500, "15–18 days"),
        ("Threaded Insert", "TA-TIN-07", "Brass", "M4 heat-set insert", "0.18", 5000, "12–15 days"),
        ("Motor Coupling", "TA-MCP-08", "Aluminum 7075", "Flexible jaw, bore 8×10 mm", "7.90", 200, "18–20 days"),
        ("POM Guide Roller", "TA-PGR-09", "POM", "Ø50×30 mm, bearing fitted", "4.20", 300, "14–18 days"),
        ("Titanium Fastener", "TA-TIF-10", "Titanium Grade 5", "M6×25, rolled thread", "2.85", 1000, "22–28 days"),
    ]
    product_records = [Product(owner_user_id=user.id, product_name=n, product_code=c, material=m, specification=s, price=Decimal(p), moq=moq, lead_time=lead) for n,c,m,s,p,moq,lead in products]
    db.add_all(product_records)
    await db.flush()
    db.add_all([
        PricingRule(product_id=product_records[0].id, min_quantity=1, max_quantity=499, discount_rate=Decimal("0.02")),
        PricingRule(product_id=product_records[0].id, min_quantity=500, max_quantity=999, discount_rate=Decimal("0.06")),
        PricingRule(product_id=product_records[0].id, min_quantity=1000, max_quantity=4999, discount_rate=Decimal("0.10")),
        PricingRule(product_id=product_records[0].id, min_quantity=5000, max_quantity=9999999, discount_rate=Decimal("0.15")),
    ])
    db.add_all([
        QuotationHistory(customer_id=customers[0].id, product_id=product_records[0].id, quantity=500, unit_price=Decimal("12.35"), currency="USD", status="ACCEPTED"),
        QuotationHistory(customer_id=customers[0].id, product_id=product_records[0].id, quantity=800, unit_price=Decimal("12.10"), currency="USD", status="ACCEPTED"),
        QuotationHistory(customer_id=customers[0].id, product_id=product_records[0].id, quantity=500, unit_price=Decimal("13.45"), currency="USD", status="REJECTED"),
    ])
    inquiries = [
        Inquiry(customer_id=customers[0].id, subject="RFQ – 500 pcs aluminum mounting brackets", original_content="Dear Sales, we are Kraftwerk Maschinenbau in Germany. Please quote 500 pcs Aluminum 6061 brackets, black anodized, delivery required within 4 weeks. RoHS certificate and 5 samples are required.", extracted_data={"product":"Aluminum Bracket","quantity":500,"material":"Aluminum 6061","country":"Germany","delivery":"4 weeks","intent":"quotation","requirements":["Black anodized","RoHS certificate","5 samples"],"confidence":0.97}, status="analyzed"),
        Inquiry(customer_id=customers[1].id, subject="Price request for custom heat sinks", original_content="Hello, we need 2,000 custom aluminum heat sinks for the US market. Please advise tooling, sample and mass production lead time.", extracted_data={}, status="pending"),
        Inquiry(customer_id=customers[2].id, subject="Inquiry: stainless shaft for automation line", original_content="Dear Sir/Madam, Sakura Precision Japan requests quotation for 1,000 SUS304 shafts, drawing attached. Target delivery is six weeks.", extracted_data={}, status="pending"),
    ]
    db.add_all(inquiries)
    await db.commit()
