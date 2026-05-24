"""Integration tests for workflow runner (requires Redis).

Run with docker-compose services up:
    docker-compose up redis -d
    pytest tests/integration/ -v
"""
import pytest
import asyncio


@pytest.mark.asyncio
@pytest.mark.integration
async def test_get_workflow_status_not_found():
    from workflows.runner import get_workflow_status
    from memory.redis_memory import get_redis_memory

    redis = await get_redis_memory()
    result = await get_workflow_status("nonexistent-session-xyz")
    assert "error" in result


@pytest.mark.asyncio
@pytest.mark.integration
async def test_save_and_load_state():
    from memory.redis_memory import get_redis_memory

    redis = await get_redis_memory()
    state = {"session_id": "test-integ-001", "workflow_status": "running", "plan": ["Step 1"]}
    await redis.save_state("test-integ-001", state)

    loaded = await redis.load_state("test-integ-001")
    assert loaded is not None
    assert loaded["workflow_status"] == "running"
    assert loaded["plan"] == ["Step 1"]

    await redis.delete_state("test-integ-001")


@pytest.mark.asyncio
@pytest.mark.integration
async def test_token_tracking():
    from memory.redis_memory import get_redis_memory

    redis = await get_redis_memory()
    session = "token-test-session"

    total = await redis.increment_tokens(session, 1000)
    assert total == 1000

    total = await redis.increment_tokens(session, 500)
    assert total == 1500

    count = await redis.get_token_count(session)
    assert count == 1500


@pytest.mark.asyncio
@pytest.mark.integration
async def test_cycle_detection():
    from memory.redis_memory import get_redis_memory

    redis = await get_redis_memory()
    session = "cycle-test-session"

    already_visited = await redis.mark_visited(session, "planner")
    assert already_visited is False  # first time

    already_visited = await redis.mark_visited(session, "planner")
    assert already_visited is True  # second time — cycle detected


@pytest.mark.asyncio
@pytest.mark.integration
async def test_approve_nonexistent_workflow():
    from workflows.runner import approve_workflow

    result = await approve_workflow("nonexistent-for-approval")
    assert "error" in result
