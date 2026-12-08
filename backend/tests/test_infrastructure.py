from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from app.core.config import ROOT, Settings
from app.db.session import create_sqlite_engine
from app.main import create_app


@pytest.fixture
def settings(tmp_path):
    return Settings(_env_file=None, app_env="test", storage_root=tmp_path)


def test_configuration(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("REVIEW_DATE", raising=False)
    assert Settings(_env_file=None).review_date == date(2026, 11, 24)
    assert Settings(_env_file=None, storage_root="custom").storage_directories[0] == ROOT / "custom"
    assert Settings(_env_file=ROOT / ".env.example").risk_window_days == 14
    with pytest.raises(ValidationError):
        Settings(_env_file=None, ollama_base_url="https://example.com")


def test_sqlite_foreign_keys_and_persistence(settings):
    engine = create_sqlite_engine(settings.sqlite_url)
    settings.storage_directories[-1].mkdir()
    with engine.begin() as connection:
        assert connection.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"
        connection.exec_driver_sql("CREATE TABLE parent (id INTEGER PRIMARY KEY)")
        connection.exec_driver_sql("CREATE TABLE child (parent_id INTEGER REFERENCES parent(id))")
        connection.exec_driver_sql("INSERT INTO parent VALUES (1)")
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.exec_driver_sql("INSERT INTO child VALUES (2)")
    engine.dispose()
    reopened = create_sqlite_engine(settings.sqlite_url)
    try:
        with reopened.connect() as connection:
            assert connection.exec_driver_sql("SELECT id FROM parent").scalar() == 1
    finally:
        reopened.dispose()


def test_health_with_mocked_unavailable_ollama(settings):
    def unavailable(request):
        raise httpx.ConnectError("offline", request=request)

    with TestClient(create_app(settings, ollama_transport=httpx.MockTransport(unavailable)), base_url="http://localhost") as client:
        assert client.get("/api/v1/health/live").json() == {"status": "live"}
        response = client.get("/api/v1/health/ready")
        assert response.status_code == 200
        assert response.json() == {"status": "ready", "core_ready": True, "ai_available": False}
        response = client.get("/api/v1/system/status", headers={"Origin": "http://localhost:5173"})
        status = response.json()
        assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
        assert response.headers["x-request-id"]
        assert status["review_date"] == "2026-11-24"
        assert status["primary_model"] == "qwen2.5:7b"
        assert status["storage_ready"] is True
        assert status["ollama_connected"] is False
        assert status["active_model"] is None
        assert str(settings.storage_root) not in response.text
        missing = client.get("/api/v1/missing", headers={"Origin": "https://example.com"})
        assert missing.status_code == 404
        assert "access-control-allow-origin" not in missing.headers
        assert missing.json()["error"]["code"] == "HTTP_404"


def test_mocked_loaded_model_and_failed_storage(settings):
    def ollama(request):
        assert request.url.path in {"/api/tags", "/api/ps"}
        return httpx.Response(200, json={"models": [{"name": "qwen2.5:7b"}]})

    with TestClient(create_app(settings, ollama_transport=httpx.MockTransport(ollama)), base_url="http://localhost") as client:
        status = client.get("/api/v1/system/status").json()
        assert status["active_model"] == "qwen2.5:7b"
        assert status["ai_available"] is True
        (settings.storage_root / "reports").rmdir()
        assert client.get("/api/v1/health/ready").status_code == 503
        assert client.get("/api/v1/health/live").status_code == 200
