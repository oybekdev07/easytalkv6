"""Jonli (real-time) aloqa: WebSocket.

/ws/speech  klient: 16 kHz, mono, 16-bit PCM bo'laklarni (binary) yuboradi
            server: {"type":"partial","text":...} (tilga olinayotgan gap)
                    {"type":"final","text":...}   (tugagan gap)
            klient matn xabari yuborishi mumkin: {"type":"end"} (qolganini yakunla),
            {"type":"reset"}.
/ws/sign    klient: JPEG kadrlarni (binary) yuboradi, har javobni kutib keyingisini yuboradi
            server: {"hand_found":bool,"sign":..,"stable_sign":..,"fingers":{..}}
"""
import asyncio
import json
import os
import threading
from collections import defaultdict
from typing import Dict

from fastapi import APIRouter, WebSocket

from logger import get_logger
from router.sign_recognizer import LiveSignRecognizer, SignUnavailable
from router.speech_recognizer import SpeechError, create_recognizer
from security import origin_allowed

router = APIRouter()
log = get_logger("ws")

MAX_TOTAL = int(os.getenv("WS_MAX_CONNECTIONS", "6"))   # jami bir vaqtdagi ulanishlar
MAX_PER_IP = int(os.getenv("WS_MAX_PER_IP", "2"))       # bitta IP dan
IDLE_TIMEOUT = float(os.getenv("WS_IDLE_TIMEOUT", "60"))  # sukut (soniya)
MAX_SESSION_SEC = int(os.getenv("WS_MAX_SESSION_SEC", "600"))  # nutq sessiyasi uzunligi
MAX_AUDIO_CHUNK = 64 * 1024
MAX_FRAME = 2 * 1024 * 1024

_lock = threading.Lock()
_per_ip: Dict[str, int] = defaultdict(int)
_total = 0


def _acquire(ip: str) -> bool:
    global _total
    with _lock:
        if _total >= MAX_TOTAL or _per_ip[ip] >= MAX_PER_IP:
            return False
        _total += 1
        _per_ip[ip] += 1
        return True


def _release(ip: str) -> None:
    global _total
    with _lock:
        _total = max(0, _total - 1)
        _per_ip[ip] = max(0, _per_ip[ip] - 1)
        if _per_ip[ip] == 0:
            _per_ip.pop(ip, None)


def _ip(ws: WebSocket) -> str:
    return ws.client.host if ws.client else "-"


async def _admit(ws: WebSocket, name: str) -> bool:
    """Origin va ulanish limitini tekshiradi. Qabul qilinsa True."""
    ip = _ip(ws)
    if not origin_allowed(ws):
        log.warning("%s: origin rad etildi ip=%s origin=%s", name, ip, ws.headers.get("origin"))
        await ws.close(code=1008)  # policy violation
        return False
    if not _acquire(ip):
        log.warning("%s: ulanish limiti ip=%s", name, ip)
        await ws.close(code=1013)  # try again later
        return False
    await ws.accept()
    return True


async def _recv(ws: WebSocket):
    """Xabar kutadi; IDLE_TIMEOUT soniya jim bo'lsa TimeoutError."""
    return await asyncio.wait_for(ws.receive(), timeout=IDLE_TIMEOUT)


@router.websocket("/ws/speech")
async def ws_speech(ws: WebSocket):
    if not await _admit(ws, "speech"):
        return
    ip = _ip(ws)
    log.info("speech ulandi ip=%s", ip)
    try:
        try:
            rec = create_recognizer()
        except SpeechError as e:
            await ws.send_json({"type": "error", "detail": e.message})
            await ws.close(code=1011)
            return

        total_bytes = 0
        max_bytes = MAX_SESSION_SEC * 16000 * 2
        last_partial = ""
        while True:
            msg = await _recv(ws)
            if msg["type"] == "websocket.disconnect":
                break

            if msg.get("bytes") is not None:
                chunk = msg["bytes"]
                if len(chunk) > MAX_AUDIO_CHUNK:
                    await ws.send_json({"type": "error", "detail": "Bo'lak juda katta"})
                    await ws.close(code=1009)
                    break
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    await ws.send_json({"type": "error", "detail": "Sessiya vaqti tugadi, qaytadan ulaning"})
                    await ws.close(code=1000)
                    break
                is_final = await asyncio.to_thread(rec.AcceptWaveform, chunk)
                if is_final:
                    text = json.loads(rec.Result()).get("text", "")
                    last_partial = ""
                    if text:
                        await ws.send_json({"type": "final", "text": text})
                else:
                    partial = json.loads(rec.PartialResult()).get("partial", "")
                    if partial and partial != last_partial:
                        last_partial = partial
                        await ws.send_json({"type": "partial", "text": partial})

            elif msg.get("text") is not None:
                try:
                    cmd = json.loads(msg["text"]).get("type")
                except (ValueError, AttributeError):
                    cmd = None
                if cmd == "end":
                    text = json.loads(rec.FinalResult()).get("text", "")
                    last_partial = ""
                    await ws.send_json({"type": "final", "text": text})
                elif cmd == "reset":
                    rec.Reset()
                    last_partial = ""
                else:
                    await ws.send_json({"type": "error", "detail": "Noma'lum buyruq"})
    except asyncio.TimeoutError:
        log.info("speech: sukut tufayli yopildi ip=%s", ip)
        await ws.close(code=1001)
    except Exception:
        # Mijoz uzilib qolishi oddiy hol; qolgan xatolar logga tushadi
        log.exception("speech xatosi ip=%s", ip)
    finally:
        _release(ip)
        log.info("speech uzildi ip=%s", ip)


@router.websocket("/ws/sign")
async def ws_sign(ws: WebSocket):
    if not await _admit(ws, "sign"):
        return
    ip = _ip(ws)
    log.info("sign ulandi ip=%s", ip)
    live = None
    try:
        try:
            live = await asyncio.to_thread(LiveSignRecognizer)
        except SignUnavailable as e:
            await ws.send_json({"error": str(e)})
            await ws.close(code=1011)
            return
        while True:
            msg = await _recv(ws)
            if msg["type"] == "websocket.disconnect":
                break
            frame = msg.get("bytes")
            if frame is None:
                await ws.send_json({"error": "Faqat JPEG kadr (binary) yuboring"})
                continue
            if len(frame) > MAX_FRAME:
                await ws.send_json({"error": "Kadr juda katta"})
                await ws.close(code=1009)
                break
            try:
                result = await asyncio.to_thread(live.process, frame)
            except ValueError as e:
                result = {"error": str(e)}
            await ws.send_json(result)
    except asyncio.TimeoutError:
        log.info("sign: sukut tufayli yopildi ip=%s", ip)
        await ws.close(code=1001)
    except Exception:
        log.exception("sign xatosi ip=%s", ip)
    finally:
        if live is not None:
            live.close()
        _release(ip)
        log.info("sign uzildi ip=%s", ip)
