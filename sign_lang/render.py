"""Landmarklardan qo'l-skelet rasmi va GIF yaratish (faqat Pillow kerak)."""
import io
from typing import List, Optional, Sequence

from PIL import Image, ImageDraw, ImageFont

from sign_lang import dataset
from sign_lang.text import LABELS, letters_of

# Mediapipe Hands bog'lanishlari
CHAINS = [  # har barmoq: bilakdan uchigacha
    [0, 1, 2, 3, 4],
    [0, 5, 6, 7, 8],
    [0, 9, 10, 11, 12],
    [0, 13, 14, 15, 16],
    [0, 17, 18, 19, 20],
]
PALM = [(5, 9), (9, 13), (13, 17)]
COLORS = ["#ef4444", "#f59e0b", "#10b981", "#3b82f6", "#a855f7"]
BG = "#f8fafc"
SIZE = 320
PAD = 46


def _font(size: int):
    for name in ("DejaVuSans-Bold.ttf", "arialbd.ttf", "Arial Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _xy(p) -> tuple:
    return PAD + p[0] * (SIZE - 2 * PAD), PAD + 10 + p[1] * (SIZE - 2 * PAD - 10)


def draw_hand(label: str, progress: float = 1.0, caption: Optional[str] = None,
              dots: Optional[tuple] = None) -> Image.Image:
    """Bitta harf rasmi. progress 0..1: barmoqlar bilakdan o'sib chiqadi (animatsiya uchun).
    dots=(i, n): so'z GIFida qaysi harfda ekanligini ko'rsatuvchi nuqtalar."""
    pts = dataset.prototype(LABELS.index(label))
    img = Image.new("RGB", (SIZE, SIZE), BG)
    d = ImageDraw.Draw(img)
    wrist = pts[0]
    for a, b in PALM:
        d.line([_xy(pts[a]), _xy(pts[b])], fill="#94a3b8", width=5)
    for color, chain in zip(COLORS, CHAINS):
        cur = [wrist + (pts[i] - wrist) * progress for i in chain]
        d.line([_xy(p) for p in cur], fill=color, width=7, joint="curve")
        for p in cur[1:]:
            x, y = _xy(p)
            d.ellipse([x - 6, y - 6, x + 6, y + 6], fill="white", outline=color, width=3)
    x, y = _xy(wrist)
    d.ellipse([x - 9, y - 9, x + 9, y + 9], fill="#1e293b")
    d.text((SIZE // 2, 22), caption or label, fill="#0f172a", font=_font(34), anchor="mm")
    if dots:
        i, n = dots
        n = min(n, 24)
        step = 14
        x0 = SIZE / 2 - (n - 1) * step / 2
        for k in range(n):
            cx = x0 + k * step
            col = "#2563eb" if k == i else "#cbd5e1"
            d.ellipse([cx - 4, SIZE - 14, cx + 4, SIZE - 6], fill=col)
    return img


def _gif(frames: List[Image.Image], durations: List[int]) -> bytes:
    buf = io.BytesIO()
    frames[0].save(
        buf, format="GIF", save_all=True, append_images=frames[1:],
        duration=durations, loop=0, optimize=True, disposal=2,
    )
    return buf.getvalue()


def letter_gif(label: str, steps: int = 6) -> bytes:
    frames = [draw_hand(label, (k + 1) / steps) for k in range(steps)]
    durations = [70] * (steps - 1) + [900]
    return _gif(frames, durations)


def letter_png(label: str) -> bytes:
    buf = io.BytesIO()
    draw_hand(label).save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def text_gif(text: str, max_letters: int = 40, hold_ms: int = 800) -> Optional[bytes]:
    """Matnni harf-harf ko'rsatuvchi GIF (daktil/barmoq alifbosi). Harf topilmasa None."""
    letters: List[str] = []
    for word in text.split():
        ls = letters_of(word)
        if ls:
            letters += ls + [" "]
    if letters and letters[-1] == " ":
        letters.pop()
    letters = letters[:max_letters]
    if not any(x != " " for x in letters):
        return None
    real = [x for x in letters if x != " "]
    frames: List[Image.Image] = []
    durations: List[int] = []
    idx = -1
    for item in letters:
        if item == " ":
            frames.append(Image.new("RGB", (SIZE, SIZE), BG))
            durations.append(350)
            continue
        idx += 1
        for k in range(3):
            frames.append(draw_hand(item, (k + 1) / 3, dots=(idx, len(real))))
            durations.append(60)
        frames.append(draw_hand(item, 1.0, dots=(idx, len(real))))
        durations.append(hold_ms)
    return _gif(frames, durations)
