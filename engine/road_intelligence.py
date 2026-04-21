"""
GeoPath Engine — Mühendislik Karar Zekâsı (KGM Road Intelligence)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
KGM Standartlarına göre mühendislik karar noktalarını tespit eder.
Yapay ceza/ödül yoktur. Ekonomik kararlar 2026 Poz Fiyatlarına dayalıdır.
"""

import math
import numpy as np


def _grid_to_ll(y, x, bounds, gs):
    lat = bounds[1][0] - (y / (gs - 1)) * (bounds[1][0] - bounds[0][0])
    lng = bounds[0][1] + (x / (gs - 1)) * (bounds[1][1] - bounds[0][1])
    return lat, lng


def _haversine(lat1, lon1, lat2, lon2):
    R = 6371.0
    rl1, rl2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lat2 - lat1)
    dn = math.radians(lon2 - lon1)
    a = math.sin(dl / 2) ** 2 + math.cos(rl1) * math.cos(rl2) * math.sin(dn / 2) ** 2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def analyze_engineering_decisions(route, layers, full_path, bounds, gs):
    """
    KGM Standartlarına göre mühendislik karar noktaları tespiti.
    """
    if not full_path or len(full_path) < 10:
        return []

    decisions = []
    elevation = layers.get("elevation")
    hydrology = layers.get("hydrology")
    slope_l = layers.get("slope")
    settlement = layers.get("settlement")
    road_net = layers.get("road_network")

    n = len(full_path)
    check_step = max(1, n // 50)
    total_km = 0.0
    p_lat, p_lng = _grid_to_ll(full_path[0][0], full_path[0][1], bounds, gs)

    was_on_road = False
    was_in_water = False
    was_in_settle = False
    steep_streak = 0
    steep_s_km = 0.0
    steep_s_elev = 0.0

    for i in range(1, n):
        y, x = full_path[i]
        lat, lng = _grid_to_ll(y, x, bounds, gs)
        step_km = _haversine(p_lat, p_lng, lat, lng)
        total_km += step_km
        p_lat, p_lng = lat, lng

        if slope_l is not None:
            if float(slope_l[y, x]) > 0.6:
                if steep_streak == 0:
                    steep_s_km = total_km
                    steep_s_elev = float(elevation[y, x]) if elevation is not None else 0
                steep_streak += 1
            else:
                if steep_streak > 5:
                    _check_tunnel_decision(decisions, steep_streak, steep_s_km, total_km, steep_s_elev, float(elevation[y,x]), lat, lng)
                steep_streak = 0

        if i % check_step != 0: continue
        km_s = round(total_km, 1)

        # 1. SU GEÇİŞİ (KGM Poz 21.xxx)
        if hydrology is not None:
            h_val = float(hydrology[y, x])
            if h_val > 0.6 and not was_in_water:
                decisions.append({
                    "lat": round(lat, 6), "lng": round(lng, 6), "km": km_s,
                    "type": "bridge" if h_val > 0.8 else "culvert",
                    "icon": "🌉" if h_val > 0.8 else "🔵",
                    "title": "Köprü Gerekli (Poz 21.xxx)" if h_val > 0.8 else "Sanat Yapısı (Menfez) Gerekli",
                    "description": f"KM {km_s}'de yüksek hidrolojik risk (%{round(h_val*100)}).",
                    "engineering_note": "KGM §2.4 uyarınca 100 yıllık debi hesabı yapılmalıdır."
                })
            was_in_water = h_val > 0.6

        # 2. MEVCUT YOLA BAĞLANTI (KGM Poz 15.xxx / 21.xxx)
        if road_net is not None:
            r_val = float(road_net[y, x])
            is_on_road = r_val > 0.4
            if is_on_road and not was_on_road:
                decisions.append({
                    "lat": round(lat, 6), "lng": round(lng, 6), "km": km_s,
                    "type": "junction", "icon": "🔀",
                    "title": "Mevcut Yola Bağlantı",
                    "description": f"KM {km_s}'de mevcut koridora güvenli bağlantı noktası.",
                    "engineering_note": "KGM Kavşak Tasarım Rehberi (2022) standartları uygulanmalı."
                })
            was_on_road = is_on_road

        # 3. YERLEŞİM (Kamulaştırma Analizi)
        if settlement is not None:
            s_val = float(settlement[y, x])
            if s_val > 0.6 and not was_in_settle:
                decisions.append({
                    "lat": round(lat, 6), "lng": round(lng, 6), "km": km_s,
                    "type": "bypass", "icon": "🏘️",
                    "title": "Yerleşim Geçişi (Kamulaştırma)",
                    "description": f"KM {km_s}'de yoğun yerleşim geçişi. Kamulaştırma maliyeti tırmanabilir.",
                    "engineering_note": "Çevre yolu alternatifi ekonomik olarak karşılaştırılmalıdır."
                })
            was_in_settle = s_val > 0.6

    return decisions


def _check_tunnel_decision(decisions, streak, s_km, e_km, s_elev, e_elev, lat, lng):
    length = round(e_km - s_km, 2)
    if length < 0.4: return

    # 2026 Poz Karşılaştırması
    t_cost = round(length * 180, 1) # 180 M/km
    r_cost = round(length * 1.8 * 40.7, 1) # Dolanma ~%80 daha uzun ve yeni inşaat

    rec = "Tünel daha ekonomik (Poz 18.xxx)" if t_cost < r_cost else "Dolanma (Greenfield) daha ekonomik"
    decisions.append({
        "lat": round(lat, 6), "lng": round(lng, 6), "km": round(s_km, 1),
        "type": "tunnel_vs_detour", "icon": "🚇",
        "title": f"Mühendislik Kararı: Tünel ({length} km)",
        "description": f"Tünel: ~{t_cost} M₺ vs Dolanma: ~{r_cost} M₺. Öneri: {rec}",
        "engineering_note": "KGM Teknik §3.1 uyarınca tünel portal yerleşimleri incelenmelidir."
    })
