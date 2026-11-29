from fastapi.testclient import TestClient

from app.main import app


def test_health_reports_running_service() -> None:
    client = TestClient(app)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "retaivo-ai-service",
        "environment": "development",
    }
