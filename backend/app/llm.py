"""Claude authentication and the Agent SDK call path.

Two auth modes:
  oauth    (primary)  CLAUDE_CODE_OAUTH_TOKEN. All Claude calls run through the Claude Agent SDK, whose
                      bundled Claude Code CLI accepts the token. The Messages API does not, so in this
                      mode extraction and vision also use the Agent SDK.
  api_key  (fallback) ANTHROPIC_API_KEY (or an ANTHROPIC_AUTH_TOKEN bearer token picked up by the SDK).
                      Extraction calls the Messages API directly; the agent uses the Agent SDK.
"""
import asyncio
import base64
import copy
import json
import os
import tempfile
from collections.abc import AsyncIterator
from typing import Any, Literal

from claude_agent_sdk import ClaudeAgentOptions, ResultMessage, query

from app.config import get_settings

AuthMode = Literal["oauth", "api_key"]


class LLMAuthError(RuntimeError):
    pass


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


async def run_structured(prompt: str | AsyncIterator[dict], options: ClaudeAgentOptions) -> tuple[Any, float | None]:
    """Run one Agent SDK query and return (structured_output, cost_usd)."""
    result: ResultMessage | None = None
    async for message in query(prompt=prompt, options=options):
        if isinstance(message, ResultMessage):
            result = message
    if result is None or result.is_error or result.subtype != "success":
        raise RuntimeError(f"Agent run failed: {getattr(result, 'subtype', 'no result')} {getattr(result, 'errors', '')}")
    output = result.structured_output
    if isinstance(output, str):
        output = json.loads(output)
    return output, result.total_cost_usd


def single_call_options(system_prompt: str, schema: dict | None, effort: str) -> ClaudeAgentOptions:
    """Options for a one-shot call (extraction, transcription): no tools, no settings, no agent loop."""
    s = get_settings()
    return ClaudeAgentOptions(
        system_prompt=system_prompt,
        model=s.extraction_model,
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


async def _image_prompt(png: bytes, text: str) -> AsyncIterator[dict]:
    yield {"type": "user", "message": {"role": "user", "content": [
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.b64encode(png).decode()}},
        {"type": "text", "text": text},
    ]}}


TRANSCRIPT_SCHEMA = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}


def structured_call(system_prompt: str, user_text: str, schema: dict, effort: str) -> Any:
    """Sync wrapper used by the pipeline threads."""
    return asyncio.run(run_structured(user_text, single_call_options(system_prompt, schema, effort)))[0]


def transcribe_call(png: bytes, instructions: str) -> str:
    opts = single_call_options("You transcribe scanned business documents.", TRANSCRIPT_SCHEMA, "low")
    out = asyncio.run(run_structured(_image_prompt(png, instructions), opts))[0]
    return out["text"].strip()
