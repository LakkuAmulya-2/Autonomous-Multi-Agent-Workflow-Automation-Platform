"""Reflection Agent — self-corrects reasoning before retrying failed steps."""
from __future__ import annotations

from typing import Any

import structlog

from agents.base import BaseAgent

logger = structlog.get_logger(__name__)

_SYSTEM_PROMPT = """You are a reflection and self-correction agent.
A previous agent step failed or produced poor results. Analyze what went wrong
and produce a corrective action plan.

Respond with:
1. ROOT CAUSE: What specifically went wrong
2. CORRECTION: What should be done differently
3. REVISED_STEP: An improved version of the failed step (single string)
"""


class ReflectionAgent(BaseAgent):
    name = "reflection"

    async def run(self, state: dict[str, Any]) -> dict[str, Any]:
        plan = state.get("plan", [])
        current_step = state.get("current_step", 0)
        execution_result = state.get("execution_result", "")
        validation_issues = state.get("validation_issues", [])
        error = state.get("error", "")

        # The step that failed is current_step - 1 (executor already incremented)
        failed_step_idx = max(0, current_step - 1)
        failed_step = plan[failed_step_idx] if failed_step_idx < len(plan) else ""
        issues_text = "\n".join(validation_issues) if validation_issues else error

        llm = self._get_llm("reflect and correct", state.get("token_usage", 0))
        messages = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"Failed step: {failed_step}\n\n"
                    f"What was produced:\n{execution_result}\n\n"
                    f"Issues identified:\n{issues_text}\n\n"
                    f"Analyze and provide corrections."
                ),
            },
        ]

        reflection = await self._invoke_llm(llm, messages)

        # Extract revised step if present
        revised_step = failed_step
        for line in reflection.split("\n"):
            if "REVISED_STEP:" in line:
                revised_step = line.replace("REVISED_STEP:", "").strip()
                break

        # Replace the failed step in plan with the revised version
        new_plan = list(plan)
        if failed_step_idx < len(new_plan):
            new_plan[failed_step_idx] = revised_step

        logger.info(
            "reflection.corrected",
            session_id=state.get("session_id"),
            step=failed_step_idx,
            revised=revised_step != failed_step,
        )

        return {
            **state,
            "plan": new_plan,
            "current_step": failed_step_idx,  # re-run the (now corrected) step
            "retry_count": state.get("retry_count", 0) + 1,
            "execution_result": "",
            "validation_status": False,
            "error": None,
        }
