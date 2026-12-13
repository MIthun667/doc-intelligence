"""arq background worker: OCR, LLM extraction and agent runs never block an API request.

Run:  arq app.worker.WorkerSettings
"""
import asyncio
import logging
import uuid
from datetime import datetime, timezone

from arq import Retry
from arq.connections import RedisSettings

from app.agent.verifier import resolve_flags, run_cross_check
from app.config import get_settings
from app.db import SessionLocal, init_db
from app.models import Job
from app.pipeline.ingest import CorruptFileError
from app.pipeline.runner import process_document

log = logging.getLogger(__name__)
MAX_TRIES = 3


async def process_document_task(ctx, document_id: str):
    try:
        cross_checks = await asyncio.to_thread(process_document, uuid.UUID(document_id), ctx["job_try"])
    except CorruptFileError:
        return  # permanent: retrying a corrupted file will not help
    except Exception as e:
        if ctx["job_try"] < MAX_TRIES:
            raise Retry(defer=10 * ctx["job_try"]) from e  # transient (API rate limit, DB blip): back off
        raise
    for cc_id in cross_checks:
        await ctx["redis"].enqueue_job("cross_check_task", str(cc_id))


async def cross_check_task(ctx, cross_check_id: str):
    await run_cross_check(uuid.UUID(cross_check_id))


async def resolve_flags_task(ctx, invoice_id: str):
    started = datetime.now(timezone.utc)
    with SessionLocal() as db:
        job = Job(kind="resolve_flags", stage=invoice_id, status="running")
        db.add(job)
        db.commit()
        job_id = job.id
    status, error = "succeeded", None
    try:
        result = await resolve_flags(uuid.UUID(invoice_id))
        log.info("resolve_flags %s: %s", invoice_id, result)
    except Exception as e:
        status, error = "failed", f"{type(e).__name__}: {e}"
        raise
    finally:
        with SessionLocal() as db:
            job = db.get(Job, job_id)
            job.status, job.error = status, error
            job.finished_at = datetime.now(timezone.utc)
            job.duration_ms = int((job.finished_at - started).total_seconds() * 1000)
            db.commit()


async def startup(ctx):
    logging.basicConfig(level=logging.INFO)
    init_db()


class WorkerSettings:
    functions = [process_document_task, cross_check_task, resolve_flags_task]
    on_startup = startup
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 8
    job_timeout = 60 * 60  # a 1000-page scanned PDF can take a while
    max_tries = MAX_TRIES
