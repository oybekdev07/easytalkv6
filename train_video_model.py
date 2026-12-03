import csv
import math
import re
import urllib.request
from pathlib import Path

import cv2
import joblib
import mediapipe as mp
import numpy as np
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision as mp_vision
from sklearn.ensemble import RandomForestClassifier

PROJECT_ROOT = Path(__file__).resolve().parent
WORDS_DIR = PROJECT_ROOT / "media" / "words"
MODEL_DIR = PROJECT_ROOT / "model"
HAND_MODEL_PATH = MODEL_DIR / "hand_landmarker.task"
OUT_MODEL_PATH = MODEL_DIR / "video_sign_model.joblib"

HAND_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/1/hand_landmarker.task"
)

CANDIDATE_CSVS = [
    PROJECT_ROOT / "metadata.csv",
    PROJECT_ROOT / "data" / "metadata.csv",
    Path(r"C:\Users\Leo\Downloads\salom\easytalk_dataset\metadata.csv"),
]

SEQ_LEN = 16
MAX_VIDEO_FRAMES_SAMPLED = 24


def ensure_hand_model() -> str:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    if HAND_MODEL_PATH.exists() and HAND_MODEL_PATH.stat().st_size > 100_000:
        return str(HAND_MODEL_PATH)
    print("hand_landmarker.task yuklab olinmoqda...")
    urllib.request.urlretrieve(HAND_MODEL_URL, str(HAND_MODEL_PATH))
    return str(HAND_MODEL_PATH)


def load_label_map() -> dict[str, str]:
    mapping: dict[str, str] = {}
    for csv_path in CANDIDATE_CSVS:
        if not csv_path.exists():
            continue
        with open(csv_path, encoding="utf-8", errors="ignore") as f:
            reader = csv.DictReader(f)
            for row in reader:
                fname = (
                    row.get("filename")
                    or row.get("file")
                    or row.get("video")
                    or row.get("path")
                    or ""
                ).strip()
                label = (
                    row.get("word")
                    or row.get("label")
                    or row.get("gloss")
                    or row.get("text")
                    or ""
                ).strip()
                if fname and label:
                    mapping[Path(fname).name] = label
        if mapping:
            print(f"Metadata o'qildi: {csv_path} ({len(mapping)} ta yozuv)")
            break
    return mapping


def infer_label_from_filename(stem: str) -> str:
    cleaned = re.sub(r"[_\-\s]*\d+$", "", stem).strip()
    return cleaned if cleaned else stem


def normalize_landmarks(pts: list[tuple[float, float]]) -> np.ndarray:
    arr = np.array(pts, dtype=np.float32)
    wrist = arr[0]
    rel = arr - wrist
    scale = float(np.linalg.norm(rel[9]))
    if scale < 1e-4:
        scale = float(np.max(np.linalg.norm(rel, axis=1)))
    if scale < 1e-4:
        scale = 1.0
    return (rel / scale).flatten()


def resample_sequence(frames: list[np.ndarray], target_len: int = SEQ_LEN) -> np.ndarray:
    arr = np.array(frames, dtype=np.float32)
    n = len(arr)
    if n == 0:
        return np.zeros(target_len * 42, dtype=np.float32)
    if n == 1:
        return np.repeat(arr, target_len, axis=0).flatten()
    idx = np.linspace(0, n - 1, target_len)
    out = []
    for t in idx:
        i0 = int(math.floor(t))
        i1 = min(int(math.ceil(t)), n - 1)
        alpha = t - i0
        out.append((1.0 - alpha) * arr[i0] + alpha * arr[i1])
    return np.array(out, dtype=np.float32).flatten()


def extract_video_sequence(video_path: Path, landmarker) -> np.ndarray | None:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return None

    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if total_frames <= 0:
        frames_bgr = []
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            frames_bgr.append(frame)
        total_frames = len(frames_bgr)
        if total_frames == 0:
            cap.release()
            return None
        indices = np.unique(np.linspace(0, total_frames - 1, min(total_frames, MAX_VIDEO_FRAMES_SAMPLED)).astype(int))
        sampled = [frames_bgr[i] for i in indices]
    else:
        indices = np.unique(np.linspace(0, total_frames - 1, min(total_frames, MAX_VIDEO_FRAMES_SAMPLED)).astype(int))
        sampled = []
        idx_set = set(int(x) for x in indices)
        cur = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if cur in idx_set:
                sampled.append(frame)
            cur += 1

    cap.release()

    seq: list[np.ndarray] = []
    for bgr in sampled:
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        res = landmarker.detect(mp_image)
        if res and res.hand_landmarks:
            pts = [(p.x, p.y) for p in res.hand_landmarks[0]]
            seq.append(normalize_landmarks(pts))

    if len(seq) < 2:
        return None
    return resample_sequence(seq, SEQ_LEN)


def main():
    if not WORDS_DIR.exists():
        print(f"Papka topilmadi: {WORDS_DIR}")
        return

    videos = sorted(WORDS_DIR.glob("*.mp4"))
    if not videos:
        print(f"'{WORDS_DIR}' ichida .mp4 fayllar topilmadi.")
        return

    label_map = load_label_map()
    model_path = ensure_hand_model()

    options = mp_vision.HandLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=model_path),
        running_mode=mp_vision.RunningMode.IMAGE,
        num_hands=2,
        min_hand_detection_confidence=0.3,
        min_hand_presence_confidence=0.3,
        min_tracking_confidence=0.3,
    )

    X_list: list[np.ndarray] = []
    y_list: list[str] = []

    print(f"Jami {len(videos)} ta video tekshirilmoqda...")
    with mp_vision.HandLandmarker.create_from_options(options) as landmarker:
        for i, vid in enumerate(videos, start=1):
            label = label_map.get(vid.name) or infer_label_from_filename(vid.stem)
            vec = extract_video_sequence(vid, landmarker)
            if vec is not None:
                X_list.append(vec)
                y_list.append(label)
            if i % 100 == 0 or i == len(videos):
                print(f"Ishlandi: {i}/{len(videos)} | Qo'l topilgan videolar: {len(X_list)}")

    if len(X_list) < 2:
        print("O'qitish uchun yetarli qo'l kadrli videolar topilmadi.")
        return

    X = np.vstack(X_list)
    y = np.array(y_list)

    clf = RandomForestClassifier(
        n_estimators=150,
        random_state=42,
        n_jobs=-1,
    )
    clf.fit(X, y)

    bundle = {
        "model": clf,
        "seq_len": SEQ_LEN,
    }
    joblib.dump(bundle, OUT_MODEL_PATH)
    print(f"Tayyor! Model saqlandi: {OUT_MODEL_PATH}")
    print(f"Namunalarning soni: {len(y)}, unikal so'zlar/sinflar: {len(set(y))}")


if __name__ == "__main__":
    main()
