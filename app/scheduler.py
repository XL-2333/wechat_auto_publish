from __future__ import annotations

import logging
import random
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import HTTPException

from app.article_service import get_or_create_publish_config
from app.config import settings
from app.database import SessionLocal
from app.analytics_service import fetch_yesterday as fetch_analytics_yesterday
from app.publish_service import (
    has_auto_run_today,
    record_auto_run,
    run_once,
    sync_all_pending,
    unlock_stuck_articles,
)
from app.schemas import RunOnceResponse


logger = logging.getLogger(__name__)

_scheduler: BackgroundScheduler | None = None
_daily_delay_minutes: dict[str, int] = {}


def start_scheduler() -> BackgroundScheduler | None:
    global _scheduler
    if not settings.scheduler_enabled:
        logger.info("scheduler disabled by settings")
        return None
    if _scheduler and _scheduler.running:
        return _scheduler

    _recover_stuck_articles()

    scheduler = BackgroundScheduler(timezone=settings.timezone)
    scheduler.add_job(
        auto_publish_tick,
        "interval",
        seconds=settings.auto_publish_tick_seconds,
        id="auto_publish_tick",
        max_instances=1,
        coalesce=True,
        replace_existing=True,
    )
    scheduler.add_job(
        sync_status_tick,
        "interval",
        minutes=settings.status_poll_interval_minutes,
        id="sync_status_tick",
        max_instances=1,
        coalesce=True,
        replace_existing=True,
    )
    scheduler.add_job(
        analytics_daily_tick,
        "cron",
        hour=settings.analytics_daily_hour,
        minute=settings.analytics_daily_minute,
        id="analytics_daily_tick",
        max_instances=1,
        coalesce=True,
        replace_existing=True,
    )
    scheduler.start()
    _scheduler = scheduler
    logger.info("scheduler started")
    return scheduler


def shutdown_scheduler() -> None:
    global _scheduler
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
        logger.info("scheduler stopped")
    _scheduler = None


def auto_publish_tick() -> None:
    tz = ZoneInfo(settings.timezone)
    now = datetime.now(tz)
    today_key = now.date().isoformat()

    with SessionLocal() as db:
        if has_auto_run_today(db):
            return

        config = get_or_create_publish_config(db)
        if not config.auto_publish_enabled:
            return

        try:
            hour, minute = _parse_publish_time(config.publish_time)
        except (ValueError, AttributeError):
            logger.exception("invalid publish_time in config, skip tick")
            return

        scheduled_at = datetime.combine(now.date(), time(hour=hour, minute=minute), tzinfo=tz)
        scheduled_at += timedelta(minutes=_delay_for_day(today_key, config.random_delay_minutes))
        if now < scheduled_at:
            return

        try:
            result = run_once(db, respect_auto_enabled=True)
        except HTTPException as exc:
            logger.warning(
                "auto publish skipped due to config error: %s (will retry next tick)",
                getattr(exc, "detail", exc),
            )
            return
        except Exception:
            logger.exception("auto publish tick failed, will mark today as run to avoid retry storms")
            record_auto_run(
                db,
                RunOnceResponse(skipped=True, reason="auto_publish_tick crashed"),
            )
            return

        record_auto_run(db, result)
        logger.info(
            "auto publish finished: selected=%s submitted=%s failed=%s skipped=%s",
            result.selected,
            result.submitted,
            result.failed,
            result.skipped,
        )


def analytics_daily_tick() -> None:
    with SessionLocal() as db:
        try:
            result = fetch_analytics_yesterday(db)
            logger.info("analytics daily fetch: %s", result)
        except Exception:
            logger.exception("analytics daily fetch failed")


def sync_status_tick() -> None:
    with SessionLocal() as db:
        try:
            result = sync_all_pending(db)
            if result.synced or result.failed:
                logger.info(
                    "publish status sync finished: synced=%s published=%s failed=%s",
                    result.synced,
                    result.published,
                    result.failed,
                )
        except Exception:
            logger.exception("publish status sync failed")


def _parse_publish_time(value: str) -> tuple[int, int]:
    hour, minute = value.split(":")
    return int(hour), int(minute)


def _recover_stuck_articles() -> None:
    try:
        with SessionLocal() as db:
            unlocked = unlock_stuck_articles(db, settings.locked_timeout_minutes)
            if unlocked:
                logger.warning(
                    "recovered %s stuck LOCKED articles back to READY (timeout=%s min)",
                    unlocked,
                    settings.locked_timeout_minutes,
                )
    except Exception:
        logger.exception("failed to recover stuck articles")


def _delay_for_day(day_key: str, max_delay_minutes: int) -> int:
    if max_delay_minutes <= 0:
        return 0
    if day_key not in _daily_delay_minutes:
        _daily_delay_minutes[day_key] = random.randint(0, max_delay_minutes)
    return _daily_delay_minutes[day_key]
