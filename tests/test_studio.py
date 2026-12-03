import pytest

from router import signs
from sign_lang import dataset
from sign_lang.text import LABELS
from sign_lang.wordlist import all_words

KEY = {"X-Admin-Key": "sir"}
WEBM = b"\x1aE\xdf\xa3" + b"\x00" * 64
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64


@pytest.fixture
def admin(monkeypatch, tmp_path):
    monkeypatch.setenv("ADMIN_KEY", "sir")
    monkeypatch.setattr(signs, "MEDIA_DIR", str(tmp_path))
    dataset.clear_user_samples()
    yield tmp_path
    dataset.clear_user_samples()


def test_wordlist_has_no_duplicates_and_reports_status(client, admin):
    words = [w["word"] for w in all_words()]
    assert len(words) == len(set(words)) >= 50
    j = client.get("/api/signs/wordlist").json()
    assert j["total"] == len(words) and j["have"] == 0
    (admin / "words").mkdir()
    (admin / "words" / "salom.webm").write_bytes(WEBM)
    j = client.get("/api/signs/wordlist").json()
    assert j["have"] == 1 and next(w for w in j["words"] if w["word"] == "salom")["type"] == "video"


def test_write_endpoints_need_admin(client, monkeypatch):
    monkeypatch.delenv("ADMIN_KEY", raising=False)  # TestClient "testclient" hostidan: ruxsat yo'q
    assert client.post("/api/signs/words/salom", files={"file": ("a.webm", WEBM)}).status_code == 403
    assert client.delete("/api/signs/samples").status_code == 403
    monkeypatch.setenv("ADMIN_KEY", "sir")
    assert client.delete("/api/signs/samples", headers={"X-Admin-Key": "noto'g'ri"}).status_code == 403
    assert client.delete("/api/signs/samples", headers=KEY).status_code == 200


def test_upload_word_replaces_and_is_served(client, admin):
    r = client.post("/api/signs/words/Yo'q", headers=KEY, files={"file": ("a.webm", WEBM)})
    assert r.status_code == 200 and r.json()["url"].endswith("/words/yoq.webm")
    r = client.post("/api/signs/words/yo'q", headers=KEY, files={"file": ("a.mp4", MP4)})
    assert r.json()["url"].endswith("/words/yoq.mp4")
    assert [p.name for p in (admin / "words").iterdir()] == ["yoq.mp4"]  # eskisi almashtirildi
    j = client.get("/api/signs/lookup", params={"text": "yo'q"}).json()
    assert j["items"][0]["type"] == "video" and j["found"] == 1
    assert client.delete("/api/signs/words/yoq", headers=KEY).status_code == 200
    assert client.delete("/api/signs/words/yoq", headers=KEY).status_code == 404


def test_upload_word_validation(client, admin):
    bad = client.post("/api/signs/words/salom", headers=KEY, files={"file": ("a.webm", b"matn, video emas")})
    assert bad.status_code == 415
    assert client.post("/api/signs/words/!!!", headers=KEY, files={"file": ("a.webm", WEBM)}).status_code == 400


def _points(offset=0.0):
    X, _ = dataset.load()
    return [(float(X[0][2 * k]) + offset, float(X[0][2 * k + 1]) + offset) for k in range(21)]


def test_add_sample_endpoint_and_model_uses_it(client, admin, monkeypatch):
    import router.sign_recognizer as sr

    monkeypatch.setattr(sr, "extract_landmarks", lambda raw: _points())
    r = client.post("/api/signs/samples", headers=KEY, data={"label": "G'"}, files={"file": ("f.jpg", b"x")})
    assert r.status_code == 200 and r.json()["total"] == 1
    assert client.get("/api/signs/samples").json()["counts"] == {"G'": 1}
    # model o'zgargan ma'lumot bilan qayta o'qitiladi va ishlaydi
    assert dataset.predict_letter(_points()) is not None
    assert client.delete("/api/signs/samples", headers=KEY).status_code == 200
    assert client.get("/api/signs/samples").json()["total"] == 0


def test_add_sample_no_hand_and_bad_label(client, admin, monkeypatch):
    import router.sign_recognizer as sr

    monkeypatch.setattr(sr, "extract_landmarks", lambda raw: None)
    r = client.post("/api/signs/samples", headers=KEY, data={"label": "A"}, files={"file": ("f.jpg", b"x")})
    assert r.status_code == 422
    r = client.post("/api/signs/samples", headers=KEY, data={"label": "Sh"}, files={"file": ("f.jpg", b"x")})
    assert r.status_code == 400


def test_user_samples_survive_corrupt_lines(admin):
    dataset.add_user_sample(0, _points())
    with open(dataset.user_file(), "a", encoding="utf-8") as f:
        f.write("buzilgan qator\n")
    assert dataset.user_sample_counts() == {LABELS[0]: 1}
    with pytest.raises(ValueError):
        dataset.add_user_sample(99, _points())
