"""Unit tests for model router."""
import pytest
from configs.model_router import select_model


class TestModelRouter:

    def test_simple_task_returns_mini(self):
        model = select_model("Send a quick email")
        assert "mini" in model

    def test_complex_task_returns_full(self):
        model = select_model("Analyze and synthesize a comprehensive competitive strategy")
        assert "mini" not in model

    def test_high_token_count_returns_full(self):
        model = select_model("Do something", token_count=90_000)
        assert "mini" not in model

    def test_low_token_count_with_simple_task_returns_mini(self):
        model = select_model("List the orders", token_count=1000)
        assert "mini" in model

    def test_research_keyword_triggers_complex(self):
        model = select_model("Research the market landscape")
        assert "mini" not in model
