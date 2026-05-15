from __future__ import annotations

import argparse
import json

from app.agent.orchestrator import agent_orchestrator
from app.database import SessionLocal, init_db
from app.schemas import AgentRunRequest


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Codex-assisted article generation demo once.")
    parser.add_argument("--topic", default="AI 工具如何提升电商客服效率")
    parser.add_argument("--style", default="面向中小商家的实用分析风格，结构清晰，避免夸张营销语。")
    parser.add_argument("--auto-ready", action="store_true", help="Mark generated article READY after import.")
    args = parser.parse_args()

    init_db()
    with SessionLocal() as db:
        result = agent_orchestrator.run_once(
            db,
            AgentRunRequest(
                topic=args.topic,
                writing_style=args.style,
                auto_mark_ready=args.auto_ready,
            ),
        )
    print(
        json.dumps(
            {
                "article_id": result.article.id,
                "status": result.article.status,
                "title": result.article.title,
                "cover_path": result.cover_path,
                "output_path": result.output_path,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

