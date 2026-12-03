"""M3 Знания: ближайший объект Wikidata с координатами (год, этажность, архитектор, стиль, охранный статус)."""
from __future__ import annotations

import httpx

from ..config import settings
from .base import ModuleOutput, Snapshot, describe_http_error, ensure_online, ev

SPARQL = """
SELECT ?item ?itemLabel ?dist ?inception ?floors ?architectLabel ?styleLabel ?heritageLabel WHERE {
  SERVICE wikibase:around {
    ?item wdt:P625 ?loc .
    bd:serviceParam wikibase:center "Point(%(lon)f %(lat)f)"^^geo:wktLiteral .
    bd:serviceParam wikibase:radius "%(radius_km)s" .
    bd:serviceParam wikibase:distance ?dist .
  }
  OPTIONAL { ?item wdt:P571 ?inception . }
  OPTIONAL { ?item wdt:P1101 ?floors . }
  OPTIONAL { ?item wdt:P84 ?architect . }
  OPTIONAL { ?item wdt:P149 ?style . }
  OPTIONAL { ?item wdt:P1435 ?heritage . }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "ru,en,kk". }
}
ORDER BY ?dist
LIMIT 10
"""


def query(client: httpx.Client, lat: float, lon: float, radius_km: float = 0.08) -> tuple[list[dict], str]:
    r = client.get(settings.wikidata_sparql_url,
                   params={"query": SPARQL % {"lat": lat, "lon": lon, "radius_km": radius_km}, "format": "json"},
                   headers={"Accept": "application/sparql-results+json"})
    r.raise_for_status()
    return r.json().get("results", {}).get("bindings", []), str(r.url)


def run(client: httpx.Client, lat: float | None, lon: float | None) -> ModuleOutput:
    if lat is None or lon is None:
        return ModuleOutput(status="skipped", note="Нет координат")
    ensure_online()
    try:
        rows, url = query(client, lat, lon)
    except httpx.HTTPError as e:
        return ModuleOutput(status="failed", note=f"Wikidata {describe_http_error(e)}")

    # интересны только объекты, у которых есть хоть какие-то архитектурные свойства
    useful = [r for r in rows if any(k in r for k in ("inception", "floors", "architectLabel", "styleLabel", "heritageLabel"))]
    if not useful:
        return ModuleOutput(status="done", snapshots=[Snapshot("wikidata", url, {"rows": len(rows)}, "CC0")],
                            note="Рядом нет объекта Wikidata со свойствами здания")
    top_item = useful[0]["item"]["value"]
    item_rows = [r for r in useful if r["item"]["value"] == top_item]
    first = item_rows[0]
    dist_m = float(first.get("dist", {}).get("value", 0)) * 1000
    p_match = max(0.3, 1 - dist_m / 100)
    qid = top_item.rsplit("/", 1)[-1]
    snap = Snapshot("wikidata", url, {"item": qid, "rows": item_rows}, "CC0")
    src = f"Wikidata {qid}, {dist_m:.0f} м"
    out = []

    def first_val(key):
        for r in item_rows:
            if key in r:
                return r[key]["value"]
        return None

    out.append(ev("name", first["itemLabel"]["value"], "wikidata", "M3", 0.9 * p_match, src, 0))
    if inc := first_val("inception"):
        try:
            out.append(ev("year_built", int(inc.lstrip("+")[:4]), "wikidata", "M3", 0.9 * p_match, src, 0))
        except ValueError:
            pass
    if fl := first_val("floors"):
        try:
            out.append(ev("floors", int(float(fl)), "wikidata", "M3", 0.9 * p_match, src, 0))
        except ValueError:
            pass
    for key, attr in (("architectLabel", "architect"), ("styleLabel", "style"), ("heritageLabel", "heritage")):
        if v := first_val(key):
            out.append(ev(attr, v, "wikidata", "M3", 0.85 * p_match, src, 0))
    return ModuleOutput(status="done", data={"qid": qid, "distance_m": round(dist_m, 1)}, evidence=out, snapshots=[snap])
