"""WebSocket handler for real-time workflow event streaming."""
from __future__ import annotations

import json

import structlog
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from jose import JWTError, jwt

from configs.settings import get_settings
from workflows.runner import stream_workflow_events

router = APIRouter(tags=["WebSocket"])
logger = structlog.get_logger(__name__)


def _verify_ws_token(token: str) -> dict | None:
    settings = get_settings()
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except JWTError:
        return None


@router.websocket("/ws/workflow/{session_id}")
async def workflow_stream(websocket: WebSocket, session_id: str) -> None:
    """Stream real-time workflow state updates over WebSocket.

    Client must send JWT token as first message after connecting.
    """
    await websocket.accept()

    # Expect auth token as first message
    try:
        auth_msg = await websocket.receive_text()
        payload = json.loads(auth_msg)
        token = payload.get("token", "")
    except Exception:
        await websocket.close(code=1008, reason="Auth required")
        return

    user = _verify_ws_token(token)
    if not user:
        await websocket.close(code=1008, reason="Invalid token")
        return

    logger.info(
        "ws.stream.started",
        session_id=session_id,
        user=user.get("username"),
    )

    try:
        async for event in stream_workflow_events(session_id):
            await websocket.send_text(json.dumps(event))
            if event.get("event") in ("completed", "failed", "timeout"):
                break
    except WebSocketDisconnect:
        logger.info("ws.stream.disconnected", session_id=session_id)
    except Exception as exc:
        logger.error("ws.stream.error", session_id=session_id, error=str(exc))
        try:
            await websocket.send_text(json.dumps({"event": "error", "message": str(exc)}))
        except Exception:
            pass
    finally:
        try:
            await websocket.close()
        except Exception:
            pass
