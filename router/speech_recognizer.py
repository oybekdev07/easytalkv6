"""O'zbekcha nutqni matnga o'girish (Vosk).

Audio SERVERning mikrofonidan emas, KLIENT yuborgan fayldan olinadi.
Qabul qilinadi: WAV (16-bit PCM). Boshqa format bo'lsa va serverda ffmpeg
o'rnatilgan bo'lsa, avtomatik o'giriladi.
"""
import io
import json
import os
import shutil
import subprocess
import threading
import wave

import numpy as np
from vosk import KaldiRecognizer, Model, SetLogLevel

SetLogLevel(-1)

MODEL_PATH = os.getenv("VOSK_MODEL_PATH", "model/vosk-model-small-uz-0.22")
TARGET_RATE = 16000

_model = None
_lock = threading.Lock()


class SpeechError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


def get_model() -> Model:
    """Model birinchi so'rovda yuklanadi (server model bo'lmasa ham ishga tushadi)."""
    global _model
    with _lock:
        if _model is None:
            if not os.path.isdir(MODEL_PATH):
                raise SpeechError(
                    f"Vosk modeli topilmadi: '{MODEL_PATH}'. README.md dagi ko'rsatmaga qarang.",
                    status=503,
                )
            _model = Model(MODEL_PATH)
    return _model


def create_recognizer() -> KaldiRecognizer:
    """Jonli oqim uchun: har ulanishga alohida recognizer."""
    return KaldiRecognizer(get_model(), TARGET_RATE)


def _read_wav(raw: bytes) -> np.ndarray:
    with wave.open(io.BytesIO(raw), "rb") as wf:
        if wf.getsampwidth() != 2:
            raise SpeechError("Faqat 16-bit WAV qabul qilinadi")
        rate, channels = wf.getframerate(), wf.getnchannels()
        samples = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1).astype(np.int16)
    if rate != TARGET_RATE and len(samples):
        n_out = int(len(samples) * TARGET_RATE / rate)
        x_old = np.linspace(0, 1, num=len(samples), endpoint=False)
        x_new = np.linspace(0, 1, num=n_out, endpoint=False)
        samples = np.interp(x_new, x_old, samples).astype(np.int16)
    return samples


def _convert_with_ffmpeg(raw: bytes) -> np.ndarray:
    if not shutil.which("ffmpeg"):
        raise SpeechError(
            "Audio WAV emas va serverda ffmpeg o'rnatilmagan. WAV (16 kHz, mono) yuboring.",
            status=415,
        )
    proc = subprocess.run(
        ["ffmpeg", "-i", "pipe:0", "-f", "s16le", "-ac", "1", "-ar", str(TARGET_RATE), "pipe:1"],
        input=raw,
        capture_output=True,
    )
    if proc.returncode != 0 or not proc.stdout:
        raise SpeechError("Audio faylni o'qib bo'lmadi", status=415)
    return np.frombuffer(proc.stdout, dtype=np.int16)


def recognize_from_audio(raw: bytes) -> str:
    if not raw:
        raise SpeechError("Bo'sh fayl")
    model = get_model()
    try:
        samples = _read_wav(raw)
    except (wave.Error, EOFError):
        samples = _convert_with_ffmpeg(raw)

    recognizer = KaldiRecognizer(model, TARGET_RATE)
    data = samples.tobytes()
    step = 8000  # 4000 ta sample
    for i in range(0, len(data), step):
        recognizer.AcceptWaveform(data[i : i + step])
    return json.loads(recognizer.FinalResult()).get("text", "")
