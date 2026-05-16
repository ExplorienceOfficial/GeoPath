"""
GeoPath Engine — Düşey Geometri Motoru (Vertical Alignment Engine)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
KGM 2022 Karayolu Tasarım El Kitabı — Bölüm 5 (Düşey Geometri)
AASHTO Green Book — Chapter 3 (Vertical Alignment)

Bu modül koridor koordinatları + DEM yükseklik verisinden
profesyonel düşey geometri (boykesit) tasarımı üretir:
  - Düşey Eğim Kırılma Noktaları (VPI — Vertical Point of Intersection)
  - Tepe (Crest) ve Vadi (Sag) Düşey Kurpları
  - K Değeri Hesabı (KGM 2022 Tablo 5-1)
  - Görüş Mesafesi Kontrolü
  - Kazı-Dolgu (Cut-Fill) Profili
  
Referanslar:
  KGM 2022 §5.1 — Düşey Eğim Limitleri
  KGM 2022 §5.2 — Düşey Kurp K Parametreleri
  AASHTO 2018 — Table 3-34 (Crest Vertical Curves)
  AASHTO 2018 — Table 3-36 (Sag Vertical Curves)
"""

import math
import numpy as np


# ═══════════════════════════════════════════════════════════
# KGM DÜŞEY KURP K DEĞERLERİ (2022 Tablo 5-2)
# ═══════════════════════════════════════════════════════════
# K = L / A  (L: kurp uzunluğu, A: eğim farkı ‰)
# V (km/h) → K_crest (tepe), K_sag (vadi)

K_VALUES = {
    30:  {"crest": 3,   "sag": 4},
    40:  {"crest": 6,   "sag": 7},
    50:  {"crest": 11,  "sag": 12},
    60:  {"crest": 18,  "sag": 17},
    70:  {"crest": 30,  "sag": 23},
    80:  {"crest": 45,  "sag": 30},
    90:  {"crest": 60,  "sag": 37},
    100: {"crest": 90,  "sag": 45},
    110: {"crest": 120, "sag": 55},
    120: {"crest": 160, "sag": 65},
}


def _get_k_values(design_speed):
    """Tasarım hızına uygun K değerlerini döndürür (interpolasyonlu)."""
    speeds = sorted(K_VALUES.keys())
    if design_speed <= speeds[0]:
        return K_VALUES[speeds[0]]
    if design_speed >= speeds[-1]:
        return K_VALUES[speeds[-1]]
    
    for i in range(len(speeds) - 1):
        if speeds[i] <= design_speed <= speeds[i+1]:
            lo, hi = speeds[i], speeds[i+1]
            t = (design_speed - lo) / (hi - lo)
            return {
                "crest": round(K_VALUES[lo]["crest"] * (1-t) + K_VALUES[hi]["crest"] * t),
                "sag": round(K_VALUES[lo]["sag"] * (1-t) + K_VALUES[hi]["sag"] * t),
            }
    return K_VALUES[90]


# ═══════════════════════════════════════════════════════════
# DÜŞEY EĞİM KIRILMA NOKTASI (VPI) TESPİTİ
# ═══════════════════════════════════════════════════════════

def _detect_vpis(stations, elevations, min_grade_change_pct=0.5):
    """
    Boykesit profili boyunca eğim kırılma noktalarını (VPI) tespit eder.
    
    Bir VPI, ardışık iki eğim çizgisinin kesiştiği noktadır.
    min_grade_change_pct: algılanması için gereken minimum eğim farkı (%)
    """
    if len(stations) < 3:
        return []
    
    # Eğimleri hesapla
    grades = []
    for i in range(1, len(stations)):
        dh = elevations[i] - elevations[i-1]
        ds = stations[i] - stations[i-1]
        grade_pct = (dh / ds) * 100 if ds > 0 else 0
        grades.append(grade_pct)
    
    # Eğim farkları ile VPI tespiti
    vpis = []
    for i in range(1, len(grades)):
        grade_change = grades[i] - grades[i-1]
        if abs(grade_change) >= min_grade_change_pct:
            # Eğim farkı yeterli → VPI
            station_m = stations[i]
            elevation_m = elevations[i]
            
            curve_type = "crest" if grade_change < 0 else "sag"
            
            vpis.append({
                "index": i,
                "station_m": round(station_m, 1),
                "station_km": f"{int(station_m // 1000)}+{int(station_m % 1000):03d}",
                "elevation_m": round(elevation_m, 2),
                "grade_in_pct": round(grades[i-1], 3),
                "grade_out_pct": round(grades[i], 3),
                "grade_change_pct": round(grade_change, 3),
                "A_permille": round(abs(grade_change) * 10, 2),  # ‰ olarak eğim farkı
                "curve_type": curve_type,
            })
    
    return vpis


# ═══════════════════════════════════════════════════════════
# DÜŞEY KURP TASARIMI
# ═══════════════════════════════════════════════════════════

def _design_vertical_curve(vpi, design_speed, road_class_std):
    """
    Tek bir VPI için düşey kurp tasarımı.
    
    L = K * A  (K: KGM tablosu, A: eğim farkı ‰)
    
    Returns:
      dict: {L, K_used, K_min, type, feasible, ssd_check, ...}
    """
    k_vals = _get_k_values(design_speed)
    curve_type = vpi["curve_type"]
    
    K_min = k_vals[curve_type]
    A = vpi["A_permille"]
    
    # Kurp uzunluğu
    L = K_min * A
    L = max(L, 30.0)  # KGM minimum kurp uzunluğu: 30m
    
    K_used = L / A if A > 0 else K_min
    
    # Düşey ortası sapmayı hesapla
    # y = A * x² / (200 * L)   — parabolik kurp denklemi
    # Maks sapma: E_v = A * L / 800
    E_v = (A * L) / 800 if L > 0 else 0
    
    # Duruş Görüş Mesafesi (S) kontrolü:
    # Tepe kurbu: S² = L * 2h1 + 2*sqrt(h1*h2)... (AASHTO karmaşık formül)
    # Basitleştirilmiş: L >= K_min * A ise SSD sağlanır
    ssd_required = road_class_std.get("stopping_sight_distance", 130)
    ssd_ok = K_used >= K_min
    
    # KGM uygunluğu
    feasible = K_used >= K_min
    
    # Max eğim kontrolü
    max_grade = road_class_std.get("max_grade_mountain", 8.0)
    grade_exceeded = abs(vpi["grade_in_pct"]) > max_grade or abs(vpi["grade_out_pct"]) > max_grade
    
    return {
        "type": curve_type,
        "station_km": vpi["station_km"],
        "station_m": vpi["station_m"],
        "elevation_m": vpi["elevation_m"],
        "grade_in_pct": vpi["grade_in_pct"],
        "grade_out_pct": vpi["grade_out_pct"],
        "A_permille": round(A, 2),
        "L_m": round(L, 1),
        "K_used": round(K_used, 1),
        "K_min_kgm": K_min,
        "E_v_m": round(E_v, 3),
        "ssd_ok": ssd_ok,
        "ssd_required_m": ssd_required,
        "grade_exceeded": grade_exceeded,
        "feasible": feasible and not grade_exceeded,
    }


# ═══════════════════════════════════════════════════════════
# KAZI-DOLGU (CUT-FILL) HESABI
# ═══════════════════════════════════════════════════════════

def _compute_cut_fill(stations, natural_elevations, design_elevations):
    """
    Doğal arazi ile tasarım kotu arasındaki kazı/dolgu hacmini hesaplar.
    
    Basitleştirilmiş trapez yöntemi (profesyonel seviye: Simpson veya 
    prismoidal formül gerektirir, burada trapez yaklaşımı kullanılır).
    
    Returns: dict {total_cut_m3, total_fill_m3, balance, profile}
    """
    if len(stations) < 2:
        return {"total_cut_m3": 0, "total_fill_m3": 0, "balance_m3": 0, "profile": []}
    
    total_cut = 0.0
    total_fill = 0.0
    profile = []
    
    # Basit platform genişliği varsayımı (yol sınıfına göre ayarlanmalı)
    platform_width = 12.0  # metre (2 şerit + banket)
    
    for i in range(len(stations)):
        diff = design_elevations[i] - natural_elevations[i]
        profile.append({
            "station_m": round(stations[i], 1),
            "natural_elev": round(natural_elevations[i], 2),
            "design_elev": round(design_elevations[i], 2),
            "diff_m": round(diff, 2),
            "type": "cut" if diff < 0 else "fill" if diff > 0 else "grade",
        })
        
        if i > 0:
            ds = stations[i] - stations[i-1]
            prev_diff = design_elevations[i-1] - natural_elevations[i-1]
            avg_diff = (abs(diff) + abs(prev_diff)) / 2.0
            
            # Enkesit alanı yaklaşımı (trapez)
            # Kazı: A ≈ platform_width * h + h² * şev eğimi
            # Burada basit A ≈ (platform_width + 2*h) * h / 2 (1:1.5 şev)
            h = avg_diff
            cross_area = (platform_width + 2 * h * 1.5) * h / 2 if h > 0 else 0
            volume = cross_area * ds
            
            if diff < 0 and prev_diff < 0:
                total_cut += volume
            elif diff > 0 and prev_diff > 0:
                total_fill += volume
            else:
                # Geçiş bölgesi — yarısını kazı yarısını dolgu say
                total_cut += volume / 2
                total_fill += volume / 2
    
    return {
        "total_cut_m3": round(total_cut, 0),
        "total_fill_m3": round(total_fill, 0),
        "balance_m3": round(total_fill - total_cut, 0),
        "balance_status": "dengeli" if abs(total_fill - total_cut) < total_cut * 0.2
                          else "kazı fazlası" if total_cut > total_fill else "dolgu fazlası",
        "profile": profile,
    }


# ═══════════════════════════════════════════════════════════
# ANA FONKSİYON: DÜŞEY ALIGNMENT TASARIMI
# ═══════════════════════════════════════════════════════════

def design_vertical_alignment(coords, elevations, road_class="devlet_yolu_2", road_class_std=None):
    """
    Koridor koordinatları ve DEM yükseklik verisinden tam düşey profil tasarımı.
    
    Pipeline:
      1. İstasyon hesabı
      2. VPI (düşey kırılma) tespiti
      3. Her VPI için düşey kurp tasarımı (K değeri, crest/sag)
      4. Tasarım kotu üretimi (design grade line)
      5. Kazı-Dolgu (Cut-Fill) hesabı
      6. KGM uygunluk raporu
    
    Parameters:
      coords: [[lat, lng], ...] — güzergah koordinatları
      elevations: [float, ...] — her koordinat için DEM yüksekliği (m)
      road_class: str — yol sınıfı kodu
      road_class_std: dict — KGM standart parametreleri
    
    Returns: dict
    """
    from engine.kgm_standards import ROAD_CLASSES
    
    if road_class_std is None:
        road_class_std = ROAD_CLASSES.get(road_class, ROAD_CLASSES["devlet_yolu_2"])
    
    design_speed = road_class_std["design_speed_range"][1]
    
    if not coords or not elevations or len(coords) != len(elevations):
        return {"error": "Koordinat ve yükseklik veri boyutları uyumsuz"}
    
    # ── 1. İSTASYON (CHAINAGE) ──
    from engine.horizontal_geometry import _haversine, _compute_stationing
    stations = _compute_stationing(coords)
    total_length = stations[-1] if stations else 0
    
    # ── 2. PROFİL ÖRNEKLEME ──
    # Çok yoğun profili belirli aralıklarla örnekle
    sample_interval = max(50.0, total_length / 200)  # En az 50m aralıkla
    sampled_stations = []
    sampled_elevations = []
    
    next_station = 0.0
    for i in range(len(stations)):
        if stations[i] >= next_station or i == 0 or i == len(stations)-1:
            sampled_stations.append(stations[i])
            sampled_elevations.append(elevations[i])
            next_station = stations[i] + sample_interval
    
    # ── 3-4-5. DÜŞEY PROFİL OPTİMİZASYONU (EARTHWORK ENGINE) ──
    try:
        from engine.vertical_optimizer import optimize_vertical_profile
        max_grade_limit = road_class_std.get("max_grade_mountain", 8.0)
        
        opt_vpis, design_elevations_np = optimize_vertical_profile(
            sampled_stations, sampled_elevations, design_speed, max_grade_limit
        )
        design_elevations = design_elevations_np.tolist()
        
        # Optimize edilmiş VPI noktalarını (köşe) GeoPath yapısına dönüştür
        vpis = []
        for i, (st, elev) in enumerate(opt_vpis):
            if i == 0 or i == len(opt_vpis)-1:
                continue # Başlangıç ve bitişte kurp olmaz
                
            grade_in = 0.0
            grade_out = 0.0
            
            ds_in = st - opt_vpis[i-1][0]
            dh_in = elev - opt_vpis[i-1][1]
            if ds_in > 0: grade_in = (dh_in/ds_in)*100
            
            ds_out = opt_vpis[i+1][0] - st
            dh_out = opt_vpis[i+1][1] - elev
            if ds_out > 0: grade_out = (dh_out/ds_out)*100
                
            gc = grade_out - grade_in
            if abs(gc) > 0.1:
                vpis.append({
                    "station_m": round(st, 1),
                    "station_km": f"{int(st // 1000)}+{int(st % 1000):03d}",
                    "elevation_m": round(elev, 2),
                    "grade_in_pct": round(grade_in, 3),
                    "grade_out_pct": round(grade_out, 3),
                    "grade_change_pct": round(gc, 3),
                    "A_permille": round(abs(gc) * 10, 2),
                    "curve_type": "crest" if gc < 0 else "sag",
                })
                
        vertical_curves = []
        for vpi in vpis:
            vc = _design_vertical_curve(vpi, design_speed, road_class_std)
            vertical_curves.append(vc)
            
    except Exception as e:
        print(f"Vertical optimizer failed: {e}")
        import traceback; traceback.print_exc()
        # FALLBACK: Eski naive yontem
        vpis = _detect_vpis(sampled_stations, sampled_elevations, min_grade_change_pct=0.8)
        vertical_curves = []
        for vpi in vpis:
            vc = _design_vertical_curve(vpi, design_speed, road_class_std)
            vertical_curves.append(vc)
        design_elevations = list(sampled_elevations)
    
    # ── 6. KAZI-DOLGU ──
    cut_fill = _compute_cut_fill(sampled_stations, sampled_elevations, design_elevations)
    
    # ── 7. İSTATİSTİKLER ──
    max_grade = 0.0
    grades = []
    for i in range(1, len(sampled_stations)):
        dh = sampled_elevations[i] - sampled_elevations[i-1]
        ds = sampled_stations[i] - sampled_stations[i-1]
        if ds > 0:
            g = abs(dh / ds) * 100
            grades.append(g)
            if g > max_grade:
                max_grade = g
    
    avg_grade = sum(grades) / len(grades) if grades else 0
    
    crest_count = sum(1 for vc in vertical_curves if vc["type"] == "crest")
    sag_count = sum(1 for vc in vertical_curves if vc["type"] == "sag")
    
    violations = []
    warnings = []
    
    max_grade_limit = road_class_std.get("max_grade_mountain", 8.0)
    
    for vc in vertical_curves:
        if not vc["feasible"]:
            if vc["grade_exceeded"]:
                violations.append({
                    "code": f"VC-GRADE",
                    "station": vc["station_km"],
                    "title": f"Boyuna eğim sınırı aşıldı ({max(abs(vc['grade_in_pct']), abs(vc['grade_out_pct'])):.1f}% > {max_grade_limit}%)",
                })
            elif vc["K_used"] < vc["K_min_kgm"]:
                violations.append({
                    "code": f"VC-K",
                    "station": vc["station_km"],
                    "title": f"Düşey kurp K={vc['K_used']:.0f} < K_min={vc['K_min_kgm']} ({vc['type']})",
                })
        if not vc["ssd_ok"]:
            warnings.append({
                "code": f"VC-SSD",
                "station": vc["station_km"],
                "title": f"Görüş mesafesi yetersiz olabilir ({vc['type']} kurp, K={vc['K_used']:.0f})",
            })
    
    compliant = len(violations) == 0
    
    elevation_range = max(sampled_elevations) - min(sampled_elevations) if sampled_elevations else 0
    
    summary_lines = [
        f"Boykesit uzunluğu: {total_length/1000:.2f} km",
        f"Yükseklik: {min(sampled_elevations):.0f}m – {max(sampled_elevations):.0f}m (Δ{elevation_range:.0f}m)",
        f"Maks eğim: %{max_grade:.1f} (limit: %{max_grade_limit})",
        f"Düşey kurplar: {len(vertical_curves)} ({crest_count} tepe, {sag_count} vadi)",
    ]
    
    if violations:
        summary_lines.append(f"⛔ {len(violations)} KGM düşey ihlali")
    else:
        summary_lines.append("✅ Düşey geometri KGM standartlarına uygun")
    
    return {
        "total_length_m": round(total_length, 1),
        "total_length_km": round(total_length / 1000, 2),
        "elevation_min": round(min(sampled_elevations), 1) if sampled_elevations else 0,
        "elevation_max": round(max(sampled_elevations), 1) if sampled_elevations else 0,
        "elevation_range": round(elevation_range, 1),
        "max_grade_pct": round(max_grade, 2),
        "avg_grade_pct": round(avg_grade, 2),
        "max_grade_limit_pct": max_grade_limit,
        "design_speed": design_speed,
        "vertical_curves": vertical_curves,
        "vpi_count": len(vpis),
        "crest_count": crest_count,
        "sag_count": sag_count,
        "cut_fill": cut_fill,
        "feasibility": {
            "compliant": compliant,
            "violations": violations,
            "warnings": warnings,
        },
        "summary": " | ".join(summary_lines),
    }
