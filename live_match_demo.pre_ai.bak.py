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

def main():
    if not os.path.exists(DB_PATH):
        print("Avval build_pose_index.py ni ishga tushiring!")
        return

    with open(DB_PATH, "r", encoding="utf-8") as fp:
        db = json.load(fp)

    filters = [w.lower() for w in sys.argv[1:]]
    if filters:
        db = [x for x in db if any(f in x["word"].lower() for f in filters)]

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
    last_match_time = 0.0
    last_eval_time = 0.0
    min_confidence = 0.55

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

                if len(buffer) >= 8 and (now - last_eval_time) > 0.6:
                    scored = [(item["word"], seq_similarity(buffer, item["seq"])) for item in db]
                    scored.sort(key=lambda x: x[1], reverse=True)
                    top_word, top_sim = scored[0]
                    top3_text = " | ".join([f"{w} ({s:.2f})" for w, s in scored[:3]])
                    last_eval_time = now

                    if top_sim >= min_confidence:
                        best_label = top_word
                        best_score = top_sim
                        last_match_time = now
                    else:
                        best_label = "Aniqlanmoqda..."
                        best_score = top_sim
            else:
                if len(buffer) > 0 and (now - last_match_time) > 0.5:
                    buffer.pop(0)
                if (now - last_match_time) > 3.0 and best_label != "Aniqlanmoqda...":
                    best_label = "Kutilmoqda..."
                    best_score = 0.0
                    top3_text = ""

        prev_gray = gray

        cv2.rectangle(frame, (10, 10), (780, 125), (20, 20, 20), -1)
        cv2.putText(frame, f"Natija: {best_label}", (20, 48), cv2.FONT_HERSHEY_SIMPLEX, 0.95, (0, 255, 120), 2)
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
