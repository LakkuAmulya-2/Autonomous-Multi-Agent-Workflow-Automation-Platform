"""Base class shared by all specialized agents.

2025-03-08: pulled token tracking out of each agent and into BaseAgent._invoke_llm
after we noticed Executor and Planner were double-counting tokens (each had its own
counter that didn't feed into the global budget). Centralising here fixed the budget
alerts going off too early.
"""
from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import Any

import structlog
from langchain_openai import ChatOpenAI
from tenacity import retry, stop_after_attempt, wait_exponential

from configs.model_router import select_model
from configs.settings import get_settings
from memory.token_budget import TokenBudgetManager
from monitoring.metrics import (
    agent_invocations_total,
    agent_latency_seconds,
    llm_tokens_used,
    llm_requests_total,
    token_budget_events,
)

logger = structlog.get_logger(__name__)


class BaseAgent(ABC):
    name: str = "base"

    def __init__(self) -> None:
        self._settings = get_settings()
        self._budget = TokenBudgetManager()
        # Accumulates real token counts across _invoke_llm calls within one safe_run
        self._session_tokens: int = 0

    def _get_llm(self, task: str = "", token_count: int = 0) -> ChatOpenAI:
        model = select_model(task, token_count)
        return ChatOpenAI(
            model=model,
            api_key=self._settings.openai_api_key,
            temperature=0.2,
        )

    # FIXME: tenacity retries on ANY exception, including OpenAI 400 bad request.
    #        We should only retry on 429/503. Add retry_if_exception_type once
    #        we pin to openai>=1.3 which exposes typed exception classes.
    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=8))
    async def _invoke_llm(self, llm: ChatOpenAI, messages: list[dict]) -> str:
        """Invoke the LLM, track token usage, and emit metrics."""
        model_name = llm.model_name
        try:
            response = await llm.ainvoke(messages)
            content = response.content if hasattr(response, "content") else str(response)

            # Extract real token counts from OpenAI response metadata
            tokens_total = 0
            tokens_prompt = 0
            tokens_completion = 0
            if hasattr(response, "response_metadata"):
                usage = response.response_metadata.get("token_usage", {})
                tokens_prompt = usage.get("prompt_tokens", 0)
                tokens_completion = usage.get("completion_tokens", 0)
                tokens_total = usage.get("total_tokens", tokens_prompt + tokens_completion)

            self._session_tokens += tokens_total

            # TODO: switch to response_metadata["usage"] once langchain-openai >= 0.2
            #       standardises the key name across providers (it's "token_usage" for
            #       OpenAI but "usage_metadata" for Anthropic/Gemini wrappers).
            if tokens_prompt:
                llm_tokens_used.labels(model=model_name, type="prompt").inc(tokens_prompt)
            if tokens_completion:
                llm_tokens_used.labels(model=model_name, type="completion").inc(tokens_completion)

            llm_requests_total.labels(model=model_name, status="success").inc()
            return content

        except Exception:
            llm_requests_total.labels(model=model_name, status="error").inc()
            raise

    @abstractmethod
    async def run(self, state: dict[str, Any]) -> dict[str, Any]:
        """Execute the agent and return updated state."""

    async def safe_run(self, state: dict[str, Any]) -> dict[str, Any]:
        """Run with timing, error capture, budget check, and full metrics emission."""
        start = time.monotonic()
        session_id = state.get("session_id", "unknown")
        self._session_tokens = 0  # reset per-invocation token accumulator

        # Check token budget before running
        current_tokens = state.get("token_usage", 0)
        budget_status = self._budget.check_budget(current_tokens)

        if budget_status == "stop":
            token_budget_events.labels(event="stop").inc()
            logger.error("agent.budget_stop", agent=self.name, session_id=session_id)
            return {**state, "error": f"Token budget exceeded. Workflow stopped by {self.name}."}

        if budget_status == "warn":
            token_budget_events.labels(event="warn").inc()
            logger.warning("agent.budget_warn", agent=self.name, tokens=current_tokens)

        if budget_status == "compress":
            token_budget_events.labels(event="compress").inc()
            logger.warning("agent.budget_compress", agent=self.name, tokens=current_tokens)

        try:
            result = await self.run(state)
            elapsed = time.monotonic() - start

            # Update token_usage in state with real counts from this run
            new_token_total = current_tokens + self._session_tokens
            result = {**result, "token_usage": new_token_total}

            # Emit success metrics
            agent_invocations_total.labels(agent_name=self.name, status="success").inc()
            agent_latency_seconds.labels(agent_name=self.name).observe(elapsed)

            logger.info(
                "agent.completed",
                agent=self.name,
                session_id=session_id,
                elapsed=round(elapsed, 3),
                tokens_this_run=self._session_tokens,
                tokens_total=new_token_total,
            )
            return result

        except Exception as exc:
            elapsed = time.monotonic() - start
            agent_invocations_total.labels(agent_name=self.name, status="failure").inc()
            agent_latency_seconds.labels(agent_name=self.name).observe(elapsed)

            logger.error(
                "agent.failed",
                agent=self.name,
                session_id=session_id,
                elapsed=round(elapsed, 3),
                error=str(exc),
            )
            retry_count = state.get("retry_count", 0) + 1
            return {
                **state,
                "retry_count": retry_count,
                "error": f"{self.name} failed: {exc}",
            }
