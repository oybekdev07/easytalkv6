import os
import re
import subprocess
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(BASE_DIR, "media", "words")
os.makedirs(OUT_DIR, exist_ok=True)

VIDEO_EXTS = (".mp4", ".webm", ".mov", ".mkv", ".gif")

def slugify(text: str) -> str:
    s = text.strip().lower()
    s = re.sub(r"[^\w\s-]", "", s, flags=re.UNICODE)
    s = re.sub(r"[-\s]+", "_", s).strip("_")
    return s

def existing_words() -> set[str]:
    have = set()
    for fname in os.listdir(OUT_DIR):
        stem, ext = os.path.splitext(fname)
        if ext.lower() in VIDEO_EXTS:
            have.add(stem.lower())
            have.add(slugify(stem))
    return have

def download_for_word(raw_word: str) -> bool:
    slug = slugify(raw_word)
    if not slug:
        return False

    clean_query_word = re.sub(r"[_\-]+", " ", raw_word.strip())
    out_path = os.path.join(OUT_DIR, f"{slug}.mp4")
    query = f"ytsearch1:{clean_query_word} imo ishora"

    cmd = [
        sys.executable, "-m", "yt_dlp",
        "--no-playlist",
        "--no-warnings",
        "--socket-timeout", "15",
        "--retries", "2",
        "--match-filter", "duration <= 60",
        "-f", "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b",
        "--merge-output-format", "mp4",
        "-o", out_path,
        query,
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if res.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 10000:
        return True
    if os.path.exists(out_path):
        os.remove(out_path)
    return False

def load_words_from_file(path: str) -> list[str]:
    with open(path, "r", encoding="utf-8") as f:
        words = []
        for line in f:
            w = line.strip()
            if w and not w.startswith("#"):
                words.append(w)
        return words

def main():
    if len(sys.argv) < 2:
        print("Foydalanish:")
        print("  python yt_search_missing.py soz1 soz2 soz3 ...")
        print("  python yt_search_missing.py --file words_to_fetch.txt")
        return

    if sys.argv[1] == "--file" and len(sys.argv) >= 3:
        candidates = load_words_from_file(sys.argv[2])
    else:
        candidates = sys.argv[1:]

    have = existing_words()
    added = 0
    skipped = 0
    failed = 0

    for raw_word in candidates:
        slug = slugify(raw_word)
        if not slug:
            continue
        if slug in have or raw_word.strip().lower() in have:
            print(f"[SKIP] '{slug}' allaqachon bor.")
            skipped += 1
            continue

        print(f"[DL] '{raw_word}' qidirilmoqda...")
        if download_for_word(raw_word):
            print(f"  [OK] Saqlandi: media\\words\\{slug}.mp4")
            have.add(slug)
            added += 1
        else:
            print(f"  [MISS] Topilmadi: '{raw_word}'")
            failed += 1

    print(f"\nNatija -> Yangi: {added} ta | Bor edi: {skipped} ta | Topilmadi: {failed} ta")

if __name__ == "__main__":
    main()
