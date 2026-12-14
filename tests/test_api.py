"""Tests for FastAPI endpoints and URL builder."""

from fastapi.testclient import TestClient

from src.api.main import app
from src.ingestion.downloader import build_sgg_url


def test_build_sgg_url_normalizes_aliases():
    assert build_sgg_url("decrets", "2025-652") == "https://sgg.gouv.bj/doc/decret-2025-652/download"
    assert build_sgg_url("accords", "2025-578") == "https://sgg.gouv.bj/doc/accord-2025-578/download"


def test_api_health_and_documents():
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert "indexed_documents" in body

    docs_resp = client.get("/documents")
    assert docs_resp.status_code == 200
    assert "documents" in docs_resp.json()
