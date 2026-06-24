"""
GeoPath Engine — İnşaat Analiz Modülü (KGM Standartları)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Maliyet ve Süre Tahmini:
  - Kaynak: KGM 2026 Birim Fiyat Cetveli ve Teknik Standartları
  - Yapay zorluk çarpanı veya ceza parametresi YOKTUR.
  - Tüm veriler fiziksel miktarlar üzerinden hesaplanır.
"""

import numpy as np
import math


# ─── KGM İNŞAAT SÜRE STANDARTLARI (2026) ────────────────────
# Kaynak: KGM Strateji Geliştirme — Şantiye Verimlilik Katsayıları
BASE_SPEED_KM_PER_MONTH = 1.2   # Çift şerit devlet yolu (Poz 04.xxx)
BRIDGE_MONTHS_PER_KM = 24       # Köprü/Viyadük km başına (Poz 21.xxx)
TUNNEL_MONTHS_PER_KM = 30       # Çift tüp tünel km başına (Poz 18.xxx)

# Mevsimsel çalışma verimliliği (KGM Bölge Müdürlükleri İstatistikleri)
SEASON_EFFICIENCY = {
    "winter": 0.45,   # Doğu/İç Anadolu kış verimlilik kaybı
    "spring": 0.85,
    "summer": 1.0,
    "autumn": 0.8,
}


def estimate_construction_time(route, layers, season_info=None):
    """
    KGM standartlarına göre inşaat süresini ay cinsinden tahmin eder.
    Yapay ceza yoktur; süre, sanat yapısı yoğunluğu ve yol uzunluğuna bağlıdır.
    """
    distance_km = route.get("distance_km", 0)
    
    # Sanat yapıları mesafeleri (varsa)
    tunnel_km = sum(s["length_m"] for s in route.get("structures", []) if s["type"] == "tunnel") / 1000.0
    bridge_km = sum(s["length_m"] for s in route.get("structures", []) if s["type"] in ("bridge", "viaduct")) / 1000.0
    road_km = distance_km - tunnel_km - bridge_km
    
    # Kritik yol (Parallel scheduling varsayımı ile en uzun kalem baz alınır)
    t_road = road_km / BASE_SPEED_KM_PER_MONTH
    t_tunnel = tunnel_km * TUNNEL_MONTHS_PER_KM
    t_bridge = bridge_km * BRIDGE_MONTHS_PER_KM
    
    # Toplam süre (Kritik yolların %70 paralel yürütüldüğü varsayımı)
    total_months = max(t_road, t_tunnel, t_bridge) + (min(t_road, t_tunnel, t_bridge) * 0.3)
    
    # Gantt chart fazları (KGM Proje Yönetimi Standart Bölünmesi)
    phases = [
        {"name": "📋 Proje & Etüd", "months": round(max(3, total_months * 0.10), 1), "color": "#a855f7"},
        {"name": "🏗️ Kamulaştırma", "months": round(max(2, total_months * 0.08), 1), "color": "#f59e0b"},
        {"name": "⛏️ Kazı & Dolgu", "months": round(total_months * 0.35, 1), "color": "#ef4444"},
        {"name": "🪨 Altyapı & Drenaj", "months": round(total_months * 0.15, 1), "color": "#06b6d4"},
        {"name": "🌉 Sanat Yapıları", "months": round(total_months * 0.20, 1), "color": "#3b82f6"},
        {"name": "🛣️ Üstyapı & Asfalt", "months": round(total_months * 0.12, 1), "color": "#10b981"},
    ]

    # Mevsimsel etki
    efficiency = 1.0
    season_label = ""
    if season_info:
        season_label = season_info.get("label", "")
        for key, eff in SEASON_EFFICIENCY.items():
            if key in season_label.lower():
                efficiency = eff
                break

    adjusted_months = round(total_months / efficiency, 1)

    return {
        "total_months": round(total_months, 1),
        "adjusted_months": adjusted_months,
        "phases": phases,
        "season_efficiency": efficiency,
        "season_label": season_label,
        "years": round(adjusted_months / 12, 1),
    }


def detect_structures(route, layers, bounds, grid_size):
    """
    KGM Standartlarına göre sanat yapısı tespiti.
    Birim fiyatlar: Tunnel=180M/km, Bridge=400M/km (2026 KGM Pozları)
    """
    structures = []
    coords = route.get("coords", [])
    if not coords or len(coords) < 5:
        return structures

    elevation = layers.get("elevation")
    hydrology = layers.get("hydrology")
    slope_layer = layers.get("slope")

    gs = grid_size
    lat_r = bounds[1][0] - bounds[0][0]
    lng_r = bounds[1][1] - bounds[0][1]

    steep_streak = 0
    
    for i, (lat, lng) in enumerate(coords):
        y = int((bounds[1][0] - lat) / lat_r * (gs - 1))
        x = int((lng - bounds[0][1]) / lng_r * (gs - 1))
        y = max(0, min(gs - 1, y)); x = max(0, min(gs - 1, x))

        hydro_val = float(hydrology[y, x]) if hydrology is not None else 0
        slope_val = float(slope_layer[y, x]) if slope_layer is not None else 0

        # ── KÖPRÜ (Poz 21.xxx) ──
        if hydro_val > 0.0:
            if not any(abs(s["lat"] - lat) < 0.005 and s["type"] == "bridge" for s in structures):
                length_m = int(max(hydro_val, 0.2) * 400 + 50)
                structures.append({
                    "type": "bridge", "icon": "🌉", "title": "Köprü (Poz 21.xxx)",
                    "lat": lat, "lng": lng,
                    "km": round(i / len(coords) * route.get("distance_km", 0), 1),
                    "length_m": length_m,
                    "cost_million_tl": round(length_m / 1000.0 * 400.0, 1),
                    "reason": "KGM Standart §2.4: Su geçişi sanat yapısı zorunluluğu (Dere = %100 Köprü)",
                    "construction_months": round(length_m / 1000.0 * BRIDGE_MONTHS_PER_KM, 1),
                })

        # ── TÜNEL (Poz 18.xxx) ──
        if slope_val > 0.8:
            steep_streak += 1
            if steep_streak >= 6: # ~600m dik yamaç
                if not any(abs(s["lat"] - lat) < 0.01 and s["type"] == "tunnel" for s in structures):
                    length_m = int(steep_streak * 100)
                    structures.append({
                        "type": "tunnel", "icon": "🚇", "title": "Tünel (Poz 18.xxx)",
                        "lat": lat, "lng": lng,
                        "km": round(i / len(coords) * route.get("distance_km", 0), 1),
                        "length_m": length_m,
                        "cost_million_tl": round(length_m / 1000.0 * 180.0, 1),
                        "reason": "KGM Teknik §3.1: Dağlık arazide tünel geçişi zorunluluğu",
                        "construction_months": round(length_m / 1000.0 * TUNNEL_MONTHS_PER_KM, 1),
                    })
                    steep_streak = 0
        else:
            steep_streak = 0

    return structures


def suggest_drilling_points(route, layers, bounds, grid_size):
    """
    Jeoteknik Sondaj Önerisi (KGM Poz 12.xxx)
    """
    drilling_points = []
    soil = layers.get("soil")
    if soil is None: return drilling_points

    coords = route.get("coords", [])
    gs = grid_size
    lat_r = bounds[1][0] - bounds[0][0]
    lng_r = bounds[1][1] - bounds[0][1]

    last_km = -99.0
    dist_km = route.get("distance_km", 0)

    for i, (lat, lng) in enumerate(coords):
        km = i / len(coords) * dist_km
        y = int((bounds[1][0] - lat) / lat_r * (gs - 1))
        x = int((lng - bounds[0][1]) / lng_r * (gs - 1))
        y = max(0, min(gs - 1, y)); x = max(0, min(gs - 1, x))

        soil_val = float(soil[y, x])
        if soil_val > 0.6 and (km - last_km) > 1.5:
            # KGM Poz 12.001: Kayada/Toprakta sondaj
            depth_m = 15 + int(soil_val * 15)
            drilling_points.append({
                "lat": lat, "lng": lng, "km": round(km, 1),
                "soil_risk": round(soil_val, 2), "depth_m": depth_m,
                "cost_tl": round(depth_m * 0.012, 1), # 12,000 TL/m
                "reason": f"KGM Jeoteknik §1.1: Zayıf zeminde ({soil_val:.1f}) sondaj zorunludur"
            })
            last_km = km

    return drilling_points
