"""Kafka admin utilities — create topics on startup."""
from __future__ import annotations

import structlog
from aiokafka.admin import AIOKafkaAdminClient, NewTopic

from configs.settings import get_settings
from kafka.topics import ALL_TOPICS, TOPIC_PARTITIONS

logger = structlog.get_logger(__name__)


async def ensure_topics() -> None:
    """Create all required Kafka topics if they don't already exist."""
    settings = get_settings()
    admin = AIOKafkaAdminClient(
        bootstrap_servers=settings.kafka_bootstrap_servers
    )
    await admin.start()

    try:
        existing = set(await admin.list_topics())
        to_create = [
            NewTopic(
                name=topic,
                num_partitions=TOPIC_PARTITIONS.get(topic, 2),
                replication_factor=1,
            )
            for topic in ALL_TOPICS
            if topic not in existing
        ]

        if to_create:
            await admin.create_topics(to_create)
            logger.info("kafka.topics.created", topics=[t.name for t in to_create])
        else:
            logger.info("kafka.topics.all_exist")
    finally:
        await admin.close()
