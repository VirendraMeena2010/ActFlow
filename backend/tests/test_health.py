from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.main import app


def test_health_check() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@pytest.fixture(autouse=True)
def _assume_database_ready(monkeypatch):
    """These cases need the application to start without a live database."""
    monkeypatch.setattr(
        "app.lifespan.db_health_check", AsyncMock(return_value=True)
    )
