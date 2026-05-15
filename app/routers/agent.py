from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.agent.orchestrator import agent_orchestrator
from app.database import get_db
from app.schemas import AgentRunRequest, AgentRunResponse


router = APIRouter(prefix="/api/agent", tags=["agent"])


@router.post("/run-once", response_model=AgentRunResponse)
def run_agent_once(payload: AgentRunRequest | None = None, db: Session = Depends(get_db)) -> AgentRunResponse:
    return agent_orchestrator.run_once(db, payload or AgentRunRequest())

