import pytest

from security import hash_password, limiter, verify_password


def test_password_hash_roundtrip():
    h = hash_password("parol123")
    assert verify_password("parol123", h)
    assert not verify_password("boshqa", h)
    assert hash_password("parol123") != h  # har safar boshqa tuz


def test_verify_password_garbage_hash():
    assert verify_password("x", "buzuq-hash") is False


def test_security_headers(client):
    h = client.get("/").headers
    assert h["x-content-type-options"] == "nosniff"
    assert h["x-frame-options"] == "DENY"
    assert "microphone" in h["permissions-policy"]
    assert "x-request-id" in h


@pytest.fixture
def rate_limited():
    limiter.reset()
    limiter.enabled = True
    yield
    limiter.enabled = False
    limiter.reset()


def test_login_rate_limit(client, user, rate_limited):
    body = {"email": "o@x.uz", "password": "xato"}
    codes = [client.post("/api/users/login", json=body).status_code for _ in range(7)]
    assert codes[:5] == [401] * 5
    assert 429 in codes[5:]


def test_cors_blocks_unknown_origin(client):
    r = client.get("/", headers={"Origin": "https://yomon-sayt.example"})
    assert "access-control-allow-origin" not in r.headers


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["db"] is True
