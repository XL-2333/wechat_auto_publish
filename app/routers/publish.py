from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import publish_service
from app.database import get_db
from app.schemas import PublishActionResponse, RunOnceResponse, SyncAllResponse


router = APIRouter(prefix="/api", tags=["publish"])


@router.post("/articles/{article_id}/create-wechat-draft", response_model=PublishActionResponse)
def create_wechat_draft(article_id: int, db: Session = Depends(get_db)) -> PublishActionResponse:
    article, response = publish_service.create_wechat_draft(db, article_id)
    return PublishActionResponse(article=article, wechat_response=response)


@router.post("/articles/{article_id}/publish", response_model=PublishActionResponse)
def publish_article(article_id: int, db: Session = Depends(get_db)) -> PublishActionResponse:
    article, response = publish_service.publish_article(db, article_id)
    return PublishActionResponse(article=article, wechat_response=response)


@router.post("/articles/{article_id}/sync-status", response_model=PublishActionResponse)
def sync_article_status(article_id: int, db: Session = Depends(get_db)) -> PublishActionResponse:
    article, response = publish_service.sync_article_status(db, article_id)
    return PublishActionResponse(article=article, wechat_response=response)


@router.post("/publish/run-once", response_model=RunOnceResponse)
def run_once(db: Session = Depends(get_db)) -> RunOnceResponse:
    return publish_service.run_once(db, respect_auto_enabled=False)


@router.post("/publish/sync-status", response_model=SyncAllResponse)
def sync_all_pending(db: Session = Depends(get_db)) -> SyncAllResponse:
    return publish_service.sync_all_pending(db)
