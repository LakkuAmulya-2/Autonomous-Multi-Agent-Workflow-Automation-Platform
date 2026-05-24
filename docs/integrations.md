# External Integrations Setup

This document covers the optional third-party integrations. Every integration
has a labelled simulation/fallback mode so the platform runs without any external
accounts during local development.

---

## SendGrid — Email Delivery

Tools affected: `tools/email_tool.py` → `send_email`

Without credentials the tool logs the email content and returns a `[DEV MODE]`
confirmation. No emails are sent.

**Setup:**
1. Create a free SendGrid account at [app.sendgrid.com](https://app.sendgrid.com)
2. Go to **Settings → API Keys → Create API Key**
3. Grant **Mail Send** permission only (principle of least privilege)
4. Verify your sender domain under **Settings → Sender Authentication**
5. Add to `.env`:
   ```
   SENDGRID_API_KEY=SG.xxxxx
   SENDGRID_FROM_EMAIL=noreply@yourdomain.com
   SENDGRID_FROM_NAME=Your Platform Name
   ```

**Troubleshooting:**
- `403 Forbidden` → sender email not verified. Complete domain authentication.
- `202 Accepted` but email not arriving → check Sendgrid Activity feed for bounce/spam.
- Cloud VMs (AWS/GCP/Azure) block outbound port 25 but SendGrid uses HTTPS (443) — not affected.

---

## Serper — Google Search Results

Tools affected: `tools/search.py` → `search_web`

Without credentials falls back to DuckDuckGo HTML scraping. DuckDuckGo works
but is fragile (DDG changes their HTML occasionally) and slower. Use Serper in production.

**Setup:**
1. Sign up at [serper.dev](https://serper.dev) (free tier: 2,500 searches/month)
2. Copy your API key from the dashboard
3. Add to `.env`:
   ```
   SERPER_API_KEY=xxxxxxxx
   ```

**Rate limits:** Free tier 2,500/month; paid plans available for higher volume.

---

## Amadeus — Flight Search and Booking

Tools affected: `tools/search.py` → `search_flights`, `tools/database_tool.py` → `book_ticket`

Without credentials both tools return clearly labelled `[SIMULATION]` responses.
The simulation data is static — always the same 4 flights. Real Amadeus data is
dynamic and priced.

**Setup (test environment):**
1. Register at [developers.amadeus.com](https://developers.amadeus.com)
2. Create a Self-Service app (free, no contract required for test)
3. Copy **Client ID** and **Client Secret** from the app dashboard
4. Add to `.env`:
   ```
   AMADEUS_CLIENT_ID=xxxxxxxxxxxx
   AMADEUS_CLIENT_SECRET=xxxxxxxxxxxx
   ```
5. By default this hits the **test** endpoint (`test.api.amadeus.com`).
   Test data is synthetic — prices and availability are not real.

**Moving to production:**
- Amadeus production requires a contract with them directly.
- The production base URL is `api.amadeus.com` (without `test.`).
- `book_ticket` has a `TODO` pointing to the Order Management API — that endpoint
  requires a confirmed flight offer price from a prior search call.
  See: [Flight Create Orders](https://developers.amadeus.com/self-service/category/flights/api-doc/flight-create-orders)

---

## Pinecone — Shared Vector Store (Kubernetes)

Tools affected: `retrieval/vector_store.py` → falls back to FAISS locally

FAISS stores the index on local disk. In a multi-replica Kubernetes deployment
each pod has its own index file — pod A's ingested documents won't be found by pod B.
Pinecone is a managed shared index that all pods read from and write to.

**Setup:**
1. Create a free account at [app.pinecone.io](https://app.pinecone.io)
2. Create an index named `agentworkflow` with:
   - Dimension: **1536** (matches text-embedding-3-small output)
   - Metric: **cosine**
   - Pod type: `p1.x1` (starter) or `s1.x1` (storage-optimised)
3. Copy your **API key** from Project → API Keys
4. Add to `.env`:
   ```
   PINECONE_API_KEY=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
   PINECONE_INDEX_NAME=agentworkflow
   ```

When `PINECONE_API_KEY` is set, `get_vector_store()` automatically routes to
`PineconeVectorStore` instead of the local FAISS index.

**Note:** The Pinecone free tier has a single index limit and 1GB storage.
Enough for tens of thousands of document chunks at 1536 dimensions.

---

## LangSmith — LLM Tracing (optional)

LangSmith traces every LangChain/LangGraph call: inputs, outputs, latency, token usage.
Extremely useful for debugging agent decision chains.

**Setup:**
1. Sign up at [smith.langchain.com](https://smith.langchain.com)
2. Create a project named `multi-agent-platform` (or set `LANGSMITH_PROJECT`)
3. Add to `.env`:
   ```
   LANGSMITH_API_KEY=ls__xxxxx
   LANGSMITH_PROJECT=multi-agent-platform
   ```

When set, traces appear in the LangSmith dashboard automatically. No code change needed.

---

## OpenTelemetry — Distributed Tracing (optional)

OTLP gRPC export works with Jaeger, Grafana Tempo, Honeycomb, Datadog, and others.

**Local setup with Jaeger:**
```bash
docker run -d --name jaeger \
  -p 16686:16686 \
  -p 4317:4317 \
  jaegertracing/all-in-one:latest
```

Then set in `.env`:
```
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4317
```

View traces at [http://localhost:16686](http://localhost:16686).

When `OTEL_EXPORTER_OTLP_ENDPOINT` is not set, OTel runs in no-op mode —
no spans are exported and there is no performance impact.
