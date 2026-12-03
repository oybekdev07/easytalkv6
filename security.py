"""Xavfsizlik: parol hash, rate limiting, xavfsizlik headerlari, WebSocket origin tekshiruvi."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import List, Optional

from fastapi import Request, WebSocket
from slowapi import Limiter
from slowapi.util import get_remote_address

# ---------------------------------------------------------------- parol
ITERATIONS = 200_000


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return "pbkdf2_sha256${}${}${}".format(
        ITERATIONS,
        base64.b64encode(salt).decode(),
        base64.b64encode(digest).decode(),
    )


def verify_password(password: str, stored: str) -> bool:
    if not stored:  # telefon orqali kirgan foydalanuvchida parol yo'q
        return False
    try:
        _, iters, salt_b64, hash_b64 = stored.split("$")
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(hash_b64)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, int(iters))
        return hmac.compare_digest(digest, expected)
    except (ValueError, TypeError):
        return False


# ---------------------------------------------------------------- rate limiting
# IP manzil bo'yicha. Redis bo'lsa limitlar barcha serverlar orasida umumiy bo'ladi.
# Redis o'chib qolsa xotiraga o'tadi (in_memory_fallback), so'rovlarni rad etmaydi.
RATE_LIMIT_DEFAULT = os.getenv("RATE_LIMIT_DEFAULT", "120/minute")
LIMIT_LOGIN = os.getenv("RATE_LIMIT_LOGIN", "5/minute")      # parol terib ko'rishdan himoya
LIMIT_REGISTER = os.getenv("RATE_LIMIT_REGISTER", "10/minute")
LIMIT_HEAVY = os.getenv("RATE_LIMIT_HEAVY", "20/minute")     # nutq/imo/ovoz (og'ir ishlar)

limiter = Limiter(
    key_func=get_remote_address,
    default_limits=[RATE_LIMIT_DEFAULT],
    storage_uri=os.getenv("REDIS_URL") or "memory://",
    enabled=os.getenv("RATE_LIMIT_ENABLED", "1") == "1",
    in_memory_fallback_enabled=True,
    swallow_errors=True,
)


# ---------------------------------------------------------------- headerlar
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    # Mikrofon va kamera faqat shu saytning o'zida
    response.headers.setdefault("Permissions-Policy", "microphone=(self), camera=(self), geolocation=()")
    return response


# ---------------------------------------------------------------- WebSocket
def allowed_origins() -> List[str]:
    return [
        o.strip()
        for o in os.getenv(
            "ALLOWED_ORIGINS",
            "http://localhost:8000,http://127.0.0.1:8000,http://localhost:3000,http://localhost:5173",
        ).split(",")
        if o.strip()
    ]


def origin_allowed(ws: WebSocket) -> bool:
    """CORS WebSocket'ni himoya qilmaydi, shuning uchun Origin'ni o'zimiz tekshiramiz.
    Origin yo'q (brauzer emas, masalan Python klient) bo'lsa ruxsat beramiz.
    """
    origin = ws.headers.get("origin")
    if not origin:
        return True
    if origin in allowed_origins():
        return True
    host = ws.headers.get("host", "")
    return origin.split("://", 1)[-1] == host  # saytning o'z manzili


# ---------------------------------------------------------------- maxfiy kalit va tokenlar
def _load_secret() -> bytes:
    """SECRET_KEY berilsa o'sha; bo'lmasa data/secret.key da bir marta yaratiladi
    (server qayta ishga tushganda tokenlar yaroqli qoladi)."""
    env = os.getenv("SECRET_KEY", "")
    if env:
        return env.encode()
    path = os.path.join(os.getenv("DATA_DIR", "data"), "secret.key")
    try:
        with open(path, "rb") as f:
            data = f.read().strip()
            if data:
                return data
    except OSError:
        pass
    key = secrets.token_hex(32).encode()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(key)
    except OSError:
        pass  # yozib bo'lmasa: faqat shu jarayon uchun (qayta ishga tushganda yangi token kerak bo'ladi)
    return key


SECRET = _load_secret()
TOKEN_TTL = int(os.getenv("TOKEN_TTL_DAYS", "30")) * 86400


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def admin_phones() -> set:
    return {p.strip() for p in os.getenv("ADMIN_PHONES", "").split(",") if p.strip()}


def create_token(user_id: int, is_admin: bool = False) -> str:
    body = _b64(json.dumps({"uid": user_id, "adm": bool(is_admin), "exp": int(time.time()) + TOKEN_TTL}).encode())
    sig = _b64(hmac.new(SECRET, body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def parse_token(token: Optional[str]) -> Optional[dict]:
    """Yaroqli bo'lsa {"uid", "adm", "exp"}, aks holda None."""
    try:
        body, sig = (token or "").split(".", 1)
        good = _b64(hmac.new(SECRET, body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, good):
            return None
        data = json.loads(_unb64(body))
        if data["exp"] < time.time():
            return None
        return data
    except (ValueError, KeyError, TypeError):
        return None


def code_hash(phone: str, code: str) -> str:
    return hmac.new(SECRET, f"{phone}:{code}".encode(), hashlib.sha256).hexdigest()
