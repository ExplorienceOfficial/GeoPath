"""
GeoPath Engine — Rota Analiz Modülü (Gerçek Veri Tabanlı)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Rota boyunca her katmanın GERÇEK ortalamasını hesaplayarak
risk puanı, maliyet ve yükseklik profili üretir.
Rastgele veri veya sahte puan üretmez.
"""
import math
import numpy as np


def _haversine(lat1, lon1, lat2, lon2):
    R = 6371.0
    rlat1, rlat2 = math.radians(lat1), math.radians(lat2)
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat/2)**2 + math.cos(rlat1)*math.cos(rlat2)*math.sin(dlon/2)**2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _grid_to_ll(y, x, bounds, gs):
    """Grid koordinatını lat/lng'ye çevir."""
    lat = bounds[1][0] - (y / (gs - 1)) * (bounds[1][0] - bounds[0][0])
    lng = bounds[0][1] + (x / (gs - 1)) * (bounds[1][1] - bounds[0][1])
    return lat, lng


def analyze_route(path, layers, weights, bounds, grid_size):
    """
    Rota yolunu detaylı analiz eder.
    Tüm puanlar, katmanlardaki GERÇEK VERİDEN hesaplanır.
    Maliyet hesabı mevcut yol kullanım oranına göre ayrışır (rehab vs yeni inşaat).
    
    Returns: dict (distance_km, max_slope_pct, risk_score, cost_tl, 
                   elevation_profile, layer_costs, road_usage_ratio)
    """
    if not path or len(path) < 2:
        return None

    elevation = layers["elevation"]
    slope = layers["slope"]
    road_network = layers.get("road_network", None)
    gs = grid_size

    # ── 1. MESAFE HESABI ──
    total_km = 0.0
    cumulative_dist = [0.0]
    for i in range(1, len(path)):
        lat1, lng1 = _grid_to_ll(path[i-1][0], path[i-1][1], bounds, gs)
        lat2, lng2 = _grid_to_ll(path[i][0], path[i][1], bounds, gs)
        d = _haversine(lat1, lng1, lat2, lng2)
        total_km += d
        cumulative_dist.append(total_km)

    # ── 2. YÜKSEKLİK + EĞİM PROFİLİ ──
    sample_count = min(120, len(path))
    indices = np.linspace(0, len(path) - 1, sample_count).astype(int)
    elev_profile = [round(float(elevation[path[i][0], path[i][1]]), 1) for i in indices]
    dist_profile = [round(cumulative_dist[i], 2) for i in indices]

    # Yükseklik istatistikleri (rota boyunca)
    route_elevations = [float(elevation[p[0], p[1]]) for p in path]
    total_ascent = 0.0
    total_descent = 0.0
    for i in range(1, len(route_elevations)):
        diff = route_elevations[i] - route_elevations[i-1]
        if diff > 0:
            total_ascent += diff
        else:
            total_descent += abs(diff)

    # Maks eğim yüzdesi (gerçek fiziksel hesaba göre: dy/dx * 100)
    real_max_grade_pct = 0.0
    for i in range(1, len(path)):
        dz = abs(float(elevation[path[i][0], path[i][1]]) - float(elevation[path[i-1][0], path[i-1][1]]))
        dx_km = cumulative_dist[i] - cumulative_dist[i-1]
        dx_m = dx_km * 1000.0
        if dx_m > 0:
            grade_pct = (dz / dx_m) * 100.0
            if grade_pct > real_max_grade_pct:
                real_max_grade_pct = grade_pct
                
    max_slope_pct = round(real_max_grade_pct, 1)

    # ── 3. KATMAN BAZLI GERÇEK RİSK HESABI ──
    # Her katman için rota boyunca GERÇEK ortalama değer
    layer_keys = ["slope", "seismic", "soil", "hydrology", "vegetation", "settlement"]
    raw_sums = {}     # Toplam ham değer
    layer_avgs = {}   # Ortalama (0-1)
    n = len(path)

    for key in layer_keys:
        if key in layers:
            vals = [float(layers[key][p[0], p[1]]) for p in path]
            raw_sums[key] = sum(vals)
            layer_avgs[key] = sum(vals) / n if n > 0 else 0.0
        else:
            raw_sums[key] = 0.0
            layer_avgs[key] = 0.0

    # Katman maliyetleri — yüzde dağılımı
    total_raw = sum(raw_sums.values()) or 1.0
    layer_costs = {}
    for key in layer_keys:
        val = raw_sums.get(key, 0)
        avg = layer_avgs.get(key, 0)
        layer_costs[key] = {
            "value": round(val, 1),
            "pct": round(val / total_raw * 100, 1),
            "avg": round(avg, 4),           # Ortalama (0-1 arası)
            "score": round(avg * 100, 1),   # 0-100 arası gerçek puan
        }

    # ── 4. TOPLAM RİSK SKORU (Ağırlıklı gerçek verilerin birleşimi) ──
    # Her katmanın etkisini ağırlığına göre topla
    total_weight = sum(weights.get(k, 0) for k in layer_keys if k in layers)
    if total_weight == 0:
        total_weight = 1

    weighted_risk = 0.0
    for key in layer_keys:
        w = weights.get(key, 0)
        avg = layer_avgs.get(key, 0)
        weighted_risk += avg * (w / total_weight)

    # 0-100 arasına ölçeklendir
    risk_score = min(100, max(0, round(weighted_risk * 120)))

    # ── 5. TAHMİNİ İNŞAAT MALİYETİ (Yol Kullanım Oranına Göre) ──
    # Mevcut yol üzerindeki hücrelerin oranını hesapla
    on_road_count = 0
    if road_network is not None:
        for p in path:
            y, x = p
            y_min = max(0, y - 1); y_max = min(gs, y + 2)
            x_min = max(0, x - 1); x_max = min(gs, x + 2)
            if np.max(road_network[y_min:y_max, x_min:x_max]) > 0.15:
                on_road_count += 1
    
    road_usage_ratio = on_road_count / n if n > 0 else 0
    
    # Maliyet: KGM 2026 Birim Fiyat Cetveli (yapay zorluk çarpanı yok)
    #   Yol üzerindeki km → rehabilitasyon: 5.8 M₺/km (KGM Poz 04.xxx)
    #   Yol dışındaki km → yeni inşaat:    40.7 M₺/km (KGM Poz 04.xxx)
    on_road_km = total_km * road_usage_ratio
    off_road_km = total_km * (1 - road_usage_ratio)
    cost_tl = round(on_road_km * 5.8 + off_road_km * 40.7, 1)

    # ── 6. LAT/LNG ROTA KOORDİNATLARI ──
    coords = []
    step = max(1, len(path) // 500)
    for i in range(0, len(path), step):
        lat, lng = _grid_to_ll(path[i][0], path[i][1], bounds, gs)
        coords.append([round(lat, 6), round(lng, 6)])
    if path[-1] != path[-step if step < len(path) else 0]:
        lat, lng = _grid_to_ll(path[-1][0], path[-1][1], bounds, gs)
        coords.append([round(lat, 6), round(lng, 6)])

    return {
        "coords": coords,
        "distance_km": round(total_km, 2),
        "max_slope_pct": max_slope_pct,
        "risk_score": int(risk_score),
        "cost_million_tl": cost_tl,
        "elevation_profile": elev_profile,
        "dist_profile": dist_profile,
        "layer_costs": layer_costs,
        "total_ascent_m": round(total_ascent, 0),
        "total_descent_m": round(total_descent, 0),
        "settlement_impact": layer_costs.get("settlement", {}).get("score", 0),
        "road_usage_ratio": round(road_usage_ratio, 3),
        "on_road_km": round(on_road_km, 2),
        "off_road_km": round(off_road_km, 2),
    }
