"""LLM extraction: one structured-output call to Claude per page segment.

A single call (not an agent loop) keeps this step fast, cheap and measurable. The schema is enforced,
and the prompt forbids inventing values, so missing data comes back as null.

Auth decides the transport (see app/llm.py):
  oauth   -> Claude Agent SDK, one-shot call with no tools (primary)
  api_key -> Messages API via the anthropic SDK
"""
import base64
import logging
from functools import lru_cache
from pathlib import Path

import anthropic

from app import llm
from app.config import get_settings
from app.schemas import ExtractionResult

log = logging.getLogger(__name__)
PROMPTS = Path(__file__).resolve().parents[2] / "prompts"


class ExtractionRefusedError(RuntimeError):
    pass


@lru_cache
def _prompt(name: str) -> str:
    return (PROMPTS / name).read_text()


@lru_cache
def get_client() -> anthropic.Anthropic:
    s = get_settings()
    return anthropic.Anthropic(api_key=s.anthropic_api_key, max_retries=4)


def build_segment_text(pages: list[tuple[int, str]]) -> str:
    return "\n\n".join(f"[PAGE {n}]\n{t}" for n, t in pages)


def _extract_via_agent_sdk(text: str) -> ExtractionResult:
    s = get_settings()
    schema = llm.inline_refs(ExtractionResult.model_json_schema())
    output = llm.structured_call(_prompt("extraction.md"), f"<document>\n{text}\n</document>", schema,
                                 s.extraction_effort)
    return ExtractionResult.model_validate(output)


def extract_invoices(pages: list[tuple[int, str]], client: anthropic.Anthropic | None = None) -> ExtractionResult:
    """pages: (page_no, text) for one segment. Passing `client` forces the Messages API path (tests)."""
    s = get_settings()
    if not any(t.strip() for _, t in pages):
        return ExtractionResult(invoices=[])
    text = build_segment_text(pages)
    if client is None and llm.resolve_auth() == "oauth":
        result = _extract_via_agent_sdk(text)
    else:
        result = _extract_via_messages_api(text, client or get_client())
    # Default page range to the segment when the model did not say.
    for inv in result.invoices:
        inv.page_start = inv.page_start or pages[0][0]
        inv.page_end = inv.page_end or pages[-1][0]
    return result


def _extract_via_messages_api(text: str, client: anthropic.Anthropic) -> ExtractionResult:
    s = get_settings()
    response = client.messages.parse(
        model=s.extraction_model,
        max_tokens=16000,
        system=[{"type": "text", "text": _prompt("extraction.md"), "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": f"<document>\n{text}\n</document>"}],
        output_format=ExtractionResult,
        output_config={"effort": s.extraction_effort},
    )
    if response.stop_reason == "refusal":
        raise ExtractionRefusedError("Model declined to process this segment")
    if response.stop_reason == "max_tokens" or response.parsed_output is None:
        raise RuntimeError(f"Extraction incomplete (stop_reason={response.stop_reason})")
    return response.parsed_output


def transcribe_image(png: bytes, client: anthropic.Anthropic | None = None) -> str:
    """Vision fallback for pages where Tesseract confidence is too low (blurry photos, stamps, handwriting)."""
    if client is None and llm.resolve_auth() == "oauth":
        return llm.transcribe_call(png, _prompt("vision_transcribe.md"))
    s = get_settings()
    client = client or get_client()
    response = client.messages.create(
        model=s.extraction_model,
        max_tokens=16000,
        output_config={"effort": "low"},
        messages=[{
            "role": "user",
            "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                             "data": base64.b64encode(png).decode()}},
                {"type": "text", "text": _prompt("vision_transcribe.md")},
            ],
        }],
    )
    if response.stop_reason == "refusal":
        raise ExtractionRefusedError("Model declined to transcribe this page")
    return "".join(b.text for b in response.content if b.type == "text").strip()
