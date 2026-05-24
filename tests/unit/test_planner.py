"""Unit tests for PlannerAgent."""
import pytest
from agents.planner import PlannerAgent


class TestPlannerParsing:
    """Test plan parsing without LLM calls."""

    def test_parse_valid_json_array(self):
        raw = '["Step 1: Search flights", "Step 2: Book ticket", "Step 3: Send email"]'
        plan = PlannerAgent._parse_plan(raw)
        assert len(plan) == 3
        assert plan[0] == "Step 1: Search flights"

    def test_parse_json_embedded_in_text(self):
        raw = 'Here is the plan:\n["Step A", "Step B", "Step C"]\nDone.'
        plan = PlannerAgent._parse_plan(raw)
        assert len(plan) == 3
        assert plan[1] == "Step B"

    def test_parse_numbered_list_fallback(self):
        raw = "1. Search for data\n2. Analyze results\n3. Generate report"
        plan = PlannerAgent._parse_plan(raw)
        assert len(plan) == 3
        assert plan[0] == "Search for data"

    def test_parse_single_step(self):
        raw = "Just do the thing"
        plan = PlannerAgent._parse_plan(raw)
        assert isinstance(plan, list)
        assert len(plan) >= 1

    def test_parse_empty_returns_something(self):
        raw = ""
        plan = PlannerAgent._parse_plan(raw)
        assert isinstance(plan, list)
