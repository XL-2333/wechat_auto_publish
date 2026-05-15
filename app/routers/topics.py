from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app import topic_service
from app.database import get_db
from app.models import TopicStatus
from app.schemas import TopicCreate, TopicRead, TopicUpdate


router = APIRouter(prefix="/api/topics", tags=["topics"])


@router.post("", response_model=TopicRead, status_code=201)
def create_topic(payload: TopicCreate, db: Session = Depends(get_db)) -> TopicRead:
    return topic_service.create_topic(db, payload)


@router.get("", response_model=list[TopicRead])
def list_topics(
    status_filter: TopicStatus | None = Query(default=None, alias="status"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[TopicRead]:
    return topic_service.list_topics(db, topic_status=status_filter, skip=skip, limit=limit)


@router.get("/{topic_id}", response_model=TopicRead)
def get_topic(topic_id: int, db: Session = Depends(get_db)) -> TopicRead:
    return topic_service.get_topic(db, topic_id)


@router.patch("/{topic_id}", response_model=TopicRead)
def update_topic(topic_id: int, payload: TopicUpdate, db: Session = Depends(get_db)) -> TopicRead:
    return topic_service.update_topic(db, topic_id, payload)


@router.post("/{topic_id}/link-article/{article_id}", response_model=TopicRead)
def link_article(topic_id: int, article_id: int, db: Session = Depends(get_db)) -> TopicRead:
    return topic_service.link_article(db, topic_id, article_id)


@router.post("/{topic_id}/unlink-article", response_model=TopicRead)
def unlink_article(topic_id: int, db: Session = Depends(get_db)) -> TopicRead:
    return topic_service.unlink_article(db, topic_id)


@router.post("/{topic_id}/archive", response_model=TopicRead)
def archive_topic(topic_id: int, db: Session = Depends(get_db)) -> TopicRead:
    return topic_service.archive_topic(db, topic_id)
