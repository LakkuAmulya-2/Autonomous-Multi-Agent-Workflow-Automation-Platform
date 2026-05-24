from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # LLM
    openai_api_key: str = ""

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # Kafka
    kafka_bootstrap_servers: str = "localhost:9092"

    # Neo4j
    neo4j_uri: str = "bolt://localhost:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = "password"

    # PostgreSQL
    postgres_url: str = "postgresql+asyncpg://agentuser:agentpass@localhost:5432/agentdb"

    # Auth
    jwt_secret: str = "change-me-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60

    # CORS — list specific origins; never use ["*"] with credentials
    cors_origins: list[str] = Field(
        default=["http://localhost:3000", "http://localhost:5173", "http://localhost:8080"]
    )

    # Rate limiting
    rate_limit_per_minute: int = 10  # applied to /workflow/start

    # Observability (optional)
    langsmith_api_key: str = ""
    langsmith_project: str = "multi-agent-platform"

    # OpenTelemetry (optional — set to activate OTel tracing)
    otel_exporter_otlp_endpoint: str = ""  # e.g. "http://localhost:4317"

    # Pinecone (optional — falls back to FAISS when empty)
    pinecone_api_key: str = ""
    pinecone_environment: str = ""
    pinecone_index_name: str = "agentworkflow"

    # External integrations (optional — tools run in simulation mode when unset)
    sendgrid_api_key: str = ""
    sendgrid_from_email: str = "platform@agentworkflow.ai"
    sendgrid_from_name: str = "Agent Workflow Platform"

    serper_api_key: str = ""

    amadeus_client_id: str = ""
    amadeus_client_secret: str = ""

    # Directory for generated PDF reports
    reports_dir: str = "/tmp/agent_reports"  # noqa: S108

    # Token budget
    token_budget_warn: int = 80_000
    token_budget_compress: int = 100_000
    token_budget_hard_stop: int = 120_000

    # Model routing
    model_simple: str = "gpt-4o-mini"
    model_complex: str = "gpt-4o"

    # App
    app_env: str = "development"
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
