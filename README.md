# ERP Copilot

An AI agent for a **multi-tenant ERP**. Users ask business questions in plain English
("Which vendors did we spend the most with?", "Forecast next quarter's sales", "What is our return policy?")
and **Claude** answers by calling tools that query the company's own MySQL data, with strict
tenant isolation and role-based access control.

Built with **Python, FastAPI, MySQL, SQLAlchemy and the Anthropic (Claude) API**.

## What it demonstrates

| Capability | How it is implemented |
|---|---|
| LLM function / tool calling | `app/agent.py` runs a Claude tool-use loop over 7 tools (`app/tools.py`) |
| Natural-language → SQL (safely) | `run_sql` tool, every query parsed and rewritten by `app/sql_guard.py` |
| RAG | `app/rag.py`: paragraph chunking + TF-IDF retrieval over per-tenant policy/SOP documents |
| Analytics & forecasting | Sales summary, top products, low stock, vendor spend, linear-trend revenue forecast |
| Multi-tenant isolation | `tenant_id` comes from the signed JWT, never from the user or the model |
| Access control | JWT auth + roles: `viewer` cannot use or even see the `run_sql` tool |
| Relational data / MySQL | 9-table schema, joins on `(id, tenant_id)`, MySQL 8 via Docker |
| API integration | FastAPI REST endpoints + `/chat` agent endpoint, OpenAPI docs at `/docs` |

## Architecture

```
Client ──JWT──▶ FastAPI ──▶ Context(tenant_id, role)  ◀── taken from the token only
                   │
                   ▼
              Claude agent loop ──▶ tool_use ──▶ execute_tool(ctx, name, args)
                   ▲                                   │
                   └────────── tool_result ◀───────────┤
                                                       ├─ analytics tools  (SQL with WHERE tenant_id = ctx.tenant_id)
                                                       ├─ search_docs      (RAG, tenant-scoped)
                                                       └─ run_sql          (admin only → sql_guard → read-only DB user)
```

## Security design (the important part)

1. **The model never controls the tenant.** No tool has a `tenant_id` parameter. Extra arguments are rejected.
2. **Guarded text-to-SQL.** `sql_guard.py` parses the query with `sqlglot` and enforces:
   one statement, `SELECT` only, allow-listed tables (not `users`, `tenants`, `documents`), blocked functions
   (`SLEEP`, `LOAD_FILE`, ...), and **rewrites every table into a tenant-filtered subquery**:
   `sales_orders s` becomes `(SELECT * FROM sales_orders WHERE tenant_id = 7) AS s`.
   Even `WHERE tenant_id = 99 OR 1=1` or a `UNION` returns only the caller's rows.
3. **Read-only database user** for LLM SQL (`READONLY_DATABASE_URL`). MySQL itself refuses writes.
4. **Role checks twice**: the tool is hidden from viewers *and* re-checked on execution.
5. **Row cap** (100) on LLM queries; tool errors never leak stack traces to the model or the user.

## Quick start (Docker + MySQL)

```bash
cp .env.example .env        # add your ANTHROPIC_API_KEY
docker compose up --build
```
Open http://localhost:8000/docs

## Quick start (local, SQLite, no Docker)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env && export $(grep -v '^#' .env | xargs)
uvicorn app.main:app --reload
```

Demo logins (password `demo123`): `admin@acme.com`, `viewer@acme.com`, `admin@globex.com`, `viewer@globex.com`.
Two companies are seeded with different data and policies so isolation is easy to see.

## Try it

```bash
TOKEN=$(curl -s -X POST localhost:8000/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"admin@acme.com","password":"demo123"}' | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")

curl -s -X POST localhost:8000/chat -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"message":"Which 3 products earned the most revenue and what is the sales forecast for the next 3 months?"}'
```

Example questions: *"Which items should I reorder?"*, *"How much did we spend with each vendor?"*,
*"What is our return policy?"*, *"Which city has the most customers?"* (uses guarded SQL, admin only),
*"Show me Globex's sales"* (refused, wrong tenant).

The response includes `tool_calls`, an audit trail of which tools the model used.

## Tests

```bash
pytest
```
26 tests cover the SQL guard (dangerous queries rejected, tenant filter injected), cross-tenant isolation
(REST, guarded SQL, RAG), role enforcement, the agent loop (with a scripted fake LLM, so no API key is needed),
and the forecast.

## Project layout

```
app/main.py       FastAPI routes, JWT dependency
app/agent.py      Claude tool-calling loop
app/tools.py      Tools + schemas + per-role tool exposure
app/sql_guard.py  SQL parsing, validation, tenant rewrite
app/rag.py        Document retrieval (TF-IDF)
app/models.py     SQLAlchemy schema (tenant_id on every table)
app/seed.py       Two demo companies, 13 months of data
tests/            Isolation, guard and agent tests
```

## Roadmap

- Replace TF-IDF with embeddings + a vector store (Chroma / pgvector)
- Conversation memory and streaming responses
- Better forecasting (seasonality / Prophet) and anomaly alerts
- Rate limiting, per-tenant audit log table, Alembic migrations
