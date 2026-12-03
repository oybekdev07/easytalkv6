import json
import os
import re
import subprocess
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(BASE_DIR, "media", "words")
TMP_DIR = os.path.join(BASE_DIR, "_yt_tmp")
os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(TMP_DIR, exist_ok=True)

def slugify_word(text: str) -> str:
    text = text.strip().lower()
    text = re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE)
    text = re.sub(r"[-\s]+", "_", text).strip("_")
    return text

def existing_words() -> set[str]:
    words = set()
    for fname in os.listdir(OUT_DIR):
        stem, ext = os.path.splitext(fname)
        if ext.lower() in (".mp4", ".webm", ".mov", ".mkv", ".gif"):
            words.add(stem.lower())
            words.add(slugify_word(stem))
    return words

def download_youtube(url: str) -> str:
    out_tmpl = os.path.join(TMP_DIR, "source_video.%(ext)s")
    cmd = [
        sys.executable, "-m", "yt_dlp",
        "-f", "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b",
        "--merge-output-format", "mp4",
        "-o", out_tmpl,
        url,
    ]
    print("YouTube video yuklanmoqda...")
    subprocess.run(cmd, check=True)
    for f in os.listdir(TMP_DIR):
        if f.startswith("source_video.") and not f.endswith(".part"):
            return os.path.join(TMP_DIR, f)
    raise FileNotFoundError("Yuklangan YouTube video fayli topilmadi.")

def cut_clip(src_video: str, start_time: str, end_time: str, out_path: str) -> bool:
    cmd = [
        "ffmpeg", "-y",
        "-ss", str(start_time),
        "-to", str(end_time),
        "-i", src_video,
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "23",
        "-an",
        out_path,
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    return res.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 2000

def main():
    if len(sys.argv) < 2:
        print("Foydalanish: python clip_yt_signs.py <youtube_url> [clips.json]")
        return

    yt_url = sys.argv[1]
    clips_file = sys.argv[2] if len(sys.argv) > 2 else os.path.join(BASE_DIR, "clips_plan.json")

    if not os.path.exists(clips_file):
        sample = [
            {"word": "salom", "start": "00:00:12", "end": "00:00:15"},
            {"word": "rahmat", "start": "00:00:20", "end": "00:00:23"},
            {"word": "yordam", "start": "00:00:31", "end": "00:00:34"}
        ]
        with open(clips_file, "w", encoding="utf-8") as fp:
            json.dump(sample, fp, ensure_ascii=False, indent=2)
        print(f"Namuna {clips_file} yaratildi. Kerakli so'zlar va vaqtlarni yozib, qaytadan ishga tushiring.")
        return

    with open(clips_file, "r", encoding="utf-8") as fp:
        items = json.load(fp)

    have = existing_words()
    missing_items = []
    for item in items:
        w_slug = slugify_word(item.get("word", ""))
        if not w_slug:
            continue
        if w_slug in have:
            print(f"[SKIP] '{w_slug}' allaqachon bazada bor.")
            continue
        missing_items.append((w_slug, item["start"], item["end"]))

    if not missing_items:
        print("Barcha ko'rsatilgan so'zlar allaqachon mavjud. Yangi kesish shart emas!")
        return

    src_video = download_youtube(yt_url)
    added = 0
    for word, start_t, end_t in missing_items:
        out_file = os.path.join(OUT_DIR, f"{word}.mp4")
        print(f"[CUT] {word} ({start_t} -> {end_t})...")
        if cut_clip(src_video, start_t, end_t, out_file):
            print(f"  [OK] Saqlandi: {out_file}")
            added += 1
        else:
            print(f"  [ERR] Kesishda xato: {word}")

    print(f"\nTayyor! Yangi qo'shilgan videolar: {added} ta.")

if __name__ == "__main__":
    main()
