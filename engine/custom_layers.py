"""
GeoPath Engine — Kullanıcının Yüklediği CBS Katmanları
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
GeoJSON / KML / KMZ dosyalarını okur, her öğeyi özniteliklerine bakarak sınıflandırır
ve analiz katmanlarına işler:

  sit / koruma / askeri / stratejik → yasak bölge (güzergâh giremez)
  fay                              → sismik risk (hat boyunca tampon)
  heyelan                          → zemin riski
  enerji hattı / boru hattı        → yerleşim-altyapı maliyeti
  diğer poligonlar                 → yerleşim-altyapı maliyeti
"""
import json
import os
import re
import xml.etree.ElementTree as ET
import zipfile

import numpy as np

from engine.geo import cell_size_m

SUPPORTED = (".geojson", ".json", ".kml", ".kmz")

_RULES = [
    ("fault", r"\bfay|fault"),
    ("landslide", r"heyelan|landslide"),
    ("restricted", r"\bsit\b|sit alan|koruma alan|kesin korun|arkeolo|milli park|askeri|yasak|"
                   r"girilmez|stratejik|military|protected"),
    ("utility", r"enerji|iletim|boru hatt|doğalgaz|dogalgaz|pipeline|power"),
]
LABELS = {"fault": "Fay hattı → sismik risk", "landslide": "Heyelan → zemin riski",
          "restricted": "Koruma/yasak bölge → geçilemez", "utility": "Altyapı → geçiş maliyeti",
          "generic": "Genel alan → geçiş maliyeti"}


def _tr_lower(s):
    return s.replace("İ", "i").replace("I", "ı").lower()


def classify(props):
    text = _tr_lower(" ".join(f"{k} {v}" for k, v in (props or {}).items())).replace("_", " ")
    for kind, pat in _RULES:
        if re.search(pat, text):
            return kind
    return "generic"


def feature_name(props):
    for k, v in (props or {}).items():
        if re.search(r"ad[ıi]?$|name|isim", _tr_lower(k)) and v:
            return str(v)
    return "Özel katman"


def _strip_z(c):
    return [float(c[0]), float(c[1])] if isinstance(c[0], (int, float)) else [_strip_z(x) for x in c]


def _parse_kml(text):
    root = ET.fromstring(text)
    for el in root.iter():
        el.tag = el.tag.rsplit("}", 1)[-1]

    def coords(el):
        return [[float(v) for v in t.split(",")[:2]] for t in (el.text or "").split()]
    feats = []
    for pm in root.iter("Placemark"):
        props = {"name": (pm.findtext("name") or "").strip(),
                 "description": (pm.findtext("description") or "").strip()}
        for d in pm.iter("Data"):
            props[d.get("name", "")] = d.findtext("value") or ""
        for d in pm.iter("SimpleData"):
            props[d.get("name", "")] = d.text or ""
        for g in pm.iter("Polygon"):
            rings = [coords(c) for c in g.iter("coordinates")]
            feats.append({"type": "Feature", "properties": props,
                          "geometry": {"type": "Polygon", "coordinates": rings}})
        for tag in ("LineString", "Point"):
            for g in pm.iter(tag):
                c = coords(g.find("coordinates"))
                feats.append({"type": "Feature", "properties": props,
                              "geometry": {"type": tag, "coordinates": c[0] if tag == "Point" else c}})
    return {"type": "FeatureCollection", "features": feats}


def load_file(path):
    """Dosyayı GeoJSON FeatureCollection olarak okur; desteklenmeyen biçimde ValueError."""
    ext = os.path.splitext(path)[1].lower()
    if ext not in SUPPORTED:
        raise ValueError(f"{ext or 'uzantısız'} dosyası desteklenmiyor. "
                         "GeoJSON, KML veya KMZ olarak dışa aktarıp yükleyin.")
    if ext == ".kmz":
        with zipfile.ZipFile(path) as z:
            name = next((n for n in z.namelist() if n.lower().endswith(".kml")), None)
            if not name:
                raise ValueError("KMZ içinde KML bulunamadı.")
            data = _parse_kml(z.read(name).decode("utf-8-sig"))
    else:
        with open(path, encoding="utf-8-sig") as f:
            data = _parse_kml(f.read()) if ext == ".kml" else json.load(f)
    if data.get("type") == "Feature":
        data = {"type": "FeatureCollection", "features": [data]}
    if data.get("type") != "FeatureCollection":
        raise ValueError("Dosyada FeatureCollection bulunamadı.")
    feats = []
    for f in data["features"]:
        g = f.get("geometry")
        if not g or not g.get("coordinates"):
            continue
        multi = g["type"].startswith("Multi")
        for part in (g["coordinates"] if multi else [g["coordinates"]]):
            feats.append({"type": "Feature", "properties": f.get("properties") or {},
                          "geometry": {"type": g["type"].replace("Multi", ""), "coordinates": _strip_z(part)}})
    if not feats:
        raise ValueError("Dosyada geometri bulunamadı.")
    xy = np.array([c for f in feats for c in _flat(f["geometry"]["coordinates"])])
    if np.abs(xy[:, 0]).max() > 180 or np.abs(xy[:, 1]).max() > 90:
        raise ValueError("Koordinatlar WGS84 (enlem/boylam) değil. EPSG:4326 olarak dışa aktarın.")
    return {"type": "FeatureCollection", "features": feats}


def _flat(c):
    return [c] if isinstance(c[0], float) else [p for x in c for p in _flat(x)]


def summarize(fc):
    out = {}
    for f in fc["features"]:
        k = classify(f["properties"])
        out[k] = out.get(k, 0) + 1
    return [{"kind": k, "label": LABELS[k], "count": n} for k, n in out.items()]


def apply(layers, collections, bounds, gs):
    """Katmanları yerinde günceller. Döner: bölgeyi kesen öğelerin listesi."""
    from engine.real_data.osm import Canvas, _halo
    cell = float(np.prod(cell_size_m(bounds, gs))) ** 0.5
    applied = []
    for fc in collections:
        for f in fc["features"]:
            g, kind = f["geometry"], classify(f["properties"])
            cv = Canvas(bounds, gs)
            pts = [(c[1], c[0]) for c in _flat(g["coordinates"])]
            if g["type"] == "Polygon":
                for i, ring in enumerate(g["coordinates"]):
                    cv.polygon([(c[1], c[0]) for c in ring], 0 if i else 1)
            elif g["type"] == "LineString":
                cv.line(pts, 1)
            else:
                cv.line([pts[0], pts[0]], 1)
                cv.d.point(cv._xy(pts[:1]), fill=1.0)
            mask = cv.array() > 0
            if not mask.any():
                continue
            name = feature_name(f["properties"])
            if kind == "fault":
                layers["seismic"] = np.maximum(layers["seismic"], _halo(mask, 1200, cell))
            elif kind == "landslide":
                layers["soil"] = np.maximum(layers["soil"], 0.95 * _halo(mask, 60, cell))
            elif kind == "restricted":
                # Nokta tesislerde (ör. gaz istasyonu) çevresinde güvenlik tamponu bırakılır.
                hard = mask if g["type"] == "Polygon" else _halo(mask, 150, cell) > 0.4
                layers["restricted"] = np.maximum(layers["restricted"], hard.astype(float))
                if g["type"] == "Polygon":
                    layers["restricted_polygons"].append({
                        "name": name, "type": "custom",
                        "coords": [{"lat": c[1], "lng": c[0]} for c in g["coordinates"][0]]})
            else:
                v = 0.5 if kind == "utility" else 0.6
                layers["settlement"] = np.maximum(layers["settlement"], v * mask)
            applied.append({"name": name, "kind": kind, "effect": LABELS[kind]})
    return applied
