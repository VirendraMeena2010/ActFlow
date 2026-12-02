from unittest.mock import AsyncMock

import jwt
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app, create_application
from tests.database import bind_database


def test_register_login_me(database_engine):
    with TestClient(bind_database(create_application(), database_engine)) as client:
        r = client.post(
            "/api/v1/auth/register",
            json={"email": "a@x.com", "password": "secret123", "display_name": "A"},
        )
        assert r.status_code == 201
        token = r.json()["access_token"]
        r2 = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert r2.status_code == 200
        assert r2.json()["email"] == "a@x.com"


def test_duplicate_register(database_engine):
    with TestClient(bind_database(create_application(), database_engine)) as client:
        client.post(
            "/api/v1/auth/register",
            json={"email": "b@x.com", "password": "secret123", "display_name": "B"},
        )
        r = client.post(
            "/api/v1/auth/register",
            json={"email": "b@x.com", "password": "secret123", "display_name": "B"},
        )
        assert r.status_code == 409


def test_login_invalid(database_engine):
    with TestClient(bind_database(create_application(), database_engine)) as client:
        client.post(
            "/api/v1/auth/register",
            json={"email": "c@x.com", "password": "secret123", "display_name": "C"},
        )
        r = client.post("/api/v1/auth/login", json={"email": "c@x.com", "password": "wrong"})
        assert r.status_code == 401


def test_unauthenticated_me():
    with TestClient(app) as client:
        r = client.get("/api/v1/auth/me")
        assert r.status_code == 401


def test_invalid_token():
    with TestClient(app) as client:
        r = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not-a-token"})
        assert r.status_code == 401


def test_expired_token():
    settings = get_settings()
    token = jwt.encode(
        {"sub": "00000000-0000-0000-0000-000000000000", "exp": 0},
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    with TestClient(app) as client:
        r = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 401


@pytest.fixture(autouse=True)
def _assume_database_ready(monkeypatch):
    """These cases need the application to start without a live database."""
    monkeypatch.setattr(
        "app.lifespan.db_health_check", AsyncMock(return_value=True)
    )
