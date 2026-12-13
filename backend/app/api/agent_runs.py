import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import AgentRun, Document

router = APIRouter(prefix="/api/agent-runs", tags=["ai activity"])


class AgentRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    kind: str
    document_id: uuid.UUID | None
    invoice_id: uuid.UUID | None
    cross_check_id: uuid.UUID | None
    model: str | None
    status: str
    prompt: str
    output: dict | None
    tool_calls: list
    num_turns: int | None
    cost_usd: float | None
    duration_ms: int | None
    error: str | None
    started_at: datetime
    filename: str | None = None


class AgentStats(BaseModel):
    runs: int
    succeeded: int
    failed: int
    cost_usd: float
    avg_duration_ms: float | None
    tool_calls: int
    by_kind: dict[str, int]


@router.get("", response_model=list[AgentRunOut])
def list_runs(kind: str | None = None, invoice_id: uuid.UUID | None = None, document_id: uuid.UUID | None = None,
              cross_check_id: uuid.UUID | None = None, status: str | None = None, limit: int = Query(100, le=500),
              db: Session = Depends(get_db)):
    stmt = (select(AgentRun, Document.filename).outerjoin(Document, Document.id == AgentRun.document_id)
            .order_by(AgentRun.started_at.desc()))
    if kind:
        stmt = stmt.where(AgentRun.kind == kind)
    if invoice_id:
        stmt = stmt.where(AgentRun.invoice_id == invoice_id)
    if document_id:
        stmt = stmt.where(AgentRun.document_id == document_id)
    if cross_check_id:
        stmt = stmt.where(AgentRun.cross_check_id == cross_check_id)
    if status:
        stmt = stmt.where(AgentRun.status == status)
    out = []
    for run, filename in db.execute(stmt.limit(limit)).all():
        item = AgentRunOut.model_validate(run)
        item.filename = filename
        out.append(item)
    return out


@router.get("/stats", response_model=AgentStats)
def stats(db: Session = Depends(get_db)):
    rows = db.execute(select(AgentRun.kind, AgentRun.status, AgentRun.cost_usd, AgentRun.duration_ms, AgentRun.tool_calls)).all()
    durations = [r.duration_ms for r in rows if r.duration_ms]
    by_kind: dict[str, int] = {}
    for r in rows:
        by_kind[r.kind] = by_kind.get(r.kind, 0) + 1
    return AgentStats(runs=len(rows), succeeded=sum(r.status == "succeeded" for r in rows),
                      failed=sum(r.status == "failed" for r in rows), cost_usd=round(sum(r.cost_usd or 0 for r in rows), 4),
                      avg_duration_ms=sum(durations) / len(durations) if durations else None,
                      tool_calls=sum(len(r.tool_calls or []) for r in rows), by_kind=by_kind)


@router.get("/{run_id}", response_model=AgentRunOut)
def get_run(run_id: uuid.UUID, db: Session = Depends(get_db)):
    run = db.get(AgentRun, run_id)
    if not run:
        raise HTTPException(404)
    item = AgentRunOut.model_validate(run)
    doc = db.get(Document, run.document_id) if run.document_id else None
    item.filename = doc.filename if doc else None
    return item
