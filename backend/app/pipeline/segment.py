"""Split a long multi-invoice PDF into page ranges so each LLM call sees one (or a few) invoices.

Cheap heuristic: a page that shows a new invoice number starts a new segment. Segments are also
capped in size so a 1000-page PDF never becomes one giant request. The LLM still reports exact
page_start/page_end per invoice, so an imperfect split only costs a little extra context.
"""
import re
from dataclasses import dataclass

# The keyword must be followed by an explicit marker ("No", "Number", "#", ":"), otherwise a bare
# "INVOICE" heading would swallow the next line's "Invoice No: X" and hide the number.
INVOICE_NO_RES = [
    re.compile(r"(?:invoice|inv|bill|receipt)\s*(?:no\.?|number|num|#|id)\s*[:#.]?\s*([A-Z0-9][A-Z0-9\-/]{2,})",
               re.IGNORECASE),
    re.compile(r"(?:invoice|inv)\s*[:#]\s*([A-Z0-9][A-Z0-9\-/]{2,})", re.IGNORECASE),
]


@dataclass
class Segment:
    page_start: int
    page_end: int


def find_invoice_number(text: str) -> str | None:
    head = text[:3000]
    for pattern in INVOICE_NO_RES:
        for m in pattern.finditer(head):
            candidate = m.group(1)
            if any(ch.isdigit() for ch in candidate):
                return candidate.upper()
    return None


def segment_pages(pages: list[tuple[int, str]], max_pages: int = 8) -> list[Segment]:
    """pages: list of (page_no, text) in order."""
    segments: list[Segment] = []
    current_no: str | None = None
    start: int | None = None
    prev: int | None = None
    for page_no, text in pages:
        number = find_invoice_number(text)
        new_invoice = number is not None and number != current_no
        too_long = start is not None and page_no - start + 1 > max_pages
        if start is None:
            start = page_no
        elif new_invoice or too_long:
            segments.append(Segment(start, prev))
            start = page_no
        if number is not None:
            current_no = number
        prev = page_no
    if start is not None:
        segments.append(Segment(start, prev))
    return segments
