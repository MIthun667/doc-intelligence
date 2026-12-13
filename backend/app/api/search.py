from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas import SearchHit, SearchMode
from app.search import search

router = APIRouter(prefix="/api", tags=["search"])


@router.get("/search", response_model=list[SearchHit])
def search_documents(q: str = Query(..., min_length=2, max_length=500), mode: SearchMode = "hybrid",
                     limit: int = Query(20, le=100), db: Session = Depends(get_db)):
    return search(db, q, mode, limit)
