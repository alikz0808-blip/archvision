"""Каталог из БД: публичные страницы, админка, модерация, коллекции, экспорт, ML."""
import pytest

from tests.test_api_flow import auth

SYN = [  # синтетические объекты для обучения модели (по 4 на группу)
    ("masonry_unreinforced", 1250, 40, ["камень"], "religious", 48.0),
    ("masonry_unreinforced", 1400, 60, ["кирпич"], "religious", 45.0),
    ("masonry_unreinforced", 1600, 30, ["камень", "кирпич"], "public", 41.0),
    ("masonry_unreinforced", 1100, 25, ["камень"], "religious", 51.0),
    ("rc_frame", 1965, 80, ["железобетон"], "office", 40.0),
    ("rc_wall", 1975, 300, ["железобетон"], "public", 43.0),
    ("rc_shell", 1960, 35, ["бетон"], "public", 25.0),
    ("rc_frame", 1985, 120, ["бетон", "стекло"], "residential_multi", 3.0),
    ("steel_frame", 1931, 380, ["сталь", "стекло"], "office", 40.7),
    ("steel_frame", 1889, 300, ["железо"], "public", 48.8),
    ("steel_frame", 2004, 180, ["сталь", "стекло"], "office", 51.5),
    ("steel_frame", 1958, 157, ["сталь"], "office", 40.7),
    ("timber", 1714, 37, ["древесина"], "religious", 62.0),
    ("timber", 700, 32, ["древесина"], "religious", 34.6),
    ("timber", 1180, 25, ["древесина"], "religious", 61.0),
    ("timber", 1907, 50, ["древесина"], "religious", 43.2),
]


@pytest.fixture(scope="module")
def admin(client):
    return auth(client, "admin@example.com", "student")  # email из ARCHVISION_ADMIN_EMAILS → роль admin


def test_admin_email_gets_admin_role(client, admin):
    me = client.get("/api/me", headers=admin).json()
    assert me["role"] == "admin" and "catalog_edit" in me["permissions"]


def test_public_catalog_filters_and_facets(client):
    r = client.get("/api/catalog").json()
    assert r["total"] >= 8 and r["count"] == r["total"]
    assert any(c == "Казахстан" for c, _ in r["facets"]["countries"])
    kz = client.get("/api/catalog", params={"country": "Казахстан"}).json()
    assert kz["count"] >= 2 and all(i["country"] == "Казахстан" for i in kz["items"])
    q = client.get("/api/catalog", params={"q": "гауди"}).json()
    assert [i["slug"] for i in q["items"]] == ["sagrada-familia"]
    timber = client.get("/api/catalog", params={"structure": "timber"}).json()
    assert any(i["slug"] == "ascension-cathedral-almaty" for i in timber["items"])
    by_year = client.get("/api/catalog", params={"sort": "year"}).json()["items"]
    years = [i["year"] for i in by_year if i["year"]]
    assert years == sorted(years)


def test_object_page_site_pdf_and_lists(client):
    a = client.get("/api/catalog/hagia-sophia").json()
    assert a["photos"] and a["risk"]["status"] == "screening" and a["architects"]
    assert client.get("/api/catalog/hagia-sophia/site").status_code == 200
    pdf = client.get("/api/catalog/hagia-sophia/report.pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    assert len(client.get("/api/catalog/map").json()) >= 8
    tl = client.get("/api/catalog/timeline").json()
    assert tl[0]["year"] <= tl[-1]["year"]
    st = client.get("/api/catalog/stats").json()
    assert st["objects"] >= 8 and 0 < st["facts_share"] <= 1
    cmp_ = client.get("/api/compare", params={"slugs": "hagia-sophia,burj-khalifa"}).json()
    assert [c["slug"] for c in cmp_] == ["hagia-sophia", "burj-khalifa"]
    csv = client.get("/api/catalog/export.csv", params={"country": "Казахстан"})
    assert csv.status_code == 200 and "Байтерек" in csv.text
    assert any(a["name"] == "Антонио Гауди" for a in client.get("/api/architects").json())
    assert client.get("/api/catalog/nope").status_code == 404


def test_roles_protect_admin(client):
    st = auth(client, "plain-student@example.com", "student")
    assert client.get("/api/admin/objects", headers=st).status_code == 403
    assert client.post("/api/ml/train", headers=st).status_code == 403
    assert client.get("/api/admin/objects").status_code == 401


def test_admin_crud_draft_publish_audit(client, admin):
    body = {"name_ru": "Тестовая башня", "name_en": "Test Tower", "coords": {"lat": 43.25, "lon": 76.95},
            "architects": ["Иван Петров"], "styles": ["модернизм"], "year": 1980, "height_m": 60,
            "structural_system": "rc_frame", "status": "draft", "fetch_site_plan": True}
    r = client.post("/api/admin/objects", headers=admin, json=body)
    assert r.status_code == 200, r.text
    oid, slug = r.json()["id"], r.json()["slug"]
    assert "не загружен" in r.json()["site"]  # офлайн — генплан не скачивается, но объект создан
    assert client.get(f"/api/catalog/{slug}").status_code == 404  # черновик скрыт от публики
    assert client.put(f"/api/admin/objects/{oid}", headers=admin, json={"changes": {"floors": 18, "city": "Алматы"}}).status_code == 200
    assert client.put(f"/api/admin/objects/{oid}", headers=admin, json={"changes": {"structural_system": "magic"}}).status_code == 422
    assert client.post(f"/api/admin/objects/{oid}/photos", headers=admin,
                       json={"url": "https://upload.wikimedia.org/x.jpg", "author": "Тест", "license": "CC0"}).status_code == 200
    client.post(f"/api/admin/objects/{oid}/status/published", headers=admin)
    pub = client.get(f"/api/catalog/{slug}").json()
    assert pub["floors"] == 18 and pub["photos"][0]["author"] == "Тест"
    # сейсмозона: Алматы 9 баллов → полный скрининг
    assert pub["risk"]["hazard"]["intensity"] == 9 and pub["risk"]["vulnerability_class"] in "BC"  # 1980 г., 18 эт.: ж/б каркас на границе B/C
    actions = [x["action"] for x in client.get("/api/admin/audit", headers=admin).json()]
    assert {"create", "update", "add_photo", "publish"} <= set(actions)
    assert client.delete(f"/api/admin/objects/{oid}", headers=admin).status_code == 204
    assert client.get(f"/api/catalog/{slug}").status_code == 404


def test_suggestion_moderation_flow(client, admin):
    st = auth(client, "sugg-student@example.com", "student")
    r = client.post("/api/catalog/bayterek/suggestions", headers=st,
                    json={"field": "floors", "value": 3, "comment": "смотровая на 3 уровнях"})
    assert r.status_code == 200
    queue = client.get("/api/admin/suggestions", headers=admin).json()
    sid = next(s["id"] for s in queue if s["slug"] == "bayterek")
    assert client.post(f"/api/admin/suggestions/{sid}/approve", headers=admin, json={"comment": "ок"}).json()["status"] == "approved"
    assert client.get("/api/catalog/bayterek").json()["floors"] == 3
    mine = client.get("/api/me/suggestions", headers=st).json()
    assert mine[0]["status"] == "approved"
    bad = client.post("/api/catalog/bayterek/suggestions", headers=st, json={"field": "slug", "value": "x"})
    assert bad.status_code == 422


def test_collections(client):
    u = auth(client, "coll@example.com", "student")
    c = client.post("/api/collections", headers=u, json={"title": "Сейсмика", "is_public": True}).json()
    client.put(f"/api/collections/{c['id']}/items/hagia-sophia", headers=u)
    client.put(f"/api/collections/{c['id']}/items/ascension-cathedral-almaty", headers=u)
    got = client.get(f"/api/collections/{c['id']}").json()  # публичная — видна без входа
    assert [i["slug"] for i in got["items"]] == ["hagia-sophia", "ascension-cathedral-almaty"]
    client.delete(f"/api/collections/{c['id']}/items/hagia-sophia", headers=u)
    assert client.get(f"/api/collections/{c['id']}", headers=u).json()["count"] == 1
    other = auth(client, "coll2@example.com", "student")
    assert client.delete(f"/api/collections/{c['id']}", headers=other).status_code == 404
    assert client.delete(f"/api/collections/{c['id']}", headers=u).status_code == 204


def test_zones_and_users_admin(client, admin):
    # Шартр не входит в демо-зоны: без зоны риска нет, с тестовой зоной — появляется
    assert client.get("/api/catalog/notre-dame-de-chartres").json()["risk"]["tier"] == "insufficient_data"
    z = client.post("/api/admin/zones", headers=admin, json={"place": "Шартр (тест)", "lat": 48.45, "lon": 1.49,
                                                              "radius_km": 30, "intensity": 9, "source_code": "editor"}).json()
    a = client.get("/api/catalog/notre-dame-de-chartres").json()
    assert a["risk"]["hazard"]["intensity"] == 9 and a["risk"]["tier"] != "insufficient_data"
    client.delete(f"/api/admin/zones/{z['id']}", headers=admin)
    assert client.get("/api/catalog/notre-dame-de-chartres").json()["risk"]["tier"] == "insufficient_data"
    users = client.get("/api/admin/users", headers=admin).json()
    uid = next(u["id"] for u in users if u["email"] == "plain-student@example.com")
    assert client.put(f"/api/admin/users/{uid}/role", headers=admin, json={"role": "editor"}).status_code == 200
    me_id = next(u["id"] for u in users if u["email"] == "admin@example.com")
    assert client.put(f"/api/admin/users/{me_id}/role", headers=admin, json={"role": "student"}).status_code == 409


def test_ml_train_predict_and_object_integration(client, admin):
    for i, (sysname, year, h, mats, btype, lat) in enumerate(SYN):
        r = client.post("/api/admin/objects", headers=admin, json={
            "name_ru": f"Синтетический объект {i}", "coords": {"lat": lat, "lon": 10.0 + i}, "year": year, "height_m": h,
            "materials": mats, "building_type": btype, "structural_system": sysname, "status": "published",
            "fetch_site_plan": False})
        assert r.status_code == 200, r.text
    st = client.get("/api/ml/status").json()
    assert st["available_samples"] >= 12
    m = client.post("/api/ml/train", headers=admin).json()
    met = m["metrics"]
    assert set(met["classes"]) == {"masonry", "concrete", "steel", "timber"}
    assert 0 <= met["logreg"]["accuracy"] <= 1 and len(met["logreg"]["confusion"]) == 4
    assert met["logreg"]["accuracy"] >= met["baseline"]["accuracy"]  # модель лучше «всегда самый частый класс»
    assert [c["key"] for c in met["comparison"]] == ["logreg", "knn", "tree", "mlp", "baseline"]
    assert all(0 <= c["accuracy"] <= 1 for c in met["comparison"])
    assert "question" in met["tree_structure"] and met["tree_depth"] <= 4 and met["mlp_loss_history"]
    assert m["predictions"] and m["active"]
    p = client.post("/api/ml/predict", json={"year": 1300, "height_m": 45, "materials": ["камень"],
                                             "building_type": "religious", "lat": 48}).json()
    assert p["group"] == "masonry" and abs(sum(p["probabilities"].values()) - 1) < 0.01
    assert p["contributions"] and len(p["similar"]) == 5
    assert p["tree_group"] in p["tree_probabilities"] and p["tree_path"] and p["mlp_group"] in p["mlp_probabilities"]
    a = client.get("/api/catalog/ascension-cathedral-almaty").json()
    assert a["ml"]["out_of_fold"] is True and a["ml"]["truth"] == "timber"
    assert len(a["similar"]) >= 1
    assert any(e["source_kind"] == "ml_model" for c in a["claims"] if c["attribute"] == "structural_system" for e in c["evidence"])
    v1 = m["id"]
    m2 = client.post("/api/ml/train", headers=admin).json()
    assert m2["version"] == m["version"] + 1
    assert client.post(f"/api/ml/models/{v1}/activate", headers=admin).status_code == 200
    assert client.get("/api/ml/status").json()["active"]["id"] == v1


def test_unsupervised_clusters(client):
    r = client.get("/api/ml/clusters").json()
    assert r["k"] == r["default_k"] and len(r["clusters"]) == r["k"]
    assert sum(c["size"] for c in r["clusters"]) == len(r["points"]) >= 8
    assert -1 <= r["silhouette"] <= 1 and 0 <= r["purity"] <= 1 and len(r["explained"]) == 2
    r3 = client.get("/api/ml/clusters", params={"k": 3}).json()
    assert r3["k"] == 3 and {p["cluster"] for p in r3["points"]} <= {0, 1, 2}


def test_active_learning_and_learning_curve(client):
    al = client.get("/api/ml/active-learning").json()
    assert "unlabeled" in al and "disputes" in al and al["history"]
    for d in al["disputes"]:
        assert d["label"] != d["predicted"] and 0 <= d["agree"] <= 3
    lc = client.get("/api/ml/learning-curve").json()
    pts = lc["points"]
    assert pts and pts[-1]["n"] == lc["total"] and all(0 <= p["logreg"] <= 1 for p in pts)


def test_data_fix_replaces_wrong_architect(client):
    """КТ4: в Wikidata архитектором Байтерека записан Норман Фостер — исправление снимает ошибку и в заполненной базе."""
    from app.catalog_models import Architect, CatalogObject
    from app.catalog_service import apply_data_fixes, get_or_create
    from app.db import SessionLocal
    from sqlalchemy import select
    with SessionLocal() as db:
        o = db.scalar(select(CatalogObject).where(CatalogObject.slug == "bayterek"))
        o.architects = [get_or_create(db, Architect, "Норман Фостер")]  # как было в базе до исправления
        db.commit()
        assert apply_data_fixes(db) == 1
        assert apply_data_fixes(db) == 0  # повторный запуск ничего не меняет
        db.refresh(o)
        assert [a.name for a in o.architects][0] == "Акмурза Рустембеков"
        assert "Норман Фостер" not in [a.name for a in o.architects]
    names = [a["name"] for a in client.get("/api/catalog/bayterek").json()["architects"]]
    assert "Норман Фостер" not in names and "Акмурза Рустембеков" in names


def test_petronas_height_fix(client):
    o = client.get("/api/catalog/petronas-towers").json()
    assert 400 < o["height_m"] < 460


def test_completion_years(client):
    for slug, year in (("atomium", 1958), ("burj-khalifa", 2010), ("eiffel-tower", 1889), ("willis-tower", 1973),
                       ("petronas-towers", 1998), ("ostankino-tower", 1967), ("solomon-r-guggenheim-museum", 1959)):
        o = client.get(f"/api/catalog/{slug}").json()
        assert o["year"] == year, slug
        assert next(c for c in o["claims"] if c["attribute"] == "year_built")["value"] == year, slug
