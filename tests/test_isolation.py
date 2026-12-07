"""The most important tests: tenant A must never see tenant B's data."""
from app import models
from app.db import SessionLocal
from app.tools import Context, run_sql, search_docs


def _tid(name):
    from sqlalchemy import select
    with SessionLocal() as s:
        return s.scalar(select(models.Tenant.id).where(models.Tenant.name == name))


def test_auth_required(client):
    assert client.get("/sales/summary").status_code in (401, 403)
    assert client.get("/sales/summary", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_bad_login(client):
    r = client.post("/auth/login", json={"email": "admin@acme.com", "password": "wrong"})
    assert r.status_code == 401


def test_rest_endpoints_are_tenant_scoped(client, acme, globex):
    a = client.get("/sales/summary?months=12", headers=acme).json()["total_revenue"]
    g = client.get("/sales/summary?months=12", headers=globex).json()["total_revenue"]
    assert a > 0 and g > 0 and a != g
    assert client.get("/me", headers=acme).json()["tenant"] == "Acme Traders"
    assert client.get("/me", headers=globex).json()["tenant"] == "Globex Retail"


def test_llm_sql_cannot_read_other_tenant(client):
    acme_id, globex_id = _tid("Acme Traders"), _tid("Globex Retail")
    with SessionLocal() as db:
        ctx = Context(db=db, tenant_id=acme_id, role="admin")
        # Model tries to peek at the other tenant by writing its id into the query:
        r = run_sql(ctx, f"SELECT COUNT(*) AS n FROM sales_orders WHERE tenant_id = {globex_id}")
        assert r["rows"][0]["n"] == 0
        r = run_sql(ctx, f"SELECT * FROM sales_orders WHERE tenant_id = {globex_id} OR 1=1 LIMIT 500")
        total = run_sql(ctx, "SELECT COUNT(*) AS n FROM sales_orders")["rows"][0]["n"]
        assert len(r["rows"]) <= 100 and total > 0
        # every customer returned belongs to Acme
        names = run_sql(ctx, "SELECT name FROM customers")["rows"]
        assert names and all(n["name"].startswith("Acme") for n in names)


def test_viewer_cannot_run_sql(client):
    with SessionLocal() as db:
        ctx = Context(db=db, tenant_id=_tid("Acme Traders"), role="viewer")
        assert "Forbidden" in run_sql(ctx, "SELECT 1")["error"]


def test_rag_is_tenant_scoped():
    with SessionLocal() as db:
        a = search_docs(Context(db, _tid("Acme Traders"), "admin"), "return policy days")["results"][0]
        g = search_docs(Context(db, _tid("Globex Retail"), "admin"), "return policy days")["results"][0]
    assert "15 days" in a["text"] and "7 days" in g["text"]
