"""
GeoPath Engine — Trafik Güvenliği ve Kış Operasyonları
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Kaynak: KGM Trafik Güvenliği Dairesi Bşk. + MGM Karayolları Hava Tahmin Sistemi
Alt Modüller:
  1. Kaza Kara Noktası Analizi (KKNO)
  2. Çığ Risk Bölgeleri (Kırmızı/Mavi/Beyaz)
  3. Karla Mücadele Lojistik Yönetimi
  4. Tuz Stok Hesaplama
  5. Kaçış Rampası Yerleşim Analizi
  6. Trafik İşaretleme Standart Denetimi
"""

import math
import numpy as np


# ═══════════════════════════════════════════════════════════
# KAZA KARA NOKTASI ANALİZİ (KKNO)
# ═══════════════════════════════════════════════════════════

# KGM 2025 Kaza Kara Noktaları Referans Verileri
CRITICAL_SPOTS_2025 = [
    {"id": 1, "province": "Muğla", "district": "Köyceğiz", "road": "400-03", "km": "31+680",
     "type": "Yoldan çıkma", "cause": "Yetersiz dever + dar kurp"},
    {"id": 2, "province": "Antalya", "district": "Manavgat", "road": "400-06", "km": "180+200",
     "type": "Karşılıklı çarpışma", "cause": "Yetersiz geçiş görüş mesafesi"},
]


def analyze_accident_risk(route, layers, bounds, grid_size):
    """
    Güzergah üzerindeki kaza risk noktalarını tespit eder.
    Geometrik kusurlar + risk faktörleri birleştirilerek
    potansiyel kaza kara noktaları belirlenir.
    
    Returns
    -------
    dict: {hotspots, risk_score, escape_ramp_suggestions, sign_requirements}
    """
    coords = route.get("coords", [])
    distance_km = route.get("distance_km", 0)
    max_slope = route.get("max_slope_pct", 0)
    
    hotspots = []
    escape_ramp_points = []
    sign_requirements = []
    
    if not coords or len(coords) < 10:
        return {"hotspots": [], "risk_score": 0, "escape_ramp_suggestions": [],
                "sign_requirements": []}
    
    gs = grid_size
    lat_range = bounds[1][0] - bounds[0][0]
    lng_range = bounds[1][1] - bounds[0][1]
    
    slope_layer = layers.get("slope", np.zeros((gs, gs)))
    hydro_layer = layers.get("hydrology", np.zeros((gs, gs)))
    settlement_layer = layers.get("settlement", np.zeros((gs, gs)))
    
    # ── Her kontrol noktasında risk faktörlerini analiz et ──
    check_step = max(1, len(coords) // 40)
    consecutive_steep = 0
    
    for i in range(0, len(coords), check_step):
        lat, lng = coords[i]
        km = round(i / len(coords) * distance_km, 1)
        
        y = int((bounds[1][0] - lat) / lat_range * (gs - 1))
        x = int((lng - bounds[0][1]) / lng_range * (gs - 1))
        y = max(0, min(gs - 1, y))
        x = max(0, min(gs - 1, x))
        
        slope_val = float(slope_layer[y, x])
        hydro_val = float(hydro_layer[y, x])
        settle_val = float(settlement_layer[y, x])
        
        risk_factors = []
        risk_score = 0
        
        # Dik iniş → ağır araç freni yetersiz kalabilir
        if slope_val > 0.65:
            risk_factors.append("Çok dik iniş — ağır araç fren riski")
            risk_score += 40
            consecutive_steep += 1
        elif slope_val > 0.4:
            risk_factors.append("Dik eğim — hız kontrolü gerektiriyor")
            risk_score += 20
            consecutive_steep += 1
        else:
            consecutive_steep = 0
        
        # Uzun süren dik iniş → kaçış rampası gerekli
        if consecutive_steep >= 3 and slope_val > 0.5:
            escape_ramp_points.append({
                "lat": lat, "lng": lng, "km": km,
                "reason": f"Ardışık dik iniş ({consecutive_steep} kontrol noktası)",
                "type": "escape_ramp",
                "icon": "🚧",
            })
        
        # Yerleşim yakını → hız sınır levhası
        if settle_val > 0.5:
            risk_factors.append("Yerleşim yakını — yaya/araç çıkış riski")
            risk_score += 15
            sign_requirements.append({
                "lat": lat, "lng": lng, "km": km,
                "type": "speed_limit",
                "sign": "Hız Sınırlaması (50 km/h)",
                "standard": "KGM İşaretleme Std. Kitap 1 — Uyarı Levhası",
            })
        
        # Su yakını → kaygan zemin riski
        if hydro_val > 0.6:
            risk_factors.append("Su geçişi — kaygan zemin ve görüş kısıtı")
            risk_score += 20
            sign_requirements.append({
                "lat": lat, "lng": lng, "km": km,
                "type": "warning",
                "sign": "Kaygan Yol Yüzeyi İkaz Levhası",
                "standard": "KGM İşaretleme Std. Kitap 1 §2.3",
            })
        
        # Dar kurp tespiti (önceki/sonraki koordinatlara bakarak)
        if i > check_step and i < len(coords) - check_step:
            curve_score = _estimate_curve_sharpness(
                coords[i - check_step], coords[i], coords[min(i + check_step, len(coords)-1)]
            )
            if curve_score > 0.7:
                risk_factors.append("Keskin viraj — yoldan çıkma riski")
                risk_score += 30
                sign_requirements.append({
                    "lat": lat, "lng": lng, "km": km,
                    "type": "curve_warning",
                    "sign": "Sağa/Sola Tehlikeli Viraj + Hız Tavsiyesi",
                    "standard": "KGM İşaretleme Std. Kitap 1 — T-1",
                })
        
        if risk_score > 30:
            severity = "high" if risk_score > 60 else "medium" if risk_score > 40 else "low"
            hotspots.append({
                "lat": lat, "lng": lng, "km": km,
                "risk_score": min(100, risk_score),
                "severity": severity,
                "color": "#ef4444" if severity == "high" else "#f59e0b" if severity == "medium" else "#84cc16",
                "factors": risk_factors,
                "recommendation": _get_recommendation(risk_factors),
            })
    
    # Sarsma bandı önerileri
    rumble_strip_points = [
        h for h in hotspots if h["risk_score"] > 50
    ]
    
    overall_risk = round(
        sum(h["risk_score"] for h in hotspots) / max(len(hotspots), 1), 1
    )
    
    return {
        "hotspots": hotspots[:15],  # Maks 15 nokta
        "total_hotspots": len(hotspots),
        "risk_score": min(100, overall_risk),
        "escape_ramp_suggestions": escape_ramp_points[:3],
        "sign_requirements": sign_requirements[:20],
        "rumble_strip_locations": len(rumble_strip_points),
        "summary": f"{len(hotspots)} potansiyel kaza kara noktası tespit edildi. "
                   f"Genel güvenlik skoru: {100 - min(100, overall_risk)}/100.",
    }


# ═══════════════════════════════════════════════════════════
# ÇIĞ RİSK BÖLGELERİ
# ═══════════════════════════════════════════════════════════

AVALANCHE_ZONES = {
    "red":   {"label": "Kırmızı Alan", "return_period": "<30 yıl",
              "risk": "Çok Yüksek", "color": "#dc2626",
              "action": "Güzergah çığ galerisi ile korunmalı veya güzergah kaçınmalı"},
    "blue":  {"label": "Mavi Alan", "return_period": "30-100 yıl",
              "risk": "Yüksek", "color": "#3b82f6",
              "action": "Yapısal koruma (çığ duvarı/saptırıcı) gerekli"},
    "white": {"label": "Beyaz Alan", "return_period": ">100 yıl",
              "risk": "Düşük", "color": "#f0f0f0",
              "action": "Özel önlem gerekmez"},
}

def assess_avalanche_risk(route, layers, bounds, grid_size):
    """
    Güzergah boyunca çığ riski olan bölgeleri tespit eder.
    Yüksek eğim + yüksek rakım + kar yağışı riski birleşimi.
    """
    coords = route.get("coords", [])
    if not coords:
        return {"zones": [], "risk_level": "low"}
    
    gs = grid_size
    lat_range = bounds[1][0] - bounds[0][0]
    lng_range = bounds[1][1] - bounds[0][1]
    elevation = layers.get("elevation", np.zeros((gs, gs)))
    slope = layers.get("slope", np.zeros((gs, gs)))
    
    zones = []
    step = max(1, len(coords) // 30)
    distance_km = route.get("distance_km", 0)
    
    for i in range(0, len(coords), step):
        lat, lng = coords[i]
        km = round(i / len(coords) * distance_km, 1)
        
        y = int((bounds[1][0] - lat) / lat_range * (gs - 1))
        x = int((lng - bounds[0][1]) / lng_range * (gs - 1))
        y = max(0, min(gs - 1, y))
        x = max(0, min(gs - 1, x))
        
        elev_val = float(elevation[y, x])
        slope_val = float(slope[y, x])
        
        # Çığ riski: yüksek rakım (>1500m) + dik eğim (>30°)
        if elev_val > 1800 and slope_val > 0.7:
            zone_type = "red"
        elif elev_val > 1500 and slope_val > 0.5:
            zone_type = "blue"
        elif elev_val > 1200 and slope_val > 0.6:
            zone_type = "blue"
        else:
            continue
        
        zone_info = AVALANCHE_ZONES[zone_type]
        duplicate = any(abs(z["km"] - km) < 1.0 for z in zones)
        if not duplicate:
            zones.append({
                "lat": lat, "lng": lng, "km": km,
                "zone": zone_type,
                "label": zone_info["label"],
                "color": zone_info["color"],
                "risk": zone_info["risk"],
                "action": zone_info["action"],
                "elevation_m": round(elev_val),
                "slope_deg": round(slope_val * 45),
            })
    
    overall = "high" if any(z["zone"] == "red" for z in zones) else \
              "medium" if any(z["zone"] == "blue" for z in zones) else "low"
    
    return {
        "zones": zones,
        "total_zones": len(zones),
        "risk_level": overall,
        "risk_label": {"high": "Yüksek", "medium": "Orta", "low": "Düşük"}.get(overall, "Düşük"),
    }


# ═══════════════════════════════════════════════════════════
# KARLA MÜCADELE LOJİSTİK YÖNETİMİ
# ═══════════════════════════════════════════════════════════

def calculate_winter_ops(route, weather_data=None, region_code="06"):
    """
    Karla mücadele operasyon maliyeti ve kaynak tahmini.
    
    Parameters
    ----------
    route : dict — Rota verileri
    weather_data : dict — Hava durumu (opsiyonel)
    region_code : str — KGM Bölge kodu
    """
    distance_km = route.get("distance_km", 1)
    
    # KGM karla mücadele birim verileri (2025 referans)
    SALT_KG_PER_KM_PER_OP = 150        # kg tuz / km / operasyon
    BRINE_LT_PER_KM_PER_OP = 80        # litre solüsyon / km / operasyon
    AVG_WINTER_OPS_PER_SEASON = 45      # Sezon boyunca ortalama operasyon sayısı
    EQUIPMENT_COST_PER_KM = 12000       # TL / km / sezon
    LABOR_COST_PER_KM = 8000            # TL / km / sezon
    FUEL_COST_PER_KM = 5500             # TL / km / sezon
    
    total_salt_tons = round(
        distance_km * SALT_KG_PER_KM_PER_OP * AVG_WINTER_OPS_PER_SEASON / 1000, 1
    )
    total_brine_m3 = round(
        distance_km * BRINE_LT_PER_KM_PER_OP * AVG_WINTER_OPS_PER_SEASON / 1000, 1
    )
    
    total_cost_tl = distance_km * (EQUIPMENT_COST_PER_KM + LABOR_COST_PER_KM + FUEL_COST_PER_KM)
    salt_cost = total_salt_tons * 850  # ~850 TL/ton
    
    # Bölge bazlı maliyet farkı
    region_factors = {
        "01": 1.0, "06": 1.1, "34": 1.4, "35": 0.9,
        "42": 1.0, "25": 1.3, "53": 1.2,
    }
    region_factor = region_factors.get(region_code, 1.0)
    total_cost_tl *= region_factor
    
    return {
        "season_operations": AVG_WINTER_OPS_PER_SEASON,
        "salt_tons": total_salt_tons,
        "brine_m3": total_brine_m3,
        "total_cost_million_tl": round((total_cost_tl + salt_cost) / 1e6, 2),
        "equipment_cost": round(distance_km * EQUIPMENT_COST_PER_KM * region_factor / 1e6, 3),
        "labor_cost": round(distance_km * LABOR_COST_PER_KM * region_factor / 1e6, 3),
        "fuel_cost": round(distance_km * FUEL_COST_PER_KM * region_factor / 1e6, 3),
        "salt_cost": round(salt_cost / 1e6, 3),
        "region_factor": region_factor,
        "summary": f"Sezonluk karla mücadele: {total_salt_tons} ton tuz, "
                   f"{total_brine_m3} m³ solüsyon, "
                   f"~{round((total_cost_tl + salt_cost) / 1e6, 2)} M₺ toplam maliyet.",
    }


# ═══════════════════════════════════════════════════════════
# YARDIMCI FONKSİYONLAR
# ═══════════════════════════════════════════════════════════

def _estimate_curve_sharpness(p1, p2, p3):
    """Üç nokta arasındaki viraj keskinliğini 0-1 ölçer."""
    dx1, dy1 = p2[1] - p1[1], p2[0] - p1[0]
    dx2, dy2 = p3[1] - p2[1], p3[0] - p2[0]
    a1 = math.atan2(dy1, dx1)
    a2 = math.atan2(dy2, dx2)
    da = abs(a2 - a1)
    if da > math.pi: da = 2 * math.pi - da
    return min(1.0, da / (math.pi / 4))


def _get_recommendation(factors):
    """Risk faktörlerine göre iyileştirme önerisi üretir."""
    if any("viraj" in f.lower() for f in factors):
        return "Modern dönel kavşak veya spiral kurp uygulanmalıdır."
    if any("fren" in f.lower() or "iniş" in f.lower() for f in factors):
        return "Kaçış rampası ve sarsma bandı uygulanmalıdır."
    if any("yerleşim" in f.lower() for f in factors):
        return "Hız sınırlaması, yaya geçidi ve aydınlatma planlanmalıdır."
    if any("kaygan" in f.lower() for f in factors):
        return "Oluklu asfalt kaplama ve drenaj iyileştirmesi gereklidir."
    return "Geometrik iyileştirme ve trafik işaretleme planlanmalıdır."
