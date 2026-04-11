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
"""

import math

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
    },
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

    # ── 3. DURUŞ GÖRÜŞ MESAFESİ TAHMİNİ ──
    # Eğim ve kurp ilişkisiyle görüş mesafesini tahmin et
    if max_slope_pct > 6 and min_detected_radius and min_detected_radius < 200:
        required_sight = std["stopping_sight_distance"]
        estimated_sight = int(min_detected_radius * 0.8)  # Yaklaşık
        if estimated_sight < required_sight:
            violations.append({
                "code": "GEO-003",
                "severity": "high",
                "icon": "👁️",
                "title": "Duruş Görüş Mesafesi Yetersiz Olabilir",
                "standard": f"KGM 2022 §3.5 — Min Duruş Görüş: {required_sight}m",
                "measured": f"~{estimated_sight}m (tahmin)",
                "detail": f"Dik eğim ve dar kurp kombinasyonu, duruş görüş mesafesini sınırlayabilir.",
                "recommendation": "Güzergahta şev kazısı yapılarak görüş açısı genişletilmelidir.",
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
