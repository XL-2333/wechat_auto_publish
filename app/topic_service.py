from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.models import Article, ArticleStatus, Topic, TopicStatus
from app.schemas import TopicCreate, TopicUpdate


EDITABLE_FIELDS = {"title", "angle", "style", "keywords", "notes", "scheduled_date", "source"}


def get_topic(db: Session, topic_id: int) -> Topic:
    topic = db.get(Topic, topic_id)
    if not topic:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="topic not found")
    return topic


def list_topics(
    db: Session,
    *,
    topic_status: TopicStatus | None = None,
    skip: int = 0,
    limit: int = 50,
) -> list[Topic]:
    stmt: Select[tuple[Topic]] = select(Topic)
    if topic_status is not None:
        stmt = stmt.where(Topic.status == topic_status.value)
    stmt = stmt.order_by(Topic.scheduled_date.asc().nullslast(), Topic.created_at.desc()).offset(skip).limit(limit)
    return list(db.scalars(stmt))


def create_topic(db: Session, payload: TopicCreate) -> Topic:
    topic = Topic(**payload.model_dump())
    topic.status = TopicStatus.PENDING.value
    db.add(topic)
    db.commit()
    db.refresh(topic)
    return topic


def update_topic(db: Session, topic_id: int, payload: TopicUpdate) -> Topic:
    topic = get_topic(db, topic_id)
    update_data = payload.model_dump(exclude_unset=True)

    new_status = update_data.pop("status", None)
    for key, value in update_data.items():
        if key in EDITABLE_FIELDS:
            setattr(topic, key, value)

    if new_status is not None:
        _validate_transition(topic, new_status)
        topic.status = new_status.value if hasattr(new_status, "value") else new_status

    topic.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(topic)
    return topic


def link_article(db: Session, topic_id: int, article_id: int) -> Topic:
    topic = get_topic(db, topic_id)
    article = db.get(Article, article_id)
    if not article:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="article not found")

    if topic.status not in {TopicStatus.PENDING.value, TopicStatus.DRAFTING.value, TopicStatus.DRAFTED.value}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"topic in status {topic.status} cannot be linked to a new article",
        )

    topic.article_id = article.id
    topic.status = TopicStatus.DRAFTED.value
    topic.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(topic)
    return topic


def unlink_article(db: Session, topic_id: int) -> Topic:
    topic = get_topic(db, topic_id)
    topic.article_id = None
    if topic.status == TopicStatus.DRAFTED.value:
        topic.status = TopicStatus.PENDING.value
    topic.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(topic)
    return topic


def archive_topic(db: Session, topic_id: int) -> Topic:
    topic = get_topic(db, topic_id)
    topic.status = TopicStatus.ARCHIVED.value
    topic.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(topic)
    return topic


def sync_topic_status_from_article(db: Session, topic: Topic) -> None:
    if not topic.article_id:
        return
    article = db.get(Article, topic.article_id)
    if article is None:
        return
    if article.status == ArticleStatus.PUBLISHED.value and topic.status != TopicStatus.PUBLISHED.value:
        topic.status = TopicStatus.PUBLISHED.value
        topic.updated_at = datetime.now(timezone.utc)
        db.commit()


def _validate_transition(topic: Topic, new_status: TopicStatus | str) -> None:
    target = new_status.value if hasattr(new_status, "value") else str(new_status)
    current = topic.status

    allowed: dict[str, set[str]] = {
        TopicStatus.PENDING.value: {TopicStatus.DRAFTING.value, TopicStatus.ARCHIVED.value},
        TopicStatus.DRAFTING.value: {
            TopicStatus.PENDING.value,
            TopicStatus.DRAFTED.value,
            TopicStatus.ARCHIVED.value,
        },
        TopicStatus.DRAFTED.value: {
            TopicStatus.DRAFTING.value,
            TopicStatus.PUBLISHED.value,
            TopicStatus.ARCHIVED.value,
        },
        TopicStatus.PUBLISHED.value: {TopicStatus.ARCHIVED.value},
        TopicStatus.ARCHIVED.value: {TopicStatus.PENDING.value},
    }

    if target == current:
        return
    if target not in allowed.get(current, set()):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"cannot transition topic from {current} to {target}",
        )
