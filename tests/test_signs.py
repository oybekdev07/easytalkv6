import io
import os

import numpy as np
from PIL import Image

from router import signs
from sign_lang import dataset
from sign_lang.text import LABELS, letters_of, split_words, word_slug


# ---------------------------------------------------------------- matn -> harflar
def test_letters_of_uzbek_digraphs():
    assert letters_of("o'zbek") == ["O'", "Z", "B", "E", "K"]
    assert letters_of("yoʻq") == ["Y", "O'", "Q"]          # boshqa apostrof
    assert letters_of("g’isht") == ["G'", "I", "S", "H", "T"]
    assert letters_of("salom 123!") == ["S", "A", "L", "O", "M"]


def test_split_words_and_slug():
    assert split_words("  Salom,   Yo'q! ") == ["salom", "yo'q"]
    assert word_slug("Yo'q") == "yoq"
    assert word_slug("!!!") == ""


# ---------------------------------------------------------------- ma'lumot va model
def test_dataset_shape_and_labels():
    X, y = dataset.load()
    assert X.shape == (2800, 42) and len(LABELS) == 28
    assert set(y.tolist()) == set(range(28))


def test_classifier_recognizes_training_samples():
    X, y = dataset.load()
    ok = 0
    idx = list(range(0, 2800, 200))  # har sinfdan bittadan namuna
    for i in idx:
        pts = [(float(X[i][2 * k]), float(X[i][2 * k + 1])) for k in range(21)]
        letter, conf = dataset.predict_letter(pts)
        ok += letter == LABELS[int(y[i])]
        assert 0 <= conf <= 1
    assert ok >= len(idx) - 1


def test_predict_letter_rejects_wrong_point_count():
    assert dataset.predict_letter([(0.1, 0.1)] * 5) is None


# ---------------------------------------------------------------- API
def test_alphabet_endpoint_and_files(client):
    r = client.get("/api/signs/alphabet")
    assert r.status_code == 200
    letters = r.json()["letters"]
    assert len(letters) == 28
    for item in (letters[0], letters[26], letters[27]):  # A, G', O'
        for key in ("image", "gif"):
            assert client.get(item[key]).status_code == 200, item[key]
    assert letters[26]["letter"] == "G'" and letters[26]["image"].endswith("/G_.png")


def test_lookup_falls_back_to_spelling(client):
    j = client.get("/api/signs/lookup", params={"text": "Salom, o'zbek"}).json()
    assert [i["word"] for i in j["items"]] == ["salom", "o'zbek"]
    assert all(i["type"] == "spelling" for i in j["items"]) and j["found"] == 0
    assert [x["letter"] for x in j["items"][1]["letters"]] == ["O'", "Z", "B", "E", "K"]


def test_lookup_uses_word_video_and_gif(client, tmp_path, monkeypatch):
    words = tmp_path / "words"
    words.mkdir()
    (words / "yoq.mp4").write_bytes(b"x")
    (words / "salom.gif").write_bytes(b"x")
    (words / "salom.mp4").write_bytes(b"x")  # mp4 gifdan ustun
    monkeypatch.setattr(signs, "MEDIA_DIR", str(tmp_path))
    j = client.get("/api/signs/lookup", params={"text": "salom yo'q bir"}).json()
    by = {i["word"]: i for i in j["items"]}
    assert by["salom"]["type"] == "video" and by["salom"]["url"].endswith("/words/salom.mp4")
    assert by["yo'q"]["url"].endswith("/words/yoq.mp4")
    assert by["bir"]["type"] == "spelling" and j["found"] == 2
    names = [w["word"] for w in client.get("/api/signs/words").json()["words"]]
    assert names == ["salom", "yoq"]


def test_lookup_validation(client):
    assert client.get("/api/signs/lookup", params={"text": ""}).status_code == 422
    assert client.get("/api/signs/lookup", params={"text": "a" * 201}).status_code == 422


def test_spell_gif_and_cache(client):
    r1 = client.get("/api/signs/spell.gif", params={"text": "salom"})
    assert r1.status_code == 200 and r1.headers["content-type"] == "image/gif"
    assert r1.headers["x-cache"] == "MISS"
    img = Image.open(io.BytesIO(r1.content))
    assert img.format == "GIF" and img.n_frames >= 5 * 3  # bir xil kadrlar GIFda birlashadi
    assert client.get("/api/signs/spell.gif", params={"text": "SALOM"}).headers["x-cache"] == "HIT"


def test_spell_gif_rejects_no_letters_and_long_text(client):
    assert client.get("/api/signs/spell.gif", params={"text": "123"}).status_code == 400
    assert client.get("/api/signs/spell.gif", params={"text": "a" * 41}).status_code == 422


def test_media_dir_has_all_letters():
    for label in LABELS:
        slug = label.replace("'", "_")
        for ext in ("png", "gif"):
            assert os.path.isfile(os.path.join(signs.MEDIA_DIR, "letters", f"{slug}.{ext}")), slug


def test_prototype_is_normalized():
    p = dataset.prototype(0)
    assert p.shape == (21, 2) and np.isfinite(p).all() and 0 <= p.min() and p.max() <= 1.0001
