"""
GeoPath Engine — KGM Uyumlu Geometri DNA Motoru (True Primitive Evolution)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Bu modül, geleneksel "Grid / Nokta Bulutu" yaklaşımlarını terk ederek, 
güzergahı profesyonel otoyol standartlarındaki (Trimble Quantm muadili)
Vektörel Primitifler (Somek Noktaları ve Yarıçaplar) üzerinden evrimleştirir.

DNA (Kromozom) Yapısı:
[ (PI_1_lat, PI_1_lng, R_1), (PI_2_lat, PI_2_lng, R_2), ... ]
PI: Point of Intersection (Kesişim/Somek Noktası)
R: Dairesel Kurp Yarıçapı

Hard Constraints (KGM):
1. R >= R_min (Tasarım hızına göre minimum kurp yarıçapı)
2. T1 + T2 < L (İki kurpun teğetleri birbiriyle çakışamaz, iç içe giremez)
3. Min Tangent (İki kurp arasında minimum düzlük şartı)
"""

import math
import random
import numpy as np
from engine.horizontal_geometry import _haversine

# Metrik dönüşüm sabitleri (Yaklaşık)
_DEG_TO_M_LAT = 111320.0

def _normalize_angle(angle):
    while angle > math.pi: angle -= 2 * math.pi
    while angle <= -math.pi: angle += 2 * math.pi
    return angle

def decode_alignment_dna(start_grid, end_grid, pis_grid, radii, road_class_std, cell_y, cell_x):
    """
    DNA dizilimini (Grid Somek noktaları ve yarıçapları) fiziksel geometriye çevirir.
    Hard Constraint ihlali varsa anında reddeder.
    """
    def to_m(g): return (g[1] * cell_x, g[0] * cell_y) # (X_m, Y_m)
    def to_g(m): return (m[1] / cell_y, m[0] / cell_x) # (y, x)

    all_pis_grid = [start_grid] + pis_grid + [end_grid]
    all_pis_m = [to_m(p) for p in all_pis_grid]
    
    min_r = road_class_std.get("min_curve_radius_min", 120.0)
    
    geometry_coords_m = []
    
    # Geometri kontrolü
    for i in range(1, len(all_pis_m) - 1):
        p0 = all_pis_m[i-1]
        p1 = all_pis_m[i]
        p2 = all_pis_m[i+1]
        R = radii[i-1]
        
        # Hard Constraint 1: Minimum Yarıçap
        if R < min_r:
            return None, None, f"VIOLATION: Radius {R:.1f}m < Min {min_r}m"
            
        v_in = (p1[0] - p0[0], p1[1] - p0[1])
        v_out = (p2[0] - p1[0], p2[1] - p1[1])
        
        len_in = math.hypot(v_in[0], v_in[1])
        len_out = math.hypot(v_out[0], v_out[1])
        
        if len_in < 1.0 or len_out < 1.0:
            return None, None, "VIOLATION: Coincident PIs"
            
        a_in = math.atan2(v_in[1], v_in[0])
        a_out = math.atan2(v_out[1], v_out[0])
        delta = abs(_normalize_angle(a_out - a_in))
        
        if delta < 0.05: # Neredeyse düz
            continue
            
        T = R * math.tan(delta / 2.0)
        
        # Hard Constraint 2: Kurpların Çakışması (Overlap)
        if T > len_in * 0.45 or T > len_out * 0.45:
            return None, None, f"VIOLATION: Tangent overlap (T={T:.1f}m > L/2)"
            
    # Eğer tüm kurallar sağlandıysa rotayı üret
    current_m = all_pis_m[0]
    geometry_coords_m.append(current_m)
    
    for i in range(1, len(all_pis_m) - 1):
        p0 = all_pis_m[i-1]
        p1 = all_pis_m[i]
        p2 = all_pis_m[i+1]
        R = radii[i-1]
        
        v_in = (p1[0] - p0[0], p1[1] - p0[1])
        v_out = (p2[0] - p1[0], p2[1] - p1[1])
        len_in = math.hypot(v_in[0], v_in[1])
        len_out = math.hypot(v_out[0], v_out[1])
        
        a_in = math.atan2(v_in[1], v_in[0])
        a_out = math.atan2(v_out[1], v_out[0])
        delta = _normalize_angle(a_out - a_in)
        
        if abs(delta) < 0.05:
            continue
            
        # Trimble/KGM Standartlarında Tam Kesin Klotoid (Exact Euler Spiral)
        # scipy.special.fresnel kullanılarak gerçek diferansiyel geometri
        V = 90
        V_mps = V / 3.6
        C_ivme = 1.2
        Ls = (V_mps ** 3) / (C_ivme * R) if R > 0 else 0
        Ls = max(Ls, 30.0) # Minimum 30m Klotoid
        
        # Hard Constraint: Spiraller kurpun tamamını yutmasın (Delta kısıtı)
        if 2 * (Ls / (2 * R)) >= abs(delta):
            Ls = R * abs(delta) * 0.99 # Maksimum %99'u spiral olabilir
            
        A_fact = math.sqrt(R * Ls * math.pi)
        z_s = Ls / A_fact
        
        try:
            from scipy.special import fresnel
        except ImportError:
            # Fallback (Eğer sunucuda scipy yoksa, basit kurpa dön)
            T = R * abs(math.tan(delta / 2.0))
            ts = (p1[0] - (v_in[0]/len_in)*T, p1[1] - (v_in[1]/len_in)*T)
            st = (p1[0] + (v_out[0]/len_out)*T, p1[1] + (v_out[1]/len_out)*T)
            
            dist_to_pc = math.hypot(ts[0] - current_m[0], ts[1] - current_m[1])
            steps_tan = max(1, int(dist_to_pc / 5.0))
            for s in range(1, steps_tan + 1):
                mx = current_m[0] + (ts[0] - current_m[0]) * (s / steps_tan)
                my = current_m[1] + (ts[1] - current_m[1]) * (s / steps_tan)
                geometry_coords_m.append((mx, my))
                
            perp_dir = a_in + (math.pi/2 if delta > 0 else -math.pi/2)
            cx = ts[0] + R * math.cos(perp_dir)
            cy = ts[1] + R * math.sin(perp_dir)
            start_angle = math.atan2(ts[1] - cy, ts[0] - cx)
            arc_len = R * abs(delta)
            steps_arc = max(3, int(arc_len / 2.0))
            for s in range(1, steps_arc + 1):
                angle = start_angle + (delta * (s / steps_arc))
                mx = cx + R * math.cos(angle)
                my = cy + R * math.sin(angle)
                geometry_coords_m.append((mx, my))
            current_m = st
            continue
            
        S_s, C_s = fresnel(z_s)
        x_c = A_fact * C_s
        y_c = A_fact * S_s
        
        theta_s = Ls / (2 * R)
        p = y_c - R * (1 - math.cos(theta_s))
        k = x_c - R * math.sin(theta_s)
        
        T_s = (R + p) * abs(math.tan(delta / 2.0)) + k
        
        # Spiral Başlangıç (TS) ve Bitiş (ST) Noktaları
        ts = (p1[0] - (v_in[0]/len_in)*T_s, p1[1] - (v_in[1]/len_in)*T_s)
        st = (p1[0] + (v_out[0]/len_out)*T_s, p1[1] + (v_out[1]/len_out)*T_s)
        
        # 1. Düzlük (Teğet) TS noktasına kadar çizilir
        dist_to_ts = math.hypot(ts[0] - current_m[0], ts[1] - current_m[1])
        steps_tan = max(1, int(dist_to_ts / 5.0))
        for s in range(1, steps_tan + 1):
            mx = current_m[0] + (ts[0] - current_m[0]) * (s / steps_tan)
            my = current_m[1] + (ts[1] - current_m[1]) * (s / steps_tan)
            geometry_coords_m.append((mx, my))
            
        # 2. Giriş Klotoidi (TS -> SC) (Render çözünürlüğü: 2m)
        steps_spiral = max(3, int(Ls / 2.0))
        sign_dir = 1 if delta > 0 else -1
        
        for s in range(1, steps_spiral + 1):
            l = Ls * (s / steps_spiral)
            z_l = l / A_fact
            S_l, C_l = fresnel(z_l)
            x_loc = A_fact * C_l
            y_loc = sign_dir * (A_fact * S_l)
            
            mx = ts[0] + x_loc * math.cos(a_in) - y_loc * math.sin(a_in)
            my = ts[1] + x_loc * math.sin(a_in) + y_loc * math.cos(a_in)
            geometry_coords_m.append((mx, my))
            if s == steps_spiral: sc = (mx, my)
            
        # 3. Dairesel Kurp (SC -> CS)
        delta_c = abs(delta) - 2 * theta_s
        arc_len = R * delta_c
        steps_arc = max(3, int(arc_len / 2.0))
        
        # Merkezin koordinatını matematiksel olarak TS'den türetiyoruz (Kesinlik için)
        cx_loc = k
        cy_loc = sign_dir * (p + R)
        cx = ts[0] + cx_loc * math.cos(a_in) - cy_loc * math.sin(a_in)
        cy = ts[1] + cx_loc * math.sin(a_in) + cy_loc * math.cos(a_in)
        
        start_angle = math.atan2(sc[1] - cy, sc[0] - cx)
        for s in range(1, steps_arc + 1):
            angle = start_angle + sign_dir * (delta_c * (s / steps_arc))
            mx = cx + R * math.cos(angle)
            my = cy + R * math.sin(angle)
            geometry_coords_m.append((mx, my))
            
        # 4. Çıkış Klotoidi (CS -> ST)
        # ST'den geriye doğru CS'ye hesaplanır ve listeye eklenir
        a_out_rev = a_out + math.pi # ST noktasında PI'ye doğru bakan açı
        for s in range(steps_spiral - 1, -1, -1):
            l = Ls * (s / steps_spiral)
            z_l = l / A_fact if A_fact > 0 else 0
            S_l, C_l = fresnel(z_l)
            
            x_loc = A_fact * C_l
            # Çıkış spiralinde eğim yönü zıtlaşır (backward vector)
            y_loc = -sign_dir * (A_fact * S_l) 
            
            mx = st[0] + x_loc * math.cos(a_out_rev) - y_loc * math.sin(a_out_rev)
            my = st[1] + x_loc * math.sin(a_out_rev) + y_loc * math.cos(a_out_rev)
            geometry_coords_m.append((mx, my))
            
        current_m = st
        
    # Son teğet
    p_end = all_pis_m[-1]
    dist_to_end = math.hypot(p_end[0] - current_m[0], p_end[1] - current_m[1])
    steps_end = max(1, int(dist_to_end / 5.0))
    for s in range(1, steps_end + 1):
        mx = current_m[0] + (p_end[0] - current_m[0]) * (s / steps_end)
        my = current_m[1] + (p_end[1] - current_m[1]) * (s / steps_end)
        geometry_coords_m.append((mx, my))
        
    final_grid_coords = [to_g(m) for m in geometry_coords_m]
    
    # Rota boyunca hücrelerin tamsayı indislerini benzersiz (unique) sırayla çıkar
    # Path validation/LCCA sadece tamsayı grid hücreleri ister
    path_cells = []
    for g in final_grid_coords:
        y_idx, x_idx = int(round(g[0])), int(round(g[1]))
        if not path_cells or path_cells[-1] != (y_idx, x_idx):
            path_cells.append((y_idx, x_idx))
            
    # Dönüşte hem grid hücrelerini (maliyet hesabı için) hem de sonsuz hassasiyetli vektörel noktaları döndürüyoruz
    return path_cells, final_grid_coords, "OK"


# ═══════════════════════════════════════════════════════════
# TRUE 3D EVOLUTIONARY OPTIMIZER CORE
# ═══════════════════════════════════════════════════════════

def _evaluate_3d_dna(dna_h, dna_v, start_grid, end_grid, road_class_std, lcca_evaluator_fn, cell_y, cell_x, elevation_grid):
    """
    Hem Yatay (XY) hem Düşey (Z) DNA'yı Eşzamanlı olarak fiziksel formata çevirir
    ve Toplam 3 Boyutlu Maliyeti (LCCA + Sanat Yapıları + Hafriyat) hesaplar.
    """
    pis = [(g[0], g[1]) for g in dna_h]
    radii = [g[2] for g in dna_h]
    
    # 1. YATAY DECODE & CONSTRAINT KONTROLÜ
    path_cells, continuous_coords, status = decode_alignment_dna(start_grid, end_grid, pis, radii, road_class_std, cell_y, cell_x)
    
    if status != "OK" or path_cells is None or len(path_cells) < 5:
        return float('inf'), None, status
        
    # 2. LCCA (Temel Arazi Zorluk Maliyeti)
    try:
        base_cost, valid = lcca_evaluator_fn(path_cells)
        if not valid:
            return float('inf'), None, "LCCA_INVALID"
    except Exception as e:
        return float('inf'), None, f"LCCA_EVAL_ERROR: {e}"

    # 3. DÜŞEY 3D DEĞERLENDİRME (Mass Haul + Bridge/Tunnel)
    if elevation_grid is None:
        return base_cost, continuous_coords, "OK" # Fallback to 2.5D if no elevation

    try:
        from engine.vertical_optimizer import evaluate_earthwork_and_structures
        
        # Yol üzerindeki doğal zemin kotlarını (Natural Ground) topla
        natural_elevs = []
        for y, x in path_cells:
            # Grid sınırlarını aşmamaya dikkat et
            y_c = max(0, min(elevation_grid.shape[0]-1, y))
            x_c = max(0, min(elevation_grid.shape[1]-1, x))
            natural_elevs.append(float(elevation_grid[y_c, x_c]))
            
        # Düşey DNA'yı (VPI offsetleri) gerçek kotlara çevir
        design_elevs = list(natural_elevs) # Başlangıçta araziye yapışık
        path_len = len(path_cells)
        
        for v_gene in dna_v:
            ratio, z_offset = v_gene
            idx = int(ratio * (path_len - 1))
            if 0 <= idx < path_len:
                # VPI noktasında tasarımı doğal zeminden z_offset kadar ayır
                design_elevs[idx] = natural_elevs[idx] + z_offset
                
        # (Çok kaba bir smoothing ile VPI'ları birbirine bağla - Gerçekte düşey parabol çizer)
        # Optimizasyon hızını artırmak için Catmull-Rom yerine basit linear interpolation:
        vpi_indices = [int(v[0] * (path_len-1)) for v in dna_v]
        vpi_indices = [0] + sorted(vpi_indices) + [path_len-1]
        
        for i in range(len(vpi_indices)-1):
            idx1 = vpi_indices[i]
            idx2 = vpi_indices[i+1]
            if idx2 > idx1:
                e1 = design_elevs[idx1]
                e2 = design_elevs[idx2]
                for j in range(idx1+1, idx2):
                    design_elevs[j] = e1 + (e2 - e1) * ((j - idx1) / (idx2 - idx1))
                    
        # Sanat Yapıları ve Toprak İşleri Gerçek 3D Maliyeti
        cell_m = math.sqrt(cell_y * cell_x)
        earthwork_cost = evaluate_earthwork_and_structures(design_elevs, natural_elevs, cell_m)
        
        total_3d_cost = base_cost + earthwork_cost
        return total_3d_cost, continuous_coords, "OK"
        
    except Exception as e:
        return float('inf'), None, f"VERTICAL_EVAL_ERROR: {e}"


def run_primitive_dna_evolution(base_path_grid, road_class_std, lcca_evaluator_fn, cell_y, cell_x, elevation_grid=None, pop_size=30, n_gens=20, progress_cb=None):
    """
    KGM Standartlarında TAM 3 BOYUTLU (Yatay+Düşey) Vektörel DNA Optimizasyonu.
    """
    if len(base_path_grid) < 10:
        return None
        
    start_grid = base_path_grid[0]
    end_grid = base_path_grid[-1]
    
    n_pis = min(8, max(3, len(base_path_grid) // 30))
    indices = np.linspace(5, len(base_path_grid)-6, n_pis, dtype=int)
    base_pis = [base_path_grid[i] for i in indices]
    
    n_vpis = max(3, n_pis)
    
    min_r = road_class_std.get("min_curve_radius_min", 150.0)
    
    # ── 1. Popülasyon Başlatma (Warm Start) ──
    population = []
    for _ in range(pop_size):
        # Yatay Genom (PI_Y, PI_X, Radius)
        dna_h = []
        for pi in base_pis:
            y_noise = random.gauss(0, 100.0 / cell_y)
            x_noise = random.gauss(0, 100.0 / cell_x)
            r = random.uniform(min_r * 1.5, min_r * 4.0)
            dna_h.append((pi[0] + y_noise, pi[1] + x_noise, r))
            
        # Düşey Genom (Station_Ratio, Z_Offset_from_Natural_Ground)
        dna_v = []
        for _ in range(n_vpis):
            ratio = random.uniform(0.1, 0.9)
            z_offset = random.gauss(0, 10.0) # Araziye göre -10m ile +10m arası dalgalanma
            dna_v.append((ratio, z_offset))
            
        population.append({"h": dna_h, "v": dna_v})
        
    best_cost = float('inf')
    best_coords = None
    best_dna = None
    
    # ── 2. Evrim Döngüsü ──
    for gen in range(n_gens):
        fitnesses = []
        gen_coords = []
        valid_count = 0
        
        for dna in population:
            cost, coords, status = _evaluate_3d_dna(
                dna["h"], dna["v"], start_grid, end_grid, road_class_std, 
                lcca_evaluator_fn, cell_y, cell_x, elevation_grid
            )
            fitnesses.append(cost)
            gen_coords.append(coords)
            if status == "OK":
                valid_count += 1
                
            if cost < best_cost:
                best_cost = cost
                best_coords = coords
                best_dna = dna
                
        if progress_cb:
            progress_cb(f"🧬 3D-DNA Gen {gen+1}/{n_gens} | Geçerli: {valid_count}/{pop_size} | 3D Maliyet: {best_cost if best_cost<float('inf') else 0:.1f} M TL")
            
        new_pop = []
        if best_dna is not None:
            new_pop.append(best_dna)
            
        while len(new_pop) < pop_size:
            p1_idx = min(random.sample(range(pop_size), 3), key=lambda i: fitnesses[i])
            p2_idx = min(random.sample(range(pop_size), 3), key=lambda i: fitnesses[i])
            
            p1 = population[p1_idx]
            p2 = population[p2_idx]
            
            child_h = []
            child_v = []
            
            # Crossover Yatay
            for i in range(n_pis):
                child_h.append(p1["h"][i] if random.random() < 0.5 else p2["h"][i])
            # Crossover Düşey
            for i in range(n_vpis):
                child_v.append(p1["v"][i] if random.random() < 0.5 else p2["v"][i])
                    
            # Mutasyon Yatay
            for i in range(n_pis):
                if random.random() < 0.3:
                    y_n = child_h[i][0] + random.gauss(0, 50.0 / cell_y)
                    x_n = child_h[i][1] + random.gauss(0, 50.0 / cell_x)
                    r = max(min_r, child_h[i][2] + random.gauss(0, 100.0))
                    child_h[i] = (y_n, x_n, r)
            
            # Mutasyon Düşey
            for i in range(n_vpis):
                if random.random() < 0.3:
                    ratio = max(0.01, min(0.99, child_v[i][0] + random.gauss(0, 0.1)))
                    z_offset = child_v[i][1] + random.gauss(0, 5.0)
                    child_v[i] = (ratio, z_offset)
                    
            new_pop.append({"h": child_h, "v": child_v})
            
        population = new_pop
        
    return {
        "best_cost": best_cost,
        "best_path": best_coords,
        "best_dna": best_dna
    }
