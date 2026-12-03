import cv2
import numpy as np
import pytest
from starlette.websockets import WebSocketDisconnect

import router.ws as ws_mod
from tests.conftest import make_wav, needs_model


def _jpeg():
    return cv2.imencode(".jpg", np.full((240, 320, 3), 128, np.uint8))[1].tobytes()


def test_sign_ws_no_hand(client):
    with client.websocket_connect("/ws/sign") as ws:
        for _ in range(2):
            ws.send_bytes(_jpeg())
            msg = ws.receive_json()
            assert msg["hand_found"] is False and msg["stable_sign"] is None


def test_sign_ws_rejects_text_and_garbage(client):
    with client.websocket_connect("/ws/sign") as ws:
        ws.send_text("salom")
        assert "error" in ws.receive_json()
        ws.send_bytes(b"rasm emas")
        assert "error" in ws.receive_json()
        ws.send_bytes(_jpeg())  # ulanish buzilmagan
        assert ws.receive_json()["hand_found"] is False


@needs_model
def test_speech_ws_silence_and_end(client):
    pcm = make_wav(16000, 1)[44:]  # WAV sarlavhasiz xom PCM
    with client.websocket_connect("/ws/speech") as ws:
        ws.send_bytes(pcm[:6400])
        ws.send_text('{"type":"end"}')
        msg = ws.receive_json()
        assert msg == {"type": "final", "text": ""}


@needs_model
def test_speech_ws_unknown_command(client):
    with client.websocket_connect("/ws/speech") as ws:
        ws.send_text('{"type":"nimadir"}')
        assert ws.receive_json()["type"] == "error"


@needs_model
def test_speech_ws_oversized_chunk_closes(client):
    with client.websocket_connect("/ws/speech") as ws:
        ws.send_bytes(b"\x00" * (ws_mod.MAX_AUDIO_CHUNK + 2))
        assert ws.receive_json()["type"] == "error"


def test_ws_foreign_origin_rejected(client):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/sign", headers={"origin": "https://yomon-sayt.example"}) as ws:
            ws.receive_json()


def test_ws_connection_limit_per_ip(client, monkeypatch):
    monkeypatch.setattr(ws_mod, "MAX_PER_IP", 1)
    with client.websocket_connect("/ws/sign"):
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws/sign") as second:
                second.receive_json()
    # birinchisi yopilgach yana ulanish mumkin
    with client.websocket_connect("/ws/sign") as ws:
        ws.send_bytes(_jpeg())
        assert ws.receive_json()["hand_found"] is False
