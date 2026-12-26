"""
GeoPath Engine — OpenStreetMap CBS Verisi
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Veri Kaynağı : Overpass API → OpenStreetMap
Lisans       : ODbL v1.0 — "© OpenStreetMap katkıcıları" ibaresi gösterilmelidir.

Raster katmanlar (0–1) + vektör veriler (yol, akarsu, demiryolu) üretir.
Poligonlar gerçekten doldurulur; multipolygon ilişkileri halkalara birleştirilir.
"""
import math
import queue
import threading
import time
from collections import defaultdict

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import distance_transform_edt, gaussian_filter, maximum_filter

from engine.cache import get_cache, set_cache
from engine.geo import cell_size_m, ll_to_rc
from engine.net import get_json

OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://lz4.overpass-api.de/api/interpreter",
]
RETRY_WAIT_S = 4          # bütün sunucular yoğunsa ikinci turdan önce beklenir
HEDGE_S = 12              # bu sürede yanıt gelmezse sıradaki sunucuya da sorulur
CACHE_TTL = 7 * 86400

ROAD_SIGNAL = {
    "motorway": 1.0, "trunk": 0.9, "primary": 0.8, "secondary": 0.65,
    "tertiary": 0.5, "unclassified": 0.3, "residential": 0.28, "living_street": 0.28,
    "road": 0.2, "track": 0.15,
}
RESTRICTED_LANDUSE = {"institutional", "military", "education", "cemetery", "religious"}
RESTRICTED_AMENITY = {"university", "college", "school", "hospital", "prison", "police",
                      "clinic", "kindergarten"}
BUILT_UP = {"residential": 0.8, "commercial": 0.9, "industrial": 0.75, "retail": 0.9,
            "quarry": 0.5, "landfill": 0.5}
FARM = {"farmland": (0.6, 0.3), "vineyard": (0.75, 0.35), "orchard": (0.7, 0.4),
        "meadow": (0.4, 0.25), "allotments": (0.5, 0.25)}
PLACE = {"city": (1500, 0.9), "town": (800, 0.85), "village": (350, 0.8), "hamlet": (150, 0.6)}
WATER_WIDTH_M = {"river": 40.0, "canal": 15.0, "stream": 4.0}


def _area_km2(b):
    return ((b[1][0] - b[0][0]) * 111.32 * (b[1][1] - b[0][1]) * 111.32
            * math.cos(math.radians((b[0][0] + b[1][0]) / 2)))


def _build_query(bounds):
    bb = f"({bounds[0][0]:.5f},{bounds[0][1]:.5f},{bounds[1][0]:.5f},{bounds[1][1]:.5f})"
    area = _area_km2(bounds)
    # Büyük bölgelerde ayrıntı düzeyi düşürülür. Sonuç sessizce kırpılmaz:
    # hangi sınıfların istendiği bellidir ve yol ağı her zaman eksiksiz gelir.
    roads = "motorway|trunk|primary|secondary|tertiary" + ("|unclassified" if area < 2500 else "") \
        + ("|residential|living_street|road|track" if area < 1600 else "")
    water = "river|canal" + ("|stream" if area < 6000 else "")
    q = f"""[out:json][timeout:120][maxsize:536870912];
(way["highway"~"^({roads})(_link)?$"]{bb};way["railway"="rail"]{bb};);out geom qt;
(way["waterway"~"^({water})$"]{bb};way["natural"~"^(water|wetland)$"]{bb};
 relation["natural"="water"]{bb};way["waterway"="riverbank"]{bb};);out geom qt;
(way["landuse"~"^(residential|commercial|industrial|retail|quarry|landfill|forest|farmland|vineyard|orchard|meadow|allotments|institutional|military|education|cemetery|religious)$"]{bb};
 relation["landuse"~"^(residential|industrial|forest|military|education|institutional)$"]{bb};
 way["natural"~"^(wood|scrub|grassland|heath)$"]{bb};relation["natural"="wood"]{bb};
 way["amenity"~"^(university|college|school|hospital|prison|police|clinic|kindergarten)$"]{bb};
 relation["amenity"~"^(university|hospital)$"]{bb};
 way["military"]{bb};relation["military"]{bb};
 way["leisure"="nature_reserve"]{bb};way["boundary"="protected_area"]{bb};
 relation["boundary"="protected_area"]{bb};
 node["place"~"^(city|town|village|hamlet)$"]{bb};);out geom qt;
"""
    if area < 900:
        q += f'way["building"]{bb};out center qt 80000;\n'
    return q


def _fetch(url, body):
    res = get_json(url, data=body, timeout=130, retries=0)
    # Overpass zaman aşımında HTTP 200 + "remark" döner; eksik veriyi kabul etme.
    if "remark" in res and "error" in res["remark"].lower():
        raise RuntimeError(res["remark"])
    if not res.get("elements"):
        raise RuntimeError("boş yanıt")
    return res["elements"]


def _race(body, progress_cb=None):
    """
    Sunucuları sırayla dener; biri HEDGE_S içinde yanıt vermezse beklemeyi bırakmadan
    sıradakine de sorar. İlk eksiksiz yanıt kullanılır. Hepsi başarısızsa, geçici hata
    (yoğunluk, zaman aşımı) verenler bir kez daha denenir; yine olmazsa None.
    """
    results, left, waiting = queue.SimpleQueue(), list(OVERPASS_URLS), 0
    busy, second = [], False

    def job(url):
        try:
            results.put((url, _fetch(url, body), None))
        except Exception as e:
            results.put((url, None, e))
    while left or waiting:
        if left:
            if progress_cb:
                progress_cb("🌍 OpenStreetMap verisi indiriliyor..." if len(left) == len(OVERPASS_URLS)
                            else "🌍 Yedek harita sunucusu deneniyor...")
            threading.Thread(target=job, args=(left.pop(0),), daemon=True).start()
            waiting += 1
        try:
            url, els, err = results.get(timeout=HEDGE_S if left else None)
        except queue.Empty:
            continue
        waiting -= 1
        if els:
            OVERPASS_URLS.sort(key=lambda u: u != url)      # sonraki istek çalışan sunucudan başlar
            return els
        print(f"[OSM] Sunucu başarısız ({url}): {err}")
        if getattr(err, "code", 0) in (429, 500, 502, 503, 504) or isinstance(err, RuntimeError):
            busy.append(url)
        if not left and not waiting and busy and not second:
            second, left = True, list(busy)
            if progress_cb:
                progress_cb("🌍 Harita sunucuları yoğun, yeniden deneniyor...")
            time.sleep(RETRY_WAIT_S)
    return None


def _download(bounds, progress_cb=None):
    """Overpass yanıtını önbellekle birlikte getirir. (öğeler, bayat_mı)"""
    from urllib.parse import urlencode
    cached = get_cache("osm4", bounds, ttl=CACHE_TTL)
    if cached:
        return cached, False
    body = urlencode({"data": _build_query(bounds)}).encode()
    els = _race(body, progress_cb)
    if els:
        set_cache("osm4", bounds, els)
        return els, False
    stale = get_cache("osm4", bounds, ttl=None)
    if stale:
        print("[OSM] Sunuculara ulaşılamadı — eski önbellek kullanılıyor")
        return stale, True
    return None, False


def _pts(geom):
    return [(p["lat"], p["lon"]) for p in geom or [] if p]


def _rings(elem):
    """Öğeden (dış halkalar, iç halkalar) çıkarır; parçalı üyeleri uç uca ekler."""
    if elem["type"] == "way":
        p = _pts(elem.get("geometry"))
        return ([p] if len(p) >= 3 else []), []
    groups = {"outer": [], "inner": []}
    for m in elem.get("members", []):
        if m.get("type") == "way":
            p = _pts(m.get("geometry"))
            if len(p) >= 2:
                groups["inner" if m.get("role") == "inner" else "outer"].append(p)
    out = {}
    for role, parts in groups.items():
        rings = []
        ends = defaultdict(list)
        for i, p in enumerate(parts):
            ends[p[0]].append(i)
            ends[p[-1]].append(i)
        used = set()
        for i, p in enumerate(parts):
            if i in used:
                continue
            used.add(i)
            ring = list(p)
            while ring[0] != ring[-1]:
                j = next((k for k in ends[ring[-1]] if k not in used), None)
                if j is None:
                    break
                used.add(j)
                q = parts[j] if parts[j][0] == ring[-1] else parts[j][::-1]
                ring += q[1:]
            if len(ring) >= 3:
                rings.append(ring)
        out[role] = rings
    return out["outer"], out["inner"]


class Canvas:
    """Coğrafi koordinatla çizim yapılan kayan noktalı raster."""

    def __init__(self, bounds, gs):
        self.b, self.gs = bounds, gs
        self.img = Image.new("F", (gs, gs), 0.0)
        self.d = ImageDraw.Draw(self.img)

    def _xy(self, pts):
        a = np.asarray(pts, float)
        r, c = ll_to_rc(a[:, 0], a[:, 1], self.b, self.gs)
        return list(zip(c.tolist(), r.tolist()))

    def polygon(self, pts, v):
        self.d.polygon(self._xy(pts), fill=float(v), outline=float(v))

    def line(self, pts, v, width=1):
        self.d.line(self._xy(pts), fill=float(v), width=max(1, int(round(width))))

    def array(self):
        return np.array(self.img, dtype=np.float64)


def _fill(canvas, elem, value):
    outer, inner = _rings(elem)
    for ring in outer:
        canvas.polygon(ring, value)
    for ring in inner:
        canvas.polygon(ring, 0.0)
    return outer


def _halo(mask, sigma_m, cell_m):
    """Maskeye olan gerçek uzaklığa göre 1→0 sönümlenen alan."""
    if not mask.any():
        return np.zeros(mask.shape)
    d = distance_transform_edt(~mask) * cell_m
    return np.exp(-d ** 2 / (2 * sigma_m ** 2))


def fetch_osm_features(bounds, grid_size, progress_cb=None):
    """
    Dönen sözlük: 0–1 raster katmanlar (hydrology, settlement, vegetation, landcover,
    flood_risk, road_network, restricted, water_mask) ve vektörler (roads, waterways,
    railways, bridges, tunnels, restricted_polygons). Veri alınamazsa None.
    """
    els, stale = _download(bounds, progress_cb)
    if els is None:
        return None
    if progress_cb:
        progress_cb("🗺️ Harita verisi işleniyor...")
    out = rasterize(els, bounds, grid_size)
    out["stale"] = stale
    n = {k: len(out[k]) for k in ("roads", "waterways", "railways", "bridges", "tunnels")}
    print(f"[OSM] ✓ {len(els)} öğe ({_area_km2(bounds):.0f} km²) → {n}")
    return out


def rasterize(els, bounds, gs):
    cy, cx = cell_size_m(bounds, gs)
    cell = math.sqrt(cy * cx)
    cv = {k: Canvas(bounds, gs) for k in ("built", "veg", "land", "restr", "lake", "river",
                                          "stream", "wet", "road", "bridge")}
    roads, waterways, rails, bridges, tunnels, polys = [], [], [], [], [], []
    places = []
    bcount = np.zeros((gs, gs))

    for e in els:
        t = e.get("tags", {})
        if e["type"] == "node":
            if t.get("place") in PLACE:
                places.append((e["lat"], e["lon"], *PLACE[t["place"]]))
            continue
        if "building" in t and "center" in e:
            r, c = ll_to_rc(e["center"]["lat"], e["center"]["lon"], bounds, gs)
            r, c = int(round(float(r))), int(round(float(c)))
            if 0 <= r < gs and 0 <= c < gs:
                bcount[r, c] += 1
            continue

        hw = t.get("highway")
        if hw:
            p = _pts(e.get("geometry"))
            if len(p) < 2:
                continue
            base = hw.replace("_link", "")
            rec = {"coords": p, "highway": hw, "class": base, "name": t.get("name", ""),
                   "ref": t.get("ref", ""), "signal": ROAD_SIGNAL.get(base, 0.3),
                   "bridge": t.get("bridge") not in (None, "no"),
                   "tunnel": t.get("tunnel") not in (None, "no")}
            roads.append(rec)
            for flag, dst in (("bridge", bridges), ("tunnel", tunnels)):
                if rec[flag]:
                    dst.append({"lat": p[0][0], "lng": p[0][1], "highway": hw,
                                "name": rec["name"], "coords": p})
            continue
        if t.get("railway") == "rail":
            p = _pts(e.get("geometry"))
            if len(p) >= 2:
                rails.append({"coords": p, "name": t.get("name", ""),
                              "tunnel": t.get("tunnel") == "yes"})
            continue

        ww = t.get("waterway")
        if ww in WATER_WIDTH_M:
            p = _pts(e.get("geometry"))
            if len(p) >= 2:
                try:
                    w = float(str(t.get("width", "")).split()[0])
                except (ValueError, IndexError):
                    w = WATER_WIDTH_M[ww]
                waterways.append({"coords": p, "type": ww, "name": t.get("name", ""),
                                  "width_m": w, "tunnel": t.get("tunnel") not in (None, "no")})
                cv["stream" if ww == "stream" else "river"].line(p, 1)
            continue
        if t.get("natural") == "water" or ww == "riverbank":
            _fill(cv["lake"], e, 1)
            continue
        if t.get("natural") == "wetland":
            _fill(cv["wet"], e, 1)
            continue

        lu, nat = t.get("landuse", ""), t.get("natural", "")
        if lu in RESTRICTED_LANDUSE or t.get("amenity") in RESTRICTED_AMENITY or "military" in t:
            outer = _fill(cv["restr"], e, 1)
            name = t.get("name") or t.get("military") or t.get("amenity") or lu
            polys += [{"name": name, "type": "restricted",
                       "coords": [{"lat": a, "lng": b} for a, b in ring]} for ring in outer]
        elif lu in BUILT_UP:
            _fill(cv["built"], e, BUILT_UP[lu])
        elif t.get("leisure") == "nature_reserve" or t.get("boundary") == "protected_area":
            _fill(cv["land"], e, 0.9)
        elif lu == "forest" or nat == "wood":
            _fill(cv["veg"], e, 0.85)
        elif nat in ("scrub", "grassland", "heath"):
            _fill(cv["veg"], e, 0.4)
        elif lu in FARM:
            _fill(cv["land"], e, FARM[lu][0])
            _fill(cv["veg"], e, FARM[lu][1])

    # Yol rasteri: düşük sınıftan yükseğe çizilir, kesişimlerde üst sınıf kalır.
    for r in sorted(roads, key=lambda r: r["signal"]):
        cv["road"].line(r["coords"], r["signal"])      # bağlantı kolları da ağın parçasıdır
    road = maximum_filter(cv["road"].array(), size=3)
    for b in bridges:
        cv["bridge"].line(b["coords"], 1)
    bridge = maximum_filter(cv["bridge"].array(), size=3) > 0

    # Yerleşim: imarlı alan ∪ bina yoğunluğu ∪ yerleşim merkezi.
    # 25 bina/ha ≈ yoğun doku → 1.0
    dens = gaussian_filter(bcount, 60 / cell) / (cell ** 2 / 1e4) / 25
    settle = np.maximum(gaussian_filter(cv["built"].array(), 40 / cell), np.clip(dens * 2, 0, 1))
    if places:
        lat = np.linspace(bounds[1][0], bounds[0][0], gs)[:, None]
        lng = np.linspace(bounds[0][1], bounds[1][1], gs)[None, :]
        for a, b, rad, inten in places:
            dy = (lat - a) * 111320
            dx = (lng - b) * 111320 * math.cos(math.radians(a))
            settle = np.maximum(settle, inten * np.exp(-(dy ** 2 + dx ** 2) / (2 * (rad / 2) ** 2)))

    lake = cv["lake"].array() > 0
    river = cv["river"].array() > 0
    stream = cv["stream"].array() > 0
    wet = cv["wet"].array() > 0
    hydro = np.maximum.reduce([
        _halo(lake, 100, cell), 0.9 * _halo(river, 90, cell), 0.5 * _halo(stream, 40, cell),
        0.9 * wet])
    flood = np.maximum.reduce([
        0.7 * _halo(river, 250, cell), 0.5 * _halo(lake, 200, cell),
        0.3 * _halo(stream, 80, cell), 0.9 * _halo(wet, 120, cell)])

    # Bir haritada binlerce okul/mezarlık olabilir; arayüze en büyük 400 poligon gider.
    def span(p):
        a = np.array([[q["lat"], q["lng"]] for q in p["coords"]])
        return float(np.prod(np.ptp(a, axis=0)))
    polys = sorted(polys, key=span, reverse=True)[:400]

    clip = lambda a: np.clip(a, 0, 1)
    return {
        "hydrology": clip(hydro), "flood_risk": clip(flood), "settlement": clip(settle),
        "vegetation": clip(cv["veg"].array()), "landcover": clip(cv["land"].array()),
        "road_network": clip(road), "restricted": clip(cv["restr"].array()),
        "water_mask": lake | river, "bridge_mask": bridge, "lake_mask": lake,
        "restricted_polygons": polys, "roads": roads, "waterways": waterways,
        "railways": rails, "bridges": bridges, "tunnels": tunnels,
    }
