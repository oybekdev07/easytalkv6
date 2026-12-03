"""media/words/*.mp4 videolardan qo'l harakatlarini o'qib, model tayyorlash."""
import argparse
import math
import re
import sys
import urllib.request
from pathlib import Path
from typing import List, Optional, Tuple

import cv2
import joblib
import numpy as np
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

DEFAULT_VIDEO_DIR = PROJECT_ROOT / "media" / "words"
DEFAULT_MODEL_OUT = PROJECT_ROOT / "model" / "video_sign_model.joblib"
HAND_MODEL_PATH = PROJECT_ROOT / "model" / "hand_landmarker.task"
HAND_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/1/hand_landmarker.task"
)

SEQ_LEN = 16


def _ensure_hand_model() -> str:
    if HAND_MODEL_PATH.exists() and HAND_MODEL_PATH.stat().st_size > 100_000:
        return str(HAND_MODEL_PATH)
    HAND_MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    urllib.request.urlretrieve(HAND_MODEL_URL, str(HAND_MODEL_PATH))
    return str(HAND_MODEL_PATH)


def _label_from_filename(path: Path) -> str:
    stem = path.stem.lower()
    stem = re.sub(r"[_\-]+", " ", stem)
    stem = re.sub(r"\s*\d+$", "", stem).strip()
    return stem


def _normalize_frame(pts: List[Tuple[float, float]]) -> np.ndarray:
    arr = np.array(pts, dtype=np.float32)
    wrist = arr[0]
    rel = arr - wrist
    scale = float(np.linalg.norm(rel[9]))
    if scale < 1e-4:
        scale = float(np.max(np.linalg.norm(rel, axis=1)))
    if scale < 1e-4:
        scale = 1.0
    norm = rel / scale
    return norm.flatten()


def _resample_sequence(frames: List[np.ndarray], target_len: int = SEQ_LEN) -> np.ndarray:
    arr = np.array(frames, dtype=np.float32)
    n = len(arr)
    if n == 1:
        return np.repeat(arr, target_len, axis=0).flatten()
    idx = np.linspace(0, n - 1, target_len)
    out = []
    for t in idx:
        i0 = int(math.floor(t))
        i1 = min(int(math.ceil(t)), n - 1)
        alpha = t - i0
        vec = (1.0 - alpha) * arr[i0] + alpha * arr[i1]
        out.append(vec)
    return np.array(out, dtype=np.float32).flatten()


def _extract_video_features(
    video_path: Path, landmarker, mp_module, ts_ms: int
) -> Tuple[Optional[np.ndarray], int]:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return None, ts_ms

    collected: List[np.ndarray] = []
    frame_idx = 0

    while True:
        ok, bgr = cap.read()
        if not ok:
            break
        frame_idx += 1
        if frame_idx % 2 != 0:
            continue

        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        mp_img = mp_module.Image(image_format=mp_module.ImageFormat.SRGB, data=rgb)
        ts_ms += 66
        res = landmarker.detect_for_video(mp_img, ts_ms)
        if res and res.hand_landmarks:
            pts = [(p.x, p.y) for p in res.hand_landmarks[0]]
            collected.append(_normalize_frame(pts))

    cap.release()

    if len(collected) < 3:
        return None, ts_ms
    return _resample_sequence(collected, SEQ_LEN), ts_ms


def main() -> None:
    parser = argparse.ArgumentParser(description="Videolardan qo'l imo-ishora modelini o'qitish")
    parser.add_argument("--videos", type=Path, default=DEFAULT_VIDEO_DIR, help=".mp4 papkasi")
    parser.add_argument("--out", type=Path, default=DEFAULT_MODEL_OUT, help="Saqlanadigan model fayli")
    parser.add_argument("--limit", type=int, default=0, help="Sinov uchun maksimal video soni (0 = hammasi)")
    args = parser.parse_args()

    try:
        import mediapipe as mp
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision as mp_vision
    except ImportError:
        print("XATO: mediapipe o'rnatilmagan.")
        sys.exit(1)

    if not args.videos.exists():
        print(f"XATO: Papka topilmadi: {args.videos}")
        sys.exit(1)

    mp4_files = sorted(args.videos.glob("*.mp4"))
    if args.limit > 0:
        mp4_files = mp4_files[: args.limit]

    if not mp4_files:
        print(f"XATO: {args.videos} ichida .mp4 fayl topilmadi.")
        sys.exit(1)

    model_path = _ensure_hand_model()
    options = mp_vision.HandLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=model_path),
        running_mode=mp_vision.RunningMode.VIDEO,
        num_hands=1,
        min_hand_detection_confidence=0.35,
        min_hand_presence_confidence=0.35,
        min_tracking_confidence=0.35,
    )

    X: List[np.ndarray] = []
    y: List[str] = []
    skipped = 0
    global_ts_ms = 0

    with mp_vision.HandLandmarker.create_from_options(options) as landmarker:
        for i, path in enumerate(mp4_files, start=1):
            label = _label_from_filename(path)
            if not label:
                skipped += 1
                continue
            feat, global_ts_ms = _extract_video_features(path, landmarker, mp, global_ts_ms)
            if feat is None:
                skipped += 1
                continue
            X.append(feat)
            y.append(label)
            if i % 25 == 0 or i == len(mp4_files):
                print(f"[{i}/{len(mp4_files)}] O'qildi: {len(X)} ta, o'tkazib yuborildi: {skipped} ta")

    if len(X) < 2:
        print("O'qitish uchun yetarli namuna topilmadi (kamida 2 ta video kerak).")
        sys.exit(1)

    clf = make_pipeline(
        StandardScaler(),
        MLPClassifier(hidden_layer_sizes=(256, 128), max_iter=400, random_state=42),
    )
    clf.fit(np.array(X, dtype=np.float32), y)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": clf, "seq_len": SEQ_LEN, "labels": sorted(set(y))}, args.out)
    print(f"TAYYOR! Model saqlandi: {args.out} (jami {len(X)} ta video, {len(set(y))} ta so'z)")


if __name__ == "__main__":
    main()
