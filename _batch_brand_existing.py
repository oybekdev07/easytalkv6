from pathlib import Path
import shutil
import subprocess
import tempfile
import cv2

FFMPEG_EXE = r"C:\Users\Leo\Downloads\ffmpeg-n9.1-latest-win64-gpl-9.1\ffmpeg-n9.1-latest-win64-gpl-9.1\bin\ffmpeg.exe"
ROOT = Path(".")
WORDS_DIR = ROOT / "media" / "words"
BACKUP_DIR = ROOT / "_backup_words_raw"

# 1-qadam: vaqtinchalik sinov fayl va papkalarni tozalash
for temp_file in [ROOT / "_test_clean_drift.mp4", WORDS_DIR / "_test_clean_drift.mp4"]:
    if temp_file.exists():
        temp_file.unlink()
        print("O'chirildi:", temp_file)

preview_dir = ROOT / "_corner_preview"
if preview_dir.exists():
    shutil.rmtree(preview_dir, ignore_errors=True)
    print("O'chirildi:", preview_dir)

BACKUP_DIR.mkdir(exist_ok=True)

def brand_frame_top_left(frame, w: int, h: int, label: str = "EasyTalk"):
    pad_x = int(w * 0.012)
    pad_y = int(h * 0.018)
    box_w = int(w * 0.14)
    box_h = int(h * 0.085)

    x1 = max(0, pad_x)
    y1 = max(0, pad_y)
    x2 = min(w, x1 + box_w)
    y2 = min(h, y1 + box_h)

    if x2 <= x1 or y2 <= y1:
        return frame

    roi = frame[y1:y2, x1:x2]
    blurred = cv2.GaussianBlur(roi, (51, 51), 0)
    overlay = blurred.copy()
    cv2.rectangle(overlay, (3, 3), (overlay.shape[1] - 3, overlay.shape[0] - 3), (20, 24, 34), -1)
    cv2.addWeighted(overlay, 0.55, blurred, 0.45, 0, blurred)
    frame[y1:y2, x1:x2] = blurred

    font = cv2.FONT_HERSHEY_SIMPLEX
    scale = max(0.65, h / 1080.0 * 1.0)
    thickness = max(2, int(round(scale * 2)))
    (tw, th), _ = cv2.getTextSize(label, font, scale, thickness)
    tx = x1 + max(8, ((x2 - x1) - tw) // 2)
    ty = y1 + max(th + 6, ((y2 - y1) + th) // 2)

    cv2.putText(frame, label, (tx + 2, ty + 2), font, scale, (0, 0, 0), thickness + 2, cv2.LINE_AA)
    cv2.putText(frame, label, (tx, ty), font, scale, (255, 255, 255), thickness, cv2.LINE_AA)
    return frame

def process_video_file(src_raw: Path, dst_final: Path) -> bool:
    cap = cv2.VideoCapture(str(src_raw))
    if not cap.isOpened():
        return False

    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    if w <= 0 or h <= 0:
        cap.release()
        return False

    with tempfile.TemporaryDirectory() as tmp:
        raw_avi = Path(tmp) / "frames.avi"
        writer = cv2.VideoWriter(str(raw_avi), cv2.VideoWriter_fourcc(*"MJPG"), fps, (w, h))
        frames_written = 0

        while True:
            ok, frame = cap.read()
            if not ok or frame is None:
                break
            frame = brand_frame_top_left(frame, w, h, "EasyTalk")
            writer.write(frame)
            frames_written += 1

        cap.release()
        writer.release()

        if frames_written == 0:
            return False

        tmp_out = Path(tmp) / "encoded.mp4"
        cmd = [
            FFMPEG_EXE, "-y",
            "-i", str(raw_avi),
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            "-crf", "20",
            "-preset", "fast",
            "-movflags", "+faststart",
            str(tmp_out),
        ]
        res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        if res.returncode != 0 or not tmp_out.exists() or tmp_out.stat().st_size < 10_000:
            return False

        shutil.copy2(tmp_out, dst_final)
        return True

# 2-qadam: mavjud videolarni zaxiralash va EasyTalk bilan yangilash
existing_mp4s = sorted(WORDS_DIR.glob("*.mp4"))
print(f"2-qadam: media/words ichida {len(existing_mp4s)} ta .mp4 topildi.")

ok_cnt = 0
skip_cnt = 0
err_cnt = 0

for idx, mp4 in enumerate(existing_mp4s, 1):
    backup_file = BACKUP_DIR / mp4.name
    try:
        if not backup_file.exists():
            shutil.copy2(mp4, backup_file)

        # Agar hali xato yoki eski kadr bo'lsa, asl nusxadan qayta yig'amiz
        done = process_video_file(backup_file, mp4)
        if done:
            ok_cnt += 1
        else:
            # Zaxiradagi asl faylni joyiga qaytarib qo'yamiz
            shutil.copy2(backup_file, mp4)
            err_cnt += 1
            print(f"  [XATO/QAYTARILDI] {mp4.name}")
    except Exception as e:
        if backup_file.exists():
            shutil.copy2(backup_file, mp4)
        err_cnt += 1
        print(f"  [XATO] {mp4.name}: {e}")

    if idx % 25 == 0 or idx == len(existing_mp4s):
        print(f"  Jarayon: {idx}/{len(existing_mp4s)} | Tayyor: {ok_cnt} | Xato: {err_cnt}")

print(f"\n2-qadam yakunlandi: {ok_cnt} ta video EasyTalk bilan yangilandi, xatolar: {err_cnt}. Asl nusxalar: {BACKUP_DIR}")
