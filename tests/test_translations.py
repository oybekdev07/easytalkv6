PAYLOAD = {"input_text": "salom", "translated_text": "hello", "source_lang": "uz", "target_lang": "en"}


def test_crud_flow(client, user):
    r = client.post("/api/translations/", json={**PAYLOAD, "user_id": user["id"]})
    assert r.status_code == 201
    tid = r.json()["id"]

    assert client.get(f"/api/translations/{tid}").json()["translated_text"] == "hello"
    r = client.put(f"/api/translations/{tid}", json={"translated_text": "hi"})
    assert r.json()["translated_text"] == "hi"
    assert client.get(f"/api/translations/{tid}").json()["translated_text"] == "hi"  # kesh yangilangan

    assert client.delete(f"/api/translations/{tid}").status_code == 200
    assert client.get(f"/api/translations/{tid}").status_code == 404


def test_list_newest_first(client):
    for word in ("bir", "ikki", "uch"):
        client.post("/api/translations/", json={**PAYLOAD, "input_text": word})
    texts = [t["input_text"] for t in client.get("/api/translations/").json()]
    assert texts == ["uch", "ikki", "bir"]


def test_not_found(client):
    assert client.get("/api/translations/9999").status_code == 404
    assert client.put("/api/translations/9999", json={"input_text": "x"}).status_code == 404
    assert client.delete("/api/translations/9999").status_code == 404
