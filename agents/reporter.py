"""Reporter Agent — compiles the final structured report from all agent outputs."""
from __future__ import annotations

from typing import Any

import structlog

from agents.base import BaseAgent

logger = structlog.get_logger(__name__)

_SYSTEM_PROMPT = """You are an enterprise report generation agent.
Your job is to compile a clear, professional final report summarizing a completed workflow.

The report must include:
1. EXECUTIVE SUMMARY (2-3 sentences)
2. WORKFLOW STEPS COMPLETED (bullet list)
3. KEY RESULTS & FINDINGS
4. ACTIONS TAKEN (tools used, bookings made, emails sent, etc.)
5. VALIDATION STATUS
6. RECOMMENDATIONS (if any)

Format it in clean markdown. Be professional and concise.
"""


class ReporterAgent(BaseAgent):
    name = "reporter"

    async def run(self, state: dict[str, Any]) -> dict[str, Any]:
        user_query = state.get("user_query", "")
        plan = state.get("plan", [])
        execution_result = state.get("execution_result", "")
        validation_status = state.get("validation_status", False)
        validation_score = state.get("validation_score", 0.0)
        validation_issues = state.get("validation_issues", [])
        retrieved_docs = state.get("retrieved_docs", [])
        session_id = state.get("session_id", "")

        plan_summary = "\n".join(f"  {i+1}. {step}" for i, step in enumerate(plan))
        issues_text = "\n".join(f"  - {iss}" for iss in validation_issues) or "  None"
        context_text = retrieved_docs[0] if retrieved_docs else "No context retrieved"

        llm = self._get_llm("generate comprehensive report", state.get("token_usage", 0))
        messages = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"Original Request: {user_query}\n\n"
                    f"Plan Executed:\n{plan_summary}\n\n"
                    f"Execution Result:\n{execution_result}\n\n"
                    f"Relevant Context Used:\n{context_text}\n\n"
                    f"Validation: {'PASSED' if validation_status else 'FAILED'} "
                    f"(score: {validation_score:.2f})\n"
                    f"Issues:\n{issues_text}\n\n"
                    f"Generate the final workflow report."
                ),
            },
        ]

        report = await self._invoke_llm(llm, messages)

        logger.info(
            "reporter.report_generated",
            session_id=session_id,
            report_len=len(report),
        )

        return {
            **state,
            "final_response": report,
            "error": None,
        }
