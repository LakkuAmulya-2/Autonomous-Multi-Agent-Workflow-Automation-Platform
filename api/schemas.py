"""Pydantic request/response schemas with input validation."""
from __future__ import annotations

import re
from typing import Any, Annotated

from pydantic import BaseModel, Field, field_validator

# ── Prompt injection guard ────────────────────────────────────────────────────

_INJECTION_PATTERNS: list[re.Pattern] = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions?", re.I),
    re.compile(r"forget\s+(everything|all\s+previous)", re.I),
    re.compile(r"you\s+are\s+now\s+(a\s+)?(?!an?\s+AI)", re.I),
    re.compile(r"new\s+system\s+prompt", re.I),
    re.compile(r"<\s*/?\s*system\s*>", re.I),
    re.compile(r"\[INST\]|\[/INST\]", re.I),
    re.compile(r"###\s*instruction", re.I),
    re.compile(r"disregard\s+(all\s+)?previous", re.I),
]


def _check_prompt_injection(value: str) -> str:
    for pattern in _INJECTION_PATTERNS:
        if pattern.search(value):
            raise ValueError(
                "Query contains content that resembles a prompt injection attempt. "
                "Please rephrase your request."
            )
    return value.strip()


# ── Auth schemas ──────────────────────────────────────────────────────────────

class LoginRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9_\-]+$")
    password: str = Field(..., min_length=8, max_length=128)


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9_\-]+$")
    password: str = Field(..., min_length=8, max_length=128)


class RegisterResponse(BaseModel):
    user_id: str
    username: str
    message: str = "Account created. Use /auth/login to obtain a token."


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


# ── Workflow schemas ──────────────────────────────────────────────────────────

class WorkflowStartRequest(BaseModel):
    user_query: str = Field(..., min_length=3, max_length=2000)

    @field_validator("user_query")
    @classmethod
    def no_prompt_injection(cls, v: str) -> str:
        return _check_prompt_injection(v)


class WorkflowStartResponse(BaseModel):
    session_id: str
    status: str = "started"
    message: str = "Workflow started. Connect to /ws/workflow/{session_id} for real-time updates."


class WorkflowStatusResponse(BaseModel):
    session_id: str
    status: str
    current_step: int
    plan: list[str]
    requires_human_approval: bool
    validation_status: bool | None
    final_response: str
    error: str | None
    retry_count: int


class ApprovalRequest(BaseModel):
    session_id: str


class ApprovalResponse(BaseModel):
    session_id: str
    status: str


# ── Knowledge schemas ─────────────────────────────────────────────────────────

class IngestRequest(BaseModel):
    documents: list[dict[str, Any]] = Field(
        ...,
        description="List of {'id': str, 'text': str, 'metadata': dict}",
        min_length=1,
        max_length=100,
    )


class IngestResponse(BaseModel):
    chunks_indexed: int


# ── Health schema ─────────────────────────────────────────────────────────────

class HealthResponse(BaseModel):
    status: str = "ok"
    version: str = "1.0.0"
    components: dict[str, str]
