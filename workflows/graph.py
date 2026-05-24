"""LangGraph workflow graph — wires all agents into an orchestrated pipeline.

Flow:
    START → planner → retriever → executor → validator
                                                 ↓ (fail + retry < 3)
                                            reflection → retriever
                                                 ↓ (pass)
                                   [needs approval?] → wait_approval
                                         [approved or not needed]
                                                 ↓
                               [more steps?] → retriever (loop)
                                                 ↓ (done)
                                            reporter → END
"""
from __future__ import annotations

from typing import Any, Literal

import structlog
from langgraph.graph import StateGraph, END

from workflows.state import AgentState
from agents.planner import PlannerAgent
from agents.retriever import RetrieverAgent
from agents.executor import ExecutorAgent
from agents.validator import ValidatorAgent
from agents.reporter import ReporterAgent
from agents.reflection import ReflectionAgent
from memory.redis_memory import get_redis_memory
from memory.neo4j_memory import get_neo4j_memory

logger = structlog.get_logger(__name__)

_MAX_RETRIES = 3

# Agent singletons
_planner = PlannerAgent()
_retriever = RetrieverAgent()
_executor = ExecutorAgent()
_validator = ValidatorAgent()
_reporter = ReporterAgent()
_reflection = ReflectionAgent()


# ── Node functions ───────────────────────────────────────────────────────────

async def node_planner(state: AgentState) -> AgentState:
    redis = await get_redis_memory()
    neo4j = await get_neo4j_memory()

    # Load historical context for smarter planning.
    # Passing only the first 5 words is a rough heuristic — Neo4j similarity works
    # better on short keyword lists than on full query sentences (the embedding
    # index we built is on 3-gram shingles of plan step tokens). Good enough for now.
    similar = await neo4j.get_similar_workflows(
        state.get("user_query", "").split()[:5]
    )
    state = {**state, "similar_workflows": similar}

    result = await _planner.safe_run(state)
    await neo4j.record_agent_execution(
        state["session_id"], "planner", "plan_creation",
        f"{len(result.get('plan', []))} steps planned"
    )
    await redis.save_state(state["session_id"], result)
    return result


async def node_retriever(state: AgentState) -> AgentState:
    result = await _retriever.safe_run(state)
    redis = await get_redis_memory()
    await redis.save_state(state["session_id"], result)
    return result


async def node_executor(state: AgentState) -> AgentState:
    result = await _executor.safe_run(state)
    neo4j = await get_neo4j_memory()
    current_step = state.get("current_step", 0)
    plan = state.get("plan", [])
    step_desc = plan[current_step] if current_step < len(plan) else "unknown step"
    await neo4j.record_agent_execution(
        state["session_id"], "executor", step_desc,
        result.get("execution_result", "")[:200]
    )
    redis = await get_redis_memory()
    await redis.save_state(state["session_id"], result)
    return result


async def node_validator(state: AgentState) -> AgentState:
    result = await _validator.safe_run(state)
    redis = await get_redis_memory()
    await redis.save_state(state["session_id"], result)
    return result


async def node_reflection(state: AgentState) -> AgentState:
    result = await _reflection.safe_run(state)
    neo4j = await get_neo4j_memory()
    await neo4j.record_delegation(
        state["session_id"], "validator", "reflection", "validation failed"
    )
    redis = await get_redis_memory()
    await redis.save_state(state["session_id"], result)
    return result


async def node_wait_approval(state: AgentState) -> AgentState:
    """Pause and mark workflow as waiting for human approval.

    LangGraph doesn't block async execution natively — this node just marks the
    state and returns immediately. The graph then sits idle at this node until
    the POST /workflow/{id}/approve endpoint calls approve_workflow(), which
    resumes execution by re-invoking the compiled graph from the saved state.
    See workflows/runner.py for the resume logic.
    """
    # HACK: if the workflow stays here for >30 min we never time it out.
    #       Should add a scheduled job that marks stale approvals as rejected.
    #       Low priority for now — the customer success team manually monitors.
    logger.info("workflow.awaiting_approval", session_id=state.get("session_id"))
    redis = await get_redis_memory()
    updated = {**state, "workflow_status": "waiting_approval"}
    await redis.save_state(state["session_id"], updated)
    return updated


async def node_reporter(state: AgentState) -> AgentState:
    result = await _reporter.safe_run(state)
    neo4j = await get_neo4j_memory()
    await neo4j.record_workflow_completion(
        state["session_id"],
        "completed",
        result.get("final_response", "")[:300],
    )
    updated = {**result, "workflow_status": "completed"}
    redis = await get_redis_memory()
    await redis.save_state(state["session_id"], updated)
    return updated


# ── Edge routing functions ───────────────────────────────────────────────────

def route_after_validator(
    state: AgentState,
) -> Literal["reflection", "wait_approval", "retriever", "reporter"]:
    validation_passed = state.get("validation_status", False)
    retry_count = state.get("retry_count", 0)
    recommendation = state.get("validation_recommendation", "RETRY")

    if not validation_passed:
        if retry_count < _MAX_RETRIES and recommendation != "ESCALATE":
            return "reflection"
        # Max retries or escalation → skip to reporter with failure notes
        return "reporter"

    if state.get("requires_human_approval") and not state.get("human_approved"):
        return "wait_approval"

    plan = state.get("plan", [])
    current_step = state.get("current_step", 0)
    if current_step < len(plan):
        return "retriever"

    return "reporter"


def route_after_approval(
    state: AgentState,
) -> Literal["retriever", "reporter"]:
    if not state.get("human_approved", False):
        # Still waiting — this branch shouldn't normally be reached; route to reporter
        return "reporter"

    plan = state.get("plan", [])
    current_step = state.get("current_step", 0)
    if current_step < len(plan):
        return "retriever"
    return "reporter"


def route_after_planner(state: AgentState) -> Literal["retriever", "reporter"]:
    if state.get("error") or not state.get("plan"):
        return "reporter"
    return "retriever"


# ── Build graph ──────────────────────────────────────────────────────────────

def build_workflow() -> StateGraph:
    graph = StateGraph(AgentState)

    graph.add_node("planner", node_planner)
    graph.add_node("retriever", node_retriever)
    graph.add_node("executor", node_executor)
    graph.add_node("validator", node_validator)
    graph.add_node("reflection", node_reflection)
    graph.add_node("wait_approval", node_wait_approval)
    graph.add_node("reporter", node_reporter)

    graph.set_entry_point("planner")

    graph.add_conditional_edges(
        "planner",
        route_after_planner,
        {"retriever": "retriever", "reporter": "reporter"},
    )

    graph.add_edge("retriever", "executor")
    graph.add_edge("executor", "validator")

    graph.add_conditional_edges(
        "validator",
        route_after_validator,
        {
            "reflection": "reflection",
            "wait_approval": "wait_approval",
            "retriever": "retriever",
            "reporter": "reporter",
        },
    )

    graph.add_edge("reflection", "retriever")

    graph.add_conditional_edges(
        "wait_approval",
        route_after_approval,
        {"retriever": "retriever", "reporter": "reporter"},
    )

    graph.add_edge("reporter", END)

    return graph


def compile_workflow():
    """Return a compiled, runnable LangGraph app."""
    return build_workflow().compile()
