from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Article, ArticleStatus, PublishConfig
from app.schemas import ArticleCreate, ArticleUpdate, PublishConfigRead, PublishConfigUpdate


EDITABLE_STATUSES = {
    ArticleStatus.DRAFT_LOCAL.value,
    ArticleStatus.READY.value,
    ArticleStatus.FAILED.value,
    ArticleStatus.CANCELLED.value,
}


def get_article(db: Session, article_id: int) -> Article:
    article = db.get(Article, article_id)
    if not article:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="article not found")
    return article


def list_articles(
    db: Session,
    *,
    article_status: ArticleStatus | None = None,
    skip: int = 0,
    limit: int = 50,
) -> list[Article]:
    stmt: Select[tuple[Article]] = select(Article)
    if article_status is not None:
        stmt = stmt.where(Article.status == article_status.value)
    stmt = stmt.order_by(Article.created_at.desc()).offset(skip).limit(limit)
    return list(db.scalars(stmt))


def create_article(db: Session, payload: ArticleCreate) -> Article:
    article = Article(**payload.model_dump())
    article.status = ArticleStatus.DRAFT_LOCAL.value
    db.add(article)
    db.commit()
    db.refresh(article)
    return article


def update_article(db: Session, article_id: int, payload: ArticleUpdate) -> Article:
    article = get_article(db, article_id)
    if article.status not in EDITABLE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"article in status {article.status} cannot be edited",
        )

    update_data = payload.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(article, key, value)
    article.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(article)
    return article


def mark_ready(db: Session, article_id: int) -> Article:
    article = get_article(db, article_id)
    if article.status not in EDITABLE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"article in status {article.status} cannot be marked READY",
        )
    if not article.title or not article.content:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="title and content are required")
    if not article.cover_path and not article.thumb_media_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="cover_path or thumb_media_id is required before READY",
        )

    article.status = ArticleStatus.READY.value
    article.fail_reason = None
    article.error_code = None
    article.error_message = None
    article.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(article)
    return article


def cancel_article(db: Session, article_id: int) -> Article:
    article = get_article(db, article_id)
    if article.status in {ArticleStatus.PUBLISH_SUBMITTED.value, ArticleStatus.PUBLISHED.value}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"article in status {article.status} cannot be cancelled",
        )
    article.status = ArticleStatus.CANCELLED.value
    article.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(article)
    return article


def get_or_create_publish_config(db: Session) -> PublishConfig:
    config = db.get(PublishConfig, 1)
    if config:
        return config
    config = PublishConfig(
        id=1,
        publish_time=settings.default_publish_time,
        daily_publish_limit=settings.default_daily_publish_limit,
    )
    db.add(config)
    db.commit()
    db.refresh(config)
    return config


def update_publish_config(db: Session, payload: PublishConfigUpdate) -> PublishConfig:
    config = get_or_create_publish_config(db)
    update_data = payload.model_dump(exclude_unset=True)
    previous_app_id = config.app_id
    credentials_changed = False
    for key, value in update_data.items():
        if key == "app_secret" and value == "":
            value = None
        if key in {"app_id", "app_secret"} and getattr(config, key) != value:
            credentials_changed = True
        setattr(config, key, value)
    config.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(config)
    if credentials_changed:
        from app.wechat_client import wechat_client

        if previous_app_id:
            wechat_client.invalidate_token(previous_app_id)
        if config.app_id and config.app_id != previous_app_id:
            wechat_client.invalidate_token(config.app_id)
    return config


def serialize_publish_config(config: PublishConfig) -> PublishConfigRead:
    return PublishConfigRead(
        id=config.id,
        app_id=config.app_id,
        app_secret_set=bool(config.app_secret),
        auto_publish_enabled=config.auto_publish_enabled,
        publish_time=config.publish_time,
        daily_publish_limit=config.daily_publish_limit,
        selection_strategy=config.selection_strategy,
        random_delay_minutes=config.random_delay_minutes,
        continue_on_failure=config.continue_on_failure,
        created_at=config.created_at,
        updated_at=config.updated_at,
    )
