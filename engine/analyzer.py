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
    
    Returns: dict (distance_km, max_slope_pct, risk_score, cost_tl, 
                   elevation_profile, layer_costs, layer_averages)
    """
    if not path or len(path) < 2:
        return None

    elevation = layers["elevation"]
    slope = layers["slope"]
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

    # Maks eğim yüzdesi (gerçek eğim verisinden)
    max_slope = 0.0
    for i in indices:
        max_slope = max(max_slope, float(slope[path[i][0], path[i][1]]))
    max_slope_pct = round(max_slope * 45, 1)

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

    # ── 5. TAHMİNİ İNŞAAT MALİYETİ (KGM tabanlı) ──
    difficulty = (risk_score / 100) * 0.5 + 0.5
    base_cost_per_km = 24.5  # Milyon ₺ (KGM 2024/2025 çift şeritli yol)
    cost_tl = round(total_km * base_cost_per_km * difficulty, 1)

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
    }
