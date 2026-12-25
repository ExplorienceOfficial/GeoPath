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

def analyze_accident_risk(sta, latlng, grade_pct, curves, V, settlement, structures, junctions):
    """
    Tasarlanan eksenden kaza riski yüksek kesimleri çıkarır.

    sta, latlng, grade_pct, settlement : eksen boyunca eş uzunlukta diziler
    curves     : engine.alignment kurp kayıtları
    structures : engine.structures yapı listesi
    junctions  : ana yol kesişimleri
    """
    from engine.geo import runs
    n = len(sta)
    total_km = sta[-1] / 1000
    idx = lambda s: min(n - 1, int(np.searchsorted(sta, s)))
    spots, ramps, signs = [], [], []

    def put(s, score, factors, rec):
        i = idx(s)
        sev = "high" if score > 60 else "medium" if score > 40 else "low"
        spots.append({"lat": float(latlng[i, 0]), "lng": float(latlng[i, 1]), "km": round(s / 1000, 2),
                      "risk_score": int(min(100, score)), "severity": sev,
                      "color": {"high": "#ef4444", "medium": "#f59e0b", "low": "#84cc16"}[sev],
                      "name": f"KM {s / 1000:.1f}", "factors": factors,
                      "description": " · ".join(factors), "recommendation": rec})

    def sign(s, kind, text):
        i = idx(s)
        signs.append({"lat": float(latlng[i, 0]), "lng": float(latlng[i, 1]), "km": round(s / 1000, 2),
                      "type": kind, "sign": text, "standard": "Karayolu Trafik İşaretleme Standartları"})

    # Uzun iniş/çıkış rampaları (%4 ve üzeri; iki yönlü trafikte her rampa bir yön için iniştir)
    steep = np.abs(grade_pct) >= 4.0
    descents = []
    for a, b in runs(steep):
        L = sta[b] - sta[a]
        if L < 500:
            continue
        g = float(np.mean(np.abs(grade_pct[a:b + 1])))
        descents.append((sta[a], sta[b], g))
        foot = sta[b] if np.mean(grade_pct[a:b + 1]) < 0 else sta[a]
        sign(sta[a], "steep_grade", f"Eğimli yol: %{g:.0f}, {L / 1000:.1f} km")
        if L * g >= 6000:      # ör. %6 × 1000 m: fren ısınması başlar
            i = idx(foot)
            ramps.append({"lat": float(latlng[i, 0]), "lng": float(latlng[i, 1]), "km": round(foot / 1000, 2),
                          "length_m": round(L), "type": "escape_ramp", "icon": "🚧",
                          "reason": f"Ortalama %{g:.1f} eğimle {L:.0f} m kesintisiz iniş; "
                                    "freni arızalanan ağır taşıtlar için kaçış rampası gerekir."})
    for c in curves:
        s, f, score = c["station_m"], [], 0
        drop = V - c["safe_speed_kmh"]
        if drop >= 10:
            score += 20 + 1.5 * drop
            f.append(f"R={c['R']:.0f} m kurpta güvenli hız {c['safe_speed_kmh']} km/sa (tasarım {V})")
            sign(c["start_m"], "curve_warning", f"Tehlikeli viraj + {c['safe_speed_kmh']} km/sa tavsiye hız")
        if not c["ssd_ok"]:
            score += 15
            f.append(f"Görüş mesafesi {c['ssd_available']:.0f} m < {c['ssd_required']} m")
        if any(a - 100 <= s <= b + 200 for a, b, _ in descents):
            score += 20
            f.append("Uzun rampa üzerinde veya sonunda kurp")
        if score >= 35:
            put(s, score, f, "Yarıçap büyütülmeli; mümkün değilse hız sınırı, dever ve otokorkuluk uygulanmalı.")
    for j in junctions:
        i = idx(j["station_m"])
        if abs(grade_pct[i]) > 4 or settlement[i] > 0.4:
            put(j["station_m"], 45, ["Ana yol kesişimi", "eğimli kesimde" if abs(grade_pct[i]) > 4
                                     else "yerleşim içinde"],
                "Hemzemin yerine farklı seviyeli kavşak veya sinyalizasyon değerlendirilmeli.")
    for a, b in runs(settlement > 0.4):
        L = sta[b] - sta[a]
        if L > 100:
            put((sta[a] + sta[b]) / 2, 35 + min(25, L / 100), [f"{L:.0f} m yerleşim geçişi — yaya ve yerel trafik"],
                "Hız sınırı, yaya geçidi ve aydınlatma planlanmalı.")
            sign(sta[a], "speed_limit", "Meskun mahal — 50 km/sa")
    for t in structures:
        if t["type"] == "tunnel" and t["length_m"] > 500:
            sign(t["start_m"], "tunnel", f"Tünel {t['length_m']} m — far yakınız")

    # Ardışık virajlar sürücü için tek bir tehlikeli kesimdir: 300 m içindekiler en ağırıyla anılır.
    merged = []
    for h in sorted(spots, key=lambda h: h["km"]):
        if merged and h["km"] - merged[-1]["last"] <= 0.3:
            m = merged[-1]
            m["last"] = h["km"]
            if h["risk_score"] > m["risk_score"]:
                merged[-1] = {**h, "last": h["km"]}
        else:
            merged.append({**h, "last": h["km"]})
    spots = sorted(({k: v for k, v in m.items() if k != "last"} for m in merged), key=lambda h: -h["risk_score"])
    # Yol uzunluğuna göre normalize: km başına ağırlıklı risk yoğunluğu
    dens = sum(h["risk_score"] for h in spots) / max(total_km, 1.0)
    overall = round(100 * (1 - np.exp(-dens / 60)))
    return {
        "hotspots": sorted(spots[:15], key=lambda h: h["km"]), "total_hotspots": len(spots),
        "risk_score": int(overall), "escape_ramp_suggestions": ramps[:5],
        "sign_requirements": signs[:40],
        "rumble_strip_locations": sum(h["risk_score"] > 50 for h in spots),
        "summary": f"{len(spots)} riskli kesim. Güvenlik skoru {100 - overall}/100.",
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

def assess_avalanche_risk(sta, latlng, elevation, uphill_slope):
    """
    Çığ, yolun üstündeki yamaçtan gelir: 300 m çevredeki en dik arazi eğimi ve rakım.
    uphill_slope: oran (0.6 = %60 ≈ 31°). Çığ başlangıç bölgeleri tipik olarak 28–50°.
    """
    from engine.geo import runs
    red = (elevation > 1800) & (uphill_slope > 0.60)
    blue = (elevation > 1400) & (uphill_slope > 0.50) & ~red
    zones = []
    for kind, mask in (("red", red), ("blue", blue)):
        for a, b in runs(mask):
            if sta[b] - sta[a] < 60:
                continue
            i = (a + b) // 2
            z = AVALANCHE_ZONES[kind]
            zones.append({"lat": float(latlng[i, 0]), "lng": float(latlng[i, 1]), "km": round(sta[i] / 1000, 2),
                          "length_m": round(sta[b] - sta[a]), "zone": kind, "label": z["label"],
                          "color": z["color"], "risk": z["risk"], "action": z["action"],
                          "elevation_m": round(float(elevation[i])),
                          "slope_deg": round(math.degrees(math.atan(float(uphill_slope[i])))),
                          "description": f"{sta[b] - sta[a]:.0f} m boyunca çığ yamacı altında. {z['action']}"})
    zones.sort(key=lambda z: z["km"])
    level = "high" if red.any() and any(z["zone"] == "red" for z in zones) else "medium" if zones else "low"
    return {"zones": zones, "total_zones": len(zones), "risk_level": level,
            "risk_label": {"high": "Yüksek", "medium": "Orta", "low": "Düşük"}[level]}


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
# ACİL KAÇIŞ RAMPASI TASARIMI — KGM 2022 Sayfa 60-62
# ═══════════════════════════════════════════════════════════

def calculate_escape_ramp_design(entry_speed_kmh, grade_pct, material="pea_gravel"):
    """
    Acil kaçış rampası fiziksel ve geometrik boyutlarını hesaplar.
    
    KGM Formülü: L = V^2 / [254 * (R ± G) / 100]
    (Burada R: Yuvarlanma direnci eşdeğer eğimi)
    """
    # Malzeme yuvarlanma direnci katsayıları (R) - KGM Sayfa 61
    materials = {
        "concrete": 1.0,         # Beton kaplama
        "asphalt": 1.2,          # Asfalt
        "crushed_stone": 5.0,    # Kırılmış taş
        "sand": 15.0,            # Kum
        "pea_gravel": 25.0       # Bezelye çakılı (Önerilen tutucu yatak)
    }
    
    R = materials.get(material, 25.0)
    
    # Efektif direnç eğimi: R + G (Rampa yukarı doğruysa G pozitiftir)
    effective_resistance = R + grade_pct
    
    if effective_resistance <= 0:
        return {"feasible": False, "error": "Rampa eğimi (G) çok negatif, araç durdurulamaz!"}
        
    L_required = (entry_speed_kmh ** 2) / (254 * (effective_resistance / 100))
    
    return {
        "feasible": True,
        "entry_speed_kmh": entry_speed_kmh,
        "ramp_grade_pct": grade_pct,
        "material": material,
        "rolling_resistance_pct": R,
        "required_length_m": round(L_required, 1),
        "geometry_rules": {
            "min_entry_width_m": 8.0,
            "max_deflection_angle_deg": 5.0,
            "straight_approach_m": "9-12",
            "bed_depth_m": 1.0,
            "service_road_width_m": 3.0
        }
    }
