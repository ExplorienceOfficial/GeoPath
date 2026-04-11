"""
GeoPath Engine — OpenStreetMap Gerçek CBS Verisi Çekici
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Veri Kaynağı : Overpass API  →  OpenStreetMap
Lisans       : Open Database License (ODbL v1.0)
Ticari Kullanım: ✅ Atıf (attribution) koşuluyla serbesttir.
               "© OpenStreetMap contributors" ibaresi gösterilmelidir.
Çekilen Veriler:
  • Su kaynakları (nehir, göl, dere)       → Hidroloji katmanı
  • Binalar ve yerleşim alanları             → Yerleşim katmanı
  • Orman ve bitki örtüsü                    → Vejetasyon katmanı
"""

import numpy as np
import urllib.request
import urllib.parse
import json
import ssl
import math

_ssl_ctx = ssl.create_default_context()
_ssl_ctx.check_hostname = False
_ssl_ctx.verify_mode = ssl.CERT_NONE

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
REQUEST_TIMEOUT = 45  # Overpass bazen yavaş olabilir


def _ll_to_grid(lat, lng, bounds, gs):
    """Enlem/boylam → grid (satır, sütun) dönüşümü."""
    lat_range = bounds[1][0] - bounds[0][0]
    lng_range = bounds[1][1] - bounds[0][1]
    if lat_range == 0 or lng_range == 0:
        return (0, 0)
    y = int((bounds[1][0] - lat) / lat_range * (gs - 1))
    x = int((lng - bounds[0][1]) / lng_range * (gs - 1))
    return (max(0, min(gs - 1, y)), max(0, min(gs - 1, x)))


def _apply_influence(grid, cy, cx, radius=6, intensity=1.0):
    """Bir noktanın etrafına Gaussian etki alanı uygular."""
    gs = grid.shape[0]
    y_min = max(0, cy - radius * 2)
    y_max = min(gs, cy + radius * 2 + 1)
    x_min = max(0, cx - radius * 2)
    x_max = min(gs, cx + radius * 2 + 1)

    for y in range(y_min, y_max):
        for x in range(x_min, x_max):
            dist = math.sqrt((y - cy) ** 2 + (x - cx) ** 2)
            if dist <= radius * 2:
                val = intensity * math.exp(-(dist ** 2) / (2 * radius ** 2))
                grid[y, x] = min(1.0, grid[y, x] + val)


def _estimate_bbox_area_km2(bounds):
    """Bounding box'ın yaklaşık alanını km² olarak hesaplar."""
    lat1, lng1 = bounds[0]
    lat2, lng2 = bounds[1]
    dlat = abs(lat2 - lat1) * 111.0  # ~111 km / derece
    dlng = abs(lng2 - lng1) * 111.0 * math.cos(math.radians((lat1 + lat2) / 2))
    return dlat * dlng


def fetch_osm_features(bounds, grid_size, progress_cb=None):
    """
    OpenStreetMap'ten su, yerleşim, orman ve CORINE tarzı arazi verilerini çeker.

    Parameters
    ----------
    bounds : [[min_lat, min_lng], [max_lat, max_lng]]
    grid_size : int
    progress_cb : callable(str)

    Returns
    -------
    dict : {"hydrology", "settlement", "vegetation", "landcover", "flood_risk"}
           Her biri grid_size × grid_size, 0-1 normalize
           Başarısız olursa None döner.
    """
    if progress_cb:
        progress_cb("🗺️ OpenStreetMap + CORINE arazi verileri çekiliyor...")

    bbox = f"{bounds[0][0]},{bounds[0][1]},{bounds[1][0]},{bounds[1][1]}"
    area_km2 = _estimate_bbox_area_km2(bounds)

    # Çok büyük alanlar için sorguyu sınırla
    element_limit = 50000
    if area_km2 > 5000:
        element_limit = 10000
    if area_km2 > 20000:
        element_limit = 5000

    # ── Overpass QL sorgusu — Genişletilmiş CORINE Sınıflandırması ──
    query = f"""
    [out:json][timeout:40][maxsize:26214400];
    (
      // ━━━ HİDROLOJİ (Su kaynakları + taşkın bölgeleri) ━━━
      node["natural"="water"]({bbox});
      way["natural"="water"]({bbox});
      way["waterway"]({bbox});
      node["waterway"]({bbox});
      relation["natural"="water"]({bbox});
      way["natural"="wetland"]({bbox});
      way["flood_prone"="yes"]({bbox});
      way["waterway"="riverbank"]({bbox});

      // ━━━ YERLEŞİM VE YAPILAR ━━━
      way["building"]({bbox});
      way["landuse"="residential"]({bbox});
      way["landuse"="commercial"]({bbox});
      way["landuse"="industrial"]({bbox});
      way["landuse"="retail"]({bbox});
      node["place"~"city|town|village|hamlet"]({bbox});

      // ━━━ ORMAN VE BİTKİ ÖRTÜSÜ ━━━
      way["landuse"="forest"]({bbox});
      way["natural"="wood"]({bbox});
      way["natural"="scrub"]({bbox});
      way["natural"="grassland"]({bbox});

      // ━━━ CORINE TARIM + ARAZİ SINIFLANDIRMASI ━━━
      way["landuse"="farmland"]({bbox});
      way["landuse"="vineyard"]({bbox});
      way["landuse"="orchard"]({bbox});
      way["landuse"="meadow"]({bbox});
      way["landuse"="allotments"]({bbox});
      way["natural"="heath"]({bbox});
      way["landuse"="quarry"]({bbox});
      way["landuse"="landfill"]({bbox});
      way["leisure"="nature_reserve"]({bbox});
      way["boundary"="protected_area"]({bbox});
    );
    out center {element_limit};
    """

    try:
        post_data = urllib.parse.urlencode({"data": query}).encode("utf-8")
        req = urllib.request.Request(
            OVERPASS_URL,
            data=post_data,
            headers={"User-Agent": "GeoPath/2.0"},
            method="POST"
        )

        with urllib.request.urlopen(req, context=_ssl_ctx, timeout=REQUEST_TIMEOUT) as resp:
            result = json.loads(resp.read().decode())

    except Exception as e:
        print(f"[OSM] Overpass API hatası: {e}")
        return None

    elements = result.get("elements", [])
    print(f"[OSM] {len(elements)} coğrafi öğe alındı ({area_km2:.0f} km² alan)")

    if not elements:
        print("[OSM] Bölgede OSM verisi bulunamadı")
        return None

    # ── Grid katmanlarını oluştur ──
    gs = grid_size
    hydrology = np.zeros((gs, gs), dtype=np.float64)
    settlement = np.zeros((gs, gs), dtype=np.float64)
    vegetation = np.zeros((gs, gs), dtype=np.float64)
    landcover = np.zeros((gs, gs), dtype=np.float64)  # CORINE arazi sınıfı
    flood_risk = np.zeros((gs, gs), dtype=np.float64)  # Taşkın riski

    water_count = 0
    settle_count = 0
    veg_count = 0
    farm_count = 0
    protected_count = 0

    for elem in elements:
        # Koordinat bul (node → doğrudan, way/relation → center)
        if elem.get("type") == "node":
            lat = elem.get("lat")
            lng = elem.get("lon")
        else:
            center = elem.get("center")
            if not center:
                continue
            lat = center.get("lat")
            lng = center.get("lon")

        if lat is None or lng is None:
            continue

        y, x = _ll_to_grid(lat, lng, bounds, gs)
        tags = elem.get("tags", {})

        # ── Su kaynakları → Hidroloji + Taşkın ──
        if tags.get("natural") == "water" or "waterway" in tags:
            wtype = tags.get("waterway", "")
            if wtype in ("river", "canal", "riverbank"):
                _apply_influence(hydrology, y, x, radius=5, intensity=0.9)
                # Nehir taşkın ovaları — DSİ tarzı taşkın risk modeli
                _apply_influence(flood_risk, y, x, radius=10, intensity=0.7)
            elif wtype in ("stream", "drain", "ditch"):
                _apply_influence(hydrology, y, x, radius=3, intensity=0.6)
                _apply_influence(flood_risk, y, x, radius=5, intensity=0.4)
            else:
                _apply_influence(hydrology, y, x, radius=7, intensity=0.85)
                _apply_influence(flood_risk, y, x, radius=8, intensity=0.5)
            water_count += 1

        # Sulak alan → yüksek taşkın riski
        if tags.get("natural") == "wetland":
            _apply_influence(hydrology, y, x, radius=8, intensity=0.95)
            _apply_influence(flood_risk, y, x, radius=12, intensity=0.9)
            water_count += 1

        # ── Binalar ve yerleşim → Kamulaştırma katmanı ──
        if "building" in tags or tags.get("landuse") in ("residential", "commercial", "industrial", "retail"):
            _apply_influence(settlement, y, x, radius=4, intensity=0.7)
            settle_count += 1
        elif tags.get("place") in ("city", "town", "village", "hamlet"):
            pop_radius = {"city": 20, "town": 12, "village": 6, "hamlet": 3}
            r = pop_radius.get(tags["place"], 5)
            _apply_influence(settlement, y, x, radius=r, intensity=0.9)
            settle_count += 1

        # ── Orman / Doğal bitki → Vejetasyon katmanı ──
        if tags.get("landuse") == "forest" or tags.get("natural") == "wood":
            _apply_influence(vegetation, y, x, radius=8, intensity=0.85)
            veg_count += 1
        elif tags.get("natural") in ("scrub", "grassland", "heath"):
            _apply_influence(vegetation, y, x, radius=5, intensity=0.4)
            veg_count += 1

        # ━━━ CORINE TARIM ARAZİSİ SINIFLANDIRMASI ━━━
        landuse = tags.get("landuse", "")

        # Tarım alanları (kamulaştırma ve çevresel etki)
        if landuse == "farmland":
            _apply_influence(landcover, y, x, radius=7, intensity=0.6)
            _apply_influence(vegetation, y, x, radius=6, intensity=0.3)
            farm_count += 1
        elif landuse == "vineyard":
            _apply_influence(landcover, y, x, radius=6, intensity=0.75)  # Bağ: yüksek değer
            _apply_influence(vegetation, y, x, radius=5, intensity=0.35)
            farm_count += 1
        elif landuse == "orchard":
            _apply_influence(landcover, y, x, radius=6, intensity=0.7)  # Meyve bahçesi
            _apply_influence(vegetation, y, x, radius=5, intensity=0.4)
            farm_count += 1
        elif landuse == "meadow":
            _apply_influence(landcover, y, x, radius=5, intensity=0.4)  # Mera/çayır
            _apply_influence(vegetation, y, x, radius=4, intensity=0.25)
            farm_count += 1
        elif landuse == "allotments":
            _apply_influence(landcover, y, x, radius=4, intensity=0.5)
            farm_count += 1

        # Sanayi/maden/çöplük
        if landuse == "quarry":
            _apply_influence(settlement, y, x, radius=5, intensity=0.5)
        elif landuse == "landfill":
            _apply_influence(settlement, y, x, radius=4, intensity=0.4)

        # ━━━ KORUMA ALANLARI ━━━
        if (tags.get("leisure") == "nature_reserve" or
                tags.get("boundary") == "protected_area"):
            # Koruma alanı: vejetasyon çok yüksek, geçiş çok maliyetli
            _apply_influence(vegetation, y, x, radius=12, intensity=0.95)
            _apply_influence(landcover, y, x, radius=10, intensity=0.9)
            protected_count += 1

    # Normalize (0-1 aralığına sığdır)
    for layer in (hydrology, settlement, vegetation, landcover, flood_risk):
        mx = layer.max()
        if mx > 1:
            layer /= mx

    if progress_cb:
        progress_cb("🗺️ OSM + CORINE verileri işlendi")

    print(f"[OSM] ✓ Su: {water_count} | Yerleşim: {settle_count} | "
          f"Bitki: {veg_count} | Tarım: {farm_count} | Koruma: {protected_count}")

    return {
        "hydrology": np.clip(hydrology, 0, 1),
        "settlement": np.clip(settlement, 0, 1),
        "vegetation": np.clip(vegetation, 0, 1),
        "landcover": np.clip(landcover, 0, 1),
        "flood_risk": np.clip(flood_risk, 0, 1),
    }

