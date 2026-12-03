import io

from PIL import Image


def jpeg_with_gps(lat=43.2381, lon=76.8892) -> bytes:
    img = Image.new("RGB", (1200, 900), (180, 170, 160))
    exif = Image.Exif()
    gps = exif.get_ifd(0x8825)

    def dms(x):
        d = int(x)
        m = int((x - d) * 60)
        s = round(((x - d) * 60 - m) * 60, 4)
        return (float(d), float(m), float(s))

    gps[1], gps[2], gps[3], gps[4] = "N", dms(lat), "E", dms(lon)
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif)
    return buf.getvalue()


def auth(client, email, role):
    r = client.post("/api/auth/register", json={"email": email, "name": "Тест", "password": "password123", "role": role})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_full_mvp_flow(client):
    h = auth(client, "arch@example.com", "architect")
    r = client.post("/api/buildings", headers=h, data={"title": "Жилой дом", "mode": "deep"},
                    files={"photo": ("house.jpg", jpeg_with_gps(), "image/jpeg")})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["latest_run"]["version"] == 1

    run1 = client.get(f"/api/runs/{b['latest_run']['id']}", headers=h).json()
    assert run1["status"] == "done", run1
    by_attr = {c["attribute"]: c for c in run1["claims"]}
    assert by_attr["location"]["status"] == "fact"           # EXIF GPS, r = 0.9
    assert by_attr["seismic_intensity"]["value"] == 9        # демо-точка Алматы
    assert by_attr["seismic_intensity"]["status"] == "hypothesis"  # демо-таблица честно слабее карты
    assert run1["risk"]["tier"] == "insufficient_data"       # без несущей системы класс не выводится
    modules = {m["module"]: m["status"] for m in run1["modules"]}
    assert modules["M1"] == "skipped" and modules["M2"] == "skipped"  # нет ключа / офлайн

    # Архитектор указывает несущую систему → новая версия, M0 берётся из кеша
    r = client.post(f"/api/buildings/{b['id']}/assertions", headers=h,
                    json={"attribute": "structural_system", "value": "rc_frame", "comment": "по проекту"})
    assert r.status_code == 200, r.text
    run2 = client.get(f"/api/runs/{r.json()['run_id']}", headers=h).json()
    assert run2["version"] == 2 and run2["status"] == "done"
    assert {m["module"]: m["status"] for m in run2["modules"]}["M0"] == "cached"
    ss = next(c for c in run2["claims"] if c["attribute"] == "structural_system")
    assert ss["value"] == "rc_frame" and ss["confidence"] == 0.6
    assert run2["risk"]["vulnerability_class"] == "C" and run2["risk"]["tier"] != "insufficient_data"
    assert run2["overall_confidence"] > run1["overall_confidence"]

    diff = client.get(f"/api/runs/{run1['id']}/diff", params={"to": run2["id"]}, headers=h).json()
    assert any(row["attribute"] == "structural_system" and row["from"] is None for row in diff["changes"])

    pdf = client.get(f"/api/runs/{run2['id']}/report.pdf", headers=h)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"

    assert client.put(f"/api/buildings/{b['id']}/favorite", headers=h).status_code == 204
    assert client.get("/api/buildings", headers=h).json()[0]["favorite"] is True


def test_roles_and_ownership(client):
    owner = auth(client, "owner@example.com", "architect")
    student = auth(client, "student@example.com", "student")
    b = client.post("/api/buildings", headers=owner, data={"title": "Школа"},
                    files={"photo": ("s.jpg", jpeg_with_gps(), "image/jpeg")}).json()
    assert client.get(f"/api/buildings/{b['id']}", headers=student).status_code == 404

    sb = client.post("/api/buildings", headers=student, files={"photo": ("s.jpg", jpeg_with_gps(), "image/jpeg")}).json()
    r = client.post(f"/api/buildings/{sb['id']}/assertions", headers=student,
                    json={"attribute": "structural_system", "value": "rc_frame"})
    assert r.status_code == 403


def test_validation(client):
    h = auth(client, "val@example.com", "architect")
    r = client.post("/api/buildings", headers=h, files={"photo": ("x.txt", b"hello", "text/plain")})
    assert r.status_code == 415
    assert client.get("/api/buildings").status_code == 401
    assert client.post("/api/auth/login", json={"email": "val@example.com", "password": "wrongpass1"}).status_code == 401
