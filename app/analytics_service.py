"""微信公众号数据采集与查询

接口对应关系:
- getbizsummary           → BizSummary + BizReadSource(账号整体概况 + 阅读来源)
- getarticletotaldetail   → ArticleAnalytics(单篇文章详细数据,单天)
- getusersummary          → UserGrowth(每日新增/取关,带来源)
- getusercumulate         → UserCumulate(累计粉丝)
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable

from fastapi import HTTPException, status
from sqlalchemy import and_, func, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.article_service import get_or_create_publish_config
from app.models import (
    Article,
    ArticleAnalytics,
    BizReadSource,
    BizSummary,
    PublishConfig,
    UserCumulate,
    UserGrowth,
)
from app.wechat_client import WechatAPIError, wechat_client


logger = logging.getLogger(__name__)


WECHAT_DATACUBE_MAX_WINDOW_DAYS = 7  # 微信单次最多 7 天跨度(bizsummary/usersummary/usercumulate)

USER_SOURCE_LABELS: dict[int, str] = {
    0: "其他合计",
    1: "公众号搜索",
    17: "名片分享",
    30: "扫描二维码",
    57: "文章内账号名称",
    100: "微信广告",
    149: "小程序关注",
    161: "他人转载",
    200: "视频号",
    201: "直播",
}


def _validate_credentials(config: PublishConfig) -> None:
    if not config.app_id or not config.app_secret:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="publish_config app_id and app_secret are required for analytics",
        )


def _parse_date(value: str | date) -> date:
    if isinstance(value, date):
        return value
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"invalid date {value!r}, expected YYYY-MM-DD",
        ) from exc


def _iter_windows(begin: date, end: date, window_days: int = WECHAT_DATACUBE_MAX_WINDOW_DAYS) -> Iterable[tuple[date, date]]:
    if end < begin:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"end_date {end} is before begin_date {begin}",
        )
    cursor = begin
    while cursor <= end:
        window_end = min(cursor + timedelta(days=window_days - 1), end)
        yield cursor, window_end
        cursor = window_end + timedelta(days=1)


def _iter_days(begin: date, end: date) -> Iterable[date]:
    if end < begin:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"end_date {end} is before begin_date {begin}",
        )
    cursor = begin
    while cursor <= end:
        yield cursor
        cursor += timedelta(days=1)


# ---- fetch from wechat → upsert ----


def fetch_biz_summary(db: Session, begin_date: str | date, end_date: str | date) -> int:
    """拉账号概况(支持区间,自动切 7 天窗口)"""
    begin = _parse_date(begin_date)
    end = _parse_date(end_date)
    config = get_or_create_publish_config(db)
    _validate_credentials(config)

    total_rows = 0
    for win_start, win_end in _iter_windows(begin, end):
        try:
            items = wechat_client.get_biz_summary(
                config.app_id or "",
                config.app_secret or "",
                win_start.isoformat(),
                win_end.isoformat(),
            )
        except WechatAPIError as exc:
            raise _to_http(exc) from exc
        summary_rows = _upsert_biz_summary(db, items)
        source_rows = _upsert_biz_read_sources(db, items)
        total_rows += summary_rows + source_rows
    return total_rows


def fetch_article_analytics(db: Session, begin_date: str | date, end_date: str | date) -> int:
    """拉单篇详细数据(微信限制单天,服务端自动按天循环)"""
    begin = _parse_date(begin_date)
    end = _parse_date(end_date)
    config = get_or_create_publish_config(db)
    _validate_credentials(config)

    total_rows = 0
    for day in _iter_days(begin, end):
        try:
            items = wechat_client.get_article_total_detail(
                config.app_id or "",
                config.app_secret or "",
                day.isoformat(),
            )
        except WechatAPIError as exc:
            raise _to_http(exc) from exc
        total_rows += _upsert_article_analytics(db, items)
    return total_rows


def fetch_user_growth(db: Session, begin_date: str | date, end_date: str | date) -> int:
    begin = _parse_date(begin_date)
    end = _parse_date(end_date)
    config = get_or_create_publish_config(db)
    _validate_credentials(config)

    total_rows = 0
    for win_start, win_end in _iter_windows(begin, end):
        try:
            items = wechat_client.get_user_summary(
                config.app_id or "",
                config.app_secret or "",
                win_start.isoformat(),
                win_end.isoformat(),
            )
        except WechatAPIError as exc:
            raise _to_http(exc) from exc
        total_rows += _upsert_user_growth(db, items)
    return total_rows


def fetch_user_cumulate(db: Session, begin_date: str | date, end_date: str | date) -> int:
    begin = _parse_date(begin_date)
    end = _parse_date(end_date)
    config = get_or_create_publish_config(db)
    _validate_credentials(config)

    total_rows = 0
    for win_start, win_end in _iter_windows(begin, end):
        try:
            items = wechat_client.get_user_cumulate(
                config.app_id or "",
                config.app_secret or "",
                win_start.isoformat(),
                win_end.isoformat(),
            )
        except WechatAPIError as exc:
            raise _to_http(exc) from exc
        total_rows += _upsert_user_cumulate(db, items)
    return total_rows


def fetch_yesterday(db: Session) -> dict[str, int | str]:
    """每日调度入口:拉前一天的四类数据"""
    yesterday = (datetime.now(timezone.utc).date()) - timedelta(days=1)
    iso = yesterday.isoformat()
    summary: dict[str, int | str] = {"date": iso}

    for key, fn in (
        ("biz_summary", fetch_biz_summary),
        ("article", fetch_article_analytics),
        ("user_growth", fetch_user_growth),
        ("user_cumulate", fetch_user_cumulate),
    ):
        try:
            summary[key] = fn(db, iso, iso)
        except HTTPException as exc:
            logger.warning("daily analytics fetch failed for %s: %s", key, exc.detail)
            summary[key] = -1
    return summary


# ---- upsert helpers ----


def _upsert_biz_summary(db: Session, items: list[dict[str, Any]]) -> int:
    if not items:
        return 0
    rows: list[dict[str, Any]] = []
    seen: set[date] = set()

    for raw in items:
        ref_date_str = str(raw.get("ref_date") or "").strip()
        if not ref_date_str:
            continue
        try:
            ref_date = datetime.strptime(ref_date_str, "%Y-%m-%d").date()
        except ValueError:
            continue
        if ref_date in seen:
            continue
        seen.add(ref_date)

        d = raw.get("detail") or {}
        rows.append({
            "ref_date": ref_date,
            "read_user": int(d.get("read_user") or 0),
            "share_user": int(d.get("share_user") or 0),
            "zaikan_user": int(d.get("zaikan_user") or 0),
            "like_user": int(d.get("like_user") or 0),
            "comment_count": int(d.get("comment_count") or 0),
            "collection_user": int(d.get("collection_user") or 0),
            "redirect_ori_page_user": int(d.get("redirect_ori_page_user") or 0),
            "send_page_count": int(d.get("send_page_count") or 0),
        })
    if not rows:
        return 0
    stmt = sqlite_insert(BizSummary).values(rows)
    update_cols = {col: stmt.excluded[col] for col in rows[0] if col != "ref_date"}
    update_cols["updated_at"] = datetime.now(timezone.utc)
    stmt = stmt.on_conflict_do_update(
        index_elements=[BizSummary.ref_date],
        set_=update_cols,
    )
    db.execute(stmt)
    db.commit()
    return len(rows)


def _upsert_biz_read_sources(db: Session, items: list[dict[str, Any]]) -> int:
    if not items:
        return 0
    rows: list[dict[str, Any]] = []
    seen: set[tuple[date, str]] = set()
    for raw in items:
        ref_date_str = str(raw.get("ref_date") or "").strip()
        if not ref_date_str:
            continue
        try:
            ref_date = datetime.strptime(ref_date_str, "%Y-%m-%d").date()
        except ValueError:
            continue
        sources = (raw.get("detail") or {}).get("read_user_source") or []
        for src in sources:
            scene = str(src.get("scene_desc") or "").strip()
            if not scene:
                continue
            key = (ref_date, scene)
            if key in seen:
                continue
            seen.add(key)
            rows.append({
                "ref_date": ref_date,
                "scene_desc": scene,
                "user_count": int(src.get("user_count") or 0),
            })
    if not rows:
        return 0
    stmt = sqlite_insert(BizReadSource).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=[BizReadSource.ref_date, BizReadSource.scene_desc],
        set_={
            "user_count": stmt.excluded.user_count,
            "updated_at": datetime.now(timezone.utc),
        },
    )
    db.execute(stmt)
    db.commit()
    return len(rows)


def _upsert_article_analytics(db: Session, items: list[dict[str, Any]]) -> int:
    if not items:
        return 0
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, date]] = set()
    article_id_cache: dict[str, int | None] = {}

    for raw in items:
        msgid = str(raw.get("msgid") or "").strip()
        ref_date_str = str(raw.get("ref_date") or "").strip()
        if not msgid or not ref_date_str:
            continue
        try:
            ref_date = datetime.strptime(ref_date_str, "%Y-%m-%d").date()
        except ValueError:
            continue
        dedup_key = (msgid, ref_date)
        if dedup_key in seen:
            continue
        seen.add(dedup_key)

        if msgid not in article_id_cache:
            article_id_cache[msgid] = _resolve_article_id_by_msgid(db, msgid)

        # getarticletotaldetail 把数据放在 detail_list[0] (按日期聚合)
        detail_list = raw.get("detail_list") or []
        detail = detail_list[0] if detail_list else {}

        rows.append({
            "wechat_msgid": msgid,
            "article_id": article_id_cache[msgid],
            "ref_date": ref_date,
            "title": raw.get("title") or None,
            "content_url": raw.get("content_url") or None,
            "publish_type": int(raw["publish_type"]) if raw.get("publish_type") is not None else None,
            "read_user": int(detail.get("read_user") or 0),
            "share_user": int(detail.get("share_user") or 0),
            "collection_user": int(detail.get("collection_user") or 0),
            "comment_count": int(detail.get("comment_count") or 0),
            "like_user": int(detail.get("like_user") or 0),
            "zaikan_user": int(detail.get("zaikan_user") or 0),
            "read_finish_rate": _to_float(detail.get("read_finish_rate")),
            "read_delivery_rate": _to_float(detail.get("read_delivery_rate")),
            "read_avg_activetime": _to_float(detail.get("read_avg_activetime")),
        })
    if not rows:
        return 0
    stmt = sqlite_insert(ArticleAnalytics).values(rows)
    update_cols = {col: stmt.excluded[col] for col in rows[0] if col not in {"wechat_msgid", "ref_date"}}
    update_cols["updated_at"] = datetime.now(timezone.utc)
    stmt = stmt.on_conflict_do_update(
        index_elements=[ArticleAnalytics.wechat_msgid, ArticleAnalytics.ref_date],
        set_=update_cols,
    )
    db.execute(stmt)
    db.commit()
    return len(rows)


def _upsert_user_growth(db: Session, items: list[dict[str, Any]]) -> int:
    if not items:
        return 0
    rows: list[dict[str, Any]] = []
    seen: set[tuple[date, int]] = set()
    for raw in items:
        ref_date_str = str(raw.get("ref_date") or "").strip()
        if not ref_date_str:
            continue
        try:
            ref_date = datetime.strptime(ref_date_str, "%Y-%m-%d").date()
        except ValueError:
            continue
        source = int(raw.get("user_source") or 0)
        key = (ref_date, source)
        if key in seen:
            continue
        seen.add(key)
        rows.append({
            "ref_date": ref_date,
            "user_source": source,
            "new_user": int(raw.get("new_user") or 0),
            "cancel_user": int(raw.get("cancel_user") or 0),
        })
    if not rows:
        return 0
    stmt = sqlite_insert(UserGrowth).values(rows)
    update_cols = {col: stmt.excluded[col] for col in rows[0] if col not in {"ref_date", "user_source"}}
    update_cols["updated_at"] = datetime.now(timezone.utc)
    stmt = stmt.on_conflict_do_update(
        index_elements=[UserGrowth.ref_date, UserGrowth.user_source],
        set_=update_cols,
    )
    db.execute(stmt)
    db.commit()
    return len(rows)


def _upsert_user_cumulate(db: Session, items: list[dict[str, Any]]) -> int:
    if not items:
        return 0
    rows: list[dict[str, Any]] = []
    seen: set[date] = set()
    for raw in items:
        ref_date_str = str(raw.get("ref_date") or "").strip()
        if not ref_date_str:
            continue
        try:
            ref_date = datetime.strptime(ref_date_str, "%Y-%m-%d").date()
        except ValueError:
            continue
        if ref_date in seen:
            continue
        seen.add(ref_date)
        rows.append({
            "ref_date": ref_date,
            "cumulate_user": int(raw.get("cumulate_user") or 0),
        })
    if not rows:
        return 0
    stmt = sqlite_insert(UserCumulate).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=[UserCumulate.ref_date],
        set_={
            "cumulate_user": stmt.excluded.cumulate_user,
            "updated_at": datetime.now(timezone.utc),
        },
    )
    db.execute(stmt)
    db.commit()
    return len(rows)


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _resolve_article_id_by_msgid(db: Session, wechat_msgid: str) -> int | None:
    base_msgid = wechat_msgid.split("_", 1)[0]
    if not base_msgid:
        return None
    article = db.scalar(
        select(Article).where(Article.publish_id == base_msgid).limit(1)
    )
    if article is not None:
        return article.id
    article = db.scalar(
        select(Article).where(Article.media_id == base_msgid).limit(1)
    )
    return article.id if article else None


# ---- query helpers ----


def top_articles_by_metric(
    db: Session,
    metric: str = "read_user",
    days: int = 30,
    limit: int = 20,
) -> list[dict[str, Any]]:
    allowed = {
        "read_user", "share_user", "collection_user",
        "comment_count", "like_user", "zaikan_user",
    }
    if metric not in allowed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"metric must be one of {sorted(allowed)}",
        )
    metric_col = getattr(ArticleAnalytics, metric)
    cutoff = (datetime.now(timezone.utc).date()) - timedelta(days=days)

    subq = (
        select(
            ArticleAnalytics.wechat_msgid,
            func.max(ArticleAnalytics.ref_date).label("latest_date"),
        )
        .where(ArticleAnalytics.ref_date >= cutoff)
        .group_by(ArticleAnalytics.wechat_msgid)
        .subquery()
    )
    stmt = (
        select(ArticleAnalytics)
        .join(
            subq,
            and_(
                ArticleAnalytics.wechat_msgid == subq.c.wechat_msgid,
                ArticleAnalytics.ref_date == subq.c.latest_date,
            ),
        )
        .order_by(metric_col.desc())
        .limit(limit)
    )
    return [_serialize_article(r) for r in db.scalars(stmt)]


def article_trends(db: Session, wechat_msgid: str) -> list[dict[str, Any]]:
    stmt = (
        select(ArticleAnalytics)
        .where(ArticleAnalytics.wechat_msgid == wechat_msgid)
        .order_by(ArticleAnalytics.ref_date.asc())
    )
    return [_serialize_article(r) for r in db.scalars(stmt)]


def biz_summary_series(db: Session, days: int = 30) -> list[dict[str, Any]]:
    cutoff = (datetime.now(timezone.utc).date()) - timedelta(days=days)
    stmt = (
        select(BizSummary)
        .where(BizSummary.ref_date >= cutoff)
        .order_by(BizSummary.ref_date.asc())
    )
    return [
        {
            "ref_date": r.ref_date.isoformat(),
            "read_user": r.read_user,
            "share_user": r.share_user,
            "zaikan_user": r.zaikan_user,
            "like_user": r.like_user,
            "comment_count": r.comment_count,
            "collection_user": r.collection_user,
            "redirect_ori_page_user": r.redirect_ori_page_user,
            "send_page_count": r.send_page_count,
        }
        for r in db.scalars(stmt)
    ]


def biz_read_source_breakdown(db: Session, days: int = 7) -> list[dict[str, Any]]:
    cutoff = (datetime.now(timezone.utc).date()) - timedelta(days=days)
    stmt = (
        select(
            BizReadSource.scene_desc,
            func.sum(BizReadSource.user_count).label("user_count"),
        )
        .where(BizReadSource.ref_date >= cutoff)
        .group_by(BizReadSource.scene_desc)
        .order_by(func.sum(BizReadSource.user_count).desc())
    )
    rows = db.execute(stmt).all()
    return [
        {"scene_desc": r.scene_desc, "user_count": int(r.user_count or 0)}
        for r in rows
    ]


def user_growth_summary(db: Session, days: int = 30) -> list[dict[str, Any]]:
    cutoff = (datetime.now(timezone.utc).date()) - timedelta(days=days)
    stmt = (
        select(
            UserGrowth.ref_date,
            func.sum(UserGrowth.new_user).label("new_user"),
            func.sum(UserGrowth.cancel_user).label("cancel_user"),
        )
        .where(UserGrowth.ref_date >= cutoff)
        .group_by(UserGrowth.ref_date)
        .order_by(UserGrowth.ref_date.asc())
    )
    rows = db.execute(stmt).all()
    return [
        {
            "ref_date": r.ref_date.isoformat(),
            "new_user": int(r.new_user or 0),
            "cancel_user": int(r.cancel_user or 0),
            "net_user": int((r.new_user or 0) - (r.cancel_user or 0)),
        }
        for r in rows
    ]


def sources_breakdown(db: Session, days: int = 7) -> list[dict[str, Any]]:
    cutoff = (datetime.now(timezone.utc).date()) - timedelta(days=days)
    stmt = (
        select(
            UserGrowth.user_source,
            func.sum(UserGrowth.new_user).label("new_user"),
            func.sum(UserGrowth.cancel_user).label("cancel_user"),
        )
        .where(UserGrowth.ref_date >= cutoff)
        .group_by(UserGrowth.user_source)
        .order_by(func.sum(UserGrowth.new_user).desc())
    )
    rows = db.execute(stmt).all()
    return [
        {
            "user_source": int(r.user_source),
            "user_source_label": USER_SOURCE_LABELS.get(int(r.user_source), f"未知({r.user_source})"),
            "new_user": int(r.new_user or 0),
            "cancel_user": int(r.cancel_user or 0),
            "net_user": int((r.new_user or 0) - (r.cancel_user or 0)),
        }
        for r in rows
    ]


def user_cumulate_series(db: Session, days: int = 30) -> list[dict[str, Any]]:
    cutoff = (datetime.now(timezone.utc).date()) - timedelta(days=days)
    stmt = (
        select(UserCumulate)
        .where(UserCumulate.ref_date >= cutoff)
        .order_by(UserCumulate.ref_date.asc())
    )
    return [
        {"ref_date": r.ref_date.isoformat(), "cumulate_user": r.cumulate_user}
        for r in db.scalars(stmt)
    ]


def _serialize_article(r: ArticleAnalytics) -> dict[str, Any]:
    return {
        "wechat_msgid": r.wechat_msgid,
        "article_id": r.article_id,
        "ref_date": r.ref_date.isoformat(),
        "title": r.title,
        "content_url": r.content_url,
        "read_user": r.read_user,
        "share_user": r.share_user,
        "collection_user": r.collection_user,
        "comment_count": r.comment_count,
        "like_user": r.like_user,
        "zaikan_user": r.zaikan_user,
        "read_finish_rate": r.read_finish_rate,
        "read_delivery_rate": r.read_delivery_rate,
        "read_avg_activetime": r.read_avg_activetime,
    }


def _to_http(exc: WechatAPIError) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail={"error_code": exc.error_code, "error_message": exc.error_message},
    )
