"""Executor Agent — uses tools to carry out each plan step."""
from __future__ import annotations

import json
from typing import Any

import structlog
from langchain_openai import ChatOpenAI

from agents.base import BaseAgent
from configs.settings import get_settings
from tools.registry import get_tools_for_task

logger = structlog.get_logger(__name__)

_SYSTEM_PROMPT = """You are an AI execution agent with access to enterprise tools.
Your job is to execute a specific task step using the available tools.

Instructions:
1. Analyze the task step carefully
2. Select the most appropriate tool(s)
3. Call tools with correct parameters
4. Synthesize tool results into a clear action summary
5. If no tool is appropriate, execute the step analytically

Always be precise with tool arguments. Validate outputs before reporting.
"""


class ExecutorAgent(BaseAgent):
    name = "executor"

    async def run(self, state: dict[str, Any]) -> dict[str, Any]:
        plan = state.get("plan", [])
        current_step = state.get("current_step", 0)
        retrieved_docs = state.get("retrieved_docs", [])

        if not plan:
            return {**state, "execution_result": "No plan to execute", "error": None}

        step = plan[current_step] if current_step < len(plan) else plan[-1]
        context = "\n".join(retrieved_docs[:2]) if retrieved_docs else ""

        # Select tools relevant to this step
        tools = get_tools_for_task(step)
        settings = get_settings()

        from configs.model_router import select_model
        model = select_model(step, state.get("token_usage", 0))

        # temperature=0 for tool calls — deterministic tool selection matters more
        # than creative output here. Executor is a plumbing agent, not a creative one.
        llm = ChatOpenAI(
            model=model,
            api_key=settings.openai_api_key,
            temperature=0,
        ).bind_tools([t for t in tools])

        messages = [
            {"role": "system", "content": _SYSTEM_PROMPT},
        ]
        if context:
            messages.append(
                {"role": "user", "content": f"Relevant context:\n{context}"}
            )
        messages.append(
            {"role": "user", "content": f"Execute this step: {step}"}
        )

        response = await llm.ainvoke(messages)

        # Handle tool calls
        tool_results = []
        if hasattr(response, "tool_calls") and response.tool_calls:
            for tc in response.tool_calls:
                tool_name = tc["name"]
                tool_args = tc["args"]

                from tools.registry import get_tool_by_name
                tool = get_tool_by_name(tool_name)
                if tool:
                    try:
                        result = await tool.ainvoke(tool_args)
                        tool_results.append(f"[{tool_name}] {result}")
                        logger.info(
                            "executor.tool_called",
                            tool=tool_name,
                            session_id=state.get("session_id"),
                        )
                    except Exception as e:
                        tool_results.append(f"[{tool_name}] ERROR: {e}")
                        logger.error("executor.tool_error", tool=tool_name, error=str(e))
                        # NOTE: we don't increment retry_count here — a tool error is not
                        # the same as a validation failure. The validator will mark the
                        # step as failed and trigger retry through the normal graph path.

        # Build execution result
        if tool_results:
            execution_result = f"Step: {step}\n\nTool Results:\n" + "\n\n".join(tool_results)
        else:
            content = response.content if hasattr(response, "content") else str(response)
            execution_result = f"Step: {step}\n\nAnalysis: {content}"

        # Advance to next step
        next_step = current_step + 1
        requires_approval = self._needs_human_approval(step, execution_result)

        logger.info(
            "executor.step_completed",
            session_id=state.get("session_id"),
            step=current_step,
            next_step=next_step,
            requires_approval=requires_approval,
        )

        return {
            **state,
            "execution_result": execution_result,
            "current_step": next_step,
            "requires_human_approval": requires_approval,
            "error": None,
        }

    @staticmethod
    def _needs_human_approval(step: str, result: str) -> bool:
        """Flag irreversible actions for human review."""
        high_risk_keywords = {
            "book", "purchase", "buy", "pay", "delete", "remove",
            "send email", "wire transfer", "deploy", "terminate",
        }
        step_lower = step.lower()
        return any(kw in step_lower for kw in high_risk_keywords)
