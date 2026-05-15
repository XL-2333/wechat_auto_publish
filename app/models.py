from __future__ import annotations

import enum
from datetime import date, datetime, timezone

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ArticleStatus(str, enum.Enum):
    DRAFT_LOCAL = "DRAFT_LOCAL"
    READY = "READY"
    LOCKED = "LOCKED"
    WECHAT_DRAFT_CREATED = "WECHAT_DRAFT_CREATED"
    PUBLISH_SUBMITTED = "PUBLISH_SUBMITTED"
    PUBLISHED = "PUBLISHED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class TopicStatus(str, enum.Enum):
    PENDING = "PENDING"
    DRAFTING = "DRAFTING"
    DRAFTED = "DRAFTED"
    PUBLISHED = "PUBLISHED"
    ARCHIVED = "ARCHIVED"


class PublishAction(str, enum.Enum):
    UPLOAD_COVER = "UPLOAD_COVER"
    ADD_DRAFT = "ADD_DRAFT"
    SUBMIT_PUBLISH = "SUBMIT_PUBLISH"
    GET_PUBLISH_STATUS = "GET_PUBLISH_STATUS"
    AUTO_RUN = "AUTO_RUN"


class Article(Base):
    __tablename__ = "articles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    author: Mapped[str | None] = mapped_column(String(64), nullable=True)
    digest: Mapped[str | None] = mapped_column(String(512), nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_format: Mapped[str] = mapped_column(String(32), nullable=False, default="html")
    cover_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    thumb_media_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    show_cover_pic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    content_source_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    need_open_comment: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    only_fans_can_comment: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0, index=True)
    planned_publish_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=ArticleStatus.DRAFT_LOCAL.value,
        index=True,
    )
    media_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    publish_id: Mapped[str | None] = mapped_column(String(255), nullable=True, unique=True, index=True)
    article_id: Mapped[str | None] = mapped_column(String(255), nullable=True, unique=True, index=True)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    fail_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=func.now(),
    )

    logs: Mapped[list[PublishLog]] = relationship(
        "PublishLog",
        back_populates="article",
        cascade="all, delete-orphan",
    )


class PublishConfig(Base):
    __tablename__ = "publish_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    app_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    app_secret: Mapped[str | None] = mapped_column(String(255), nullable=True)
    auto_publish_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    publish_time: Mapped[str] = mapped_column(String(5), nullable=False, default="09:00")
    daily_publish_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    selection_strategy: Mapped[str] = mapped_column(String(32), nullable=False, default="priority")
    random_delay_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    continue_on_failure: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=func.now(),
    )


class PublishLog(Base):
    __tablename__ = "publish_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    article_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("articles.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    request_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    response_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    error_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
        index=True,
    )

    article: Mapped[Article | None] = relationship("Article", back_populates="logs")


class Topic(Base):
    __tablename__ = "topics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    angle: Mapped[str | None] = mapped_column(Text, nullable=True)
    style: Mapped[str | None] = mapped_column(String(64), nullable=True)
    keywords: Mapped[str | None] = mapped_column(String(512), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=TopicStatus.PENDING.value,
        index=True,
    )
    scheduled_date: Mapped[date | None] = mapped_column(Date(), nullable=True, index=True)
    article_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("articles.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    source: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=func.now(),
    )
