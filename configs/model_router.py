"""Routes tasks to cheap or expensive models based on complexity.

2025-02-14: Originally used prompt length as the sole routing signal — anything
over 800 tokens went to GPT-4o. Switched to keyword + budget-aware approach
after we got a $400 bill in one week from the staging environment hammering GPT-4o
for trivial summarisation tasks. The keyword heuristic is imperfect (misses
"write a thorough comparison" type phrasings) but cuts cost by ~60% in practice.

TODO: replace keyword matching with a cheap GPT-4o-mini classifier call that
scores complexity 1-5. Too expensive to build right now but would improve routing
accuracy significantly for ambiguous tasks.
"""
from __future__ import annotations

from configs.settings import get_settings

settings = get_settings()

# Keywords that signal a complex task requiring GPT-4o.
# Deliberately kept as a flat set — ordering doesn't matter, membership check is O(1).
_COMPLEX_SIGNALS = {
    "analyze", "synthesize", "reason", "compare", "evaluate",
    "research", "plan", "strategy", "multi-step", "complex",
    "comprehensive", "detailed", "audit", "investigate",
}


def select_model(task_description: str, token_count: int = 0) -> str:
    """Return the appropriate model name for a task.

    Simple heuristic: use the complex model when the task description
    contains complexity signals OR when the accumulated token count is
    already high (context is getting long and dense).
    """
    if token_count > settings.token_budget_warn:
        # Large context → use complex model for better compression quality
        return settings.model_complex

    desc_lower = task_description.lower()
    if any(signal in desc_lower for signal in _COMPLEX_SIGNALS):
        return settings.model_complex

    return settings.model_simple


def get_embedding_model() -> str:
    return "text-embedding-3-small"
