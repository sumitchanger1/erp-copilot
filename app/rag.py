"""Tiny dependency-free RAG: paragraph chunks + TF-IDF cosine similarity, per tenant.
Swap `search` for an embedding model + vector DB (Chroma/FAISS/pgvector) when you scale."""
import math
import re
from collections import Counter

from sqlalchemy import text

_WORD = re.compile(r"[a-z0-9]+")
_STOP = {"the", "a", "an", "of", "to", "and", "is", "are", "in", "for", "on", "with", "we", "our", "be", "by", "at", "or"}


def _tokens(s: str) -> list[str]:
    return [w for w in _WORD.findall(s.lower()) if w not in _STOP]


def search(db, tenant_id: int, query: str, k: int = 3) -> list[dict]:
    rows = db.execute(text("SELECT title, content FROM documents WHERE tenant_id = :t"),
                      {"t": tenant_id}).mappings().all()
    chunks = [{"title": r["title"], "text": p.strip()}
              for r in rows for p in r["content"].split("\n\n") if p.strip()]
    if not chunks:
        return []
    docs = [Counter(_tokens(c["title"] + " " + c["text"])) for c in chunks]
    n = len(docs)
    df = Counter(t for d in docs for t in d)
    idf = {t: math.log((n + 1) / (c + 1)) + 1 for t, c in df.items()}

    def vec(counter):
        return {t: f * idf.get(t, 1.0) for t, f in counter.items()}

    def cos(a, b):
        dot = sum(v * b.get(t, 0.0) for t, v in a.items())
        na = math.sqrt(sum(v * v for v in a.values()))
        nb = math.sqrt(sum(v * v for v in b.values()))
        return dot / (na * nb) if na and nb else 0.0

    q = vec(Counter(_tokens(query)))
    scored = sorted(((cos(q, vec(d)), c) for d, c in zip(docs, chunks)), key=lambda x: -x[0])
    return [{"source": c["title"], "text": c["text"], "score": round(s, 3)} for s, c in scored[:k] if s > 0]
