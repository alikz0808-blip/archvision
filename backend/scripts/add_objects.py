r"""Добавляет в каталог (showcase/objects.json + генплан в showcase/osm) здания по списку QID Wikidata.

Запуск: backend\.venv\Scripts\python.exe backend\scripts\add_objects.py
Факты (название, год, высота, архитекторы, материалы, фото) берутся из Wikidata, Википедии и Wikimedia Commons;
несущая система и заметки — редакционная справка GASA Vision (их задаём в списке ниже).
На сайте новые записи попадают в уже заполненную базу при запуске (catalog_service.sync_seed_objects).
"""
import json
import re
import sys
import time
import urllib.parse
from pathlib import Path

import httpx

sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.osm_site import fetch as fetch_site  # noqa: E402

DATA = Path(__file__).resolve().parents[1] / "app" / "showcase"
UA = {"User-Agent": "ArchVision-AI/1.0 (student project; catalog import)"}
WD = "https://www.wikidata.org/w/api.php"
H = httpx.Client(headers=UA, timeout=60, follow_redirects=True)

# (поиск в Wikidata на английском, slug, несущая система, тип здания, пояснение к конструкции, заметки)
NEW = [
    ("Himeji Castle", "himeji-castle", "timber", "military", "Деревянный каркас главной башни на каменном основании",
     ["Главная башня — деревянный каркас на высоком каменном цоколе. Замок пережил землетрясения и бомбардировки 1945 года."]),
    ("Kiyomizu-dera", "kiyomizu-dera", "timber", "religious", "Деревянный каркас какэдзукури на столбах",
     ["Сцена главного зала стоит на деревянных столбах и ригелях, соединённых в замок без гвоздей: каркас гнётся при толчках, но не разрушается."]),
    ("Matsumoto Castle", "matsumoto-castle", "timber", "military", "Деревянный каркас главной башни",
     ["Одна из немногих сохранившихся в оригинале деревянных главных башен (тэнсю) Японии."]),
    ("Tokyo Skytree", "tokyo-skytree", "steel_frame", "public", "Стальной решётчатый каркас с центральной ж/б колонной-гасителем",
     ["Центральная железобетонная колонна (синбасира) отделена от стального каркаса и гасит колебания — приём взят у старинных деревянных пагод."]),
    ("Tokyo Tower", "tokyo-tower", "steel_frame", "public", "Стальная решётчатая башня", []),
    ("Osaka Castle", "osaka-castle", "rc_frame", "military", "Главная башня восстановлена в железобетоне",
     ["Главная башня восстановлена в 1931 году из железобетона — пример замены исторического дерева бетоном."]),
    ("Hiroshima Peace Memorial", "genbaku-dome", "masonry_unreinforced", "public", "Кирпичная кладка со стальным куполом",
     ["Кирпичное здание 1915 года частично уцелело после атомного взрыва 1945 года и сохранено как мемориал."]),
    ("Pagoda of Fogong Temple", "yingxian-wooden-pagoda", "timber", "religious", "Деревянный каркас с кронштейнами доугун",
     ["Самая высокая сохранившаяся деревянная пагода мира (XI век). Пережила несколько сильных землетрясений: узлы доугун без гвоздей работают как демпферы."]),
    ("Hall of Supreme Harmony", "hall-of-supreme-harmony", "timber", "public", "Деревянный каркас с кронштейнами доугун",
     ["Самое большое деревянное здание Запретного города; колонны стоят на каменных базах, не заделанных в основание, и могут смещаться при толчках."]),
    ("Temple of Heaven", "temple-of-heaven", "timber", "religious", "Деревянный каркас (главный зал — круглый)",
     ["Главный зал — Зал молитв об урожае — круглое деревянное здание на трёхъярусной каменной террасе; перестроен после пожара 1889 года."]),
    ("Giant Wild Goose Pagoda", "giant-wild-goose-pagoda", "masonry_unreinforced", "religious", "Неармированная кирпичная кладка",
     ["Кирпичная пагода VII века. Землетрясение 1556 года разрушило её верхние ярусы — типичное поведение неармированной кладки."]),
    ("Shanghai Tower", "shanghai-tower", "rc_wall", "office", "Железобетонное ядро с аутригерами и композитными мегаколоннами",
     ["Ядро из железобетона связано с внешними мегаколоннами аутригерами; на верху — маятниковый гаситель колебаний."]),
    ("CCTV Headquarters", "cctv-headquarters", "steel_frame", "office", "Стальной диагональный каркас (диагрид)", []),
    ("Beijing National Stadium", "beijing-national-stadium", "steel_frame", "public", "Стальная пространственная оболочка", []),
    ("Palace of the Republic Almaty", "palace-of-the-republic-almaty", "rc_frame", "public", "Железобетонный каркас", []),
    ("Almaty Tower", "almaty-tv-tower", "steel_frame", "public", "Стальная решётчатая башня", []),
]
QID_OVERRIDE = {  # slug → QID: проверены вручную, поиск Wikidata при частых запросах возвращает пустой список
    "himeji-castle": "Q188754", "kiyomizu-dera": "Q221716", "matsumoto-castle": "Q739612", "tokyo-skytree": "Q57965",
    "tokyo-tower": "Q183536", "osaka-castle": "Q321242", "genbaku-dome": "Q231140", "yingxian-wooden-pagoda": "Q117697",
    "hall-of-supreme-harmony": "Q3393365", "temple-of-heaven": "Q125445", "giant-wild-goose-pagoda": "Q1047061",
    "shanghai-tower": "Q18547", "cctv-headquarters": "Q754321", "beijing-national-stadium": "Q133525",
    "palace-of-the-republic-almaty": "Q2047375", "almaty-tv-tower": "Q960515",
}


def get_json(url, **kw):
    for attempt in range(6):  # Wikimedia при частых запросах отвечает 429 или пустым телом
        r = H.get(url, **kw)
        if r.status_code == 200 and r.content.strip():
            return r.json()
        time.sleep(3 * (attempt + 1))
    r.raise_for_status()
    return r.json()


def wd(params):
    return get_json(WD, params={**params, "format": "json"})


def search(q):
    hits = wd({"action": "wbsearchentities", "search": q, "language": "en", "limit": 5, "type": "item"}).get("search", [])
    return hits[0]["id"] if hits else None


def labels(ids):
    out = {}
    ids = list(dict.fromkeys(ids))
    for i in range(0, len(ids), 45):
        ents = wd({"action": "wbgetentities", "ids": "|".join(ids[i:i + 45]), "props": "labels", "languages": "ru|en"})["entities"]
        for k, e in ents.items():
            L = e.get("labels", {})
            out[k] = (L.get("ru") or L.get("en") or {}).get("value", k)
    return out


def claims(e, p):
    return [c["mainsnak"].get("datavalue", {}).get("value") for c in e["claims"].get(p, []) if c["mainsnak"].get("datavalue")]


def year_of(e):
    for p in ("P571", "P1619", "P580"):
        for v in claims(e, p):
            m = re.match(r"([+-]\d+)-", v["time"])
            if m:
                return int(m.group(1))
    return None


def qty(e, p):
    for v in claims(e, p):
        try:
            return round(float(v["amount"]), 1)
        except (KeyError, ValueError):
            pass
    return None


def commons(file):
    j = get_json("https://commons.wikimedia.org/w/api.php", params={
        "action": "query", "titles": f"File:{file}", "prop": "imageinfo", "iiprop": "url|size|extmetadata",
        "iiurlwidth": 1920, "format": "json"})
    ii = next(iter(j["query"]["pages"].values()))["imageinfo"][0]
    md = ii.get("extmetadata", {})
    strip = lambda s: re.sub(r"<[^>]+>", "", s or "").strip()
    return {"file": file, "url": ii.get("thumburl") or ii["url"], "page": ii["descriptionurl"],
            "author": strip(md.get("Artist", {}).get("value"))[:200] or None,
            "license": strip(md.get("LicenseShortName", {}).get("value")) or None,
            "license_url": md.get("LicenseUrl", {}).get("value"), "w": ii["width"], "h": ii["height"]}


def ru_extract(title):
    j = get_json(f"https://ru.wikipedia.org/api/rest_v1/page/summary/{urllib.parse.quote(title)}")
    return j.get("extract")


def build(q, slug, system, btype, note, notes):
    qid = QID_OVERRIDE.get(slug) or search(q)
    e = wd({"action": "wbgetentities", "ids": qid, "props": "labels|claims|sitelinks", "languages": "ru|en"})["entities"][qid]
    c = claims(e, "P625")[0]
    refs = {p: [v["id"] for v in claims(e, p)] for p in ("P84", "P149", "P186", "P1435", "P31", "P131", "P17")}
    lab = labels([i for v in refs.values() for i in v])
    ru_title = e.get("sitelinks", {}).get("ruwiki", {}).get("title")
    name_ru = (e["labels"].get("ru") or e["labels"]["en"])["value"]
    img = claims(e, "P18")
    o = {
        "slug": slug, "qid": qid, "status": "published", "name_ru": name_ru, "name_full_ru": name_ru,
        "name_en": e["labels"].get("en", {}).get("value"),
        "city": lab.get(refs["P131"][0]) if refs["P131"] else None, "country": lab.get(refs["P17"][0]) if refs["P17"] else None,
        "coords": {"lat": c["latitude"], "lon": c["longitude"]},
        "wiki_ru": f"https://ru.wikipedia.org/wiki/{urllib.parse.quote(ru_title.replace(' ', '_'))}" if ru_title else None,
        "extract_ru": ru_extract(ru_title) if ru_title else None,
        "architects": [lab[i] for i in refs["P84"]], "styles": [lab[i] for i in refs["P149"]],
        "materials": [lab[i] for i in refs["P186"]], "heritage": [lab[i] for i in refs["P1435"]],
        "instance_of": [lab[i] for i in refs["P31"]], "year": year_of(e), "height_m": qty(e, "P2048"),
        "floors": int(qty(e, "P1101")) if qty(e, "P1101") else None,
        "structural_system": system, "structural_note": note, "building_type": btype, "notes": notes,
        "field_sources": {**{f: "wikidata" for f in ("name_full_ru", "floors", "lat", "materials", "heritage", "height_m",
                                                     "year", "architects", "styles")},
                          "structural_system": "editor", "building_type": "editor"},
        "photos": [commons(img[0])] if img else [], "plan": None,
    }
    try:
        site = fetch_site(o["coords"]["lat"], o["coords"]["lon"])
        (DATA / "osm" / f"{slug}.json").write_text(json.dumps(site, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    except Exception as ex:  # noqa: BLE001
        print(f"  генплан не получен: {ex}")
    return o


rows = json.loads((DATA / "objects.json").read_text(encoding="utf-8"))
have = {r["slug"] for r in rows} | {r["qid"] for r in rows if r.get("qid")}
only = set(sys.argv[1:])
for q, slug, *rest in NEW:
    if (only and slug not in only) or slug in have:
        continue
    o = build(q, slug, *rest)
    if o["qid"] in have:
        print(f"{slug}: {o['qid']} уже есть в каталоге — пропуск")
        continue
    rows.append(o)
    have |= {slug, o["qid"]}
    print(f"{slug}: {o['qid']} {o['name_ru']} · {o['city']}, {o['country']} · {o['year']} · фото: {bool(o['photos'])}", flush=True)
    (DATA / "objects.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")  # сохраняем по одному
    time.sleep(1)
(DATA / "objects.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
print("всего в каталоге:", len(rows))
