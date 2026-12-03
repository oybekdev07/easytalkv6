import cv2
import numpy as np

from router.sign_recognizer import GESTURES, classify, fingers_state
from tests.conftest import make_wav, needs_model

WRIST, PINKY_MCP = 0, 17
TIPS = {"index": (6, 8, 0.42), "middle": (10, 12, 0.50), "ring": (14, 16, 0.58), "pinky": (18, 20, 0.66)}


def hand(thumb, index, middle, ring, pinky):
    """Sintetik qo'l: bilak pastda, barmoqlar tepaga. 1 = ochiq, 0 = yumilgan."""
    p = [(0.5, 0.9)] * 21
    p[PINKY_MCP] = (0.66, 0.6)
    for (pip, tip, x), open_ in zip(TIPS.values(), (index, middle, ring, pinky)):
        p[pip] = (x, 0.5)
        p[tip] = (x, 0.25) if open_ else (x, 0.62)
    p[3] = (0.40, 0.68)
    p[4] = (0.22, 0.60) if thumb else (0.50, 0.66)
    return p


# ---------------------------------------------------------------- imo
def test_all_gestures_classified():
    for state, word in GESTURES.items():
        assert classify(hand(*state)) == word, word


def test_unknown_gesture_returns_none():
    assert classify(hand(1, 1, 0, 0, 0)) is None  # ro'yxatda yo'q


def test_fingers_state_is_orientation_independent():
    state = (1, 1, 1, 1, 1)
    flipped = [(1 - x, 1 - y) for x, y in hand(*state)]  # qo'l 180 gradusga aylantirilgan
    assert fingers_state(flipped) == state


def _jpeg(img):
    return cv2.imencode(".jpg", img)[1].tobytes()


def test_sign_endpoint_no_hand(client):
    blank = _jpeg(np.full((240, 320, 3), 128, np.uint8))
    r = client.post("/api/mix/recognize/sign", files={"file": ("f.jpg", blank, "image/jpeg")})
    assert r.status_code == 200
    assert r.json()["hand_found"] is False and r.json()["recognized_sign"] is None


def test_sign_endpoint_rejects_garbage(client):
    r = client.post("/api/mix/recognize/sign", files={"file": ("f.jpg", b"rasm emas", "image/jpeg")})
    assert r.status_code == 400


# ---------------------------------------------------------------- nutq
def test_speech_rejects_empty_or_missing_model(client):
    r = client.post("/api/mix/recognize/speech", files={"file": ("a.wav", b"", "audio/wav")})
    assert r.status_code in (400, 503)  # model bo'lmasa 503


@needs_model
def test_speech_silence_16k(client):
    r = client.post("/api/mix/recognize/speech", files={"file": ("a.wav", make_wav(16000, 1), "audio/wav")})
    assert r.status_code == 200 and r.json()["recognized_text"] == ""


@needs_model
def test_speech_resamples_stereo_44k(client):
    r = client.post("/api/mix/recognize/speech", files={"file": ("a.wav", make_wav(44100, 2), "audio/wav")})
    assert r.status_code == 200


@needs_model
def test_speech_non_wav_rejected(client):
    r = client.post("/api/mix/recognize/speech", files={"file": ("a.mp3", b"audio emas", "audio/mpeg")})
    assert r.status_code == 415


def test_speak_rejects_unknown_language(client):
    r = client.post("/api/mix/speak", json={"text": "salom", "lang": "xx"})
    assert r.status_code == 400


# ---------------------------------------------------------------- alifbo harfi
def test_letter_classifier_in_recognizer():
    from router.sign_recognizer import classify_letter
    from sign_lang import dataset

    X, _ = dataset.load()
    pts = [(float(X[0][2 * k]), float(X[0][2 * k + 1])) for k in range(21)]
    assert classify_letter(pts)[0] == "A"


def test_sign_endpoint_503_when_mediapipe_missing(client, monkeypatch):
    import router.sign_recognizer as sr

    monkeypatch.setattr(sr, "_hands", None)
    monkeypatch.setattr(sr, "_import_mediapipe", lambda: (_ for _ in ()).throw(sr.SignUnavailable("yo'q")))
    blank = _jpeg(np.full((240, 320, 3), 128, np.uint8))
    r = client.post("/api/mix/recognize/sign", files={"file": ("f.jpg", blank, "image/jpeg")})
    assert r.status_code == 503 and "yo'q" in r.json()["detail"]
