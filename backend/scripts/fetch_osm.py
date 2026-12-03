"""Скачивает окружение примеров из основного API OpenStreetMap для генпланов.

Запуск: backend\\.venv\\Scripts\\python.exe backend\\scripts\\fetch_osm.py [slug ...]
Результат: backend/app/showcase/osm/<slug>.json (данные © участники OpenStreetMap, ODbL).
"""
from __future__ import annotations

import json
import math
import re
import sys
import time
from datetime import date
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1] / "app" / "showcase"
HALF_DEG = 0.0022  # ~245 м по широте
SKIP_ROADS = re.compile(r"footway|path|steps|service|cycleway|corridor|track|bridleway|construction|proposed|elevator|platform")
UA = "archvision-ai/0.1 (GASA Vision educational prototype)"


def kind(t: dict | None) -> str | None:
    if not t:
        return None
    if t.get("building"):
        return "building"
    if t.get("highway"):
        return None if SKIP_ROADS.search(t["highway"]) else f"road:{t['highway']}"
    if t.get("natural") == "water" or t.get("waterway"):
        return "water"
    if t.get("leisure") in ("park", "garden") or t.get("landuse") == "grass":
        return "green"
    return None


def fetch(lat: float, lon: float) -> dict:
    dlon = HALF_DEG / math.cos(math.radians(lat))
    box = [lon - dlon, lat - HALF_DEG, lon + dlon, lat + HALF_DEG]
    url = "https://api.openstreetmap.org/api/0.6/map.json"
    r = httpx.get(url, params={"bbox": ",".join(f"{v:.6f}" for v in box)}, headers={"User-Agent": UA}, timeout=60)
    r.raise_for_status()
    els = r.json()["elements"]
    nodes = {e["id"]: (round(e["lat"], 5), round(e["lon"], 5)) for e in els if e["type"] == "node"}
    ways = {e["id"]: e for e in els if e["type"] == "way"}

    def geom(w):
        return [nodes[n] for n in (w or {}).get("nodes", []) if n in nodes]

    def in_box(p):
        return box[0] <= p[1] <= box[2] and box[1] <= p[0] <= box[3]

    def rings(parts: list[list]) -> list[list]:
        """Склеивает отрезки внешней границы мультиполигона в замкнутые кольца."""
        parts = [p[:] for p in parts if len(p) >= 2]
        out = []
        while parts:
            ring = parts.pop(0)
            changed = True
            while ring[0] != ring[-1] and changed:
                changed = False
                for i, p in enumerate(parts):
                    if p[0] == ring[-1]:
                        ring += p[1:]
                    elif p[-1] == ring[-1]:
                        ring += p[::-1][1:]
                    elif p[-1] == ring[0]:
                        ring = p[:-1] + ring
                    elif p[0] == ring[0]:
                        ring = p[::-1][:-1] + ring
                    else:
                        continue
                    parts.pop(i)
                    changed = True
                    break
            out.append(ring)
        return out

    feats = []
    for w in ways.values():
        k = kind(w.get("tags"))
        g = geom(w)
        if k and len(g) >= 2 and any(in_box(p) for p in g):
            t = w["tags"]
            feats.append({"id": f"w{w['id']}", "k": k, "name": t.get("name"), "levels": t.get("building:levels"), "geom": g})
    for rel in (e for e in els if e["type"] == "relation"):
        k = kind(rel.get("tags"))
        if not k or k.startswith("road"):
            continue
        outers = rings([geom(ways.get(m["ref"])) for m in rel["members"] if m["type"] == "way" and m.get("role") != "inner"])
        outers = [g for g in outers if len(g) > 2 and any(in_box(p) for p in g)]
        if not outers or sum(map(len, outers)) > 3000:
            continue
        t = rel["tags"]
        for i, g in enumerate(outers):
            feats.append({"id": f"r{rel['id']}_{i}", "k": k, "name": t.get("name"), "levels": t.get("building:levels"), "geom": g})
    return {"bbox": [round(v, 6) for v in box], "center": [lat, lon], "features": feats,
            "retrieved": date.today().isoformat(), "license": "ODbL, © участники OpenStreetMap"}


def main(slugs: list[str]) -> None:
    objects = json.loads((ROOT / "objects.json").read_text(encoding="utf-8"))
    (ROOT / "osm").mkdir(exist_ok=True)
    for o in objects:
        if slugs and o["slug"] not in slugs:
            continue
        out = ROOT / "osm" / f"{o['slug']}.json"
        try:
            data = fetch(o["coords"]["lat"], o["coords"]["lon"])
        except httpx.HTTPError as e:
            print(f"{o['slug']}: ошибка {e}")
            continue
        out.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(f"{o['slug']}: {len(data['features'])} объектов, {out.stat().st_size // 1024} КБ")
        time.sleep(1.5)  # бережём общий сервис OSM


if __name__ == "__main__":
    main(sys.argv[1:])
