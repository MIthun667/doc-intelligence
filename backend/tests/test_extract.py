"""AI extraction with a mocked Anthropic client (no network, no cost). Live accuracy is measured in eval/."""
from types import SimpleNamespace

import pytest

from app.pipeline import extract
from app.schemas import ExtractedInvoice, ExtractionResult


class FakeMessages:
    def __init__(self, parsed, stop_reason="end_turn"):
        self.parsed, self.stop_reason, self.calls = parsed, stop_reason, []

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(parsed_output=self.parsed, stop_reason=self.stop_reason)


def client_returning(parsed, stop_reason="end_turn"):
    return SimpleNamespace(messages=FakeMessages(parsed, stop_reason))


def test_extraction_sends_schema_and_page_markers():
    parsed = ExtractionResult(invoices=[ExtractedInvoice(invoice_number="INV-1", total=10.0)])
    client = client_returning(parsed)
    result = extract.extract_invoices([(3, "Invoice INV-1"), (4, "Total 10")], client=client)
    call = client.messages.calls[0]
    assert call["output_format"] is ExtractionResult
    assert "[PAGE 3]" in call["messages"][0]["content"] and "[PAGE 4]" in call["messages"][0]["content"]
    assert (result.invoices[0].page_start, result.invoices[0].page_end) == (3, 4)


def test_missing_values_stay_null():
    parsed = ExtractionResult(invoices=[ExtractedInvoice(invoice_number="INV-1", uncertain_fields=["total"])])
    inv = extract.extract_invoices([(1, "x")], client=client_returning(parsed)).invoices[0]
    assert inv.total is None and inv.subtotal is None and inv.uncertain_fields == ["total"]


def test_refusal_raises():
    with pytest.raises(extract.ExtractionRefusedError):
        extract.extract_invoices([(1, "x")], client=client_returning(None, "refusal"))


def test_truncated_output_raises():
    with pytest.raises(RuntimeError):
        extract.extract_invoices([(1, "x")], client=client_returning(None, "max_tokens"))


def test_empty_text_skips_the_api():
    client = client_returning(None)
    assert extract.extract_invoices([(1, "   ")], client=client).invoices == []
    assert client.messages.calls == []


def test_prompt_forbids_invention():
    prompt = extract._prompt("extraction.md").lower()
    assert "never invent" in prompt and "return null" in prompt


def test_scanned_pages_are_sent_as_images_before_the_text():
    parsed = ExtractionResult(invoices=[ExtractedInvoice(invoice_number="R-1")])
    client = client_returning(parsed)
    extract.extract_invoices([(1, "R-1 tota1 9.0O")], client=client, images=[(1, b"\xff\xd8jpeg")])
    content = client.messages.calls[0]["messages"][0]["content"]
    assert content[0]["type"] == "image" and content[0]["source"]["media_type"] == "image/jpeg"
    assert content[-1]["type"] == "text" and "trust the image" in content[-1]["text"]


def test_prompt_resolves_dates_from_locale_and_limits_uncertainty():
    prompt = extract._prompt("extraction.md")
    assert "locale" in prompt and "simply absent" in prompt
