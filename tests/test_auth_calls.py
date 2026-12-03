import os

import pytest
from starlette.websockets import WebSocketDisconnect

import router.auth as auth_mod
import router.signs as signs_mod
from db import SessionLocal
from models.auth import OtpCode
from models.user import User
from security import create_token, parse_token
from tests.conftest import login_phone


# ---------------------------------------------------------------- telefon bilan kirish
def test_phone_login_creates_user(client):
    assert client.get("/api/auth/config").json()["dev"] is True
    headers, user = login_phone(client, "+998 90 123-45-67", "Oybek")
    assert user["phone"] == "+998901234567" and user["username"] == "Oybek"
    assert "password" not in user
    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200 and me.json()["id"] == user["id"]


def test_national_phone_format(client):
    r = client.post("/api/auth/request-code", json={"phone": "90 123 45 67", "channel": "telegram"})
    assert r.status_code == 200
    with SessionLocal() as s:
        assert s.query(OtpCode).one().phone == "+998901234567"


def test_code_is_stored_hashed(client):
    code = client.post("/api/auth/request-code", json={"phone": "+998901234567"}).json()["dev_code"]
    with SessionLocal() as s:
        assert code not in s.query(OtpCode).one().code_hash


def test_wrong_code_locks_after_attempts(client):
    code = client.post("/api/auth/request-code", json={"phone": "+998901234567"}).json()["dev_code"]
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(auth_mod.MAX_ATTEMPTS):
        assert client.post("/api/auth/verify-code", json={"phone": "+998901234567", "code": wrong}).status_code == 400
    # to'g'ri kod ham endi o'tmaydi
    assert client.post("/api/auth/verify-code", json={"phone": "+998901234567", "code": code}).status_code == 429


def test_resend_cooldown(client):
    assert client.post("/api/auth/request-code", json={"phone": "+998901234567"}).status_code == 200
    r = client.post("/api/auth/request-code", json={"phone": "+998901234567"})
    assert r.status_code == 429


def test_code_single_use_and_expiry(client):
    code = client.post("/api/auth/request-code", json={"phone": "+998901234567"}).json()["dev_code"]
    assert client.post("/api/auth/verify-code", json={"phone": "+998901234567", "code": code}).status_code == 200
    assert client.post("/api/auth/verify-code", json={"phone": "+998901234567", "code": code}).status_code == 400
    client.post("/api/auth/request-code", json={"phone": "+998907777777"})
    with SessionLocal() as s:
        row = s.query(OtpCode).filter(OtpCode.phone == "+998907777777").one()
        from datetime import datetime, timedelta
        row.expires_at = datetime.utcnow() - timedelta(seconds=1)
        s.commit()
    assert client.post("/api/auth/verify-code", json={"phone": "+998907777777", "code": "123456"}).status_code == 400


def test_bad_phone_and_channel(client):
    assert client.post("/api/auth/request-code", json={"phone": "12"}).status_code == 422
    assert client.post("/api/auth/request-code", json={"phone": "+998901234567", "channel": "fax"}).status_code == 400


def test_token_tampering_and_no_token(client):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer x.y"}).status_code == 401
    good = create_token(1)
    assert parse_token(good)["uid"] == 1
    body, sig = good.split(".")
    assert parse_token(create_token(2).split(".")[0] + "." + sig) is None


def test_old_email_login_unaffected_by_phone_users(client, user):
    login_phone(client)
    assert client.post("/api/users/login", json={"email": "o@x.uz", "password": "secret1"}).status_code == 200
    assert client.post("/api/users/login", json={"email": "yoq@x.uz", "password": "x"}).status_code == 401


# ---------------------------------------------------------------- suhbatlarni saqlash
def test_conversation_save_and_read(client):
    h, _ = login_phone(client)
    cid = client.post("/api/conversations/", json={"mode": "offline", "peer_name": "Do'kon"}, headers=h).json()["id"]
    assert client.post(f"/api/conversations/{cid}/messages", json={"speaker": "other", "text": "Salom"}, headers=h).status_code == 201
    client.post(f"/api/conversations/{cid}/messages", json={"speaker": "sign", "text": "rahmat"}, headers=h)
    client.post(f"/api/conversations/{cid}/end", headers=h)
    one = client.get(f"/api/conversations/{cid}", headers=h).json()
    assert [m["text"] for m in one["messages"]] == ["Salom", "rahmat"] and one["ended_at"]
    lst = client.get("/api/conversations/", headers=h).json()["items"]
    assert lst[0]["count"] == 2 and lst[0]["preview"] == "rahmat"
    assert client.delete(f"/api/conversations/{cid}", headers=h).status_code == 200
    assert client.get(f"/api/conversations/{cid}", headers=h).status_code == 404


def test_conversations_are_private(client):
    h1, _ = login_phone(client, "+998901111111")
    h2, _ = login_phone(client, "+998902222222")
    cid = client.post("/api/conversations/", json={"mode": "online"}, headers=h1).json()["id"]
    assert client.get(f"/api/conversations/{cid}", headers=h2).status_code == 404
    assert client.post(f"/api/conversations/{cid}/messages", json={"speaker": "me", "text": "x"}, headers=h2).status_code == 404
    assert client.delete(f"/api/conversations/{cid}", headers=h2).status_code == 404
    assert client.get("/api/conversations/").status_code == 401


def test_conversation_validation(client):
    h, _ = login_phone(client)
    assert client.post("/api/conversations/", json={"mode": "x"}, headers=h).status_code == 422
    cid = client.post("/api/conversations/", json={"mode": "online"}, headers=h).json()["id"]
    assert client.post(f"/api/conversations/{cid}/messages", json={"speaker": "me", "text": ""}, headers=h).status_code == 422


# ---------------------------------------------------------------- kontaktlar
def test_contacts_hide_phone_and_search(client):
    h1, _ = login_phone(client, "+998901111111", "Ali")
    login_phone(client, "+998902222222", "Vali")
    items = client.get("/api/calls/contacts", headers=h1).json()["items"]
    assert [i["name"] for i in items] == ["Vali"] and "902222222" not in items[0]["phone"]
    assert client.get("/api/calls/contacts?q=Va", headers=h1).json()["items"][0]["name"] == "Vali"
    assert client.get("/api/calls/contacts?q=90 222 22 22", headers=h1).json()["items"][0]["name"] == "Vali"
    assert client.get("/api/calls/ice", headers=h1).json()["iceServers"]
    assert client.get("/api/calls/contacts").status_code == 401


# ---------------------------------------------------------------- qo'ng'iroq signalizatsiyasi
def _auth(ws, headers):
    ws.send_json({"type": "auth", "token": headers["Authorization"].split()[1]})
    assert ws.receive_json()["type"] == "ready"


def test_call_flow_and_relay(client):
    h1, u1 = login_phone(client, "+998901111111", "Ali")
    h2, u2 = login_phone(client, "+998902222222", "Vali")
    with client.websocket_connect("/ws/call") as a, client.websocket_connect("/ws/call") as b:
        _auth(a, h1)
        _auth(b, h2)
        assert client.get("/api/calls/contacts", headers=h1).json()["items"][0]["online"] is True
        # qabul qilinmasdan signal o'tmaydi
        a.send_json({"type": "signal", "to": u2["id"], "data": {"sdp": "x"}})
        a.send_json({"type": "call", "to": u2["id"]})
        inc = b.receive_json()
        assert inc == {"type": "incoming", "from": u1["id"], "name": "Ali"}
        b.send_json({"type": "accept", "to": u1["id"]})
        assert a.receive_json()["type"] == "accepted"
        a.send_json({"type": "signal", "to": u2["id"], "data": {"sdp": "offer"}})
        assert b.receive_json() == {"type": "signal", "from": u1["id"], "data": {"sdp": "offer"}}
        b.send_json({"type": "caption", "to": u1["id"], "text": "salom", "final": True})
        assert a.receive_json()["text"] == "salom"
        a.send_json({"type": "hangup", "to": u2["id"]})
        assert b.receive_json()["type"] == "hangup"


def test_call_unavailable_busy_reject(client):
    h1, u1 = login_phone(client, "+998901111111")
    h2, u2 = login_phone(client, "+998902222222")
    h3, u3 = login_phone(client, "+998903333333")
    with client.websocket_connect("/ws/call") as a:
        _auth(a, h1)
        a.send_json({"type": "call", "to": u2["id"]})  # u2 oflayn
        assert a.receive_json()["type"] == "unavailable"
        with client.websocket_connect("/ws/call") as b, client.websocket_connect("/ws/call") as c:
            _auth(b, h2)
            _auth(c, h3)
            a.send_json({"type": "call", "to": u2["id"]})
            assert b.receive_json()["type"] == "incoming"
            c.send_json({"type": "call", "to": u2["id"]})  # u2 band
            assert c.receive_json()["type"] == "busy"
            b.send_json({"type": "reject", "to": u1["id"]})
            assert a.receive_json()["type"] == "rejected"


def test_call_ws_requires_valid_token(client):
    with client.websocket_connect("/ws/call") as ws:
        ws.send_json({"type": "auth", "token": "yaroqsiz"})
        assert ws.receive_json()["type"] == "error"
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()


def test_disconnect_notifies_peer(client):
    h1, u1 = login_phone(client, "+998901111111")
    h2, u2 = login_phone(client, "+998902222222")
    with client.websocket_connect("/ws/call") as a:
        _auth(a, h1)
        with client.websocket_connect("/ws/call") as b:
            _auth(b, h2)
            a.send_json({"type": "call", "to": u2["id"]})
            b.receive_json()
            b.send_json({"type": "accept", "to": u1["id"]})
            a.receive_json()
        assert a.receive_json() == {"type": "hangup", "from": u2["id"]}


# ---------------------------------------------------------------- admin
def test_admin_requires_key_or_admin_phone(client, monkeypatch):
    assert client.get("/api/admin/check", headers={"x-forwarded-for": "1.2.3.4"}).status_code == 403
    monkeypatch.setenv("ADMIN_KEY", "kalit123")
    assert client.get("/api/admin/stats").status_code == 403
    assert client.get("/api/admin/stats", headers={"X-Admin-Key": "kalit123"}).json()["users"] == 0
    # oddiy foydalanuvchi tokeni admin emas
    h, _ = login_phone(client, "+998901111111")
    assert client.get("/api/admin/users", headers=h).status_code == 403
    monkeypatch.setenv("ADMIN_PHONES", "+998909999999")
    ha, _ = login_phone(client, "+998909999999")
    users = client.get("/api/admin/users", headers=ha).json()["items"]
    assert {u["phone"] for u in users} == {"+998901111111", "+998909999999"}


def test_admin_phone_token_can_upload_video(client, monkeypatch, tmp_path):
    monkeypatch.setenv("ADMIN_KEY", "kalit123")
    monkeypatch.setenv("ADMIN_PHONES", "+998909999999")
    monkeypatch.setattr(signs_mod, "MEDIA_DIR", str(tmp_path))
    gif = b"GIF89a" + b"\x00" * 20
    h, _ = login_phone(client, "+998901111111")
    assert client.post("/api/signs/words/salom", files={"file": ("a.gif", gif)}, headers=h).status_code == 403
    ha, _ = login_phone(client, "+998909999999")
    assert client.post("/api/signs/words/salom", files={"file": ("a.gif", gif)}, headers=ha).status_code == 200
    assert (tmp_path / "words" / "salom.gif").exists()


# ---------------------------------------------------------------- ibora bo'yicha video qidirish
def test_phrase_lookup_prefers_longest(client, monkeypatch, tmp_path):
    words = tmp_path / "words"
    words.mkdir()
    for name in ("xushkelibsiz.mp4", "salom.mp4"):
        (words / name).write_bytes(b"\x00\x00\x00\x18ftypmp42")
    monkeypatch.setattr(signs_mod, "MEDIA_DIR", str(tmp_path))
    items = client.get("/api/signs/lookup", params={"text": "salom xush kelibsiz do'st"}).json()["items"]
    assert [(i["word"], i["type"]) for i in items] == [("salom", "video"), ("xush kelibsiz", "video"), ("do'st", "spelling")]
