"""Tests the Claude tool-calling loop with a scripted fake client (no API key needed)."""
from types import SimpleNamespace as NS

from app import models
from app.agent import run_agent
from app.db import SessionLocal
from app.main import app, llm_client
from app.tools import Context, forecast_sales, low_stock


class FakeClient:
    def __init__(self, script):
        self.script, self.calls, self.messages = list(script), [], self
    def create(self, **kw):
        self.calls.append(kw)
        return self.script.pop(0)


def tool_use(name, inp, id="tu_1"):
    return NS(content=[NS(type="tool_use", name=name, input=inp, id=id)], stop_reason="tool_use")


def final(text):
    return NS(content=[NS(type="text", text=text)], stop_reason="end_turn")


def test_agent_calls_tool_then_answers():
    with SessionLocal() as db:
        ctx = Context(db, 1, "admin")
        fake = FakeClient([tool_use("low_stock", {}), final("Two items need reordering.")])
        out = run_agent(fake, "m", ctx, "Acme Traders", "What should I reorder?")
    assert out["answer"] == "Two items need reordering."
    assert out["tool_calls"] == [{"tool": "low_stock", "input": {}, "ok": True}]
    # the tool result was fed back to the model
    assert fake.calls[1]["messages"][-1]["content"][0]["type"] == "tool_result"


def test_viewer_is_not_offered_run_sql_and_cannot_call_it():
    with SessionLocal() as db:
        ctx = Context(db, 1, "viewer")
        fake = FakeClient([tool_use("run_sql", {"query": "SELECT 1"}), final("Not allowed.")])
        out = run_agent(fake, "m", ctx, "Acme Traders", "run sql")
    assert "run_sql" not in [t["name"] for t in fake.calls[0]["tools"]]
    assert out["tool_calls"][0]["ok"] is False


def test_model_cannot_inject_tenant_id():
    with SessionLocal() as db:
        ctx = Context(db, 1, "admin")
        fake = FakeClient([tool_use("low_stock", {"tenant_id": 2}), final("done")])
        out = run_agent(fake, "m", ctx, "Acme Traders", "x")
    assert out["tool_calls"][0]["ok"] is False  # unexpected arg rejected, never applied


def test_forecast_returns_future_months():
    with SessionLocal() as db:
        r = forecast_sales(Context(db, 1, "viewer"), months_ahead=3)
    assert len(r["forecast"]) == 3 and r["forecast"][0]["forecast_revenue"] > 0


def test_chat_endpoint_with_fake_llm(client, acme):
    fake = FakeClient([tool_use("sales_summary", {"months": 3}), final("Revenue is up.")])
    app.dependency_overrides[llm_client] = lambda: fake
    try:
        r = client.post("/chat", json={"message": "How are sales?"}, headers=acme)
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 200 and r.json()["answer"] == "Revenue is up."


def test_chat_without_api_key_returns_503(client, acme, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert client.post("/chat", json={"message": "hi"}, headers=acme).status_code == 503
