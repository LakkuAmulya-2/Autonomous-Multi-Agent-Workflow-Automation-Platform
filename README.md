# Autonomous Multi-Agent Workflow Platform

A production-grade distributed AI orchestration system where specialized agents collaborate autonomously to complete complex enterprise workflows. Built on LangGraph state machines and Kafka event buses — agents communicate through events, not direct calls, so the system scales horizontally and recovers from partial failures without manual intervention.

---

## What it does

You send a natural language query (e.g., *"Research flight options from NYC to London, generate an invoice for Acme Corp, and email the summary"*). The platform:

1. **Plans** the query into ordered steps
2. **Retrieves** relevant context from the knowledge base via vector similarity
3. **Executes** each step using the right tools (web search, database queries, email, flight booking, PDF generation)
4. **Validates** results and retries failed steps through a reflection loop
5. **Pauses for human approval** on high-risk actions (bookings, purchases, deploys)
6. **Reports** a structured final response

All agent-to-agent communication flows through Kafka. Every step is traced in LangSmith, metered in Prometheus, and the full workflow lineage is stored in Neo4j.

---

## Architecture

```
User / Client
     │
     ▼
FastAPI + WebSocket (/api/v1)
     │
     ▼  Kafka: workflow.created
  Planner Agent ──────────────────────────► Neo4j (workflow lineage)
     │
     ▼  Kafka: agent.planner
  Retriever Agent ◄── FAISS / Pinecone (vector store)
     │
     ▼  Kafka: agent.retriever
  Executor Agent ◄── Tools (search, email, DB, flights, docs)
     │
     ▼  Kafka: agent.executor
  Validator Agent
     │
     ├── FAIL + retries < 3 ──► Reflection Agent ──► Retriever (loop)
     ├── NEEDS APPROVAL ──────► Human-in-loop pause (POST /workflow/{id}/approve)
     ├── MORE STEPS ──────────► Retriever (continue plan)
     │
     ▼  Kafka: agent.validator
  Reporter Agent
     │
     ▼  Kafka: workflow.completed
  WebSocket push ──► Client
```

**Failure path:** Any agent failure → dead-letter queue → DLQ monitor alerts → human triage. The Kafka offset is not committed on failure so the message can be replayed after a fix.

---

## Tech stack

| Layer | Technology |
|---|---|
| Agent orchestration | LangGraph, CrewAI |
| LLM | OpenAI GPT-4o / GPT-4o-mini |
| Model routing | Keyword heuristic + token budget (routes ~60% of tasks to the cheaper model) |
| API | FastAPI + WebSockets, slowapi rate limiting |
| Auth | JWT (python-jose), bcrypt (passlib) |
| Short-term memory | Redis (async, TTL-based workflow state) |
| Long-term memory | PostgreSQL + Neo4j |
| Event bus | Kafka (aiokafka, manual offset commit) |
| Vector store | FAISS (local) / Pinecone (multi-pod K8s) |
| Embeddings | OpenAI text-embedding-3-small (1536-dim) |
| Monitoring | LangSmith + Prometheus + Grafana + OpenTelemetry |
| PDF generation | ReportLab |
| Email | SendGrid v3 API |
| Flight / hotel | Amadeus NDC API |
| Web search | Serper (Google) → DuckDuckGo fallback |
| DB migrations | Alembic (async) |
| Deployment | Docker Compose → Kubernetes (EKS) |

---

## Project structure

```
project/
├── agents/               # Specialized agent implementations
│   ├── base.py           # BaseAgent: retry, token tracking, metrics
│   ├── planner.py        # Breaks user query into ordered plan steps
│   ├── retriever.py      # Fetches relevant context from vector store
│   ├── executor.py       # Calls tools to carry out each plan step
│   ├── validator.py      # Checks execution results; triggers retry/escalate
│   ├── reporter.py       # Synthesises all results into final response
│   └── reflection.py     # Analyses failures; adjusts approach before retry
│
├── workflows/
│   ├── graph.py          # LangGraph DAG — nodes, edges, routing functions
│   ├── runner.py         # start_workflow(), approve_workflow(), status polling
│   └── state.py          # AgentState TypedDict definition
│
├── tools/
│   ├── search.py         # Web search (Serper/DuckDuckGo), flights & hotels (Amadeus)
│   ├── email_tool.py     # send_email (SendGrid), draft_email (LLM)
│   ├── database_tool.py  # query_database, get_customer_profile, book_ticket
│   ├── document_tool.py  # generate_pdf_report, generate_invoice, summarize_document
│   └── registry.py       # Tool registration and task-based selection
│
├── memory/
│   ├── redis_memory.py   # Async Redis: state CRUD, message history, token tracking
│   ├── neo4j_memory.py   # Graph memory: workflow lineage, agent delegation graphs
│   └── token_budget.py   # Warn / compress / hard-stop budget management
│
├── retrieval/
│   ├── chunker.py        # Document chunking (recursive, overlap-aware)
│   ├── embedder.py       # OpenAI embedding calls with retry + batching
│   ├── retriever.py      # Top-k similarity search
│   ├── vector_store.py   # FAISS IndexFlatIP with cosine similarity
│   ├── pinecone_store.py # Pinecone fallback for multi-pod K8s
│   └── seed.py           # Load sample documents into vector store
│
├── kafka/
│   ├── producer.py       # AIOKafkaProducer singleton + DLQ publisher
│   ├── topics.py         # Topic name constants
│   ├── admin.py          # Topic creation on startup
│   └── consumers/
│       └── agent_consumer.py  # Routes workflow events → LangGraph runner
│
├── api/
│   ├── main.py           # FastAPI app, lifespan, CORS, rate limiter, Prometheus
│   ├── auth.py           # JWT helpers, bcrypt, get_current_user dependency
│   ├── schemas.py        # Pydantic models + prompt injection validator
│   ├── routes/
│   │   ├── auth.py       # POST /auth/register, POST /auth/login
│   │   ├── workflow.py   # POST /workflow/start, GET /workflow/status/{id}
│   │   └── knowledge.py  # POST /knowledge/ingest, GET /knowledge/stats
│   └── websocket.py      # WS /ws/{session_id} — real-time status streaming
│
├── crews/
│   └── research_crew.py  # CrewAI 3-agent research pipeline (Researcher → Analyst → Summarizer)
│
├── monitoring/
│   ├── metrics.py        # Prometheus counters, histograms, gauges
│   ├── tracing_otel.py   # OpenTelemetry OTLP export (Jaeger/Tempo/Honeycomb)
│   └── grafana/          # Dashboard JSON configs
│
├── configs/
│   ├── settings.py       # Pydantic BaseSettings — all config from env
│   ├── model_router.py   # GPT-4o vs GPT-4o-mini routing heuristic
│   └── logging_config.py # Structured JSON logging via structlog
│
├── db/
│   ├── models.py         # SQLAlchemy User model
│   └── session.py        # AsyncEngine, session factory, get_db() dependency
│
├── alembic/
│   └── versions/
│       ├── 001_create_users_table.py
│       └── 002_create_business_tables.py
│
├── scripts/
│   └── seed_db.py        # Load realistic sample data (customers, orders, inventory)
│
├── tests/
│   ├── unit/
│   │   └── test_security.py     # 20 tests: prompt injection, JWT, bcrypt, schemas
│   └── integration/
│       ├── test_api.py          # REST endpoint tests
│       └── test_e2e.py          # Full register → login → submit → poll → complete flow
│
├── docker/               # Per-service Dockerfiles
├── kubernetes/           # K8s manifests (Deployment, Service, HPA, ConfigMap)
├── docs/
│   └── integrations.md   # Setup guides: SendGrid, Amadeus, Serper, Pinecone, OTel
├── docker-compose.yml
├── alembic.ini
├── pytest.ini
├── requirements.txt
├── .env.example
├── .gitignore
├── .pre-commit-config.yaml
└── CHANGELOG.md
```

---

## Quick start

**Prerequisites:** Docker, Docker Compose, Python 3.11+

```bash
# 1. Clone and configure
git clone <repo-url>
cd agent-workflow-platform
cp .env.example .env
# Edit .env — at minimum set OPENAI_API_KEY and JWT_SECRET

# 2. Start all services
docker-compose up --build

# 3. Run database migrations
docker-compose exec api alembic upgrade head

# 4. (Optional) seed sample data
docker-compose exec api python scripts/seed_db.py

# 5. Verify
curl http://localhost:8000/health
```

API docs available at [http://localhost:8000/docs](http://localhost:8000/docs) once running.

---

## Running without Docker (API only)

Requires Redis, Postgres, Neo4j, and Kafka running locally.

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Apply migrations
alembic upgrade head

# Start API
uvicorn api.main:app --reload --port 8000

# In a separate terminal — start Kafka consumer workers
python -m kafka.consumers.agent_consumer
```

---

## Environment variables

See [.env.example](.env.example) for a fully commented reference. Required at minimum:

| Variable | Required | Notes |
|---|---|---|
| `OPENAI_API_KEY` | Yes | Powers all LLM calls and embeddings |
| `JWT_SECRET` | Yes | Generate with `openssl rand -hex 32` |
| `POSTGRES_URL` | Yes | `postgresql+asyncpg://user:pass@host/db` |
| `REDIS_URL` | Yes | `redis://localhost:6379/0` |
| `KAFKA_BOOTSTRAP_SERVERS` | Yes | `localhost:9092` |
| `NEO4J_URI` | Yes | `bolt://localhost:7687` |
| `SENDGRID_API_KEY` | No | Email tools fall back to dev-mode logging |
| `SERPER_API_KEY` | No | Search falls back to DuckDuckGo |
| `AMADEUS_CLIENT_ID/SECRET` | No | Flight/hotel tools return labelled simulation |
| `PINECONE_API_KEY` | No | Vector store falls back to local FAISS |
| `LANGSMITH_API_KEY` | No | LLM tracing (optional but recommended) |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | No | Distributed tracing to Jaeger/Tempo |

---

## API reference

All REST routes are versioned under `/api/v1`.

### Auth

```
POST /api/v1/auth/register
POST /api/v1/auth/login
```

### Workflows

```
POST   /api/v1/workflow/start          # Submit a workflow (rate limited: 10/min)
GET    /api/v1/workflow/status/{id}    # Poll workflow status
POST   /api/v1/workflow/approve        # Approve a paused workflow (owner only)
```

### Knowledge base

```
POST  /api/v1/knowledge/ingest         # Ingest documents into vector store
GET   /api/v1/knowledge/stats          # Vector store chunk count
```

### System

```
GET  /health       # Service health (Redis, Neo4j, Kafka, Postgres)
GET  /metrics      # Prometheus metrics
WS   /ws/{id}      # WebSocket — real-time workflow status
```

---

## Running tests

```bash
# Unit tests (no external dependencies)
pytest tests/unit/ -v

# Integration tests (requires full docker-compose stack)
docker-compose up --build -d
pytest tests/integration/ -v -m integration

# With coverage report
pytest tests/ --cov=. --cov-report=html
# Open htmlcov/index.html
```

CI enforces 80% coverage. The GitHub Actions workflow runs on every push:
lint (ruff + mypy) → unit tests → integration tests → Docker build → security scan (Bandit + Safety).

---

## Kafka topics

| Topic | Producer | Consumer |
|---|---|---|
| `workflow.created` | API Gateway | Planner |
| `agent.planner` | Planner | Retriever |
| `agent.retriever` | Retriever | Executor |
| `agent.executor` | Executor | Validator |
| `agent.validator` | Validator | Reporter |
| `workflow.completed` | Reporter | API (WebSocket push) |
| `workflow.failed` | Any agent | DLQ handler |
| `workflow.approval` | Validator | Human-in-loop handler |

Consumer offset commit happens **after** successful handling. A crash before commit
leaves the offset uncommitted so the message replays on restart — no silent message loss.

---

## Deployment

### Docker Compose (local/staging)

```bash
docker-compose up --build
```

Services: api, kafka, zookeeper, redis, postgres, neo4j, grafana, prometheus.

### Kubernetes (production)

```bash
kubectl apply -f kubernetes/

# Scale Kafka consumer workers independently of the API
kubectl scale deployment agent-consumer --replicas=3
```

In K8s, set `PINECONE_API_KEY` so all consumer replicas share the same vector index.
FAISS uses local disk — each pod would build its own diverging index.

---

## Architecture decisions

**Why Kafka over direct agent calls?**
Direct calls cascade failures — a slow Validator blocks the Executor which blocks the Retriever. Kafka decouples them: each agent processes its queue independently and at its own pace. We saw 3x throughput improvement when moving to Kafka in v0.5.

**Why raw SQL in database_tool.py instead of ORM?**
The LLM passes arbitrary filter conditions as strings. Building ORM filter expressions from string inputs is harder to reason about than parameterised `sqlalchemy.text()` with a table whitelist.

**Why FAISS + Pinecone fallback?**
FAISS is pure Python, zero infrastructure, and fast enough for single-instance workloads. Pinecone becomes necessary only when you scale to multiple replicas — each pod needs to read from and write to the same index.

**Why GPT-4o-mini as the default model?**
Cost. GPT-4o is ~25x more expensive per token. The keyword + budget router sends simple summarisation and formatting tasks to mini, reserving GPT-4o for planning, complex reasoning, and validation. In practice ~60% of calls route to mini.

---

## External integrations

See [docs/integrations.md](docs/integrations.md) for full setup guides:
- SendGrid (email)
- Serper (web search)
- Amadeus (flights + booking)
- Pinecone (vector store)
- LangSmith (LLM tracing)
- OpenTelemetry (distributed tracing)

All integrations are optional. Tools run in clearly labelled simulation/fallback mode without credentials — the platform is fully functional for development without any third-party accounts.

---

## Changelog

See [CHANGELOG.md](CHANGELOG.md) for full version history. Project has been in active development since December 2024, evolving from a single-agent PoC to the current multi-agent event-driven architecture.
