"""
GeoPath Engine — Trafik & Mevcut Yol Ağı Analizi
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
OSM'den mevcut karayolu ağını çeker ve:
  - Güzergahın mevcut yollara yakınlığını analiz eder
  - Kavşak/bağlantı noktaları önerir
  - Grid üzerinde "altyapı yakınlığı" katmanı oluşturur
"""

import numpy as np
import urllib.request, json, ssl, math

_ssl = ssl.create_default_context()
_ssl.check_hostname = False
_ssl.verify_mode = ssl.CERT_NONE


def fetch_road_network(bounds, grid_size=180, progress_cb=None):
    """
    OSM'den mevcut yol ağını çeker ve grid üzerine yansıtır.

    Returns
    -------
    dict : {
        grid: np.ndarray (0-1, yola yakınlık — 0=yakın, 1=uzak),
        roads: list,
        stats: dict
    }
    """
    if progress_cb:
        progress_cb("🛣️ Mevcut yol ağı analiz ediliyor...")

    gs = grid_size
    road_grid = np.ones((gs, gs), dtype=np.float64)  # 1 = yol yok
    roads = []

    try:
        # Overpass API ile karayollarını çek
        bbox = f"{bounds[0][0]},{bounds[0][1]},{bounds[1][0]},{bounds[1][1]}"
        query = f"""[out:json][timeout:15];
(
  way["highway"~"motorway|trunk|primary|secondary|tertiary"]({bbox});
);
out body;>;out skel qt;"""

        url = "https://overpass-api.de/api/interpreter"
        data = urllib.parse.urlencode({"data": query}).encode()
        req = urllib.request.Request(url, data=data, headers={"User-Agent": "GeoPath-PRO/3.0"})

        with urllib.request.urlopen(req, context=_ssl, timeout=20) as resp:
            osm_data = json.loads(resp.read().decode())

        # Düğümleri topla
        nodes = {}
        for elem in osm_data.get("elements", []):
            if elem["type"] == "node":
                nodes[elem["id"]] = (elem["lat"], elem["lon"])

        # Yolları grid'e yansıt
        lat_range = bounds[1][0] - bounds[0][0]
        lng_range = bounds[1][1] - bounds[0][1]

        for elem in osm_data.get("elements", []):
            if elem["type"] == "way" and "tags" in elem:
                hw_type = elem["tags"].get("highway", "")
                name = elem["tags"].get("name", "İsimsiz yol")
                way_nodes = elem.get("nodes", [])

                road_info = {"type": hw_type, "name": name, "points": []}

                # Yol tipine göre etki yarıçapı
                radius = {"motorway": 8, "trunk": 6, "primary": 5, "secondary": 4, "tertiary": 3}.get(hw_type, 3)

                for nid in way_nodes:
                    if nid in nodes:
                        lat, lng = nodes[nid]
                        road_info["points"].append({"lat": lat, "lng": lng})

                        # Grid koordinatına çevir
                        y = int((bounds[1][0] - lat) / lat_range * (gs - 1))
                        x = int((lng - bounds[0][1]) / lng_range * (gs - 1))
                        y = max(0, min(gs - 1, y))
                        x = max(0, min(gs - 1, x))

                        # Etki alanına yol yakınlığı yaz
                        for dy in range(-radius, radius + 1):
                            for dx in range(-radius, radius + 1):
                                ny, nx = y + dy, x + dx
                                if 0 <= ny < gs and 0 <= nx < gs:
                                    dist = math.sqrt(dy**2 + dx**2)
                                    if dist <= radius:
                                        val = dist / radius  # 0=yol üzeri, 1=uzak
                                        road_grid[ny, nx] = min(road_grid[ny, nx], val)

                if road_info["points"]:
                    roads.append(road_info)

        road_count = len(roads)
        motorway_count = sum(1 for r in roads if r["type"] == "motorway")
        primary_count = sum(1 for r in roads if r["type"] in ("trunk", "primary"))

        print(f"[Traffic] ✓ {road_count} yol bulundu (otoyol: {motorway_count}, ana yol: {primary_count})")

    except Exception as e:
        print(f"[Traffic] Yol ağı verisi alınamadı: {e}")

    # İstatistikler
    covered = float(np.sum(road_grid < 0.5) / road_grid.size * 100)
    stats = {
        "total_roads": len(roads),
        "coverage_pct": round(covered, 1),
        "avg_proximity": round(float(np.mean(road_grid)), 3),
    }

    return {"grid": road_grid, "roads": roads, "stats": stats}


import urllib.parse
