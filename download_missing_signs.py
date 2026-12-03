import os
import re
import time
from urllib.parse import urljoin, urlparse
import requests
from bs4 import BeautifulSoup

BASE_URL = "https://imo-ishora.uz/"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(BASE_DIR, "media", "words")
os.makedirs(OUT_DIR, exist_ok=True)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

VIDEO_EXTS = (".mp4", ".webm", ".mov", ".m4v")

def slugify_name(text: str) -> str:
    text = text.strip().lower()
    text = re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE)
    text = re.sub(r"[-\s]+", "_", text).strip("_")
    return text or "sign_video"

def existing_keys() -> set[str]:
    keys = set()
    for fname in os.listdir(OUT_DIR):
        stem, ext = os.path.splitext(fname)
        if ext.lower() in VIDEO_EXTS or fname.lower().endswith(".gif"):
            keys.add(stem.lower())
            keys.add(slugify_name(stem))
    return keys

def fetch_soup(url: str, session: requests.Session):
    try:
        resp = session.get(url, headers=HEADERS, timeout=20)
        resp.raise_for_status()
        return BeautifulSoup(resp.text, "html.parser"), resp.text
    except Exception as e:
        print(f"[WARN] Sahifa ochilmadi ({url}): {e}")
        return None, ""

def collect_video_candidates(start_url: str, max_pages: int = 80):
    session = requests.Session()
    visited = set()
    queue = [start_url]
    found = {}  # video_url -> suggested_word

    while queue and len(visited) < max_pages:
        url = queue.pop(0)
        if url in visited:
            continue
        visited.add(url)

        soup, raw_html = fetch_soup(url, session)
        if soup is None:
            continue

        # 1) <video> va <source> teglari
        for vid in soup.find_all(["video", "source"]):
            src = vid.get("src") or vid.get("data-src")
            if src:
                full = urljoin(url, src)
                if any(ext in full.lower().split("?")[0] for ext in VIDEO_EXTS):
                    title_guess = (
                        vid.get("title")
                        or vid.get("alt")
                        or soup.title.string if soup.title and soup.title.string else ""
                    )
                    if not title_guess:
                        title_guess = os.path.splitext(os.path.basename(urlparse(full).path))[0]
                    found[full] = slugify_name(str(title_guess))

        # 2) Matn/skript ichidagi to'g'ridan-to'g'ri video havolalar
        for m in re.findall(r"""https?://[^\s"'<>]+\.(?:mp4|webm|mov)(?:\?[^\s"'<>]*)?""", raw_html, flags=re.I):
            if m not in found:
                guess = os.path.splitext(os.path.basename(urlparse(m).path))[0]
                found[m] = slugify_name(guess)

        # 3) Sayt ichidagi boshqa sahifalarga o'tish
        base_host = urlparse(start_url).netloc
        for a in soup.find_all("a", href=True):
            nxt = urljoin(url, a["href"]).split("#")[0]
            parsed = urlparse(nxt)
            if parsed.netloc == base_host and nxt not in visited and nxt not in queue:
                if not any(nxt.lower().endswith(ext) for ext in VIDEO_EXTS + (".jpg", ".jpeg", ".png", ".gif", ".css", ".js", ".pdf")):
                    queue.append(nxt)

    return session, found

def download_file(session: requests.Session, url: str, out_path: str) -> bool:
    try:
        with session.get(url, headers=HEADERS, stream=True, timeout=30) as r:
            r.raise_for_status()
            ctype = r.headers.get("Content-Type", "").lower()
            if "text/html" in ctype:
                return False
            tmp_path = out_path + ".part"
            total_bytes = 0
            with open(tmp_path, "wb") as f:
                for chunk in r.iter_content(chunk_size=65536):
                    if chunk:
                        f.write(chunk)
                        total_bytes += len(chunk)
            if total_bytes < 5000:
                os.remove(tmp_path)
                return False
            os.replace(tmp_path, out_path)
            return True
    except Exception as e:
        part = out_path + ".part"
        if os.path.exists(part):
            os.remove(part)
        print(f"[ERR] Yuklab bo'lmadi ({url}): {e}")
        return False

def main():
    have = existing_keys()
    print(f"Sizda hozir mavjud so'z/fayllar soni: {len(have)}")
    print(f"{BASE_URL} dan videolar qidirilmoqda...")

    session, candidates = collect_video_candidates(BASE_URL)
    print(f"Saytdan topilgan video manzillar: {len(candidates)}")

    downloaded = 0
    skipped = 0

    for idx, (vurl, word_slug) in enumerate(candidates.items(), 1):
        ext = os.path.splitext(urlparse(vurl).path)[1].lower()
        if ext not in VIDEO_EXTS:
            ext = ".mp4"

        raw_stem = os.path.splitext(os.path.basename(urlparse(vurl).path))[0].lower()
        clean_stem = slugify_name(raw_stem)

        if word_slug in have or clean_stem in have or raw_stem in have:
            skipped += 1
            continue

        filename = f"{word_slug}{ext}"
        out_path = os.path.join(OUT_DIR, filename)
        if os.path.exists(out_path):
            skipped += 1
            continue

        print(f"[{idx}/{len(candidates)}] Yuklanmoqda: {filename} <- {vurl}")
        if download_file(session, vurl, out_path):
            downloaded += 1
            have.add(word_slug)
            have.add(clean_stem)
            time.sleep(0.25)
        else:
            print(f"  -> O'tkazib yuborildi (video emas yoki ruxsat yo'q)")

    print(f"\nTugadi! Yangi yuklangan: {downloaded} ta | Mavjud/o'tkazib yuborilgan: {skipped} ta")
    print(f"Papka: {OUT_DIR}")

if __name__ == "__main__":
    main()
