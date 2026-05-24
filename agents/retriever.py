"""Retriever Agent — fetches relevant context from the knowledge base for each plan step."""
from __future__ import annotations

from typing import Any

import structlog

from agents.base import BaseAgent
from retrieval.retriever import Retriever

logger = structlog.get_logger(__name__)

_RETRIEVER = Retriever(top_k=5, score_threshold=0.25)

_SYSTEM_PROMPT = """You are a context synthesis agent.
Given retrieved document chunks and a task step, extract and summarize the
information most relevant to completing that step.
Be concise. Only include information that is directly useful.
If no relevant context exists, say "No relevant context found."
"""


class RetrieverAgent(BaseAgent):
    name = "retriever"

    async def run(self, state: dict[str, Any]) -> dict[str, Any]:
        plan = state.get("plan", [])
        current_step = state.get("current_step", 0)
        user_query = state.get("user_query", "")

        if not plan:
            return {**state, "retrieved_docs": [], "error": "No plan to retrieve context for"}

        step = plan[current_step] if current_step < len(plan) else plan[-1]

        # Retrieve from vector store
        raw_chunks = await _RETRIEVER.retrieve(f"{user_query} {step}")

        if not raw_chunks:
            return {**state, "retrieved_docs": [], "error": None}

        # Synthesize context with LLM
        context_text = "\n\n".join(
            f"[Relevance: {c['score']:.2f}]\n{c['text']}" for c in raw_chunks
        )

        llm = self._get_llm(step, state.get("token_usage", 0))
        messages = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"Task step: {step}\n\n"
                    f"Retrieved context:\n{context_text}\n\n"
                    f"Extract the relevant information for completing this step."
                ),
            },
        ]
        synthesized = await self._invoke_llm(llm, messages)

        logger.info(
            "retriever.synthesized",
            session_id=state.get("session_id"),
            step=current_step,
            chunks=len(raw_chunks),
        )

        return {
            **state,
            "retrieved_docs": [synthesized] + [c["text"] for c in raw_chunks],
            "error": None,
        }
