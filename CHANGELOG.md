# Changelog

All notable changes to Agent Workflow Platform are documented here.
Format loosely follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [Unreleased]

### In progress
- Amadeus Hotel API integration (waiting on beta access approval)
- PagerDuty alerting wired to DLQ Prometheus counter
- GPT-4o-mini complexity classifier to replace keyword-based model router

---

## [0.9.0] — 2025-05-10

### Added
- CrewAI research crew (`crews/research_crew.py`) — 3-agent sequential pipeline
  for deep-research workflows that exceed single-LLM context limits
- OpenTelemetry tracing (`monitoring/tracing_otel.py`) — OTLP gRPC export to
  Jaeger/Grafana Tempo; instruments FastAPI, SQLAlchemy, and Redis spans
- End-to-end integration tests (`tests/integration/test_e2e.py`) covering the
  full register → login → submit → poll → completion flow
- `/auth/register` endpoint so users can self-serve without admin provisioning
- Prompt injection protection — 8 regex patterns validated on every incoming query
- slowapi rate limiting on `/workflow/start` (10 req/min per IP)

### Changed
- CORS config now reads from `settings.cors_origins` instead of hardcoded `["*"]`.
  The `["*"]` + `allow_credentials=True` combination is rejected by all modern
  browsers and was breaking the dashboard in staging
- Alembic migrations added — schema changes now go through versioned migrations
  instead of `create_all()` on startup (which was quietly no-op on existing tables)

### Fixed
- Kafka consumer commit ordering: offset was committed before handler success,
  causing silent message loss on worker crashes
- FAISS index rebuilt from scratch on every restart — now persisted to disk via
  `faiss.write_index` / `faiss.read_index`

---

## [0.8.0] — 2025-04-02

### Added
- Pinecone fallback in vector store for multi-pod K8s deployments
  (FAISS is single-process; 3-pod staging showed diverging indexes)
- ReportLab PDF generation in document tool — replaced plain-text reports
- Invoice generation tool with UUID invoice numbers and 10% tax calc
- LLM-powered document summarisation with chunk strategy for docs >12k words
- GitHub Actions CI: 5 jobs (lint, unit, integration, Docker build, security scan)
- 80% test coverage gate enforced in CI

### Changed
- `book_ticket` rewritten with honest `[SIMULATION]` label and input validation.
  Previous version silently pretended to book tickets with no warning
- SendGrid wired for production email delivery; dev mode now clearly labelled
- Flight search uses real Amadeus API when credentials provided; simulation
  fallback is clearly labelled instead of silently returning fake data

### Fixed
- Missing `re` import in `database_tool.py` (placed after tool definition, noqa added)
- Auth tokens used hardcoded `demo/demo123` credentials in integration test fixtures

---

## [0.7.0] — 2025-03-08

### Added
- Neo4j graph memory for workflow lineage and agent delegation graphs
- `asyncio.Lock` double-checked locking on all module-level singletons
  (Redis, Neo4j, Kafka producer) — previously had a race condition on
  startup when multiple requests hit the API simultaneously
- Token budget tracking centralised in `BaseAgent._invoke_llm` — previously
  each agent had its own counter that didn't feed into the global budget,
  causing budget alerts to fire too early or not at all

### Changed
- PostgreSQL replaces in-memory user dict in auth — the dict approach made unit
  tests pass but broke on restart (all users vanished). Real auth from now on.
- Model router switches from prompt-length threshold to keyword + cumulative
  budget signal after staging environment ran up $400 in one week on GPT-4o

### Fixed
- Validator's `ESCALATE` recommendation was being ignored — the router always
  sent escalated failures back through reflection instead of to reporter

---

## [0.6.0] — 2025-02-14

### Added
- LangGraph conditional edges: validator → reflection → retriever retry loop
- Human-in-loop approval gate: high-risk steps (book, purchase, deploy) pause
  for operator approval before execution
- Prometheus metrics: agent invocations, latency histograms, token budget events
- LangSmith tracing integration

### Changed
- Reflection agent added between validator and retriever — fixes the pattern
  where the executor kept calling the same failing tool with the same arguments

---

## [0.5.0] — 2025-01-28

### Added
- Kafka event bus wiring all agent-to-agent communication
- Dead-letter queue (DLQ) for failed messages with structured error payload
- Manual Kafka offset commit after successful message handling — prevents
  message loss on consumer crash (incident 2025-01-25 triggered this change)
- DLQ monitor with Prometheus counter for alerting

### Changed
- All agent communication moved off direct Python function calls to Kafka topics.
  Direct calls caused cascading failures — if the Validator was slow, the Executor
  blocked waiting for it instead of processing other workflows in parallel

---

## [0.4.0] — 2025-01-12

### Added
- PostgreSQL backend for all database tools — replaced in-memory dict that was
  diverging between staging and production data
- SQLAlchemy `text()` + bound parameters for all dynamic queries (prevents injection)
- Table whitelist in `database_tool.py` to prevent arbitrary table reads by the LLM

### Changed
- `query_database` rewrites: column name sanitised with `re.sub(r"[^\w]", "", field)`
  in addition to parameterised values — both attack surfaces need to be handled

---

## [0.3.0] — 2025-01-03

### Added
- Retriever agent with FAISS similarity search (replaced keyword BM25 approach)
- OpenAI text-embedding-3-small for document chunking and embedding
- RAG pipeline: chunker → embedder → retriever → executor context injection
- Redis short-term memory for workflow state persistence across agent hops

### Changed
- Executor now receives retrieved context before calling tools — previously called
  tools with only the raw plan step, which led to generic tool calls with no context

---

## [0.2.0] — 2024-12-20

### Added
- FastAPI REST API with JWT authentication
- WebSocket endpoint for real-time workflow status streaming
- Planner, Executor, Validator, Reporter agents
- Basic LangGraph DAG (linear — no retry loops yet)

### Changed
- Migrated from synchronous OpenAI SDK to async `ainvoke` throughout

---

## [0.1.0] — 2024-12-10

### Added
- Initial proof-of-concept: single-agent LangChain executor
- Hardcoded tool set (web search, basic email)
- No persistence, no auth, no observability
- Demonstrated core concept: LLM can chain tool calls to complete multi-step tasks
