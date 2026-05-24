"""LangSmith tracing helpers and agent execution decorators."""
from __future__ import annotations

import functools
import time
from typing import Any, Callable

import structlog

from configs.settings import get_settings
from monitoring.metrics import (
    agent_invocations_total,
    agent_latency_seconds,
    tool_calls_total,
    tool_latency_seconds,
    validation_results,
    validation_score_summary,
)

logger = structlog.get_logger(__name__)


def traced_agent(agent_name: str):
    """Decorator that records Prometheus metrics for any agent `run` method."""
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        async def wrapper(self, state: dict[str, Any]) -> dict[str, Any]:
            start = time.monotonic()
            try:
                result = await func(self, state)
                elapsed = time.monotonic() - start
                status = "failure" if result.get("error") else "success"
                agent_invocations_total.labels(agent_name=agent_name, status=status).inc()
                agent_latency_seconds.labels(agent_name=agent_name).observe(elapsed)
                return result
            except Exception as exc:
                elapsed = time.monotonic() - start
                agent_invocations_total.labels(agent_name=agent_name, status="failure").inc()
                agent_latency_seconds.labels(agent_name=agent_name).observe(elapsed)
                raise

        return wrapper
    return decorator


def traced_tool(tool_name: str):
    """Decorator for tool functions."""
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        async def wrapper(*args, **kwargs) -> Any:
            start = time.monotonic()
            try:
                result = await func(*args, **kwargs)
                elapsed = time.monotonic() - start
                tool_calls_total.labels(tool_name=tool_name, status="success").inc()
                tool_latency_seconds.labels(tool_name=tool_name).observe(elapsed)
                return result
            except Exception as exc:
                elapsed = time.monotonic() - start
                tool_calls_total.labels(tool_name=tool_name, status="failure").inc()
                tool_latency_seconds.labels(tool_name=tool_name).observe(elapsed)
                raise

        return wrapper
    return decorator


def record_validation(passed: bool, score: float, recommendation: str) -> None:
    result = "pass" if passed else ("escalate" if recommendation == "ESCALATE" else "fail")
    validation_results.labels(result=result).inc()
    validation_score_summary.observe(score)
