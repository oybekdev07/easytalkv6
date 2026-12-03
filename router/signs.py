"""Matn -> imo: so'z uchun tayyor GIF/video, bo'lmasa harf-harf (barmoq alifbosi) GIF.

Media papkasi (`media/`, `MEDIA_DIR` bilan o'zgartiriladi) `/media/...` da ochiladi:
    media/letters/A.gif, A.png, G_.gif (G'), O_.gif (O')   alifbo (avtomatik yaratilgan)
    media/words/salom.mp4 | .webm | .gif                    so'zlar (o'zingiz qo'shasiz)
Fayl nomi so'zning kichik harfli, belgisiz ko'rinishi: "yo'q" -> yoq.mp4
"""
import hmac
import os
from typing import Dict, List, Optional

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, Response, UploadFile

from cache import cache
from logger import get_logger
from security import LIMIT_HEAVY, limiter, parse_token
from sign_lang import dataset
from sign_lang.text import LABELS, letter_slug, letters_of, normalize, split_words, word_slug
from sign_lang.wordlist import all_words

router = APIRouter()
log = get_logger("signs")

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEDIA_DIR = os.getenv("MEDIA_DIR", os.path.join(BASE_DIR, "media"))
MEDIA_URL = "/media"
VIDEO_EXT = {".mp4": "video", ".webm": "video", ".gif": "gif"}  # qidiruv tartibi
MAX_TEXT = 200
MAX_GIF_TEXT = 40
GIF_TTL = 24 * 3600
MAX_WORD_FILE = int(os.getenv("MAX_WORD_MB", "40")) * 1024 * 1024
MAX_SAMPLE_FRAME = 2 * 1024 * 1024
LIMIT_SAMPLES = os.getenv("RATE_LIMIT_SAMPLES", "120/minute")  # namuna yig'ishda ko'p kadr yuboriladi


def require_admin(request: Request) -> None:
    """Yozish (video yuklash, namuna qo'shish) faqat egasiga.
    ADMIN_KEY berilsa: `X-Admin-Key` headeri mos kelishi shart.
    Berilmasa: faqat shu kompyuterning o'zidan (proxy ortida emas) ruxsat."""
    # Admin telefon raqami bilan kirgan bo'lsa (ADMIN_PHONES) token yetarli
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        payload = parse_token(auth[7:].strip())
        if payload and payload.get("adm"):
            return
    key = os.getenv("ADMIN_KEY", "")
    if key:
        if not hmac.compare_digest(request.headers.get("x-admin-key", ""), key):
            raise HTTPException(status_code=403, detail="Admin kaliti noto'g'ri")
        return
    host = request.client.host if request.client else ""
    proxied = "x-forwarded-for" in request.headers or "forwarded" in request.headers
    if host in ("127.0.0.1", "::1") and not proxied:
        return
    raise HTTPException(status_code=403, detail="Yozish uchun serverda ADMIN_KEY o'rnating va X-Admin-Key yuboring")


def _sniff_ext(data: bytes) -> Optional[str]:
    """Fayl turini imzosidan aniqlaydi (nomiga ishonmaymiz)."""
    if data[:4] == b"\x1aE\xdf\xa3":
        return ".webm"
    if data[4:8] == b"ftyp":
        return ".mp4"
    if data[:4] == b"GIF8":
        return ".gif"
    return None


def _letter_item(label: str) -> Dict:
    slug = letter_slug(label)
    return {
        "letter": label,
        "image": f"{MEDIA_URL}/letters/{slug}.png",
        "gif": f"{MEDIA_URL}/letters/{slug}.gif",
    }


def find_word_media(word: str) -> Optional[Dict]:
    """media/words/<so'z>.(mp4|webm|gif) bo'lsa {"type": "video"|"gif", "url": ...}."""
    slug = word_slug(word)
    candidates = []
    for cand in [slug, word.strip().lower().replace(" ", "_"), word.strip().lower().replace(" ", "")]:
        if cand and cand not in candidates:
            candidates.append(cand)
    if not candidates:
        return None
    for cand in candidates:
        for ext, kind in VIDEO_EXT.items():
            if os.path.isfile(os.path.join(MEDIA_DIR, "words", cand + ext)):
                return {"type": kind, "url": f"{MEDIA_URL}/words/{cand}{ext}"}
    return None


MAX_PHRASE = 4  # "xush kelibsiz", "tez yordam" kabi ko'p so'zli videolar


def lookup_text(text: str) -> List[Dict]:
    """Matnni so'zlarga bo'ladi; eng uzun mos keladigan ibora (4 so'zgacha) uchun video bo'lsa
    o'shani oladi, aks holda so'zma-so'z, video yo'q so'z esa harf-harf."""
    words = split_words(text)
    items: List[Dict] = []
    i = 0
    while i < len(words):
        used = 1
        media = None
        for n in range(min(MAX_PHRASE, len(words) - i), 0, -1):
            media = find_word_media(" ".join(words[i:i + n]))
            if media:
                used = n
                break
        word = " ".join(words[i:i + used])
        item: Dict = {"word": word}
        if media:
            item.update(media)
        else:
            item["type"] = "spelling"
        item["letters"] = [_letter_item(x) for x in letters_of(word)]
        items.append(item)
        i += used
    return items


@router.get("/alphabet")
def alphabet():
    """Barcha harflar: rasm va GIF manzillari."""
    return {"letters": [_letter_item(x) for x in LABELS]}


@router.get("/words")
def words():
    """media/words/ dagi mavjud so'z video/GIFlari."""
    out = []
    folder = os.path.join(MEDIA_DIR, "words")
    if os.path.isdir(folder):
        seen = set()
        for name in sorted(os.listdir(folder)):
            stem, ext = os.path.splitext(name)
            if ext.lower() in VIDEO_EXT and stem not in seen:
                seen.add(stem)
                media = find_word_media(stem)
                if media:
                    out.append({"word": stem, **media})
    return {"words": out}


@router.get("/lookup")
def lookup(text: str = Query(min_length=1, max_length=MAX_TEXT)):
    """Matn (yoki nutqdan olingan gap) -> har so'z uchun ko'rsatiladigan media."""
    items = lookup_text(text)
    return {"text": normalize(text), "items": items, "found": sum(1 for i in items if i["type"] != "spelling")}


@router.get("/spell.gif")
@limiter.limit(LIMIT_HEAVY)
def spell_gif(request: Request, text: str = Query(min_length=1, max_length=MAX_GIF_TEXT)):
    """Matnni harf-harf ko'rsatuvchi bitta GIF (barmoq alifbosi). Keshlanadi."""
    from sign_lang.render import text_gif

    norm = normalize(text)
    key = "spell:" + norm
    data = cache.get(key)
    hit = data is not None
    if data is None:
        data = text_gif(norm)
        if data is None:
            raise HTTPException(status_code=400, detail="Matnda imo harflari yo'q")
        cache.set(key, data, ttl=GIF_TTL)
    return Response(content=data, media_type="image/gif", headers={"X-Cache": "HIT" if hit else "MISS"})


# ---------------------------------------------------------------- so'z videolari (studio)
@router.get("/wordlist")
def wordlist():
    """Tavsiya etilgan so'zlar va har biri uchun video/GIF bormi."""
    out = []
    for item in all_words():
        media = find_word_media(item["word"])
        out.append({**item, "have": media is not None, **(media or {})})
    return {"words": out, "have": sum(1 for x in out if x["have"]), "total": len(out)}


@router.post("/words/{word}")
@limiter.limit(LIMIT_HEAVY)
async def upload_word(request: Request, word: str, file: UploadFile = File(...)):
    """So'z uchun video/GIF yuklash (admin). Eski fayl almashtiriladi."""
    require_admin(request)
    slug = word_slug(word)
    if not slug or len(slug) > 40:
        raise HTTPException(status_code=400, detail="So'z noto'g'ri")
    data = await file.read(MAX_WORD_FILE + 1)
    if len(data) > MAX_WORD_FILE:
        raise HTTPException(status_code=413, detail=f"Fayl juda katta (maks. {MAX_WORD_FILE // 1048576} MB)")
    ext = _sniff_ext(data)
    if ext is None:
        raise HTTPException(status_code=415, detail="Faqat webm, mp4 yoki gif")
    folder = os.path.join(MEDIA_DIR, "words")
    os.makedirs(folder, exist_ok=True)
    for old in VIDEO_EXT:  # shu so'zning boshqa formatdagi eski fayllari
        try:
            os.remove(os.path.join(folder, slug + old))
        except FileNotFoundError:
            pass
    with open(os.path.join(folder, slug + ext), "wb") as f:
        f.write(data)
    log.info("word_uploaded word=%s ext=%s bytes=%d", slug, ext, len(data))
    return {"word": slug, **(find_word_media(slug) or {})}


@router.delete("/words/{word}")
def delete_word(request: Request, word: str):
    require_admin(request)
    slug = word_slug(word)
    removed = 0
    for ext in VIDEO_EXT:
        path = os.path.join(MEDIA_DIR, "words", slug + ext)
        if slug and os.path.isfile(path):
            os.remove(path)
            removed += 1
    if not removed:
        raise HTTPException(status_code=404, detail="Topilmadi")
    return {"detail": "O'chirildi"}


# ---------------------------------------------------------------- o'z namunalarini yig'ish
@router.get("/samples")
def sample_counts():
    """Qo'lda qo'shilgan namunalar soni (harf bo'yicha)."""
    counts = dataset.user_sample_counts()
    return {"counts": counts, "total": sum(counts.values())}


@router.post("/samples")
@limiter.limit(LIMIT_SAMPLES)
async def add_sample(request: Request, label: str = Form(...), file: UploadFile = File(...)):
    """Kamera kadrini harf namunasi sifatida qo'shish (admin). Qo'l topilmasa 422."""
    require_admin(request)
    if label not in LABELS:
        raise HTTPException(status_code=400, detail=f"Harf noto'g'ri: {label}")
    frame = await file.read(MAX_SAMPLE_FRAME + 1)
    if len(frame) > MAX_SAMPLE_FRAME:
        raise HTTPException(status_code=413, detail="Kadr juda katta")
    from router.sign_recognizer import SignUnavailable, extract_landmarks

    try:
        points = extract_landmarks(frame)
    except SignUnavailable as e:
        raise HTTPException(status_code=503, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if points is None:
        raise HTTPException(status_code=422, detail="Qo'l topilmadi")
    dataset.add_user_sample(LABELS.index(label), points)
    return {"label": label, "total": sum(dataset.user_sample_counts().values())}


@router.delete("/samples")
def clear_samples(request: Request):
    """Qo'lda qo'shilgan hamma namunalarni o'chirish (model asl holatiga qaytadi)."""
    require_admin(request)
    dataset.clear_user_samples()
    return {"detail": "Namunalar o'chirildi"}

@router.post("/match-sequence")
async def match_sign_sequence(
    files: list[UploadFile] = File(...),
    min_confidence: float = 0.55,
    top_k: int = 3,
):
    from router.sign_recognizer import recognize_frames_from_db

    raw_frames: list[bytes] = []
    for f in files:
        content = await f.read()
        if content:
            raw_frames.append(content)

    result = recognize_frames_from_db(
        raw_frames=raw_frames,
        min_confidence=min_confidence,
        top_k=top_k,
    )
    if result.get("matched") and result.get("word"):
        word = result["word"]
        result["video_url"] = f"/media/words/{word}.mp4"
    else:
        result["video_url"] = None
    return result
