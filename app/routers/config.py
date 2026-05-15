from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app import article_service
from app.database import get_db
from app.schemas import PublishConfigRead, PublishConfigUpdate


router = APIRouter(prefix="/api/publish-config", tags=["publish-config"])


@router.get("", response_model=PublishConfigRead)
def get_publish_config(db: Session = Depends(get_db)) -> PublishConfigRead:
    config = article_service.get_or_create_publish_config(db)
    return article_service.serialize_publish_config(config)


@router.put("", response_model=PublishConfigRead)
def update_publish_config(payload: PublishConfigUpdate, db: Session = Depends(get_db)) -> PublishConfigRead:
    config = article_service.update_publish_config(db, payload)
    return article_service.serialize_publish_config(config)
