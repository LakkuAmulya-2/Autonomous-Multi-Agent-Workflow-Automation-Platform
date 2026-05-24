"""Validator Agent — verifies execution results for correctness and hallucinations."""
from __future__ import annotations

import json
import re
from typing import Any

import structlog

from agents.base import BaseAgent

logger = structlog.get_logger(__name__)

_SYSTEM_PROMPT = """You are a strict AI output validator for an enterprise workflow system.
Your job is to evaluate whether an execution result is correct, complete, and free of hallucinations.

Evaluate on these criteria:
1. CORRECTNESS: Does the result logically address the task step?
2. COMPLETENESS: Are all required pieces of information present?
3. CONSISTENCY: Does it contradict any provided context?
4. HALLUCINATION: Does it contain invented facts, IDs, or data?

Respond with ONLY a JSON object:
{
  "passed": true | false,
  "score": 0.0-1.0,
  "issues": ["list of specific issues found, or empty if none"],
  "recommendation": "PROCEED | RETRY | ESCALATE"
}

Be strict. A score below 0.7 should fail.
"""


class ValidatorAgent(BaseAgent):
    name = "validator"

    async def run(self, state: dict[str, Any]) -> dict[str, Any]:
        plan = state.get("plan", [])
        current_step = state.get("current_step", 1)
        execution_result = state.get("execution_result", "")
        retrieved_docs = state.get("retrieved_docs", [])

        # current_step was incremented by executor, so the executed step is current_step - 1
        executed_step_idx = max(0, current_step - 1)
        step = plan[executed_step_idx] if executed_step_idx < len(plan) else ""

        context = "\n".join(retrieved_docs[:2]) if retrieved_docs else "No context available"

        llm = self._get_llm(step, state.get("token_usage", 0))
        messages = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"Task step: {step}\n\n"
                    f"Context provided: {context}\n\n"
                    f"Execution result to validate:\n{execution_result}"
                ),
            },
        ]

        raw = await self._invoke_llm(llm, messages)
        validation = self._parse_validation(raw)

        passed = validation.get("passed", False)
        score = validation.get("score", 0.0)
        issues = validation.get("issues", [])
        recommendation = validation.get("recommendation", "RETRY")

        logger.info(
            "validator.result",
            session_id=state.get("session_id"),
            step=executed_step_idx,
            passed=passed,
            score=score,
            recommendation=recommendation,
        )

        return {
            **state,
            "validation_status": passed,
            "validation_score": score,
            "validation_issues": issues,
            "validation_recommendation": recommendation,
            "error": None,
        }

    @staticmethod
    def _parse_validation(raw: str) -> dict:
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            pass

        match = re.search(r"\{.*?\}", raw, re.DOTALL)
        if match:
            try:
                return json.loads(match.group())
            except json.JSONDecodeError:
                pass

        # Infer from text
        passed = "pass" in raw.lower() or "correct" in raw.lower()
        return {
            "passed": passed,
            "score": 0.8 if passed else 0.4,
            "issues": [] if passed else ["Could not parse validation response"],
            "recommendation": "PROCEED" if passed else "RETRY",
        }
