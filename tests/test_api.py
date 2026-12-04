from fastapi.testclient import TestClient

from stock_screener import __version__
from stock_screener.api import create_app


def test_status():
    client = TestClient(create_app())
    response = client.get("/api/status")
    assert response.status_code == 200
    body = response.json()
    assert body["version"] == __version__
    assert body["quotes_as_of"] is None


def test_serves_frontend(tmp_path):
    (tmp_path / "index.html").write_text("<!doctype html><title>ok</title>")
    client = TestClient(create_app(tmp_path))
    assert "ok" in client.get("/").text
    # les routes API restent prioritaires sur les fichiers statiques
    assert client.get("/api/status").status_code == 200
