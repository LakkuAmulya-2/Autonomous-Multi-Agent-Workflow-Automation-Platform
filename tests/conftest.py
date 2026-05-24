"""Shared pytest fixtures."""
import asyncio
import pytest


@pytest.fixture(scope="session")
def event_loop():
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def sample_state():
    return {
        "session_id": "test-session-123",
        "user_id": "test-user",
        "user_query": "Search for flights from NYC to London and send a booking confirmation",
        "plan": [],
        "current_step": 0,
        "retrieved_docs": [],
        "execution_result": "",
        "requires_human_approval": False,
        "human_approved": False,
        "validation_status": False,
        "validation_score": 0.0,
        "validation_issues": [],
        "final_response": "",
        "retry_count": 0,
        "token_usage": 0,
        "error": None,
        "workflow_status": "running",
    }


@pytest.fixture
def travel_plan():
    return [
        "Search for available flights from NYC to London on 2024-06-15",
        "Compare flight options and select the most cost-effective route",
        "Book the selected flight for passenger John Doe",
        "Send booking confirmation email to john@example.com",
        "Generate a travel itinerary report",
    ]
