"""Orchestrates one document through the pipeline and records every stage in the jobs table.

Stages: text -> extract -> validate -> index -> link (find cross-check pairs).
Idempotent: reprocessing deletes the previous pages/invoices/chunks first.
"""
import logging
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal
from app.models import Chunk, DocStatus, Document, Invoice, Job, Page
from app.pipeline import consensus, embed, extract, ocr, page_images, pdf_text, segment, spreadsheet
from app.pipeline.ingest import CorruptFileError
from app.pipeline.validate import normalize_invoice_number
from app.services import add_line_items, cross_check_candidates, ensure_cross_check, revalidate, set_field, to_decimal

log = logging.getLogger(__name__)
EXTRACT_CONCURRENCY = 4
PAGE_COMMIT_BATCH = 25
MAX_IMAGES_PER_CALL = 4


class PipelineError(RuntimeError):
    pass


@contextmanager
def stage(db: Session, doc: Document, name: str, attempt: int):
    job = Job(document_id=doc.id, kind="process_document", stage=name, attempt=attempt)
    db.add(job)
    db.commit()
    t0 = time.perf_counter()
    try:
        yield job
        job.status = "succeeded"
    except Exception as e:
        job.status = "failed"
        job.error = f"{type(e).__name__}: {e}"
        raise
    finally:
        job.finished_at = datetime.now(timezone.utc)
        job.duration_ms = int((time.perf_counter() - t0) * 1000)
        db.commit()


def _set_progress(db: Session, doc: Document, value: float) -> None:
    doc.progress = round(min(max(value, 0.0), 1.0), 3)
    db.commit()


# ---------------- stage 1: text ----------------

def _ocr_or_vision(png: bytes) -> tuple[str, str, float | None]:
    """Returns (text, method, confidence). Falls back to Claude vision for low-confidence scans."""
    s = get_settings()
    result = None
    try:
        result = ocr.ocr_png_bytes(png)
        if result.confidence >= s.ocr_low_confidence and result.text:
            return result.text, "ocr", result.confidence
    except ocr.OcrUnavailableError:
        if not s.use_vision_fallback:
            raise
    if s.use_vision_fallback:
        return extract.transcribe_image(png), "vision", result.confidence if result else None
    return result.text, "ocr", result.confidence


def extract_text(db: Session, doc: Document) -> None:
    s = get_settings()
    path = doc.storage_path
    if doc.file_type == "pdf":
        doc.page_count = pdf_text.page_count(path)
        batch = 0
        for p in pdf_text.iter_pages(path, s.ocr_min_text_chars):
            if p.needs_ocr and p.image_png:
                text, method, conf = _ocr_or_vision(p.image_png)
            else:
                text, method, conf = p.text, "text_layer", None
            db.add(Page(document_id=doc.id, page_no=p.page_no, text=text, method=method, ocr_confidence=conf))
            batch += 1
            if batch % PAGE_COMMIT_BATCH == 0:
                _set_progress(db, doc, 0.5 * p.page_no / doc.page_count)
    elif doc.file_type == "image":
        n = 0
        for n, frame in ocr.iter_image_frames(path):
            text, method, conf = _ocr_or_vision(ocr.image_to_png_bytes(frame))
            db.add(Page(document_id=doc.id, page_no=n, text=text, method=method, ocr_confidence=conf))
        doc.page_count = n
    elif doc.file_type in ("csv", "xlsx", "xls"):
        sheets = spreadsheet.read_sheets(path, doc.file_type)
        doc.page_count = len(sheets)
        for i, sh in enumerate(sheets, 1):
            db.add(Page(document_id=doc.id, page_no=i, sheet_name=sh.name,
                        text=spreadsheet.sheet_to_text(sh), method="spreadsheet"))
    else:
        raise CorruptFileError(f"Unknown file type {doc.file_type}")
    db.commit()
    _set_progress(db, doc, 0.5)


# ---------------- stage 2: extract ----------------

def _store_llm_invoice(db: Session, doc: Document, inv_data, confidence: dict | None = None,
                       disputes: dict | None = None) -> Invoice:
    data = inv_data.model_dump()
    inv = Invoice(
        document_id=doc.id, source="llm", page_start=data["page_start"], page_end=data["page_end"],
        invoice_number=data["invoice_number"], invoice_number_norm=normalize_invoice_number(data["invoice_number"]),
        invoice_date=data["invoice_date"], supplier_name=data["supplier_name"], customer_name=data["customer_name"],
        subtotal=to_decimal(data["subtotal"]), tax=to_decimal(data["tax"]), total=to_decimal(data["total"]),
        currency=(data["currency"] or None) and data["currency"].upper(),
        field_confidence=confidence if confidence is not None else {f: "uncertain" for f in data["uncertain_fields"]},
        raw_extraction={**data, "disputes": disputes or {}},
    )
    add_line_items(inv, data["line_items"])
    db.add(inv)
    return inv


def extract_structured(db: Session, doc: Document) -> list[Invoice]:
    invoices: list[Invoice] = []
    if doc.file_type in ("csv", "xlsx", "xls"):
        for sh in spreadsheet.read_sheets(doc.storage_path, doc.file_type):
            for row in spreadsheet.extract_invoices(sh):
                v = row.values
                inv = Invoice(document_id=doc.id, source="spreadsheet", sheet_name=row.sheet_name,
                              row_index=row.row_index, invoice_number=v.get("invoice_number"),
                              invoice_number_norm=normalize_invoice_number(v.get("invoice_number")),
                              invoice_date=v.get("invoice_date"), supplier_name=v.get("supplier_name"),
                              customer_name=v.get("customer_name"), subtotal=v.get("subtotal"),
                              tax=v.get("tax"), total=v.get("total"),
                              currency=(v.get("currency") or None) and v["currency"].upper(),
                              raw_extraction={k: (str(x) if x is not None else None) for k, x in v.items()})
                db.add(inv)
                invoices.append(inv)
        db.commit()
        return invoices

    ordered = sorted(doc.pages, key=lambda p: p.page_no)
    scanned = {p.page_no for p in ordered if p.method in ("ocr", "vision")}
    pages = [(p.page_no, p.text) for p in ordered if p.text.strip() or p.page_no in scanned]
    segments = segment.segment_pages(pages)
    by_no = dict(pages)
    seg_pages = [[(n, by_no[n]) for n in range(sg.page_start, sg.page_end + 1) if n in by_no] for sg in segments]

    def scans_for(sp) -> list[tuple[int, bytes]]:
        """Page images for the scanned pages of a segment, so Claude can correct OCR errors."""
        out = []
        for n, _ in sp:
            if n in scanned and len(out) < MAX_IMAGES_PER_CALL:
                try:
                    out.append((n, page_images.render_page(doc.storage_path, doc.file_type, n)))
                except Exception as e:  # a missing image just means text-only extraction
                    log.warning("No image for page %s: %s", n, e)
        return out

    settings = get_settings()

    def read_segment(sp):
        """One pass, or two independent passes merged field by field (double extraction)."""
        imgs = scans_for(sp)
        if not settings.dual_extraction:
            first = extract.extract_invoices(sp, images=imgs)
            return [(inv, {f: consensus.UNCERTAIN for f in inv.uncertain_fields}, {}) for inv in first.invoices]
        with ThreadPoolExecutor(max_workers=2) as two:
            fa = two.submit(extract.extract_invoices, sp, None, imgs, settings.extraction_model)
            fb = two.submit(extract.extract_invoices, sp, None, imgs, settings.second_pass_model)
            first = fa.result()
            try:
                second = fb.result().invoices
            except Exception as e:  # second opinion unavailable: every field counts as a single reading
                log.warning("Second pass failed for pages %s-%s: %s", sp[0][0], sp[-1][0], e)
                second = []
        if not second:
            return [consensus.merge(inv, None) for inv in first.invoices]
        return [consensus.merge(a, b) if a is not None else consensus.merge(b, None)
                for a, b in consensus.pair(first.invoices, second)]

    def safe_extract(sp):
        try:
            return read_segment(sp), None
        except Exception as e:  # one bad segment must not sink a 1000-page document
            log.warning("Extraction failed for pages %s-%s: %s", sp[0][0], sp[-1][0], e)
            return None, f"pages {sp[0][0]}-{sp[-1][0]}: {type(e).__name__}: {e}"

    done, failures = 0, []
    with ThreadPoolExecutor(max_workers=EXTRACT_CONCURRENCY) as pool:
        for result, err in pool.map(safe_extract, seg_pages):
            if err:
                failures.append(err)
            else:
                for inv_data, confidence, disputes in result:
                    invoices.append(_store_llm_invoice(db, doc, inv_data, confidence, disputes))
            done += 1
            _set_progress(db, doc, 0.5 + 0.3 * done / max(1, len(seg_pages)))
    if failures and len(failures) == len(seg_pages):
        raise PipelineError("Extraction failed for every segment: " + "; ".join(failures[:3]))
    if failures:
        doc.error = "Partial extraction failure: " + "; ".join(failures[:10])
    db.commit()
    return invoices


# ---------------- stage 3: verify (referee) ----------------

REFEREE_CONCURRENCY = 3


def verify_disputes(db: Session, invoices: list[Invoice]) -> None:
    """Send fields the two passes disagreed on to the referee agent, which reads the original page."""
    from app.agent.verifier import referee

    todo = [i for i in invoices if i.source == "llm" and (i.raw_extraction or {}).get("disputes")]
    if not todo:
        return
    jobs = [(i.id, i.document_id, (i.page_start or 1, i.page_end or i.page_start or 1),
             i.raw_extraction["disputes"], i.invoice_number) for i in todo]

    def settle(job):
        inv_id, doc_id, pages, disputes, number = job
        try:
            return inv_id, referee(doc_id, inv_id, pages, disputes, number), None
        except Exception as e:
            log.warning("Referee failed for invoice %s: %s", inv_id, e)
            return inv_id, {}, str(e)

    with ThreadPoolExecutor(max_workers=REFEREE_CONCURRENCY) as pool:
        for inv_id, decisions, err in pool.map(settle, jobs):
            inv = db.get(Invoice, inv_id)
            conf = dict(inv.field_confidence or {})
            for field, d in decisions.items():
                if d.get("sure"):
                    set_field(inv, field, d.get("value"))
                    conf[field] = consensus.REFEREE
            inv.field_confidence = conf
            inv.raw_extraction = {**(inv.raw_extraction or {}), "referee": decisions, "referee_error": err}
    db.commit()


# ---------------- stage 4-6 ----------------

def validate_all(db: Session, invoices: list[Invoice]) -> None:
    for inv in invoices:
        db.refresh(inv)
        revalidate(db, inv)
    db.commit()


def index_chunks(db: Session, doc: Document) -> None:
    s = get_settings()
    rows: list[tuple[int, str]] = []
    for p in doc.pages:
        rows.extend((p.page_no, c) for c in embed.chunk_text(p.text, s.chunk_chars))
    for i in range(0, len(rows), 64):
        part = rows[i:i + 64]
        vectors = embed.embed([t for _, t in part])
        db.add_all(Chunk(document_id=doc.id, page_no=n, text=t, embedding=v) for (n, t), v in zip(part, vectors))
        db.commit()


def link_cross_checks(db: Session, invoices: list[Invoice]) -> list[uuid.UUID]:
    created = []
    for inv in invoices:
        for other in cross_check_candidates(db, inv):
            cc = ensure_cross_check(db, inv, other)
            if cc:
                db.flush()
                created.append(cc.id)
    db.commit()
    return created


def _reset(db: Session, doc: Document) -> None:
    for model in (Chunk, Invoice, Page):
        db.execute(delete(model).where(model.document_id == doc.id))
    doc.error = None
    doc.progress = 0.0
    db.commit()
    db.expire(doc)


def process_document(document_id: uuid.UUID, attempt: int = 1) -> list[uuid.UUID]:
    """Run the full pipeline. Returns the ids of new cross-checks for the worker to enqueue."""
    db = SessionLocal()
    try:
        doc = db.get(Document, document_id)
        if doc is None:
            raise PipelineError(f"Document {document_id} not found")
        _reset(db, doc)
        doc.status = DocStatus.processing
        db.commit()

        with stage(db, doc, "text", attempt):
            extract_text(db, doc)
        db.refresh(doc)
        with stage(db, doc, "extract", attempt):
            invoices = extract_structured(db, doc)
        if get_settings().dual_extraction and doc.file_type not in ("csv", "xlsx", "xls"):
            with stage(db, doc, "verify", attempt):
                verify_disputes(db, invoices)
        with stage(db, doc, "validate", attempt):
            validate_all(db, invoices)
        try:
            with stage(db, doc, "index", attempt):
                index_chunks(db, doc)
        except Exception:  # search indexing failing should not fail the document
            log.exception("Indexing failed for %s", doc.id)
        with stage(db, doc, "link", attempt):
            cross_checks = link_cross_checks(db, invoices)

        flagged = any(i.needs_review for i in invoices) or bool(doc.error)
        doc.status = DocStatus.needs_review if flagged else DocStatus.completed
        doc.progress = 1.0
        db.commit()
        return cross_checks
    except Exception as e:
        db.rollback()
        doc = db.get(Document, document_id)
        if doc is not None:
            doc.status = DocStatus.failed
            doc.error = f"{type(e).__name__}: {e}"
            db.commit()
        log.error("Processing failed for %s: %s", document_id, traceback.format_exc())
        raise
    finally:
        db.close()
