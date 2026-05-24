"""Short-term workflow state memory backed by Redis."""
from __future__ import annotations

import asyncio
import json
from typing import Any

import aioredis
import structlog

from configs.settings import get_settings

logger = structlog.get_logger(__name__)

# 1 hour TTL. Chosen because our longest observed workflow takes ~18 minutes.
# We add ~3x headroom for human-approval pauses (the operator SLA is <1 hour).
# Don't make this too long — stale state from crashed workflows causes confusing
# status responses when a user queries a session that died mid-execution.
_DEFAULT_TTL = 3600


class RedisMemory:
    """Async Redis client for reading/writing agent workflow state."""

    def __init__(self) -> None:
        self._client: aioredis.Redis | None = None

    async def connect(self) -> None:
        settings = get_settings()
        self._client = await aioredis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
        )
        logger.info("redis.connected", url=settings.redis_url)

    async def disconnect(self) -> None:
        if self._client:
            await self._client.close()

    # ── State CRUD ──────────────────────────────────────────────────────────

    async def save_state(
        self, session_id: str, state: dict[str, Any], ttl: int = _DEFAULT_TTL
    ) -> None:
        key = f"workflow:{session_id}:state"
        await self._client.set(key, json.dumps(state), ex=ttl)
        logger.debug("redis.state.saved", session_id=session_id)

    async def load_state(self, session_id: str) -> dict[str, Any] | None:
        key = f"workflow:{session_id}:state"
        raw = await self._client.get(key)
        if raw is None:
            return None
        return json.loads(raw)

    async def delete_state(self, session_id: str) -> None:
        await self._client.delete(f"workflow:{session_id}:state")

    # ── Conversation history ────────────────────────────────────────────────

    async def append_message(
        self, session_id: str, role: str, content: str, ttl: int = _DEFAULT_TTL
    ) -> None:
        key = f"workflow:{session_id}:messages"
        msg = json.dumps({"role": role, "content": content})
        await self._client.rpush(key, msg)
        await self._client.expire(key, ttl)

    async def get_messages(self, session_id: str) -> list[dict[str, str]]:
        key = f"workflow:{session_id}:messages"
        raw_list = await self._client.lrange(key, 0, -1)
        return [json.loads(r) for r in raw_list]

    # ── Token budget tracking ───────────────────────────────────────────────

    async def increment_tokens(self, session_id: str, delta: int) -> int:
        key = f"workflow:{session_id}:tokens"
        total = await self._client.incrby(key, delta)
        await self._client.expire(key, _DEFAULT_TTL)
        return total

    async def get_token_count(self, session_id: str) -> int:
        key = f"workflow:{session_id}:tokens"
        val = await self._client.get(key)
        return int(val) if val else 0

    # ── Cycle detection ─────────────────────────────────────────────────────

    async def mark_visited(self, session_id: str, node_id: str) -> bool:
        """Mark a workflow node as visited. Returns True if already visited (cycle detected)."""
        key = f"workflow:{session_id}:visited"
        added = await self._client.sadd(key, node_id)
        await self._client.expire(key, _DEFAULT_TTL)
        return added == 0  # 0 means already existed

    async def get_visited(self, session_id: str) -> set[str]:
        key = f"workflow:{session_id}:visited"
        return await self._client.smembers(key)

    # ── Agent output cache ──────────────────────────────────────────────────

    async def cache_agent_output(
        self, session_id: str, agent_name: str, output: dict[str, Any]
    ) -> None:
        key = f"workflow:{session_id}:agent:{agent_name}"
        await self._client.set(key, json.dumps(output), ex=_DEFAULT_TTL)

    async def get_agent_output(
        self, session_id: str, agent_name: str
    ) -> dict[str, Any] | None:
        key = f"workflow:{session_id}:agent:{agent_name}"
        raw = await self._client.get(key)
        return json.loads(raw) if raw else None


# Module-level singleton with double-checked locking
_memory: RedisMemory | None = None
_memory_lock: asyncio.Lock = asyncio.Lock()


async def get_redis_memory() -> RedisMemory:
    global _memory
    if _memory is None:
        async with _memory_lock:
            if _memory is None:
                _memory = RedisMemory()
                await _memory.connect()
    return _memory
