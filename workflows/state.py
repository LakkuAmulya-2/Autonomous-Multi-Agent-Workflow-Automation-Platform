"""LangGraph state schema for the multi-agent workflow."""
from __future__ import annotations

from typing import Any
from typing_extensions import TypedDict


class AgentState(TypedDict, total=False):
    # Identity
    session_id: str
    user_id: str

    # Input
    user_query: str

    # Planning
    plan: list[str]
    current_step: int
    similar_workflows: list[dict[str, Any]]

    # Retrieval
    retrieved_docs: list[str]

    # Execution
    execution_result: str
    requires_human_approval: bool
    human_approved: bool

    # Validation
    validation_status: bool
    validation_score: float
    validation_issues: list[str]
    validation_recommendation: str

    # Output
    final_response: str

    # Control
    retry_count: int
    token_usage: int
    error: str | None
    workflow_status: str  # "running" | "waiting_approval" | "completed" | "failed"
