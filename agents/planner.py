"""Planner Agent — decomposes user queries into ordered task plans."""
from __future__ import annotations

import json
import re
from typing import Any

import structlog

from agents.base import BaseAgent

logger = structlog.get_logger(__name__)

_SYSTEM_PROMPT = """You are an expert AI task planner for an enterprise workflow system.
Your job is to break down a user's request into a clear, ordered list of executable steps.

Rules:
- Each step must be specific and actionable
- Include what tools or data sources are needed per step
- Steps should be sequential and logically ordered
- Maximum 8 steps per plan
- Output ONLY a JSON array of step strings, nothing else

Example output:
["Search for available flights from NYC to London on 2024-03-15",
 "Compare flight prices and select best option",
 "Book the selected flight for passenger John Doe",
 "Send booking confirmation email to john@example.com",
 "Generate a travel summary report"]
"""


class PlannerAgent(BaseAgent):
    name = "planner"

    async def run(self, state: dict[str, Any]) -> dict[str, Any]:
        user_query = state.get("user_query", "")
        session_id = state.get("session_id", "")

        # Check for similar historical workflows to inform planning
        context_hint = ""
        if state.get("similar_workflows"):
            context_hint = (
                "\n\nSimilar past workflows for reference:\n"
                + "\n".join(
                    f"- {w.get('query', '')}" for w in state["similar_workflows"][:3]
                )
            )

        llm = self._get_llm(user_query)
        messages = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"Create a plan for: {user_query}{context_hint}",
            },
        ]

        raw = await self._invoke_llm(llm, messages)

        # Parse JSON plan
        plan = self._parse_plan(raw)
        logger.info("planner.plan_created", session_id=session_id, steps=len(plan))

        return {
            **state,
            "plan": plan,
            "current_step": 0,
            "error": None,
        }

    @staticmethod
    def _parse_plan(raw: str) -> list[str]:
        # Try direct JSON parse
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return [str(s) for s in parsed]
        except json.JSONDecodeError:
            pass

        # Fallback: extract JSON array from text
        match = re.search(r"\[.*?\]", raw, re.DOTALL)
        if match:
            try:
                parsed = json.loads(match.group())
                if isinstance(parsed, list):
                    return [str(s) for s in parsed]
            except json.JSONDecodeError:
                pass

        # Last resort: split on numbered lines
        lines = [
            re.sub(r"^\d+[.)]\s*", "", line).strip()
            for line in raw.strip().split("\n")
            if line.strip() and not line.strip().startswith("[")
        ]
        return lines or [raw]
