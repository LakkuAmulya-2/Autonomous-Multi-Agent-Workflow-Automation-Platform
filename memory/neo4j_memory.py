"""Long-term knowledge graph memory backed by Neo4j.

Stores:
  - Workflow lineage (which workflows ran, their outcomes)
  - Agent relationships (which agent delegated to which)
  - Task dependency graphs
  - Historical user patterns
"""
from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

import structlog
from neo4j import AsyncGraphDatabase, AsyncDriver

from configs.settings import get_settings

logger = structlog.get_logger(__name__)


class Neo4jMemory:
    def __init__(self) -> None:
        self._driver: AsyncDriver | None = None

    async def connect(self) -> None:
        settings = get_settings()
        self._driver = AsyncGraphDatabase.driver(
            settings.neo4j_uri,
            auth=(settings.neo4j_user, settings.neo4j_password),
        )
        await self._driver.verify_connectivity()
        await self._ensure_indexes()
        logger.info("neo4j.connected", uri=settings.neo4j_uri)

    async def disconnect(self) -> None:
        if self._driver:
            await self._driver.close()

    async def _ensure_indexes(self) -> None:
        async with self._driver.session() as session:
            await session.run(
                "CREATE INDEX workflow_id IF NOT EXISTS FOR (w:Workflow) ON (w.session_id)"
            )
            await session.run(
                "CREATE INDEX agent_name IF NOT EXISTS FOR (a:Agent) ON (a.name)"
            )

    # ── Workflow graph ──────────────────────────────────────────────────────

    async def record_workflow_start(
        self, session_id: str, user_query: str, user_id: str = "anonymous"
    ) -> None:
        async with self._driver.session() as session:
            await session.run(
                """
                MERGE (u:User {id: $user_id})
                CREATE (w:Workflow {
                    session_id: $session_id,
                    query: $query,
                    status: 'running',
                    started_at: $ts
                })
                CREATE (u)-[:INITIATED]->(w)
                """,
                session_id=session_id,
                query=user_query,
                user_id=user_id,
                ts=datetime.utcnow().isoformat(),
            )

    async def record_workflow_completion(
        self, session_id: str, status: str, summary: str = ""
    ) -> None:
        async with self._driver.session() as session:
            await session.run(
                """
                MATCH (w:Workflow {session_id: $session_id})
                SET w.status = $status,
                    w.summary = $summary,
                    w.completed_at = $ts
                """,
                session_id=session_id,
                status=status,
                summary=summary,
                ts=datetime.utcnow().isoformat(),
            )

    # ── Agent delegation graph ──────────────────────────────────────────────

    async def record_agent_execution(
        self,
        session_id: str,
        agent_name: str,
        step: str,
        result_summary: str,
    ) -> None:
        async with self._driver.session() as session:
            await session.run(
                """
                MERGE (a:Agent {name: $agent_name})
                MATCH (w:Workflow {session_id: $session_id})
                CREATE (t:Task {
                    step: $step,
                    result: $result,
                    executed_at: $ts
                })
                CREATE (w)-[:HAS_TASK]->(t)
                CREATE (a)-[:EXECUTED]->(t)
                """,
                agent_name=agent_name,
                session_id=session_id,
                step=step,
                result=result_summary,
                ts=datetime.utcnow().isoformat(),
            )

    async def record_delegation(
        self, session_id: str, from_agent: str, to_agent: str, reason: str
    ) -> None:
        async with self._driver.session() as session:
            await session.run(
                """
                MERGE (a:Agent {name: $from_agent})
                MERGE (b:Agent {name: $to_agent})
                CREATE (a)-[:DELEGATED_TO {
                    session_id: $session_id,
                    reason: $reason,
                    ts: $ts
                }]->(b)
                """,
                from_agent=from_agent,
                to_agent=to_agent,
                session_id=session_id,
                reason=reason,
                ts=datetime.utcnow().isoformat(),
            )

    # ── Historical queries ──────────────────────────────────────────────────

    async def get_workflow_history(
        self, user_id: str, limit: int = 20
    ) -> list[dict[str, Any]]:
        async with self._driver.session() as session:
            result = await session.run(
                """
                MATCH (u:User {id: $user_id})-[:INITIATED]->(w:Workflow)
                RETURN w ORDER BY w.started_at DESC LIMIT $limit
                """,
                user_id=user_id,
                limit=limit,
            )
            records = await result.data()
            return [r["w"] for r in records]

    async def get_agent_collaboration_stats(self) -> list[dict[str, Any]]:
        async with self._driver.session() as session:
            result = await session.run(
                """
                MATCH (a:Agent)-[d:DELEGATED_TO]->(b:Agent)
                RETURN a.name AS from_agent, b.name AS to_agent, count(d) AS count
                ORDER BY count DESC
                """
            )
            return await result.data()

    async def get_similar_workflows(
        self, query_keywords: list[str], limit: int = 5
    ) -> list[dict[str, Any]]:
        async with self._driver.session() as session:
            result = await session.run(
                """
                MATCH (w:Workflow)
                WHERE w.status = 'completed'
                AND any(kw IN $keywords WHERE toLower(w.query) CONTAINS toLower(kw))
                RETURN w ORDER BY w.completed_at DESC LIMIT $limit
                """,
                keywords=query_keywords,
                limit=limit,
            )
            return await result.data()


_neo4j_memory: Neo4jMemory | None = None
_neo4j_lock: asyncio.Lock = asyncio.Lock()


async def get_neo4j_memory() -> Neo4jMemory:
    global _neo4j_memory
    if _neo4j_memory is None:
        async with _neo4j_lock:
            if _neo4j_memory is None:
                _neo4j_memory = Neo4jMemory()
                await _neo4j_memory.connect()
    return _neo4j_memory
