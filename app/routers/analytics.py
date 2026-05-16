from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy.orm import Session

from app import analytics_service
from app.database import get_db


router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.post("/fetch/biz_summary")
def fetch_biz_summary(
    begin: date = Body(..., embed=True),
    end: date = Body(..., embed=True),
    db: Session = Depends(get_db),
) -> dict:
    rows = analytics_service.fetch_biz_summary(db, begin, end)
    return {"upserted": rows, "range": [begin.isoformat(), end.isoformat()]}


@router.post("/fetch/articles")
def fetch_article_analytics(
    begin: date = Body(..., embed=True),
    end: date = Body(..., embed=True),
    db: Session = Depends(get_db),
) -> dict:
    rows = analytics_service.fetch_article_analytics(db, begin, end)
    return {"upserted": rows, "range": [begin.isoformat(), end.isoformat()]}


@router.post("/fetch/users")
def fetch_user_growth(
    begin: date = Body(..., embed=True),
    end: date = Body(..., embed=True),
    db: Session = Depends(get_db),
) -> dict:
    rows = analytics_service.fetch_user_growth(db, begin, end)
    return {"upserted": rows, "range": [begin.isoformat(), end.isoformat()]}


@router.post("/fetch/cumulate")
def fetch_user_cumulate(
    begin: date = Body(..., embed=True),
    end: date = Body(..., embed=True),
    db: Session = Depends(get_db),
) -> dict:
    rows = analytics_service.fetch_user_cumulate(db, begin, end)
    return {"upserted": rows, "range": [begin.isoformat(), end.isoformat()]}


@router.post("/fetch/yesterday")
def fetch_yesterday(db: Session = Depends(get_db)) -> dict:
    return analytics_service.fetch_yesterday(db)


@router.get("/biz/summary")
def biz_summary_series(
    days: int = Query(default=30, ge=1, le=365),
    db: Session = Depends(get_db),
) -> list[dict]:
    return analytics_service.biz_summary_series(db, days=days)


@router.get("/biz/read-sources")
def biz_read_sources(
    days: int = Query(default=7, ge=1, le=365),
    db: Session = Depends(get_db),
) -> list[dict]:
    return analytics_service.biz_read_source_breakdown(db, days=days)


@router.get("/articles/top")
def top_articles(
    metric: str = Query(default="read_user"),
    days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> list[dict]:
    return analytics_service.top_articles_by_metric(db, metric=metric, days=days, limit=limit)


@router.get("/articles/trends")
def article_trends(
    wechat_msgid: str = Query(...),
    db: Session = Depends(get_db),
) -> list[dict]:
    return analytics_service.article_trends(db, wechat_msgid=wechat_msgid)


@router.get("/users/growth")
def user_growth_summary(
    days: int = Query(default=30, ge=1, le=365),
    db: Session = Depends(get_db),
) -> list[dict]:
    return analytics_service.user_growth_summary(db, days=days)


@router.get("/users/sources")
def user_sources_breakdown(
    days: int = Query(default=7, ge=1, le=365),
    db: Session = Depends(get_db),
) -> list[dict]:
    return analytics_service.sources_breakdown(db, days=days)


@router.get("/users/cumulate")
def user_cumulate_series(
    days: int = Query(default=30, ge=1, le=365),
    db: Session = Depends(get_db),
) -> list[dict]:
    return analytics_service.user_cumulate_series(db, days=days)
