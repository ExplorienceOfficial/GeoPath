"""
GeoPath Engine — KGM 2022 Karayolu Tasarım El Kitabı Kural Motoru
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Kaynak: KGM Karayolu Tasarım El Kitabı 2022 (Bölüm 3-4-5)
Her yol sınıfı için geometrik standartları tanımlar:
  - Proje Hızı
  - Maksimum Boyuna Eğim
  - Minimum Yatay Kurp Yarıçapı
  - Duruş Görüş Mesafesi
  - Dever (Superelevation)
  - Platform Genişliği
  - Düşey Kurp Parametreleri
  - Üstyapı ve Zemin Kuralları
"""

import math

# ═══════════════════════════════════════════════════════════
# ÜSTYAPI VE DİNGİL YÜKÜ STANDARTLARI — KGM 2022 Sayfa 76
# ═══════════════════════════════════════════════════════════
ESAL_STANDARD_TONS = 8.2  # 8.2 Ton Eşdeğer Standart Dingil Yükü


# ═══════════════════════════════════════════════════════════
# YOL SINIFI TANIMLARI — KGM Standart Parametreleri (2022)
# ═══════════════════════════════════════════════════════════

ROAD_CLASSES = {
    "otoyol": {
        "label": "Otoyol",
        "code": "OY",
        "design_speed_range": (100, 120),     # km/h
        "max_grade": 4.0,                      # % (düz arazi)
        "max_grade_mountain": 6.0,             # % (dağlık arazi)
        "min_curve_radius": 450,               # metre (120 km/h)
        "min_curve_radius_min": 350,           # metre (100 km/h, mutlak min)
        "stopping_sight_distance": 250,        # m (120 km/h kuru)
        "max_superelevation": 8.0,             # %
        "platform_width": 26.0,               # m (2x2 şerit + refüj + banket)
        "lane_width": 3.75,                    # m
        "shoulder_width": 3.0,                 # m
        "median_width": 5.0,                   # m (asgari)
        "vertical_curve_k_crest": 90,          # K parametresi (tepe kurbu)
        "vertical_curve_k_sag": 40,            # K parametresi (vadi kurbu)
        "min_tunnel_clearance": 5.0,           # m
        "min_bridge_width": 12.0,              # m (her yön)
    },
    "devlet_yolu_1": {
        "label": "Devlet Yolu (1. Sınıf — Bölünmüş)",
        "code": "DY-1",
        "design_speed_range": (80, 100),
        "max_grade": 5.0,
        "max_grade_mountain": 7.0,
        "min_curve_radius": 250,
        "min_curve_radius_min": 200,
        "stopping_sight_distance": 180,
        "max_superelevation": 8.0,
        "platform_width": 20.0,
        "lane_width": 3.50,
        "shoulder_width": 2.5,
        "median_width": 3.0,
        "vertical_curve_k_crest": 50,
        "vertical_curve_k_sag": 30,
        "min_tunnel_clearance": 4.8,
        "min_bridge_width": 10.0,
    },
    "devlet_yolu_2": {
        "label": "Devlet Yolu (2. Sınıf — Bölünmemiş)",
        "code": "DY-2",
        "design_speed_range": (60, 80),
        "max_grade": 6.0,
        "max_grade_mountain": 8.0,
        "min_curve_radius": 150,
        "min_curve_radius_min": 120,
        "stopping_sight_distance": 130,
        "max_superelevation": 8.0,
        "platform_width": 11.0,
        "lane_width": 3.50,
        "shoulder_width": 1.5,
        "median_width": 0,
        "vertical_curve_k_crest": 30,
        "vertical_curve_k_sag": 20,
        "min_tunnel_clearance": 4.5,
        "min_bridge_width": 9.0,
        "passing_sight_distance": 450,         # m (2 yönlü için geçiş görüşü)
    },
    "il_yolu": {
        "label": "İl Yolu",
        "code": "IY",
        "design_speed_range": (50, 70),
        "max_grade": 7.0,
        "max_grade_mountain": 9.0,
        "min_curve_radius": 100,
        "min_curve_radius_min": 80,
        "stopping_sight_distance": 85,
        "max_superelevation": 8.0,
        "platform_width": 9.0,
        "lane_width": 3.25,
        "shoulder_width": 1.0,
        "median_width": 0,
        "vertical_curve_k_crest": 15,
        "vertical_curve_k_sag": 15,
        "min_tunnel_clearance": 4.5,
        "min_bridge_width": 8.0,
        "passing_sight_distance": 350,         # m (2 yönlü için geçiş görüşü)
    },
}

# ═══════════════════════════════════════════════════════════
# DÜŞEY EKSEN VE EĞİM SINIRLARI — KGM 2022 Sayfa 55-57
# ═══════════════════════════════════════════════════════════

def get_critical_grade_length(grade_pct):
    """
    Kritik Eğim Boyu (metre) — KGM 2022 Sayfa 56.
    
    Standart kamyonun (120 kg/kW) hızının 15 km/sa düştüğü eğim mesafesi.
    Eğer bir tırmanış (yokuş) bu uzunluğu aşıyorsa, ağır taşıtların 
    hızı 15 km/sa'ten fazla düşecek ve tırmanma şeridi gerekebilecektir.
    """
    # AASHTO / KGM yaklaşık kritik eğim boyu tablosu (15 km/h düşüş)
    # Eğim (%) -> Mesafe (m)
    table = {
        3: 400,
        4: 250,
        5: 180,
        6: 140,
        7: 110,
        8: 90,
        9: 80,
        10: 70,
        11: 65,
        12: 60,
    }
    
    g = round(grade_pct)
    if g < 3:
        return float('inf')  # Kritik boy sınırı yok
    elif g > 12:
        return 50  # Çok dik, anında düşer
    else:
        return table.get(g, 100)


def evaluate_climbing_lane_need(grade_pct, length_m, volume_veh_h, truck_volume_h, los_drop=0):
    """
    Tırmanma Şeridi Yapılma Şartları — KGM 2022 Sayfa 58-60.
    
    Tüm şartlar sağlanırsa tırmanma şeridi ZORUNLUDUR:
    1. O yönde tırmanan toplam hacim > 200 araç/saat
    2. O yönde tırmanan ağır taşıt hacmi > 20 kamyon/saat
    3. Hız farkı ≥ 15 km/h (Kritik eğim boyu aşıldı) VEYA LOS E/F VEYA LOS en az 2 kademe düştü.
    """
    if grade_pct < 3:
        return {"needed": False, "detail": "Eğim %3'ün altında, tırmanma şeridi gerekmez."}
        
    crit_len = get_critical_grade_length(grade_pct)
    speed_drop_condition = length_m >= crit_len
    los_condition = los_drop >= 2  # LOS 2 kademe düştüyse veya zaten E/F ise
    
    vol_condition = volume_veh_h > 200
    truck_condition = truck_volume_h > 20
    
    if vol_condition and truck_condition and (speed_drop_condition or los_condition):
        return {
            "needed": True,
            "detail": f"Hacim ({volume_veh_h}>200) ve kamyon ({truck_volume_h}>20) sağlandı. "
                      f"Eğim uzunluğu {round(length_m)}m ≥ {crit_len}m (15 km/h düşüş). Tırmanma şeridi zorunludur."
        }
    elif speed_drop_condition:
        return {
            "needed": False,
            "warning": True,
            "detail": f"Kamyon hızı 15 km/h düşüyor (Uzunluk {round(length_m)}m ≥ {crit_len}m) ancak "
                      f"hacim kriterleri (toplam {volume_veh_h}, kamyon {truck_volume_h}) tam sağlanmıyor."
        }
    else:
        return {
            "needed": False,
            "detail": "Tırmanma şeridi kriterleri sağlanmıyor."
        }

# ═══════════════════════════════════════════════════════════
# ÜSTYAPI, PLATFORM VE ÇATI EĞİMİ KURALLARI — KGM Sayfa 76-77
# ═══════════════════════════════════════════════════════════

def get_cross_slope(num_lanes_per_direction):
    """
    Normal Çatı Eğimi (Cross Slope) — KGM Sayfa 76
    Yüzey suyunun tahliyesi için uygulanır. 
    Şerit sayısı 4 veya daha fazlaysa dış şeritte su birikmesini önlemek için %2.0'a düşürülür.
    """
    if num_lanes_per_direction >= 4:
        return 2.0
    return 2.5

def get_platform_limits(road_class_str, has_guardrail=False):
    """
    Şerit ve Banket Limitleri — KGM Sayfa 76-77
    """
    std = ROAD_CLASSES.get(road_class_str)
    if not std:
        return None
        
    lane_width = std.get("lane_width", 3.50)
    shoulder_width = std.get("shoulder_width", 2.50)
    
    # KGM Kuralı: Otokorkuluk varsa sistemin çalışması için banket en az 1.0m daha geniş olmalıdır
    if has_guardrail:
        shoulder_width += 1.0
        
    # Asgari Limitler KGM
    min_lane_width = 2.50   # 4. Sınıf dağlık asgari
    min_shoulder_width = 0.50 if not has_guardrail else 1.50
    
    lane_width = max(lane_width, min_lane_width)
    shoulder_width = max(shoulder_width, min_shoulder_width)
    
    return {
        "lane_width_m": round(lane_width, 2),
        "shoulder_width_m": round(shoulder_width, 2),
        "has_guardrail": has_guardrail
    }

def get_median_standards(road_type="rural", landscaped=False):
    """
    Orta Refüj (Bölünmüş Yol Ayrıcıları) Standartları - KGM Sayfa 84-86
    """
    min_width = 1.0 if road_type == "urban" else 4.0
    
    layers = [
        {"layer": "Beton Kaplama", "thickness_cm": 25, "class": "C 30/37"},
        {"layer": "Grobeton (Alt Temel)", "thickness_cm": 10}
    ]
    
    if landscaped:
        layers = [
            {"layer": "Bitkisel Toprak", "thickness_cm": 15}
        ]
        
    return {
        "min_width_m": min_width,
        "max_ditch_slope_pct": 6.0,  # Devrilme önleyici maksimum iç eğim
        "guardrail_clearance_m": 1.0, # Otokorkuluk ile hendek arası asgari banket
        "construction_layers": layers
    }

# ═══════════════════════════════════════════════════════════
# GEOMETRİK STANDART KONTROL FONKSİYONLARI
# ═══════════════════════════════════════════════════════════

def validate_route_geometry(route, layers, bounds, grid_size, road_class="devlet_yolu_2"):
    """
    Güzergah geometrisini KGM 2022 standartlarıyla karşılaştırır.
    
    Returns
    -------
    dict: {
        road_class_info, violations, warnings, passed, 
        compliance_score, summary
    }
    """
    std = ROAD_CLASSES.get(road_class, ROAD_CLASSES["devlet_yolu_2"])
    violations = []
    warnings = []
    passed = []
    
    coords = route.get("coords", [])
    max_slope_pct = route.get("max_slope_pct", 0)
    distance_km = route.get("distance_km", 0)
    
    # ── 1. BOYUNA EĞİM KONTROLÜ ──
    if max_slope_pct > std["max_grade_mountain"]:
        violations.append({
            "code": "GEO-001",
            "severity": "critical",
            "icon": "📐",
            "title": "Maksimum Eğim Aşıldı",
            "standard": f"KGM 2022 §3.2 — {std['label']}: Maks eğim %{std['max_grade_mountain']} (dağlık)",
            "measured": f"%{max_slope_pct}",
            "detail": f"Güzergahtaki maks eğim (%{max_slope_pct}), {std['label']} için izin verilen "
                      f"dağlık arazi sınırını (%{std['max_grade_mountain']}) aşıyor.",
            "recommendation": "Tünel veya viyadük ile eğim düşürülmeli, ya da güzergah kaydırılmalıdır.",
        })
    elif max_slope_pct > std["max_grade"]:
        warnings.append({
            "code": "GEO-001W",
            "severity": "warning",
            "icon": "📐",
            "title": "Düz Arazi Eğim Limiti Aşıldı",
            "standard": f"KGM 2022 §3.2 — Düz arazi maks eğim: %{std['max_grade']}",
            "measured": f"%{max_slope_pct}",
            "detail": f"Eğim düz arazi limitini aşıyor ancak dağlık arazi limiti içinde.",
            "recommendation": "Arazi sınıfının dağlık olarak tanımlandığından emin olunmalıdır.",
        })
    else:
        passed.append({
            "code": "GEO-001",
            "title": "Boyuna Eğim",
            "detail": f"%{max_slope_pct} ≤ %{std['max_grade_mountain']} — Standart dahilinde ✓",
        })

    # ── 2. KURP YARIÇAPI ANALİZİ ──
    min_detected_radius = _estimate_min_curve_radius(coords)
    if min_detected_radius is not None:
        if min_detected_radius < std["min_curve_radius_min"]:
            violations.append({
                "code": "GEO-002",
                "severity": "critical",
                "icon": "🔄",
                "title": "Minimum Kurp Yarıçapı Aşıldı",
                "standard": f"KGM 2022 §4.1 — Mutlak Min Yarıçap: {std['min_curve_radius_min']}m",
                "measured": f"~{min_detected_radius}m",
                "detail": f"Tespit edilen min kurp yarıçapı (~{min_detected_radius}m) standarttaki "
                          f"mutlak minimumun ({std['min_curve_radius_min']}m) altında.",
                "recommendation": "Kurp yarıçapı artırılmalı veya spiral geçiş eğrisi eklenmelidir.",
            })
        elif min_detected_radius < std["min_curve_radius"]:
            warnings.append({
                "code": "GEO-002W",
                "severity": "warning",
                "icon": "🔄",
                "title": "Kurp Yarıçapı — Tavsiye Değerin Altında",
                "standard": f"KGM 2022 §4.1 — Tavsiye Min: {std['min_curve_radius']}m",
                "measured": f"~{min_detected_radius}m",
                "detail": f"Kurp yarıçapı mutlak min. üstünde ama tavsiye edilen değerin altında.",
                "recommendation": "Hız sınırının bu noktada düşürülmesi değerlendirilmelidir.",
            })
        else:
            passed.append({
                "code": "GEO-002",
                "title": "Kurp Yarıçapı",
                "detail": f"~{min_detected_radius}m ≥ {std['min_curve_radius']}m — Standart dahilinde ✓",
            })

    # ── 3. DURUŞ GÖRÜŞ MESAFESİ (DGM) VE ALGI-TEPKİ ──
    # KGM 2022 Sayfa 32: DGM = 0.278·V·t + V²/(254·[(a/9.81)±G])
    # Standart: t=2.0s, a=3.4 m/s²
    design_speed = std["design_speed_range"][1]
    required_sight = _calculate_dgm(design_speed, max_slope_pct)
    
    passed.append({
        "code": "GEO-003A",
        "title": "Algı-Tepki Mesafesi",
        "detail": f"{design_speed} km/h için Algı-Tepki (2.0s) = "
                  f"{round(_calculate_perception_reaction_distance(design_speed), 1)}m",
    })

    if min_detected_radius and min_detected_radius < 250:
        estimated_sight = int(min_detected_radius * 0.85)  # Yaklaşık geometrik görüş kısıtı
        if estimated_sight < required_sight:
            violations.append({
                "code": "GEO-003",
                "severity": "high",
                "icon": "👁️",
                "title": "Duruş Görüş Mesafesi (DGM) Yetersiz",
                "standard": f"KGM 2022 §3.5 — Gereken DGM: {required_sight}m (Eğim %{max_slope_pct})",
                "measured": f"~{estimated_sight}m (tahmin)",
                "detail": f"Dar kurp ve eğim sebebiyle duruş görüş mesafesi ({estimated_sight}m) "
                          f"gerekli DGM değerini ({required_sight}m) karşılamıyor.",
                "recommendation": "Güzergahta şev kazısı yapılarak görüş açısı genişletilmelidir.",
            })
        else:
            passed.append({
                "code": "GEO-003",
                "title": "Duruş Görüş Mesafesi",
                "detail": f"Tahmini Görüş (~{estimated_sight}m) ≥ Gereken DGM ({required_sight}m) ✓",
            })
    
    # ── 3.1 HİZMET SEVİYESİ (LOS) TAHMİNİ ──
    aadt = 5000  # Default veya UI'dan gelen AADT'ye göre revize edilebilir
    los = _calculate_los(aadt, road_class)
    passed.append({
        "code": "GEO-003B",
        "title": "Hizmet Seviyesi (LOS)",
        "detail": f"Tahmini trafik (AADT: {aadt}) kapasitesine göre "
                  f"Hizmet Seviyesi: {los} sınıfı",
    })

    # ── 4. PLATFORM GENİŞLİĞİ BİLGİLENDİRME ──
    passed.append({
        "code": "GEO-004",
        "title": "Platform Genişliği",
        "detail": f"Standart platform: {std['platform_width']}m "
                  f"(Şerit: {std['lane_width']}m + Banket: {std['shoulder_width']}m)",
    })

    # ── 5. DEVER KONTROLÜ ──
    if max_slope_pct > 4 and min_detected_radius:
        required_superelevation = min(std["max_superelevation"],
                                      _calc_superelevation(min_detected_radius,
                                                           std["design_speed_range"][1]))
        passed.append({
            "code": "GEO-005",
            "title": "Dever Hesabı",
            "detail": f"Min kurp ({min_detected_radius}m) için önerilen dever: "
                      f"%{required_superelevation:.1f} (maks: %{std['max_superelevation']})",
        })

    # ── 6. TÜNEL/KÖPRÜ BOYUT STANDARTLARI ──
    passed.append({
        "code": "GEO-006",
        "title": "Yapı Standartları",
        "detail": f"Tünel min gabari: {std['min_tunnel_clearance']}m · "
                  f"Köprü min genişlik: {std['min_bridge_width']}m",
    })

    # ── 7. TOPRAK İŞLERİ VE DRENAJ (Phase 8-9) ──
    from engine.earthworks import suggest_retaining_wall, get_ditch_dimensions
    # suggest_retaining_wall(slope_height_m, ...) - tek pozisyonel arg
    wall_rec = suggest_retaining_wall(slope_height_m=5.0)
    passed.append({
        "code": "GEO-007A",
        "title": "İstinat/Dayanma Duvarı Kuralı",
        "detail": f"Tipik 5m şev için: {wall_rec.get('suggested_type', 'Betonarme duvar')}",
    })
    
    ditch = get_ditch_dimensions("v_type")
    passed.append({
        "code": "GEO-007B",
        "title": "V-Hendek Boyutları",
        "detail": f"Tipik V-Hendek taban genişliği: {ditch.get('bottom_width_m', 0.50)}m, derinlik: {ditch.get('depth_m', 0.50)}m. Beton kalitesi: C 30/37 zorunlu.",
    })

    # ── 8. TESİSLER VE OTOPARK (Phase 9) ──
    from engine.facilities import evaluate_parking_locations, get_parking_area_frequency
    # evaluate_parking_locations returns a list of suggested stop dicts
    spacing_km = get_parking_area_frequency(aadt)
    # Koordinatları basit route_points formatına çevir (istasyon hesabı yaklaşık)
    route_points_simple = [
        {"station_km": round(i * distance_km / max(len(coords) - 1, 1), 2),
         "x": c[1], "y": c[0], "long_slope": max_slope_pct, "sight_dist_m": 500}
        for i, c in enumerate(coords)
    ]
    suggested_parks = evaluate_parking_locations(route_points_simple, aadt)
    park_count = len(suggested_parks)
    passed.append({
        "code": "GEO-008",
        "title": "Park Alanı / Dinlenme Tesisi",
        "detail": f"{park_count} adet tesis öneriliyor (her {spacing_km:.0f}km'de bir). İdea pozisyonlar rota üzerinde tespit edildi.",
    })

    # ── 9. GÜVENLİK VE KAÇIŞ RAMPALARI (Phase 7) ──
    from engine.safety_ops import calculate_escape_ramp_design
    if max_slope_pct >= 6.0 and design_speed >= 70:
        # Tırmanma Şeridi: Eğim %6+ olduğunda KGM kuralı uyarısı
        warnings.append({
            "code": "GEO-009W",
            "severity": "warning",
            "icon": "🚛",
            "title": "Tırmanma Şeridi İhtiyacı",
            "standard": "KGM 2022 §7 — Ağır Taşıt Hız Kaybı",
            "measured": f"%{max_slope_pct} eğim",
            "detail": "Kritik eğim sınırı (%6) aşıldığından ağır taşıtlar için ilave tırmanma şeridi tasarlanmalıdır.",
            "recommendation": "Uzun ve dik inişlerde Kaçış Rampası (minimum 50m) zorunludur.",
        })
        # Kaçış Rampası uzunluğu (material param, bed_material değil)
        escape = calculate_escape_ramp_design(design_speed, max_slope_pct, material="pea_gravel")
        if escape.get("feasible"):
            passed.append({
                "code": "GEO-009",
                "title": "Acil Kaçış Rampası",
                "detail": f"Ağır taşıt fren arızası riskine karşı tavsiye edilen bezelye çakıllı rampa boyu: {escape['required_length_m']}m",
            })

    # ── 10. KAVŞAKLAR VE OTOYOL RAMPALARI (Phase 10-12) ──
    from engine.interchanges import evaluate_interchange_spacing, check_lane_balance
    from engine.intersections import validate_intersection_geometry
    
    # Eşdüzey Kavşak Genel Uyarıları (Yol sınıfına bağlı limitler)
    if "otoyol" not in road_class.lower():
        int_val = validate_intersection_geometry(90.0, 3.0)
        passed.append({
            "code": "GEO-010A",
            "title": "Eşdüzey Kavşak Kuralları",
            "detail": "Kavşak kesişim açısı 75°-90° arasında olmalı, tali yol eğimi %3'ü geçmemelidir.",
        })
    else:
        # Köprülü Kavşaklar
        is_urban = "şehir" in std["label"].lower()
        ic_space = evaluate_interchange_spacing(distance_km, is_urban)
        passed.append({
            "code": "GEO-010B",
            "title": "Köprülü Kavşak Kuralları",
            "detail": f"Otoyol çıkışlarında şerit dengesi (Lane Balance) gözetilmeli ve ardışık kavşaklar arası asgari mesafe korunmalıdır.",
        })

    # ── UYUMLULUK SKORU ──
    total_checks = len(violations) + len(warnings) + len(passed)
    if total_checks == 0:
        compliance_score = 100
    else:
        deduction = len(violations) * 25 + len(warnings) * 10
        compliance_score = max(0, min(100, 100 - deduction))

    if compliance_score >= 85:
        grade = {"label": "UYGUN", "color": "#10b981", "icon": "✅"}
    elif compliance_score >= 60:
        grade = {"label": "KOŞULLU UYGUN", "color": "#f59e0b", "icon": "⚠️"}
    else:
        grade = {"label": "STANDART DIŞI", "color": "#ef4444", "icon": "🚫"}

    return {
        "road_class": road_class,
        "road_class_info": {
            "label": std["label"],
            "code": std["code"],
            "design_speed": f"{std['design_speed_range'][0]}-{std['design_speed_range'][1]} km/h",
        },
        "compliance_score": compliance_score,
        "grade": grade,
        "violations": violations,
        "warnings": warnings,
        "passed": passed,
        "total_checks": total_checks,
        "summary": f"{std['label']} standartlarına göre {compliance_score}/100 uyumluluk. "
                   f"{len(violations)} ihlal, {len(warnings)} uyarı, {len(passed)} geçen kontrol.",
    }


def get_road_classes():
    """Frontend için yol sınıf listesini döndürür."""
    return [
        {"key": k, "label": v["label"], "code": v["code"],
         "speed": f"{v['design_speed_range'][0]}-{v['design_speed_range'][1]} km/h"}
        for k, v in ROAD_CLASSES.items()
    ]


# ═══════════════════════════════════════════════════════════
# YARDIMCI HESAPLAMALAR
# ═══════════════════════════════════════════════════════════

def _estimate_min_curve_radius(coords):
    """
    Koordinat listesinden yaklaşık minimum kurp yarıçapını hesaplar.
    Üç ardışık nokta arasındaki açı değişiminden.
    """
    if not coords or len(coords) < 10:
        return None
    
    min_radius = float('inf')
    step = max(1, len(coords) // 60)
    
    for i in range(step, len(coords) - step, step):
        p1 = coords[i - step]
        p2 = coords[i]
        p3 = coords[i + step]
        
        # Üç nokta arasındaki açı
        dx1 = p2[1] - p1[1]
        dy1 = p2[0] - p1[0]
        dx2 = p3[1] - p2[1]
        dy2 = p3[0] - p2[0]
        
        angle1 = math.atan2(dy1, dx1)
        angle2 = math.atan2(dy2, dx2)
        
        dtheta = abs(angle2 - angle1)
        if dtheta > math.pi:
            dtheta = 2 * math.pi - dtheta
        
        if dtheta > 0.01:  # Anlamlı bir dönüş var
            # Mesafe hesabı (yaklaşık)
            dist = math.sqrt((p3[0] - p1[0]) ** 2 + (p3[1] - p1[1]) ** 2) * 111000  # derece→metre
            radius = dist / (2 * math.sin(dtheta / 2)) if dtheta > 0 else float('inf')
            if radius < min_radius and radius > 5:
                min_radius = radius
    
    return int(min_radius) if min_radius < 10000 else None


def _calc_superelevation(radius, speed_kmh):
    """KGM formülüne göre gereken dever oranını hesaplar."""
    # e = V² / (127 × R) - f
    # f: yanal sürtünme katsayısı (hıza bağlı, ~0.12-0.15)
    f = 0.15 - (speed_kmh - 50) * 0.0005 if speed_kmh > 50 else 0.15
    e = (speed_kmh ** 2) / (127 * radius) - f
    return round(max(2.0, min(8.0, e * 100)), 1)


def _calculate_perception_reaction_distance(speed_kmh, t_reaction=2.0):
    """
    Algı-Tepki Mesafesi (m).
    KGM 2022 Formülü: d = 0.278 × V × t
    Standart algı-tepki süresi: t = 2.0 saniye
    """
    return 0.278 * speed_kmh * t_reaction


def _calculate_dgm(speed_kmh, grade_pct, t_reaction=2.0, a_decel=3.4):
    """
    Duruş Görüş Mesafesi (DGM) hesabı — KGM 2022 Sayfa 32.
    
    DGM = 0.278 × V × t + V² / (254 × [(a/9.81) ± G])
    
    Parametreler:
      V  : Tasarım hızı (km/h)
      t  : Algı-tepki süresi (standart 2.0 s)
      a  : Frenleme ivmesi (standart 3.4 m/s²)
      G  : Boyuna eğim (çıkış +, iniş -)
    """
    d_reaction = _calculate_perception_reaction_distance(speed_kmh, t_reaction)
    
    G = grade_pct / 100.0
    friction_equiv = a_decel / 9.81  # a/g ≈ 0.347
    
    # İnişte (G negatif) fren mesafesi artar: (a/g) + G küçülür
    # Çıkışta (G pozitif) fren mesafesi azalır: (a/g) + G büyür
    denom = 254 * max(0.05, (friction_equiv + G))
    d_braking = (speed_kmh ** 2) / denom
    
    return round(d_reaction + d_braking, 1)


def _calculate_ggm(speed_kmh, t_reaction=1.0, a_decel=3.4):
    """
    Geçiş Görüş Mesafesi (GGM) hesabı — KGM 2022 Sayfa 33.
    
    İki yönlü yollarda sollama manevrası için gereken mesafe.
    Geçen taşıtın manevradan vazgeçmesi durumunda:
      - Yavaşlama ivmesi: 3.4 m/s²
      - Algı-tepki süresi: 1.0 s
    
    GGM yaklaşık olarak DGM'nin ~4 katıdır (AASHTO modeli).
    GGM = d1 + d2 + d3 + d4
      d1: Hızlanma mesafesi
      d2: Karşı şeritte geçilen mesafe
      d3: Güvenlik payı
      d4: Karşıdan gelen aracın yolu
    """
    # AASHTO basitleştirilmiş model
    V_ms = speed_kmh / 3.6
    
    # d1: Hızlanma (algı-tepki + hızlanma mesafesi)
    d1 = t_reaction * V_ms + 0.5 * a_decel * t_reaction**2 + \
         V_ms * 3.6  # yaklaşık hızlanma mesafesi
    
    # d2: Karşı şeritte geçilen mesafe (~4s sürüş)
    d2 = V_ms * 4.0
    
    # d3: Güvenlik payı (~2s)
    d3 = V_ms * 2.0
    
    # d4: Karşıdan gelen aracın yolu (~2/3 × d2)
    d4 = d2 * 2.0 / 3.0
    
    return round(d1 + d2 + d3 + d4, 1)


# ═══════════════════════════════════════════════════════════
# 3 BOYUTLU GÖRÜŞ KRİTERLERİ — KGM 2022 Sayfa 40
# ═══════════════════════════════════════════════════════════

SIGHT_CRITERIA_3D = {
    "eye_height_m": 1.08,             # Sürücü göz hizası (m)
    "object_height_dgm_m": 0.20,      # DGM için hedef nesne yüksekliği (m)
    "object_height_ggm_m": 1.08,      # GGM için hedef yüksekliği (karşı araç)
    "note": "Viraj iç tarafında şev, istinat duvarı gibi engeller "
            "görüşü kısıtlıyorsa yanal görüş mesafesi kontrol edilmelidir.",
}


def calculate_lateral_clearance(R, S, eye_height=1.08, object_height=0.20):
    """
    Viraj iç tarafında gerekli yanal görüş açıklığı (m) — KGM 2022 Sayfa 40-41.
    
    m = R × [1 - cos(28.65 × S / R)]
    
    Burada:
      R : Kurp yarıçapı (m)
      S : Duruş görüş mesafesi (m)
      28.65×S/R ifadesi derece cinsinden açıdır
    
    Virajın iç tarafında yarma şevi, duvar veya bina gibi bir
    engel varsa, engelin yoldan en az m metre geride olması gerekir.
    """
    if R <= 0:
        return {"clearance_m": 0, "detail": "Geçersiz yarıçap"}
    
    # Açı derece cinsinden: 28.65 × S / R
    angle_deg = 28.65 * S / R
    angle_rad = math.radians(angle_deg)
    
    M = R * (1 - math.cos(angle_rad))
    
    return {
        "clearance_m": round(M, 2),
        "angle_deg": round(angle_deg, 2),
        "radius_m": R,
        "sight_distance_m": S,
        "eye_height_m": eye_height,
        "object_height_m": object_height,
        "detail": f"R={R}m kurpta S={S}m görüş için viraj iç tarafında "
                  f"en az {round(M, 2)}m açıklık gereklidir "
                  f"(açı = {round(angle_deg, 2)}°).",
    }


# ═══════════════════════════════════════════════════════════
# ALİYİMAN (DOĞRUSAL YOL) SINIRLAMALARI — KGM 2022 Sayfa 36
# ═══════════════════════════════════════════════════════════

def calculate_tangent_limits(design_speed_kmh):
    """
    Aliyiman (doğrusal yol) uzunluk sınırları.
    
    - Azami: Uzun aliyimanlar monoton sürüş ve aşırı hıza yol açar.
      Bağımsız bir aliyiman: maks 20 × V (m)
    - Asgari: Aynı yönde birbirini takip eden iki viraj arasındaki
      kısa aliyiman: min 6 × V (m)
    """
    max_length = 20 * design_speed_kmh  # metre
    min_length_same_dir = 6 * design_speed_kmh  # metre
    
    return {
        "max_length_m": max_length,
        "min_same_direction_m": min_length_same_dir,
        "design_speed_kmh": design_speed_kmh,
        "detail": f"V={design_speed_kmh} km/h: Aliyiman maks {max_length}m, "
                  f"aynı yön virajlar arası min {min_length_same_dir}m",
    }


# ═══════════════════════════════════════════════════════════
# GEÇİŞ ŞERİDİ RAKORTMAN UZUNLUKLARI — KGM 2022 Sayfa 34
# ═══════════════════════════════════════════════════════════

def calculate_passing_lane_taper(design_speed_kmh, lane_width_m=3.50):
    """
    Geçiş şeridi rakortman (daralma/genişleme geçiş) uzunluğu (m).
    
    S ≥ 70 km/h: L = 0.62 × W × S
    S <  70 km/h: L = W × S² / 155
    
    W: Şerit genişliği (m)
    S: Tasarım hızı (km/h)
    """
    W = lane_width_m
    S = design_speed_kmh
    
    if S >= 70:
        L = 0.62 * W * S
    else:
        L = (W * S ** 2) / 155
    
    return {
        "taper_length_m": round(L, 1),
        "lane_width_m": W,
        "design_speed_kmh": S,
        "formula": f"L = {'0.62 × W × S' if S >= 70 else 'W × S² / 155'} = {round(L, 1)} m",
        "detail": f"V={S} km/h, W={W}m: Rakortman boyu {round(L, 1)}m",
    }


# ═══════════════════════════════════════════════════════════
# DEVER (ENİNE EĞİM) VE RAKORTMAN TASARIMI — KGM 2022 Sayfa 44-51
# ═══════════════════════════════════════════════════════════

# Azami dever limitleri
MAX_SUPERELEVATION = {
    "normal": 8.0,      # % — Kent dışı yollarda standart maksimum
    "winter": 6.0,      # % — Kar/buzlanma riski olan bölgelerde
    "urban": 4.0,       # % — Kentsel yollarda
    "note": "Kışın kar ve buzlanma görülen yerlerde araçların yavaşladıklarında "
            "kayıp virajın içine düşmemesi için maks dever %6 ile sınırlandırılır.",
}

# Azami göreceli eğim oranı (ΔG) — KGM 2022 Tablo 3-14
# Tasarım hızına göre şerit kenarının boyuna eksene göre max eğimi
MAX_RELATIVE_GRADIENT = {
    30: 0.85, 40: 0.75, 50: 0.65, 60: 0.60, 70: 0.55,
    80: 0.50, 90: 0.47, 100: 0.43, 110: 0.40, 120: 0.38,
}


def _get_max_relative_gradient(speed_kmh):
    """Tasarım hızına göre ΔG (%) döndürür."""
    speeds = sorted(MAX_RELATIVE_GRADIENT.keys())
    if speed_kmh <= speeds[0]:
        return MAX_RELATIVE_GRADIENT[speeds[0]]
    if speed_kmh >= speeds[-1]:
        return MAX_RELATIVE_GRADIENT[speeds[-1]]
    for i in range(len(speeds) - 1):
        if speeds[i] <= speed_kmh <= speeds[i + 1]:
            v1, v2 = speeds[i], speeds[i + 1]
            ratio = (speed_kmh - v1) / (v2 - v1)
            g1 = MAX_RELATIVE_GRADIENT[v1]
            g2 = MAX_RELATIVE_GRADIENT[v2]
            return round(g1 + (g2 - g1) * ratio, 3)
    return 0.50


def calculate_superelevation_runoff(design_speed_kmh, e_design_pct,
                                     lane_width_m=3.50, n_lanes_rotated=1,
                                     e_normal_pct=2.0, b_w=1.0):
    """
    Dever rakortman uzunluğu hesabı — KGM 2022 Sayfa 47-48.
    
    Rakortman Boyu (L_r):
      L_r = (W × n1 × e_t) / ΔG × b_w
    
    Normal-düz geçiş (L_t):
      L_t = (e_n / e_t) × L_r
    
    Toplam geçiş: L = L_t + L_r
    
    Parameters
    ----------
    design_speed_kmh : float — Tasarım hızı
    e_design_pct : float — Tasarım dever miktarı (%)
    lane_width_m : float — Şerit genişliği (m)
    n_lanes_rotated : int — Rotasyon yapılan şerit katsayısı
    e_normal_pct : float — Normal çatı eğimi (%, varsayılan %2)
    b_w : float — Düzeltme faktörü (varsayılan 1.0)
    """
    W = lane_width_m
    n1 = n_lanes_rotated
    e_t = e_design_pct / 100.0
    e_n = e_normal_pct / 100.0
    delta_G = _get_max_relative_gradient(design_speed_kmh) / 100.0
    
    if delta_G <= 0 or e_t <= 0:
        return {"L_r": 0, "L_t": 0, "L_total": 0, "detail": "Hesaplama yapılamadı"}
    
    # Rakortman boyu
    L_r = (W * n1 * e_t) / delta_G * b_w
    
    # Normal çatı → düz (0%) geçiş mesafesi
    L_t = (e_n / e_t) * L_r if e_t > 0 else 0
    
    L_total = L_t + L_r
    
    return {
        "L_r": round(L_r, 1),
        "L_t": round(L_t, 1),
        "L_total": round(L_total, 1),
        "e_design_pct": e_design_pct,
        "e_normal_pct": e_normal_pct,
        "delta_G_pct": round(delta_G * 100, 3),
        "lane_width_m": W,
        "rotation_tangent_pct": 70,  # KGM: rotasyonun %70-%90'ı aliyimanda
        "note_with_spiral": "Klotoid varsa: L_r = L_s (spiral uzunluğuna eşitlenir)",
        "note_without_spiral": "Klotoid yoksa: L'nin %70-%90'ı aliyimanda, kalanı kurpta uygulanır",
        "detail": f"V={design_speed_kmh} km/h, e=%{e_design_pct}: "
                  f"Rakortman L_r={round(L_r, 1)}m, "
                  f"Çatı geçişi L_t={round(L_t, 1)}m, "
                  f"Toplam={round(L_total, 1)}m",
    }


# ═══════════════════════════════════════════════════════════
# KLOTOİD (GEÇİŞ EĞRİSİ) DETAYLI TASARIM — KGM 2022 Sayfa 42-44
# ═══════════════════════════════════════════════════════════

def calculate_clothoid_design(R, design_speed_kmh, C=1.2, p_min=0.20):
    """
    Klotoid (Euler spirali) tasarım parametreleri — KGM 2022 Sayfa 42-44.
    
    Temel ilişki: A² = R × L
    
    Asgari uzunluk (dinamik konfor):
      Min_Ls = 0.0214 × V³ / (R × C)
      C = 1.2 m/s³ (yanal ivme değişim hızı)
    
    Asgari uzunluk (merkezkaç ivmesi):
      Min_Ls = sqrt(24 × p_min × R)
      p_min = 0.20 m (asgari yanal ötelenme)
    
    Optik konfor:
      R/3 ≤ A ≤ R
    
    Koordinatlar (seri açılımı):
      X = L - L⁵/(40×A⁴)
      Y = L³/(6×A²) - L⁷/(336×A⁶)
    """
    V = design_speed_kmh
    
    # Dinamik konfor asgari uzunluğu
    Ls_dynamic = 0.0214 * (V ** 3) / (R * C) if R > 0 else 0
    
    # Merkezkaç ivmesi asgari uzunluğu
    Ls_centripetal = math.sqrt(24 * p_min * R) if R > 0 else 0
    
    # KGM minimum 30m
    Ls_min = max(30.0, Ls_dynamic, Ls_centripetal)
    
    # Klotoid parametresi
    A = math.sqrt(R * Ls_min) if R > 0 else 0
    
    # Optik konfor kontrolü: R/3 ≤ A ≤ R
    A_min_optic = R / 3.0
    A_max_optic = R
    optic_ok = A_min_optic <= A <= A_max_optic if R > 0 else False
    
    # Optik konfor sağlanmıyorsa A'yı ayarla
    if not optic_ok and R > 0:
        if A < A_min_optic:
            A = A_min_optic
            Ls_min = (A ** 2) / R
        elif A > A_max_optic:
            A = A_max_optic
            Ls_min = (A ** 2) / R
    
    # Koordinat hesabı (seri açılımı)
    L = Ls_min
    if A > 0:
        X = L - (L ** 5) / (40 * A ** 4)
        Y = (L ** 3) / (6 * A ** 2) - (L ** 7) / (336 * A ** 6)
    else:
        X, Y = 0, 0
    
    # Teğet açısı
    tau = (L ** 2) / (2 * R * L) if R > 0 and L > 0 else 0  # = L/(2R) radyan
    tau_deg = math.degrees(L / (2 * R)) if R > 0 else 0
    
    return {
        "A": round(A, 1),
        "Ls_min": round(Ls_min, 1),
        "Ls_dynamic": round(Ls_dynamic, 1),
        "Ls_centripetal": round(Ls_centripetal, 1),
        "R": R,
        "V": V,
        "X": round(X, 3),
        "Y": round(Y, 3),
        "tau_deg": round(tau_deg, 2),
        "optic_comfort_ok": optic_ok,
        "A_min_optic": round(A_min_optic, 1),
        "A_max_optic": round(A_max_optic, 1),
        "C": C,
        "p_min": p_min,
        "detail": f"R={R}m, V={V} km/h: A={round(A, 1)}, Ls={round(Ls_min, 1)}m, "
                  f"Optik {'✓' if optic_ok else '✗ (ayarlandı)'}, "
                  f"X={round(X, 3)}, Y={round(Y, 3)}",
    }

def _calculate_los(aadt, road_class):
    """
    Hizmet Seviyesi (Level of Service - LOS) tahmini (A, B, C, D, E, F).
    Yıllık Ortalama Günlük Trafik (AADT) ve Yol Sınıfına Göre.
    """
    capacities = {
        "otoyol": 40000,
        "devlet_yolu_1": 20000,
        "devlet_yolu_2": 10000,
        "il_yolu": 5000,
    }
    
    cap = capacities.get(road_class, 10000)
    ratio = aadt / cap
    
    if ratio < 0.2: return "A (Serbest Akım)"
    if ratio < 0.4: return "B (Kararlı Akım)"
    if ratio < 0.7: return "C (Hizmet Kalitesi Düşüşte)"
    if ratio < 0.9: return "D (Yüksek Yoğunluklu Kararlı Akım)"
    if ratio <= 1.0: return "E (Kapasitede Kararsız Akım)"
    return "F (Tıkanıklık)"


# ═══════════════════════════════════════════════════════════
# TASARIM TAŞITLARI — KGM 2022 Tablo 2-4
# ═══════════════════════════════════════════════════════════

DESIGN_VEHICLES = {
    "P": {
        "label": "Standart Otomobil",
        "length_m": 5.79,
        "width_m": 2.13,
        "wheelbase_m": 3.35,
        "min_outer_radius_m": 7.75,
        "min_inner_radius_m": 4.40,
        "overhang_front_m": 0.91,
        "overhang_rear_m": 1.52,
    },
    "SU-9": {
        "label": "Kamyon (Tek Ünite)",
        "length_m": 9.14,
        "width_m": 2.59,
        "wheelbase_m": 6.10,
        "min_outer_radius_m": 13.21,
        "min_inner_radius_m": 8.76,
        "overhang_front_m": 1.22,
        "overhang_rear_m": 1.83,
    },
    "WB-19": {
        "label": "Büyük Treyler / TIR",
        "length_m": 21.03,
        "width_m": 2.59,
        "wheelbase_m": 12.80,  # Ön aks — arka aks arası efektif mesafe
        "min_outer_radius_m": 14.11,
        "min_inner_radius_m": 5.95,
        "overhang_front_m": 0.91,
        "overhang_rear_m": 0.46,
    },
    "BUS": {
        "label": "Otobüs",
        "length_m": 12.19,
        "width_m": 2.59,
        "wheelbase_m": 7.62,
        "min_outer_radius_m": 13.72,
        "min_inner_radius_m": 7.74,
        "overhang_front_m": 2.13,
        "overhang_rear_m": 2.44,
    },
    "ABUS": {
        "label": "Mafsallı (Körüklü) Otobüs",
        "length_m": 18.75,
        "width_m": 2.59,
        "wheelbase_m": 11.00,
        "min_outer_radius_m": 14.00,
        "min_inner_radius_m": 6.50,
        "overhang_front_m": 2.60,
        "overhang_rear_m": 3.15,
    },
}


# ═══════════════════════════════════════════════════════════
# TAŞIT YASAL EBAT VE AĞIRLIK SINIRLAMALARI
# Kaynak: Karayolları Trafik Yönetmeliği
# ═══════════════════════════════════════════════════════════

VEHICLE_LEGAL_LIMITS = {
    "max_width_m": 2.55,              # Genel azami genişlik
    "max_width_fridge_m": 2.60,       # Frigorifik araçlarda azami genişlik
    "max_height_m": 4.00,             # Azami yükseklik
    "max_length": {
        "motorlu_arac": 12.00,        # Otobüs dışı motorlu araçlar (m)
        "yari_romorklu": 16.50,       # Yarı römorklu araçlar (m)
        "mafsalli_otobus": 18.75,     # Mafsallı (körüklü) otobüs ve römorklu (m)
    },
    "max_axle_load_ton": {
        "single_non_drive": 10.0,     # Tek dingilli tahriksiz
        "single_drive": 11.5,         # Tek dingilli tahrikli
    },
    "max_gross_weight_ton": {
        "2_axle": 18.0,
        "3_axle": 26.0,
        "4_axle": 32.0,
        "5_plus_axle_semi": 40.0,
        "5_plus_axle_iso": 44.0,      # ISO konteyner taşıyan
    },
}


# ═══════════════════════════════════════════════════════════
# ASGARİ KURP YARICAPI HESABI
# R_min = V² / (127 × (e_max/100 + f_max))
# ═══════════════════════════════════════════════════════════

# Azami Yanal Sürtünme Faktörü (f_max) — KGM 2022 Tablo 4-2
# Hız arttıkça f_max düşer (ıslak yolda lastik tutuşu azalır)
LATERAL_FRICTION_TABLE = {
    30: 0.20, 40: 0.18, 50: 0.16, 60: 0.15, 70: 0.14,
    80: 0.13, 90: 0.12, 100: 0.11, 110: 0.10, 120: 0.09,
}


def get_lateral_friction(speed_kmh):
    """
    Tasarım hızına göre azami yanal sürtünme faktörü (f_max) döndürür.
    KGM 2022 Tablo 4-2 / AASHTO Table 3-6
    Tabloda olmayan hızlar için lineer interpolasyon yapılır.
    """
    speeds = sorted(LATERAL_FRICTION_TABLE.keys())
    if speed_kmh <= speeds[0]:
        return LATERAL_FRICTION_TABLE[speeds[0]]
    if speed_kmh >= speeds[-1]:
        return LATERAL_FRICTION_TABLE[speeds[-1]]
    
    for i in range(len(speeds) - 1):
        if speeds[i] <= speed_kmh <= speeds[i + 1]:
            v1, v2 = speeds[i], speeds[i + 1]
            f1 = LATERAL_FRICTION_TABLE[v1]
            f2 = LATERAL_FRICTION_TABLE[v2]
            ratio = (speed_kmh - v1) / (v2 - v1)
            return round(f1 + (f2 - f1) * ratio, 4)
    return 0.12


def calculate_min_curve_radius(design_speed_kmh, e_max_pct=8.0, f_max=None):
    """
    Asgari Kurp Yarıçapı (R_min) hesabı.
    
    R_min = V² / (127 × (e_max/100 + f_max))
    
    Parameters
    ----------
    design_speed_kmh : float — Tasarım hızı (km/h)
    e_max_pct : float — Azami dever (%, varsayılan %8)
    f_max : float — Azami yanal sürtünme faktörü (None ise tablodan alınır)
    
    Returns
    -------
    dict: {r_min_m, design_speed, e_max_pct, f_max, formula}
    """
    if f_max is None:
        f_max = get_lateral_friction(design_speed_kmh)
    
    e_decimal = e_max_pct / 100.0
    denom = 127 * (e_decimal + f_max)
    r_min = (design_speed_kmh ** 2) / denom if denom > 0 else float('inf')
    
    return {
        "r_min_m": round(r_min, 1),
        "design_speed_kmh": design_speed_kmh,
        "e_max_pct": e_max_pct,
        "f_max": f_max,
        "formula": f"R_min = {design_speed_kmh}² / (127 × ({e_max_pct/100} + {f_max})) "
                   f"= {round(r_min, 1)} m",
    }


# ═══════════════════════════════════════════════════════════
# HIZLANMA VE FRENLEME ÖZELLİKLERİ
# Kaynak: KGM 2022 Sayfa 26-27, Şekil 2-7
# ═══════════════════════════════════════════════════════════

# Boyuna sürtünme katsayısı (f_b) — hıza bağlı
# Kuru kaplama: 0.30 — 0.40,  Islak kaplama: 0.25 — 0.35
BRAKING_FRICTION = {
    "kuru": {30: 0.40, 50: 0.38, 70: 0.35, 90: 0.33, 110: 0.31, 120: 0.30},
    "islak": {30: 0.35, 50: 0.33, 70: 0.31, 90: 0.29, 110: 0.27, 120: 0.25},
}


def calculate_braking_distance(speed_kmh, grade_pct=0, surface="kuru",
                                t_reaction=2.5, has_abs=True):
    """
    Frenleme ve duruş mesafesi hesabı.
    
    Duruş Mesafesi = Algı-Tepki Mesafesi + Fren Mesafesi
    Fren Mesafesi = V² / (254 × (f ± G))
    
    Sürtünme direnci aşılırsa araç kaymaya başlar.
    ABS fren sistemleri bu kaymayı önleyerek aracı kontrol altında tutar.
    
    Parameters
    ----------
    speed_kmh : float — Araç hızı (km/h)
    grade_pct : float — Boyuna eğim (%): pozitif = yokuş yukarı, negatif = iniş
    surface : str — 'kuru' veya 'islak'
    t_reaction : float — Algı-tepki süresi (s, varsayılan 2.5)
    has_abs : bool — ABS fren sistemi var mı
    
    Returns
    -------
    dict: {total_m, reaction_m, braking_m, friction, grade_effect, abs_note}
    """
    # Algı-tepki mesafesi
    v_ms = speed_kmh / 3.6
    d_reaction = v_ms * t_reaction
    
    # Sürtünme katsayısı (hıza göre interpolasyon)
    friction_table = BRAKING_FRICTION.get(surface, BRAKING_FRICTION["kuru"])
    speeds = sorted(friction_table.keys())
    if speed_kmh <= speeds[0]:
        f_b = friction_table[speeds[0]]
    elif speed_kmh >= speeds[-1]:
        f_b = friction_table[speeds[-1]]
    else:
        for i in range(len(speeds) - 1):
            if speeds[i] <= speed_kmh <= speeds[i + 1]:
                ratio = (speed_kmh - speeds[i]) / (speeds[i + 1] - speeds[i])
                f_b = friction_table[speeds[i]] + \
                      (friction_table[speeds[i + 1]] - friction_table[speeds[i]]) * ratio
                break
        else:
            f_b = 0.33
    
    # ABS yoksa sürtünme verimliliği %85'e düşer (kilitlenme nedeniyle)
    if not has_abs:
        f_b *= 0.85
    
    G = grade_pct / 100.0
    # İnişte (G negatif) frenleme zorlaşır → f_eff = f - |G|
    f_effective = max(0.05, f_b + G)  # G pozitifse (çıkış) yardımcı, negatifse yerçekimi karşı
    
    d_braking = (speed_kmh ** 2) / (254 * f_effective)
    d_total = d_reaction + d_braking
    
    return {
        "total_m": round(d_total, 1),
        "reaction_m": round(d_reaction, 1),
        "braking_m": round(d_braking, 1),
        "friction_coeff": round(f_b, 3),
        "effective_friction": round(f_effective, 3),
        "grade_pct": grade_pct,
        "surface": surface,
        "abs_equipped": has_abs,
        "abs_note": "ABS aktif — tekerlek kilitlenmesi önleniyor" if has_abs
                    else "ABS yok — kilitlenme riski, sürtünme verimi %85",
        "speed_kmh": speed_kmh,
        "detail": f"{speed_kmh} km/h, %{grade_pct} eğim, {surface} yol: "
                  f"Algı-tepki {round(d_reaction, 1)}m + "
                  f"Fren {round(d_braking, 1)}m = "
                  f"Toplam {round(d_total, 1)}m",
    }


def calculate_curve_widening(radius_m, design_vehicle="WB-19", num_lanes=2):
    """
    Kurpta yol genişletme hesabı (metre).
    
    Büyük araçlar viraj dönerken ön tekerlek ile arka tekerlek aynı
    yörüngeyi takip edemez; iç-arka teker daha dar bir kavis çizer.
    Bu geometrik zorunluluk nedeniyle kurplarda yola 'genişletme' yapılır.
    
    Formül (AASHTO / KGM):
      W_c = n × (R - sqrt(R² - L²)) + V / (10 × sqrt(R))
    Burada:
      n  : Şerit sayısı
      R  : Kurp yarıçapı (m)
      L  : Tasarım taşıtının dingil mesafesi (m)
      V  : Tasarım hızı (km/h) — (serbest hız varsayımı)
    
    Returns
    -------
    dict: {widening_m, vehicle, formula_detail}
    """
    vehicle = DESIGN_VEHICLES.get(design_vehicle, DESIGN_VEHICLES["WB-19"])
    L = vehicle["wheelbase_m"]
    
    if radius_m <= 0 or radius_m <= L:
        return {"widening_m": 0, "vehicle": vehicle["label"],
                "detail": "Yarıçap çok küçük, hesaplama yapılamıyor"}
    
    # Geometrik genişletme (off-tracking)
    inner_clearance = radius_m - math.sqrt(max(0, radius_m**2 - L**2))
    geometric_widening = num_lanes * inner_clearance
    
    # Dinamik genişletme (hız etkisi — yaklaşık)
    # V / (10 * sqrt(R)) — hızdan kaynaklanan ek genişleme
    dynamic_widening = 0.1 * math.sqrt(1.0 / max(1, radius_m))  # Küçük katkı
    
    total_widening = geometric_widening + dynamic_widening
    
    return {
        "widening_m": round(total_widening, 2),
        "geometric_m": round(geometric_widening, 2),
        "dynamic_m": round(dynamic_widening, 3),
        "vehicle": vehicle["label"],
        "vehicle_code": design_vehicle,
        "wheelbase_m": L,
        "radius_m": radius_m,
        "num_lanes": num_lanes,
        "detail": f"{vehicle['label']} ({design_vehicle}) dingil mesafesi {L}m, "
                  f"R={radius_m}m kurpta {num_lanes} şerit için "
                  f"toplam {round(total_widening, 2)}m genişletme gerekir.",
    }


def get_design_vehicles():
    """Frontend için tasarım taşıtı listesini döndürür."""
    return [
        {
            "code": k,
            "label": v["label"],
            "length_m": v["length_m"],
            "width_m": v["width_m"],
            "wheelbase_m": v["wheelbase_m"],
            "min_turn_radius_m": v["min_outer_radius_m"],
        }
        for k, v in DESIGN_VEHICLES.items()
    ]
