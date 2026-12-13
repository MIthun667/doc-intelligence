import asyncio
import uuid

from arq import ArqRedis
from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_queue
from app.config import get_settings
from app.db import get_db
from app.models import DocStatus, Document, Invoice
from app.pipeline.ingest import CorruptFileError, UnsupportedFileError, inspect_bytes, store_bytes
from app.pipeline.page_images import NoPageImageError, render_page
from app.schemas import DocumentDetail, DocumentOut, DocumentResults, UploadResult

router = APIRouter(prefix="/api/documents", tags=["documents"])


@router.post("", response_model=list[UploadResult])
async def upload_documents(files: list[UploadFile] = File(...), db: Session = Depends(get_db),
                           queue: ArqRedis = Depends(get_queue)):
    s = get_settings()
    limit = s.max_upload_mb * 1024 * 1024
    results: list[UploadResult] = []
    for f in files:
        name = (f.filename or "upload").replace("\\", "/").split("/")[-1][:255]
        data = await f.read(limit + 1)
        if len(data) > limit:
            results.append(UploadResult(filename=name, error=f"File exceeds {s.max_upload_mb} MB"))
            continue
        try:
            info = inspect_bytes(data, name)
        except (UnsupportedFileError, CorruptFileError) as e:
            results.append(UploadResult(filename=name, error=str(e)))
            continue
        existing = db.scalar(select(Document).where(Document.sha256 == info.sha256))
        if existing:
            results.append(UploadResult(filename=name, duplicate=True, document=DocumentOut.model_validate(existing)))
            continue
        path = await asyncio.to_thread(store_bytes, data, s.storage_dir, name)
        doc = Document(filename=name, file_type=info.file_type, mime=info.mime, sha256=info.sha256,
                       storage_path=str(path), size_bytes=info.size_bytes)
        db.add(doc)
        db.commit()
        await queue.enqueue_job("process_document_task", str(doc.id))
        results.append(UploadResult(filename=name, document=DocumentOut.model_validate(doc)))
    return results


@router.get("", response_model=list[DocumentOut])
def list_documents(status: DocStatus | None = None, q: str | None = Query(None, max_length=200),
                   limit: int = Query(50, le=200), offset: int = 0, db: Session = Depends(get_db)):
    stmt = select(Document).order_by(Document.created_at.desc())
    if status:
        stmt = stmt.where(Document.status == status)
    if q:
        stmt = stmt.where(Document.filename.ilike(f"%{q}%"))
    return db.scalars(stmt.limit(limit).offset(offset)).all()


def _get_doc(db: Session, document_id: uuid.UUID) -> Document:
    doc = db.get(Document, document_id)
    if not doc:
        raise HTTPException(404, "Document not found")
    return doc


@router.get("/{document_id}", response_model=DocumentDetail)
def get_document(document_id: uuid.UUID, db: Session = Depends(get_db)):
    return _get_doc(db, document_id)


@router.get("/{document_id}/results", response_model=DocumentResults)
def get_results(document_id: uuid.UUID, db: Session = Depends(get_db)):
    doc = _get_doc(db, document_id)
    invoices = db.scalars(select(Invoice).where(Invoice.document_id == doc.id)
                          .options(selectinload(Invoice.line_items), selectinload(Invoice.issues),
                                   selectinload(Invoice.corrections))
                          .order_by(Invoice.page_start, Invoice.row_index)).all()
    return {"document": doc, "invoices": invoices}


@router.get("/{document_id}/pages/{page_no}/image", responses={200: {"content": {"image/jpeg": {}}}})
async def page_image(document_id: uuid.UUID, page_no: int, width: int = Query(1400, ge=100, le=2400),
                     db: Session = Depends(get_db)):
    """A page of the original document as JPEG, for the side-by-side preview."""
    doc = _get_doc(db, document_id)
    try:
        jpg = await asyncio.to_thread(render_page, doc.storage_path, doc.file_type, page_no, width, 82)
    except NoPageImageError as e:
        raise HTTPException(404, str(e)) from e
    except Exception as e:  # damaged file
        raise HTTPException(422, "This page can't be shown") from e
    return Response(jpg, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


@router.post("/{document_id}/reprocess", response_model=DocumentOut)
async def reprocess(document_id: uuid.UUID, db: Session = Depends(get_db), queue: ArqRedis = Depends(get_queue)):
    doc = _get_doc(db, document_id)
    if doc.status == DocStatus.processing:
        raise HTTPException(409, "Document is already processing")
    doc.status, doc.error, doc.progress = DocStatus.queued, None, 0.0
    db.commit()
    await queue.enqueue_job("process_document_task", str(doc.id))
    return doc


@router.post("/reprocess-failed", response_model=list[DocumentOut])
async def reprocess_failed(db: Session = Depends(get_db), queue: ArqRedis = Depends(get_queue)):
    docs = db.scalars(select(Document).where(Document.status == DocStatus.failed)).all()
    for doc in docs:
        doc.status, doc.error, doc.progress = DocStatus.queued, None, 0.0
    db.commit()
    for doc in docs:
        await queue.enqueue_job("process_document_task", str(doc.id))
    return docs
