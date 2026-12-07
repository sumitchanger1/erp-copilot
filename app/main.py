from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config, models
from .agent import run_agent
from .db import SessionLocal, engine, get_db
from .security import create_token, decode_token, verify_password
from .tools import Context, low_stock, sales_summary


@asynccontextmanager
async def lifespan(app: FastAPI):
    models.Base.metadata.create_all(engine)
    if config.AUTO_SEED:
        from .seed import seed
        with SessionLocal() as s:
            if s.scalar(select(models.Tenant.id).limit(1)) is None:
                seed(s)
    yield


app = FastAPI(title="ERP Copilot", version="1.0.0", lifespan=lifespan,
              description="Multi-tenant ERP assistant: Claude tool calling over MySQL, with tenant isolation.")
bearer = HTTPBearer()


class LoginIn(BaseModel):
    email: str
    password: str


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


def current_ctx(creds: HTTPAuthorizationCredentials = Depends(bearer), db: Session = Depends(get_db)) -> Context:
    try:
        claims = decode_token(creds.credentials)
    except Exception:
        raise HTTPException(401, "Invalid or expired token")
    return Context(db=db, tenant_id=claims["tid"], role=claims["role"])


def llm_client():
    import os
    if not os.getenv("ANTHROPIC_API_KEY"):
        raise HTTPException(503, "ANTHROPIC_API_KEY is not set on the server.")
    import anthropic
    return anthropic.Anthropic()


@app.post("/auth/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(models.User).where(models.User.email == body.email))
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Invalid credentials")
    return {"access_token": create_token(user.id, user.tenant_id, user.role), "token_type": "bearer"}


@app.get("/me")
def me(ctx: Context = Depends(current_ctx)):
    tenant = ctx.db.get(models.Tenant, ctx.tenant_id)
    return {"tenant": tenant.name, "tenant_id": ctx.tenant_id, "role": ctx.role}


@app.get("/sales/summary")
def sales(months: int = 6, ctx: Context = Depends(current_ctx)):
    return sales_summary(ctx, months)


@app.get("/inventory/low-stock")
def inventory(ctx: Context = Depends(current_ctx)):
    return low_stock(ctx)


@app.post("/chat")
def chat(body: ChatIn, ctx: Context = Depends(current_ctx), client=Depends(llm_client)):
    tenant = ctx.db.get(models.Tenant, ctx.tenant_id)
    return run_agent(client, config.ANTHROPIC_MODEL, ctx, tenant.name, body.message)
