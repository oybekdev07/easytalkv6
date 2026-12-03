"""Test sozlamalari. Muhim: env o'zgaruvchilar ilova import qilinishidan OLDIN o'rnatiladi,
shuning uchun testlar hech qachon haqiqiy easytalk.db ga tegmaydi."""
import io
import os
import sys
import tempfile
import wave

import numpy as np
import pytest

_TMP = tempfile.mkdtemp(prefix="easytalk_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP}/test.db"
os.environ["LOG_DIR"] = _TMP
os.environ["USER_SAMPLES_FILE"] = f"{_TMP}/user_samples.jsonl"
os.environ["RATE_LIMIT_ENABLED"] = "0"   # alohida testda yoqiladi
os.environ.pop("REDIS_URL", None)
for _k in ("TELEGRAM_GATEWAY_TOKEN", "ESKIZ_EMAIL", "ESKIZ_PASSWORD", "WHATSAPP_TOKEN", "ADMIN_KEY", "ADMIN_PHONES"):
    os.environ.pop(_k, None)  # testlar sinov rejimida ishlaydi
os.environ["DATA_DIR"] = _TMP
os.environ["SECRET_KEY"] = "test-secret"

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402

from cache import cache  # noqa: E402
from db import SessionLocal  # noqa: E402
from main import app  # noqa: E402
from models.auth import OtpCode  # noqa: E402
from models.chat import Conversation, Message  # noqa: E402
from models.translation import Translation  # noqa: E402
from models.user import User  # noqa: E402
from router.speech_recognizer import MODEL_PATH  # noqa: E402

HAS_MODEL = os.path.isdir(MODEL_PATH)
needs_model = pytest.mark.skipif(not HAS_MODEL, reason=f"Vosk modeli yo'q: {MODEL_PATH}")


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:  # lifespan: migratsiyalar bajariladi
        yield c


@pytest.fixture(autouse=True)
def clean_state(client):
    """Har test oldidan baza va kesh toza."""
    with SessionLocal() as s:
        s.query(Message).delete()
        s.query(Conversation).delete()
        s.query(OtpCode).delete()
        s.query(Translation).delete()
        s.query(User).delete()
        s.commit()
    cache.clear()
    yield


@pytest.fixture
def user(client):
    r = client.post("/api/users/", json={"username": "oybek", "email": "o@x.uz", "password": "secret1"})
    assert r.status_code == 201
    return r.json()


def make_wav(rate=16000, channels=1, seconds=1) -> bytes:
    """Jimjit WAV (test uchun)."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.zeros(rate * seconds * channels, dtype=np.int16).tobytes())
    return buf.getvalue()


def login_phone(client, phone="+998901234567", name=None):
    """Sinov rejimida telefon bilan kiradi; (headers, user) qaytaradi."""
    r = client.post("/api/auth/request-code", json={"phone": phone, "channel": "sms"})
    assert r.status_code == 200, r.text
    body = {"phone": phone, "code": r.json()["dev_code"]}
    if name:
        body["username"] = name
    r = client.post("/api/auth/verify-code", json=body)
    assert r.status_code == 200, r.text
    j = r.json()
    return {"Authorization": "Bearer " + j["token"]}, j["user"]
