"""Prometheus metrics for agent workflow observability."""
from __future__ import annotations

from prometheus_client import Counter, Histogram, Gauge, Summary

# ── Workflow metrics ─────────────────────────────────────────────────────────

workflow_total = Counter(
    "workflow_total",
    "Total workflows submitted",
    ["status"],  # started | completed | failed
)

workflow_duration_seconds = Histogram(
    "workflow_duration_seconds",
    "End-to-end workflow execution time",
    buckets=[1, 5, 10, 30, 60, 120, 300, 600],
)

workflow_active = Gauge(
    "workflow_active",
    "Currently running workflows",
)

# ── Agent metrics ────────────────────────────────────────────────────────────

agent_invocations_total = Counter(
    "agent_invocations_total",
    "Number of agent invocations",
    ["agent_name", "status"],  # success | failure | retry
)

agent_latency_seconds = Histogram(
    "agent_latency_seconds",
    "Agent execution latency per invocation",
    ["agent_name"],
    buckets=[0.1, 0.5, 1, 2, 5, 10, 30],
)

# ── Tool metrics ─────────────────────────────────────────────────────────────

tool_calls_total = Counter(
    "tool_calls_total",
    "Number of tool invocations",
    ["tool_name", "status"],
)

tool_latency_seconds = Histogram(
    "tool_latency_seconds",
    "Tool execution latency",
    ["tool_name"],
    buckets=[0.05, 0.1, 0.5, 1, 5, 10],
)

# ── LLM / Token metrics ──────────────────────────────────────────────────────

llm_tokens_used = Counter(
    "llm_tokens_used_total",
    "Total LLM tokens consumed",
    ["model", "type"],  # type: prompt | completion
)

llm_requests_total = Counter(
    "llm_requests_total",
    "Total LLM API requests",
    ["model", "status"],
)

token_budget_events = Counter(
    "token_budget_events_total",
    "Token budget threshold events",
    ["event"],  # warn | compress | stop
)

# ── Validation metrics ───────────────────────────────────────────────────────

validation_results = Counter(
    "validation_results_total",
    "Validation outcomes",
    ["result"],  # pass | fail | escalate
)

validation_score_summary = Summary(
    "validation_score",
    "Distribution of validation scores",
)

# ── Retrieval metrics ────────────────────────────────────────────────────────

retrieval_chunks_returned = Histogram(
    "retrieval_chunks_returned",
    "Number of RAG chunks retrieved per query",
    buckets=[0, 1, 2, 3, 5, 10],
)

retrieval_latency_seconds = Histogram(
    "retrieval_latency_seconds",
    "RAG retrieval latency",
    buckets=[0.05, 0.1, 0.5, 1, 2],
)

# ── Kafka metrics ────────────────────────────────────────────────────────────

kafka_messages_published = Counter(
    "kafka_messages_published_total",
    "Kafka messages published",
    ["topic"],
)

kafka_messages_consumed = Counter(
    "kafka_messages_consumed_total",
    "Kafka messages consumed",
    ["topic"],
)

kafka_dlq_messages = Counter(
    "kafka_dlq_messages_total",
    "Messages routed to dead-letter queue",
    ["original_topic"],
)
