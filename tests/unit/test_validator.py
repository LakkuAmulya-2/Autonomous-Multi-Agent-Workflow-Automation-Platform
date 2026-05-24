"""Unit tests for ValidatorAgent parsing."""
import pytest
from agents.validator import ValidatorAgent


class TestValidatorParsing:

    def test_parse_valid_json(self):
        raw = '{"passed": true, "score": 0.9, "issues": [], "recommendation": "PROCEED"}'
        result = ValidatorAgent._parse_validation(raw)
        assert result["passed"] is True
        assert result["score"] == 0.9
        assert result["recommendation"] == "PROCEED"

    def test_parse_embedded_json(self):
        raw = 'Analysis complete. {"passed": false, "score": 0.4, "issues": ["Missing data"], "recommendation": "RETRY"}'
        result = ValidatorAgent._parse_validation(raw)
        assert result["passed"] is False
        assert "Missing data" in result["issues"]

    def test_parse_text_fallback_pass(self):
        raw = "The result looks correct and complete. Passing."
        result = ValidatorAgent._parse_validation(raw)
        assert result["passed"] is True

    def test_parse_text_fallback_fail(self):
        raw = "The output is incomplete and missing key information."
        result = ValidatorAgent._parse_validation(raw)
        assert result["passed"] is False

    def test_score_bounds(self):
        raw = '{"passed": true, "score": 1.0, "issues": [], "recommendation": "PROCEED"}'
        result = ValidatorAgent._parse_validation(raw)
        assert 0.0 <= result["score"] <= 1.0
