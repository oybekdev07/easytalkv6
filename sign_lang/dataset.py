"""Alifbo landmark ma'lumoti va qo'l -> harf klassifikatori.

Model faylini (pickle) tashimaymiz: scikit-learn versiyasi o'zgarsa pickle ochilmay qoladi.
Buning o'rniga 2800 ta landmark namunasidan (sign_data/*.npz) RandomForest birinchi
ishlatilganda o'qitiladi (~1-2 soniya).
"""
import json
import os
import threading
from typing import Optional, Sequence, Tuple

import numpy as np

from sign_lang.text import LABELS

DATA_FILE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sign_data", "uzbek_alphabet_landmarks.npz"
)
USER_WEIGHT = 3  # o'z namunalaringiz o'qitishda shuncha kuchliroq hisoblanadi
ASPECT = 1.2  # asl rasmlar ~600x500: x o'qi y ga nisbatan shuncha cho'zilgan

_lock = threading.Lock()
_cache: dict = {}


def load() -> Tuple[np.ndarray, np.ndarray]:
    """(X, y): X shakli (N, 42), har qator 21 landmarkning (x, y) juftlari."""
    with _lock:
        if "data" not in _cache:
            with np.load(DATA_FILE) as f:
                _cache["data"] = (f["X"].astype(np.float32), f["y"].astype(np.int64))
        return _cache["data"]


def user_file() -> str:
    default = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "user_samples.jsonl")
    return os.getenv("USER_SAMPLES_FILE", default)


def add_user_sample(label_index: int, points: Sequence[Tuple[float, float]]) -> None:
    """Qo'lda yig'ilgan namunani saqlaydi va modelni keyingi safar qayta o'qitadi."""
    if not 0 <= label_index < len(LABELS) or len(points) != 21:
        raise ValueError("Noto'g'ri harf yoki landmarklar soni")
    feats = [round(float(v), 5) for v in features_from_landmarks(points)]
    path = user_file()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with _lock:
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"label": int(label_index), "f": feats}) + "\n")
        _cache.pop("model", None)


def _load_user() -> Tuple[np.ndarray, np.ndarray]:
    xs, ys = [], []
    path = user_file()
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    row = json.loads(line)
                    if len(row["f"]) == 42 and 0 <= int(row["label"]) < len(LABELS):
                        xs.append(row["f"])
                        ys.append(int(row["label"]))
                except (ValueError, KeyError, TypeError):
                    continue  # buzilgan qatorni o'tkazib yuboramiz
    return np.asarray(xs, dtype=np.float32).reshape(-1, 42), np.asarray(ys, dtype=np.int64)


def user_sample_counts() -> dict:
    with _lock:
        _, y = _load_user()
    return {LABELS[i]: int((y == i).sum()) for i in range(len(LABELS)) if (y == i).any()}


def clear_user_samples() -> None:
    with _lock:
        if os.path.isfile(user_file()):
            os.remove(user_file())
        _cache.pop("model", None)


def features_from_landmarks(points: Sequence[Tuple[float, float]]) -> np.ndarray:
    """Mediapipe landmarklaridan o'qitishdagi bilan bir xil belgilar:
    har nuqta (x - min_x, y - min_y), juftlar ketma-ket joylashgan."""
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    mx, my = min(xs), min(ys)
    out = []
    for x, y in points:
        out.append(x - mx)
        out.append(y - my)
    return np.asarray(out, dtype=np.float32)


def _model():
    with _lock:
        model = _cache.get("model")
    if model is not None:
        return model
    from sklearn.ensemble import RandomForestClassifier  # kech import

    X, y = load()
    with _lock:
        ux, uy = _load_user()
    weights = np.concatenate([np.ones(len(y)), np.full(len(uy), USER_WEIGHT)])
    model = RandomForestClassifier(n_estimators=100, random_state=0, n_jobs=1).fit(
        np.vstack([X, ux]), np.concatenate([y, uy]), sample_weight=weights
    )
    with _lock:
        _cache["model"] = model
    return model


def predict_letter(points: Sequence[Tuple[float, float]]) -> Optional[Tuple[str, float]]:
    """21 ta landmark -> (harf, ishonch 0..1). Noto'g'ri kirishda None."""
    if len(points) != 21:
        return None
    model = _model()
    proba = model.predict_proba([features_from_landmarks(points)])[0]
    best = int(np.argmax(proba))
    return LABELS[int(model.classes_[best])], float(proba[best])


def prototype(label_index: int) -> np.ndarray:
    """Sinfning eng "o'rtacha" namunasi (medoid): (21, 2) landmarklar, 0..1 ga siqilgan."""
    X, y = load()
    cls = X[y == label_index]
    pts = cls.reshape(len(cls), 21, 2).copy()
    pts[:, :, 0] *= ASPECT
    ext = np.maximum(pts[:, :, 0].max(1), pts[:, :, 1].max(1))[:, None, None]
    pts = pts / np.maximum(ext, 1e-6)  # o'lchamdan mustaqil
    centroid = pts.mean(0)
    best = int(np.argmin(((pts - centroid) ** 2).sum((1, 2))))
    return pts[best]
