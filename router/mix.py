import hashlib
import io
import os

from fastapi import APIRouter, File, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from cache import cache
from logger import client_ip, get_logger
from router.sign_recognizer import SignUnavailable, recognize_sign_from_image
from router.speech_recognizer import SpeechError, recognize_from_audio
from security import LIMIT_HEAVY, limiter

mix_router = APIRouter()
log = get_logger("mix")

MAX_UPLOAD = 20 * 1024 * 1024  # 20 MB
# gTTS o'zbek tilini qo'llamaydi. Turk tili lotin o'zbekchaga ruschadan ancha yaqin o'qiydi.
TTS_LANG = os.getenv("TTS_LANG", "tr")
TTS_TTL = 24 * 3600  # bir xil matn uchun ovoz 1 kun saqlanadi


class SpeakRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    lang: str = TTS_LANG


async def _read_limited(file: UploadFile) -> bytes:
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(status_code=413, detail="Fayl juda katta (maks. 20 MB)")
    return data


@mix_router.get("/")
def mix_endpoint():
    return {"message": "Mix API"}


@mix_router.post("/recognize/speech")
@limiter.limit(LIMIT_HEAVY)
async def recognize_speech(request: Request, file: UploadFile = File(...)):
    """Audio (WAV) yuboring -> matn qaytadi."""
    raw = await _read_limited(file)
    try:
        text = recognize_from_audio(raw)
    except SpeechError as e:
        log.warning("speech xato: %s ip=%s", e.message, client_ip(request))
        raise HTTPException(status_code=e.status, detail=e.message)
    return {"recognized_text": text}


@mix_router.post("/recognize/sign")
@limiter.limit(LIMIT_HEAVY)
async def recognize_sign(request: Request, file: UploadFile = File(...)):
    """Kamera rasmi (jpg/png) yuboring -> taniqlangan imo qaytadi."""
    raw = await _read_limited(file)
    try:
        return recognize_sign_from_image(raw)
    except SignUnavailable as e:
        raise HTTPException(status_code=503, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@mix_router.post("/speak")
@limiter.limit(LIMIT_HEAVY)
def speak(request: Request, req: SpeakRequest):
    """Matn yuboring -> mp3 audio qaytadi. Bir xil matn keshdan olinadi."""
    from gtts import gTTS
    from gtts.lang import tts_langs

    if req.lang not in tts_langs():
        raise HTTPException(status_code=400, detail=f"Til qo'llanmaydi: {req.lang}")

    key = "tts:" + hashlib.sha256(f"{req.lang}\n{req.text}".encode()).hexdigest()
    cached = cache.get(key)
    if cached is not None:
        return Response(content=cached, media_type="audio/mpeg", headers={"X-Cache": "HIT"})

    buf = io.BytesIO()
    try:
        gTTS(req.text, lang=req.lang).write_to_fp(buf)
    except Exception as e:  # gTTS internet talab qiladi
        log.warning("tts xato: %s", e)
        raise HTTPException(status_code=502, detail=f"Ovoz yaratib bo'lmadi (internet kerak): {e}")
    audio = buf.getvalue()
    cache.set(key, audio, ttl=TTS_TTL)
    return Response(content=audio, media_type="audio/mpeg", headers={"X-Cache": "MISS"})
