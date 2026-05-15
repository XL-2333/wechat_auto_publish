from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app import article_service
from app.database import get_db
from app.models import ArticleStatus
from app.schemas import ArticleCreate, ArticleRead, ArticleUpdate


router = APIRouter(prefix="/api/articles", tags=["articles"])


@router.post("", response_model=ArticleRead, status_code=201)
def create_article(payload: ArticleCreate, db: Session = Depends(get_db)) -> ArticleRead:
    return article_service.create_article(db, payload)


@router.put("/{article_id}", response_model=ArticleRead)
def update_article(article_id: int, payload: ArticleUpdate, db: Session = Depends(get_db)) -> ArticleRead:
    return article_service.update_article(db, article_id, payload)


@router.get("/{article_id}", response_model=ArticleRead)
def get_article(article_id: int, db: Session = Depends(get_db)) -> ArticleRead:
    return article_service.get_article(db, article_id)


@router.get("", response_model=list[ArticleRead])
def list_articles(
    status_filter: ArticleStatus | None = Query(default=None, alias="status"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[ArticleRead]:
    return article_service.list_articles(db, article_status=status_filter, skip=skip, limit=limit)


@router.post("/{article_id}/ready", response_model=ArticleRead)
def mark_article_ready(article_id: int, db: Session = Depends(get_db)) -> ArticleRead:
    return article_service.mark_ready(db, article_id)


@router.post("/{article_id}/cancel", response_model=ArticleRead)
def cancel_article(article_id: int, db: Session = Depends(get_db)) -> ArticleRead:
    return article_service.cancel_article(db, article_id)
