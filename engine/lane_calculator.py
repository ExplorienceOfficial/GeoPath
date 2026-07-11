"""
GeoPath Engine — Mühendislik Tabanlı Şerit Sayısı Hesaplama Modülü
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Kaynak: AASHTO Highway Capacity Manual (HCM 6th Ed.) + KGM 2022 Karayolu Tasarım El Kitabı

Temel Formül (Tek yön için gerekli şerit sayısı):
  N = DDHV / (c_i × f_w × f_HV × f_p)

  DDHV  = YOGT × K × D    (Yönlü Tasarım Saatlik Hacmi)
  K     = Pik saat oranı (yılın en yoğun 30. saatinin YOGT'ye oranı)
  D     = Yönsel dağılım oranı (yoğun yön payı)
  c_i   = İdeal şerit kapasitesi (LOS hedefine göre, araç/saat/şerit)
  f_w   = Şerit genişliği ve yan boşluk düzeltme katsayısı
  f_HV  = Ağır araç düzeltme katsayısı = 1 / (1 + P_HV × (E_HV - 1))
  f_p   = Sürücü popülasyonu düzeltme katsayısı

Alt Modüller:
  1. AADT 20-Yıl Projeksiyonu
  2. Arazi Bazlı PCE (Passenger Car Equivalent) Hesabı
  3. LOS Hedefine Göre Kapasite Seçimi
  4. Tırmanma Şeridi Analizi (Climbing Lane)
  5. Maliyet-Fayda Optimizasyonu
  6. Segment Bazlı Şerit Dağılımı
"""

import math

# ═══════════════════════════════════════════════════════════
# 1. SABITLER ve REFERANS TABLOLARI
# ═══════════════════════════════════════════════════════════

# K-Faktörü — Pik saat oranı (KGM 2022 Tablo 2-2)
K_FACTORS = {
    "otoyol":        0.10,  # Kent dışı otoyol
    "devlet_yolu_1": 0.11,  # Kent dışı bölünmüş devlet yolu
    "devlet_yolu_2": 0.12,  # Kent dışı bölünmemiş devlet yolu
    "il_yolu":       0.14,  # İl yolu / turizm bölgesi
}

# D-Faktörü — Yönsel dağılım oranı (yoğun yön payı)
D_FACTORS = {
    "otoyol":        0.55,  # Otoyolda genellikle daha dengeli
    "devlet_yolu_1": 0.58,
    "devlet_yolu_2": 0.60,
    "il_yolu":       0.60,
}

# İdeal Şerit Kapasitesi (araç/saat/şerit) — LOS Hedefine Göre (HCM 6th Ed.)
# LOS A: Serbest akım, LOS F: Tıkanıklık
IDEAL_CAPACITY_BY_LOS = {
    "otoyol":        {"A": 770,  "B": 1260, "C": 1680, "D": 2010, "E": 2200},
    "devlet_yolu_1": {"A": 600,  "B": 1000, "C": 1370, "D": 1670, "E": 1800},
    "devlet_yolu_2": {"A": 450,  "B": 750,  "C": 1050, "D": 1300, "E": 1400},
    "il_yolu":       {"A": 300,  "B": 500,  "C": 700,  "D": 900,  "E": 1000},
}

# Hedef LOS — Yol sınıfı + arazi tipine göre (KGM 2022 Sayfa 30)
TARGET_LOS = {
    "otoyol":        {"duz": "B", "onduleli": "B", "daglik": "C"},
    "devlet_yolu_1": {"duz": "B", "onduleli": "C", "daglik": "C"},
    "devlet_yolu_2": {"duz": "C", "onduleli": "C", "daglik": "D"},
    "il_yolu":       {"duz": "C", "onduleli": "D", "daglik": "D"},
}

# Binek Araç Eşdeğer Katsayısı (PCE / E_HV) — Arazi tipine göre (HCM Tablo 12-25)
# Bir ağır aracın kaç binek araca eşdeğer olduğu
PCE_BY_TERRAIN = {
    "duz":      1.5,   # Düz arazide 1 kamyon ≈ 1.5 otomobil
    "onduleli": 2.5,   # Ondüleli arazide 1 kamyon ≈ 2.5 otomobil
    "daglik":   4.5,   # Dağlık arazide 1 kamyon ≈ 4.5 otomobil
}

# Şerit genişliği düzeltme katsayısı f_w (HCM Tablo 12-20)
FW_BY_LANE_WIDTH = {
    3.00: 0.88,
    3.25: 0.93,
    3.50: 0.97,
    3.60: 1.00,  # İdeal genişlik
    3.75: 1.00,
}

# Yol sınıfına göre varsayılan şerit genişlikleri (KGM standartları)
DEFAULT_LANE_WIDTH = {
    "otoyol":        3.75,
    "devlet_yolu_1": 3.50,
    "devlet_yolu_2": 3.50,
    "il_yolu":       3.25,
}

# Yol sınıfına göre minimum/maksimum şerit sayıları (toplam, iki yön)
LANE_LIMITS = {
    "otoyol":        {"min": 4, "max": 8},
    "devlet_yolu_1": {"min": 4, "max": 6},
    "devlet_yolu_2": {"min": 2, "max": 4},
    "il_yolu":       {"min": 2, "max": 4},
}

# AADT Büyüme Oranları (yıllık %) — Türkiye ortalaması
GROWTH_RATES = {
    "otoyol":        3.0,   # %3 yıllık büyüme
    "devlet_yolu_1": 2.5,
    "devlet_yolu_2": 2.0,
    "il_yolu":       1.5,
}

# Tırmanma şeridi kriter değerleri
CLIMBING_LANE_CRITERIA = {
    "min_grade_pct":     3.5,   # Minimum eğim (%) — bu eğimin üzerinde analiz başlar
    "min_length_m":      300,   # Minimum rampa uzunluğu (m)
    "speed_reduction":   15,    # Ağır araç hız düşüşü (km/h) — bu kadar düşerse şerit gerekir
}


# ═══════════════════════════════════════════════════════════
# 2. YARDIMCI FONKSİYONLAR
# ═══════════════════════════════════════════════════════════

def _estimate_terrain_type(avg_grade_pct):
    """Ortalama eğim yüzdesinden arazi tipini tahmin eder."""
    if avg_grade_pct <= 2.0:
        return "duz"
    elif avg_grade_pct <= 5.0:
        return "onduleli"
    else:
        return "daglik"


def _project_aadt(current_aadt, years=20, growth_rate_pct=2.5):
    """
    AADT'yi yıllık bileşik büyüme oranıyla geleceğe taşır.
    Formül: AADT_future = AADT_current × (1 + r)^n
    """
    r = growth_rate_pct / 100.0
    return int(current_aadt * ((1 + r) ** years))


def _get_fw(lane_width_m):
    """Şerit genişliği düzeltme katsayısını döndürür (enterpolasyon ile)."""
    widths = sorted(FW_BY_LANE_WIDTH.keys())
    if lane_width_m >= widths[-1]:
        return 1.0
    if lane_width_m <= widths[0]:
        return FW_BY_LANE_WIDTH[widths[0]]
    
    # Doğrusal enterpolasyon
    for i in range(len(widths) - 1):
        if widths[i] <= lane_width_m <= widths[i + 1]:
            w1, w2 = widths[i], widths[i + 1]
            f1, f2 = FW_BY_LANE_WIDTH[w1], FW_BY_LANE_WIDTH[w2]
            ratio = (lane_width_m - w1) / (w2 - w1)
            return f1 + ratio * (f2 - f1)
    return 1.0


def _get_fhv(heavy_vehicle_pct, terrain_type):
    """
    Ağır araç düzeltme katsayısını hesaplar.
    f_HV = 1 / (1 + P_HV × (E_HV - 1))
    
    P_HV: Ağır araç oranı (0-1)
    E_HV: Binek araç eşdeğer katsayısı (PCE)
    """
    p_hv = heavy_vehicle_pct / 100.0
    e_hv = PCE_BY_TERRAIN.get(terrain_type, 2.5)
    denom = 1.0 + p_hv * (e_hv - 1.0)
    if denom <= 0:
        return 0.5
    return 1.0 / denom


# ═══════════════════════════════════════════════════════════
# 3. ANA HESAPLAMA FONKSİYONU
# ═══════════════════════════════════════════════════════════

def calculate_optimal_lanes(road_class, aadt, terrain_type=None, avg_grade_pct=0,
                            distance_km=1, heavy_vehicle_pct=15,
                            lane_width_m=None, driver_factor=1.0,
                            projection_years=20, elevation_profile=None):
    """
    AASHTO/KGM standartlarına göre optimal şerit sayısını hesaplar.
    
    Parameters
    ----------
    road_class : str — Yol sınıfı ('otoyol', 'devlet_yolu_1', 'devlet_yolu_2', 'il_yolu')
    aadt : int — Mevcut Yıllık Ortalama Günlük Trafik (araç/gün)
    terrain_type : str — Arazi tipi ('duz', 'onduleli', 'daglik') — None ise avg_grade_pct'den tahmin
    avg_grade_pct : float — Ortalama eğim yüzdesi
    distance_km : float — Güzergah uzunluğu (km)
    heavy_vehicle_pct : float — Ağır araç oranı (%)
    lane_width_m : float — Şerit genişliği (m) — None ise yol sınıfından alınır
    driver_factor : float — Sürücü popülasyonu katsayısı f_p (0.85-1.0)
    projection_years : int — AADT projeksiyon yılı
    elevation_profile : list — Eğim profili [{km, grade}, ...] — tırmanma şeridi analizi için
    
    Returns
    -------
    dict : Detaylı şerit analiz raporu
    """
    # ── Varsayılanları doldur ──
    if road_class not in K_FACTORS:
        road_class = "devlet_yolu_2"
    
    if terrain_type is None:
        terrain_type = _estimate_terrain_type(avg_grade_pct)
    
    if lane_width_m is None:
        lane_width_m = DEFAULT_LANE_WIDTH.get(road_class, 3.50)
    
    # ── ADIM 1: AADT Projeksiyonu (20 yıl sonrası) ──
    growth_rate = GROWTH_RATES.get(road_class, 2.5)
    aadt_current = aadt
    aadt_projected = _project_aadt(aadt, projection_years, growth_rate)
    
    # ── ADIM 2: Tasarım Saatlik Hacmi (DDHV) ──
    K = K_FACTORS.get(road_class, 0.12)
    D = D_FACTORS.get(road_class, 0.60)
    
    # DHV = AADT_projected × K
    dhv = aadt_projected * K
    # DDHV = DHV × D (yoğun yön)
    ddhv = dhv * D
    
    # ── ADIM 3: Düzeltme Katsayıları ──
    f_w = _get_fw(lane_width_m)
    f_hv = _get_fhv(heavy_vehicle_pct, terrain_type)
    f_p = max(0.85, min(1.0, driver_factor))
    
    # ── ADIM 4: Hedef LOS ve İdeal Kapasite ──
    target_los = TARGET_LOS.get(road_class, TARGET_LOS["devlet_yolu_2"]).get(terrain_type, "C")
    c_i = IDEAL_CAPACITY_BY_LOS.get(road_class, IDEAL_CAPACITY_BY_LOS["devlet_yolu_2"]).get(target_los, 1400)
    
    # ── ADIM 5: Şerit Sayısı Hesabı ──
    # N = DDHV / (c_i × f_w × f_HV × f_p)
    effective_capacity = c_i * f_w * f_hv * f_p
    
    if effective_capacity > 0:
        N_raw = ddhv / effective_capacity
    else:
        N_raw = 1.0
    
    # Tek yön için şerit sayısı (tavan fonksiyonu)
    N_directional = max(1, math.ceil(N_raw))
    
    # Toplam şerit sayısı (iki yön) — çift sayı olmalı
    N_total = N_directional * 2
    
    # Yol sınıfı limitlerini uygula
    limits = LANE_LIMITS.get(road_class, {"min": 2, "max": 8})
    N_total = max(limits["min"], min(limits["max"], N_total))
    
    # ── ADIM 6: Tırmanma Şeridi Analizi ──
    climbing_lanes = []
    if elevation_profile and len(elevation_profile) > 5:
        climbing_lanes = _analyze_climbing_lanes(elevation_profile, heavy_vehicle_pct, terrain_type)
    
    # ── ADIM 7: v/c Oranı ve LOS Doğrulaması ──
    final_directional_lanes = N_total // 2
    final_capacity = final_directional_lanes * effective_capacity
    vc_ratio = ddhv / final_capacity if final_capacity > 0 else 999
    
    achieved_los = _vc_to_los(vc_ratio)
    
    # ── ADIM 8: Maliyet-Fayda Değerlendirmesi ──
    cost_benefit = _evaluate_cost_benefit(N_raw, N_total, road_class, distance_km, climbing_lanes)
    
    # ── ADIM 9: Karar Gerekçesi ──
    rationale = _generate_rationale(
        N_raw, N_total, road_class, terrain_type, aadt_current, aadt_projected,
        target_los, achieved_los, vc_ratio, climbing_lanes, cost_benefit
    )
    
    return {
        "optimal_lanes": N_total,
        "directional_lanes": final_directional_lanes,
        "is_divided": N_total >= 4,
        
        # Formül adımları
        "formula_steps": {
            "aadt_current": aadt_current,
            "aadt_projected": aadt_projected,
            "projection_years": projection_years,
            "growth_rate_pct": growth_rate,
            "K_factor": K,
            "D_factor": D,
            "DHV": round(dhv),
            "DDHV": round(ddhv),
            "c_i": c_i,
            "f_w": round(f_w, 3),
            "f_HV": round(f_hv, 3),
            "f_p": round(f_p, 2),
            "effective_capacity": round(effective_capacity),
            "N_raw": round(N_raw, 2),
            "N_directional": N_directional,
            "N_total": N_total,
        },
        
        # LOS analizi
        "los_analysis": {
            "target_los": target_los,
            "achieved_los": achieved_los,
            "vc_ratio": round(vc_ratio, 3),
            "target_met": ord(achieved_los) <= ord(target_los),
        },
        
        # Arazi ve trafik parametreleri
        "parameters": {
            "road_class": road_class,
            "terrain_type": terrain_type,
            "terrain_label": {"duz": "Düz", "onduleli": "Ondüleli", "daglik": "Dağlık"}.get(terrain_type, terrain_type),
            "heavy_vehicle_pct": heavy_vehicle_pct,
            "pce_value": PCE_BY_TERRAIN.get(terrain_type, 2.5),
            "lane_width_m": lane_width_m,
            "distance_km": distance_km,
        },
        
        # Tırmanma şeridi
        "climbing_lanes": climbing_lanes,
        "has_climbing_recommendation": len(climbing_lanes) > 0,
        
        # Maliyet-fayda
        "cost_benefit": cost_benefit,
        
        # Karar gerekçesi
        "rationale": rationale,
        
        # Özet
        "summary": (
            f"{N_total} Şerit ({'Bölünmüş' if N_total >= 4 else 'Bölünmemiş'}) — "
            f"YOGT: {aadt_current:,} → {aadt_projected:,} ({projection_years} yıl) | "
            f"LOS {achieved_los} (Hedef: {target_los}) | "
            f"v/c = {vc_ratio:.2f}"
        ),
    }


# ═══════════════════════════════════════════════════════════
# 4. TIRMANMA ŞERİDİ ANALİZİ
# ═══════════════════════════════════════════════════════════

def _analyze_climbing_lanes(elevation_profile, heavy_vehicle_pct, terrain_type):
    """
    Eğim profili üzerinde tırmanma şeridi gerektiren bölgeleri tespit eder.
    
    Kriter (AASHTO):
    - Eğim ≥ %3.5 VE rampa uzunluğu ≥ 300m
    - Ağır araç hız kaybı ≥ 15 km/h (tahmin)
    - Ağır araç oranı ≥ %5
    
    Returns: list[dict] — Her biri bir tırmanma şeridi önerisi
    """
    if heavy_vehicle_pct < 5:
        return []
    
    min_grade = CLIMBING_LANE_CRITERIA["min_grade_pct"]
    min_length = CLIMBING_LANE_CRITERIA["min_length_m"]
    
    recommendations = []
    in_steep = False
    steep_start_km = 0
    steep_grades = []
    
    for i, point in enumerate(elevation_profile):
        grade = abs(point.get("grade", 0))
        km = point.get("km", 0)
        
        if grade >= min_grade:
            if not in_steep:
                in_steep = True
                steep_start_km = km
                steep_grades = []
            steep_grades.append(grade)
        else:
            if in_steep:
                # Dik bölge bitti — uzunluk kontrolü
                steep_end_km = km
                length_m = (steep_end_km - steep_start_km) * 1000
                
                if length_m >= min_length and steep_grades:
                    avg_grade = sum(steep_grades) / len(steep_grades)
                    
                    # Ağır araç hız kaybı tahmini (basitleştirilmiş model)
                    # Eğim arttıkça ve rampa uzadıkça hız kaybı artar
                    speed_loss = avg_grade * 2.5 + (length_m / 1000) * 3
                    
                    if speed_loss >= CLIMBING_LANE_CRITERIA["speed_reduction"]:
                        recommendations.append({
                            "start_km": round(steep_start_km, 2),
                            "end_km": round(steep_end_km, 2),
                            "length_m": round(length_m),
                            "avg_grade_pct": round(avg_grade, 1),
                            "max_grade_pct": round(max(steep_grades), 1),
                            "est_speed_loss_kmh": round(speed_loss, 0),
                            "reason": (
                                f"Km {steep_start_km:.1f}–{steep_end_km:.1f} arası "
                                f"%{avg_grade:.1f} ort. eğimde {length_m:.0f}m rampa. "
                                f"Ağır araçlar tahminen {speed_loss:.0f} km/h hız kaybeder."
                            ),
                        })
                
                in_steep = False
                steep_grades = []
    
    # Son segment hâlâ dik bölgede bitmiş olabilir
    if in_steep and steep_grades:
        last_km = elevation_profile[-1].get("km", 0)
        length_m = (last_km - steep_start_km) * 1000
        if length_m >= min_length:
            avg_grade = sum(steep_grades) / len(steep_grades)
            speed_loss = avg_grade * 2.5 + (length_m / 1000) * 3
            if speed_loss >= CLIMBING_LANE_CRITERIA["speed_reduction"]:
                recommendations.append({
                    "start_km": round(steep_start_km, 2),
                    "end_km": round(last_km, 2),
                    "length_m": round(length_m),
                    "avg_grade_pct": round(avg_grade, 1),
                    "max_grade_pct": round(max(steep_grades), 1),
                    "est_speed_loss_kmh": round(speed_loss, 0),
                    "reason": (
                        f"Km {steep_start_km:.1f}–{last_km:.1f} arası "
                        f"%{avg_grade:.1f} ort. eğimde {length_m:.0f}m rampa. "
                        f"Ağır araçlar tahminen {speed_loss:.0f} km/h hız kaybeder."
                    ),
                })
    
    return recommendations


# ═══════════════════════════════════════════════════════════
# 5. v/c → LOS DÖNÜŞÜMÜ
# ═══════════════════════════════════════════════════════════

def _vc_to_los(vc_ratio):
    """v/c oranını LOS harf notuna çevirir."""
    if vc_ratio <= 0.35:
        return "A"
    elif vc_ratio <= 0.54:
        return "B"
    elif vc_ratio <= 0.77:
        return "C"
    elif vc_ratio <= 0.93:
        return "D"
    elif vc_ratio <= 1.0:
        return "E"
    else:
        return "F"


# ═══════════════════════════════════════════════════════════
# 6. MALİYET-FAYDA DEĞERLENDİRMESİ
# ═══════════════════════════════════════════════════════════

def _evaluate_cost_benefit(N_raw, N_total, road_class, distance_km, climbing_lanes):
    """
    Hesaplanan şerit sayısının ekonomik uygunluğunu değerlendirir.
    N_raw'ın tam sayıya yuvarlanma kararında maliyet-fayda analizi yapar.
    """
    # Kilometre başına ek şerit maliyeti (Milyon ₺) — KGM 2024 birim fiyatları tahmini
    cost_per_km_per_lane = {
        "otoyol": 28,
        "devlet_yolu_1": 22,
        "devlet_yolu_2": 16,
        "il_yolu": 12,
    }
    
    unit_cost = cost_per_km_per_lane.get(road_class, 16)
    
    # Mevcut (minimum) ile hesaplanan arasındaki fark
    min_lanes = LANE_LIMITS.get(road_class, {"min": 2})["min"]
    extra_lanes = max(0, N_total - min_lanes)
    extra_cost = extra_lanes * distance_km * unit_cost
    
    # Tırmanma şeridi alternatif maliyeti
    climbing_cost = 0
    climbing_length_km = 0
    for cl in climbing_lanes:
        cl_km = cl["length_m"] / 1000.0
        climbing_length_km += cl_km
        climbing_cost += cl_km * unit_cost * 0.6  # Tırmanma şeridi tam şerit maliyetinin %60'ı
    
    # N_raw çok küçük farkla bir üst tamsayıya yuvarlandıysa alternatif öneri yap
    n_fraction = N_raw - math.floor(N_raw)
    marginal_upgrade = n_fraction < 0.25 and N_total > min_lanes
    
    recommendation = "standard"
    if marginal_upgrade and climbing_lanes:
        recommendation = "climbing_lane_alternative"
    elif marginal_upgrade:
        recommendation = "consider_lower"
    
    return {
        "extra_lanes_over_minimum": extra_lanes,
        "estimated_extra_cost_mtl": round(extra_cost, 1),
        "climbing_lane_cost_mtl": round(climbing_cost, 1),
        "climbing_total_km": round(climbing_length_km, 2),
        "n_fraction": round(n_fraction, 2),
        "recommendation": recommendation,
        "recommendation_text": {
            "standard": "Hesaplanan şerit sayısı maliyet-fayda açısından uygundur.",
            "climbing_lane_alternative": (
                f"N={N_raw:.2f} değeri tamsayıya yakın. Tüm yola ek şerit yerine "
                f"sadece {len(climbing_lanes)} kritik rampaya tırmanma şeridi "
                f"eklemek ~{climbing_cost:.1f}M₺ tasarruf sağlayabilir."
            ),
            "consider_lower": (
                f"N={N_raw:.2f} değeri tamsayıya çok yakın. "
                f"{N_total - 2} şerit + hız sınırı/sinyalizasyon optimizasyonu "
                f"daha ekonomik bir alternatif olabilir."
            ),
        }.get(recommendation, ""),
    }


# ═══════════════════════════════════════════════════════════
# 7. KARAR GEREKÇESİ ÜRETME
# ═══════════════════════════════════════════════════════════

def _generate_rationale(N_raw, N_total, road_class, terrain_type, aadt_current,
                        aadt_projected, target_los, achieved_los, vc_ratio,
                        climbing_lanes, cost_benefit):
    """Şerit sayısı kararının mühendislik gerekçesini metin olarak üretir."""
    
    terrain_labels = {"duz": "düz", "onduleli": "ondüleli (dalgalı)", "daglik": "dağlık"}
    road_labels = {
        "otoyol": "Otoyol",
        "devlet_yolu_1": "Devlet Yolu (1. Sınıf Bölünmüş)",
        "devlet_yolu_2": "Devlet Yolu (2. Sınıf)",
        "il_yolu": "İl Yolu",
    }
    
    lines = []
    
    # Ana karar
    divided = "bölünmüş" if N_total >= 4 else "bölünmemiş"
    lines.append(
        f"{road_labels.get(road_class, road_class)} sınıfı, "
        f"{terrain_labels.get(terrain_type, terrain_type)} arazi koşullarında, "
        f"AASHTO/KGM formülüne göre toplam {N_total} şeritli {divided} yol önerilmektedir."
    )
    
    # AADT projeksiyonu
    lines.append(
        f"Mevcut YOGT ({aadt_current:,} araç/gün), 20 yıllık projeksiyonla "
        f"{aadt_projected:,} araç/gün'e ulaşması beklenmektedir."
    )
    
    # LOS hedefi
    los_met = ord(achieved_los) <= ord(target_los)
    if los_met:
        lines.append(
            f"Hizmet Düzeyi hedefi LOS {target_los} karşılanmaktadır "
            f"(Mevcut: LOS {achieved_los}, v/c = {vc_ratio:.2f})."
        )
    else:
        lines.append(
            f"⚠️ Hizmet Düzeyi hedefi LOS {target_los} karşılanamamaktadır! "
            f"Mevcut: LOS {achieved_los} (v/c = {vc_ratio:.2f}). "
            f"Ek şerit veya trafik yönetimi önlemleri değerlendirilmelidir."
        )
    
    # Tırmanma şeridi
    if climbing_lanes:
        lines.append(
            f"📐 Güzergah boyunca {len(climbing_lanes)} bölgede tırmanma şeridi "
            f"gereksinimi tespit edilmiştir. Ağır araçların yokuşta hız kaybetmesi "
            f"nedeniyle bu bölgelere ek şerit önerilmektedir."
        )
    
    # Maliyet-fayda
    if cost_benefit["recommendation"] == "climbing_lane_alternative":
        lines.append(f"💰 {cost_benefit['recommendation_text']}")
    elif cost_benefit["recommendation"] == "consider_lower":
        lines.append(f"💰 {cost_benefit['recommendation_text']}")
    
    return " ".join(lines)
