"""
GeoPath Engine — Koridor Optimizasyon Modülü
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
A* ham yolunu mühendislik-geçerli güzergaha dönüştürür.

Pipeline:
  A* raw path → Corridor Buffer → Candidate Generation →
  Geometry Validation → LCCA Evaluation → Best Alignment

Maliyet kaynağı: engine.lcca.calculate_cell_lcca (tek doğruluk kaynağı)
Yapay ceza / ödül YOKTUR.
"""
import numpy as np
import math
from engine.lcca import calculate_cell_lcca
from engine.kgm_standards import ROAD_CLASSES


# ═══════════════════════════════════════════════════════════
# 1. KORİDOR BUFFER
# ═══════════════════════════════════════════════════════════

def extract_corridor(raw_path, grid_shape, width_cells=15):
    """A* path etrafında koridor maskesi oluşturur."""
    rows, cols = grid_shape
    mask = np.zeros((rows, cols), dtype=bool)
    for y, x in raw_path:
        y0 = max(0, y - width_cells)
        y1 = min(rows, y + width_cells + 1)
        x0 = max(0, x - width_cells)
        x1 = min(cols, x + width_cells + 1)
        mask[y0:y1, x0:x1] = True
    return mask


# ═══════════════════════════════════════════════════════════
# 2. ADAY ÜRETİMİ
# ═══════════════════════════════════════════════════════════

def _subsample(path, interval=15):
    """Ham yolu kontrol noktalarına indirger."""
    if len(path) <= 3:
        return list(path)
    pts = [path[0]]
    for i in range(interval, len(path) - 1, interval):
        pts.append(path[i])
    pts.append(path[-1])
    return pts


def _catmull_rom(controls, density=10):
    """Catmull-Rom spline — scipy gerektirmez."""
    if len(controls) < 2:
        return list(controls)
    pts = [controls[0]] + list(controls) + [controls[-1]]
    result = []
    for i in range(1, len(pts) - 2):
        p0 = np.array(pts[i-1], dtype=float)
        p1 = np.array(pts[i], dtype=float)
        p2 = np.array(pts[i+1], dtype=float)
        p3 = np.array(pts[i+2], dtype=float)
        for t_idx in range(density):
            t = t_idx / density
            t2, t3 = t*t, t*t*t
            pt = 0.5 * ((2*p1) + (-p0+p2)*t +
                        (2*p0 - 5*p1 + 4*p2 - p3)*t2 +
                        (-p0 + 3*p1 - 3*p2 + p3)*t3)
            result.append((int(round(pt[0])), int(round(pt[1]))))
    result.append(controls[-1])
    return result


def _lateral_offset(controls, corridor_mask, magnitude, seed=0):
    """Kontrol noktalarını koridor içinde lateral kaydırır. Uçlar sabit."""
    rng = np.random.RandomState(seed)
    rows, cols = corridor_mask.shape
    out = [controls[0]]
    for i in range(1, len(controls) - 1):
        y, x = controls[i]
        dy = controls[min(i+1, len(controls)-1)][0] - controls[max(i-1, 0)][0]
        dx = controls[min(i+1, len(controls)-1)][1] - controls[max(i-1, 0)][1]
        ln = math.sqrt(dy*dy + dx*dx) + 1e-9
        py, px = -dx/ln, dy/ln  # perpendicular
        off = rng.uniform(-magnitude, magnitude)
        ny = max(0, min(rows-1, int(round(y + py*off))))
        nx = max(0, min(cols-1, int(round(x + px*off))))
        out.append((ny, nx) if corridor_mask[ny, nx] else (y, x))
    out.append(controls[-1])
    return out


def _snap(path, corridor_mask):
    """Yolu koridor içine sıkıştır, tekrarları sil."""
    rows, cols = corridor_mask.shape
    snapped = []
    for y, x in path:
        y = max(0, min(rows-1, y))
        x = max(0, min(cols-1, x))
        if corridor_mask[y, x]:
            snapped.append((y, x))
        elif snapped:
            snapped.append(snapped[-1])
    if not snapped:
        return path
    result = [snapped[0]]
    for i in range(1, len(snapped)):
        if snapped[i] != snapped[i-1]:
            result.append(snapped[i])
    return result


def _generate_candidates(raw_path, corridor_mask, n=24):
    """Koridor içinde N aday merkez hattı üretir (v3 — çeşitlendirilmiş)."""
    candidates = [("A* baseline", list(raw_path))]

    rows = corridor_mask.shape[0]
    max_off = min(20, rows // 8)

    # 3 farklı subsample sıklığı → farklı kontrol noktası çözünürlüğü
    intervals = [
        max(5, len(raw_path) // 30),   # Sık (detaylı kontrol)
        max(5, len(raw_path) // 15),   # Orta
        max(5, len(raw_path) // 8),    # Seyrek (agresif düzleştirme)
    ]

    for ivl_idx, interval in enumerate(intervals):
        base_ctrl = _subsample(raw_path, interval)

        # Spline-smoothed baseline
        smooth = _snap(_catmull_rom(base_ctrl, density=interval), corridor_mask)
        if len(smooth) >= 5:
            candidates.append((f"Spline-{ivl_idx}", smooth))

        # Simetrik lateral offset çiftleri (sol & sağ)
        n_offsets = max(2, (n - 4) // (len(intervals) * 2))
        for k in range(n_offsets):
            mag = max_off * (k + 1) / max(1, n_offsets)
            # Pozitif yön (sağ)
            perturbed_r = _lateral_offset(base_ctrl, corridor_mask, mag,
                                          seed=ivl_idx*1000 + k*137 + 42)
            splined_r = _snap(_catmull_rom(perturbed_r, density=interval), corridor_mask)
            if len(splined_r) >= 5:
                candidates.append((f"R-{ivl_idx}-{k+1}", splined_r))

            # Negatif yön (sol)
            perturbed_l = _lateral_offset(base_ctrl, corridor_mask, -mag,
                                          seed=ivl_idx*1000 + k*137 + 99)
            splined_l = _snap(_catmull_rom(perturbed_l, density=interval), corridor_mask)
            if len(splined_l) >= 5:
                candidates.append((f"L-{ivl_idx}-{k+1}", splined_l))

    return candidates


# ═══════════════════════════════════════════════════════════
# 3. GEOMETRİ VALİDASYONU
# ═══════════════════════════════════════════════════════════

def _curve_radius_at(path, i, cell_m):
    """Grid path üzerinde i noktasındaki yaklaşık kurp yarıçapı (m)."""
    step = max(1, len(path) // 50)
    if i < step or i >= len(path) - step:
        return float('inf')
    p1, p2, p3 = path[i-step], path[i], path[i+step]
    a1 = math.atan2((p2[0]-p1[0])*cell_m, (p2[1]-p1[1])*cell_m)
    a2 = math.atan2((p3[0]-p2[0])*cell_m, (p3[1]-p2[1])*cell_m)
    dt = abs(a2 - a1)
    if dt > math.pi:
        dt = 2*math.pi - dt
    if dt < 0.001:
        return float('inf')
    dist = math.sqrt(((p3[0]-p1[0])*cell_m)**2 + ((p3[1]-p1[1])*cell_m)**2)
    return dist / (2 * math.sin(dt/2))


def _check_self_intersection(path):
    """
    Grid üzerinde Topological Validity kontrolü.
    Yolun kendi üstünden geçmesi (loop) veya bitişik hücrelere geri dönmesi (micro-loop)
    durumunu tespit eder. Gerçek bir highway kendi üstünden aynı kotta geçemez.
    """
    visited = {}
    for i, (y, x) in enumerate(path):
        # Ayni hucreye tekrar donus (Loop)
        if (y, x) in visited:
            if i - visited[(y, x)] > 2:
                return True
        visited[(y, x)] = i
        
        # Micro-loop (kendi ustunden gecmese de, kil payi siyirmasi)
        # 5 adim oncesinden eski bir konuma 1 hucre yaklasmak fiziksel olarak imkansiz donus demektir.
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy == 0 and dx == 0:
                    continue
                ny, nx = y + dy, x + dx
                if (ny, nx) in visited:
                    if i - visited[(ny, nx)] > 5:
                        return True
    return False


def validate_candidate(path, elevation, cell_y, cell_x, road_std):
    """
    KGM geometrik standart kontrolü.
    Returns: (is_valid, violation_count, geometry_dict)
    """
    if not path or len(path) < 5:
        return False, 99, {}

    cell_m = math.sqrt(cell_y * cell_x)
    violations = 0

    # 0. Topological Validity (Self-Intersection Rejection)
    # Eger yol kendi ustunden geciyorsa veya sacma looplar yapiyorsa aninda reddet.
    has_intersection = _check_self_intersection(path)
    if has_intersection:
        violations += 3  # Agir ihlal

    # 1. Min kurp yarıçapı
    min_r = float('inf')
    step = max(1, len(path) // 40)
    for i in range(step, len(path)-step, step):
        r = _curve_radius_at(path, i, cell_m)
        if r < min_r:
            min_r = r
    if min_r < road_std["min_curve_radius_min"]:
        violations += 1

    # 2. Maks eğim
    max_grade = 0.0
    grade_limit = road_std["max_grade_mountain"] / 100.0
    if elevation is not None:
        for i in range(1, len(path)):
            y1, x1 = path[i-1]
            y2, x2 = path[i]
            ed = abs(float(elevation[y2, x2]) - float(elevation[y1, x1]))
            hd = math.sqrt((y2-y1)**2 * cell_y**2 + (x2-x1)**2 * cell_x**2)
            if hd > 0:
                g = ed / hd
                if g > max_grade:
                    max_grade = g
    if max_grade > grade_limit:
        violations += 1

    # 3. Zigzag (heading continuity)
    zigzag = 0
    for i in range(2, len(path)):
        dy1 = path[i-1][0] - path[i-2][0]
        dx1 = path[i-1][1] - path[i-2][1]
        dy2 = path[i][0] - path[i-1][0]
        dx2 = path[i][1] - path[i-1][1]
        if (dy1 or dx1) and (dy2 or dx2):
            if dy1*dy2 + dx1*dx2 < 0:
                zigzag += 1
    zr = zigzag / max(1, len(path)-2)
    if zr > 0.15:
        violations += 1

    return violations == 0, violations, {
        "self_intersect": has_intersection,
        "min_radius_m": round(min_r, 1) if min_r < 1e6 else None,
        "max_grade_pct": round(max_grade * 100, 2),
        "zigzag_ratio": round(zr, 3),
    }


# ═══════════════════════════════════════════════════════════
# 4. LCCA DEĞERLENDİRME (Tek Doğruluk Kaynağı)
# ═══════════════════════════════════════════════════════════

def evaluate_cost(path, layers, road_class, cell_y, cell_x, aadt=5000):
    """Aday güzergahın toplam LCCA maliyeti (M₺). Yapay ceza YOKTUR."""
    if not path or len(path) < 2:
        return float('inf')
    elev = layers.get("elevation")
    hydro = layers.get("hydrology")
    road_net = layers.get("road_network")
    rows = elev.shape[0] if elev is not None else 300
    cols = elev.shape[1] if elev is not None else 300
    total = 0.0
    for i in range(1, len(path)):
        y1, x1 = path[i-1]
        y2, x2 = path[i]
        dy, dx = y2-y1, x2-x1
        diag = (dy != 0 and dx != 0)
        hd = math.sqrt((dy*cell_y)**2 + (dx*cell_x)**2)
        grade = 0.0
        if elev is not None and hd > 0:
            grade = abs(float(elev[y2,x2]) - float(elev[y1,x1])) / hd
        on_road = False
        if road_net is not None:
            ym, yx = max(0,y2-2), min(rows,y2+3)
            xm, xx = max(0,x2-2), min(cols,x2+3)
            if float(np.max(road_net[ym:yx, xm:xx])) > 0.15:
                on_road = True
        hs = float(hydro[y2,x2]) if hydro is not None else 0.0
        total += calculate_cell_lcca(
            grade, on_road, diag, 0.1, hd,
            road_class=road_class, strategy_mode="brownfield",
            aadt=aadt, hydro_score=hs
        )
    return total


# ═══════════════════════════════════════════════════════════
# 5. ANA PİPELINE
# ═══════════════════════════════════════════════════════════

def optimize_corridor(raw_path, layers, bounds, gs, road_class,
                      cell_size_y=100.0, cell_size_x=100.0, aadt=5000,
                      n_candidates=24, corridor_width=15, progress_cb=None):
    """
    A* raw path → Corridor → Deterministik Adaylar + GA → Best.
    Yapay ceza YOKTUR. Geçerli adaylar maliyet bazında tercih edilir.
    """
    if not raw_path or len(raw_path) < 5:
        return {"best_path": raw_path, "best_cost": 0,
                "candidates_evaluated": 0, "valid_candidates": 0}

    std = ROAD_CLASSES.get(road_class, ROAD_CLASSES["devlet_yolu_2"])
    elev = layers.get("elevation")

    # Koridor genişliği — yol sınıfına göre
    wf = {"otoyol": 1.5, "devlet_yolu_1": 1.2, "devlet_yolu_2": 1.0, "il_yolu": 0.8}
    w = int(corridor_width * wf.get(road_class, 1.0))
    mask = extract_corridor(raw_path, (gs, gs), w)

    if progress_cb:
        progress_cb(f"🛤️ Koridor optimizasyonu: ±{w} hücre, {n_candidates} aday...")

    # ─────────────────────────────────────────
    # AŞAMA 1: Deterministik Adaylar
    # ─────────────────────────────────────────
    candidates = _generate_candidates(raw_path, mask, n=n_candidates)
    print(f"[Corridor] {len(candidates)} deterministik aday uretildi (+-{w} hucre)")

    valid_opts = []
    invalid_opts = []

    for name, cpath in candidates:
        ok, viol, geom = validate_candidate(cpath, elev, cell_size_y, cell_size_x, std)
        cost = evaluate_cost(cpath, layers, road_class, cell_size_y, cell_size_x, aadt)
        tag = "OK" if ok else f"X({viol})"
        r_str = f"R={geom.get('min_radius_m','inf')}m" if geom.get('min_radius_m') else "R=inf"
        g_str = f"g={geom.get('max_grade_pct',0):.1f}%"
        print(f"  [{tag}] {name}: {cost:.1f} M TL | {r_str}, {g_str}")
        entry = (cost, cpath, geom, name)
        (valid_opts if ok else invalid_opts).append(entry)

    # Deterministik en iyi
    if valid_opts:
        det_best = min(valid_opts, key=lambda x: x[0])
    elif invalid_opts:
        det_best = min(invalid_opts, key=lambda x: x[0])
    else:
        det_best = (float('inf'), raw_path, {}, "fallback")

    det_cost = det_best[0]
    total_det_candidates = len(candidates)

    # ─────────────────────────────────────────
    # AŞAMA 2: TRUE PRIMITIVE DNA EVOLUTION
    # ─────────────────────────────────────────
    # Nokta bulutu GA'sı yerine, fiziksel vektörler (Teğet + Kurp) evrimleştirilir.
    
    ga_result = None
    best = det_best
    mode = "valid" if valid_opts else "best-effort"
    total_valid = len(valid_opts)

    try:
        from engine.dna_optimizer import run_primitive_dna_evolution
        
        def dna_evaluator(path_cells):
            ok, _, _ = validate_candidate(path_cells, elev, cell_size_y, cell_size_x, std)
            if not ok:
                return float('inf'), False
            c = evaluate_cost(path_cells, layers, road_class, cell_size_y, cell_size_x, aadt)
            return c, True

        if progress_cb:
            progress_cb("🧬 DNA Optimizasyonu başlatılıyor (KGM Primitive Genom)...")
            
        # Deterministik motorun bulduğu en iyi rotayı (Skeleton) temel al
        dna_out = run_primitive_dna_evolution(
            base_path_grid=best[1], 
            road_class_std=std, 
            lcca_evaluator_fn=dna_evaluator,
            cell_y=cell_size_y, 
            cell_x=cell_size_x,
            elevation_grid=elev,
            pop_size=20, # Performans için şimdilik düşük
            n_gens=15,
            progress_cb=progress_cb
        )
        
        if dna_out and dna_out["best_cost"] < float('inf') and dna_out["best_cost"] < best[0]:
            print(f"[Corridor] DNA Engine daha iyi buldu: {dna_out['best_cost']:.1f} M TL vs {best[0]:.1f}")
            # DNA motorunun bulduğu path'in geometrisini çıkar
            _, _, geom = validate_candidate(dna_out["best_path"], elev, cell_size_y, cell_size_x, std)
            best = (dna_out["best_cost"], dna_out["best_path"], geom, "DNA_Optimized")
            mode = "dna-optimized"
            total_valid += 1
            ga_result = {
                "candidates_evaluated": 20 * 15,
                "generations_run": 15,
                "convergence_history": [],
                "population_diversity": 0
            }
            
    except Exception as e:
        print(f"[Corridor] DNA Engine failed: {e}")
        import traceback; traceback.print_exc()

    cost, path, geom, name = best
    print(f"[Corridor] Secilen ({mode}): {name}, {cost:.1f} M TL")

    result = {
        "best_path": path,
        "best_cost": round(cost, 2),
        "candidates_evaluated": total_det_candidates + (
            ga_result["candidates_evaluated"] if ga_result else 0),
        "valid_candidates": total_valid,
        "best_geometry": geom,
        "corridor_width_cells": w,
        "selected_name": name,
    }

    # GA detayları
    if ga_result:
        result["ga_generations"] = ga_result["generations_run"]
        result["ga_convergence"] = ga_result["convergence_history"]
        result["ga_diversity"] = ga_result["population_diversity"]
        result["ga_total_evaluated"] = ga_result["candidates_evaluated"]

    return result

