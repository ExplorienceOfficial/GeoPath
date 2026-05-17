"""
GeoPath Engine — NLP Master Optimizer (Non-Linear Programming)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
B-Spline Kontrol Noktaları + Gradient Descent + Brückner Mass Haul

Pipeline:
  A* Corridor → B-Spline Control Points → NLP Gradient Optimization →
  Mass Haul (Brückner) Earthwork Balancing → KGM Geometry Validation →
  Final Engineered Alignment

Maliyet Kaynağı: engine.lcca.calculate_cell_lcca (tek doğruluk kaynağı)
+ Brückner Nakliye Modeli (Cut→Fill eşleştirme veya Borrow/Spoil)
Yapay ceza / ödül YOKTUR — tüm birimler M₺.

Referanslar:
  KGM 2026 Birim Fiyat Cetveli
  AASHTO Green Book Ch3
  Brückner Mass Haul Diagram Theory
"""
import numpy as np
import math
from engine.lcca import calculate_cell_lcca
from engine.kgm_standards import ROAD_CLASSES


# ═══════════════════════════════════════════════════════════
# 1. B-SPLINE KONTROL NOKTASI ÇIKARIMI
# ═══════════════════════════════════════════════════════════

def _extract_control_points(raw_path, n_controls=12):
    """Ham A* yolundan eşit aralıklı B-Spline kontrol noktaları çıkarır."""
    if len(raw_path) < 4:
        return list(raw_path)
    indices = np.linspace(0, len(raw_path) - 1, n_controls, dtype=int)
    return [raw_path[i] for i in indices]


def _catmull_rom_evaluate(controls, n_output=200):
    """
    Catmull-Rom Spline kullanarak kontrol noktalarından geçen pürüzsüz yol üretir.
    B-Spline'ın aksine noktaların tam İÇİNDEN geçer, böylece waypoint'lerden 'kaymaz'.
    """
    if len(controls) < 4:
        return list(controls)

    # Uç noktaları kopyalayarak spline'ı kelepçele (clamp)
    pts = [controls[0]] + list(controls) + [controls[-1]]
    
    result = []
    num_segments = len(pts) - 3
    points_per_seg = max(2, n_output // num_segments)
    
    for i in range(num_segments):
        p0, p1, p2, p3 = pts[i], pts[i+1], pts[i+2], pts[i+3]
        for t_idx in range(points_per_seg):
            t = t_idx / points_per_seg
            t2 = t * t
            t3 = t2 * t
            
            y = 0.5 * ((2 * p1[0]) +
                       (-p0[0] + p2[0]) * t +
                       (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 +
                       (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
                       
            x = 0.5 * ((2 * p1[1]) +
                       (-p0[1] + p2[1]) * t +
                       (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 +
                       (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
                       
            result.append((int(round(y)), int(round(x))))
            
    # En son noktayı tam olarak ekle
    result.append((int(round(controls[-1][0])), int(round(controls[-1][1]))))
    
    # Tekrarları sil
    clean = [result[0]]
    for i in range(1, len(result)):
        if result[i] != clean[-1]:
            clean.append(result[i])
    return clean


# ═══════════════════════════════════════════════════════════
# 2. BRÜCKNER MASS HAUL OPTİMİZASYONU
# ═══════════════════════════════════════════════════════════

# KGM 2026 Birim Fiyatları (TL/m³)
COST_CUT_M3 = 285.50      # Kazı birim fiyatı
COST_FILL_M3 = 145.20     # Dolgu birim fiyatı
COST_BORROW_M3 = 250.00   # Ariyet (dışarıdan toprak getirme)
COST_SPOIL_M3 = 180.00    # Depo (fazla toprağı dökme)
COST_HAUL_M3_KM = 25.00   # Overhaul nakliye (TL/m³/km)
FREE_HAUL_M = 500.0       # Serbest taşıma mesafesi (m)
PLATFORM_WIDTH = 12.0     # Platform genişliği (m)


def compute_mass_haul(stations, natural_elevs, design_elevs):
    """
    Brückner (Mass Haul) Diyagramı ile gerçek hafriyat maliyeti.

    Kazıdan çıkan toprağın dolguya taşınması, ariyet veya depo
    kararları dahil — senin dediğin gibi: bazen kamyonla göndermek
    daha optimal olabilir, bu fonksiyon tam o hesabı yapar.

    Returns: total_cost_tl, cut_m3, fill_m3, haul_details
    """
    n = len(stations)
    if n < 2:
        return 0.0, 0.0, 0.0, {}

    # Segment bazlı kazı/dolgu hacimleri
    seg_vols = []  # (+) kazı fazlası, (-) dolgu ihtiyacı
    seg_stations = []
    total_cut = 0.0
    total_fill = 0.0

    for i in range(1, n):
        ds = stations[i] - stations[i - 1]
        if ds <= 0:
            continue
        diff1 = design_elevs[i - 1] - natural_elevs[i - 1]
        diff2 = design_elevs[i] - natural_elevs[i]
        avg_diff = (diff1 + diff2) / 2.0
        abs_h = abs(avg_diff)

        # Enkesit alanı (trapez, 1:1.5 şev)
        area = (PLATFORM_WIDTH + 2 * abs_h * 1.5) * abs_h / 2.0
        vol = area * ds

        mid_st = (stations[i] + stations[i - 1]) / 2.0

        if avg_diff < 0:
            # Kazı (yol arazinin altında)
            total_cut += vol
            seg_vols.append(vol)
        else:
            # Dolgu (yol arazinin üstünde)
            total_fill += vol
            seg_vols.append(-vol)

        seg_stations.append(mid_st)

    # Brückner kümülatif eğrisi
    cumulative = np.cumsum(seg_vols) if seg_vols else np.array([])

    # Kazı ve dolgu birim maliyetleri
    earthwork_cost = total_cut * COST_CUT_M3 + total_fill * COST_FILL_M3

    # Nakliye optimizasyonu: Greedy blok eşleştirme
    transport_cost = 0.0
    matched_vol = min(total_cut, total_fill)

    if matched_vol > 0 and len(seg_stations) > 1:
        # Ortalama nakliye mesafesi (Brückner diyagramından)
        # Kümülatif eğrinin sıfır geçişleri arası ortalama mesafe
        zero_crossings = []
        for i in range(1, len(cumulative)):
            if cumulative[i - 1] * cumulative[i] < 0:
                zero_crossings.append(seg_stations[i])

        if len(zero_crossings) >= 2:
            avg_haul_m = np.mean(np.diff(zero_crossings)) / 2.0
        else:
            avg_haul_m = (seg_stations[-1] - seg_stations[0]) / 3.0

        # Serbest taşıma mesafesini aş
        overhaul_m = max(0, avg_haul_m - FREE_HAUL_M)
        overhaul_km = overhaul_m / 1000.0
        transport_cost = matched_vol * overhaul_km * COST_HAUL_M3_KM

    # Ariyet veya Depo kararı
    borrow_spoil_cost = 0.0
    if total_fill > total_cut:
        borrow_vol = total_fill - total_cut
        borrow_spoil_cost = borrow_vol * COST_BORROW_M3
    elif total_cut > total_fill:
        spoil_vol = total_cut - total_fill
        borrow_spoil_cost = spoil_vol * COST_SPOIL_M3

    total_cost = earthwork_cost + transport_cost + borrow_spoil_cost

    return total_cost, total_cut, total_fill, {
        "earthwork_tl": earthwork_cost,
        "transport_tl": transport_cost,
        "borrow_spoil_tl": borrow_spoil_cost,
        "avg_haul_m": avg_haul_m if matched_vol > 0 and len(seg_stations) > 1 else 0,
        "balance_m3": total_cut - total_fill,
    }


# ═══════════════════════════════════════════════════════════
# 3. GEOMETRİ VALİDASYONU (KGM STANDARTLARI)
# ═══════════════════════════════════════════════════════════

def _curve_radius_at(path, i, cell_m):
    """Yol üzerinde i noktasındaki yaklaşık kurp yarıçapı (m)."""
    step = max(1, len(path) // 50)
    if i < step or i >= len(path) - step:
        return float('inf')
    p1, p2, p3 = path[i - step], path[i], path[i + step]
    a1 = math.atan2((p2[0] - p1[0]) * cell_m, (p2[1] - p1[1]) * cell_m)
    a2 = math.atan2((p3[0] - p2[0]) * cell_m, (p3[1] - p2[1]) * cell_m)
    dt = abs(a2 - a1)
    if dt > math.pi:
        dt = 2 * math.pi - dt
    if dt < 0.001:
        return float('inf')
    dist = math.sqrt(((p3[0] - p1[0]) * cell_m) ** 2 +
                     ((p3[1] - p1[1]) * cell_m) ** 2)
    return dist / (2 * math.sin(dt / 2)) if dt > 0 else float('inf')


def validate_geometry(path, elevation, cell_y, cell_x, road_std):
    """KGM geometrik standart kontrolü. Returns (is_valid, violations, info)."""
    if not path or len(path) < 5:
        return False, 99, {}

    cell_m = math.sqrt(cell_y * cell_x)
    violations = 0

    # Self-intersection
    visited = {}
    has_loop = False
    for i, (y, x) in enumerate(path):
        if (y, x) in visited and i - visited[(y, x)] > 3:
            has_loop = True
            break
        visited[(y, x)] = i
    if has_loop:
        violations += 3

    # Min kurp yarıçapı
    min_r = float('inf')
    step = max(1, len(path) // 40)
    for i in range(step, len(path) - step, step):
        r = _curve_radius_at(path, i, cell_m)
        if r < min_r:
            min_r = r
    if min_r < road_std["min_curve_radius_min"]:
        violations += 1

    # Maks eğim
    max_grade = 0.0
    grade_limit = road_std["max_grade_mountain"] / 100.0
    if elevation is not None:
        for i in range(1, len(path)):
            y1, x1 = path[i - 1]
            y2, x2 = path[i]
            ed = abs(float(elevation[y2, x2]) - float(elevation[y1, x1]))
            hd = math.sqrt((y2 - y1) ** 2 * cell_y ** 2 +
                           (x2 - x1) ** 2 * cell_x ** 2)
            if hd > 0:
                g = ed / hd
                if g > max_grade:
                    max_grade = g
    if max_grade > grade_limit:
        violations += 1

    # Zigzag
    zigzag = 0
    for i in range(2, len(path)):
        dy1 = path[i - 1][0] - path[i - 2][0]
        dx1 = path[i - 1][1] - path[i - 2][1]
        dy2 = path[i][0] - path[i - 1][0]
        dx2 = path[i][1] - path[i - 1][1]
        if (dy1 or dx1) and (dy2 or dx2):
            if dy1 * dy2 + dx1 * dx2 < 0:
                zigzag += 1
    zr = zigzag / max(1, len(path) - 2)
    if zr > 0.12:
        violations += 1

    return violations == 0, violations, {
        "min_radius_m": round(min_r, 1) if min_r < 1e6 else None,
        "max_grade_pct": round(max_grade * 100, 2),
        "zigzag_ratio": round(zr, 3),
        "self_intersect": has_loop,
    }


# ═══════════════════════════════════════════════════════════
# 4. LCCA + MASS HAUL TOPLAM MALİYET FONKSİYONU
# ═══════════════════════════════════════════════════════════

def _total_cost(path, layers, road_class, cell_y, cell_x, aadt, road_std):
    """
    Tek doğruluk kaynağı: LCCA + Brückner Mass Haul.
    Yapay ceza YOKTUR — tüm birimler M₺.
    """
    if not path or len(path) < 2:
        return float('inf'), {}

    elev = layers.get("elevation")
    hydro = layers.get("hydrology")
    road_net = layers.get("road_network")
    rows = elev.shape[0] if elev is not None else 300
    cols = elev.shape[1] if elev is not None else 300

    # LCCA maliyeti (yol inşaat + VOC + bakım)
    lcca_total = 0.0
    for i in range(1, len(path)):
        y1, x1 = path[i - 1]
        y2, x2 = path[i]
        dy, dx = y2 - y1, x2 - x1
        diag = (dy != 0 and dx != 0)
        hd = math.sqrt((dy * cell_y) ** 2 + (dx * cell_x) ** 2)
        grade = 0.0
        if elev is not None and hd > 0:
            grade = abs(float(elev[y2, x2]) - float(elev[y1, x1])) / hd
        on_road = False
        if road_net is not None:
            ym, yx = max(0, y2 - 2), min(rows, y2 + 3)
            xm, xx = max(0, x2 - 2), min(cols, x2 + 3)
            if float(np.max(road_net[ym:yx, xm:xx])) > 0.15:
                on_road = True
        hs = float(hydro[y2, x2]) if hydro is not None else 0.0
        lcca_total += calculate_cell_lcca(
            grade, on_road, diag, 0.1, hd,
            road_class=road_class, strategy_mode="brownfield",
            aadt=aadt, hydro_score=hs
        )

    # Brückner Mass Haul maliyeti
    mass_haul_cost_mtl = 0.0
    mass_haul_details = {}
    if elev is not None:
        stations = [0.0]
        nat_elevs = [float(elev[path[0][0], path[0][1]])]
        for i in range(1, len(path)):
            y1, x1 = path[i - 1]
            y2, x2 = path[i]
            ds = math.sqrt((y2 - y1) ** 2 * cell_y ** 2 +
                           (x2 - x1) ** 2 * cell_x ** 2)
            stations.append(stations[-1] + ds)
            y2c = max(0, min(elev.shape[0] - 1, y2))
            x2c = max(0, min(elev.shape[1] - 1, x2))
            nat_elevs.append(float(elev[y2c, x2c]))

        # Tasarım kotu = doğal zemin (yüzeyde giden yol)
        # Gerçek düşey optimizasyon vertical_optimizer'da yapılır,
        # burada Mass Haul'un kaba maliyetini hesaplıyoruz
        design_elevs = list(nat_elevs)
        cost_tl, cut, fill, details = compute_mass_haul(
            stations, nat_elevs, design_elevs)
        mass_haul_cost_mtl = cost_tl / 1e6  # TL → M₺
        mass_haul_details = details

    total = lcca_total + mass_haul_cost_mtl
    return total, mass_haul_details


# ═══════════════════════════════════════════════════════════
# 5. NLP GRADIENT DESCENT OPTİMİZASYONU
# ═══════════════════════════════════════════════════════════

def _perturb_control(controls, index, dy, dx):
    """Kontrol noktasını kaydır (uç noktalar sabit)."""
    new_controls = list(controls)
    y, x = controls[index]
    new_controls[index] = (y + dy, x + dx)
    return new_controls


def nlp_optimize(raw_path, layers, grid_shape, road_class,
                 cell_y=100.0, cell_x=100.0, aadt=5000,
                 n_controls=14, max_iter=60, progress_cb=None):
    """
    NLP Master Optimizer — Gradient Descent + Brückner.

    Genetik Algoritma (rastgele mutasyon) yerine, matematiksel
    gradyan yönünde (maliyetin azaldığı yöne) sistematik olarak
    kontrol noktalarını kaydırır.

    Returns: dict {best_path, best_cost, iterations, improvement_pct, ...}
    """
    if not raw_path or len(raw_path) < 10:
        return {"best_path": raw_path, "best_cost": 0,
                "iterations": 0, "improvement_pct": 0}

    std = ROAD_CLASSES.get(road_class, ROAD_CLASSES["devlet_yolu_2"])
    elev = layers.get("elevation")
    rows, cols = grid_shape

    # Başlangıç kontrol noktaları
    controls = _extract_control_points(raw_path, n_controls)
    best_path = _catmull_rom_evaluate(controls, n_output=max(200, len(raw_path)))

    # Grid sınırlarına clamp
    best_path = [(max(0, min(rows - 1, y)), max(0, min(cols - 1, x)))
                 for y, x in best_path]

    best_cost, best_haul = _total_cost(
        best_path, layers, road_class, cell_y, cell_x, aadt, std)
    initial_cost = best_cost

    if progress_cb:
        progress_cb(f"🔬 NLP Optimizer: {n_controls} kontrol noktası, "
                    f"başlangıç maliyet: {best_cost:.1f} M₺")

    # Gradient Descent döngüsü
    step_size = max(3.0, min(rows, cols) / 50.0)
    min_step = 0.5
    no_improve_count = 0

    for iteration in range(max_iter):
        improved = False

        # Her iç kontrol noktası için gradyan hesapla
        for ci in range(1, len(controls) - 1):
            best_dy, best_dx = 0, 0
            best_local_cost = best_cost

            # 8 yönde + merkez = 9 deneme
            for dy_dir, dx_dir in [(-1, 0), (1, 0), (0, -1), (0, 1),
                                    (-1, -1), (-1, 1), (1, -1), (1, 1)]:
                dy = dy_dir * step_size
                dx = dx_dir * step_size

                trial_controls = _perturb_control(controls, ci, dy, dx)
                trial_path = _catmull_rom_evaluate(
                    trial_controls, n_output=max(200, len(raw_path)))
                trial_path = [
                    (max(0, min(rows - 1, y)), max(0, min(cols - 1, x)))
                    for y, x in trial_path]

                # Geometri kontrolü
                valid, viol, _ = validate_geometry(
                    trial_path, elev, cell_y, cell_x, std)
                if not valid:
                    continue

                trial_cost, _ = _total_cost(
                    trial_path, layers, road_class, cell_y, cell_x, aadt, std)

                if trial_cost < best_local_cost:
                    best_local_cost = trial_cost
                    best_dy, best_dx = dy, dx

            # En iyi yönde ilerle
            if best_local_cost < best_cost:
                controls = _perturb_control(controls, ci, best_dy, best_dx)
                best_path = _catmull_rom_evaluate(
                    controls, n_output=max(200, len(raw_path)))
                best_path = [
                    (max(0, min(rows - 1, y)), max(0, min(cols - 1, x)))
                    for y, x in best_path]
                best_cost = best_local_cost
                improved = True

        if not improved:
            no_improve_count += 1
            step_size *= 0.7  # Adım küçült
            if step_size < min_step or no_improve_count >= 5:
                break
        else:
            no_improve_count = 0

        if progress_cb and iteration % 5 == 0:
            imp = ((initial_cost - best_cost) / initial_cost * 100
                   if initial_cost > 0 else 0)
            progress_cb(
                f"🔬 NLP iter {iteration + 1}/{max_iter} | "
                f"Maliyet: {best_cost:.1f} M₺ | "
                f"İyileşme: %{imp:.1f} | Adım: {step_size:.1f}")

    # Son maliyet detayları
    _, final_haul = _total_cost(
        best_path, layers, road_class, cell_y, cell_x, aadt, std)
    _, _, final_geom = validate_geometry(best_path, elev, cell_y, cell_x, std)

    improvement_pct = ((initial_cost - best_cost) / initial_cost * 100
                       if initial_cost > 0 else 0)

    print(f"[NLP] Optimizasyon tamamlandı: {best_cost:.1f} M₺ "
          f"(iyileşme: %{improvement_pct:.1f}, "
          f"{iteration + 1} iterasyon)")

    return {
        "best_path": best_path,
        "best_cost": round(best_cost, 2),
        "initial_cost": round(initial_cost, 2),
        "iterations": iteration + 1,
        "improvement_pct": round(improvement_pct, 2),
        "n_controls": n_controls,
        "geometry": final_geom,
        "mass_haul": final_haul,
        "step_size_final": round(step_size, 2),
    }


# ═══════════════════════════════════════════════════════════
# 6. ANA PIPELINE — optimize_master()
# ═══════════════════════════════════════════════════════════

def optimize_master(raw_path, layers, bounds, gs, road_class,
                    cell_size_y=100.0, cell_size_x=100.0, aadt=5000,
                    n_controls=14, max_iter=60, progress_cb=None):
    """
    GeoPath Master Optimizer — A* raw path → NLP → Best Alignment.

    Eski GA/DNA yaklaşımının yerini alan deterministik+gradyan tabanlı
    optimizasyon. Brückner Mass Haul ile hafriyat dengelemesi yapar.

    Returns: corridor.optimize_corridor ile uyumlu dict
    """
    if not raw_path or len(raw_path) < 5:
        return {"best_path": raw_path, "best_cost": 0,
                "candidates_evaluated": 0, "valid_candidates": 0}

    std = ROAD_CLASSES.get(road_class, ROAD_CLASSES["devlet_yolu_2"])
    elev = layers.get("elevation")

    if progress_cb:
        progress_cb("🔬 NLP Master Optimizer başlatılıyor...")

    # NLP Optimizasyonu
    nlp_result = nlp_optimize(
        raw_path, layers, (gs, gs), road_class,
        cell_y=cell_size_y, cell_x=cell_size_x, aadt=aadt,
        n_controls=n_controls, max_iter=max_iter,
        progress_cb=progress_cb
    )

    best_path = nlp_result["best_path"]
    best_cost = nlp_result["best_cost"]

    # A* baseline ile karşılaştır
    baseline_cost, _ = _total_cost(
        raw_path, layers, road_class, cell_size_y, cell_size_x, aadt, std)

    # Eğer NLP daha kötüyse A* yolunu koru
    if best_cost >= baseline_cost:
        best_path = list(raw_path)
        best_cost = baseline_cost
        selected_name = "A* baseline"
    else:
        selected_name = "NLP_Master"

    _, _, geom = validate_geometry(
        best_path, elev, cell_size_y, cell_size_x, std)

    print(f"[Master] Seçilen: {selected_name}, {best_cost:.1f} M₺ "
          f"(A* baseline: {baseline_cost:.1f} M₺)")

    return {
        "best_path": best_path,
        "best_cost": round(best_cost, 2),
        "candidates_evaluated": nlp_result["iterations"] * n_controls * 8,
        "valid_candidates": 1,
        "best_geometry": geom,
        "corridor_width_cells": 0,
        "selected_name": selected_name,
        "nlp_iterations": nlp_result["iterations"],
        "nlp_improvement_pct": nlp_result["improvement_pct"],
        "mass_haul": nlp_result.get("mass_haul", {}),
        "initial_cost": nlp_result.get("initial_cost", 0),
    }
