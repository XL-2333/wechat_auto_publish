from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config import settings
from app.database import init_db
from app.middleware import APITokenAuthMiddleware
from app.routers import agent, analytics, articles, config, publish, topics, wechat_drafts
from app.scheduler import shutdown_scheduler, start_scheduler
from app.utils.logger import configure_logging
from app.wechat_client import wechat_client


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    init_db()
    start_scheduler()
    yield
    shutdown_scheduler()
    wechat_client.close()


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)

app.add_middleware(APITokenAuthMiddleware, token=settings.api_token)

app.include_router(articles.router)
app.include_router(config.router)
app.include_router(publish.router)
app.include_router(agent.router)
app.include_router(topics.router)
app.include_router(analytics.router)
app.include_router(wechat_drafts.router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
