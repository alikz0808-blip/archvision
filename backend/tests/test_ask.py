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
    assert ask._topics("Расскажи кратко историю") == ["history"]
    # вопросы не о здании — тем нет; короткие ключи не срабатывают внутри слов
    for q in ("как приготовить борщ", "кто такой бэтмен", "какая сегодня погода", "привет"):
        assert ask._topics(q) == [], q
    assert "year" in ask._topics("В каком году построено?")


def test_off_topic_is_politely_refused(client):
    slug = client.get("/api/catalog").json()["items"][0]["slug"]
    name = client.get(f"/api/catalog/{slug}").json()["name_ru"]
    catalog_router._ask_hits.clear()
    for q in ("как приготовить борщ", "кто такой бэтмен"):
        r = client.post(f"/api/catalog/{slug}/ask", json={"question": q}).json()
        assert r["mode"] == "off_topic" and "не отвечу" in r["answer"] and name in r["answer"]
    # вопрос без ключевых слов, но о самом здании — отвечаем по данным, а не отказываем
    r = client.post(f"/api/catalog/{slug}/ask", json={"question": "Почему у этого здания такая судьба?"}).json()
    assert r["mode"] == "local"
    r = client.post(f"/api/catalog/{slug}/ask", json={"question": f"Чем знаменит {name}?"}).json()
    assert r["mode"] == "local"
    r = client.post(f"/api/catalog/{slug}/ask", json={"question": "Привет!"}).json()
    assert r["answer"].startswith("Здравствуйте")
    r = client.post(f"/api/catalog/{slug}/ask", json={"question": "спасибо"}).json()
    assert r["answer"].startswith("Пожалуйста")
    catalog_router._ask_hits.clear()


def test_ask_validation_and_rate_limit(client):
    slug = client.get("/api/catalog").json()["items"][0]["slug"]
    assert client.post(f"/api/catalog/{slug}/ask", json={"question": "x"}).status_code == 422
    assert client.post("/api/catalog/no-such-object/ask", json={"question": "Кто архитектор?"}).status_code == 404
    catalog_router._ask_hits.clear()
    codes = [client.post(f"/api/catalog/{slug}/ask", json={"question": "Год постройки?"}).status_code for _ in range(14)]
    assert codes[:12] == [200] * 12 and codes[-1] == 429
    catalog_router._ask_hits.clear()
