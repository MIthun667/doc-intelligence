"""The verification agent, built on the Claude Agent SDK with the in-process MCP tools.

Used only where an open-ended, multi-step investigation is worth its cost:
  * cross-verification of PDF<->PDF and PDF<->spreadsheet records that share an invoice number
  * resolving invoices that failed validation
Built-in Claude Code tools (Bash, Write, Read...) are removed; the agent sees only our tools.
Authenticates with the Claude OAuth token when set (primary), otherwise the API key - see app/llm.py.
"""
import logging
import tempfile
import uuid
from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions

from app.agent.tools import READ_ONLY_TOOLS, TOOLS, build_server, tool_names
from app.config import get_settings
from app.db import SessionLocal
from app.llm import agent_env, run_structured
from app.models import CrossCheck, Invoice
from app.pipeline.compare import compare_records
from app.services import compare_skip, invoice_as_dict

log = logging.getLogger(__name__)
PROMPT = (Path(__file__).resolve().parents[2] / "prompts" / "verifier_agent.md").read_text()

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


def _options(tools, schema: dict) -> ClaudeAgentOptions:
    s = get_settings()
    return ClaudeAgentOptions(
        system_prompt=PROMPT,
        model=s.agent_model,
        mcp_servers={"docintel": build_server(tools)},
        tools=[],                          # no built-in Claude Code tools at all
        allowed_tools=tool_names(tools),   # pre-approve only our MCP tools
        permission_mode="dontAsk",         # headless: anything not pre-approved is denied
        setting_sources=[],                # ignore any local Claude Code settings on the host
        max_turns=s.agent_max_turns,
        cwd=tempfile.gettempdir(),
        output_format={"type": "json_schema", "schema": schema},
        env=agent_env(),                   # OAuth token (primary) or API key
    )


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
        output, cost = await run_structured(prompt, _options(READ_ONLY_TOOLS, CROSS_CHECK_SCHEMA))
    except Exception as e:
        with SessionLocal() as db:
            cc = db.get(CrossCheck, cross_check_id)
            cc.status, cc.agent_summary = "failed", f"{type(e).__name__}: {e}"
            db.commit()
        raise
    with SessionLocal() as db:
        cc = db.get(CrossCheck, cross_check_id)
        cc.status = "match" if output["verdict"] == "match" else output["verdict"]
        cc.agent_summary = output["summary"]
        by_field = {d["field"]: d for d in output.get("differences", [])}
        cc.diffs = [{**d, **{k: v for k, v in by_field.get(d["field"], {}).items() if k != "field"}} for d in diffs]
        cc.cost_usd = cost
        db.commit()
        return cc


async def resolve_flags(invoice_id: uuid.UUID) -> dict:
    prompt = (f"Invoice record {invoice_id} failed validation. Investigate each open issue using the source "
              f"pages and propose corrections only where the page clearly shows a different value.")
    output, cost = await run_structured(prompt, _options(TOOLS, RESOLVE_SCHEMA))
    return {**output, "cost_usd": cost}
