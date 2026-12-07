import os

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./erp_demo.db")
# Optional: a MySQL user with SELECT-only privileges, used for LLM-written SQL.
READONLY_DATABASE_URL = os.getenv("READONLY_DATABASE_URL")
JWT_SECRET = os.getenv("JWT_SECRET", "change-me-in-production")
JWT_TTL_MINUTES = int(os.getenv("JWT_TTL_MINUTES", "60"))
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5")
AUTO_SEED = os.getenv("AUTO_SEED", "true").lower() == "true"
