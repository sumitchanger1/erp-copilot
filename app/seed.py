"""Demo data: two companies with different data and documents (to demonstrate isolation).
Run:  python -m app.seed"""
import random
from datetime import date, timedelta

from . import models as m
from .db import SessionLocal, engine
from .security import hash_password
from .tools import add_months

COMPANIES = {
    "Acme Traders": {"slug": "acme", "mult": 1.0, "docs": [
        ("Return Policy", "Customers may return goods within 15 days of delivery with the original invoice.\n\nDamaged items are replaced free of charge. Refunds are issued to the original payment method within 7 working days."),
        ("Vendor Onboarding SOP", "New vendors must submit GST registration, PAN and a cancelled cheque.\n\nPurchase orders above Rs. 2,00,000 need approval from the finance head before dispatch."),
        ("Credit Terms", "Standard customer credit period is 30 days. Customers overdue by more than 45 days are placed on hold.")]},
    "Globex Retail": {"slug": "globex", "mult": 2.2, "docs": [
        ("Return Policy", "Returns are accepted within 7 days only for unopened products. Store credit is issued instead of cash refunds."),
        ("Vendor Onboarding SOP", "Vendors must pass a quality audit and sign a 12-month supply agreement before the first purchase order."),
        ("Credit Terms", "Retail customers pay on delivery. Corporate accounts get 15 days credit with a 2 percent late fee.")]},
}
PRODUCTS = [("Steel Rod 12mm", 850, 610), ("Cement Bag 50kg", 420, 340), ("PVC Pipe 2in", 260, 180),
            ("LED Panel 40W", 1450, 990), ("Paint Bucket 20L", 3200, 2400), ("Wire Roll 90m", 2100, 1550),
            ("Door Hinge Set", 180, 110), ("Tile Pack 1sqm", 640, 450), ("Water Tank 500L", 5400, 4100),
            ("Safety Helmet", 350, 220)]
CITIES = ["Delhi", "Noida", "Gurugram", "Jaipur", "Lucknow", "Ludhiana"]


def seed(db, rng_seed: int = 42):
    rng = random.Random(rng_seed)
    today = date.today()
    for tname, cfg in COMPANIES.items():
        t = m.Tenant(name=tname)
        db.add(t); db.flush()
        for role in ("admin", "viewer"):
            db.add(m.User(tenant_id=t.id, email=f"{role}@{cfg['slug']}.com",
                          password_hash=hash_password("demo123"), role=role))
        customers = [m.Customer(tenant_id=t.id, name=f"{tname.split()[0]} Customer {i+1}", city=rng.choice(CITIES)) for i in range(8)]
        vendors = [m.Vendor(tenant_id=t.id, name=f"Vendor {chr(65+i)} Supplies", city=rng.choice(CITIES)) for i in range(5)]
        products = [m.Product(tenant_id=t.id, sku=f"SKU-{i+1:03d}", name=n, price=p, cost=c) for i, (n, p, c) in enumerate(PRODUCTS)]
        db.add_all(customers + vendors + products); db.flush()
        for p in products:
            qty = rng.randint(5, 400)
            db.add(m.Inventory(tenant_id=t.id, product_id=p.id, quantity=qty, reorder_level=rng.choice([40, 60, 100])))
        for back in range(12, -1, -1):  # 12 months ago .. current month
            start = add_months(today.replace(day=1), -back)
            last_day = today.day if back == 0 else 28
            growth = 1 + (12 - back) * 0.03
            for _ in range(int(25 * cfg["mult"] * growth)):
                d = start + timedelta(days=rng.randint(0, max(0, last_day - 1)))
                p, q = rng.choice(products), rng.randint(1, 30)
                db.add(m.SalesOrder(tenant_id=t.id, customer_id=rng.choice(customers).id, product_id=p.id,
                                    quantity=q, amount=round(float(p.price) * q, 2), order_date=d))
            for _ in range(int(8 * cfg["mult"])):
                d = start + timedelta(days=rng.randint(0, max(0, last_day - 1)))
                p, q = rng.choice(products), rng.randint(20, 150)
                db.add(m.PurchaseOrder(tenant_id=t.id, vendor_id=rng.choice(vendors).id, product_id=p.id,
                                       quantity=q, amount=round(float(p.cost) * q, 2), order_date=d))
        for title, content in cfg["docs"]:
            db.add(m.Document(tenant_id=t.id, title=title, content=content))
    db.commit()


if __name__ == "__main__":
    m.Base.metadata.drop_all(engine)
    m.Base.metadata.create_all(engine)
    with SessionLocal() as s:
        seed(s)
    print("Seeded. Logins: admin@acme.com / viewer@acme.com / admin@globex.com / viewer@globex.com  (password: demo123)")
