"""«Спросить ИИ»: без ключа отвечает локально по данным разбора, с ограничением частоты."""
from app import ask
from app.routers import catalog as catalog_router


def test_local_answers_use_object_data(client):
    slug = client.get("/api/catalog").json()["items"][0]["slug"]
    info = client.get(f"/api/catalog/{slug}/ask").json()
    assert info["mode"] == "local" and info["suggestions"]
    a = client.get(f"/api/catalog/{slug}").json()
    r = client.post(f"/api/catalog/{slug}/ask", json={"question": "Кто архитектор?"}).json()
    assert r["mode"] == "local"
    if a["architects"]:
        assert a["architects"][0]["name"] in r["answer"]
    r = client.post(f"/api/catalog/{slug}/ask", json={"question": "Насколько опасно землетрясение?"}).json()
    assert "скрининг" in r["answer"].lower()


def test_topics():
    assert {"material", "size"} <= set(ask._topics("Из чего сделано и какая высота?"))
    assert ask._topics("привет") == ["history"]


def test_ask_validation_and_rate_limit(client):
    slug = client.get("/api/catalog").json()["items"][0]["slug"]
    assert client.post(f"/api/catalog/{slug}/ask", json={"question": "x"}).status_code == 422
    assert client.post("/api/catalog/no-such-object/ask", json={"question": "Кто архитектор?"}).status_code == 404
    catalog_router._ask_hits.clear()
    codes = [client.post(f"/api/catalog/{slug}/ask", json={"question": "Год постройки?"}).status_code for _ in range(14)]
    assert codes[:12] == [200] * 12 and codes[-1] == 429
    catalog_router._ask_hits.clear()
