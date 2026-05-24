"""Kafka topic names and configuration."""

WORKFLOW_CREATED = "workflow.created"
AGENT_PLANNER = "agent.planner"
AGENT_RETRIEVER = "agent.retriever"
AGENT_EXECUTOR = "agent.executor"
AGENT_VALIDATOR = "agent.validator"
WORKFLOW_COMPLETED = "workflow.completed"
WORKFLOW_FAILED = "workflow.failed"
WORKFLOW_APPROVAL = "workflow.approval"
DEAD_LETTER_QUEUE = "workflow.dlq"

ALL_TOPICS = [
    WORKFLOW_CREATED,
    AGENT_PLANNER,
    AGENT_RETRIEVER,
    AGENT_EXECUTOR,
    AGENT_VALIDATOR,
    WORKFLOW_COMPLETED,
    WORKFLOW_FAILED,
    WORKFLOW_APPROVAL,
    DEAD_LETTER_QUEUE,
]

# Partition count per topic (production: tune based on throughput)
TOPIC_PARTITIONS = {
    WORKFLOW_CREATED: 4,
    AGENT_PLANNER: 4,
    AGENT_RETRIEVER: 4,
    AGENT_EXECUTOR: 8,
    AGENT_VALIDATOR: 4,
    WORKFLOW_COMPLETED: 2,
    WORKFLOW_FAILED: 2,
    WORKFLOW_APPROVAL: 1,
    DEAD_LETTER_QUEUE: 1,
}
