import os
import sys
import tempfile

_dir = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_dir}/test.db"
os.environ["RUN_SIMULATOR"] = "0"      # tests drive the match through the admin simulate endpoint
os.environ["LLM_API_KEY"] = ""         # tests never call a real LLM
os.environ["ADMIN_EMAIL"] = "admin@test.dev"
os.environ["ADMIN_PASSWORD"] = "adminpass1"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import itertools  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

_n = itertools.count(1)


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


def _signup(client, name="Fan"):
    i = next(_n)
    r = client.post("/api/auth/signup", json={"email": f"fan{i}@test.dev", "password": "secret12", "name": f"{name}{i}"})
    assert r.status_code == 201, r.text
    return r.json()["token"], r.json()["user"]


@pytest.fixture()
def fan(client):
    token, user = _signup(client)
    return {"Authorization": f"Bearer {token}"}, user


@pytest.fixture(scope="session")
def admin(client):
    r = client.post("/api/auth/login", json={"email": "admin@test.dev", "password": "adminpass1"})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['token']}"}
