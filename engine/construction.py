"""
GeoPath Engine — İnşaat Analiz Modülü (Construction Analysis)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Üç alt sistem:
  1. İnşaat Süre Tahmini (ay cinsinden)
  2. Köprü / Tünel / Viyadük Otomatik Tespiti
  3. Zemin Sondaj Noktası Önerisi
"""

import numpy as np
import math


# ─── KGM İNŞAAT SÜRE STANDARTLARI ────────────────────
# Kaynak: KGM karayolu proje süre tahmin parametreleri
BASE_SPEED_KM_PER_MONTH = 1.2   # Çift şerit devlet yolu, normal arazi
BRIDGE_MONTHS_PER_UNIT = 6      # Köprü başına ek süre (ay)
TUNNEL_MONTHS_PER_KM = 10       # Tünel km başına (ay)
VIADUCT_MONTHS_PER_KM = 8       # Viyadük km başına (ay)

# Mevsimsel çalışma verimliliği
SEASON_EFFICIENCY = {
    "winter": 0.5,    # Kışta verimlilik düşer (don, kar)
    "spring": 0.8,
    "summer": 1.0,
    "autumn": 0.75,
}


def estimate_construction_time(route, layers, season_info=None):
    """
    İnşaat süresini ay cinsinden tahmin eder.

    Returns
    -------
    dict : {total_months, phases, season_impact, gantt}
    """
    distance_km = route.get("distance_km", 0)
    risk_score = route.get("risk_score", 0)
    max_slope = route.get("max_slope_pct", 0)

    # Zorluk çarpanı (risk arttıkça inşaat yavaşlar)
    difficulty = 1.0 + (risk_score / 100) * 0.8

    # Temel inşaat süresi
    base_months = distance_km / BASE_SPEED_KM_PER_MONTH * difficulty

    # Eğim etkisi (dik arazi daha yavaş)
    if max_slope > 15:
        base_months *= 1.5
    elif max_slope > 8:
        base_months *= 1.25

    # Gantt chart fazları
    phases = [
        {"name": "📋 Proje & Etüd", "months": round(max(2, base_months * 0.08), 1), "color": "#a855f7"},
        {"name": "🏗️ Kamulaştırma", "months": round(max(1, base_months * 0.06), 1), "color": "#f59e0b"},
        {"name": "⛏️ Kazı & Dolgu", "months": round(base_months * 0.30, 1), "color": "#ef4444"},
        {"name": "🪨 Altyapı & Drenaj", "months": round(base_months * 0.15, 1), "color": "#06b6d4"},
        {"name": "🌉 Sanat Yapıları", "months": round(base_months * 0.15, 1), "color": "#3b82f6"},
        {"name": "🛣️ Üstyapı & Asfalt", "months": round(base_months * 0.18, 1), "color": "#10b981"},
        {"name": "🚦 Sinyalizasyon & İşaret", "months": round(max(1, base_months * 0.04), 1), "color": "#f97316"},
        {"name": "✅ Test & Kabul", "months": round(max(1, base_months * 0.04), 1), "color": "#8b5cf6"},
    ]

    total_months = sum(p["months"] for p in phases)

    # Mevsimsel etki
    season_label = ""
    efficiency = 1.0
    if season_info:
        season_label = season_info.get("label", "")
        for key, eff in SEASON_EFFICIENCY.items():
            if key in season_label.lower():
                efficiency = eff
                break

    adjusted_months = round(total_months / efficiency, 1) if efficiency > 0 else total_months

    return {
        "total_months": round(total_months, 1),
        "adjusted_months": adjusted_months,
        "phases": phases,
        "difficulty_factor": round(difficulty, 2),
        "season_efficiency": efficiency,
        "season_label": season_label,
        "years": round(adjusted_months / 12, 1),
    }


def detect_structures(route, layers, bounds, grid_size):
    """
    Güzergah boyunca köprü/tünel/viyadük ihtiyaçlarını otomatik tespit eder.

    Returns
    -------
    list[dict] : Tespit edilen yapılar listesi
    """
    structures = []
    coords = route.get("coords", [])
    if not coords or len(coords) < 5:
        return structures

    elevation = layers.get("elevation", None)
    hydrology = layers.get("hydrology", None)
    slope_layer = layers.get("slope", None)

    if elevation is None:
        return structures

    gs = grid_size
    lat_range = bounds[1][0] - bounds[0][0]
    lng_range = bounds[1][1] - bounds[0][1]

    prev_elev = None
    descent_streak = 0
    ascent_streak = 0
    steep_streak = 0

    for i, (lat, lng) in enumerate(coords):
        y = int((bounds[1][0] - lat) / lat_range * (gs - 1))
        x = int((lng - bounds[0][1]) / lng_range * (gs - 1))
        y = max(0, min(gs - 1, y))
        x = max(0, min(gs - 1, x))

        elev = float(elevation[y, x])
        hydro_val = float(hydrology[y, x]) if hydrology is not None else 0
        slope_val = float(slope_layer[y, x]) if slope_layer is not None else 0

        # ── Köprü Tespiti: Su geçişi ──
        if hydro_val > 0.7:
            # Yakınında zaten köprü eklenmemişse
            duplicate = any(
                abs(s["lat"] - lat) < 0.005 and s["type"] == "bridge"
                for s in structures
            )
            if not duplicate:
                est_length = int(hydro_val * 400 + 50)  # Yaklaşık uzunluk (metre)
                structures.append({
                    "type": "bridge",
                    "icon": "🌉",
                    "title": "Köprü Gerekli",
                    "lat": lat, "lng": lng,
                    "km": round(i / len(coords) * route.get("distance_km", 0), 1),
                    "length_m": est_length,
                    "cost_million_tl": round(est_length * 0.15, 1),  # ~150K ₺/metre
                    "reason": "Güzergah üzerinde nehir/dere geçişi tespit edildi",
                    "construction_months": BRIDGE_MONTHS_PER_UNIT,
                })

        # ── Tünel Tespiti: Çok dik dağ geçişi ──
        if slope_val > 0.8 and elev > 0:
            steep_streak += 1
            if steep_streak >= 5:
                duplicate = any(
                    abs(s["lat"] - lat) < 0.008 and s["type"] == "tunnel"
                    for s in structures
                )
                if not duplicate:
                    est_length = int(steep_streak * 80)
                    structures.append({
                        "type": "tunnel",
                        "icon": "🚇",
                        "title": "Tünel Önerisi",
                        "lat": lat, "lng": lng,
                        "km": round(i / len(coords) * route.get("distance_km", 0), 1),
                        "length_m": est_length,
                        "cost_million_tl": round(est_length * 0.35 / 1000 * TUNNEL_MONTHS_PER_KM, 1),
                        "reason": f"Çok dik yamaç (%{slope_val*100:.0f}) — tünel geçişi ile eğim azaltılır",
                        "construction_months": round(est_length / 1000 * TUNNEL_MONTHS_PER_KM, 1),
                    })
                    steep_streak = 0
        else:
            steep_streak = 0

        # ── Viyadük Tespiti: Derin vadi geçişi ──
        if prev_elev is not None:
            diff = elev - prev_elev
            if diff < -15:
                descent_streak += abs(diff)
            else:
                if descent_streak > 80:
                    duplicate = any(
                        abs(s["lat"] - lat) < 0.008 and s["type"] == "viaduct"
                        for s in structures
                    )
                    if not duplicate:
                        est_length = int(descent_streak * 3)
                        structures.append({
                            "type": "viaduct",
                            "icon": "🏗️",
                            "title": "Viyadük Önerisi",
                            "lat": lat, "lng": lng,
                            "km": round(i / len(coords) * route.get("distance_km", 0), 1),
                            "length_m": est_length,
                            "cost_million_tl": round(est_length * 0.2 / 1000 * VIADUCT_MONTHS_PER_KM, 1),
                            "reason": f"Derin vadi geçişi ({descent_streak:.0f}m yükseklik farkı)",
                            "construction_months": round(est_length / 1000 * VIADUCT_MONTHS_PER_KM, 1),
                        })
                descent_streak = 0

        prev_elev = elev

    return structures


def suggest_drilling_points(route, layers, bounds, grid_size):
    """
    Zemin problemi yüksek bölgelerde sondaj noktaları önerir.

    Returns
    -------
    list[dict] : Önerilen sondaj noktaları
    """
    drilling_points = []
    coords = route.get("coords", [])
    if not coords:
        return drilling_points

    soil = layers.get("soil", None)
    if soil is None:
        return drilling_points

    gs = grid_size
    lat_range = bounds[1][0] - bounds[0][0]
    lng_range = bounds[1][1] - bounds[0][1]

    last_drill_km = -999
    distance_km = route.get("distance_km", 0)

    for i, (lat, lng) in enumerate(coords):
        km = i / len(coords) * distance_km

        y = int((bounds[1][0] - lat) / lat_range * (gs - 1))
        x = int((lng - bounds[0][1]) / lng_range * (gs - 1))
        y = max(0, min(gs - 1, y))
        x = max(0, min(gs - 1, x))

        soil_val = float(soil[y, x])

        # Her 2km'de bir ve zemin riski yüksekse sondaj öner
        if soil_val > 0.5 and (km - last_drill_km) > 2.0:
            depth = 10 + int(soil_val * 20)  # 10-30m derinlik
            cost = round(depth * 0.008, 2)   # ~8K ₺/metre

            drilling_points.append({
                "lat": lat, "lng": lng,
                "km": round(km, 1),
                "soil_risk": round(soil_val, 2),
                "depth_m": depth,
                "cost_tl": cost,
                "reason": f"Zemin riski yüksek ({soil_val*100:.0f}/100) — jeoteknik sondaj önerilir",
            })
            last_drill_km = km

    # En önemliden sırala
    drilling_points.sort(key=lambda x: x["soil_risk"], reverse=True)

    return drilling_points
