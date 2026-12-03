"""Har bir harf uchun PNG va GIF ni media/letters/ ga yozadi (landmark ma'lumotidan).

    python tools/build_sign_media.py

Haqiqiy foto/video qo'ymoqchi bo'lsangiz, shu fayl nomlari bilan (A.gif, G_.gif ...)
media/letters/ ga tashlang yoki so'z uchun media/words/ ga qarang (media/README.md).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sign_lang.render import letter_gif, letter_png  # noqa: E402
from sign_lang.text import LABELS, letter_slug  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "media", "letters")

if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for label in LABELS:
        slug = letter_slug(label)
        with open(os.path.join(OUT, f"{slug}.png"), "wb") as f:
            f.write(letter_png(label))
        with open(os.path.join(OUT, f"{slug}.gif"), "wb") as f:
            f.write(letter_gif(label))
    print(f"{len(LABELS)} harf yozildi: {OUT}")
