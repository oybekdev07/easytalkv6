import glob
import json
import os
import sys
import cv2
import numpy as np

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MEDIA_DIR = os.path.join(BASE_DIR, "media", "words")
OUT_PATH = os.path.join(BASE_DIR, "pose_db.json")


def extract_motion_feature(video_path: str, max_frames: int = 14):
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return None

    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    step = max(1, total // max_frames) if total > 0 else 1

    prev_gray = None
    seq = []
    idx = 0

    while True:
        ret, frame = cap.read()
        if not ret:
            break
        if idx % step == 0:
            gray = cv2.cvtColor(cv2.resize(frame, (96, 72)), cv2.COLOR_BGR2GRAY)
            gray = cv2.GaussianBlur(gray, (5, 5), 0)

            if prev_gray is not None:
                diff = cv2.absdiff(prev_gray, gray)
                _, thresh = cv2.threshold(diff, 22, 255, cv2.THRESH_BINARY)
                thresh = cv2.dilate(thresh, None, iterations=1)

                h, w = thresh.shape
                gh, gw = h // 3, w // 4
                grid = []
                for r in range(3):
                    for c in range(4):
                        cell = thresh[r * gh:(r + 1) * gh, c * gw:(c + 1) * gw]
                        grid.append(float(np.mean(cell)) / 255.0)

                ys, xs = np.where(thresh > 0)
                if len(xs) > 10:
                    cx = float(np.mean(xs)) / w
                    cy = float(np.mean(ys)) / h
                    bw = float(np.max(xs) - np.min(xs)) / w
                    bh = float(np.max(ys) - np.min(ys)) / h
                    aspect = bw / (bh + 1e-4)
                else:
                    cx, cy, bw, bh, aspect = 0.5, 0.5, 0.0, 0.0, 1.0

                flow = cv2.calcOpticalFlowFarneback(
                    prev_gray, gray, None, 0.5, 2, 11, 2, 5, 1.1, 0
                )
                fx = float(np.mean(flow[..., 0])) / 10.0
                fy = float(np.mean(flow[..., 1])) / 10.0

                vec = np.array(
                    grid + [cx * 2.0, cy * 2.0, bw * 2.0, bh * 2.0, min(aspect, 3.0), fx, fy],
                    dtype=np.float32,
                )
                norm = np.linalg.norm(vec)
                if norm > 1e-6 and float(np.sum(grid)) >= 0.04:
                    vec = vec / norm
                    seq.append(vec.tolist())

            prev_gray = gray

        idx += 1
        if len(seq) >= max_frames:
            break

    cap.release()
    return seq if len(seq) > 0 else None


def load_existing_db(path: str):
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as fp:
            data = json.load(fp)
            if isinstance(data, list):
                return data
    except Exception:
        pass
    return []


def main():
    full_rebuild = "--full" in sys.argv

    if not os.path.exists(MEDIA_DIR):
        print(f"Papka topilmadi: {MEDIA_DIR}")
        return

    files = sorted(glob.glob(os.path.join(MEDIA_DIR, "*.*")))
    video_files = [
        f for f in files if f.lower().endswith((".mp4", ".avi", ".mov", ".webm"))
    ]

    existing_list = [] if full_rebuild else load_existing_db(OUT_PATH)
    existing_by_file = {
        item.get("file"): item for item in existing_list if isinstance(item, dict) and item.get("file")
    }

    current_filenames = {os.path.basename(f) for f in video_files}
    db = []
    added = 0
    reused = 0

    for f in video_files:
        fname = os.path.basename(f)
        word_name = os.path.splitext(fname)[0]

        if not full_rebuild and fname in existing_by_file:
            db.append(existing_by_file[fname])
            reused += 1
            continue

        seq = extract_motion_feature(f)
        if seq:
            db.append({"word": word_name, "file": fname, "seq": seq})
            added += 1

    # O'chirilgan fayllar avtomatik bazadan chiqarib tashlandi (chunki faqat current_filenames qoldi)
    removed = max(0, len(existing_by_file) - reused)

    with open(OUT_PATH, "w", encoding="utf-8") as fp:
        json.dump(db, fp, ensure_ascii=False)

    print(
        f"Tayyor! Bazada jami: {len(db)} ta so'z | "
        f"Yangi hisoblangan: {added} ta | Eski saqlangan: {reused} ta | "
        f"O'chirilgani olib tashlandi: {removed} ta."
    )


if __name__ == "__main__":
    main()
