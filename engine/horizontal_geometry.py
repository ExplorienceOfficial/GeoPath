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
# Temel ilişki: A² = R × L
# Optik konfor: R/3 ≤ A ≤ R
def _min_spiral_length(V, R):
    """
    Asgari klotoid (geçiş eğrisi) uzunluğu (metre) — KGM 2022 Sayfa 42-44.
    
    Üç kriter kontrol edilir:
      1. Dinamik konfor: Min_Ls = 0.0214 × V³ / (R × C)
         C = 1.2 m/s³ (yanal ivme değişim hızı)
      2. Merkezkaç: Min_Ls = sqrt(24 × p_min × R)
         p_min = 0.20 m (asgari yanal ötelenme)
      3. Mutlak minimum: 30 m (KGM)
    """
    if R <= 0:
        return 30.0
    
    C = 1.2  # yanal ivme değişim hızı (m/s³)
    p_min = 0.20  # asgari yanal ötelenme (m)
    
    # 1. Dinamik konfor
    Ls_dynamic = 0.0214 * (V ** 3) / (R * C)
    
    # 2. Merkezkaç ivmesi
    Ls_centripetal = math.sqrt(24 * p_min * R)
    
    return max(30.0, Ls_dynamic, Ls_centripetal)


def _klothoid_A(R, Ls):
    """
    Klotoid A parametresi — KGM 2022 Sayfa 42.
    A² = R × L
    Optik konfor şartı: R/3 ≤ A ≤ R
    """
    if R <= 0 or Ls <= 0:
        return 0
    A = math.sqrt(R * Ls)
    # Optik konfor: R/3 ≤ A ≤ R
    A_min = R / 3.0
    A_max = R
    if A < A_min:
        A = A_min
    elif A > A_max:
        A = A_max
    return A


def _superelevation(V, R, f=None):
    """
    Dever (superelevation) oranı hesabı.
    e = V² / (127 * R) - f
    KGM 2022 §4.4: e_max = %8
    f: yanal sürtünme katsayısı (hıza bağlı — KGM 2022 Tablo 4-2)
    
    R_min denklemi: R_min = V² / (127 × (e_max/100 + f_max))
    Bu denklemden dever çözülür: e = V² / (127 × R) - f
    """
    if f is None:
        # KGM 2022 Tablo 4-2 bazlı yanal sürtünme (hıza bağlı interpolasyon)
        try:
            from engine.kgm_standards import get_lateral_friction
            f = get_lateral_friction(V)
        except ImportError:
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
    
    def perpendicular_distance(pt, line_start, line_end):
        # Convert lat/lng to meters for accurate distance
        # Approximate using equirectangular projection around line_start
        R = 6371000
        lat_rad = math.radians(line_start[0])
        dx_pt = math.radians(pt[1] - line_start[1]) * math.cos(lat_rad) * R
        dy_pt = math.radians(pt[0] - line_start[0]) * R
        dx_line = math.radians(line_end[1] - line_start[1]) * math.cos(lat_rad) * R
        dy_line = math.radians(line_end[0] - line_start[0]) * R
        
        line_mag = math.sqrt(dx_line**2 + dy_line**2)
        if line_mag == 0:
            return math.sqrt(dx_pt**2 + dy_pt**2)
        
        u = (dx_pt * dx_line + dy_pt * dy_line) / (line_mag**2)
        if u < 0 or u > 1:
            d1 = math.sqrt(dx_pt**2 + dy_pt**2)
            dx2 = math.radians(pt[1] - line_end[1]) * math.cos(lat_rad) * R
            dy2 = math.radians(pt[0] - line_end[0]) * R
            d2 = math.sqrt(dx2**2 + dy2**2)
            return min(d1, d2)
            
        ix = dx_line * u
        iy = dy_line * u
        return math.sqrt((dx_pt - ix)**2 + (dy_pt - iy)**2)

    def rdp(points, epsilon):
        dmax = 0.0
        index = 0
        for i in range(1, len(points) - 1):
            d = perpendicular_distance(points[i], points[0], points[-1])
            if d > dmax:
                index = i
                dmax = d
        if dmax >= epsilon:
            rec_results1 = rdp(points[:index+1], epsilon)
            rec_results2 = rdp(points[index:], epsilon)
            return rec_results1[:-1] + rec_results2
        else:
            return [points[0], points[-1]]
            
    # Epsilon = 15 meter tolerance to smooth out grid stair-stepping
    simplified_coords = rdp(coords, epsilon=15.0)
    
    ips = []
    # Belirsizlik giderme: ardışık noktalar arası azimut farkını bul
    bearings = []
    for i in range(len(simplified_coords) - 1):
        b = _bearing(simplified_coords[i][0], simplified_coords[i][1], simplified_coords[i+1][0], simplified_coords[i+1][1])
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
                "lat": simplified_coords[i][0],
                "lng": simplified_coords[i][1],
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
    
    # ── Dever ve Rakortman (Superelevation Runoff) ──
    e = _superelevation(design_speed, R)
    try:
        from engine.kgm_standards import calculate_superelevation_runoff
        runoff = calculate_superelevation_runoff(design_speed, e * 100)
        Lr = runoff["L_r"]
        Lt = runoff["L_t"]
    except Exception:
        Lr = Ls  # Klotoid varsa genellikle L_s = L_r kabul edilir
        Lt = 0
    
    # ── Duruş Görüş Mesafesi Kontrolü ──
    ssd_required = road_class_std.get("stopping_sight_distance", 130)
    # Kurp içindeki görüş mesafesi yaklaşık: S = sqrt(8*M*R) (iç şeritten)
    ssd_available = math.sqrt(8 * M * R) if M > 0 and R > 0 else float('inf')
    ssd_ok = ssd_available >= ssd_required
    
    # ── Kurp Genişletme (Tasarım Taşıtı Off-Tracking) ──
    try:
        from engine.kgm_standards import calculate_curve_widening
        widening = calculate_curve_widening(R, design_vehicle="WB-19", num_lanes=2)
        widening_m = widening["widening_m"]
        widening_detail = widening["detail"]
    except Exception:
        widening_m = 0
        widening_detail = "Genişletme hesaplanamadı"
    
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
        "e": round(e * 100, 1),
        "Lr": round(Lr, 1),
        "Lt": round(Lt, 1),
        "widening_m": round(widening_m, 2),
        "widening_detail": widening_detail,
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
        
        # En yakın koordinatı bularak istasyon değerini ata
        best_idx = 0
        min_d = float('inf')
        for idx_c, c in enumerate(coords):
            d = _haversine(ip["lat"], ip["lng"], c[0], c[1])
            if d < min_d:
                min_d = d
                best_idx = idx_c
                
        curve["station_m"] = stations[best_idx]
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
            "e_pct": curve.get("e_pct", curve.get("e", 0)),
            "T": curve["T"],
            "E": curve["E"],
            "M": curve["M"],
            "widening_m": curve.get("widening_m", 0),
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
    
    # Tangent (Aliyiman) uzunluk sınırları — KGM 2022 Sayfa 36
    max_tangent_length = 20 * design_speed  # maks aliyiman = 20 × V (m)
    min_tangent_same_dir = 6 * design_speed  # aynı yön virajlar arası min = 6 × V (m)
    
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
        
        # Küçük sapma açısı kontrolü — KGM 2022 Sayfa 52
        if c["delta_deg"] < 5.0:
            min_L_small_angle = 150 + (5.0 - c["delta_deg"]) * 30
            if c["L"] < min_L_small_angle:
                warnings.append({
                    "code": f"HC-ANG-{i+1:03d}",
                    "severity": "warning",
                    "station": c["station_km"],
                    "title": f"Kurp #{i+1}: Küçük Sapma Açısı İçin Kısa Kurp",
                    "detail": f"Δ={c['delta_deg']}° < 5° olduğu için kurp boyu en az {round(min_L_small_angle)}m olmalı (Mevcut: {c['L']}m). "
                              "Aksi takdirde uzaktan kırık gibi görünür.",
                })
        # Yanal görüş açıklığı kontrolü
        if c.get("M", 0) > 0 and c["ssd_required"] > 0:
            try:
                from engine.kgm_standards import calculate_lateral_clearance
                lat_clr = calculate_lateral_clearance(c["R"], c["ssd_required"])
                if lat_clr["clearance_m"] > c["M"] * 5:  # Çok fazla şev kazısı gerekiyorsa
                    warnings.append({
                        "code": f"HC-LAT-{i+1:03d}",
                        "severity": "warning",
                        "station": c["station_km"],
                        "title": f"Kurp #{i+1}: Yanal Görüş Açıklığı Kritik",
                        "detail": f"Viraj iç tarafında {lat_clr['clearance_m']}m açıklık gerekli "
                                  f"(göz hizası 1.08m, hedef 0.20m)",
                    })
            except Exception:
                pass
    
    # Tangent uzunluk kontrolleri
    for e in elements:
        if e["type"] == "tangent":
            tlen = e["length_m"]
            if tlen > max_tangent_length:
                warnings.append({
                    "code": "HC-TAN-MAX",
                    "severity": "warning",
                    "station": f"{int(e['start_station_m']//1000)}+{int(e['start_station_m']%1000):03d}",
                    "title": f"Aliyiman Çok Uzun: {round(tlen)}m > {max_tangent_length}m",
                    "detail": f"Monoton sürüş ve aşırı hız riski — maks 20×V = {max_tangent_length}m",
                })
    
    # Kırık Kurp ve Bileşik Kurp Kontrolleri — KGM 2022 Sayfa 52-54
    for i in range(len(curves) - 1):
        c1 = curves[i]
        c2 = curves[i+1]
        
        # Ardışık kurplar arası net aliyiman mesafesi
        c1_end = float(c1["station_m"]) + float(c1["T"])
        c2_start = float(c2["station_m"]) - float(c2["T"])
        tangent_between = c2_start - c1_end
        
        if c1["delta_dir"] == c2["delta_dir"]:
            # Aynı yönlü kurplar
            if tangent_between <= 1.0:  # Neredeyse bitişik (Bileşik Kurp)
                ratio = max(c1["R"], c2["R"]) / min(c1["R"], c2["R"])
                if ratio > 1.5:
                    warnings.append({
                        "code": f"HC-CMP-{i+1:03d}",
                        "severity": "warning",
                        "station": f"{c1['station_km']} - {c2['station_km']}",
                        "title": "Bileşik Kurp Yarıçap Oranı İhlali",
                        "detail": f"R1={c1['R']}m, R2={c2['R']}m. Oran ({round(ratio, 2)}) > 1.5 olmamalıdır.",
                    })
            elif tangent_between < min_tangent_same_dir:
                # Arada kısa aliyiman var (Kırık Kurp)
                warnings.append({
                    "code": f"HC-BRK-{i+1:03d}",
                    "severity": "warning",
                    "station": f"{c1['station_km']} - {c2['station_km']}",
                    "title": "Kırık Kurp (Broken Back Curve)",
                    "detail": f"Aynı yönlü iki kurp arası mesafe {round(tangent_between)}m < {min_tangent_same_dir}m (6×V). "
                              "Sürücüde estetik dışı ve tehlikeli his yaratır. Tek bir kurp yapılmalıdır.",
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
