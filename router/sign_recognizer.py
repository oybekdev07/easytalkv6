"""Qo'l holati va harakat epizodlarini aniqlash: MediaPipe Tasks HandLandmarker + Video Model."""
import math
import threading
import urllib.request
from collections import Counter, deque
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

import cv2
import joblib
import numpy as np

from logger import get_logger

log = get_logger("sign")

LETTER_MIN_CONFIDENCE = 0.50
VIDEO_MODEL_MIN_PROB = 0.015
VIDEO_MODEL_MARGIN = 1.0
SEQ_LEN = 16
MIN_EPISODE_FRAMES = 3
AUTO_COMMIT_FRAMES = 18

PROJECT_ROOT = Path(__file__).resolve().parent.parent
HAND_MODEL_PATH = PROJECT_ROOT / "model" / "hand_landmarker.task"
VIDEO_MODEL_PATH = PROJECT_ROOT / "model" / "video_sign_model.joblib"
HAND_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/1/hand_landmarker.task"
)

WRIST = 0
THUMB_IP, THUMB_TIP = 3, 4
INDEX_MCP = 5
PINKY_MCP = 17
FINGERS = {
    "index": (6, 8),
    "middle": (10, 12),
    "ring": (14, 16),
    "pinky": (18, 20),
}

GESTURES = {
    (1, 1, 1, 1, 1): "salom",
    (0, 0, 0, 0, 0): "yo'q",
    (1, 0, 0, 0, 0): "yaxshi",
    (0, 1, 0, 0, 0): "bir",
    (0, 1, 1, 0, 0): "ikki",
    (0, 1, 1, 1, 0): "uch",
    (1, 1, 0, 0, 1): "yaxshi ko'raman",
    (1, 0, 0, 0, 1): "qo'ng'iroq",
    (0, 0, 0, 0, 1): "kichik",
    (1, 1, 0, 0, 0): "men",
}

Point = Tuple[float, float]


class SignUnavailable(Exception):
    """mediapipe ishlamaydi."""


def _ensure_model_file() -> str:
    if HAND_MODEL_PATH.exists() and HAND_MODEL_PATH.stat().st_size > 100_000:
        return str(HAND_MODEL_PATH)
    HAND_MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    log.info("hand_landmarker.task yuklab olinmoqda: %s", HAND_MODEL_PATH)
    urllib.request.urlretrieve(HAND_MODEL_URL, str(HAND_MODEL_PATH))
    return str(HAND_MODEL_PATH)


def _import_vision():
    try:
        import mediapipe as mp
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision as mp_vision
    except ImportError as e:
        raise SignUnavailable("mediapipe o'rnatilmagan") from e
    return mp, mp_python, mp_vision


def _dist(a: Point, b: Point) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def fingers_state(pts: Sequence[Point]) -> Tuple[int, int, int, int, int]:
    wrist = pts[WRIST]
    palm_scale = max(_dist(wrist, pts[INDEX_MCP]), 1e-4)
    thumb = int(
        _dist(pts[THUMB_TIP], pts[PINKY_MCP])
        > _dist(pts[THUMB_IP], pts[PINKY_MCP]) + palm_scale * 0.12
    )
    others = []
    for pip, tip in FINGERS.values():
        others.append(int(_dist(pts[tip], wrist) > _dist(pts[pip], wrist) * 1.03))
    return (thumb, *others)


def classify(pts: Sequence[Point]) -> Optional[str]:
    return GESTURES.get(fingers_state(pts))


def normalize_landmarks(pts: Sequence[Point]) -> np.ndarray:
    arr = np.array(pts, dtype=np.float32)
    wrist = arr[0]
    rel = arr - wrist
    scale = float(np.linalg.norm(rel[9]))
    if scale < 1e-4:
        scale = float(np.max(np.linalg.norm(rel, axis=1)))
    if scale < 1e-4:
        scale = 1.0
    return (rel / scale).flatten()


def resample_sequence(frames: Sequence[np.ndarray], target_len: int = SEQ_LEN) -> np.ndarray:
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


_video_bundle = None
_video_bundle_mtime = None


def _get_video_model():
    global _video_bundle, _video_bundle_mtime
    if not VIDEO_MODEL_PATH.exists():
        return None
    mtime = VIDEO_MODEL_PATH.stat().st_mtime
    if _video_bundle is None or mtime != _video_bundle_mtime:
        try:
            _video_bundle = joblib.load(VIDEO_MODEL_PATH)
            _video_bundle_mtime = mtime
            log.info("Video imo modeli yuklandi: %s", VIDEO_MODEL_PATH)
        except Exception:
            log.exception("video_sign_model.joblib yuklanmadi")
            return None
    return _video_bundle


def predict_from_sequence(frames: Sequence[np.ndarray]) -> Optional[Tuple[str, float, List[str]]]:
    bundle = _get_video_model()
    if not bundle or len(frames) < MIN_EPISODE_FRAMES:
        return None
    seq_len = int(bundle.get("seq_len", SEQ_LEN))
    model = bundle.get("model")
    if model is None:
        return None
    vec = resample_sequence(frames, seq_len).reshape(1, -1)
    if hasattr(model, "predict_proba"):
        probs = model.predict_proba(vec)[0]
        top_idx = np.argsort(probs)[::-1][:3]
        best_idx = int(top_idx[0])
        best_prob = float(probs[best_idx])
        second_prob = float(probs[int(top_idx[1])]) if len(top_idx) > 1 else 0.0
        top_labels = [str(model.classes_[int(i)]) for i in top_idx if probs[int(i)] > 0.01]
        label = str(model.classes_[best_idx])
        if best_prob >= VIDEO_MODEL_MIN_PROB:
            return label, best_prob, top_labels or [label]
        return None
    pred = str(model.predict(vec)[0])
    return pred, 1.0, [pred]


def _decode(raw: bytes) -> np.ndarray:
    arr = np.frombuffer(raw, dtype=np.uint8)
    image = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Rasmni o'qib bo'lmadi")
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def classify_letter(pts: Sequence[Point]) -> Optional[Tuple[str, float]]:
    try:
        from sign_lang.dataset import predict_letter

        res = predict_letter(pts)
    except Exception:
        return None
    if res is None or res[1] < LETTER_MIN_CONFIDENCE:
        return None
    return res


def _extract_first_hand(detection_result) -> Optional[List[Point]]:
    if not detection_result or not detection_result.hand_landmarks:
        return None
    return [(p.x, p.y) for p in detection_result.hand_landmarks[0]]


def _result_from_landmarks(landmarks: Optional[List[Point]]) -> dict:
    if not landmarks:
        return {
            "recognized_sign": None,
            "hand_found": False,
            "fingers": None,
            "letter": None,
            "letter_confidence": None,
            "wrist": None,
            "open_count": 0,
        }
    state = fingers_state(landmarks)
    letter = classify_letter(landmarks)
    sign = GESTURES.get(state)
    return {
        "recognized_sign": sign,
        "hand_found": True,
        "fingers": {
            "thumb": state[0],
            "index": state[1],
            "middle": state[2],
            "ring": state[3],
            "pinky": state[4],
        },
        "letter": letter[0] if letter else None,
        "letter_confidence": round(letter[1], 3) if letter else None,
        "wrist": landmarks[WRIST],
        "open_count": sum(state),
    }


_image_landmarker = None
_lock = threading.Lock()


def _get_image_landmarker():
    global _image_landmarker
    if _image_landmarker is None:
        mp, mp_python, mp_vision = _import_vision()
        model_path = _ensure_model_file()
        options = mp_vision.HandLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=model_path),
            running_mode=mp_vision.RunningMode.IMAGE,
            num_hands=2,
            min_hand_detection_confidence=0.35,
            min_hand_presence_confidence=0.35,
            min_tracking_confidence=0.35,
        )
        _image_landmarker = mp_vision.HandLandmarker.create_from_options(options)
    return _image_landmarker


def extract_landmarks(raw: bytes) -> Optional[List[Point]]:
    mp, _, _ = _import_vision()
    rgb = _decode(raw)
    mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
    with _lock:
        res = _get_image_landmarker().detect(mp_image)
    return _extract_first_hand(res)


def recognize_sign_from_image(raw: bytes) -> dict:
    return _result_from_landmarks(extract_landmarks(raw))


class LiveSignRecognizer:
    """Qo'l ko'ringanda harakatni avtomatik bo'laklarga ajratadi va har bir so'zni tasdiqlaydi."""

    WINDOW = 4
    MIN_VOTES = 1
    MISSING_TO_COMMIT = 3
    REPEAT_COOLDOWN_FRAMES = 14

    def __init__(self):
        mp, mp_python, mp_vision = _import_vision()
        model_path = _ensure_model_file()
        self._mp = mp
        self._timestamp_ms = 0

        options = mp_vision.HandLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=model_path),
            running_mode=mp_vision.RunningMode.VIDEO,
            num_hands=2,
            min_hand_detection_confidence=0.35,
            min_hand_presence_confidence=0.35,
            min_tracking_confidence=0.35,
        )
        self._landmarker = mp_vision.HandLandmarker.create_from_options(options)
        self._history: deque = deque(maxlen=self.WINDOW)
        self._letters: deque = deque(maxlen=self.WINDOW)
        self._wrists: deque = deque(maxlen=8)
        self._episode_frames: List[np.ndarray] = []
        self._missing_frames = 0
        self._last_committed_sign: Optional[str] = None
        self._frames_since_commit = 999
        self._last_top_signs: List[str] = []

    @staticmethod
    def _vote(history, min_votes):
        votes = Counter(x for x in history if x)
        if votes:
            item, count = votes.most_common(1)[0]
            if count >= min_votes:
                return item
        return None

    def _detect_motion(self, current_sign: Optional[str]) -> Optional[str]:
        if len(self._wrists) < 4:
            return current_sign
        xs = [p[0] for p in self._wrists]
        ys = [p[1] for p in self._wrists]
        dx = max(xs) - min(xs)
        dy = ys[-1] - ys[0]
        if current_sign == "salom" and dx > 0.16:
            return "assalomu alaykum"
        if dy > 0.18 and current_sign in ("salom", "uch"):
            return "rahmat"
        return current_sign

    def _reset_episode(self) -> None:
        self._episode_frames.clear()
        self._history.clear()
        self._wrists.clear()

    def _finalize_episode(self) -> Optional[str]:
        if len(self._episode_frames) < MIN_EPISODE_FRAMES:
            self._reset_episode()
            return None

        frames = self._episode_frames
        if len(frames) > 8:
            frames = frames[1:-1]

        pred = predict_from_sequence(frames)
        committed = None
        if pred:
            committed, _, self._last_top_signs = pred
        if not committed:
            committed = self._vote(self._history, self.MIN_VOTES)

        self._reset_episode()

        if not committed:
            return None

        if committed == self._last_committed_sign and self._frames_since_commit < self.REPEAT_COOLDOWN_FRAMES:
            return None

        self._last_committed_sign = committed
        self._frames_since_commit = 0
        return committed

    def process(self, raw: bytes) -> dict:
        rgb = _decode(raw)
        mp_image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
        self._timestamp_ms += 33
        res = self._landmarker.detect_for_video(mp_image, self._timestamp_ms)
        landmarks = _extract_first_hand(res)
        result = _result_from_landmarks(landmarks)
        self._frames_since_commit += 1

        if landmarks:
            self._missing_frames = 0
            self._episode_frames.append(normalize_landmarks(landmarks))

            if result["wrist"]:
                self._wrists.append(result["wrist"])

            live_candidate = None
            active_mode = None
            if len(self._episode_frames) >= MIN_EPISODE_FRAMES:
                pred = predict_from_sequence(self._episode_frames)
                if pred:
                    live_candidate, _, self._last_top_signs = pred
                    active_mode = "AI-RF"

            if not live_candidate and result["recognized_sign"]:
                live_candidate = self._detect_motion(result["recognized_sign"])
                if live_candidate:
                    active_mode = "MOTION"

            if live_candidate:
                self._history.append(live_candidate)
            self._letters.append(result["letter"])

            shown = self._vote(self._history, self.MIN_VOTES)

            committed_now = None
            if len(self._episode_frames) >= AUTO_COMMIT_FRAMES:
                committed_now = self._finalize_episode()

            return {
                "hand_found": True,
                "status": "committed" if committed_now else "recording",
                "mode": active_mode if (committed_now or shown) else None,
                "sign": committed_now or shown,
                "stable_sign": committed_now or shown,
                "committed_sign": committed_now,
                "top_signs": self._last_top_signs,
                "fingers": result["fingers"],
                "letter": result["letter"],
                "stable_letter": self._vote(self._letters, 1),
            }

        self._missing_frames += 1
        committed_now = None
        if self._missing_frames == self.MISSING_TO_COMMIT and self._episode_frames:
            committed_now = self._finalize_episode()
        if self._missing_frames >= 2:
            self._reset_episode()
            self._last_top_signs = []
        if self._missing_frames > self.MISSING_TO_COMMIT:
            self._last_committed_sign = None

        return {
            "hand_found": False,
            "status": "committed" if committed_now else "waiting",
            "mode": None,
            "sign": committed_now,
            "stable_sign": committed_now,
            "committed_sign": committed_now,
            "top_signs": self._last_top_signs,
            "fingers": None,
            "letter": None,
            "stable_letter": None,
        }

    def close(self) -> None:
        self._landmarker.close()

import json
import os
import numpy as np

_POSE_DB_CACHE = None

def load_pose_db(db_path: str | None = None) -> list[dict]:
    global _POSE_DB_CACHE
    if _POSE_DB_CACHE is not None:
        return _POSE_DB_CACHE
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = db_path or os.path.join(base_dir, "pose_db.json")
    if not os.path.exists(path):
        _POSE_DB_CACHE = []
        return _POSE_DB_CACHE
    with open(path, "r", encoding="utf-8") as fp:
        _POSE_DB_CACHE = json.load(fp)
    return _POSE_DB_CACHE

def sequence_similarity(user_seq: list[list[float]], db_seq: list[list[float]]) -> float:
    if not user_seq or not db_seq:
        return 0.0
    u = np.array(user_seq, dtype=np.float32)
    d = np.array(db_seq, dtype=np.float32)
    if u.ndim != 2 or d.ndim != 2 or u.shape[0] == 0 or d.shape[0] == 0:
        return 0.0
    min_dim = min(u.shape[1], d.shape[1])
    u = u[:, :min_dim]
    d = d[:, :min_dim]
    u = u / (np.linalg.norm(u, axis=1, keepdims=True) + 1e-6)
    d = d / (np.linalg.norm(d, axis=1, keepdims=True) + 1e-6)
    sim = u @ d.T
    forward = float(np.mean(np.max(sim, axis=1)))
    backward = float(np.mean(np.max(sim, axis=0)))
    start_sim = float(np.dot(u[0], d[0]))
    end_sim = float(np.dot(u[-1], d[-1]))
    return 0.45 * forward + 0.35 * backward + 0.1 * start_sim + 0.1 * end_sim

def match_sequence_from_db(user_seq: list[list[float]], min_confidence: float = 0.55, top_k: int = 3) -> dict:
    db = load_pose_db()
    if not db:
        return {"matched": False, "word": None, "confidence": 0.0, "candidates": []}
    scored = []
    for item in db:
        score = sequence_similarity(user_seq, item.get("seq", []))
        scored.append({
            "word": item.get("word"),
            "file": item.get("file"),
            "score": round(score, 4),
        })
    scored.sort(key=lambda x: x["score"], reverse=True)
    best = scored[0]
    is_confident = best["score"] >= min_confidence
    return {
        "matched": is_confident,
        "word": best["word"] if is_confident else None,
        "confidence": best["score"],
        "candidates": scored[:top_k],
    }

def frames_to_motion_sequence(raw_frames: list[bytes], max_frames: int = 14) -> list[list[float]]:
    import cv2
    if not raw_frames:
        return []
    prev_gray = None
    seq: list[list[float]] = []
    step = max(1, len(raw_frames) // max_frames)
    for idx in range(0, len(raw_frames), step):
        arr = np.frombuffer(raw_frames[idx], dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            continue
        gray = cv2.cvtColor(cv2.resize(img, (96, 72)), cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (5, 5), 0)
        if prev_gray is not None:
            diff = cv2.absdiff(prev_gray, gray)
            _, thresh = cv2.threshold(diff, 22, 255, cv2.THRESH_BINARY)
            thresh = cv2.dilate(thresh, None, iterations=1)
            h, w = thresh.shape
            gh, gw = h // 3, w // 4
            grid = [
                float(np.mean(thresh[r * gh:(r + 1) * gh, c * gw:(c + 1) * gw])) / 255.0
                for r in range(3) for c in range(4)
            ]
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
                seq.append((vec / norm).tolist())
        prev_gray = gray
        if len(seq) >= max_frames:
            break
    return seq

def recognize_frames_from_db(raw_frames: list[bytes], min_confidence: float = 0.55, top_k: int = 3) -> dict:
    seq = frames_to_motion_sequence(raw_frames)
    if not seq:
        return {"matched": False, "word": None, "confidence": 0.0, "candidates": [], "reason": "no_motion"}
    return match_sequence_from_db(seq, min_confidence=min_confidence, top_k=top_k)

def frames_to_motion_sequence(raw_frames: list[bytes], max_frames: int = 16) -> list[list[float]]:
    import cv2
    if not raw_frames:
        return []
    prev_gray = None
    seq: list[list[float]] = []
    step = max(1, len(raw_frames) // max_frames)
    for idx in range(0, len(raw_frames), step):
        arr = np.frombuffer(raw_frames[idx], dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            continue
        gray = cv2.cvtColor(cv2.resize(img, (96, 72)), cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (5, 5), 0)
        if prev_gray is not None:
            diff = cv2.absdiff(prev_gray, gray)
            _, thresh = cv2.threshold(diff, 15, 255, cv2.THRESH_BINARY)
            thresh = cv2.dilate(thresh, None, iterations=1)
            h, w = thresh.shape
            gh, gw = h // 3, w // 4
            grid = [
                float(np.mean(thresh[r * gh:(r + 1) * gh, c * gw:(c + 1) * gw])) / 255.0
                for r in range(3) for c in range(4)
            ]
            ys, xs = np.where(thresh > 0)
            if len(xs) > 4:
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
            if norm > 1e-6 and float(np.sum(grid)) >= 0.008:
                seq.append((vec / norm).tolist())
        prev_gray = gray
        if len(seq) >= max_frames:
            break
    return seq

def recognize_frames_from_db(raw_frames: list[bytes], min_confidence: float = 0.35, top_k: int = 3) -> dict:
    seq = frames_to_motion_sequence(raw_frames)
    if not seq:
        return {"matched": False, "word": None, "confidence": 0.0, "candidates": [], "reason": "no_motion"}
    return match_sequence_from_db(seq, min_confidence=min_confidence, top_k=top_k)
