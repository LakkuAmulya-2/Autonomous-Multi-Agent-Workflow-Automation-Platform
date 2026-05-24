"""Unit tests for token budget manager."""
import pytest
from unittest.mock import patch
from memory.token_budget import TokenBudgetManager


@pytest.fixture
def budget():
    return TokenBudgetManager()


class TestTokenBudgetManager:

    def test_ok_status_below_warn(self, budget):
        assert budget.check_budget(50_000) == "ok"

    def test_warn_status(self, budget):
        assert budget.check_budget(80_001) == "warn"

    def test_compress_status(self, budget):
        assert budget.check_budget(100_001) == "compress"

    def test_stop_status(self, budget):
        assert budget.check_budget(120_001) == "stop"

    @pytest.mark.asyncio
    async def test_compress_context_short_messages_unchanged(self, budget):
        messages = [
            {"role": "system", "content": "You are an assistant"},
            {"role": "user", "content": "Hello"},
            {"role": "assistant", "content": "Hi there"},
        ]
        result = await budget.compress_context(messages, keep_last_n=10)
        assert result == messages

    @pytest.mark.asyncio
    async def test_compress_context_reduces_long_history(self, budget):
        # Build a long history
        messages = [{"role": "system", "content": "System prompt"}]
        for i in range(30):
            messages.append({"role": "user", "content": f"Message {i}"})
            messages.append({"role": "assistant", "content": f"Response {i}"})

        with patch("memory.token_budget.ChatOpenAI") as mock_llm_class:
            mock_instance = mock_llm_class.return_value
            mock_response = type("R", (), {"content": "SUMMARY OF HISTORY"})()
            mock_instance.ainvoke = lambda x: mock_response

            result = await budget.compress_context(messages, keep_last_n=5)
            assert len(result) < len(messages)
