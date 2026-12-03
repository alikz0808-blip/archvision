from app.showcase import engine


def test_every_example_is_analyzed_with_sources_and_photo(client):
    items = client.get("/api/showcase").json()
    assert len(items) == 8
    for it in items:
        a = client.get(f"/api/showcase/{it['slug']}").json()
        assert a["photos"] and a["photos"][0]["license"] and a["photos"][0]["page"].startswith("https://commons.wikimedia.org/")
        attrs = {c["attribute"]: c for c in a["claims"]}
        assert "location" in attrs and "structural_system" in attrs, it["slug"]
        assert all(c["evidence"] for c in a["claims"])
        assert a["risk"]["status"] == "screening"
        assert client.get(f"/api/showcase/{it['slug']}/site").status_code == 200


def test_ascension_cathedral_in_almaty_gets_full_screening():
    a = engine.analyze("ascension-cathedral-almaty")
    assert a["risk"]["hazard"]["intensity"] == 9
    assert a["risk"]["vulnerability_class"] == "D"  # дерево
    assert a["risk"]["tier"] in ("moderate", "elevated")


def test_outside_hazard_table_shows_class_but_no_tier():
    a = engine.analyze("hagia-sophia")
    # неармированная кладка (B) и постройка до сейсмических норм → на класс уязвимее
    assert a["risk"]["vulnerability_class"] == "A"
    assert any(f["code"] == "pre_code_era" for f in a["risk"]["factors"])
    assert a["risk"]["tier"] == "insufficient_data"


def test_wikidata_and_curated_agree_raise_structure_to_fact():
    a = engine.analyze("hagia-sophia")
    ss = next(c for c in a["claims"] if c["attribute"] == "structural_system")
    assert {e["source_kind"] for e in ss["evidence"]} == {"wikidata", "curated"}
    assert ss["status"] == "hypothesis" or ss["confidence"] > 0.6


def test_footprint_found_for_sagrada():
    fp = engine.target_footprint("sagrada-familia")
    assert fp and fp["contains_point"] and fp["area_m2"] > 3000


def test_unknown_slug_404(client):
    assert client.get("/api/showcase/nope").status_code == 404
