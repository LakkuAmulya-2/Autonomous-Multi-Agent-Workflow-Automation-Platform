"""Workflow management endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from api.main import limiter
from api.auth import get_current_user
from api.schemas import (
    WorkflowStartRequest,
    WorkflowStartResponse,
    WorkflowStatusResponse,
    ApprovalRequest,
    ApprovalResponse,
)
from kafka.producer import get_producer
from kafka.topics import WORKFLOW_CREATED
from workflows.runner import get_workflow_status, approve_workflow

router = APIRouter(prefix="/workflow", tags=["Workflow"])


@router.post("/start", response_model=WorkflowStartResponse)
@limiter.limit("10/minute")
async def start_workflow_endpoint(
    request: Request,
    body: WorkflowStartRequest,
    user: dict = Depends(get_current_user),
) -> WorkflowStartResponse:
    """Submit a new workflow. Published to Kafka and processed asynchronously."""
    import uuid
    session_id = str(uuid.uuid4())

    producer = await get_producer()
    await producer.publish(
        WORKFLOW_CREATED,
        {
            "session_id": session_id,
            "user_query": body.user_query,
            "user_id": user["user_id"],
        },
        key=session_id,
    )

    return WorkflowStartResponse(session_id=session_id)


@router.get("/status/{session_id}", response_model=WorkflowStatusResponse)
async def get_status(
    session_id: str,
    user: dict = Depends(get_current_user),
) -> WorkflowStatusResponse:
    """Poll the current status of a running workflow."""
    result = await get_workflow_status(session_id)
    if result.get("error") == "Session not found":
        raise HTTPException(status_code=404, detail="Session not found")

    # Users may only view their own workflows
    if result.get("user_id") and result["user_id"] != user["user_id"] and user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Access denied")

    return WorkflowStatusResponse(**{k: result[k] for k in WorkflowStatusResponse.model_fields if k in result})


@router.post("/approve", response_model=ApprovalResponse)
async def approve_endpoint(
    body: ApprovalRequest,
    user: dict = Depends(get_current_user),
) -> ApprovalResponse:
    """Approve a workflow that is waiting for human confirmation.

    Only the user who submitted the workflow (or an admin) may approve it.
    """
    result = await approve_workflow(body.session_id, requesting_user_id=user["user_id"], role=user["role"])
    if "error" in result:
        status_code = 403 if result["error"].startswith("Not authorized") else 400
        raise HTTPException(status_code=status_code, detail=result["error"])
    return ApprovalResponse(**result)
