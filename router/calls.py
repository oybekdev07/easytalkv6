"""Onlayn qo'ng'iroq: kontaktlar, ICE serverlar va WebRTC signalizatsiya (WebSocket).

Audio/video to'g'ridan-to'g'ri qurilmalar orasida (WebRTC) o'tadi, server faqat "kim kimga qo'ng'iroq
qilyapti" va ulanish ma'lumotlarini uzatadi. Gap matni (subtitr) ham shu orqali yuboriladi.

DIQQAT: ulanishlar xotirada saqlanadi, shuning uchun serverni BITTA jarayonda ishga tushiring
(`uvicorn main:app`, `--workers` siz). Ko'p jarayon uchun Redis pub/sub kerak bo'ladi.

/ws/call protokoli (JSON):
  klient -> {"type":"auth","token":...}                       birinchi xabar
  klient -> {"type":"call","to":ID} | {"type":"accept","to":ID} | {"type":"reject","to":ID}
            {"type":"signal","to":ID,"data":{sdp|candidate}} | {"type":"caption","to":ID,"text":..}
            {"type":"hangup","to":ID} | {"type":"ping"}
  server -> {"type":"ready"} {"type":"incoming","from":ID,"name":..} {"type":"accepted"|"rejected"|
            "hangup"|"unavailable"|"busy","from":ID} {"type":"signal"|"caption","from":ID,...}
"""
import asyncio
import json
import os
from typing import Dict, Optional

from fastapi import APIRouter, Depends, Query, WebSocket
from sqlalchemy.orm import Session

from db import SessionLocal, get_db
from logger import get_logger
from models.user import User
from router.auth import current_user
from security import origin_allowed, parse_token

router = APIRouter()
ws_router = APIRouter()  # /ws/call prefikssiz ulanadi
log = get_logger("calls")

AUTH_TIMEOUT = 10
IDLE_TIMEOUT = float(os.getenv("CALL_IDLE_TIMEOUT", "90"))  # klient har ~25 s da ping yuboradi
MAX_CAPTION = 500

_conns: Dict[int, WebSocket] = {}   # user_id -> ulanish
_names: Dict[int, str] = {}
_ringing: Dict[int, int] = {}        # chaqirilayotgan (callee) -> chaqiruvchi
_peer: Dict[int, int] = {}           # suhbatdagi ikki tomon (ikkala yo'nalishda)


def online_ids() -> set:
    return set(_conns)


def _mask(phone: Optional[str]) -> str:
    return (phone[:4] + " ** *** " + phone[-4:-2] + " " + phone[-2:]) if phone and len(phone) > 8 else ""


@router.get("/contacts")
def contacts(q: str = Query(default="", max_length=30), user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Ro'yxatdan o'tgan foydalanuvchilar. Telefon raqamlar yashirin; to'liq raqamni yozsangiz
    o'sha odam topiladi."""
    q = q.strip()
    query = db.query(User).filter(User.id != user.id, User.is_verified.is_(True))
    digits = "".join(ch for ch in q if ch.isdigit())
    if len(digits) >= 9:
        query = query.filter(User.phone.like("%" + digits[-9:]))
    elif q:
        query = query.filter(User.username.ilike(f"%{q}%"))
    online = online_ids()
    rows = [{"id": u.id, "name": u.username, "phone": _mask(u.phone), "online": u.id in online}
            for u in query.order_by(User.id.desc()).limit(100).all()]
    rows.sort(key=lambda r: not r["online"])
    return {"items": rows}


@router.get("/ice")
def ice(user: User = Depends(current_user)):
    """WebRTC uchun STUN/TURN. Mobil internetda TURN server kerak bo'lishi mumkin (README)."""
    raw = os.getenv("ICE_SERVERS", "")
    try:
        servers = json.loads(raw) if raw else None
    except ValueError:
        servers = None
    return {"iceServers": servers or [{"urls": "stun:stun.l.google.com:19302"}]}


async def _send(uid: int, msg: dict) -> bool:
    ws = _conns.get(uid)
    if not ws:
        return False
    try:
        await ws.send_json(msg)
        return True
    except Exception:
        return False


def _clear(uid: int) -> Optional[int]:
    """Foydalanuvchining qo'ng'iroq holatini tozalaydi, ikkinchi tomonni qaytaradi."""
    other = _peer.pop(uid, None)
    if other is not None and _peer.get(other) == uid:
        _peer.pop(other, None)
    for callee, caller in list(_ringing.items()):
        if callee == uid or caller == uid:
            _ringing.pop(callee, None)
            other = other or (caller if callee == uid else callee)
    return other


async def _handle(uid: int, msg: dict) -> None:
    kind, to = msg.get("type"), msg.get("to")
    if kind == "ping":
        await _send(uid, {"type": "pong"})
        return
    if not isinstance(to, int) or to == uid:
        return
    if kind == "call":
        if to not in _conns:
            await _send(uid, {"type": "unavailable", "from": to})
        elif to in _peer or to in _ringing or uid in _peer:
            await _send(uid, {"type": "busy", "from": to})
        else:
            _ringing[to] = uid
            await _send(to, {"type": "incoming", "from": uid, "name": _names.get(uid, "")})
    elif kind == "accept":
        if _ringing.get(uid) == to:
            _ringing.pop(uid, None)
            _peer[uid], _peer[to] = to, uid
            await _send(to, {"type": "accepted", "from": uid})
    elif kind == "reject":
        if _ringing.get(uid) == to:
            _ringing.pop(uid, None)
            await _send(to, {"type": "rejected", "from": uid})
    elif kind in ("signal", "caption"):
        if _peer.get(uid) != to:  # faqat suhbatdagi tomonga
            return
        if kind == "signal":
            await _send(to, {"type": "signal", "from": uid, "data": msg.get("data")})
        else:
            text = str(msg.get("text", ""))[:MAX_CAPTION]
            if text:
                await _send(to, {"type": "caption", "from": uid, "text": text, "final": bool(msg.get("final", True))})
    elif kind == "hangup":
        if _peer.get(uid) == to or _ringing.get(to) == uid or _ringing.get(uid) == to:
            _clear(uid)
            await _send(to, {"type": "hangup", "from": uid})


@ws_router.websocket("/ws/call")
async def ws_call(ws: WebSocket):
    if not origin_allowed(ws):
        await ws.close(code=1008)
        return
    await ws.accept()
    uid: Optional[int] = None
    try:
        first = json.loads(await asyncio.wait_for(ws.receive_text(), timeout=AUTH_TIMEOUT))
        payload = parse_token(first.get("token")) if first.get("type") == "auth" else None
        user = None
        if payload:
            with SessionLocal() as db:
                user = db.get(User, payload["uid"])
                name = user.username if user else ""
        if not user:
            await ws.send_json({"type": "error", "detail": "Kirish kerak"})
            await ws.close(code=1008)
            return
        uid = user.id
        old = _conns.get(uid)
        _conns[uid], _names[uid] = ws, name
        if old is not None:  # boshqa qurilmadan kirildi: eskisini yopamiz
            try:
                await old.close(code=1000)
            except Exception:
                pass
        await ws.send_json({"type": "ready", "id": uid})
        log.info("call ulandi id=%s", uid)
        while True:
            raw = await asyncio.wait_for(ws.receive_text(), timeout=IDLE_TIMEOUT)
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if isinstance(msg, dict):
                await _handle(uid, msg)
    except (asyncio.TimeoutError, ValueError):
        pass
    except Exception as e:  # WebSocketDisconnect va boshqalar
        if e.__class__.__name__ != "WebSocketDisconnect":
            log.exception("call xatosi id=%s", uid)
    finally:
        if uid is not None and _conns.get(uid) is ws:
            _conns.pop(uid, None)
            _names.pop(uid, None)
            other = _clear(uid)
            if other is not None:
                await _send(other, {"type": "hangup", "from": uid})
            log.info("call uzildi id=%s", uid)
