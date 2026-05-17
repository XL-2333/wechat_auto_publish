"""微信草稿箱直读/直删接口

跟 /api/articles 是两个真相源:
  /api/articles       — 本地 SQLite 业务记录(状态机、调度、日志)
  /api/wechat/drafts  — 微信侧实际草稿(audit / 同步 / 预览 / 清理)
当两者不一致时,微信侧是事实;本地侧需要修正。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.article_service import get_or_create_publish_config
from app.database import get_db
from app.wechat_client import WechatAPIError, wechat_client


router = APIRouter(prefix="/api/wechat/drafts", tags=["wechat-drafts"])


def _credentials(db: Session) -> tuple[str, str]:
    cfg = get_or_create_publish_config(db)
    if not cfg.app_id or not cfg.app_secret:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="publish_config app_id and app_secret are required",
        )
    return cfg.app_id, cfg.app_secret


def _to_http(exc: WechatAPIError) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail={"error_code": exc.error_code, "error_message": exc.error_message},
    )


@router.get("")
def list_drafts(
    offset: int = Query(default=0, ge=0),
    count: int = Query(default=20, ge=1, le=20),
    no_content: bool = Query(default=False, description="True 时不返回正文,响应更小,适合列表预览"),
    db: Session = Depends(get_db),
) -> dict:
    app_id, app_secret = _credentials(db)
    try:
        return wechat_client.list_drafts(app_id, app_secret, offset=offset, count=count, no_content=no_content)
    except WechatAPIError as exc:
        raise _to_http(exc) from exc


@router.get("/_count")
def count_drafts(db: Session = Depends(get_db)) -> dict:
    app_id, app_secret = _credentials(db)
    try:
        return wechat_client.count_drafts(app_id, app_secret)
    except WechatAPIError as exc:
        raise _to_http(exc) from exc


@router.get("/{media_id}")
def get_draft(media_id: str, db: Session = Depends(get_db)) -> dict:
    app_id, app_secret = _credentials(db)
    try:
        return wechat_client.get_draft(app_id, app_secret, media_id)
    except WechatAPIError as exc:
        raise _to_http(exc) from exc


@router.delete("/{media_id}")
def delete_draft(
    media_id: str,
    confirm: str | None = Query(default=None, description="必须传 confirm=yes 才执行,防止误删"),
    db: Session = Depends(get_db),
) -> dict:
    if confirm != "yes":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="delete requires query param confirm=yes; this operation is irreversible on WeChat side",
        )
    app_id, app_secret = _credentials(db)
    try:
        return wechat_client.delete_draft(app_id, app_secret, media_id)
    except WechatAPIError as exc:
        raise _to_http(exc) from exc
