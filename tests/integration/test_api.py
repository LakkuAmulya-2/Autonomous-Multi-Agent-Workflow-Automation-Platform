"""Integration tests for FastAPI endpoints.

Requires full service stack:
    docker-compose up --build
    pytest tests/integration/test_api.py -v
"""
import pytest
import httpx

BASE_URL = "http://localhost:8000"
API = f"{BASE_URL}/api/v1"


@pytest.fixture(scope="module")
def auth_token():
    import uuid
    username = f"apitest_{uuid.uuid4().hex[:8]}"
    password = "ApiTest1234"
    httpx.post(f"{API}/auth/register", json={"username": username, "password": password})
    resp = httpx.post(f"{API}/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200
    return resp.json()["access_token"]


@pytest.fixture
def auth_headers(auth_token):
    return {"Authorization": f"Bearer {auth_token}"}


@pytest.mark.integration
def test_health_endpoint():
    resp = httpx.get(f"{BASE_URL}/health")
    assert resp.status_code == 200
    data = resp.json()
    assert "status" in data
    assert "components" in data


@pytest.mark.integration
def test_login_success():
    import uuid
    username = f"logintest_{uuid.uuid4().hex[:6]}"
    httpx.post(f"{API}/auth/register", json={"username": username, "password": "ValidPass123"})
    resp = httpx.post(f"{API}/auth/login", json={"username": username, "password": "ValidPass123"})
    assert resp.status_code == 200
    assert "access_token" in resp.json()


@pytest.mark.integration
def test_login_failure():
    import uuid
    username = f"logintest_{uuid.uuid4().hex[:6]}"
    httpx.post(f"{API}/auth/register", json={"username": username, "password": "ValidPass123"})
    resp = httpx.post(f"{API}/auth/login", json={"username": username, "password": "wrongpassword"})
    assert resp.status_code == 401


@pytest.mark.integration
def test_start_workflow_requires_auth():
    resp = httpx.post(f"{API}/workflow/start", json={"user_query": "test"})
    assert resp.status_code in (401, 403)


@pytest.mark.integration
def test_start_workflow_authenticated(auth_headers):
    resp = httpx.post(
        f"{API}/workflow/start",
        json={"user_query": "Search for flights from NYC to London"},
        headers=auth_headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "session_id" in data
    assert data["status"] == "started"


@pytest.mark.integration
def test_get_workflow_status_not_found(auth_headers):
    resp = httpx.get(
        f"{API}/workflow/status/nonexistent-session-xyz",
        headers=auth_headers,
    )
    assert resp.status_code == 404


@pytest.mark.integration
def test_knowledge_stats(auth_headers):
    resp = httpx.get(f"{API}/knowledge/stats", headers=auth_headers)
    assert resp.status_code == 200
    assert "total_chunks" in resp.json()


@pytest.mark.integration
def test_ingest_documents(auth_headers):
    docs = [
        {
            "id": "test-doc-001",
            "text": "This is a test document about enterprise workflows and automation.",
            "metadata": {"source": "test"},
        }
    ]
    resp = httpx.post(
        f"{API}/knowledge/ingest",
        json={"documents": docs},
        headers=auth_headers,
    )
    assert resp.status_code == 200
    assert resp.json()["chunks_indexed"] >= 1
