from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.article_service import get_article, get_or_create_publish_config
from app.config import settings
from app.models import Article, ArticleStatus, PublishAction, PublishConfig, PublishLog
from app.schemas import RunOnceResponse, SyncAllResponse
from app.utils.logger import safe_json_summary
from app.wechat_client import WechatAPIError, wechat_client


TERMINAL_PUBLISH_STATUSES = {
    ArticleStatus.PUBLISHED.value,
    ArticleStatus.FAILED.value,
    ArticleStatus.CANCELLED.value,
}

PUBLISH_STATUS_TEXT = {
    0: "success",
    1: "publishing",
    2: "originality review failed",
    3: "general publish failure",
    4: "platform review rejected",
    5: "all articles were deleted by user after success",
    6: "all articles were blocked by system after success",
}


def create_wechat_draft(db: Session, article_id: int) -> tuple[Article, dict | None]:
    article = get_article(db, article_id)
    if article.publish_id or article.status in {ArticleStatus.PUBLISH_SUBMITTED.value, ArticleStatus.PUBLISHED.value}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="article has already been submitted")
    if article.status == ArticleStatus.LOCKED.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="article is currently locked")
    if article.media_id:
        article.status = ArticleStatus.WECHAT_DRAFT_CREATED.value
        db.commit()
        db.refresh(article)
        return article, None

    config = _get_valid_config(db)
    article.status = ArticleStatus.LOCKED.value
    article.locked_at = _now_utc()
    article.updated_at = _now_utc()
    db.commit()
    db.refresh(article)

    try:
        _ensure_cover_uploaded(db, config, article)
        response = _add_draft(db, config, article)
        db.refresh(article)
        return article, response
    except WechatAPIError as exc:
        _mark_failed(db, article, exc)
        raise _to_http_exception(exc) from exc


def publish_article(db: Session, article_id: int) -> tuple[Article, dict | None]:
    article = get_article(db, article_id)
    if article.status == ArticleStatus.PUBLISHED.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="article is already published")
    if article.status == ArticleStatus.PUBLISH_SUBMITTED.value or article.publish_id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="article has already been submitted")
    if article.status == ArticleStatus.LOCKED.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="article is currently locked")

    config = _get_valid_config(db)
    article.status = ArticleStatus.LOCKED.value
    article.locked_at = _now_utc()
    article.updated_at = _now_utc()
    db.commit()
    db.refresh(article)

    try:
        _submit_locked_article(db, config, article)
        db.refresh(article)
        return article, {"publish_id": article.publish_id}
    except WechatAPIError as exc:
        _mark_failed(db, article, exc)
        raise _to_http_exception(exc) from exc


def sync_article_status(db: Session, article_id: int) -> tuple[Article, dict]:
    article = get_article(db, article_id)
    if not article.publish_id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="article has no publish_id")

    config = _get_valid_config(db)
    try:
        response = _get_publish_status(db, config, article)
        _apply_publish_status(db, article, response)
        db.refresh(article)
        return article, response
    except WechatAPIError as exc:
        article.error_code = exc.error_code
        article.error_message = exc.error_message
        article.fail_reason = exc.error_message
        article.updated_at = _now_utc()
        db.commit()
        raise _to_http_exception(exc) from exc


def sync_all_pending(db: Session) -> SyncAllResponse:
    articles = list(
        db.scalars(
            select(Article)
            .where(Article.status == ArticleStatus.PUBLISH_SUBMITTED.value)
            .where(Article.publish_id.is_not(None))
            .order_by(Article.updated_at.asc())
        )
    )
    synced = 0
    published = 0
    failed = 0
    result_articles: list[Article] = []
    for article in articles:
        try:
            response = _get_publish_status(db, _get_valid_config(db), article)
            _apply_publish_status(db, article, response)
            synced += 1
            if article.status == ArticleStatus.PUBLISHED.value:
                published += 1
            elif article.status == ArticleStatus.FAILED.value:
                failed += 1
            result_articles.append(article)
        except WechatAPIError as exc:
            article.error_code = exc.error_code
            article.error_message = exc.error_message
            article.fail_reason = exc.error_message
            article.status = ArticleStatus.FAILED.value
            article.updated_at = _now_utc()
            db.commit()
            failed += 1
            result_articles.append(article)
    return SyncAllResponse(synced=synced, published=published, failed=failed, articles=result_articles)


def run_once(db: Session, *, respect_auto_enabled: bool = False) -> RunOnceResponse:
    config = get_or_create_publish_config(db)
    if respect_auto_enabled and not config.auto_publish_enabled:
        return RunOnceResponse(skipped=True, reason="auto_publish_enabled is false")
    _validate_config(config)

    submitted_today = count_submit_success_today(db)
    remaining = config.daily_publish_limit - submitted_today
    if remaining <= 0:
        return RunOnceResponse(skipped=True, reason="daily_publish_limit reached")

    candidates = _select_ready_articles(db, config, remaining)
    response = RunOnceResponse(selected=len(candidates))
    for article in candidates:
        article.status = ArticleStatus.LOCKED.value
        article.locked_at = _now_utc()
        article.updated_at = _now_utc()
        db.commit()
        db.refresh(article)
        try:
            _submit_locked_article(db, config, article)
            response.submitted += 1
        except WechatAPIError as exc:
            _mark_failed(db, article, exc)
            response.failed += 1
            if not config.continue_on_failure:
                break
        db.refresh(article)
        response.articles.append(article)
    return response


def count_submit_success_today(db: Session) -> int:
    start_utc, end_utc = _local_day_bounds()
    return int(
        db.scalar(
            select(func.count(PublishLog.id))
            .where(PublishLog.action == PublishAction.SUBMIT_PUBLISH.value)
            .where(PublishLog.success.is_(True))
            .where(and_(PublishLog.created_at >= start_utc, PublishLog.created_at < end_utc))
        )
        or 0
    )


def has_auto_run_today(db: Session) -> bool:
    start_utc, end_utc = _local_day_bounds()
    return bool(
        db.scalar(
            select(func.count(PublishLog.id))
            .where(PublishLog.action == PublishAction.AUTO_RUN.value)
            .where(and_(PublishLog.created_at >= start_utc, PublishLog.created_at < end_utc))
        )
        or 0
    )


def record_auto_run(db: Session, result: RunOnceResponse) -> None:
    summary = {
        "selected": result.selected,
        "submitted": result.submitted,
        "failed": result.failed,
        "skipped": result.skipped,
        "reason": result.reason,
    }
    db.add(
        PublishLog(
            article_id=None,
            action=PublishAction.AUTO_RUN.value,
            request_summary=safe_json_summary({"trigger": "auto_publish_tick"}),
            response_summary=safe_json_summary(summary),
            success=result.failed == 0 and not result.skipped,
        )
    )
    db.commit()


def _submit_locked_article(db: Session, config: PublishConfig, article: Article) -> None:
    if article.publish_id:
        raise WechatAPIError(None, "article already has publish_id")
    if not article.media_id:
        _ensure_cover_uploaded(db, config, article)
        _add_draft(db, config, article)
    _submit_publish(db, config, article)


def _ensure_cover_uploaded(db: Session, config: PublishConfig, article: Article) -> None:
    if article.thumb_media_id:
        return
    if not article.cover_path:
        raise WechatAPIError(None, "cover_path or thumb_media_id is required")

    request_summary = {
        "endpoint": "/cgi-bin/material/add_material",
        "type": "image",
        "article_id": article.id,
        "cover_path": article.cover_path,
    }
    try:
        response = wechat_client.upload_cover_image(config.app_id or "", config.app_secret or "", article.cover_path)
        _record_log(db, article.id, PublishAction.UPLOAD_COVER, request_summary, response, True)
    except WechatAPIError as exc:
        _record_log(db, article.id, PublishAction.UPLOAD_COVER, request_summary, exc.response, False, exc)
        raise
    article.thumb_media_id = response["media_id"]
    article.updated_at = _now_utc()
    db.commit()
    db.refresh(article)


def _add_draft(db: Session, config: PublishConfig, article: Article) -> dict:
    request_summary = {
        "endpoint": "/cgi-bin/draft/add",
        "article_id": article.id,
        "title": article.title,
        "thumb_media_id_set": bool(article.thumb_media_id),
    }
    try:
        response = wechat_client.add_draft(config.app_id or "", config.app_secret or "", article)
        _record_log(db, article.id, PublishAction.ADD_DRAFT, request_summary, response, True)
    except WechatAPIError as exc:
        _record_log(db, article.id, PublishAction.ADD_DRAFT, request_summary, exc.response, False, exc)
        raise
    article.media_id = response["media_id"]
    article.status = ArticleStatus.WECHAT_DRAFT_CREATED.value
    article.locked_at = None
    article.updated_at = _now_utc()
    db.commit()
    db.refresh(article)
    return response


def _submit_publish(db: Session, config: PublishConfig, article: Article) -> dict:
    if not article.media_id:
        raise WechatAPIError(None, "media_id is required before submit_publish")
    request_summary = {
        "endpoint": "/cgi-bin/freepublish/submit",
        "article_id": article.id,
        "media_id": article.media_id,
    }
    try:
        response = wechat_client.submit_publish(config.app_id or "", config.app_secret or "", article.media_id)
        _record_log(db, article.id, PublishAction.SUBMIT_PUBLISH, request_summary, response, True)
    except WechatAPIError as exc:
        _record_log(db, article.id, PublishAction.SUBMIT_PUBLISH, request_summary, exc.response, False, exc)
        raise
    article.publish_id = response["publish_id"]
    article.status = ArticleStatus.PUBLISH_SUBMITTED.value
    article.locked_at = None
    article.fail_reason = None
    article.error_code = None
    article.error_message = None
    article.updated_at = _now_utc()
    db.commit()
    db.refresh(article)
    return response


def _get_publish_status(db: Session, config: PublishConfig, article: Article) -> dict:
    request_summary = {
        "endpoint": "/cgi-bin/freepublish/get",
        "article_id": article.id,
        "publish_id": article.publish_id,
    }
    try:
        response = wechat_client.get_publish_status(config.app_id or "", config.app_secret or "", article.publish_id or "")
        _record_log(db, article.id, PublishAction.GET_PUBLISH_STATUS, request_summary, response, True)
    except WechatAPIError as exc:
        _record_log(db, article.id, PublishAction.GET_PUBLISH_STATUS, request_summary, exc.response, False, exc)
        db.commit()
        raise
    db.commit()
    return response


def _apply_publish_status(db: Session, article: Article, response: dict) -> None:
    publish_status = int(response.get("publish_status", -1))
    status_text = PUBLISH_STATUS_TEXT.get(publish_status, f"unknown publish status {publish_status}")
    article.article_id = response.get("article_id") or article.article_id
    article.updated_at = _now_utc()

    if publish_status == 0:
        article.status = ArticleStatus.PUBLISHED.value
        article.published_at = _now_utc()
        article.fail_reason = None
        article.error_code = None
        article.error_message = None
    elif publish_status == 1:
        article.status = ArticleStatus.PUBLISH_SUBMITTED.value
    else:
        article.status = ArticleStatus.FAILED.value
        article.fail_reason = status_text
        article.error_code = publish_status
        article.error_message = status_text
    db.commit()


def _select_ready_articles(db: Session, config: PublishConfig, limit: int) -> list[Article]:
    now = _now_utc()
    stmt = (
        select(Article)
        .where(Article.status == ArticleStatus.READY.value)
        .where(or_(Article.planned_publish_time.is_(None), Article.planned_publish_time <= now))
        .where(Article.publish_id.is_(None))
        .limit(limit)
    )
    if config.selection_strategy == "fifo":
        stmt = stmt.order_by(Article.created_at.asc())
    else:
        stmt = stmt.order_by(Article.priority.desc(), Article.created_at.asc())
    return list(db.scalars(stmt))


def _record_log(
    db: Session,
    article_id: int | None,
    action: PublishAction,
    request_summary: dict,
    response_summary: dict | None,
    success: bool,
    error: WechatAPIError | None = None,
) -> None:
    db.add(
        PublishLog(
            article_id=article_id,
            action=action.value,
            request_summary=safe_json_summary(request_summary),
            response_summary=safe_json_summary(response_summary or {}),
            success=success,
            error_code=error.error_code if error else None,
            error_message=error.error_message if error else None,
        )
    )


def _mark_failed(db: Session, article: Article, exc: WechatAPIError) -> None:
    article.status = ArticleStatus.FAILED.value
    article.locked_at = None
    article.fail_reason = exc.error_message
    article.error_code = exc.error_code
    article.error_message = exc.error_message
    article.updated_at = _now_utc()
    db.commit()
    db.refresh(article)


def unlock_stuck_articles(db: Session, timeout_minutes: int) -> int:
    if timeout_minutes <= 0:
        return 0
    threshold = _now_utc() - timedelta(minutes=timeout_minutes)
    candidates = list(
        db.scalars(
            select(Article)
            .where(Article.status == ArticleStatus.LOCKED.value)
            .where(Article.publish_id.is_(None))
            .where(or_(Article.locked_at.is_(None), Article.locked_at < threshold))
        )
    )
    if not candidates:
        return 0
    for article in candidates:
        article.status = ArticleStatus.READY.value
        article.locked_at = None
        article.updated_at = _now_utc()
    db.commit()
    return len(candidates)


def _get_valid_config(db: Session) -> PublishConfig:
    config = get_or_create_publish_config(db)
    _validate_config(config)
    return config


def _validate_config(config: PublishConfig) -> None:
    if not config.app_id or not config.app_secret:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="publish_config app_id and app_secret are required",
        )
    if config.daily_publish_limit < 1:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="daily_publish_limit must be greater than 0",
        )


def _to_http_exception(exc: WechatAPIError) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail={
            "error_code": exc.error_code,
            "error_message": exc.error_message,
        },
    )


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _local_day_bounds() -> tuple[datetime, datetime]:
    tz = ZoneInfo(settings.timezone)
    now_local = _now_utc().astimezone(tz)
    start_local = datetime.combine(now_local.date(), time.min, tzinfo=tz)
    end_local = start_local + timedelta(days=1)
    return start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc)
