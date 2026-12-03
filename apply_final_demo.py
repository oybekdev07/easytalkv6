from pathlib import Path
import math
import numpy as np
import joblib
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision as mp_vision

TARGET = Path("live_match_demo.py")
raw = TARGET.read_bytes()
if raw.startswith(b"\xef\xbb\xbf"):
    raw = raw[3:]
src = raw.decode("utf-8", errors="ignore").replace("\ufeff", "")

ai_helper = """
# --- EasyTalk AI-RF (MediaPipe + RandomForest) + MOTION fallback ---
AI_MODEL_PATH = Path(BASE_DIR) / "model" / "video_sign_model.joblib"
HAND_TASK_PATH = Path(BASE_DIR) / "model" / "hand_landmarker.task"
AI_SEQ_LEN = 16


def _normalize_hand_pts(pts):
    arr = np.array(pts, dtype=np.float32)
    wrist = arr[0]
    rel = arr - wrist
    scale = float(np.linalg.norm(rel[9]))
    if scale < 1e-4:
        scale = float(np.max(np.linalg.norm(rel, axis=1)))
    if scale < 1e-4:
        scale = 1.0
    return (rel / scale).flatten()


def _resample_hand_seq(frames, target_len=AI_SEQ_LEN):
    arr = np.array(frames, dtype=np.float32)
    n = len(arr)
    if n == 0:
        return None
    if n == 1:
        return np.repeat(arr, target_len, axis=0).flatten().reshape(1, -1)
    idx = np.linspace(0, n - 1, target_len)
    out = []
    for t in idx:
        i0 = int(math.floor(t))
        i1 = min(int(math.ceil(t)), n - 1)
        alpha = t - i0
        out.append((1.0 - alpha) * arr[i0] + alpha * arr[i1])
    return np.array(out, dtype=np.float32).flatten().reshape(1, -1)


def load_rf_hand_ai():
    if not AI_MODEL_PATH.exists() or not HAND_TASK_PATH.exists():
        print(f"AI fayllar tekshiruvi: joblib={AI_MODEL_PATH.exists()}, task={HAND_TASK_PATH.exists()}")
        return None, None
    try:
        bundle = joblib.load(str(AI_MODEL_PATH))
        clf = bundle.get("model") if isinstance(bundle, dict) else bundle
        seq_len = int(bundle.get("seq_len", AI_SEQ_LEN)) if isinstance(bundle, dict) else AI_SEQ_LEN
        options = mp_vision.HandLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=str(HAND_TASK_PATH)),
            running_mode=mp_vision.RunningMode.IMAGE,
            num_hands=2,
            min_hand_detection_confidence=0.35,
            min_hand_presence_confidence=0.35,
            min_tracking_confidence=0.35,
        )
        landmarker = mp_vision.HandLandmarker.create_from_options(options)
        classes_cnt = len(getattr(clf, "classes_", []))
        print(f"AI model tayyor: RandomForest ({classes_cnt} sinf, seq_len={seq_len})")
        return (clf, seq_len), landmarker
    except Exception as exc:
        print(f"AI model yuklanmadi: {exc}")
        return None, None


def predict_rf_hand_ai(ai_pack, hand_frames, filters=None):
    if not ai_pack or len(hand_frames) < 4:
        return None
    clf, seq_len = ai_pack
    if clf is None:
        return None
    feat = _resample_hand_seq(hand_frames, target_len=seq_len)
    if feat is None:
        return None
    expected = getattr(clf, "n_features_in_", feat.shape[1])
    if feat.shape[1] != expected:
        return None
    try:
        if hasattr(clf, "predict_proba"):
            probs = clf.predict_proba(feat)[0]
            classes = getattr(clf, "classes_", list(range(len(probs))))
            paired = [(str(classes[i]), float(probs[i])) for i in range(len(probs))]
            if filters:
                filtered = [(w, p) for w, p in paired if any(f in w.lower() for f in filters)]
                if filtered:
                    paired = filtered
            paired.sort(key=lambda x: x[1], reverse=True)
            top3_str = " | ".join([f"{w} ({p:.2f})" for w, p in paired[:3]])
            best_w, best_p = paired[0]
            return best_w, best_p, top3_str
        pred = str(clf.predict(feat)[0])
        return pred, 0.75, f"{pred} (0.75)"
    except Exception:
        return None
"""

if "def load_rf_hand_ai(" not in src:
    anchor = "def main():"
    assert anchor in src, "def main(): topilmadi"
    src = src.replace(anchor, ai_helper + "\n\n" + anchor, 1)

if "from pathlib import Path" not in src:
    src = "from pathlib import Path\n" + src

src = src.replace("min_confidence = 0.55", "min_confidence = 0.35")

if "ai_pack, hand_landmarker = load_rf_hand_ai()" not in src:
    baza_line = '    print(f"Baza tayyor:'
    idx = src.find(baza_line)
    assert idx != -1, "Baza tayyor qatori topilmadi"
    line_end = src.find("\n", idx) + 1
    inject_init = (
        "    ai_pack, hand_landmarker = load_rf_hand_ai()\n"
        "    hand_buffer = []\n"
        "    mode_tag = \"MOTION\"\n"
        "    last_hand_time = 0.0\n"
    )
    src = src[:line_end] + inject_init + src[line_end:]

if "predict_rf_hand_ai(ai_pack, hand_buffer" not in src:
    eval_anchor = "if len(buffer) >= 8 and (now - last_eval_time) > 0.6:"
    assert eval_anchor in src, "Eval bloki topilmadi"
    ai_eval_snippet = """                _hand_detected = False
                if hand_landmarker is not None:
                    _rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    _mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=_rgb)
                    _mp_res = hand_landmarker.detect(_mp_img)
                    if _mp_res and _mp_res.hand_landmarks:
                        _hand_detected = True
                        last_hand_time = now
                        hand_buffer.append(_normalize_hand_pts([(p.x, p.y) for p in _mp_res.hand_landmarks[0]]))
                        if len(hand_buffer) > 16:
                            hand_buffer.pop(0)
                if not _hand_detected and len(hand_buffer) > 0:
                    hand_buffer.pop(0)

"""
    src = src.replace(eval_anchor, ai_eval_snippet + eval_anchor, 1)

    score_anchor = "top_word, top_sim = scored[0]"
    assert score_anchor in src, "top_word qatori topilmadi"
    ai_override = """top_word, top_sim = scored[0]
                    mode_tag = "MOTION"
                    _ai_out = predict_rf_hand_ai(ai_pack, hand_buffer, filters if 'filters' in locals() else None)
                    if _ai_out is not None and _ai_out[1] >= 0.16 and _hand_detected:
                        top_word, top_sim, top3_text = _ai_out[0], _ai_out[1], _ai_out[2]
                        mode_tag = "AI-RF\""""
    src = src.replace(score_anchor, ai_override, 1)

if "top_sim >= min_confidence" in src and "buffer = buffer[-4:]" not in src:
    src = src.replace(
        "last_match_time = now",
        "last_match_time = now\n                        buffer = buffer[-4:]\n                        hand_buffer = hand_buffer[-6:]",
        1,
    )

# Qo'l/harakat to'xtaganda 'salom' ga qaytib qolmasligi uchun
idle_target = 'if (now - last_match_time) > 3.0 and best_label != "Aniqlanmoqda...":'
if idle_target in src:
    src = src.replace(
        idle_target,
        'if (now - last_match_time) > 0.75:',
        1,
    )
    src = src.replace('top3_text = ""', 'top3_text = ""\n                    hand_buffer.clear()', 1)

if "[{mode_tag}] Natija:" not in src and "Natija: {best_label}" in src:
    src = src.replace(
        'f"Natija: {best_label}"',
        'f"[{mode_tag}] Natija: {best_label}"',
        1,
    )

if "hand_landmarker.close()" not in src and "cap.release()" in src:
    src = src.replace(
        "cap.release()",
        "if hand_landmarker is not None:\n        try:\n            hand_landmarker.close()\n        except Exception:\n            pass\n    cap.release()",
        1,
    )

TARGET.write_bytes(src.encode("utf-8"))
print("Tayyor! live_match_demo.py toza va xatosiz yangilandi.")
