"""High-level workflow runner — entry point for API and Kafka consumers."""
from __future__ import annotations

import uuid
from typing import Any, AsyncGenerator

import structlog

from workflows.graph import compile_workflow
from workflows.state import AgentState
from memory.redis_memory import get_redis_memory
from memory.neo4j_memory import get_neo4j_memory
from monitoring.metrics import workflow_total, workflow_active, workflow_duration_seconds

logger = structlog.get_logger(__name__)

_APP = None


def _get_app():
    global _APP
    if _APP is None:
        _APP = compile_workflow()
    return _APP


async def start_workflow(
    user_query: str,
    user_id: str = "anonymous",
    session_id: str | None = None,
) -> str:
    """Initialize and run a workflow. Returns session_id."""
    session_id = session_id or str(uuid.uuid4())

    initial_state: AgentState = {
        "session_id": session_id,
        "user_id": user_id,
        "user_query": user_query,
        "plan": [],
        "current_step": 0,
        "retrieved_docs": [],
        "execution_result": "",
        "requires_human_approval": False,
        "human_approved": False,
        "validation_status": False,
        "validation_score": 0.0,
        "validation_issues": [],
        "final_response": "",
        "retry_count": 0,
        "token_usage": 0,
        "error": None,
        "workflow_status": "running",
    }

    redis = await get_redis_memory()
    await redis.save_state(session_id, initial_state)

    neo4j = await get_neo4j_memory()
    await neo4j.record_workflow_start(session_id, user_query, user_id)

    workflow_total.labels(status="started").inc()
    workflow_active.inc()

    logger.info("workflow.started", session_id=session_id, query=user_query[:80])

    import asyncio
    asyncio.create_task(_run_workflow(session_id, initial_state))

    return session_id


async def _run_workflow(session_id: str, initial_state: AgentState) -> None:
    """Execute the full LangGraph workflow in the background."""
    import time
    app = _get_app()
    redis = await get_redis_memory()
    start = time.monotonic()

    try:
        final_state = await app.ainvoke(initial_state)
        elapsed = time.monotonic() - start
        workflow_duration_seconds.observe(elapsed)
        workflow_active.dec()
        workflow_total.labels(status="completed").inc()

        logger.info(
            "workflow.finished",
            session_id=session_id,
            status=final_state.get("workflow_status"),
            elapsed=round(elapsed, 2),
        )
    except Exception as exc:
        elapsed = time.monotonic() - start
        workflow_duration_seconds.observe(elapsed)
        workflow_active.dec()
        workflow_total.labels(status="failed").inc()

        logger.error("workflow.crashed", session_id=session_id, error=str(exc))
        failed_state = {**initial_state, "workflow_status": "failed", "error": str(exc)}
        await redis.save_state(session_id, failed_state)

        neo4j = await get_neo4j_memory()
        await neo4j.record_workflow_completion(session_id, "failed", str(exc))


async def approve_workflow(
    session_id: str,
    requesting_user_id: str,
    role: str = "user",
) -> dict[str, Any]:
    """Resume a workflow waiting for human approval.

    Only the submitting user or an admin may approve.
    """
    redis = await get_redis_memory()
    state = await redis.load_state(session_id)
    if not state:
        return {"error": "Session not found"}

    # Authorization check
    workflow_owner = state.get("user_id", "")
    if role != "admin" and workflow_owner != requesting_user_id:
        return {"error": f"Not authorized to approve session {session_id}"}

    if state.get("workflow_status") != "waiting_approval":
        return {
            "error": f"Workflow is not waiting for approval "
                     f"(current status: {state.get('workflow_status')})"
        }

    state["human_approved"] = True
    state["workflow_status"] = "running"
    await redis.save_state(session_id, state)

    import asyncio
    asyncio.create_task(_run_workflow(session_id, state))

    logger.info("workflow.approved", session_id=session_id, approved_by=requesting_user_id)
    return {"status": "resumed", "session_id": session_id}


async def get_workflow_status(session_id: str) -> dict[str, Any]:
    redis = await get_redis_memory()
    state = await redis.load_state(session_id)
    if not state:
        return {"error": "Session not found"}

    return {
        "session_id": session_id,
        "user_id": state.get("user_id", ""),
        "status": state.get("workflow_status", "unknown"),
        "current_step": state.get("current_step", 0),
        "plan": state.get("plan", []),
        "requires_human_approval": state.get("requires_human_approval", False),
        "validation_status": state.get("validation_status"),
        "final_response": state.get("final_response", ""),
        "error": state.get("error"),
        "retry_count": state.get("retry_count", 0),
    }


async def stream_workflow_events(
    session_id: str,
) -> AsyncGenerator[dict[str, Any], None]:
    """Poll Redis and yield state change events for WebSocket streaming."""
    import asyncio
    redis = await get_redis_memory()
    last_step = -1

    for _ in range(300):  # max 5 min at 1s intervals
        state = await redis.load_state(session_id)
        if not state:
            yield {"event": "error", "message": "Session not found"}
            return

        current_step = state.get("current_step", 0)
        wf_status = state.get("workflow_status", "running")

        if current_step != last_step:
            last_step = current_step
            yield {
                "event": "step_update",
                "session_id": session_id,
                "current_step": current_step,
                "status": wf_status,
                "plan": state.get("plan", []),
                "token_usage": state.get("token_usage", 0),
            }

        if wf_status in ("completed", "failed", "waiting_approval"):
            yield {
                "event": wf_status,
                "session_id": session_id,
                "final_response": state.get("final_response", ""),
                "error": state.get("error"),
                "requires_human_approval": state.get("requires_human_approval", False),
                "token_usage": state.get("token_usage", 0),
            }
            return

        await asyncio.sleep(1)

    yield {"event": "timeout", "session_id": session_id}
