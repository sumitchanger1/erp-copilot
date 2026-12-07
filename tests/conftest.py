import os

for f in ("test_erp.db",):
    if os.path.exists(f):
        os.remove(f)
os.environ["DATABASE_URL"] = "sqlite:///./test_erp.db"
os.environ["JWT_SECRET"] = "test-secret-test-secret-test-secret-32b"
os.environ["AUTO_SEED"] = "true"

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:  # runs lifespan: creates tables + seeds
        yield c


@pytest.fixture(scope="session", autouse=True)
def _boot(client):
    """Ensure tables exist and demo data is seeded before any test runs."""
    yield


def login(client, email):
    r = client.post("/auth/login", json={"email": email, "password": "demo123"})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="session")
def acme(client):
    return login(client, "admin@acme.com")


@pytest.fixture(scope="session")
def acme_viewer(client):
    return login(client, "viewer@acme.com")


@pytest.fixture(scope="session")
def globex(client):
    return login(client, "admin@globex.com")
