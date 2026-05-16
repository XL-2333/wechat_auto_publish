from __future__ import annotations

import enum
from datetime import date, datetime, timezone

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, func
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


class ArticleAnalytics(Base):
    """单篇文章某日累计数据(来自 getarticletotaldetail) — 区分到单篇 msgid"""

    __tablename__ = "article_analytics"
    __table_args__ = (UniqueConstraint("wechat_msgid", "ref_date", name="uq_article_analytics_msgid_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    wechat_msgid: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    article_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("articles.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    ref_date: Mapped[date] = mapped_column(Date(), nullable=False, index=True)
    title: Mapped[str | None] = mapped_column(String(256), nullable=True)
    content_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    publish_type: Mapped[int | None] = mapped_column(Integer, nullable=True)
    read_user: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    share_user: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    collection_user: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    comment_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    like_user: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    zaikan_user: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    read_finish_rate: Mapped[float | None] = mapped_column(Float(), nullable=True)
    read_delivery_rate: Mapped[float | None] = mapped_column(Float(), nullable=True)
    read_avg_activetime: Mapped[float | None] = mapped_column(Float(), nullable=True)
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


class BizSummary(Base):
    """整账号每日发表内容概况(来自 getbizsummary)"""

    __tablename__ = "biz_summary"
    __table_args__ = (UniqueConstraint("ref_date", name="uq_biz_summary_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    ref_date: Mapped[date] = mapped_column(Date(), nullable=False, index=True)
    read_user: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    share_user: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    zaikan_user: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    like_user: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    comment_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    collection_user: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    redirect_ori_page_user: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    send_page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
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


class BizReadSource(Base):
    """每日阅读来源拆解(来自 getbizsummary.read_user_source) — 公众号消息/聊天会话/朋友圈/主页/推荐/搜一搜/其他"""

    __tablename__ = "biz_read_sources"
    __table_args__ = (UniqueConstraint("ref_date", "scene_desc", name="uq_biz_read_sources_date_scene"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    ref_date: Mapped[date] = mapped_column(Date(), nullable=False, index=True)
    scene_desc: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    user_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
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


class UserGrowth(Base):
    """每日新增/取关(按渠道维度,来自 getusersummary)"""

    __tablename__ = "user_growth"
    __table_args__ = (UniqueConstraint("ref_date", "user_source", name="uq_user_growth_date_source"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    ref_date: Mapped[date] = mapped_column(Date(), nullable=False, index=True)
    user_source: Mapped[int] = mapped_column(Integer, nullable=False, default=0, index=True)
    new_user: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cancel_user: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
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


class UserCumulate(Base):
    """累计关注用户(来自 getusercumulate)"""

    __tablename__ = "user_cumulate"
    __table_args__ = (UniqueConstraint("ref_date", name="uq_user_cumulate_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    ref_date: Mapped[date] = mapped_column(Date(), nullable=False, index=True)
    cumulate_user: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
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
