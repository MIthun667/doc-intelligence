"""Claude authentication, the Agent SDK call path, a concurrency limit and agent-run tracing.

Two auth modes:
  oauth    (primary)  CLAUDE_CODE_OAUTH_TOKEN. All Claude calls run through the Claude Agent SDK, whose bundled
                      Claude Code CLI accepts the token. The Messages API does not, so in this mode extraction
                      and vision also use the Agent SDK.
  api_key  (fallback) ANTHROPIC_API_KEY (or an ANTHROPIC_AUTH_TOKEN bearer token picked up by the SDK).
                      Extraction calls the Messages API directly; the agent uses the Agent SDK.
"""
import asyncio
import base64
import copy
import json
import os
import re
import tempfile
import threading
import time
from collections.abc import AsyncIterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Literal

from claude_agent_sdk import (
    AssistantMessage, ClaudeAgentOptions, ResultMessage, ToolResultBlock, ToolUseBlock, UserMessage, query,
)

from app.config import get_settings

AuthMode = Literal["oauth", "api_key"]


class LLMAuthError(RuntimeError):
    pass


# ---------------------------------------------------------------- auth

def resolve_auth() -> AuthMode:
    s = get_settings()
    has_token = bool(s.claude_code_oauth_token)
    has_key = bool(s.anthropic_api_key or os.getenv("ANTHROPIC_AUTH_TOKEN"))
    if s.llm_auth == "oauth":
        if not has_token:
            raise LLMAuthError("LLM_AUTH=oauth but CLAUDE_CODE_OAUTH_TOKEN is not set (run `claude setup-token`)")
        return "oauth"
    if s.llm_auth == "api_key":
        if not has_key:
            raise LLMAuthError("LLM_AUTH=api_key but ANTHROPIC_API_KEY is not set")
        return "api_key"
    if has_token:
        return "oauth"
    if has_key:
        return "api_key"
    raise LLMAuthError("No Claude credentials: set CLAUDE_CODE_OAUTH_TOKEN (primary) or ANTHROPIC_API_KEY in .env")


def agent_env() -> dict[str, str]:
    """Environment for the Claude Code CLI the Agent SDK starts.

    In OAuth mode the API key is blanked, because Claude Code prefers ANTHROPIC_API_KEY over an OAuth token
    and an inherited key would silently switch billing to the API account."""
    s = get_settings()
    if resolve_auth() == "oauth":
        return {"CLAUDE_CODE_OAUTH_TOKEN": s.claude_code_oauth_token, "ANTHROPIC_API_KEY": ""}
    return {"ANTHROPIC_API_KEY": s.anthropic_api_key} if s.anthropic_api_key else {}


# ---------------------------------------------------------------- concurrency

_slots: threading.BoundedSemaphore | None = None
_slots_lock = threading.Lock()


@contextmanager
def llm_slot():
    """Caps simultaneous Claude calls per worker process. Each OAuth call is a Claude Code subprocess, so an
    unbounded fan-out (8 jobs x 4 segments x 2 passes) would exhaust memory and hit rate limits."""
    global _slots
    with _slots_lock:
        if _slots is None:
            _slots = threading.BoundedSemaphore(max(1, get_settings().llm_max_concurrency))
    with _slots:
        yield


# ---------------------------------------------------------------- schemas / prompts

def inline_refs(schema: dict) -> dict:
    """Pydantic emits $defs/$ref; inline them so the schema is self-contained."""
    schema = copy.deepcopy(schema)
    defs = schema.pop("$defs", {})

    def walk(node):
        if isinstance(node, dict):
            if "$ref" in node:
                return walk(copy.deepcopy(defs[node["$ref"].split("/")[-1]]))
            return {k: walk(v) for k, v in node.items()}
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    return walk(schema)


def _media_type(img: bytes) -> str:
    return "image/png" if img.startswith(b"\x89PNG") else "image/jpeg"


async def _image_prompt(img: bytes | list[bytes], text: str) -> AsyncIterator[dict]:
    imgs = img if isinstance(img, list) else [img]
    blocks = [{"type": "image", "source": {"type": "base64", "media_type": _media_type(b),
                                           "data": base64.b64encode(b).decode()}} for b in imgs]
    yield {"type": "user", "message": {"role": "user", "content": [*blocks, {"type": "text", "text": text}]}}


# ---------------------------------------------------------------- running and tracing

@dataclass
class RunResult:
    output: Any
    cost_usd: float | None
    num_turns: int | None
    duration_ms: int
    tool_calls: list[dict] = field(default_factory=list)


def _preview(content: Any, limit: int = 600) -> str:
    """Short, readable version of a tool result for the trace (images become a placeholder)."""
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        parts = []
        for c in content:
            if isinstance(c, dict) and c.get("type") == "image":
                parts.append("[page image]")
            elif isinstance(c, dict):
                parts.append(str(c.get("text", "")))
            else:
                parts.append(str(c))
        text = " ".join(parts)
    else:
        text = json.dumps(content, default=str)
    text = re.sub(r"\[Image: source: [^\]]*\]", "", text).strip()  # internal temp paths are noise
    return text if len(text) <= limit else text[:limit] + "…"


class AgentRunError(RuntimeError):
    def __init__(self, message: str, partial: RunResult):
        super().__init__(message)
        self.partial = partial


async def run_structured(prompt: str | AsyncIterator[dict], options: ClaudeAgentOptions) -> RunResult:
    """Run one Agent SDK query; return its structured output plus a trace of every tool call."""
    t0 = time.perf_counter()
    calls: dict[str, dict] = {}
    order: list[str] = []
    result: ResultMessage | None = None
    async for message in query(prompt=prompt, options=options):
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, ToolUseBlock) and block.name != "StructuredOutput":  # SDK's own final step
                    calls[block.id] = {"tool": block.name.split("__")[-1], "input": block.input,
                                       "at_ms": int((time.perf_counter() - t0) * 1000)}
                    order.append(block.id)
        elif isinstance(message, UserMessage) and isinstance(message.content, list):
            for block in message.content:
                if isinstance(block, ToolResultBlock) and block.tool_use_id in calls:
                    calls[block.tool_use_id]["result"] = _preview(block.content)
                    calls[block.tool_use_id]["is_error"] = bool(block.is_error)
        elif isinstance(message, ResultMessage):
            result = message
    trace = [calls[i] for i in order]
    run = RunResult(output=None, cost_usd=getattr(result, "total_cost_usd", None), num_turns=getattr(result, "num_turns", None),
                    duration_ms=int((time.perf_counter() - t0) * 1000), tool_calls=trace)
    if result is None or result.is_error or result.subtype != "success":
        raise AgentRunError(f"Agent run failed: {getattr(result, 'subtype', 'no result')} {getattr(result, 'errors', '') or ''}".strip(), run)
    output = result.structured_output
    run.output = json.loads(output) if isinstance(output, str) else output
    return run


def record_run(kind: str, prompt: str, model: str | None, run: RunResult | None, error: str | None = None,
               document_id=None, invoice_id=None, cross_check_id=None):
    """Persist an agent run for the AI activity log. Never lets logging break the pipeline."""
    from app.db import SessionLocal
    from app.models import AgentRun

    try:
        with SessionLocal() as db:
            db.add(AgentRun(
                kind=kind, document_id=document_id, invoice_id=invoice_id, cross_check_id=cross_check_id, model=model,
                status="failed" if error else "succeeded", prompt=prompt[:4000],
                output=run.output if run and not error else None, tool_calls=run.tool_calls if run else [],
                num_turns=run.num_turns if run else None, cost_usd=run.cost_usd if run else None,
                duration_ms=run.duration_ms if run else None, error=error))
            db.commit()
    except Exception:  # pragma: no cover - logging must not fail the caller
        import logging
        logging.getLogger(__name__).exception("Could not record agent run")


# ---------------------------------------------------------------- one-shot calls (extraction, transcription)

def single_call_options(system_prompt: str, schema: dict | None, effort: str, model: str | None = None) -> ClaudeAgentOptions:
    """Options for a one-shot call: no tools, no settings, no agent loop."""
    s = get_settings()
    return ClaudeAgentOptions(
        system_prompt=system_prompt,
        model=model or s.extraction_model,
        tools=[],
        allowed_tools=[],
        permission_mode="dontAsk",
        setting_sources=[],
        max_turns=3,  # room for a structured-output retry
        effort=effort,
        cwd=tempfile.gettempdir(),
        output_format={"type": "json_schema", "schema": schema} if schema else None,
        env=agent_env(),
    )


TRANSCRIPT_SCHEMA = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}


def structured_call(system_prompt: str, user_text: str, schema: dict, effort: str,
                    images: list[bytes] | None = None, model: str | None = None) -> Any:
    """Sync wrapper used by the pipeline threads. Images, if any, are sent before the text."""
    prompt = _image_prompt(images, user_text) if images else user_text
    with llm_slot():
        return asyncio.run(run_structured(prompt, single_call_options(system_prompt, schema, effort, model))).output


def transcribe_call(png: bytes, instructions: str) -> str:
    opts = single_call_options("You transcribe scanned business documents.", TRANSCRIPT_SCHEMA, "low")
    with llm_slot():
        out = asyncio.run(run_structured(_image_prompt(png, instructions), opts)).output
    return out["text"].strip()
