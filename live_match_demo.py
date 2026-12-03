from pathlib import Path
import os
import json
import time
import sys
import cv2
import numpy as np

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "pose_db.json")

def frame_feature_vec(prev_gray, gray):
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
        dtype=np.float32
    )
    energy = float(np.sum(grid))
    norm = np.linalg.norm(vec)
    if norm <= 1e-6 or energy < 0.05:
        return None, thresh
    return (vec / norm), thresh

def seq_similarity(user_seq, db_seq):
    u = np.array(user_seq, dtype=np.float32)
    d = np.array(db_seq, dtype=np.float32)
    min_dim = min(u.shape[1], d.shape[1])
    u = u[:, :min_dim]
    d = d[:, :min_dim]

    u = u / (np.linalg.norm(u, axis=1, keepdims=True) + 1e-6)
    d = d / (np.linalg.norm(d, axis=1, keepdims=True) + 1e-6)

    # Kadrlar ketma-ketligini hisobga oluvchi o'xshashlik
    sim = u @ d.T
    forward = float(np.mean(np.max(sim, axis=1)))
    backward = float(np.mean(np.max(sim, axis=0)))

    # Boshlanish va tugash nuqtalarining mosligi
    start_sim = float(np.dot(u[0], d[0]))
    end_sim = float(np.dot(u[-1], d[-1]))

    return 0.45 * forward + 0.35 * backward + 0.1 * start_sim + 0.1 * end_sim

def open_camera():
    for idx in (0, 1, 2):
        cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
        if cap.isOpened():
            ret, frame = cap.read()
            if ret and frame is not None:
                return cap
        cap.release()
    return None


AI_MODEL_PATH = Path(BASE_DIR) / "model" / "video_sign_model.joblib"
HAND_TASK_PATH = Path(BASE_DIR) / "model" / "hand_landmarker.task"
AI_SEQ_LEN = 16

def _norm_pts(pts):
    arr = np.array(pts, dtype=np.float32)
    rel = arr - arr[0]
    scale = float(np.linalg.norm(rel[9]))
    if scale < 1e-4:
        scale = float(np.max(np.linalg.norm(rel, axis=1)))
    return ((rel / (scale if scale >= 1e-4 else 1.0))).flatten()

def _resamp_seq(frames, target_len=AI_SEQ_LEN):
    arr = np.array(frames, dtype=np.float32)
    if len(arr) == 0:
        return None
    if len(arr) == 1:
        return np.repeat(arr, target_len, axis=0).flatten().reshape(1, -1)
    idx = np.linspace(0, len(arr) - 1, target_len)
    out = []
    for t in idx:
        i0, i1 = int(math.floor(t)), min(int(math.ceil(t)), len(arr) - 1)
        a = t - i0
        out.append((1.0 - a) * arr[i0] + a * arr[i1])
    return np.array(out, dtype=np.float32).flatten().reshape(1, -1)

def load_rf_ai():
    if not AI_MODEL_PATH.exists() or not HAND_TASK_PATH.exists():
        return None, None
    try:
        b = joblib.load(str(AI_MODEL_PATH))
        clf = b.get("model") if isinstance(b, dict) else b
        seq_len = int(b.get("seq_len", AI_SEQ_LEN)) if isinstance(b, dict) else AI_SEQ_LEN
        opts = mp_vision.HandLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=str(HAND_TASK_PATH)),
            running_mode=mp_vision.RunningMode.IMAGE,
            num_hands=2,
            min_hand_detection_confidence=0.35,
            min_hand_presence_confidence=0.35,
            min_tracking_confidence=0.35,
        )
        return (clf, seq_len), mp_vision.HandLandmarker.create_from_options(opts)
    except Exception as e:
        print("AI yuklanmadi:", e)
        return None, None

def predict_rf_ai(ai_pack, frames, filters=None):
    if not ai_pack or len(frames) < 4:
        return None
    clf, seq_len = ai_pack
    feat = _resamp_seq(frames, seq_len)
    if feat is None or feat.shape[1] != getattr(clf, "n_features_in_", feat.shape[1]):
        return None
    if hasattr(clf, "predict_proba"):
        probs = clf.predict_proba(feat)[0]
        classes = getattr(clf, "classes_", list(range(len(probs))))
        pairs = [(str(classes[i]), float(probs[i])) for i in range(len(probs))]
        if filters:
            sub = [(w, p) for w, p in pairs if any(f in w.lower() for f in filters)]
            if sub:
                pairs = sub
        pairs.sort(key=lambda x: x[1], reverse=True)
        return pairs[0][0], pairs[0][1], " | ".join([f"{w} ({p:.2f})" for w, p in pairs[:3]])
    pred = str(clf.predict(feat)[0])
    return pred, 0.75, f"{pred} (0.75)"


def main():
    if not os.path.exists(DB_PATH):
        print("Avval build_pose_index.py ni ishga tushiring!")
        return

    with open(DB_PATH, "r", encoding="utf-8") as fp:
        db = json.load(fp)

    filters = [w.lower() for w in sys.argv[1:]]
    if filters:
        db = [x for x in db if any(f in x["word"].lower() for f in filters)]

    ai_pack, hand_landmarker = load_rf_ai()
    hand_buffer = []
    mode_tag = "MOTION"
    _hand_detected = False
    print(f"Baza tayyor: {len(db)} ta so'z. Chiqish uchun 'q' bosing.")
    cap = open_camera()
    if cap is None:
        print("Kamera ochilmadi!")
        return

    prev_gray = None
    buffer = []
    best_label = "Imo-ishora qiling..."
    best_score = 0.0
    top3_text = ""
    hand_buffer.clear()
    last_match_time = 0.0
    last_eval_time = 0.0
    min_confidence = 0.35

    while True:
        ret, frame = cap.read()
        if not ret or frame is None:
            continue

        frame = cv2.flip(frame, 1)
        gray = cv2.cvtColor(cv2.resize(frame, (96, 72)), cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (5, 5), 0)
        now = time.time()

        if prev_gray is not None:
            vec, _ = frame_feature_vec(prev_gray, gray)
            if vec is not None:
                buffer.append(vec.tolist())
                if len(buffer) > 18:
                    buffer.pop(0)

                _hand_detected = False
                if hand_landmarker is not None:
                    _rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    _mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=_rgb)
                    _mp_res = hand_landmarker.detect(_mp_img)
                    if _mp_res and _mp_res.hand_landmarks:
                        _hand_detected = True
                        hand_buffer.append(_norm_pts([(p.x, p.y) for p in _mp_res.hand_landmarks[0]]))
                        if len(hand_buffer) > 16:
                            hand_buffer.pop(0)
                if not _hand_detected and len(hand_buffer) > 0:
                    hand_buffer.pop(0)

                if len(buffer) >= 8 and (now - last_eval_time) > 0.6:
                    scored = [(item["word"], seq_similarity(buffer, item["seq"])) for item in db]
                    scored.sort(key=lambda x: x[1], reverse=True)
                    top_word, top_sim = scored[0]
                    mode_tag = "MOTION"
                    _ai_out = predict_rf_ai(ai_pack, hand_buffer, filters if "filters" in locals() else None)
                    if _ai_out is not None and _ai_out[1] >= 0.16 and _hand_detected:
                        top_word, top_sim, top3_text = _ai_out[0], _ai_out[1], _ai_out[2]
                        mode_tag = "AI-RF"
                    top3_text = " | ".join([f"{w} ({s:.2f})" for w, s in scored[:3]])
                    last_eval_time = now

                    if top_sim >= min_confidence:
                        best_label = top_word
                        best_score = top_sim
                        last_match_time = now
                        buffer = buffer[-4:]
                        hand_buffer = hand_buffer[-6:]
                    else:
                        best_label = "Aniqlanmoqda..."
                        best_score = top_sim
            else:
                if len(buffer) > 0 and (now - last_match_time) > 0.5:
                    buffer.pop(0)
                if (now - last_match_time) > 0.75:
                    best_label = "Kutilmoqda..."
                    best_score = 0.0
                    top3_text = ""

        prev_gray = gray

        cv2.rectangle(frame, (10, 10), (780, 125), (20, 20, 20), -1)
        cv2.putText(frame, f"[{mode_tag}] Natija: {best_label}", (20, 48), cv2.FONT_HERSHEY_SIMPLEX, 0.95, (0, 255, 120), 2)
        cv2.putText(frame, f"Aniqlik: {best_score:.2f}", (20, 82), cv2.FONT_HERSHEY_SIMPLEX, 0.72, (220, 220, 220), 2)
        if top3_text:
            cv2.putText(frame, f"Top-3: {top3_text}", (20, 112), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (160, 210, 255), 1)

        cv2.imshow("EasyTalk - Live Match", frame)
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break

    cap.release()
    cv2.destroyAllWindows()

if __name__ == "__main__":
    main()
