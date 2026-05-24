"""Token budget manager — compresses context before hitting LLM cost cliffs."""
from __future__ import annotations

import structlog
from langchain_openai import ChatOpenAI

from configs.settings import get_settings

logger = structlog.get_logger(__name__)


class TokenBudgetManager:
    def __init__(self) -> None:
        self._settings = get_settings()

    def check_budget(self, token_count: int) -> str:
        """Return 'ok' | 'warn' | 'compress' | 'stop'."""
        if token_count >= self._settings.token_budget_hard_stop:
            return "stop"
        if token_count >= self._settings.token_budget_compress:
            return "compress"
        if token_count >= self._settings.token_budget_warn:
            return "warn"
        return "ok"

    async def compress_context(
        self, messages: list[dict[str, str]], keep_last_n: int = 10
    ) -> list[dict[str, str]]:
        """Summarize older messages to reduce token usage.

        Keeps the system prompt, summarizes middle messages, and appends
        the last `keep_last_n` messages verbatim so recent context is preserved.
        """
        if len(messages) <= keep_last_n + 1:
            return messages

        system_msgs = [m for m in messages if m["role"] == "system"]
        tail = messages[-keep_last_n:]
        middle = messages[len(system_msgs): len(messages) - keep_last_n]

        if not middle:
            return messages

        combined = "\n".join(
            f"{m['role'].upper()}: {m['content']}" for m in middle
        )

        llm = ChatOpenAI(
            model=self._settings.model_simple,
            api_key=self._settings.openai_api_key,
        )
        summary_prompt = (
            "Summarize the following conversation history concisely, "
            "preserving all important facts and decisions:\n\n" + combined
        )
        summary = await llm.ainvoke(summary_prompt)
        summary_text = summary.content if hasattr(summary, "content") else str(summary)

        compressed = system_msgs + [
            {"role": "assistant", "content": f"[COMPRESSED HISTORY] {summary_text}"}
        ] + tail

        logger.info(
            "token_budget.compressed",
            original_count=len(messages),
            compressed_count=len(compressed),
        )
        return compressed
