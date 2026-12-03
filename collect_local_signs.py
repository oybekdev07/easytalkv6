import os
import re
import shutil
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEST_DIR = os.path.join(BASE_DIR, "media", "words")
os.makedirs(DEST_DIR, exist_ok=True)

EXTS = (".mp4", ".webm", ".mov", ".mkv", ".avi", ".gif")

def clean_name(name: str) -> str:
    s = name.strip().lower()
    s = re.sub(r"[^\w\s-]", "", s, flags=re.UNICODE)
    s = re.sub(r"[-\s]+", "_", s).strip("_")
    return s

def existing_names() -> set[str]:
    found = set()
    for f in os.listdir(DEST_DIR):
        stem, ext = os.path.splitext(f)
        if ext.lower() in EXTS:
            found.add(stem.lower())
            found.add(clean_name(stem))
    return found

def main():
    if len(sys.argv) < 2:
        print("Foydalanish: python collect_local_signs.py <manba_papka_yoli>")
        return

    src_root = sys.argv[1]
    if not os.path.exists(src_root):
        print(f"Papka topilmadi: {src_root}")
        return

    have = existing_names()
    copied = 0
    skipped = 0

    for root, _, files in os.walk(src_root):
        if os.path.abspath(root) == os.path.abspath(DEST_DIR):
            continue
        for fname in sorted(files):
            stem, ext = os.path.splitext(fname)
            if ext.lower() not in EXTS:
                continue
            slug = clean_name(stem)
            if not slug or slug in have or stem.lower() in have:
                skipped += 1
                continue

            out_ext = ".mp4" if ext.lower() != ".gif" else ".gif"
            dst_path = os.path.join(DEST_DIR, f"{slug}{out_ext}")
            if os.path.exists(dst_path):
                skipped += 1
                continue

            shutil.copy2(os.path.join(root, fname), dst_path)
            have.add(slug)
            have.add(stem.lower())
            copied += 1
            print(f"[+ ] Qo'shildi: {slug}{out_ext}")

    print(f"\nTayyor! Yangi qo'shilgan: {copied} ta | O'tkazib yuborilgan (bor/dublikat): {skipped} ta")

if __name__ == "__main__":
    main()
