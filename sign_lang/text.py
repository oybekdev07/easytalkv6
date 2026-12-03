"""Matnni imo harflariga ajratish.

Ma'lumotdagi 28 sinf: A-Z (26 ta lotin harfi) + G' + O'.
"""
import re
import unicodedata
from typing import List

LABELS = [chr(c) for c in range(ord("A"), ord("Z") + 1)] + ["G'", "O'"]

# O'zbek lotin yozuvida uchraydigan barcha apostrof ko'rinishlari
_APOS = "'`‘’ʻʼ´′"
_APOS_RE = re.compile(f"[{re.escape(_APOS)}]")


def normalize(text: str) -> str:
    """Kichik harf, bir xil apostrof (') va ortiqcha bo'shliqsiz matn."""
    text = unicodedata.normalize("NFC", text or "").lower()
    text = _APOS_RE.sub("'", text)
    return re.sub(r"\s+", " ", text).strip()


def split_words(text: str) -> List[str]:
    """Matnni so'zlarga bo'ladi (faqat harf, raqam va apostrof qoladi)."""
    words = []
    for raw in normalize(text).split(" "):
        w = re.sub(r"[^a-z0-9']", "", raw).strip("'")
        if w:
            words.append(w)
    return words


def letters_of(word: str) -> List[str]:
    """So'zni imo harflariga ajratadi: "o'zbek" -> ["O'", "Z", "B", "E", "K"].

    g' va o' bitta harf. Apostrof boshqa harfdan keyin kelsa (masalan, "yo'q" dagi
    o') o' harfi hisoblanadi; sh, ch, ng alohida harflar sifatida (S+H ...) yoziladi.
    """
    word = normalize(word)
    out: List[str] = []
    i = 0
    while i < len(word):
        ch = word[i]
        if ch in "go" and i + 1 < len(word) and word[i + 1] == "'":
            out.append(ch.upper() + "'")
            i += 2
            continue
        if "a" <= ch <= "z":
            out.append(ch.upper())
        i += 1  # raqam, belgi va yolg'iz apostrof o'tkazib yuboriladi
    return out


def word_slug(word: str) -> str:
    """Fayl nomi uchun: "yo'q" -> "yoq", "to'rt" -> "tort". Faqat a-z0-9."""
    return re.sub(r"[^a-z0-9]", "", normalize(word))


def letter_slug(letter: str) -> str:
    """"G'" -> "G_", "A" -> "A" (fayl nomi uchun)."""
    return letter.replace("'", "_")
