"""Keyword (Postgres full-text) and semantic (pgvector) search, plus a simple hybrid merge."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Chunk, Document, Page
from app.pipeline import embed


def _snippet(text: str, q: str, width: int = 240) -> str:
    i = text.lower().find(q.lower().split()[0]) if q.split() else -1
    start = max(0, i - width // 3) if i >= 0 else 0
    return " ".join(text[start:start + width].split())


def keyword_search(db: Session, q: str, limit: int = 20) -> list[dict]:
    tsq = func.websearch_to_tsquery("simple", q)
    rank = func.ts_rank(Page.tsv, tsq)
    stmt = (select(Page.document_id, Document.filename, Page.page_no, Page.text, rank.label("score"))
            .join(Document, Document.id == Page.document_id)
            .where(Page.tsv.op("@@")(tsq)).order_by(rank.desc()).limit(limit))
    return [{"document_id": r.document_id, "filename": r.filename, "page_no": r.page_no,
             "snippet": _snippet(r.text, q), "score": float(r.score)} for r in db.execute(stmt)]


def semantic_search(db: Session, q: str, limit: int = 20) -> list[dict]:
    vec = embed.embed([q])[0]
    dist = Chunk.embedding.cosine_distance(vec)
    stmt = (select(Chunk.document_id, Document.filename, Chunk.page_no, Chunk.text, dist.label("dist"))
            .join(Document, Document.id == Chunk.document_id).order_by(dist).limit(limit))
    return [{"document_id": r.document_id, "filename": r.filename, "page_no": r.page_no,
             "snippet": " ".join(r.text[:240].split()), "score": 1 - float(r.dist)} for r in db.execute(stmt)]


def hybrid_search(db: Session, q: str, limit: int = 20) -> list[dict]:
    """Reciprocal rank fusion of both result lists, keyed by (document, page)."""
    fused: dict[tuple, dict] = {}
    for results in (keyword_search(db, q, limit * 2), semantic_search(db, q, limit * 2)):
        for rank, hit in enumerate(results):
            key = (hit["document_id"], hit["page_no"])
            entry = fused.setdefault(key, {**hit, "score": 0.0})
            entry["score"] += 1 / (60 + rank)
    return sorted(fused.values(), key=lambda h: h["score"], reverse=True)[:limit]


def search(db: Session, q: str, mode: str = "hybrid", limit: int = 20) -> list[dict]:
    return {"keyword": keyword_search, "semantic": semantic_search, "hybrid": hybrid_search}[mode](db, q, limit)
