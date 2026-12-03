from db import SessionLocal
from models.user import User


def test_create_user_hides_password(client):
    r = client.post("/api/users/", json={"username": "oybek", "email": "o@x.uz", "password": "secret1"})
    assert r.status_code == 201
    assert "password" not in r.json()
    assert r.json()["email"] == "o@x.uz"


def test_password_is_hashed_in_db(client, user):
    with SessionLocal() as s:
        stored = s.query(User).one().password
    assert stored.startswith("pbkdf2_sha256$")
    assert "secret1" not in stored


def test_duplicate_email_conflict(client, user):
    r = client.post("/api/users/", json={"username": "boshqa", "email": "o@x.uz", "password": "secret1"})
    assert r.status_code == 409


def test_validation(client):
    assert client.post("/api/users/", json={"username": "ab", "email": "b@x.uz", "password": "123"}).status_code == 422
    assert client.post("/api/users/", json={"username": "abc", "email": "emailemas", "password": "secret1"}).status_code == 422


def test_login(client, user):
    ok = client.post("/api/users/login", json={"email": "o@x.uz", "password": "secret1"})
    assert ok.status_code == 200 and ok.json()["id"] == user["id"]
    assert client.post("/api/users/login", json={"email": "o@x.uz", "password": "xato"}).status_code == 401
    assert client.post("/api/users/login", json={"email": "yoq@x.uz", "password": "secret1"}).status_code == 401


def test_get_update_delete(client, user):
    uid = user["id"]
    assert client.get(f"/api/users/{uid}").json()["username"] == "oybek"
    r = client.put(f"/api/users/{uid}", json={"username": "yangi", "password": "newpass1"})
    assert r.status_code == 200 and r.json()["username"] == "yangi"
    assert client.post("/api/users/login", json={"email": "o@x.uz", "password": "newpass1"}).status_code == 200
    assert client.post("/api/users/login", json={"email": "o@x.uz", "password": "secret1"}).status_code == 401
    assert client.delete(f"/api/users/{uid}").status_code == 200
    assert client.get(f"/api/users/{uid}").status_code == 404


def test_update_invalidates_cache(client, user):
    uid = user["id"]
    client.get(f"/api/users/{uid}")  # keshga tushadi
    client.put(f"/api/users/{uid}", json={"username": "boshqa"})
    assert client.get(f"/api/users/{uid}").json()["username"] == "boshqa"


def test_delete_invalidates_cache(client, user):
    uid = user["id"]
    client.get(f"/api/users/{uid}")
    client.delete(f"/api/users/{uid}")
    assert client.get(f"/api/users/{uid}").status_code == 404


def test_list_users(client, user):
    r = client.get("/api/users/")
    assert r.status_code == 200 and len(r.json()) == 1
    assert "password" not in r.json()[0]
