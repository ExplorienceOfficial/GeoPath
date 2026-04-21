"""
GeoPath Engine — Yatay Geometri Motoru (Horizontal Alignment Engine)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
KGM 2022 Karayolu Tasarım El Kitabı — Bölüm 4 (Yatay Geometri)
AASHTO Green Book — Chapter 3 (Horizontal Alignment)

Bu modül koridor A* çıktısını alarak profesyonel geometrik tasarım
elemanlarına dönüştürür:
  - Aliyman (Tangent / Düz Kesim)
  - Dairesel Kurp (Circular Curve — R, T, L, E, M)
  - Klotoid Geçiş Eğrisi (Spiral Transition — A parametresi)
  - Dever (Superelevation) Hesabı
  - İstasyon (Stationing / Chainage) Hesabı
  
Referanslar:
  KGM 2022 §4.1 — Min Yatay Kurp Yarıçapı
  KGM 2022 §4.3 — Geçiş Eğrisi (Klotoid) Parametreleri
  KGM 2022 §4.4 — Dever Oranları
  AASHTO 2018 — Table 3-7 (Min Radius vs Design Speed)
"""

import math
import numpy as np

# ═══════════════════════════════════════════════════════════
# HAVERSINE — Coğrafi Mesafe Hesabı
# ═══════════════════════════════════════════════════════════

def _haversine(lat1, lon1, lat2, lon2):
    """İki coğrafi nokta arası mesafe (metre)."""
    R = 6371000.0
    rlat1, rlat2 = math.radians(lat1), math.radians(lat2)
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat/2)**2 + math.cos(rlat1)*math.cos(rlat2)*math.sin(dlon/2)**2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _bearing(lat1, lon1, lat2, lon2):
    """İki nokta arası azimut (derece, 0=Kuzey, saat yönü)."""
    lat1, lon1, lat2, lon2 = map(math.radians, [lat1, lon1, lat2, lon2])
    dlon = lon2 - lon1
    x = math.sin(dlon) * math.cos(lat2)
    y = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    brng = math.atan2(x, y)
    return (math.degrees(brng) + 360) % 360


# ═══════════════════════════════════════════════════════════
# KGM / AASHTO STANDART TABLOLARI
# ═══════════════════════════════════════════════════════════

# Min Yatay Kurp Yarıçapı (KGM 2022 Tablo 4-1 / AASHTO Table 3-7)
# Anahtar: tasarım hızı (km/h), Değer: min radius (m)
MIN_RADIUS_TABLE = {
    30: 30, 40: 55, 50: 90, 60: 130, 70: 190,
    80: 250, 90: 340, 100: 450, 110: 560, 120: 700,
}

# Klotoid A Parametresi (KGM 2022 §4.3)
# A_min = sqrt(R * L_s_min) — L_s_min: min spiral uzunluğu  
# A_empirik ≈ R / 3 (yaygın pratik kural)
def _min_spiral_length(V, R):
    """
    Min spiral uzunluğu (metre).
    L_s = V³ / (46.656 * C * R)  (AASHTO)
    C = 1.2 m/s³ (comfort rate), V km/h
    """
    V_mps = V / 3.6
    C = 1.2  # yanal ivme değişim hızı (m/s³)
    Ls = (V_mps ** 3) / (C * R) if R > 0 else 0
    return max(Ls, 30.0)  # KGM minimum 30m


def _klothoid_A(R, Ls):
    """Klotoid A parametresi. A² = R * Ls"""
    return math.sqrt(R * Ls) if R > 0 and Ls > 0 else 0


def _superelevation(V, R, f=None):
    """
    Dever (superelevation) oranı hesabı.
    e = V² / (127 * R) - f
    KGM 2022 §4.4: e_max = %8
    f: yanal sürtünme katsayısı (hıza bağlı)
    """
    if f is None:
        # AASHTO Table 3-6 yaklaşımı
        f = max(0.08, 0.19 - 0.0009 * V)
    e = (V ** 2) / (127 * R) - f if R > 0 else 0
    return round(max(0.02, min(0.08, e)), 4)


# ═══════════════════════════════════════════════════════════
# INTERSECTION POINT (IP) TESPİTİ
# ═══════════════════════════════════════════════════════════

def _detect_intersection_points(coords, min_deflection_deg=5.0):
    """
    Koridor koordinatlarından Intersection Point'leri (IP) tespit eder.
    IP: Birbirini takip eden iki aliyman (düz hat) arasındaki
    defleksiyon açısının anlamlı olduğu nokta.
    
    Returns: list of dict {index, lat, lng, deflection_deg, bearing_in, bearing_out}
    """
    if len(coords) < 3:
        return []
    
    ips = []
    # Belirsizlik giderme: ardışık noktalar arası azimut farkını bul
    bearings = []
    for i in range(len(coords) - 1):
        b = _bearing(coords[i][0], coords[i][1], coords[i+1][0], coords[i+1][1])
        bearings.append(b)
    
    for i in range(1, len(bearings)):
        delta = bearings[i] - bearings[i-1]
        # Normalize [-180, 180]
        if delta > 180: delta -= 360
        if delta < -180: delta += 360
        
        abs_delta = abs(delta)
        if abs_delta >= min_deflection_deg:
            ips.append({
                "index": i,
                "lat": coords[i][0],
                "lng": coords[i][1],
                "deflection_deg": round(abs_delta, 2),
                "deflection_dir": "R" if delta > 0 else "L",
                "bearing_in": round(bearings[i-1], 2),
                "bearing_out": round(bearings[i], 2),
            })
    
    return ips


# ═══════════════════════════════════════════════════════════
# KURP ELEMANI TASARIMI
# ═══════════════════════════════════════════════════════════

def _design_curve(ip, design_speed, road_class_std):
    """
    Tek bir IP için tam kurp tasarımı yapar.
    
    Çıktılar:
      - R: Yarıçap (metre)
      - T: Tanjant mesafesi (metre) 
      - L: Kurp uzunluğu (metre)
      - E: Dış mesafe (metre)
      - M: Orta ordinat (metre)
      - Ls: Spiral uzunluğu (metre)
      - A: Klotoid parametresi
      - e: Dever oranı (%)
      - feasible: KGM'ye uygun mu
    """
    delta_rad = math.radians(ip["deflection_deg"])
    delta_deg = ip["deflection_deg"]
    
    # Min radius (KGM tablosu veya yol sınıfı)
    R_min = road_class_std.get("min_curve_radius", MIN_RADIUS_TABLE.get(design_speed, 250))
    R_abs_min = road_class_std.get("min_curve_radius_min", R_min * 0.8)
    
    # Tasarım yarıçapı: defleksiyona göre belirle
    # Küçük defleksiyonlarda büyük R, büyük defleksiyonlarda mümkün olan en büyük R
    if delta_deg < 15:
        R = R_min * 2.5  # Geniş kurp
    elif delta_deg < 30:
        R = R_min * 1.8
    elif delta_deg < 60:
        R = R_min * 1.3
    else:
        R = R_min  # Min radius kullan
    
    R = max(R, R_min)  # Asla min'in altına düşme
    
    # ── Kurp Geometrisi (Simple Circular Curve) ──
    T = R * math.tan(delta_rad / 2)                    # Tanjant mesafesi
    L = R * delta_rad                                   # Kurp uzunluğu
    E = R * (1 / math.cos(delta_rad / 2) - 1)          # Dış mesafe
    M = R * (1 - math.cos(delta_rad / 2))              # Orta ordinat
    
    # ── Klotoid (Spiral Transition) ──
    Ls = _min_spiral_length(design_speed, R)
    A = _klothoid_A(R, Ls)
    
    # ── Dever ──
    e = _superelevation(design_speed, R)
    
    # ── Duruş Görüş Mesafesi Kontrolü ──
    ssd_required = road_class_std.get("stopping_sight_distance", 130)
    # Kurp içindeki görüş mesafesi yaklaşık: S = sqrt(8*M*R) (iç şeritten)
    ssd_available = math.sqrt(8 * M * R) if M > 0 and R > 0 else float('inf')
    ssd_ok = ssd_available >= ssd_required
    
    # ── KGM Uygunluk ──
    feasible = R >= R_abs_min
    
    return {
        "R": round(R, 1),
        "T": round(T, 1),
        "L": round(L, 1),
        "E": round(E, 2),
        "M": round(M, 2),
        "Ls": round(Ls, 1),
        "A": round(A, 1),
        "e_pct": round(e * 100, 2),
        "delta_deg": round(delta_deg, 2),
        "delta_dir": ip["deflection_dir"],
        "ssd_required": ssd_required,
        "ssd_available": round(ssd_available, 1),
        "ssd_ok": ssd_ok,
        "R_min_kgm": R_min,
        "feasible": feasible,
    }


# ═══════════════════════════════════════════════════════════
# İSTASYON (CHAINAGE / STATIONING) HESABI
# ═══════════════════════════════════════════════════════════

def _compute_stationing(coords):
    """
    Koordinat zinciri boyunca kümülatif istasyon (km+m) hesaplar.
    Returns: list of float (metre cinsinden kümülatif mesafe)
    """
    stations = [0.0]
    for i in range(1, len(coords)):
        d = _haversine(coords[i-1][0], coords[i-1][1], coords[i][0], coords[i][1])
        stations.append(stations[-1] + d)
    return stations


# ═══════════════════════════════════════════════════════════
# ANA FONKSİYON: YATAY ALIGNMENT TASARIMI
# ═══════════════════════════════════════════════════════════

def design_horizontal_alignment(coords, road_class="devlet_yolu_2", road_class_std=None):
    """
    A* koridor çıktısını alarak tam yatay geometri tasarımı üretir.
    
    Pipeline:
      1. İstasyon (Chainage) hesapla
      2. IP (Intersection Point) tespiti
      3. Her IP için Kurp Tasarımı (R, T, L, Ls, A, e)
      4. Aliyman-Spiral-Kurp-Spiral-Aliyman (TSCST) dizisi oluştur
      5. KGM/AASHTO uygunluk raporu
    
    Returns:
      dict: {
        total_length_m, total_length_km,
        element_count, tangent_count, curve_count,
        elements: [...],  # Her geometrik eleman
        curves: [...],    # Sadece kurplar
        ips: [...],       # IP listesi
        stationing: [...],# İstasyon dizisi
        min_radius, max_deflection,
        feasibility: {compliant, violations, warnings},
        summary: str
      }
    """
    from engine.kgm_standards import ROAD_CLASSES
    
    if road_class_std is None:
        road_class_std = ROAD_CLASSES.get(road_class, ROAD_CLASSES["devlet_yolu_2"])
    
    design_speed = road_class_std["design_speed_range"][1]
    
    # ── 1. İSTASYON ──
    stations = _compute_stationing(coords)
    total_length_m = stations[-1] if stations else 0
    
    # ── 2. IP TESPİTİ ──
    # Koridor noktalarını örnekle (çok yoğun nokta kümesinde gürültü olabilir)
    sample_step = max(1, len(coords) // 200)
    sampled_coords = coords[::sample_step]
    if len(sampled_coords) > 2 and sampled_coords[-1] != coords[-1]:
        sampled_coords.append(coords[-1])
    
    ips = _detect_intersection_points(sampled_coords, min_deflection_deg=3.0)
    
    # ── 3. KURP TASARIMI ──
    curves = []
    for ip in ips:
        curve = _design_curve(ip, design_speed, road_class_std)
        curve["station_m"] = stations[min(ip["index"] * sample_step, len(stations)-1)]
        curve["station_km"] = f"{int(curve['station_m'] // 1000)}+{int(curve['station_m'] % 1000):03d}"
        curve["lat"] = ip["lat"]
        curve["lng"] = ip["lng"]
        curves.append(curve)
    
    # ── 4. ELEMAN DİZİSİ OLUŞTUR ──
    elements = []
    last_station = 0.0
    
    for i, curve in enumerate(curves):
        # Aliyman (Tangent) — önceki eleman ile bu kurp arası
        tangent_start = last_station
        tangent_end = curve["station_m"] - curve["T"] - curve["Ls"]
        if tangent_end > tangent_start:
            elements.append({
                "type": "tangent",
                "start_station_m": round(tangent_start, 1),
                "end_station_m": round(tangent_end, 1),
                "length_m": round(tangent_end - tangent_start, 1),
            })
        
        # Giriş Spirali (Entry Spiral)
        spiral_in_start = tangent_end
        spiral_in_end = spiral_in_start + curve["Ls"]
        elements.append({
            "type": "spiral_in",
            "start_station_m": round(spiral_in_start, 1),
            "end_station_m": round(spiral_in_end, 1),
            "length_m": curve["Ls"],
            "A": curve["A"],
            "R_end": curve["R"],
        })
        
        # Dairesel Kurp (Circular Arc)
        arc_start = spiral_in_end
        arc_end = arc_start + curve["L"]
        elements.append({
            "type": "circular_curve",
            "start_station_m": round(arc_start, 1),
            "end_station_m": round(arc_end, 1),
            "length_m": curve["L"],
            "R": curve["R"],
            "delta_deg": curve["delta_deg"],
            "direction": curve["delta_dir"],
            "e_pct": curve["e_pct"],
            "T": curve["T"],
            "E": curve["E"],
            "M": curve["M"],
            "lat": curve["lat"],
            "lng": curve["lng"],
        })
        
        # Çıkış Spirali (Exit Spiral)
        spiral_out_start = arc_end
        spiral_out_end = spiral_out_start + curve["Ls"]
        elements.append({
            "type": "spiral_out",
            "start_station_m": round(spiral_out_start, 1),
            "end_station_m": round(spiral_out_end, 1),
            "length_m": curve["Ls"],
            "A": curve["A"],
            "R_start": curve["R"],
        })
        
        last_station = spiral_out_end
    
    # Son aliyman
    if last_station < total_length_m:
        elements.append({
            "type": "tangent",
            "start_station_m": round(last_station, 1),
            "end_station_m": round(total_length_m, 1),
            "length_m": round(total_length_m - last_station, 1),
        })
    
    # ── 5. İSTATİSTİKLER VE UYGUNLUK ──
    tangent_count = sum(1 for e in elements if e["type"] == "tangent")
    curve_count = len(curves)
    min_radius = min((c["R"] for c in curves), default=None)
    max_deflection = max((c["delta_deg"] for c in curves), default=0)
    
    violations = []
    warnings = []
    
    R_min_kgm = road_class_std.get("min_curve_radius_min", 120)
    
    for i, c in enumerate(curves):
        if not c["feasible"]:
            violations.append({
                "code": f"HC-{i+1:03d}",
                "severity": "critical",
                "station": c["station_km"],
                "title": f"Kurp #{i+1}: R={c['R']}m < R_min={R_min_kgm}m",
                "detail": f"Defleksiyon {c['delta_deg']}° ({c['delta_dir']}), istasyon {c['station_km']}",
            })
        if not c["ssd_ok"]:
            warnings.append({
                "code": f"HC-SSD-{i+1:03d}",
                "severity": "warning",
                "station": c["station_km"],
                "title": f"Kurp #{i+1}: Duruş Görüş Mesafesi Yetersiz",
                "detail": f"Gerekli: {c['ssd_required']}m, Mevcut: ~{c['ssd_available']}m",
            })
    
    compliant = len(violations) == 0
    
    summary_lines = [
        f"Toplam uzunluk: {total_length_m/1000:.2f} km",
        f"Geometrik elemanlar: {len(elements)} ({tangent_count} aliyman, {curve_count} kurp)",
    ]
    if min_radius:
        summary_lines.append(f"Min kurp yarıçapı: {min_radius}m (KGM min: {R_min_kgm}m)")
    if max_deflection > 0:
        summary_lines.append(f"Maks defleksiyon: {max_deflection}°")
    if violations:
        summary_lines.append(f"⛔ {len(violations)} KGM ihlali tespit edildi")
    else:
        summary_lines.append("✅ Tüm yatay kurplar KGM standartlarına uygun")
    
    return {
        "total_length_m": round(total_length_m, 1),
        "total_length_km": round(total_length_m / 1000, 2),
        "element_count": len(elements),
        "tangent_count": tangent_count,
        "curve_count": curve_count,
        "elements": elements,
        "curves": curves,
        "ips": ips,
        "min_radius": min_radius,
        "max_deflection": round(max_deflection, 2),
        "design_speed": design_speed,
        "road_class": road_class,
        "feasibility": {
            "compliant": compliant,
            "violations": violations,
            "warnings": warnings,
        },
        "summary": " | ".join(summary_lines),
    }
