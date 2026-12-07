"""Tools the LLM can call. Each one receives a Context built from the JWT, so tenant_id
is injected by the server. It is NOT a parameter the model can set or override."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.orm import Session

from . import db as dbmod
from . import rag
from .sql_guard import GuardError, secure_query


@dataclass
class Context:
    db: Session
    tenant_id: int
    role: str


def _clean(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, date):
        return v.isoformat()
    return v


def _rows(db: Session, sql: str, params: dict) -> list[dict]:
    return [{k: _clean(v) for k, v in r.items()} for r in db.execute(text(sql), params).mappings().all()]


def add_months(d: date, n: int) -> date:
    m = d.year * 12 + (d.month - 1) + n
    return date(m // 12, m % 12 + 1, 1)


def _since(months: int) -> date:
    return add_months(date.today().replace(day=1), -(max(1, min(months, 36)) - 1))


def _ym(ctx: Context, col: str) -> str:
    if ctx.db.get_bind().dialect.name == "mysql":
        return f"DATE_FORMAT({col}, '%Y-%m')"
    return f"strftime('%Y-%m', {col})"


# ---------------------------------------------------------------- analytics tools
def sales_summary(ctx: Context, months: int = 6) -> dict:
    ym = _ym(ctx, "order_date")
    rows = _rows(ctx.db, f"""SELECT {ym} AS ym, COUNT(*) AS orders, SUM(quantity) AS units, SUM(amount) AS revenue
        FROM sales_orders WHERE tenant_id = :t AND order_date >= :since GROUP BY {ym} ORDER BY ym""",
                 {"t": ctx.tenant_id, "since": _since(months)})
    return {"currency": "INR", "monthly": rows, "total_revenue": round(sum(r["revenue"] for r in rows), 2)}


def top_products(ctx: Context, limit: int = 5, months: int = 6) -> dict:
    rows = _rows(ctx.db, """SELECT p.name AS product, SUM(s.quantity) AS units, SUM(s.amount) AS revenue
        FROM sales_orders s JOIN products p ON p.id = s.product_id AND p.tenant_id = s.tenant_id
        WHERE s.tenant_id = :t AND s.order_date >= :since
        GROUP BY p.id, p.name ORDER BY revenue DESC LIMIT :n""",
                 {"t": ctx.tenant_id, "since": _since(months), "n": max(1, min(limit, 20))})
    return {"currency": "INR", "products": rows}


def low_stock(ctx: Context) -> dict:
    rows = _rows(ctx.db, """SELECT p.sku, p.name AS product, i.quantity, i.reorder_level
        FROM inventory i JOIN products p ON p.id = i.product_id AND p.tenant_id = i.tenant_id
        WHERE i.tenant_id = :t AND i.quantity <= i.reorder_level ORDER BY i.quantity""",
                 {"t": ctx.tenant_id})
    return {"items_below_reorder_level": rows}


def vendor_spend(ctx: Context, months: int = 6) -> dict:
    rows = _rows(ctx.db, """SELECT v.name AS vendor, COUNT(*) AS purchase_orders, SUM(po.amount) AS spend
        FROM purchase_orders po JOIN vendors v ON v.id = po.vendor_id AND v.tenant_id = po.tenant_id
        WHERE po.tenant_id = :t AND po.order_date >= :since
        GROUP BY v.id, v.name ORDER BY spend DESC""",
                 {"t": ctx.tenant_id, "since": _since(months)})
    return {"currency": "INR", "vendors": rows}


def forecast_sales(ctx: Context, months_ahead: int = 3) -> dict:
    """Linear-trend forecast over the last 12 complete months."""
    months_ahead = max(1, min(months_ahead, 12))
    this_month = date.today().replace(day=1)
    ym = _ym(ctx, "order_date")
    hist = _rows(ctx.db, f"""SELECT {ym} AS ym, SUM(amount) AS revenue FROM sales_orders
        WHERE tenant_id = :t AND order_date >= :a AND order_date < :b GROUP BY {ym} ORDER BY ym""",
                 {"t": ctx.tenant_id, "a": add_months(this_month, -12), "b": this_month})
    if len(hist) < 3:
        return {"error": "Not enough monthly history (need at least 3 complete months)."}
    ys = [h["revenue"] for h in hist]
    n = len(ys)
    mx, my = (n - 1) / 2, sum(ys) / n
    slope = sum((x - mx) * (y - my) for x, y in enumerate(ys)) / sum((x - mx) ** 2 for x in range(n))
    intercept = my - slope * mx
    fc = [{"month": add_months(this_month, i).strftime("%Y-%m"),
           "forecast_revenue": round(max(0.0, intercept + slope * (n - 1 + i)), 2)}
          for i in range(0, months_ahead)]
    return {"currency": "INR", "method": "linear trend, last 12 complete months",
            "history": hist, "monthly_trend_change": round(slope, 2), "forecast": fc}


def search_docs(ctx: Context, query: str) -> dict:
    return {"results": rag.search(ctx.db, ctx.tenant_id, query)}


def run_sql(ctx: Context, query: str) -> dict:
    """Admin-only, guarded, tenant-rewritten, read-only, row-capped."""
    if ctx.role != "admin":
        return {"error": "Forbidden: run_sql requires the admin role."}
    dialect = ctx.db.get_bind().dialect.name
    try:
        safe = secure_query(query, ctx.tenant_id, dialect)
    except GuardError as e:
        return {"error": f"Query rejected: {e}"}
    with dbmod.ro_engine.connect() as conn:
        if dialect == "sqlite":
            conn.exec_driver_sql("PRAGMA query_only = ON")
        res = conn.execute(text(safe.replace(":", "\\:")))
        cols = list(res.keys())
        rows = [{c: _clean(v) for c, v in zip(cols, r)} for r in res.fetchmany(100)]
    return {"executed_sql": safe, "row_count": len(rows), "rows": rows}


TOOLS = {"sales_summary": sales_summary, "top_products": top_products, "low_stock": low_stock,
         "vendor_spend": vendor_spend, "forecast_sales": forecast_sales,
         "search_docs": search_docs, "run_sql": run_sql}

_M = {"type": "integer", "description": "How many recent months to include (default 6)."}
TOOL_SPECS = [
    {"name": "sales_summary", "description": "Monthly sales orders, units and revenue for the current company.",
     "input_schema": {"type": "object", "properties": {"months": _M}}},
    {"name": "top_products", "description": "Best-selling products by revenue.",
     "input_schema": {"type": "object", "properties": {"limit": {"type": "integer"}, "months": _M}}},
    {"name": "low_stock", "description": "Inventory items at or below their reorder level.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "vendor_spend", "description": "Purchase spend grouped by vendor.",
     "input_schema": {"type": "object", "properties": {"months": _M}}},
    {"name": "forecast_sales", "description": "Forecast future monthly sales revenue from history.",
     "input_schema": {"type": "object", "properties": {"months_ahead": {"type": "integer"}}}},
    {"name": "search_docs", "description": "Search the company's policy/SOP documents (returns, vendor onboarding, credit terms).",
     "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
    {"name": "run_sql", "description": ("Run a read-only SELECT for questions the other tools cannot answer. Admin only. "
        "Tables: customers(id,name,city), vendors(id,name,city), products(id,sku,name,price,cost), "
        "sales_orders(id,customer_id,product_id,quantity,amount,order_date), "
        "purchase_orders(id,vendor_id,product_id,quantity,amount,order_date), "
        "inventory(id,product_id,quantity,reorder_level). Tenant filtering is applied automatically."),
     "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
]


def specs_for(role: str) -> list[dict]:
    return [s for s in TOOL_SPECS if role == "admin" or s["name"] != "run_sql"]


def execute_tool(ctx: Context, name: str, args: dict) -> dict:
    fn = TOOLS.get(name)
    if fn is None:
        return {"error": f"Unknown tool: {name}"}
    if name == "run_sql" and ctx.role != "admin":
        return {"error": "Forbidden: run_sql requires the admin role."}
    try:
        return fn(ctx, **(args or {}))
    except TypeError as e:
        return {"error": f"Bad arguments for {name}: {e}"}
    except Exception as e:  # never leak stack traces to the model or user
        return {"error": f"Tool {name} failed: {type(e).__name__}"}
