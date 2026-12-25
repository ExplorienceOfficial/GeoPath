"""
GeoPath Engine — İnşaat Analiz Modülü (KGM Standartları)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Maliyet ve Süre Tahmini:
  - Kaynak: KGM 2026 Birim Fiyat Cetveli ve Teknik Standartları
  - Yapay zorluk çarpanı veya ceza parametresi YOKTUR.
  - Tüm veriler fiziksel miktarlar üzerinden hesaplanır.
"""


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
    new = [s for s in route.get("structures", []) if not s.get("existing")]
    tunnel_km = sum(s["length_m"] for s in new if s["type"] == "tunnel") / 1000.0
    bridge_km = sum(s["length_m"] for s in new if s["type"] in ("bridge", "viaduct")) / 1000.0
    # Mevcut yolun yenilenmesi yeni inşaattan ~3 kat hızlıdır
    on_road_km = route.get("on_road_km", 0)
    road_km = max(0.0, distance_km - on_road_km - tunnel_km - bridge_km) + on_road_km / 3
    
    # Kritik yol (Parallel scheduling varsayımı ile en uzun kalem baz alınır)
    t_road = road_km / BASE_SPEED_KM_PER_MONTH
    # Tüneller iki ağızdan, köprüler birden çok ekiple ilerler
    t_tunnel = tunnel_km * TUNNEL_MONTHS_PER_KM / 2
    t_bridge = bridge_km * BRIDGE_MONTHS_PER_KM / 2
    
    # Toplam süre (Kritik yolların %70 paralel yürütüldüğü varsayımı)
    # En uzun kalem kritik yoldur; diğerlerinin %30'u paralel yürütülemez.
    parts = [t_road, t_tunnel, t_bridge]
    total_months = max(6.0, max(parts) + 0.3 * (sum(parts) - max(parts)))
    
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
        # Mevsim yalnızca başlangıcı etkiler; bir yıldan uzun işte etki yıl ortalamasına yaklaşır.
        start_eff = SEASON_EFFICIENCY.get(season_info.get("key"), 1.0)
        yearly = sum(SEASON_EFFICIENCY.values()) / len(SEASON_EFFICIENCY)
        w = min(1.0, 3.0 / total_months)
        efficiency = round(w * start_eff + (1 - w) * yearly, 2)

    adjusted_months = round(total_months / efficiency, 1)

    return {
        "total_months": round(total_months, 1),
        "adjusted_months": adjusted_months,
        "phases": phases,
        "difficulty_factor": round(total_months / max(distance_km / BASE_SPEED_KM_PER_MONTH, 0.5), 2),
        "season_efficiency": efficiency,
        "season_label": season_label,
        "years": round(adjusted_months / 12, 1),
    }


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
