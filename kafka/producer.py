"""Async Kafka producer with retry and dead-letter queue support."""
from __future__ import annotations

import asyncio
import json
import time
from typing import Any

import structlog
from aiokafka import AIOKafkaProducer
from tenacity import retry, stop_after_attempt, wait_exponential

from configs.settings import get_settings
from kafka.topics import DEAD_LETTER_QUEUE

logger = structlog.get_logger(__name__)


class AgentProducer:
    def __init__(self) -> None:
        self._producer: AIOKafkaProducer | None = None
        self._settings = get_settings()

    async def start(self) -> None:
        self._producer = AIOKafkaProducer(
            bootstrap_servers=self._settings.kafka_bootstrap_servers,
            value_serializer=lambda v: json.dumps(v).encode("utf-8"),
            key_serializer=lambda k: k.encode("utf-8") if k else None,
            acks="all",           # wait for all replicas
            enable_idempotence=True,
            max_batch_size=16384,
            linger_ms=5,
        )
        await self._producer.start()
        logger.info("kafka.producer.started", servers=self._settings.kafka_bootstrap_servers)

    async def stop(self) -> None:
        if self._producer:
            await self._producer.stop()

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=0.5, max=4))
    async def publish(
        self,
        topic: str,
        payload: dict[str, Any],
        key: str | None = None,
    ) -> None:
        payload["_published_at"] = time.time()
        await self._producer.send_and_wait(topic, value=payload, key=key)
        logger.debug("kafka.published", topic=topic, key=key)

    async def publish_to_dlq(
        self,
        original_topic: str,
        payload: dict[str, Any],
        error: str,
    ) -> None:
        dlq_payload = {
            "original_topic": original_topic,
            "original_payload": payload,
            "error": error,
            "failed_at": time.time(),
        }
        await self._producer.send_and_wait(DEAD_LETTER_QUEUE, value=dlq_payload)
        logger.warning("kafka.dlq.published", original_topic=original_topic, error=error)


_producer: AgentProducer | None = None
_producer_lock: asyncio.Lock = asyncio.Lock()


async def get_producer() -> AgentProducer:
    global _producer
    if _producer is None:
        async with _producer_lock:
            if _producer is None:
                _producer = AgentProducer()
                await _producer.start()
    return _producer
