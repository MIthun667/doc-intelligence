"""AI quality: how much the system trusts its own output, how often that trust was right, and the last
measured accuracy. Everything here is computed from the database, plus the latest evaluation report."""
import json
from collections import Counter, defaultdict
from pathlib import Path

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db import get_db
from app.models import AgentRun, Correction, Invoice
from app.pipeline.validate import KEY_FIELDS

router = APIRouter(prefix="/api/quality", tags=["ai quality"])
EVAL_RESULTS = Path(__file__).resolve().parents[2] / "eval" / "results_full" / "results.json"
FIELDS = ["invoice_number", "invoice_date", "supplier_name", "customer_name", "subtotal", "tax", "total", "currency"]
LABELS = ["agreed", "referee", "disputed", "single", "uncertain", "user"]
BLOCKING = {"low_confidence", "unverified"}


@router.get("")
def quality(db: Session = Depends(get_db)):
    invoices = db.scalars(select(Invoice).where(Invoice.source == "llm").options(selectinload(Invoice.issues))).all()
    n = len(invoices)
    auto = [i for i in invoices if not i.needs_review]

    # How each field was verified
    by_field: dict[str, Counter] = {f: Counter() for f in FIELDS}
    for inv in invoices:
        conf = inv.field_confidence or {}
        double_read = "disputes" in (inv.raw_extraction or {})  # read with double extraction
        for f in FIELDS:
            if f in conf:
                label = conf[f]
            elif double_read:
                label = "user"        # the label is removed when a person edits or approves a field
            else:
                label = "single_pass" # read before double extraction was switched on
            by_field[f][label] += 1
    verified = sum(by_field[f]["agreed"] + by_field[f]["referee"] for f in FIELDS)
    total_fields = sum(sum(c.values()) for c in by_field.values())

    # Why invoices go to review (only the reasons that actually block approval)
    reasons: Counter = Counter()
    for inv in invoices:
        if not inv.needs_review:
            continue
        seen = set()
        for x in inv.issues:
            if x.resolved:
                continue
            if x.severity == "error" or (x.rule in BLOCKING and (x.field is None or x.field in KEY_FIELDS)):
                key = x.rule
                if key not in seen:
                    reasons[key] += 1
                    seen.add(key)

    # Referee agent
    referee_runs = db.scalars(select(AgentRun).where(AgentRun.kind == "referee")).all()
    decisions = [d for r in referee_runs if r.output for d in r.output.get("decisions", [])]
    durations = [r.duration_ms for r in referee_runs if r.duration_ms]

    # People's corrections. A correction to a field the system had verified is an error that got through.
    corrections = db.scalars(select(Correction).where(Correction.source == "user", Correction.field != "review")).all()
    corr_by_field = Counter(c.field for c in corrections)
    escaped = 0
    for c in corrections:
        raw = db.get(Invoice, c.invoice_id)
        if raw and (raw.raw_extraction or {}).get("disputes") is not None and c.field not in (raw.raw_extraction or {}).get("disputes", {}):
            escaped += 1  # both readings had agreed on this field and a person still changed it

    # Auto-approval by day
    daily: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for inv in invoices:
        day = inv.created_at.date().isoformat()
        daily[day][1] += 1
        daily[day][0] += not inv.needs_review

    evaluation = None
    if EVAL_RESULTS.exists():
        s = json.loads(EVAL_RESULTS.read_text())["summary"]
        evaluation = {k: s.get(k) for k in (
            "run_at", "rescored_at", "documents", "invoices", "labelled_fields", "auto_approved_field_accuracy",
            "auto_approved_fields", "auto_approved_accuracy_95pct_lower_bound", "auto_approved_invoice_exact",
            "straight_through_rate", "overall_field_accuracy", "invented_values_on_absent_fields", "per_field_accuracy",
            "per_source_accuracy", "document_success_rate", "throughput_docs_per_minute", "seconds_per_document")}

    return {
        "invoices": n,
        "auto_approved": len(auto),
        "straight_through_rate": len(auto) / n if n else None,
        "verified_field_share": verified / total_fields if total_fields else None,
        "field_verification": {f: dict(c) for f, c in by_field.items()},
        "review_reasons": dict(reasons.most_common()),
        "referee": {
            "runs": len(referee_runs), "failed": sum(r.status == "failed" for r in referee_runs),
            "decisions": len(decisions), "sure": sum(bool(d.get("sure")) for d in decisions),
            "avg_seconds": round(sum(durations) / len(durations) / 1000, 1) if durations else None,
            "cost_usd": round(sum(r.cost_usd or 0 for r in referee_runs), 2),
        },
        "corrections": {"total": len(corrections), "by_field": dict(corr_by_field), "to_verified_fields": escaped},
        "daily": [{"day": d, "auto": a, "total": t} for d, (a, t) in sorted(daily.items())][-14:],
        "evaluation": evaluation,
    }
