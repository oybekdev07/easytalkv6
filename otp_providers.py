"""Tasdiqlash kodini yuborish: Telegram, SMS (Eskiz.uz), WhatsApp.

Qaysi kanal ishlashi .env dagi kalitlarga bog'liq. Hech biri sozlanmagan bo'lsa SINOV rejimi:
kod faqat server logiga yoziladi va javobda `dev_code` sifatida qaytadi (internetga chiqarishdan
oldin kamida bitta kanalni sozlang, shunda sinov rejimi o'chadi).

Diqqat: bu uchala integratsiya real kalitlarsiz sinab ko'rilmagan, API shartlari o'zgarishi mumkin.
"""
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Dict, List

from logger import get_logger

log = get_logger("otp")
TIMEOUT = 10
CHANNELS = ("telegram", "sms", "whatsapp")


class DeliveryError(Exception):
    pass


def _env(name: str) -> str:
    return os.getenv(name, "").strip()


def configured() -> Dict[str, bool]:
    return {
        "telegram": bool(_env("TELEGRAM_GATEWAY_TOKEN")),
        "sms": bool(_env("ESKIZ_EMAIL") and _env("ESKIZ_PASSWORD")),
        "whatsapp": bool(_env("WHATSAPP_TOKEN") and _env("WHATSAPP_PHONE_ID") and _env("WHATSAPP_TEMPLATE")),
    }


def dev_mode() -> bool:
    return not any(configured().values())


def available_channels() -> List[str]:
    cfg = configured()
    return list(CHANNELS) if dev_mode() else [c for c in CHANNELS if cfg[c]]


def _request(url: str, data: bytes, headers: Dict[str, str]) -> dict:
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        raw = e.read()
        log.warning("provider HTTP %s %s: %s", e.code, url.split("/")[2], raw[:200])
        raise DeliveryError(f"HTTP {e.code}")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        log.warning("provider ulanmadi %s: %s", url.split("/")[2], e)
        raise DeliveryError("Xizmatga ulanib bo'lmadi")
    try:
        return json.loads(raw or b"{}")
    except ValueError:
        return {}


def _json_post(url: str, body: dict, headers: Dict[str, str]) -> dict:
    return _request(url, json.dumps(body).encode(), {"Content-Type": "application/json", **headers})


def _multipart(fields: Dict[str, str]):
    boundary = uuid.uuid4().hex
    parts = []
    for k, v in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n')
    body = ("".join(parts) + f"--{boundary}--\r\n").encode()
    return body, {"Content-Type": f"multipart/form-data; boundary={boundary}"}


# ---------------------------------------------------------------- Telegram Gateway
def _send_telegram(phone: str, code: str) -> None:
    res = _json_post(
        "https://gatewayapi.telegram.org/sendVerificationMessage",
        {"phone_number": phone, "code": code, "ttl": 300},
        {"Authorization": "Bearer " + _env("TELEGRAM_GATEWAY_TOKEN")},
    )
    if not res.get("ok"):
        raise DeliveryError(str(res.get("error", "Telegram yubormadi")))


# ---------------------------------------------------------------- SMS: Eskiz.uz
_eskiz = {"token": "", "at": 0.0}
_eskiz_lock = threading.Lock()


def _eskiz_login() -> str:
    body, hdr = _multipart({"email": _env("ESKIZ_EMAIL"), "password": _env("ESKIZ_PASSWORD")})
    res = _request("https://notify.eskiz.uz/api/auth/login", body, hdr)
    token = (res.get("data") or {}).get("token", "")
    if not token:
        raise DeliveryError("Eskiz: kirish muvaffaqiyatsiz")
    _eskiz.update(token=token, at=time.time())
    return token


def _send_sms(phone: str, code: str) -> None:
    text = _env("ESKIZ_TEXT") or "EasyTalk tasdiqlash kodi: {code}"
    fields = {"mobile_phone": phone.lstrip("+"), "message": text.format(code=code), "from": _env("ESKIZ_FROM") or "4546"}
    with _eskiz_lock:
        token = _eskiz["token"] if time.time() - _eskiz["at"] < 20 * 86400 else ""
        token = token or _eskiz_login()
    for attempt in (1, 2):
        body, hdr = _multipart(fields)
        try:
            _request("https://notify.eskiz.uz/api/message/sms/send", body, {**hdr, "Authorization": "Bearer " + token})
            return
        except DeliveryError:
            if attempt == 2:
                raise
            with _eskiz_lock:  # token eskirgan bo'lishi mumkin
                token = _eskiz_login()


# ---------------------------------------------------------------- WhatsApp Cloud API
def _send_whatsapp(phone: str, code: str) -> None:
    lang = _env("WHATSAPP_LANG") or "uz"
    body = {
        "messaging_product": "whatsapp",
        "to": phone.lstrip("+"),
        "type": "template",
        "template": {
            "name": _env("WHATSAPP_TEMPLATE"),
            "language": {"code": lang},
            "components": [
                {"type": "body", "parameters": [{"type": "text", "text": code}]},
                {"type": "button", "sub_type": "url", "index": "0", "parameters": [{"type": "text", "text": code}]},
            ],
        },
    }
    res = _json_post(
        f"https://graph.facebook.com/v20.0/{_env('WHATSAPP_PHONE_ID')}/messages",
        body,
        {"Authorization": "Bearer " + _env("WHATSAPP_TOKEN")},
    )
    if "messages" not in res:
        raise DeliveryError("WhatsApp yubormadi")


_SENDERS = {"telegram": _send_telegram, "sms": _send_sms, "whatsapp": _send_whatsapp}


def send_code(channel: str, phone: str, code: str) -> bool:
    """Kodni yuboradi. Sinov rejimida True qaytaradi (kod logga yoziladi), real yuborilsa False."""
    if channel not in CHANNELS:
        raise DeliveryError("Noma'lum kanal")
    if dev_mode():
        log.warning("SINOV REJIMI: %s kodi %s -> %s (kanal sozlanmagan)", channel, phone[:-4] + "****", code)
        return True
    if not configured()[channel]:
        raise DeliveryError("Bu kanal sozlanmagan")
    _SENDERS[channel](phone, code)
    log.info("kod yuborildi channel=%s phone=%s", channel, phone[:-4] + "****")
    return False
