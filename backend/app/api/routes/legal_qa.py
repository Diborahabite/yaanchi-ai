"""
app/api/routes/legal_qa.py
REST endpoint for deterministic Ethiopian labour-law Q&A (Step 4 / No-AI Law Lookup).
Protected by X-App-Key / X-Device-Token and rate limiting.
"""

from fastapi import APIRouter, BackgroundTasks, Depends, Request, status

from app.core.ephemeral_session import get_session_store
from app.core.security import rate_limit_ai, require_app_auth
from app.models.legal_models import LegalQARequest, LegalQAResponse, LegalSource

router = APIRouter()


def _purge_ghost_session(session_id: str) -> None:
    """Background task: immediately purge a ghost-mode session."""
    store = get_session_store()
    store.purge_session(session_id)


@router.post(
    "/legal-qa",
    response_model=LegalQAResponse,
    summary="Legal Question & Answer (Deterministic Lookup)",
    description=(
        "Submit a question about Ethiopian labour law. "
        "Runs pre-RAG crisis triage first, then retrieves official_law articles from "
        "Proclamation No. 1156/2019."
    ),
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(require_app_auth), Depends(rate_limit_ai)],
)
async def legal_qa(
    request_body: LegalQARequest,
    background_tasks: BackgroundTasks,
    request: Request,
) -> LegalQAResponse:
    rag_engine = request.app.state.rag_engine
    raw = rag_engine.answer(request_body.question, language=request_body.language)

    sources = [
        LegalSource(
            article=src["article"],
            text=src["text"],
            relevance_score=src["relevance_score"],
        )
        for src in raw.get("sources", [])
    ]

    session_purged = request_body.ghost_mode
    if request_body.ghost_mode:
        import uuid
        session_id = str(uuid.uuid4())
        store = get_session_store()
        store.create_session(session_id, {"q": request_body.question}, ghost_mode=True)
        background_tasks.add_task(_purge_ghost_session, session_id)

    return LegalQAResponse(
        answer=raw["answer"],
        sources=sources,
        legal_references=raw["legal_references"],
        disclaimer=raw["disclaimer"],
        session_purged=session_purged,
        used_fallback=raw.get("used_fallback", True),
        is_crisis_triage=raw.get("is_crisis_triage", False),
    )
