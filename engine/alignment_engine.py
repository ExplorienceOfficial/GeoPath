"""
GeoPath Engine -- Alignment Geometry Engine
============================================
Grid-smoothed yolu gercek karayolu geometrisine donusturur.

Pipeline:
  Corridor path -> Segment Extraction -> Tangent/Curve Classification ->
  Circular Arc Fitting -> Clothoid Transitions -> Curvature Validation

Referanslar:
  AASHTO Green Book Ch3 -- Horizontal Alignment
  KGM 2022 Karayolu Tasarim El Kitabi Bolum 4
  Euler Spiral (Clothoid): k(s) = s / (R * L)
"""
import numpy as np
import math
from engine.kgm_standards import ROAD_CLASSES

# Metre/derece donusum (orta enlem ~39N icin)
_DEG_TO_M_LAT = 111320.0
_DEG_TO_M_LNG = 111320.0 * math.cos(math.radians(39.0))


# =============================================================
# 1. ALIGNMENT SEGMENT EXTRACTION
# =============================================================

def _heading(p1, p2):
    """Iki nokta arasi azimut (radyan, kuzeyden saat yonunde)."""
    dy = (p2[0] - p1[0]) * _DEG_TO_M_LAT
    dx = (p2[1] - p1[1]) * _DEG_TO_M_LNG
    return math.atan2(dx, dy)


def _distance_m(p1, p2):
    """Iki koordinat arasi mesafe (metre)."""
    dy = (p2[0] - p1[0]) * _DEG_TO_M_LAT
    dx = (p2[1] - p1[1]) * _DEG_TO_M_LNG
    return math.sqrt(dy*dy + dx*dx)


def _normalize_angle(a):
    """Aciyi [-pi, pi] araligina normalize et."""
    while a > math.pi:
        a -= 2*math.pi
    while a < -math.pi:
        a += 2*math.pi
    return a


def extract_alignment_segments(coords, heading_threshold_deg=5.0):
    """
    Koordinat listesini tangent ve curve bolgelere ayirir.

    Returns: list of {type, start_idx, end_idx, heading_change_deg}
      type: 'tangent' veya 'curve'
    """
    if len(coords) < 3:
        return [{"type": "tangent", "start_idx": 0, "end_idx": len(coords)-1,
                 "heading_change_deg": 0}]

    thresh = math.radians(heading_threshold_deg)
    segments = []
    seg_start = 0
    seg_type = "tangent"
    prev_h = _heading(coords[0], coords[1])

    for i in range(1, len(coords)-1):
        cur_h = _heading(coords[i], coords[i+1])
        dh = abs(_normalize_angle(cur_h - prev_h))

        if seg_type == "tangent" and dh > thresh:
            # Tangent bitti, curve basliyor
            if i - seg_start >= 2:
                segments.append({"type": "tangent", "start_idx": seg_start,
                                 "end_idx": i, "heading_change_deg": 0})
            seg_start = i
            seg_type = "curve"
        elif seg_type == "curve" and dh < thresh * 0.5:
            # Curve bitti, tangent basliyor
            total_dh = abs(_normalize_angle(
                _heading(coords[seg_start], coords[seg_start+1]) -
                _heading(coords[i-1], coords[i])
            ))
            segments.append({"type": "curve", "start_idx": seg_start,
                             "end_idx": i,
                             "heading_change_deg": round(math.degrees(total_dh), 1)})
            seg_start = i
            seg_type = "tangent"
        prev_h = cur_h

    # Son segment
    total_dh = 0
    if seg_type == "curve" and seg_start < len(coords)-2:
        total_dh = abs(_normalize_angle(
            _heading(coords[seg_start], coords[min(seg_start+1, len(coords)-1)]) -
            _heading(coords[max(0, len(coords)-3)], coords[-1])
        ))
    segments.append({"type": seg_type, "start_idx": seg_start,
                     "end_idx": len(coords)-1,
                     "heading_change_deg": round(math.degrees(total_dh), 1)})
    return segments


# =============================================================
# 2. CIRCULAR ARC FITTING
# =============================================================

def fit_circular_arc(p1, p2, p3):
    """
    Uc noktadan gecen dairesel yay parametrelerini hesaplar.

    Returns: {center, radius_m, arc_angle_rad, direction}
      direction: +1 saat yonu, -1 ters saat yonu
      None: noktalar dogrusal ise
    """
    ax = p1[1] * _DEG_TO_M_LNG
    ay = p1[0] * _DEG_TO_M_LAT
    bx = p2[1] * _DEG_TO_M_LNG
    by = p2[0] * _DEG_TO_M_LAT
    cx = p3[1] * _DEG_TO_M_LNG
    cy = p3[0] * _DEG_TO_M_LAT

    d = 2 * (ax*(by-cy) + bx*(cy-ay) + cx*(ay-by))
    if abs(d) < 1e-10:
        return None  # Dogrusal

    ux = ((ax*ax + ay*ay)*(by-cy) + (bx*bx+by*by)*(cy-ay) + (cx*cx+cy*cy)*(ay-by)) / d
    uy = ((ax*ax + ay*ay)*(cx-bx) + (bx*bx+by*by)*(ax-cx) + (cx*cx+cy*cy)*(bx-ax)) / d

    radius = math.sqrt((ax-ux)**2 + (ay-uy)**2)

    # Yay acisi
    a1 = math.atan2(ay-uy, ax-ux)
    a3 = math.atan2(cy-uy, cx-ux)
    arc_angle = _normalize_angle(a3 - a1)

    # Yon: cross product ile
    cross = (bx-ax)*(cy-ay) - (by-ay)*(cx-ax)
    direction = 1 if cross < 0 else -1

    return {
        "center_m": (ux, uy),
        "center_ll": (uy / _DEG_TO_M_LAT, ux / _DEG_TO_M_LNG),
        "radius_m": radius,
        "arc_angle_rad": abs(arc_angle),
        "direction": direction,
    }


def _arc_points(center_m, radius, start_angle, arc_angle, direction, n_points=20):
    """Dairesel yay uzerinde n nokta uret (lat/lng)."""
    cx, cy = center_m
    points = []
    for i in range(n_points + 1):
        t = i / n_points
        angle = start_angle + direction * arc_angle * t
        px = cx + radius * math.cos(angle)
        py = cy + radius * math.sin(angle)
        lat = py / _DEG_TO_M_LAT
        lng = px / _DEG_TO_M_LNG
        points.append((lat, lng))
    return points


# =============================================================
# 3. CLOTHOID TRANSITION CURVES
# =============================================================

def approximate_clothoid(length_m, start_curvature, end_curvature, start_point,
                         start_heading, n_points=15):
    """
    Euler spiral (clothoid) yaklasimi.
    Egrilik k(s) = k_start + (k_end - k_start) * s / L seklinde dogrusal degisir.

    Sayisal integrasyon ile koordinat uretir (Euler metodu).
    """
    points = [start_point]
    ds = length_m / n_points
    x, y = start_point[1] * _DEG_TO_M_LNG, start_point[0] * _DEG_TO_M_LAT
    theta = start_heading

    for i in range(1, n_points + 1):
        s = i * ds
        # Dogrusal egrilik degisimi
        k = start_curvature + (end_curvature - start_curvature) * s / length_m
        theta += k * ds
        x += ds * math.cos(theta)
        y += ds * math.sin(theta)
        lat = y / _DEG_TO_M_LAT
        lng = x / _DEG_TO_M_LNG
        points.append((lat, lng))

    return points


def _compute_transition_length(radius_m, design_speed_kmh):
    """
    KGM/AASHTO gecis egrisi uzunlugu.
    L = V^3 / (3.6^3 * C * R)
    C: konfor orani (tipik 0.3 m/s^3)
    """
    v = design_speed_kmh / 3.6  # m/s
    c = 0.3  # comfort rate
    if radius_m <= 0:
        return 0
    l = v**3 / (c * radius_m)
    return max(50.0, min(l, 300.0))  # 50-300m arasi sinirla


# =============================================================
# 4. CURVATURE ANALYSIS
# =============================================================

def compute_curvature_profile(coords):
    """
    Koordinat listesi boyunca egrilik profili hesaplar.
    Returns: list of {station_m, curvature, radius_m}
    """
    if len(coords) < 3:
        return []

    profile = []
    station = 0.0

    for i in range(1, len(coords) - 1):
        d_prev = _distance_m(coords[i-1], coords[i])
        d_next = _distance_m(coords[i], coords[i+1])
        station += d_prev

        h1 = _heading(coords[i-1], coords[i])
        h2 = _heading(coords[i], coords[i+1])
        dh = _normalize_angle(h2 - h1)

        ds = (d_prev + d_next) / 2
        if ds < 5.0:  # 5m'den kisa segmentlerde curvature hesaplama (noise)
            continue
        curvature = dh / ds
        radius = abs(1.0 / curvature) if abs(curvature) > 1e-8 else float('inf')

        profile.append({
            "station_m": round(station, 1),
            "curvature": round(curvature, 6),
            "radius_m": round(radius, 1) if radius < 1e6 else None,
        })

    return profile


def compute_lateral_acceleration(coords, design_speed_kmh):
    """
    Yanal ivme profili: a_lat = V^2 * kappa
    Returns: list of {station_m, a_lat_mss, comfort_ok}
    """
    v = design_speed_kmh / 3.6
    profile = compute_curvature_profile(coords)
    result = []
    for p in profile:
        a_lat = v * v * abs(p["curvature"])
        result.append({
            "station_m": p["station_m"],
            "a_lat_mss": round(a_lat, 3),
            "comfort_ok": a_lat < 1.5,  # AASHTO konfor limiti ~1.5 m/s^2
        })
    return result


# =============================================================
# 5. HORIZONTAL ALIGNMENT SYNTHESIS
# =============================================================

def _emit_tangent(seg_coords, alignment_coords, elements):
    """Tangent segment'i alignment_coords'a ekle (duzgun ornekleme ile)."""
    if len(seg_coords) < 2:
        return 0.0
    length = sum(_distance_m(seg_coords[j], seg_coords[j+1])
                  for j in range(len(seg_coords)-1))
    elements.append({"type": "tangent", "length_m": round(length, 1),
                     "start_idx": len(alignment_coords)})
    n_pts = max(2, int(length / 50))
    for k in range(n_pts + 1):
        t = k / n_pts
        idx_f = t * (len(seg_coords) - 1)
        idx_i = int(idx_f)
        frac = idx_f - idx_i
        if idx_i >= len(seg_coords) - 1:
            alignment_coords.append(seg_coords[-1])
        else:
            lat = seg_coords[idx_i][0] + frac * (seg_coords[idx_i+1][0] - seg_coords[idx_i][0])
            lng = seg_coords[idx_i][1] + frac * (seg_coords[idx_i+1][1] - seg_coords[idx_i][1])
            alignment_coords.append((lat, lng))
    return length


def generate_engineered_alignment(coords, road_class="devlet_yolu_2"):
    """
    Grid-smoothed koordinatlari gercek karayolu geometrisine donusturur.

    Pipeline:
      1. Kink detection (heading break > 35 deg)
      2. Tangent-Arc-Tangent sentezi (kink noktalarinda)
      3. Transition curve ekleme
      4. Feasibility kontrolu — L-seklilli yollar reject edilir

    Returns dict with geometry_valid flag.
    """
    std = ROAD_CLASSES.get(road_class, ROAD_CLASSES["devlet_yolu_2"])
    min_radius = std["min_curve_radius_min"]
    design_speed = std["design_speed_range"][1]

    _empty = {"alignment_coords": list(coords), "segments": [], "elements": [],
              "curvature_profile": [], "geometry_report": {},
              "element_count": 0, "stats": {},
              "geometry_valid": False, "rejection_reason": "insufficient points"}

    if len(coords) < 5:
        return _empty

    # ==========================================================
    # STEP 1: Detect kinks (heading breaks > 35 deg)
    # ==========================================================
    kinks = []
    station = 0.0
    for i in range(1, len(coords) - 1):
        d_prev = _distance_m(coords[i-1], coords[i])
        station += d_prev
        h1 = _heading(coords[i-1], coords[i])
        h2 = _heading(coords[i], coords[i+1])
        dh_raw = _normalize_angle(h2 - h1)
        dh = abs(math.degrees(dh_raw))
        if dh > 35.0:
            kinks.append({"idx": i, "angle_deg": round(dh, 1),
                          "angle_rad": abs(dh_raw),
                          "station_m": round(station, 1),
                          "direction": 1 if dh_raw > 0 else -1})
            print(f"[AlignEngine] kink detected: angle={dh:.1f}deg, station={station:.0f}m")

    # ==========================================================
    # STEP 2: Build alignment — tangent-arc-tangent at kinks
    # ==========================================================
    alignment_coords = []
    elements = []
    total_tangent_m = 0.0
    total_curve_m = 0.0
    radii_used = []
    infeasible_kinks = []

    kink_set = {k["idx"] for k in kinks}
    breaks = sorted(set([0] + list(kink_set) + [len(coords) - 1]))

    # Arc parametreleri
    v_ms = design_speed / 3.6
    R_comfort = v_ms**2 / (9.81 * 0.18)
    R = max(min_radius, R_comfort)
    L_trans = _compute_transition_length(R, design_speed)

    for seg_i in range(len(breaks) - 1):
        si = breaks[seg_i]
        ei = breaks[seg_i + 1]
        seg_coords = coords[si:ei+1]

        if len(seg_coords) < 2:
            continue

        seg_len = sum(_distance_m(seg_coords[j], seg_coords[j+1])
                      for j in range(len(seg_coords)-1))

        is_kink = ei in kink_set and seg_i < len(breaks) - 2
        kink = next((k for k in kinks if k["idx"] == ei), None) if is_kink else None

        if not kink:
            total_tangent_m += _emit_tangent(seg_coords, alignment_coords, elements)
            continue

        # --- Kink processing: tangent-arc-tangent ---
        # T = R * tan(delta/2) — 180 dereceye yakin acilarda overflow
        half_angle = kink["angle_rad"] / 2
        if half_angle > math.radians(80):  # > 160 derece toplam → infeasible
            print(f"[AlignEngine] curve fit failed: angle {kink['angle_deg']}deg too sharp for arc fit")
            infeasible_kinks.append(kink)
            total_tangent_m += _emit_tangent(seg_coords, alignment_coords, elements)
            continue
        T = R * math.tan(half_angle) if kink["angle_rad"] > 0.02 else 0
        tangent_needed = T + L_trans

        # Outgoing segment length
        next_ei = breaks[seg_i + 2] if seg_i + 2 < len(breaks) else len(coords) - 1
        next_coords = coords[ei:next_ei+1]
        outgoing_len = sum(_distance_m(next_coords[j], next_coords[j+1])
                           for j in range(len(next_coords)-1)) if len(next_coords) > 1 else 0

        # Feasibility
        if seg_len < tangent_needed * 0.4 or outgoing_len < tangent_needed * 0.4:
            print(f"[AlignEngine] curve fit failed: insufficient tangent length "
                  f"(need {tangent_needed:.0f}m, have in={seg_len:.0f}m out={outgoing_len:.0f}m)")
            infeasible_kinks.append(kink)
            total_tangent_m += _emit_tangent(seg_coords, alignment_coords, elements)
            continue

        # -- Trim incoming tangent --
        trim_ratio = max(0.1, 1.0 - tangent_needed / max(1, seg_len))
        trim_idx = max(1, int(trim_ratio * (len(seg_coords) - 1)))
        trimmed = seg_coords[:trim_idx+1]
        total_tangent_m += _emit_tangent(trimmed, alignment_coords, elements)

        # -- Entry transition --
        p_end = trimmed[-1]
        h_in = _heading(trimmed[-2] if len(trimmed) >= 2 else trimmed[0], trimmed[-1])

        perp = h_in + kink["direction"] * math.pi / 2
        cx_m = p_end[1] * _DEG_TO_M_LNG + R * math.cos(perp)
        cy_m = p_end[0] * _DEG_TO_M_LAT + R * math.sin(perp)

        start_a = math.atan2(p_end[0]*_DEG_TO_M_LAT - cy_m,
                             p_end[1]*_DEG_TO_M_LNG - cx_m)

        n_trans = max(4, int(L_trans / 20))
        # Smoothstep entry
        arc_first = _arc_points((cx_m, cy_m), R, start_a,
                                 kink["angle_rad"] * 0.05, -kink["direction"], 1)
        if arc_first:
            for k in range(1, n_trans + 1):
                t = k / (n_trans + 1)
                ts = t * t * (3 - 2 * t)
                lat = p_end[0] + ts * (arc_first[0][0] - p_end[0])
                lng = p_end[1] + ts * (arc_first[0][1] - p_end[1])
                alignment_coords.append((lat, lng))
        elements.append({"type": "transition", "length_m": round(L_trans, 1),
                         "from_r": "inf", "to_r": round(R, 0)})

        # -- Circular arc --
        n_arc = max(10, int(R * kink["angle_rad"] / 15))
        arc_pts = _arc_points((cx_m, cy_m), R, start_a,
                               kink["angle_rad"], -kink["direction"], n_arc)
        alignment_coords.extend(arc_pts)
        arc_length = R * kink["angle_rad"]
        total_curve_m += arc_length
        radii_used.append(R)
        elements.append({"type": "circular", "radius_m": round(R, 1),
                         "length_m": round(arc_length, 1),
                         "direction": "R" if kink["direction"] > 0 else "L"})

        # -- Exit transition --
        if len(arc_pts) >= 2:
            p_arc_end = arc_pts[-1]
            next_trim_ratio = min(0.9, tangent_needed / max(1, outgoing_len))
            next_trim_idx = max(1, int(next_trim_ratio * (len(next_coords) - 1)))
            p_next = next_coords[min(next_trim_idx, len(next_coords)-1)]

            for k in range(1, n_trans + 1):
                t = k / (n_trans + 1)
                ts = t * t * (3 - 2 * t)
                lat = p_arc_end[0] + ts * (p_next[0] - p_arc_end[0])
                lng = p_arc_end[1] + ts * (p_next[1] - p_arc_end[1])
                alignment_coords.append((lat, lng))
            elements.append({"type": "transition", "length_m": round(L_trans, 1),
                             "from_r": round(R, 0), "to_r": "inf"})

    # ==========================================================
    # STEP 3: Feasibility
    # ==========================================================
    geometry_valid = True
    rejection_reason = None

    if infeasible_kinks:
        severe = [k for k in infeasible_kinks if k["angle_deg"] >= 70]
        if severe:
            geometry_valid = False
            rejection_reason = (f"geometry infeasible: {len(severe)} kink(s) >= 70deg "
                                f"cannot fit R={min_radius}m within corridor")
            print(f"[AlignEngine] candidate rejected due to infeasible geometry: "
                  f"{len(severe)} severe kink(s)")
        else:
            rejection_reason = (f"warning: {len(infeasible_kinks)} minor kink(s) "
                                f"with insufficient tangent length")

    # ==========================================================
    # STEP 4: Cleanup & report
    # ==========================================================
    clean = [alignment_coords[0]] if alignment_coords else []
    for i in range(1, len(alignment_coords)):
        if _distance_m(alignment_coords[i], clean[-1]) > 5.0:
            clean.append(alignment_coords[i])
    alignment_coords = clean

    curv_profile = compute_curvature_profile(alignment_coords)
    min_r_found = min(radii_used) if radii_used else None
    max_curvature = max((abs(p["curvature"]) for p in curv_profile), default=0)

    discontinuities = 0
    for i in range(1, len(curv_profile)):
        dk = abs(curv_profile[i]["curvature"] - curv_profile[i-1]["curvature"])
        ds = curv_profile[i]["station_m"] - curv_profile[i-1]["station_m"]
        if ds > 0 and dk / ds > 0.001:
            discontinuities += 1

    total_length = sum(_distance_m(alignment_coords[i], alignment_coords[i+1])
                       for i in range(len(alignment_coords)-1)) if len(alignment_coords) > 1 else 0

    geometry_report = {
        "total_length_m": round(total_length, 1),
        "tangent_length_m": round(total_tangent_m, 1),
        "curve_length_m": round(total_curve_m, 1),
        "tangent_ratio": round(total_tangent_m / max(1, total_length) * 100, 1),
        "element_count": len(elements),
        "curve_count": sum(1 for e in elements if e["type"] == "circular"),
        "transition_count": sum(1 for e in elements if e["type"] == "transition"),
        "min_radius_m": round(min_r_found, 1) if min_r_found else None,
        "min_radius_std_m": min_radius,
        "radius_compliant": min_r_found >= min_radius if min_r_found else True,
        "curvature_discontinuities": discontinuities,
        "design_speed_kmh": design_speed,
        "kinks_detected": len(kinks),
        "kinks_infeasible": len(infeasible_kinks),
    }

    print(f"[AlignEngine] {len(elements)} eleman, "
          f"{geometry_report['curve_count']} kurp, "
          f"min R={geometry_report['min_radius_m']}m, "
          f"{len(kinks)} kink, valid={geometry_valid}")

    return {
        "alignment_coords": alignment_coords,
        "segments": [],
        "elements": elements,
        "curvature_profile": curv_profile,
        "geometry_report": geometry_report,
        "element_count": len(elements),
        "stats": {"radii": [round(r, 1) for r in radii_used],
                  "max_curvature": round(max_curvature, 6), "kinks": kinks},
        "geometry_valid": geometry_valid,
        "rejection_reason": rejection_reason,
    }


# =============================================================
# 6. ALIGNMENT VALIDATION
# =============================================================

def validate_alignment(alignment_result, road_class="devlet_yolu_2"):
    """
    Muhendislik validasyonu -- yapay ceza YOKTUR.
    Returns: {valid, issues, score}
    """
    std = ROAD_CLASSES.get(road_class, ROAD_CLASSES["devlet_yolu_2"])
    report = alignment_result.get("geometry_report", {})
    issues = []

    # 1. Minimum radius
    min_r = report.get("min_radius_m")
    if min_r is not None and min_r < std["min_curve_radius_min"]:
        issues.append({
            "code": "ALN-001", "severity": "critical",
            "title": "Min kurp yaricapi ihlali",
            "detail": f"R={min_r}m < {std['min_curve_radius_min']}m (KGM limit)"
        })

    # 2. Curvature continuity
    disc = report.get("curvature_discontinuities", 0)
    if disc > 3:
        issues.append({
            "code": "ALN-002", "severity": "warning",
            "title": "Egrilik sureksizligi",
            "detail": f"{disc} noktada ani egrilik degisimi tespit edildi"
        })

    # 3. Lateral acceleration check
    coords = alignment_result.get("alignment_coords", [])
    if len(coords) > 5:
        lat_acc = compute_lateral_acceleration(coords, std["design_speed_range"][1])
        max_acc = max((a["a_lat_mss"] for a in lat_acc), default=0)
        if max_acc > 2.0:  # AASHTO hard limit
            issues.append({
                "code": "ALN-003", "severity": "critical",
                "title": "Yanal ivme limiti asildi",
                "detail": f"Maks a_lat={max_acc:.2f} m/s2 > 2.0 m/s2"
            })
        elif max_acc > 1.5:  # Comfort limit
            issues.append({
                "code": "ALN-003W", "severity": "warning",
                "title": "Yanal ivme konfor limitinde",
                "detail": f"Maks a_lat={max_acc:.2f} m/s2 (konfor limiti: 1.5)"
            })

    score = max(0, 100 - len([i for i in issues if i["severity"] == "critical"]) * 30
                    - len([i for i in issues if i["severity"] == "warning"]) * 10)

    return {
        "valid": len([i for i in issues if i["severity"] == "critical"]) == 0,
        "issues": issues,
        "score": score,
    }
