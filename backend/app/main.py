import logging
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import agent_runs, crosscheck, documents, invoices, quality, search
from app.api.deps import require_api_key
from app.db import init_db

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if os.getenv("SKIP_DB_INIT") != "1":
        init_db()
    app.state.queue = None
    yield
    if app.state.queue is not None:
        await app.state.queue.aclose()


app = FastAPI(title="Document Intelligence API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:3001,http://localhost:3000").split(","),
    allow_methods=["*"], allow_headers=["*"],
)

secured = [Depends(require_api_key)]
for r in (documents.router, invoices.router, search.router, crosscheck.router, agent_runs.router, quality.router):
    app.include_router(r, dependencies=secured)


@app.get("/api/health")
def health():
    from app.llm import LLMAuthError, resolve_auth

    try:
        auth = resolve_auth()
    except LLMAuthError as e:
        return {"status": "degraded", "llm_auth": None, "detail": str(e)}
    return {"status": "ok", "llm_auth": auth}
