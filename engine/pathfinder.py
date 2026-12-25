"""
GeoPath Engine — Durum-Genişletilmiş LCCA Tabanlı A* Yönlendirici (v2)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
v2 Değişiklikleri:
  ✓ State genişletmesi: (y, x, dir_bucket) — yön-bağımlı maliyet doğruluğu
  ✓ Gelişmiş kavşak maliyet modeli (açı-duyarlı, geçiş sınıflandırması)
  ✓ Arazi-bilinçli heuristik (yükseklik alt-sınır tahmini)

Karar Mantığı:
  Her hücrenin maliyeti = AASHTO LCCA NBD (Net Bugünkü Değer)
  Yapay ceza/ödül parametresi YOKTUR.
  Tüm maliyet farkları standart birim fiyatlardan ve VOC modelinden gelir.

Referanslar:
  KGM 2026 Birim Fiyat Cetveli (Poz No. 04.xxx – 21.xxx)
  AASHTO Red Book — User Benefit Analysis, Table 7-4 (Speed Change Cycle)
  AASHTO Green Book Ch3 — Design Speed & Operating Speed
  KGM Strateji Geliştirme Dairesi — Yatırım Değerlendirme Kılavuzu
"""
import heapq
import numpy as np
import math
from engine.lcca import AASHTO_USER_COSTS, calculate_cell_lcca
from engine.kgm_standards import ROAD_CLASSES


# ═══════════════════════════════════════════════════════════
# YÖN BUCKET SİSTEMİ — 16 Yönlü State Genişletmesi (v3)
# ═══════════════════════════════════════════════════════════
# 16 hareket yönü: 8 King (komşu hücre) + 8 Knight (at hareketi)
# Açı çözünürlüğü: 360°/16 = 22.5° (önceki: 45°)
#
# Knight hareketleri grid-bağımlılığı kırar:
#   King:   0°, 45°, 90°, 135°, 180°, 225°, 270°, 315°
#   Knight: 26.6°, 63.4°, 116.6°, 153.4°, 206.6°, 243.4°, 296.6°, 333.4°
#   → Birleşim: ~22.5° artışlarla 16 yön
# ═══════════════════════════════════════════════════════════

# Sıralama: açıya göre (0° = Kuzey, saat yönünde)
#                 N      NNE      NE       ENE      E       ESE      SE      SSE
#                 S      SSW      SW       WSW      W       WNW      NW      NNW
_DIRECTIONS = [(-1, 0), (-2, 1), (-1, 1), (-1, 2),
               (0, 1),  (1, 2),  (1, 1),  (2, 1),
               (1, 0),  (2, -1), (1, -1), (1, -2),
               (0, -1), (-1, -2),(-1, -1),(-2, -1)]

# Her yönün grid mesafesi (hücre biriminde)
_DIR_DIST = [1.0, 2.236, 1.414, 2.236,  # N, NNE, NE, ENE
             1.0, 2.236, 1.414, 2.236,  # E, ESE, SE, SSE
             1.0, 2.236, 1.414, 2.236,  # S, SSW, SW, WSW
             1.0, 2.236, 1.414, 2.236]  # W, WNW, NW, NNW

_DIR_IDX = {d: i for i, d in enumerate(_DIRECTIONS)}
_N_DIRS = 16
_NO_DIR = _N_DIRS  # Başlangıç düğümü — önceki yön yok


def _turn_steps(bucket_from, bucket_to):
    """
    İki yön bucket'ı arasındaki minimum dönüş adımı (16 yön).
    0 = düz devam, 1 = 22.5°, 2 = 45°, ..., 8 = U-dönüşü (180°)
    """
    if bucket_from == _NO_DIR:
        return 0
    diff = abs(bucket_to - bucket_from)
    return min(diff, _N_DIRS - diff)


# ═══════════════════════════════════════════════════════════
# AASHTO RED BOOK — HIZ DEĞİŞİM DÖNGÜSÜ MALİYETİ
# ═══════════════════════════════════════════════════════════
AASHTO_SPEED_CHANGE_COST_PER_VEH = {
    10: 0.12, 20: 0.28, 30: 0.52,
    40: 0.85, 50: 1.30, 60: 1.90,
}


def _speed_change_voc(speed_reduction_kmh, aadt, pv_factor_20y):
    """AASHTO Red Book hız değişim döngüsü NBD maliyeti (M₺)."""
    if speed_reduction_kmh <= 0:
        return 0.0
    speeds = sorted(AASHTO_SPEED_CHANGE_COST_PER_VEH.keys())
    cost_per_veh = 0.0
    if speed_reduction_kmh <= speeds[0]:
        cost_per_veh = AASHTO_SPEED_CHANGE_COST_PER_VEH[speeds[0]] * (speed_reduction_kmh / speeds[0])
    elif speed_reduction_kmh >= speeds[-1]:
        cost_per_veh = AASHTO_SPEED_CHANGE_COST_PER_VEH[speeds[-1]]
    else:
        for i in range(len(speeds) - 1):
            if speeds[i] <= speed_reduction_kmh <= speeds[i + 1]:
                t = (speed_reduction_kmh - speeds[i]) / (speeds[i + 1] - speeds[i])
                cost_per_veh = (AASHTO_SPEED_CHANGE_COST_PER_VEH[speeds[i]] * (1 - t) +
                                AASHTO_SPEED_CHANGE_COST_PER_VEH[speeds[i + 1]] * t)
                break
    annual_cost_m = (cost_per_veh * aadt * 365) / 1e6
    return annual_cost_m * pv_factor_20y


# ═══════════════════════════════════════════════════════════
# GELİŞMİŞ KAVŞAK MALİYET MODELİ (v2)
# ═══════════════════════════════════════════════════════════
# Eski model: binary road/off-road → sabit maliyet
# Yeni model: geçiş tipi + açı faktörü + yol sınıfı
KGM_JUNCTION_COSTS = {
    "exit": {  # Mevcut yoldan ayrılma (çıkış rampası / yavaşlama şeridi)
        "otoyol": 45.0, "devlet_yolu_1": 18.0,
        "devlet_yolu_2": 6.0, "il_yolu": 2.5,
    },
    "merge": {  # Mevcut yola bağlanma (giriş rampası / hızlanma şeridi)
        "otoyol": 55.0, "devlet_yolu_1": 22.0,
        "devlet_yolu_2": 8.0, "il_yolu": 3.0,
    },
}

# Eski API uyumluluğu için sabit tablo (main.py'den referans edilebilir)
KGM_JUNCTION_CAPEX = {
    "otoyol": 85.0, "devlet_yolu_1": 35.0,
    "devlet_yolu_2": 12.0, "il_yolu": 5.0,
}


def _junction_cost(transition_type, road_class, turn_steps_count):
    """
    Açı-duyarlı kavşak maliyet modeli.
    transition_type: "exit" veya "merge"
    turn_steps_count: 0-4 arası dönüş adımı
    """
    base = KGM_JUNCTION_COSTS[transition_type].get(road_class, 8.0)

    # Açı faktörü: paralel birleşme ucuz, dik açı pahalı
    if turn_steps_count <= 1:    # 0-45° — paralel merge/exit
        angle_factor = 0.7
    elif turn_steps_count == 2:  # 90° — dik açı
        angle_factor = 1.0
    elif turn_steps_count == 3:  # 135° — ters yön yakını
        angle_factor = 1.4
    else:                        # 180° — U-dönüşü
        angle_factor = 1.8

    return base * angle_factor


def _heuristic(a, b):
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2)


def build_cost_grid(layers, weights, elevation=None):
    """
    Çevresel katmanlardan zemin hassasiyet ızgarası (0.05–1.0) üretir.
    Bu ızgara doğrudan maliyet değildir; LCCA hesabına risk_score olarak girer.
    """
    total_w = sum(v for k, v in weights.items() if k in layers and k != "elevation") or 1
    grid = None
    for key, w in weights.items():
        if key not in layers or key == "elevation" or w <= 0:
            continue
        layer = layers[key]
        contribution = layer * (w / total_w)
        grid = contribution if grid is None else grid + contribution

    if grid is None:
        shape = list(layers.values())[0].shape
        grid = np.ones(shape) * 0.5

    return np.clip(grid, 0.05, 1.0)


# ═══════════════════════════════════════════════════════════
# DURUM-GENİŞLETİLMİŞ A* YÖNLENDİRİCİ (v2)
# ═══════════════════════════════════════════════════════════
# State: (y, x, dir_bucket)
#   dir_bucket 0-7: 8 pusula yönü
#   dir_bucket 8  : başlangıç (yön yok)
#
# Bu sayede aynı hücreye farklı yönlerden gelen yollar
# birbirinden bağımsız değerlendirilir — path-dependent
# maliyet (viraj, kavşak) doğru hesaplanır.
# ═══════════════════════════════════════════════════════════

from numba import njit
import numpy as np
import heapq
import math

@njit(nogil=True)
def _find_path_numba(
    cost_grid, elev_grid, slope_grid, hydro_grid, restricted_grid, settlement_grid, road_mask,
    start_y, start_x, end_y, end_x,
    is_greenfield, cell_size_y, cell_size_x,
    grade_limit, base_voc, voc_annual_factor, annual_maint_factor,
    design_speed, min_npv_per_cell, target_elev, endpoint_threshold_sq,
    dir_horiz_dist,
    speed_change_voc_arr, junction_cost_exit, junction_cost_merge,
    dir_dy, dir_dx
):
    rows = cost_grid.shape[0]
    cols = cost_grid.shape[1]
    
    open_set = [(0.0, 0, start_y, start_x, 16)]
    
    # Use np.inf safely since fastmath=True is disabled
    g_score = np.full((rows, cols, 17), np.inf, dtype=np.float64)
    g_score[start_y, start_x, 16] = 0.0
    
    came_from_y = np.full((rows, cols, 17), -1, dtype=np.int32)
    came_from_x = np.full((rows, cols, 17), -1, dtype=np.int32)
    came_from_dir = np.full((rows, cols, 17), -1, dtype=np.int32)
    
    closed = np.zeros((rows, cols, 17), dtype=np.bool_)
    
    counter = 0
    min_cell_length = cell_size_y if cell_size_y < cell_size_x else cell_size_x

    while len(open_set) > 0:
        curr = heapq.heappop(open_set)
        f_current = curr[0]
        cy = curr[2]
        cx = curr[3]
        cur_dir = curr[4]
        
        if cy == end_y and cx == end_x:
            break
            
        if closed[cy, cx, cur_dir]:
            continue
        closed[cy, cx, cur_dir] = True
        
        current_on_road = False
        if road_mask is not None:
            current_on_road = road_mask[cy, cx]
            
        for dir_i in range(16):
            dy = dir_dy[dir_i]
            dx = dir_dx[dir_i]
            ny = cy + dy
            nx = cx + dx
            
            if ny < 0 or ny >= rows or nx < 0 or nx >= cols:
                continue
                
            if restricted_grid is not None and restricted_grid[ny, nx] > 0.4:
                continue
                
            settlement_penalty = 0.0
            if settlement_grid is not None and settlement_grid[ny, nx] > 0.05:
                settlement_penalty = 500.0
                
            turn = 0
            if cur_dir != 16:
                diff = abs(dir_i - cur_dir)
                turn = diff if diff < 16 - diff else 16 - diff
            
            # GLOBAL DÖNÜŞ CEZASI (Otoyolun düz olmasını zorlar)
            global_turn_penalty = 0.0
            if turn > 0:
                global_turn_penalty = 1000.0 * turn
                
            risk_score = cost_grid[ny, nx] + settlement_penalty
            
            is_knight = (abs(dy) + abs(dx)) >= 3
            if is_knight:
                mid_y = cy + (1 if dy > 0 else -1) if abs(dy) == 2 else cy + dy // 2
                mid_x = cx + (1 if dx > 0 else -1) if abs(dx) == 2 else cx + dx // 2
                if mid_y >= 0 and mid_y < rows and mid_x >= 0 and mid_x < cols:
                    if restricted_grid is not None and restricted_grid[mid_y, mid_x] > 0.4:
                        continue
                    if settlement_grid is not None and settlement_grid[mid_y, mid_x] > 0.05:
                        risk_score += 500.0
                    risk_score = (risk_score + cost_grid[mid_y, mid_x]) / 2.0
                    
            is_on_road = False
            if not is_greenfield and road_mask is not None:
                is_on_road = road_mask[ny, nx]
                
            horiz_dist = dir_horiz_dist[dir_i]
            
            grade = 0.0
            if elev_grid is not None:
                elev_diff = abs(elev_grid[ny, nx] - elev_grid[cy, cx])
                if horiz_dist > 0:
                    grade = elev_diff / horiz_dist
                    
            if grade > grade_limit:
                continue  # KESİN YASAK: Eğim %8'i (veya sınıf limitini) geçerse o hücreye gitme
                
            context_factor = 1.0
            if slope_grid is not None:
                dir_len = (dy*dy + dx*dx)**0.5
                udy = dy / dir_len
                udx = dx / dir_len
                ctx_sum = 0.0
                ctx_count = 0
                for step in range(1, 4):
                    # Use Python's built-in round behavior via fast implementation
                    fy = int(round(ny + udy * step))
                    fx = int(round(nx + udx * step))
                    if 0 <= fy < rows and 0 <= fx < cols:
                        ctx_sum += slope_grid[fy, fx]
                        ctx_count += 1
                    else:
                        break
                if ctx_count > 0:
                    avg_slope = ctx_sum / ctx_count
                    if avg_slope > 0.05:
                        # DAĞLARI KESİNLİKLE ENGELLE: Eğim arttıkça maliyeti katla
                        context_factor = 1.0 + (avg_slope * 150.0)
                        
            cell_km = horiz_dist / 1000.0
            engineered_grade = grade if grade < grade_limit else grade_limit
            voc_per_km = base_voc
            if engineered_grade > 0.01:
                # %1'in üzerindeki her eğim için VOC (yakıt vs) maliyeti artar
                voc_per_km *= (1.0 + (engineered_grade - 0.01) * 20.0)
            opex_npv = voc_per_km * voc_annual_factor * cell_km
            
            hydro_score = hydro_grid[ny, nx] if hydro_grid is not None else 0.0
            restricted_score = restricted_grid[ny, nx] if restricted_grid is not None else 0.0
            settlement_score = settlement_grid[ny, nx] if settlement_grid is not None else 0.0
            
            settlement_capex = 0.0
            if settlement_score > 0.05:
                # Kamulaştırma bedeli: Yerleşim yerinden geçmek köprü yapmaktan bile zordur.
                settlement_capex = settlement_score * 20000.0 * cell_km
                
            capex_npv = 0.0
            
            # --- SU/NEHİR CEZASI (MEVCUT YOL OLSA BİLE UYGULANIR) ---
            hydro_capex = 0.0
            cur_hydro_score = hydro_grid[cy, cx] if hydro_grid is not None else 0.0
            
            if hydro_score > 0.0:
                # Karadan suya ilk giriş (Köprü maliyeti)
                if cur_hydro_score <= 0.1 and hydro_score > 0.1:
                    # Mevcut bir köprü varsa genişletmek (75k), sıfırdan yapmak (250k) - Gerçekçi viyadük/köprü maliyetleri
                    hydro_capex += 75000.0 if (is_on_road and not is_greenfield) else 250000.0
                    
                if hydro_score > 0.3:
                    # Suyun tam içinden/boyunca gitmek (Sürekli köprü ayakları / devasa istinat duvarı / viyadük gerektirir)
                    hydro_capex += 350000.0 * cell_km
                    if turn > 0:
                        hydro_capex += 5000.0 * turn # Su içinde (viyadükte) kavis yapmak çok maliyetlidir
                else:
                    # Nehir kenarı tampon (taşkın) cezası (Taşkın koruma yapıları, yüksek dolgular)
                    hydro_capex += 60000.0 * cell_km
                    
            # --- MEVCUT YOL VS YENİ YOL ---
            if is_on_road and not is_greenfield:
                capex_npv = 5.8 * cell_km
                capex_npv += annual_maint_factor * cell_km
                capex_npv += settlement_capex
                capex_npv += risk_score * 150.0 * cell_km
                capex_npv += hydro_capex  # ZIG-ZAG'I ENGELLEMEK İÇİN SU CEZASI ARTIK BURADA DA VAR!
            else:
                capex_npv = 120.0 * cell_km
                grade_capex = 0.0
                if grade > grade_limit:
                    grade_capex = (180.0 - 40.7) * cell_km
                elif grade > 0.01:
                    grade_capex = (grade - 0.01) * 100 * 60.0 * cell_km
                    
                capex_npv += grade_capex + hydro_capex
                capex_npv += risk_score * 150.0 * cell_km
                capex_npv += settlement_capex
                
                if restricted_score > 0.5:
                    capex_npv += 50000.0 * cell_km
                    
                capex_npv += annual_maint_factor * cell_km
                
            move_cost = (capex_npv + opex_npv) * context_factor
            
            dist_to_start_sq = (ny - start_y) ** 2 + (nx - start_x) ** 2
            dist_to_end_sq = (ny - end_y) ** 2 + (nx - end_x) ** 2
            is_near_endpoint = (dist_to_start_sq < endpoint_threshold_sq) or (dist_to_end_sq < endpoint_threshold_sq)
            
            if current_on_road and not is_on_road:
                if not is_near_endpoint:
                    move_cost += junction_cost_exit[turn]
            elif not current_on_road and is_on_road:
                if not is_near_endpoint:
                    move_cost += junction_cost_merge[turn]
                    
            if not is_on_road and turn > 0:
                move_cost += speed_change_voc_arr[turn]
                
            tentative_g = g_score[cy, cx, cur_dir] + move_cost
            
            if tentative_g < g_score[ny, nx, dir_i]:
                g_score[ny, nx, dir_i] = tentative_g
                came_from_y[ny, nx, dir_i] = cy
                came_from_x[ny, nx, dir_i] = cx
                came_from_dir[ny, nx, dir_i] = cur_dir
                
                geom_dist = ((ny - end_y) ** 2 + (nx - end_x) ** 2) ** 0.5
                h_base = geom_dist * min_npv_per_cell
                
                h_elev = 0.0
                if target_elev != -9999.0 and elev_grid is not None and geom_dist > 0:
                    elev_remaining = abs(elev_grid[ny, nx] - target_elev)
                    max_elev_per_cell = grade_limit * min_cell_length
                    if max_elev_per_cell > 0:
                        min_cells_for_elev = elev_remaining / max_elev_per_cell
                        h_surface = min_cells_for_elev * min_npv_per_cell
                        straight_dist_km = (geom_dist * min_cell_length) / 1000.0
                        h_tunnel = straight_dist_km * 180.0
                        h_elev = h_surface if h_surface < h_tunnel else h_tunnel
                        
                h_score = h_base if h_base > h_elev else h_elev
                counter += 1
                heapq.heappush(open_set, (tentative_g + h_score, counter, ny, nx, dir_i))

    path_y = [start_y]
    path_x = [start_x]
    path_y.pop()
    path_x.pop()
    
    best_end_dir = -1
    min_end_g = np.inf
    for i in range(17):
        if g_score[end_y, end_x, i] < min_end_g:
            min_end_g = g_score[end_y, end_x, i]
            best_end_dir = i
            
    if best_end_dir != -1:
        path_y.append(end_y)
        path_x.append(end_x)
        cy_curr = end_y
        cx_curr = end_x
        cdir_curr = best_end_dir
        
        while True:
            py = came_from_y[cy_curr, cx_curr, cdir_curr]
            px = came_from_x[cy_curr, cx_curr, cdir_curr]
            pdir = came_from_dir[cy_curr, cx_curr, cdir_curr]
            if py == -1:
                break
            path_y.append(py)
            path_x.append(px)
            cy_curr = py
            cx_curr = px
            cdir_curr = pdir
            
    return path_y, path_x

def find_path(cost_grid, start, end, elevation=None, road_network=None,
              road_class="devlet_yolu_2", strategy_mode="brownfield",
              slope_grid=None, hydro_grid=None, restricted_grid=None,
              settlement_grid=None,
              cell_size_y=100.0, cell_size_x=100.0, aadt=5000,
              progress_callback=None, is_coarse=False):
    """
    LCCA Tabanlı Durum-Genişletilmiş A* Yönlendirici (NUMBA JIT OPTIMIZED).
    """
    if progress_callback:
        progress_callback(f"🏎️ {strategy_mode.upper()} senaryosu Makine Kodunda (Numba JIT) çalıştırılıyor...", 55)

    _cost_f = cost_grid.astype(np.float64)
    _elev_f = elevation.astype(np.float64) if elevation is not None else None
    _slope_f = slope_grid.astype(np.float64) if slope_grid is not None else None
    _hydro_f = hydro_grid.astype(np.float64) if hydro_grid is not None else None
    _restricted_f = restricted_grid.astype(np.float64) if restricted_grid is not None else None
    _settlement_f = settlement_grid.astype(np.float64) if settlement_grid is not None else None

    _road_mask = None
    if road_network is not None:
        from scipy.ndimage import maximum_filter
        _road_expanded = maximum_filter(road_network.astype(np.float64), size=5)
        _road_mask = _road_expanded > 0.15

    std = ROAD_CLASSES.get(road_class, ROAD_CLASSES["devlet_yolu_2"])
    design_speed = std["design_speed_range"][1]
    # Kullanıcı isteği: HİÇBİR KOŞULDA %8'İ GEÇMEYECEK (İnce aramada)
    grade_limit = min(std["max_grade_mountain"] / 100.0, 0.08)
    if is_coarse:
        # Kaba aramada (1/4 çözünürlük) yükseklik verisi kaba olduğu için sahte yüksek eğimler oluşabilir.
        # Koridor bulmayı engellememesi için kaba aramada limiti çok yüksek (örn: %25) tutuyoruz.
        # Asıl %8 kısıtı 2. aşamada (İnce Aramada) uygulanacaktır.
        grade_limit = 0.25

    _pv_factor = 9.818
    _annual_maint_factor = (0.42 + 0.13) * _pv_factor

    if road_class == "otoyol":
        _base_voc = sum(AASHTO_USER_COSTS["motorway"].values())
    elif "il" in road_class:
        _base_voc = sum(AASHTO_USER_COSTS["secondary"].values())
    else:
        _base_voc = sum(AASHTO_USER_COSTS["primary"].values())

    _voc_annual_factor = (aadt * 365) / 1e6 * _pv_factor

    min_cell_length = min(cell_size_y, cell_size_x)
    _min_voc = sum(AASHTO_USER_COSTS["motorway"].values())
    _min_maint = 0.42 + 0.13
    min_npv_per_cell = ((_min_voc * aadt * 365 / 1e6) + _min_maint) * _pv_factor * (min_cell_length / 1000.0)

    target_elev = _elev_f[end[0], end[1]] if _elev_f is not None else -9999.0
    _is_greenfield = (strategy_mode == "greenfield")

    avg_cell = (cell_size_y + cell_size_x) / 2.0
    _dir_horiz_dist = np.array([_DIR_DIST[i] * avg_cell for i in range(16)], dtype=np.float64)
    _dir_dy = np.array([d[0] for d in _DIRECTIONS], dtype=np.int32)
    _dir_dx = np.array([d[1] for d in _DIRECTIONS], dtype=np.int32)

    speed_change_voc_arr = np.zeros(17, dtype=np.float64)
    junction_cost_exit = np.zeros(17, dtype=np.float64)
    junction_cost_merge = np.zeros(17, dtype=np.float64)
    for turn in range(17):
        angle_ratio = turn / 8.0
        speed_reduction = angle_ratio * design_speed * 0.35
        speed_change_voc_arr[turn] = _speed_change_voc(speed_reduction, aadt, _pv_factor)
        junction_cost_exit[turn] = _junction_cost("exit", road_class, turn)
        junction_cost_merge[turn] = _junction_cost("merge", road_class, turn)

    print(f"[A* Pathfinder] [{strategy_mode.upper()}] JIT Derlemesi/Çalıştırılması başlıyor...")
    
    path_y, path_x = _find_path_numba(
        _cost_f, _elev_f, _slope_f, _hydro_f, _restricted_f, _settlement_f, _road_mask,
        start[0], start[1], end[0], end[1],
        _is_greenfield, cell_size_y, cell_size_x,
        grade_limit, _base_voc, _voc_annual_factor, _annual_maint_factor,
        design_speed, min_npv_per_cell, target_elev, 225,
        _dir_horiz_dist,
        speed_change_voc_arr, junction_cost_exit, junction_cost_merge,
        _dir_dy, _dir_dx
    )

    if not path_y:
        return None

    path = list(zip(path_y, path_x))
    print(f"[A* Pathfinder] [{strategy_mode.upper()}] Numba araması bitti. Düğüm sayısı: {len(path)}")
    
    if progress_callback:
        progress_callback(f"✨ {strategy_mode.upper()} işlemi tamamlandı!", 85)
        
    return path[::-1]


# ═══════════════════════════════════════════════════════════
# THETA* STYLE — 360° GÖRÜŞ HATTI YUMUŞATMASI
# ═══════════════════════════════════════════════════════════
# A* rotayı 16 ayrık yönle bulur. Bu post-processing katmanı
# gereksiz ara noktaları siler ve herhangi bir açıda (0°-360°)
# doğrudan bağlantı yaparak "grid-bağımlılığını" tamamen kırar.
#
# Teknik: Bresenham Line-of-Sight + Maliyet Eşiği Kontrolü
#   İki nokta arasındaki tüm hücreleri tarar.
#   Eğer hepsi geçilebilir (maliyet eşiğini aşmıyor ve
#   yükseklik farkı tolere edilebilir) ise ara noktalar silinir.
# ═══════════════════════════════════════════════════════════

@njit(fastmath=True, nogil=True)
def _line_of_sight_numba(cost_grid, y0, x0, y1, x1, elevation, max_cost, max_grade, cell_size_m):
    rows = cost_grid.shape[0]
    cols = cost_grid.shape[1]
    
    dy = abs(y1 - y0)
    dx = abs(x1 - x0)
    sy = 1 if y0 < y1 else -1
    sx = 1 if x0 < x1 else -1
    err = dx - dy
    
    cy, cx = y0, x0
    
    while True:
        if cy < 0 or cy >= rows or cx < 0 or cx >= cols:
            return False
        
        if cost_grid[cy, cx] > max_cost:
            return False
        
        if cy == y1 and cx == x1:
            break
        
        e2 = 2 * err
        if e2 > -dy:
            err -= dy
            cx += sx
        if e2 < dx:
            err += dx
            cy += sy
            
    if elevation.shape[0] > 0:
        total_dy = abs(y1 - y0)
        total_dx = abs(x1 - x0)
        grid_dist = math.sqrt(total_dy * total_dy + total_dx * total_dx)
        if grid_dist > 0:
            elev_diff = abs(elevation[y1, x1] - elevation[y0, x0])
            grade = elev_diff / (grid_dist * cell_size_m)
            if grade > max_grade:
                return False
                
    return True


@njit(fastmath=True, nogil=True)
def _smooth_path_numba(path_arr, cost_grid, elevation, road_network, max_cost, max_grade, max_skip, cell_size_m):
    rows = cost_grid.shape[0]
    cols = cost_grid.shape[1]
    
    path_len = path_arr.shape[0]
    
    smoothed_y = [path_arr[0, 0]]
    smoothed_x = [path_arr[0, 1]]
    
    # Numba typed list initialization trick
    smoothed_y.pop()
    smoothed_x.pop()
    
    smoothed_y.append(path_arr[0, 0])
    smoothed_x.append(path_arr[0, 1])
    
    anchor = 0
    while anchor < path_len - 1:
        farthest = anchor + 1
        
        probe_limit = anchor + max_skip
        if probe_limit > path_len:
            probe_limit = path_len
            
        for probe in range(anchor + 2, probe_limit):
            y0 = path_arr[anchor, 0]
            x0 = path_arr[anchor, 1]
            y1 = path_arr[probe, 0]
            x1 = path_arr[probe, 1]
            
            if _line_of_sight_numba(cost_grid, y0, x0, y1, x1, elevation, max_cost, max_grade, cell_size_m):
                skip_safe = True
                if road_network.shape[0] > 0:
                    road_rows = road_network.shape[0]
                    road_cols = road_network.shape[1]
                    for skipped_idx in range(farthest, probe):
                        sy = path_arr[skipped_idx, 0]
                        sx = path_arr[skipped_idx, 1]
                        
                        y_min = sy - 1 if sy - 1 > 0 else 0
                        y_max = sy + 2 if sy + 2 < road_rows else road_rows
                        x_min = sx - 1 if sx - 1 > 0 else 0
                        x_max = sx + 2 if sx + 2 < road_cols else road_cols
                        
                        max_road = 0.0
                        for ry in range(y_min, y_max):
                            for rx in range(x_min, x_max):
                                if road_network[ry, rx] > max_road:
                                    max_road = road_network[ry, rx]
                                    
                        if max_road > 0.3:
                            skip_safe = False
                            break
                            
                if skip_safe:
                    farthest = probe
                    
        smoothed_y.append(path_arr[farthest, 0])
        smoothed_x.append(path_arr[farthest, 1])
        anchor = farthest
        
    if smoothed_y[-1] != path_arr[-1, 0] or smoothed_x[-1] != path_arr[-1, 1]:
        smoothed_y.append(path_arr[-1, 0])
        smoothed_x.append(path_arr[-1, 1])
        
    return smoothed_y, smoothed_x


def smooth_path_any_angle(path, cost_grid, elevation=None, road_network=None,
                          max_cost=0.85, max_grade=0.08, max_skip=60, cell_size_m=30.0):
    if not path or len(path) <= 2:
        return path
        
    path_arr = np.array(path, dtype=np.int32)
    
    elev_arr = elevation if elevation is not None else np.empty((0, 0), dtype=np.float64)
    road_arr = road_network if road_network is not None else np.empty((0, 0), dtype=np.float64)
    
    smoothed_y, smoothed_x = _smooth_path_numba(
        path_arr, cost_grid, elev_arr, road_arr,
        max_cost, max_grade, max_skip, cell_size_m
    )
    
    smoothed = list(zip(smoothed_y, smoothed_x))
    
    if len(smoothed) < 5 and len(path) > 10:
        interpolated = []
        for i in range(len(smoothed) - 1):
            p1 = smoothed[i]
            p2 = smoothed[i + 1]
            dist = math.sqrt((p2[0] - p1[0])**2 + (p2[1] - p1[1])**2)
            n_segments = max(1, int(dist / 5))
            for t in range(n_segments):
                frac = t / n_segments
                iy = int(round(p1[0] + (p2[0] - p1[0]) * frac))
                ix = int(round(p1[1] + (p2[1] - p1[1]) * frac))
                interpolated.append((iy, ix))
        interpolated.append(smoothed[-1])
        return interpolated
        
    result = []
    for i in range(len(smoothed) - 1):
        p1 = smoothed[i]
        p2 = smoothed[i + 1]
        dist = math.sqrt((p2[0] - p1[0])**2 + (p2[1] - p1[1])**2)
        n_interp = max(1, int(dist / 3))
        for t in range(n_interp):
            frac = t / n_interp
            iy = int(round(p1[0] + (p2[0] - p1[0]) * frac))
            ix = int(round(p1[1] + (p2[1] - p1[1]) * frac))
            result.append((iy, ix))
    result.append(smoothed[-1])
    
    return result


def _pool_2d(array, factor, pool_type='max'):
    if array is None: return None
    h, w = array.shape
    new_h = (h + factor - 1) // factor
    new_w = (w + factor - 1) // factor
    
    pad_h = new_h * factor - h
    pad_w = new_w * factor - w
    
    if pad_h > 0 or pad_w > 0:
        array = np.pad(array, ((0, pad_h), (0, pad_w)), mode='edge')
        
    reshaped = array.reshape(new_h, factor, new_w, factor)
    
    if pool_type == 'max':
        return reshaped.max(axis=(1, 3))
    elif pool_type == 'min':
        return reshaped.min(axis=(1, 3))
    else:
        return reshaped.mean(axis=(1, 3))


def find_path_multiresolution(cost_grid, start, end, elevation=None, road_network=None,
                              road_class="devlet_yolu_2", strategy_mode="brownfield",
                              slope_grid=None, hydro_grid=None, restricted_grid=None,
                              settlement_grid=None,
                              cell_size_y=100.0, cell_size_x=100.0, aadt=5000,
                              progress_callback=None):
    """Çok çözünürlüklü yol bulma — önce kaba, sonra ince, son olarak 360° yumuşatma."""
    # Kaba arama (1/4 çözünürlük)
    factor = 4
    # Kaba arama İYİMSER olmalı — engeller min pooling ile küçültülür
    # Böylece 4x4 bloktaki en açık hücre alınır ve koridor bulma şansı artar
    # Detaylı kısıtlar ince aramada (Aşama 2) uygulanır
    small_cost = _pool_2d(cost_grid, factor, 'min')         # En düşük maliyet (iyimser)
    small_elev = _pool_2d(elevation, factor, 'mean')         # Ortalama yükseklik (stabil)
    small_road = _pool_2d(road_network, factor, 'max')       # En güçlü yol sinyali (genişlet)
    small_slope = _pool_2d(slope_grid, factor, 'min')        # En düşük eğim (iyimser)
    small_hydro = _pool_2d(hydro_grid, factor, 'min')        # En az su engeli (iyimser)
    small_restricted = _pool_2d(restricted_grid, factor, 'min')  # En az kısıtlama (iyimser)
    small_settlement = _pool_2d(settlement_grid, factor, 'min')  # En az yerleşim (iyimser)

    s_start = (start[0] // factor, start[1] // factor)
    s_end = (end[0] // factor, end[1] // factor)

    print(f"[MultiRes A*] [{strategy_mode.upper()}] Aşama 1: Kaba Arama (1/{factor} Çözünürlük) Başlatılıyor...")
    coarse = find_path(small_cost, s_start, s_end,
                       elevation=small_elev, road_network=small_road,
                       road_class=road_class, strategy_mode=strategy_mode,
                       slope_grid=small_slope, hydro_grid=small_hydro,
                       restricted_grid=small_restricted,
                       settlement_grid=small_settlement,
                       cell_size_y=cell_size_y * factor,
                       cell_size_x=cell_size_x * factor,
                       aadt=aadt, is_coarse=True)

    std = ROAD_CLASSES.get(road_class, ROAD_CLASSES["devlet_yolu_2"])
    grade_limit = std["max_grade_mountain"] / 100.0

    if not coarse:
        print(f"[MultiRes A*] [{strategy_mode.upper()}] Kaba Arama Sonuçsuz. Aşama 1.5: Tam Çözünürlüklü Yedek Arama (RAW) Başlatılıyor... (Bu işlem uzun sürebilir)")
        raw = find_path(cost_grid, start, end,
                        elevation=elevation,
                        road_network=road_network,
                        road_class=road_class,
                        strategy_mode=strategy_mode,
                        slope_grid=slope_grid,
                        hydro_grid=hydro_grid,
                        restricted_grid=restricted_grid,
                        settlement_grid=settlement_grid,
                        cell_size_y=cell_size_y, cell_size_x=cell_size_x,
                        aadt=aadt)
        # ── 4. 360° AÇISAL YUMUŞATMA (Theta* String Pulling) ──
        print(f"[MultiRes A*] [{strategy_mode.upper()}] İnce arama başarılı. 360° yumuşatma (String Pulling) uygulanıyor...")
        return smooth_path_any_angle(raw, cost_grid, elevation, road_network, max_grade=grade_limit, cell_size_m=(cell_size_y+cell_size_x)/2.0)

    print(f"[MultiRes A*] [{strategy_mode.upper()}] Aşama 2: İnce Arama (Daraltılmış Bant İçinde) Başlatılıyor...")

    # İnce arama — kaba yol etrafında ±margin bant
    margin = 8  # 8 * 4 = 32 hücrelik koridor genişliği (hem performanslı hem güvenli)
    corridor_mask = np.zeros(cost_grid.shape, dtype=bool)
    
    for c_p in coarse:
        cy = c_p[0] * factor
        cx = c_p[1] * factor
        y_min = max(0, cy - margin * factor)
        y_max = min(cost_grid.shape[0], cy + margin * factor)
        x_min = max(0, cx - margin * factor)
        x_max = min(cost_grid.shape[1], cx + margin * factor)
        corridor_mask[y_min:y_max, x_min:x_max] = True

    masked_cost = cost_grid.copy()
    masked_cost[~corridor_mask] = 999999.0  # Maske dışındaki bölgeleri aşılmaz yap

    full_path = find_path(masked_cost, start, end,
                         elevation=elevation, road_network=road_network,
                         road_class=road_class, strategy_mode=strategy_mode,
                         slope_grid=slope_grid, hydro_grid=hydro_grid,
                         restricted_grid=restricted_grid,
                         settlement_grid=settlement_grid,
                         cell_size_y=cell_size_y, cell_size_x=cell_size_x,
                         aadt=aadt)

    if not full_path:
        print(f"[MultiRes A*] [{strategy_mode.upper()}] Koridor içinde yol bulunamadı! Tıkanma noktası var. Aşama 2.5: Tam Çözünürlüklü Yedek Arama (RAW) Başlatılıyor...")
        full_path = find_path(cost_grid, start, end,
                              elevation=elevation,
                              road_network=road_network,
                              road_class=road_class,
                              strategy_mode=strategy_mode,
                              slope_grid=slope_grid,
                              hydro_grid=hydro_grid,
                              restricted_grid=restricted_grid,
                              settlement_grid=settlement_grid,
                              cell_size_y=cell_size_y, cell_size_x=cell_size_x,
                              aadt=aadt)
        if not full_path:
            print(f"[MultiRes A*] [{strategy_mode.upper()}] Tam Çözünürlüklü Yedek Arama da sonuçsuz! Güzergah bulunamadı.")
            return None

    # ── 360° ANY-ANGLE SMOOTHING (Theta* Post-Processing) ──
    return smooth_path_any_angle(full_path, cost_grid, elevation, road_network, max_grade=grade_limit, cell_size_m=(cell_size_y+cell_size_x)/2.0)

