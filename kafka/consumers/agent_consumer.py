"""Main Kafka consumer — routes incoming workflow events to the LangGraph runner.

Run as a standalone worker:
    python -m kafka.consumers.agent_consumer

2025-01-28: switched from enable_auto_commit=True to manual commit after a prod
incident where a worker crashed mid-workflow and lost the message — the offset was
already committed but the workflow never ran. Now we commit only after confirmed
handling. Downside: duplicate processing is possible if the commit call itself fails,
but workflows are idempotent via session_id deduplication in Redis.
"""
from __future__ import annotations

import asyncio
import json
import signal

import structlog
from aiokafka import AIOKafkaConsumer

from configs.settings import get_settings
from configs.logging_config import configure_logging
from kafka.topics import WORKFLOW_CREATED, WORKFLOW_APPROVAL, DEAD_LETTER_QUEUE
from kafka.producer import get_producer
from workflows.runner import start_workflow, approve_workflow

logger = structlog.get_logger(__name__)

_CONSUMER_GROUP = "agent-workers"
_SUBSCRIBED_TOPICS = [WORKFLOW_CREATED, WORKFLOW_APPROVAL]


class AgentConsumer:
    def __init__(self) -> None:
        self._consumer: AIOKafkaConsumer | None = None
        self._running = False

    async def start(self) -> None:
        settings = get_settings()
        self._consumer = AIOKafkaConsumer(
            *_SUBSCRIBED_TOPICS,
            bootstrap_servers=settings.kafka_bootstrap_servers,
            group_id=_CONSUMER_GROUP,
            auto_offset_reset="earliest",
            enable_auto_commit=False,   # we commit manually after success
            value_deserializer=lambda v: json.loads(v.decode("utf-8")),
            max_poll_records=10,
            session_timeout_ms=30_000,
        )
        await self._consumer.start()
        self._running = True
        logger.info(
            "kafka.consumer.started",
            topics=_SUBSCRIBED_TOPICS,
            group=_CONSUMER_GROUP,
        )

    async def stop(self) -> None:
        self._running = False
        if self._consumer:
            await self._consumer.stop()

    async def run(self) -> None:
        await self.start()
        try:
            async for msg in self._consumer:
                if not self._running:
                    break
                await self._handle_message(msg)
        finally:
            await self.stop()

    async def _handle_message(self, msg) -> None:
        topic = msg.topic
        payload = msg.value
        key = msg.key.decode("utf-8") if msg.key else None

        logger.info("kafka.consumer.received", topic=topic, key=key)

        try:
            if topic == WORKFLOW_CREATED:
                await self._handle_workflow_created(payload)
            elif topic == WORKFLOW_APPROVAL:
                await self._handle_approval(payload)

            # Commit ONLY after successful handling — prevents message loss on crash
            await self._consumer.commit()

        except Exception as exc:
            logger.error("kafka.consumer.error", topic=topic, error=str(exc))
            # Route to DLQ so the message is not silently dropped
            producer = await get_producer()
            await producer.publish_to_dlq(topic, payload, str(exc))
            # Do NOT commit — the message offset is not advanced, allowing replay
            # after the bug is fixed. If you prefer skip-and-continue, commit here.

    async def _handle_workflow_created(self, payload: dict) -> None:
        session_id = await start_workflow(
            user_query=payload["user_query"],
            user_id=payload.get("user_id", "anonymous"),
            session_id=payload.get("session_id"),
        )
        logger.info("kafka.workflow.dispatched", session_id=session_id)

    async def _handle_approval(self, payload: dict) -> None:
        session_id = payload.get("session_id")
        requesting_user_id = payload.get("user_id", "")
        if not session_id:
            logger.warning("kafka.approval.missing_session_id")
            return
        result = await approve_workflow(
            session_id,
            requesting_user_id=requesting_user_id,
            role=payload.get("role", "user"),
        )
        logger.info("kafka.workflow.approved", session_id=session_id, result=result)


class DLQMonitor:
    """Logs and alerts on dead-letter queue messages.

    Currently just logs — TODO: wire up PagerDuty/Slack alerts once we decide
    on our on-call rotation tool. For now the team gets notified via Grafana
    alert rules watching the dlq_messages_total Prometheus counter.
    """

    async def run(self) -> None:
        settings = get_settings()
        consumer = AIOKafkaConsumer(
            DEAD_LETTER_QUEUE,
            bootstrap_servers=settings.kafka_bootstrap_servers,
            group_id="dlq-monitor",
            auto_offset_reset="earliest",
            value_deserializer=lambda v: json.loads(v.decode("utf-8")),
        )
        await consumer.start()
        try:
            async for msg in consumer:
                payload = msg.value
                logger.error(
                    "kafka.dlq.message",
                    original_topic=payload.get("original_topic"),
                    error=payload.get("error"),
                    failed_at=payload.get("failed_at"),
                )
                await consumer.commit()
        finally:
            await consumer.stop()


async def main() -> None:
    configure_logging()
    consumer = AgentConsumer()
    dlq = DLQMonitor()

    loop = asyncio.get_event_loop()

    def shutdown(sig):
        logger.info("kafka.consumer.shutdown", signal=sig.name)
        loop.stop()

    for s in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(s, lambda sig=s: shutdown(sig))

    await asyncio.gather(consumer.run(), dlq.run())


if __name__ == "__main__":
    asyncio.run(main())
