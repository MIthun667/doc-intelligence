"""The verification agent, built on the Claude Agent SDK with the in-process MCP tools.

Used only where an open-ended, multi-step investigation is worth its cost:
  * cross-verification of PDF<->PDF and PDF<->spreadsheet records that share an invoice number
  * resolving invoices that failed validation
Built-in Claude Code tools (Bash, Write, Read...) are removed; the agent sees only our tools.
Authenticates with the Claude OAuth token when set (primary), otherwise the API key - see app/llm.py.
"""
import asyncio
import logging
import tempfile
import uuid
from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions

from app.agent.tools import READ_ONLY_TOOLS, REFEREE_TOOLS, TOOLS, build_server, tool_names
from app.config import get_settings
from app.db import SessionLocal
from app.llm import AgentRunError, RunResult, agent_env, llm_slot, record_run, run_structured
from app.models import CrossCheck, Invoice
from app.pipeline.compare import compare_records
from app.services import compare_skip, invoice_as_dict

log = logging.getLogger(__name__)
PROMPTS = Path(__file__).resolve().parents[2] / "prompts"
PROMPT = (PROMPTS / "verifier_agent.md").read_text()
REFEREE_PROMPT = (PROMPTS / "referee_agent.md").read_text()

CROSS_CHECK_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["match", "mismatch", "inconclusive"]},
        "summary": {"type": "string"},
        "differences": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "field": {"type": "string"},
                "likely_cause": {"type": "string",
                                 "enum": ["extraction_error", "data_entry_error", "genuine_difference", "unknown"]},
                "explanation": {"type": "string"},
            },
            "required": ["field", "likely_cause", "explanation"],
        }},
    },
    "required": ["verdict", "summary", "differences"],
}

RESOLVE_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "document_is_wrong": {"type": "boolean",
                              "description": "True if the source document itself is inconsistent"},
        "corrections_proposed": {"type": "integer"},
    },
    "required": ["summary", "document_is_wrong", "corrections_proposed"],
}


REFEREE_SCHEMA = {
    "type": "object",
    "properties": {
        "decisions": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "field": {"type": "string"},
                "value": {"type": ["string", "null"], "description": "Exactly as printed; null if not on the page or unreadable"},
                "sure": {"type": "boolean", "description": "True only if you read the value clearly on the page image"},
                "evidence": {"type": "string", "description": "What you saw, quoted, and where on the page"},
            },
            "required": ["field", "value", "sure", "evidence"],
        }},
    },
    "required": ["decisions"],
}


def _options(tools, schema: dict, system_prompt: str = PROMPT, model: str | None = None,
             max_turns: int | None = None) -> ClaudeAgentOptions:
    s = get_settings()
    return ClaudeAgentOptions(
        system_prompt=system_prompt,
        model=model or s.agent_model,
        mcp_servers={"docintel": build_server(tools)},
        tools=[],                          # no built-in Claude Code tools at all
        allowed_tools=tool_names(tools),   # pre-approve only our MCP tools
        permission_mode="dontAsk",         # headless: anything not pre-approved is denied
        setting_sources=[],                # ignore any local Claude Code settings on the host
        max_turns=max_turns or s.agent_max_turns,
        max_budget_usd=s.agent_max_budget_usd,  # hard spending cap per run
        cwd=tempfile.gettempdir(),
        output_format={"type": "json_schema", "schema": schema},
        env=agent_env(),                   # OAuth token (primary) or API key
    )


async def _traced(kind: str, prompt: str, options: ClaudeAgentOptions, **ids) -> RunResult:
    """Run an agent and record it (success or failure) in the agent_runs table."""
    try:
        run = await run_structured(prompt, options)
    except AgentRunError as e:
        record_run(kind, prompt, options.model, e.partial, error=str(e), **ids)
        raise
    except Exception as e:
        record_run(kind, prompt, options.model, None, error=f"{type(e).__name__}: {e}", **ids)
        raise
    record_run(kind, prompt, options.model, run, **ids)
    return run


def referee(document_id: uuid.UUID, invoice_id: uuid.UUID, pages: tuple[int, int], disputes: dict[str, list],
            invoice_number: str | None) -> dict[str, dict]:
    """Settle fields the two extraction passes disagree on by looking at the original page.

    Runs synchronously (called from pipeline threads). Returns {field: {"value", "sure", "evidence"}}."""
    s = get_settings()
    lines = "\n".join(f"- {f}: reading A = {a!r}, reading B = {b!r}" for f, (a, b) in disputes.items())
    prompt = (f"Document {document_id}, pages {pages[0]}-{pages[1]}"
              f"{f', invoice {invoice_number}' if invoice_number else ''}.\n"
              f"Two independent readings of this invoice disagree on these fields:\n{lines}\n\n"
              f"Look at the original page and decide what is actually printed for each field.")
    opts = _options(REFEREE_TOOLS, REFEREE_SCHEMA, REFEREE_PROMPT, model=s.referee_model, max_turns=12)
    with llm_slot():
        run = asyncio.run(_traced("referee", prompt, opts, document_id=document_id, invoice_id=invoice_id))
    return {d["field"]: d for d in run.output.get("decisions", []) if d.get("field") in disputes}


async def run_cross_check(cross_check_id: uuid.UUID) -> CrossCheck:
    with SessionLocal() as db:
        cc = db.get(CrossCheck, cross_check_id)
        a, b = db.get(Invoice, cc.invoice_a_id), db.get(Invoice, cc.invoice_b_id)
        diffs = compare_records(invoice_as_dict(a), invoice_as_dict(b), skip=compare_skip(a, b))
        cc.diffs = diffs
        if not diffs:
            # Nothing to investigate: skip the agent entirely (no cost).
            cc.status, cc.agent_summary, cc.cost_usd = "match", "All fields agree.", 0.0
            db.commit()
            return cc
        db.commit()

    prompt = (f"Cross-verify invoice record {a.id} ({a.source}) against record {b.id} ({b.source}). "
              f"They share invoice number {a.invoice_number!r}. Explain every difference.")
    try:
        run = await _traced("cross_check", prompt, _options(READ_ONLY_TOOLS, CROSS_CHECK_SCHEMA),
                            document_id=a.document_id, invoice_id=a.id, cross_check_id=cross_check_id)
    except Exception as e:
        with SessionLocal() as db:
            cc = db.get(CrossCheck, cross_check_id)
            cc.status, cc.agent_summary = "failed", f"{type(e).__name__}: {e}"
            db.commit()
        raise
    output = run.output
    with SessionLocal() as db:
        cc = db.get(CrossCheck, cross_check_id)
        cc.status = "match" if output["verdict"] == "match" else output["verdict"]
        cc.agent_summary = output["summary"]
        by_field = {d["field"]: d for d in output.get("differences", [])}
        cc.diffs = [{**d, **{k: v for k, v in by_field.get(d["field"], {}).items() if k != "field"}} for d in diffs]
        cc.cost_usd = run.cost_usd
        db.commit()
        return cc


async def resolve_flags(invoice_id: uuid.UUID) -> dict:
    with SessionLocal() as db:
        inv = db.get(Invoice, invoice_id)
        document_id = inv.document_id if inv else None
    prompt = (f"Invoice record {invoice_id} failed validation. Investigate each open issue using the source "
              f"pages (view_page and zoom_page show the original) and propose corrections only where the page "
              f"clearly shows a different value.")
    run = await _traced("resolve", prompt, _options(TOOLS, RESOLVE_SCHEMA), document_id=document_id, invoice_id=invoice_id)
    return {**run.output, "cost_usd": run.cost_usd}
