"""OAuth-first auth: mode resolution, the env handed to Claude Code, and routing of extraction/vision."""
import pytest

from app import llm
from app.config import get_settings
from app.pipeline import extract
from app.schemas import ExtractionResult


@pytest.fixture
def settings(monkeypatch):
    s = get_settings()
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    for name in ("llm_auth", "claude_code_oauth_token", "anthropic_api_key"):
        monkeypatch.setattr(s, name, getattr(s, name))
    s.llm_auth, s.claude_code_oauth_token, s.anthropic_api_key = "auto", None, None
    return s


def test_oauth_is_primary_when_both_are_set(settings):
    settings.claude_code_oauth_token, settings.anthropic_api_key = "oat-test", "sk-test"
    assert llm.resolve_auth() == "oauth"


def test_api_key_is_fallback(settings):
    settings.anthropic_api_key = "sk-test"
    assert llm.resolve_auth() == "api_key"


def test_bearer_token_env_counts_as_api_mode(settings, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "bearer")
    assert llm.resolve_auth() == "api_key"


def test_no_credentials_is_a_clear_error(settings):
    with pytest.raises(llm.LLMAuthError, match="CLAUDE_CODE_OAUTH_TOKEN"):
        llm.resolve_auth()


def test_forced_oauth_without_token_fails(settings):
    settings.llm_auth, settings.anthropic_api_key = "oauth", "sk-test"
    with pytest.raises(llm.LLMAuthError):
        llm.resolve_auth()


def test_forced_api_key_mode(settings):
    settings.llm_auth, settings.claude_code_oauth_token, settings.anthropic_api_key = "api_key", "oat", "sk"
    assert llm.resolve_auth() == "api_key"


def test_oauth_env_blanks_inherited_api_key(settings):
    settings.claude_code_oauth_token, settings.anthropic_api_key = "oat-test", "sk-test"
    assert llm.agent_env() == {"CLAUDE_CODE_OAUTH_TOKEN": "oat-test", "ANTHROPIC_API_KEY": ""}


def test_api_key_env(settings):
    settings.anthropic_api_key = "sk-test"
    assert llm.agent_env() == {"ANTHROPIC_API_KEY": "sk-test"}


def test_single_call_options_have_no_tools(settings):
    settings.claude_code_oauth_token = "oat-test"
    opts = llm.single_call_options("sys", {"type": "object"}, "low")
    assert opts.tools == [] and opts.setting_sources == [] and opts.env["CLAUDE_CODE_OAUTH_TOKEN"] == "oat-test"


def test_inline_refs_removes_defs():
    schema = llm.inline_refs(ExtractionResult.model_json_schema())
    assert "$defs" not in schema and "$ref" not in str(schema)
    assert "invoice_number" in str(schema) and "line_items" in str(schema)


def test_extraction_uses_agent_sdk_under_oauth(settings, monkeypatch):
    settings.claude_code_oauth_token = "oat-test"
    seen = {}

    def fake_structured_call(system, user, schema, effort, images=None, model=None):
        seen.update(system=system, user=user, schema=schema, effort=effort, images=images)
        return {"invoices": [{"invoice_number": "INV-9", "total": 12.5}]}

    monkeypatch.setattr(llm, "structured_call", fake_structured_call)
    monkeypatch.setattr(extract, "get_client", lambda: pytest.fail("Messages API must not be used under OAuth"))
    result = extract.extract_invoices([(2, "Invoice No: INV-9 Total 12.50")])
    inv = result.invoices[0]
    assert (inv.invoice_number, inv.total, inv.page_start, inv.page_end) == ("INV-9", 12.5, 2, 2)
    assert "[PAGE 2]" in seen["user"] and "never invent" in seen["system"].lower()


def test_vision_uses_agent_sdk_under_oauth(settings, monkeypatch):
    settings.claude_code_oauth_token = "oat-test"
    monkeypatch.setattr(llm, "transcribe_call", lambda png, instr: "Invoice No: X-1")
    monkeypatch.setattr(extract, "get_client", lambda: pytest.fail("Messages API must not be used under OAuth"))
    assert extract.transcribe_image(b"\x89PNG") == "Invoice No: X-1"


async def test_image_prompt_format():
    msgs = [m async for m in llm._image_prompt(b"png-bytes", "read it")]
    content = msgs[0]["message"]["content"]
    assert msgs[0]["type"] == "user" and content[0]["type"] == "image" and content[1]["text"] == "read it"
