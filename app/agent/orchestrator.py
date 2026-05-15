from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.agent.codex_writer import CodexWriter, CodexWriterError
from app.agent.cover_service import CoverGenerationError, CoverService
from app.article_service import create_article, mark_ready
from app.schemas import AgentRunRequest, AgentRunResponse, ArticleCreate


DEFAULT_DEMO_MATERIAL: dict[str, Any] = {
    "date": datetime.now().date().isoformat(),
    "source": "demo",
    "metrics": [
        {"name": "客服会话量", "value": "环比上涨 18%"},
        {"name": "AI 自动回复命中率", "value": "72%"},
        {"name": "高频问题", "value": "退款、物流、商品咨询"},
    ],
    "observations": [
        "咨询高峰集中在晚间，人工客服压力更明显。",
        "标准化问题更适合交给 AI 先做首轮响应。",
        "复杂售后仍需要人工介入，适合用 AI 做信息整理和工单摘要。",
    ],
}


class AgentOrchestrator:
    def __init__(self) -> None:
        self._writer = CodexWriter()
        self._cover_service = CoverService()

    def run_once(self, db: Session, payload: AgentRunRequest) -> AgentRunResponse:
        material = payload.material or DEFAULT_DEMO_MATERIAL
        try:
            generated, prompt_path, output_path, raw_output_path = self._writer.generate_article(
                topic=payload.topic,
                writing_style=payload.writing_style,
                material=material,
            )
            cover_path = self._cover_service.generate_cover(
                title=generated.cover_title,
                subtitle=generated.cover_subtitle,
                topic=payload.topic,
            )
        except (CodexWriterError, CoverGenerationError) as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

        article = create_article(
            db,
            ArticleCreate(
                title=generated.title,
                author=generated.author,
                digest=generated.digest,
                content=generated.content,
                content_format=generated.content_format,
                cover_path=str(cover_path),
                priority=payload.priority,
            ),
        )
        if payload.auto_mark_ready:
            article = mark_ready(db, article.id)

        return AgentRunResponse(
            article=article,
            generated=generated,
            cover_path=str(cover_path),
            prompt_path=str(prompt_path),
            output_path=str(output_path),
            raw_output_path=str(raw_output_path),
        )


agent_orchestrator = AgentOrchestrator()

