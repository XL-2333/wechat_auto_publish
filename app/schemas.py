from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models import ArticleStatus, TopicStatus


ContentFormat = Literal["html", "markdown"]
SelectionStrategy = Literal["priority", "fifo"]


class ArticleBase(BaseModel):
    title: str = Field(..., min_length=1, max_length=128)
    author: str | None = Field(default=None, max_length=64)
    digest: str | None = Field(default=None, max_length=512)
    content: str = Field(..., min_length=1)
    content_format: ContentFormat = "html"
    cover_path: str | None = Field(default=None, max_length=1024)
    thumb_media_id: str | None = Field(default=None, max_length=255)
    show_cover_pic: bool = True
    content_source_url: str | None = Field(default=None, max_length=1024)
    need_open_comment: bool = False
    only_fans_can_comment: bool = False
    priority: int = 0
    planned_publish_time: datetime | None = None

    @field_validator("title", "author", "digest", "cover_path", "thumb_media_id", "content_source_url")
    @classmethod
    def strip_optional_strings(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class ArticleCreate(ArticleBase):
    pass


class ArticleUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=128)
    author: str | None = Field(default=None, max_length=64)
    digest: str | None = Field(default=None, max_length=512)
    content: str | None = Field(default=None, min_length=1)
    content_format: ContentFormat | None = None
    cover_path: str | None = Field(default=None, max_length=1024)
    thumb_media_id: str | None = Field(default=None, max_length=255)
    show_cover_pic: bool | None = None
    content_source_url: str | None = Field(default=None, max_length=1024)
    need_open_comment: bool | None = None
    only_fans_can_comment: bool | None = None
    priority: int | None = None
    planned_publish_time: datetime | None = None

    @field_validator("title", "author", "digest", "cover_path", "thumb_media_id", "content_source_url")
    @classmethod
    def strip_optional_strings(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class ArticleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    author: str | None
    digest: str | None
    content: str
    content_format: str
    cover_path: str | None
    thumb_media_id: str | None
    show_cover_pic: bool
    content_source_url: str | None
    need_open_comment: bool
    only_fans_can_comment: bool
    priority: int
    planned_publish_time: datetime | None
    status: ArticleStatus
    media_id: str | None
    publish_id: str | None
    article_id: str | None
    locked_at: datetime | None
    fail_reason: str | None
    error_code: int | None
    error_message: str | None
    published_at: datetime | None
    created_at: datetime
    updated_at: datetime


class PublishConfigUpdate(BaseModel):
    app_id: str | None = Field(default=None, max_length=128)
    app_secret: str | None = Field(default=None, max_length=255)
    auto_publish_enabled: bool | None = None
    publish_time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    daily_publish_limit: int | None = Field(default=None, ge=1, le=50)
    selection_strategy: SelectionStrategy | None = None
    random_delay_minutes: int | None = Field(default=None, ge=0, le=720)
    continue_on_failure: bool | None = None

    @field_validator("app_id", "app_secret")
    @classmethod
    def strip_secret_fields(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip()

    @field_validator("publish_time")
    @classmethod
    def validate_publish_time(cls, value: str | None) -> str | None:
        if value is None:
            return None
        hour, minute = value.split(":")
        hour_i = int(hour)
        minute_i = int(minute)
        if not (0 <= hour_i <= 23 and 0 <= minute_i <= 59):
            raise ValueError("publish_time must be a valid HH:MM time")
        return value


class PublishConfigRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    app_id: str | None
    app_secret_set: bool
    auto_publish_enabled: bool
    publish_time: str
    daily_publish_limit: int
    selection_strategy: str
    random_delay_minutes: int
    continue_on_failure: bool
    created_at: datetime
    updated_at: datetime


class PublishLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    article_id: int | None
    action: str
    request_summary: str | None
    response_summary: str | None
    success: bool
    error_code: int | None
    error_message: str | None
    created_at: datetime


class PublishActionResponse(BaseModel):
    article: ArticleRead
    wechat_response: dict[str, Any] | None = None


class RunOnceResponse(BaseModel):
    skipped: bool = False
    reason: str | None = None
    selected: int = 0
    submitted: int = 0
    failed: int = 0
    articles: list[ArticleRead] = Field(default_factory=list)


class SyncAllResponse(BaseModel):
    synced: int
    published: int
    failed: int
    articles: list[ArticleRead]


class AgentGeneratedArticle(BaseModel):
    title: str = Field(..., min_length=1, max_length=128)
    author: str = Field(default="Codex Agent", min_length=1, max_length=64)
    digest: str = Field(..., min_length=1, max_length=512)
    content: str = Field(..., min_length=1)
    content_format: Literal["html"] = "html"
    cover_title: str = Field(..., min_length=1, max_length=36)
    cover_subtitle: str = Field(..., min_length=1, max_length=64)
    cover_prompt: str = Field(..., min_length=1, max_length=500)
    source_summary: str = Field(..., min_length=1, max_length=1000)
    risk_notes: list[str] = Field(default_factory=list)


class AgentRunRequest(BaseModel):
    topic: str = Field(default="AI 工具如何提升电商客服效率", min_length=1, max_length=120)
    writing_style: str = Field(
        default="面向中小商家的实用分析风格，结构清晰，避免夸张营销语。",
        min_length=1,
        max_length=500,
    )
    material: dict[str, Any] | None = None
    auto_mark_ready: bool = False
    priority: int = 0


class AgentRunResponse(BaseModel):
    article: ArticleRead
    generated: AgentGeneratedArticle
    cover_path: str
    prompt_path: str
    output_path: str
    raw_output_path: str


class TopicBase(BaseModel):
    title: str = Field(..., min_length=1, max_length=256)
    angle: str | None = Field(default=None, max_length=4000)
    style: str | None = Field(default=None, max_length=64)
    keywords: str | None = Field(default=None, max_length=512)
    notes: str | None = Field(default=None, max_length=4000)
    scheduled_date: date | None = None
    source: str | None = Field(default=None, max_length=64)

    @field_validator("title", "angle", "style", "keywords", "notes", "source")
    @classmethod
    def strip_optional_strings(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class TopicCreate(TopicBase):
    pass


class TopicUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=256)
    angle: str | None = Field(default=None, max_length=4000)
    style: str | None = Field(default=None, max_length=64)
    keywords: str | None = Field(default=None, max_length=512)
    notes: str | None = Field(default=None, max_length=4000)
    scheduled_date: date | None = None
    source: str | None = Field(default=None, max_length=64)
    status: TopicStatus | None = None

    @field_validator("title", "angle", "style", "keywords", "notes", "source")
    @classmethod
    def strip_optional_strings(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class TopicRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    angle: str | None
    style: str | None
    keywords: str | None
    notes: str | None
    status: TopicStatus
    scheduled_date: date | None
    article_id: int | None
    source: str | None
    created_at: datetime
    updated_at: datetime
