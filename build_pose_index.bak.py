import os
import json
import glob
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
                        cell = thresh[r*gh:(r+1)*gh, c*gw:(c+1)*gw]
                        grid.append(float(np.mean(cell)) / 255.0)

                # Harakat markazi va proporsiyasi
                ys, xs = np.where(thresh > 0)
                if len(xs) > 10:
                    cx = float(np.mean(xs)) / w
                    cy = float(np.mean(ys)) / h
                    bw = float(np.max(xs) - np.min(xs)) / w
                    bh = float(np.max(ys) - np.min(ys)) / h
                    aspect = bw / (bh + 1e-4)
                else:
                    cx, cy, bw, bh, aspect = 0.5, 0.5, 0.0, 0.0, 1.0

                # Optik oqim (yo'nalish: chap/o'ng, yuqori/past)
                flow = cv2.calcOpticalFlowFarneback(
                    prev_gray, gray, None, 0.5, 2, 11, 2, 5, 1.1, 0
                )
                fx = float(np.mean(flow[..., 0])) / 10.0
                fy = float(np.mean(flow[..., 1])) / 10.0

                vec = np.array(
                    grid + [cx * 2.0, cy * 2.0, bw * 2.0, bh * 2.0, min(aspect, 3.0), fx, fy],
                    dtype=np.float32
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

def main():
    if not os.path.exists(MEDIA_DIR):
        print(f"Papka topilmadi: {MEDIA_DIR}")
        return

    files = sorted(glob.glob(os.path.join(MEDIA_DIR, "*.*")))
    video_files = [f for f in files if f.lower().endswith((".mp4", ".avi", ".mov", ".webm"))]
    print(f"Jami videolar: {len(video_files)}. Baza yaratilmoqda...")

    db = []
    for i, f in enumerate(video_files, 1):
        word_name = os.path.splitext(os.path.basename(f))[0]
        seq = extract_motion_feature(f)
        if seq:
            db.append({"word": word_name, "file": os.path.basename(f), "seq": seq})
        if i % 100 == 0 or i == len(video_files):
            print(f"[{i}/{len(video_files)}] ishlandi...")

    with open(OUT_PATH, "w", encoding="utf-8") as fp:
        json.dump(db, fp, ensure_ascii=False)

    print(f"Tayyor! {len(db)} ta so'z {OUT_PATH} ga saqlandi.")

if __name__ == "__main__":
    main()
