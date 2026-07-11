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


def _interpolate_points(points_ll, bounds, gs):
    """Geometri köşeleri arasındaki boşlukları doğrusal doldurarak sürekli (kesintisiz) bir hat oluşturur."""
    if not points_ll: return []
    grid_pts = [_ll_to_grid(lat, lng, bounds, gs) for lat, lng in points_ll]
    full_pts = []
    
    for i in range(len(grid_pts)):
        if i == 0:
            full_pts.append(grid_pts[i])
            continue
            
        y1, x1 = grid_pts[i-1]
        y2, x2 = grid_pts[i]
        
        dy, dx = abs(y2 - y1), abs(x2 - x1)
        steps = int(max(dx, dy))
        if steps == 0:
            continue
            
        # step = 2 (2 pikselde bir nokta - performans ve süreklilik dengesi)
        for j in range(1, steps + 1, 2):
            y = y1 + int((y2 - y1) * (j / steps))
            x = x1 + int((x2 - x1) * (j / steps))
            full_pts.append((y, x))
            
        if full_pts[-1] != (y2, x2):
            full_pts.append((y2, x2))
            
    return full_pts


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
        progress_cb("🗺️ Bölgesel arazi ve altyapı verileri derleniyor...")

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
      // ━━━ HİDROLOJİ (Su kaynakları, Deniz + taşkın bölgeleri) ━━━
      node["natural"="water"]({bbox});
      way["natural"="water"]({bbox});
      relation["natural"="water"]({bbox});
      way["natural"="coastline"]({bbox});
      node["place"="sea"]({bbox});
      node["natural"="strait"]({bbox});
      way["waterway"]({bbox});
      node["waterway"]({bbox});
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

      // ━━━ ÖZEL VE KAMU ALANLARI (YASAK BÖLGELER) ━━━
      way["landuse"~"institutional|military|education|cemetery|religious"]({bbox});
      way["amenity"~"university|college|school|hospital|prison|police|clinic|kindergarten"]({bbox});
      way["military"]({bbox});
      relation["military"]({bbox});
      relation["landuse"~"military|education|institutional"]({bbox});
      relation["amenity"~"university|hospital"]({bbox});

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

      // ━━━ MEVCUT YOL AĞI (Karayolu Hiyerarşisi) ━━━
      way["highway"="motorway"]({bbox});
      way["highway"="trunk"]({bbox});
      way["highway"="primary"]({bbox});
      way["highway"="secondary"]({bbox});
      way["highway"="tertiary"]({bbox});
      way["highway"="motorway_link"]({bbox});
      way["highway"="trunk_link"]({bbox});

      // ━━━ KÖPRÜ VE TÜNEL YAPILARI ━━━
      way["bridge"="yes"]["highway"]({bbox});
      way["tunnel"="yes"]["highway"]({bbox});
    );
    out geom {element_limit};
    """

    post_data = urllib.parse.urlencode({"data": query}).encode("utf-8")
    
    OVERPASS_URLS = [
        "https://overpass-api.de/api/interpreter",
        "https://lz4.overpass-api.de/api/interpreter",
        "https://z.overpass-api.de/api/interpreter",
        "https://overpass.kumi.systems/api/interpreter",
        "https://maps.mail.ru/osm/tools/overpass/api/interpreter"
    ]
    
    result = None
    for url in OVERPASS_URLS:
        try:
            if progress_cb: progress_cb("🌍 Arazi detayları işleniyor...")
            req = urllib.request.Request(
                url,
                data=post_data,
                headers={"User-Agent": "GeoPath/2.0"},
                method="POST"
            )
            with urllib.request.urlopen(req, context=_ssl_ctx, timeout=REQUEST_TIMEOUT) as resp:
                result = json.loads(resp.read().decode())
                if result and "elements" in result:
                    break
        except Exception as e:
            print(f"[OSM] Sunucu başarısız ({url}): {e}")
            continue

    if not result:
        print("[OSM] Tüm Overpass sunucuları başarısız oldu!")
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
    road_network = np.zeros((gs, gs), dtype=np.float64)  # Mevcut yol ağı
    restricted = np.zeros((gs, gs), dtype=np.float64)  # Askeri/Kamu yasak bölgeler

    water_count = 0
    settle_count = 0
    restricted_count = 0
    veg_count = 0
    farm_count = 0
    protected_count = 0
    road_count = 0
    bridge_list = []
    tunnel_list = []
    restricted_polygons = []

    for elem in elements:
        tags = elem.get("tags", {})
        
        # Geometri noktalarını topla (out geom'dan gelir)
        points = []
        if elem.get("type") == "node":
            if elem.get("lat") is not None and elem.get("lon") is not None:
                points.append((elem.get("lat"), elem.get("lon")))
        elif "geometry" in elem:
            # way veya relation için tüm noktaları al
            for pt in elem["geometry"]:
                if pt.get("lat") is not None and pt.get("lon") is not None:
                    points.append((pt["lat"], pt["lon"]))
        elif "center" in elem:
            # Fallback
            center = elem["center"]
            if center.get("lat") is not None and center.get("lon") is not None:
                points.append((center["lat"], center["lon"]))

        if not points:
            continue

        # Ön değerlendirme ve sayaçlar (Eleman başına 1 kere çağrılır)
        is_water = tags.get("natural") in ("water", "coastline", "bay", "strait") or "waterway" in tags or tags.get("place") == "sea"
        wtype = tags.get("waterway", "")
        is_wetland = tags.get("natural") == "wetland"
        if is_water or is_wetland: water_count += 1
        
        is_building = "building" in tags or tags.get("landuse") in ("residential", "commercial", "industrial", "retail")
        place_type = tags.get("place", "")
        if is_building or place_type in ("city", "town", "village", "hamlet"): settle_count += 1
        
        is_restricted = (
            tags.get("landuse") in ("institutional", "military", "education", "cemetery", "religious") or
            tags.get("amenity") in ("university", "college", "school", "hospital", "prison", "police", "clinic", "kindergarten") or
            "military" in tags
        )
        is_named_settlement = (is_building or place_type) and "name" in tags
        
        if is_restricted or is_named_settlement:
            if is_restricted:
                restricted_count += 1
                name = tags.get("name", tags.get("amenity", tags.get("landuse", "Özel/Kamu Alanı")))
            else:
                name = tags.get("name", "Yerleşim Alanı")
            
            restricted_polygons.append({
                "name": name,
                "type": "restricted",
                "coords": [{"lat": p[0], "lng": p[1]} for p in points]
            })
        
        is_forest = tags.get("landuse") == "forest" or tags.get("natural") == "wood"
        is_scrub = tags.get("natural") in ("scrub", "grassland", "heath")
        if is_forest or is_scrub: veg_count += 1

        landuse = tags.get("landuse", "")
        if landuse in ("farmland", "vineyard", "orchard", "meadow", "allotments"): farm_count += 1

        is_protected = (tags.get("leisure") == "nature_reserve" or tags.get("boundary") == "protected_area")
        if is_protected: protected_count += 1

        highway_type = tags.get("highway", "")
        highway_grp = 0
        if highway_type in ("motorway", "trunk", "motorway_link", "trunk_link"):
            highway_grp = 1
        elif highway_type in ("primary", "primary_link"):
            highway_grp = 2
        elif highway_type in ("secondary", "secondary_link"):
            highway_grp = 3
        elif highway_type in ("tertiary", "tertiary_link", "unclassified", "residential", "service"):
            highway_grp = 4
            
        if highway_grp > 0: road_count += 1

        if tags.get("bridge") == "yes" and highway_type:
            bridge_list.append({"lat": points[0][0], "lng": points[0][1], "highway": highway_type})
        if tags.get("tunnel") == "yes" and highway_type:
            tunnel_list.append({"lat": points[0][0], "lng": points[0][1], "highway": highway_type})

        # Tüm geometri boyunca araları doldurarak grid üzerine çiz
        full_grid_points = _interpolate_points(points, bounds, gs)

        for y, x in full_grid_points:
            # ── Su kaynakları → Hidroloji + Taşkın ──
            if is_water:
                if tags.get("natural") in ("coastline", "sea", "bay", "strait") or tags.get("place") == "sea":
                    # Deniz çok güçlü su etkisi (büyük cap) yaratır
                    _apply_influence(hydrology, y, x, radius=12, intensity=1.0)
                    _apply_influence(flood_risk, y, x, radius=6, intensity=0.5)
                elif wtype in ("river", "canal", "riverbank"):
                    _apply_influence(hydrology, y, x, radius=5, intensity=0.9)
                    _apply_influence(flood_risk, y, x, radius=10, intensity=0.7)
                elif wtype in ("stream", "drain", "ditch"):
                    _apply_influence(hydrology, y, x, radius=3, intensity=0.6)
                    _apply_influence(flood_risk, y, x, radius=5, intensity=0.4)
                else:
                    _apply_influence(hydrology, y, x, radius=7, intensity=0.85)
                    _apply_influence(flood_risk, y, x, radius=8, intensity=0.5)

            if is_wetland:
                _apply_influence(hydrology, y, x, radius=8, intensity=0.95)
                _apply_influence(flood_risk, y, x, radius=12, intensity=0.9)

            # ── Binalar ve yerleşim → Kamulaştırma katmanı ──
            if is_restricted:
                # Yasak/Özel alanlar çok güçlü bir intensity'ye sahip olmalı
                _apply_influence(restricted, y, x, radius=6, intensity=1.0)
            elif is_building:
                _apply_influence(settlement, y, x, radius=6, intensity=1.0)
            elif place_type in ("city", "town", "village", "hamlet"):
                pop_radius = {"city": 20, "town": 12, "village": 6, "hamlet": 3}
                r = pop_radius.get(place_type, 5)
                _apply_influence(settlement, y, x, radius=r, intensity=0.9)

            # ── Orman / Doğal bitki → Vejetasyon katmanı ──
            if is_forest:
                _apply_influence(vegetation, y, x, radius=8, intensity=0.85)
            elif is_scrub:
                _apply_influence(vegetation, y, x, radius=5, intensity=0.4)

            # ━━━ CORINE TARIM ARAZİSİ SINIFLANDIRMASI ━━━
            if landuse == "farmland":
                _apply_influence(landcover, y, x, radius=7, intensity=0.6)
                _apply_influence(vegetation, y, x, radius=6, intensity=0.3)
            elif landuse == "vineyard":
                _apply_influence(landcover, y, x, radius=6, intensity=0.75)
                _apply_influence(vegetation, y, x, radius=5, intensity=0.35)
            elif landuse == "orchard":
                _apply_influence(landcover, y, x, radius=6, intensity=0.7)
                _apply_influence(vegetation, y, x, radius=5, intensity=0.4)
            elif landuse == "meadow":
                _apply_influence(landcover, y, x, radius=5, intensity=0.4)
                _apply_influence(vegetation, y, x, radius=4, intensity=0.25)
            elif landuse == "allotments":
                _apply_influence(landcover, y, x, radius=4, intensity=0.5)
            elif landuse == "quarry":
                _apply_influence(settlement, y, x, radius=5, intensity=0.5)
            elif landuse == "landfill":
                _apply_influence(settlement, y, x, radius=4, intensity=0.4)

            # ━━━ KORUMA ALANLARI ━━━
            if is_protected:
                _apply_influence(vegetation, y, x, radius=12, intensity=0.95)
                _apply_influence(landcover, y, x, radius=10, intensity=0.9)

            # ━━━ MEVCUT YOL AĞI (GÜÇLÜ ALGILAMA) ━━━
            # Pathfinder'ın 5x5 penceresinde güvenilir algılama için
            # yol sinyalinin yeterince geniş yayılması gerekir.
            if highway_grp == 1:
                _apply_influence(road_network, y, x, radius=5, intensity=1.0) # Otoyol — en geniş
            elif highway_grp == 2:
                _apply_influence(road_network, y, x, radius=4, intensity=0.9) # Devlet Yolu
            elif highway_grp == 3:
                _apply_influence(road_network, y, x, radius=3, intensity=0.7) # İl Yolu
            elif highway_grp == 4:
                _apply_influence(road_network, y, x, radius=2, intensity=0.5) # Köy Yolu

    # Normalize (0-1 aralığına sığdır)
    for layer in (hydrology, settlement, vegetation, landcover, flood_risk, road_network, restricted):
        mx = layer.max()
        if mx > 1:
            layer /= mx

    if progress_cb:
        progress_cb("🗺️ Arazi ve altyapı verileri başarıyla işlendi")

    print(f"[OSM] ✓ Su: {water_count} | Yerleşim: {settle_count} | Özel/Kamu Alanı: {restricted_count} | "
          f"Bitki: {veg_count} | Tarım: {farm_count} | Koruma: {protected_count} | "
          f"Yol: {road_count} | Köprü: {len(bridge_list)} | Tünel: {len(tunnel_list)}")

    return {
        "hydrology": np.clip(hydrology, 0, 1),
        "settlement": np.clip(settlement, 0, 1),
        "vegetation": np.clip(vegetation, 0, 1),
        "landcover": np.clip(landcover, 0, 1),
        "flood_risk": np.clip(flood_risk, 0, 1),
        "road_network": np.clip(road_network, 0, 1),
        "restricted": np.clip(restricted, 0, 1),
        "restricted_polygons": restricted_polygons,
        "bridges": bridge_list,
        "tunnels": tunnel_list,
    }

