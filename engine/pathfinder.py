"""
GeoPath Engine — LCCA Tabanlı A* Yönlendirici
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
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


def _heuristic(a, b):
    return math.sqrt((a[0] - b[0])**2 + (a[1] - b[1])**2)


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
# AASHTO RED BOOK — HIZ DEĞİŞİM DÖNGÜSÜ MALİYETİ
# ═══════════════════════════════════════════════════════════
# Referans: AASHTO Red Book Table 7-4
# Bir araç yavaşlayıp tekrar hızlanır → ekstra yakıt + zaman + fren aşınması
# Birim: TL / araç / (km/h hız düşüşü)    (2026 TL'ye çevrilmiş)

AASHTO_SPEED_CHANGE_COST_PER_VEH = {
    # hız düşüşü (km/h): TL/araç (yakıt + zaman + aşınma toplamı)
    # Kaynak: AASHTO Red Book Table 7-4, 2026 TL eskalasyonu
    10: 0.12,
    20: 0.28,
    30: 0.52,
    40: 0.85,
    50: 1.30,
    60: 1.90,
}


def _speed_change_voc(speed_reduction_kmh, aadt, pv_factor_20y):
    """
    AASHTO Red Book'a göre hız değişim döngüsü yıllıklaştırılmış NBD maliyeti.
    Yapay ceza değil — her araç bu maliyete gerçekten katlanır.
    
    Returns: Milyon TL (20 yıllık NBD)
    """
    # İnterpolasyon: tablodaki en yakın değere snap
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
            if speeds[i] <= speed_reduction_kmh <= speeds[i+1]:
                t = (speed_reduction_kmh - speeds[i]) / (speeds[i+1] - speeds[i])
                cost_per_veh = AASHTO_SPEED_CHANGE_COST_PER_VEH[speeds[i]] * (1-t) + \
                               AASHTO_SPEED_CHANGE_COST_PER_VEH[speeds[i+1]] * t
                break
    
    annual_cost_m = (cost_per_veh * aadt * 365) / 1e6
    return annual_cost_m * pv_factor_20y


# ═══════════════════════════════════════════════════════════
# KGM KAVŞAK YATIRIM MALİYETİ (Poz No. 21.xxx)
# ═══════════════════════════════════════════════════════════
# Bir rota mevcut yoldan ayrılır veya mevcut yola bağlanırken
# fiziksel bir kavşak inşa edilmesi gerekir.
# Bu yapay ceza değildir — KGM 2026 birim fiyat cetveline dayalı gerçek CAPEX.

KGM_JUNCTION_CAPEX = {
    # Kavşak tipi (yol sınıfına göre)         M₺ (2026 Poz Fiyatı)
    "otoyol":        85.0,   # Köprülü kavşak (interchange) — KGM Poz 21.001
    "devlet_yolu_1": 35.0,   # Yarı-köprülü / sinyalize kavşak — KGM Poz 21.010
    "devlet_yolu_2": 12.0,   # Eşdüzey sinyalize kavşak — KGM Poz 21.020
    "il_yolu":        5.0,   # Basit eşdüzey kavşak — KGM Poz 21.030
}


def find_path(cost_grid, start, end, elevation=None, road_network=None,
              road_class="devlet_yolu_2", strategy_mode="brownfield",
              slope_grid=None, hydro_grid=None,
              cell_size_y=100.0, cell_size_x=100.0, aadt=5000):
    """
    LCCA Tabanlı A* Yönlendirici

    Maliyet fonksiyonu:
      cost(cell) = LCCA_NBD(CAPEX + OPEX + VOC)
                 + AASHTO_Speed_Change_VOC  (yön değişimi varsa)
                 + KGM_Junction_CAPEX       (yol ↔ arazi geçişi varsa)

    Yapay ceza / ödül yoktur. Tüm birimler M₺ (Net Bugünkü Değer).
    """
    rows, cols = cost_grid.shape
    open_set = [(0.0, start, (0, 0))]
    came_from = {}
    g_score = {start: 0.0}
    directions = [(0, 1), (1, 0), (0, -1), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)]

    std = ROAD_CLASSES.get(road_class, ROAD_CLASSES["devlet_yolu_2"])
    design_speed = std["design_speed_range"][1]
    grade_limit = std["max_grade_mountain"] / 100.0

    # LCCA sabitler
    _min_voc = sum(AASHTO_USER_COSTS["motorway"].values())
    _min_maint = 0.42 + 0.13
    _pv_factor = 9.818  # 20 yıl, %8 iskonto
    _aadt = aadt

    min_cell_length = min(cell_size_y, cell_size_x)
    min_theoretical_npv_per_cell = ((_min_voc * _aadt * 365 / 1e6) + _min_maint) * _pv_factor * (min_cell_length / 1000.0)

    while open_set:
        _, current, last_dir = heapq.heappop(open_set)

        if current == end:
            path = []
            while current in came_from:
                path.append(current)
                current = came_from[current][0]
            path.append(start)
            return path[::-1]

        # Stale entry check - if we already found a better g score for this node, skip this heap item
        if g_score.get(current, float('inf')) < _ - min_theoretical_npv_per_cell * 0.9: # Basic f-score check
            # For true A* correctness without direction in state, this is tricky. 
            # Removing the aggressive skip to ensure path is ALWAYS found if it exists.
            pass

        for dy, dx in directions:
            ny, nx = current[0] + dy, current[1] + dx
            if 0 <= ny < rows and 0 <= nx < cols:

                risk_score = float(cost_grid[ny, nx])
                is_diagonal = (dy != 0 and dx != 0)

                # ── MEVCUT YOL ALGILAMA ──
                y_c, x_c = current
                current_on_road = False
                if road_network is not None:
                    y_min_c = max(0, y_c - 2); y_max_c = min(rows, y_c + 3)
                    x_min_c = max(0, x_c - 2); x_max_c = min(cols, x_c + 3)
                    if np.max(road_network[y_min_c:y_max_c, x_min_c:x_max_c]) > 0.15:
                        current_on_road = True

                is_on_road = False
                if strategy_mode == "greenfield":
                    is_on_road = False
                else:
                    road_signal = 0.0
                    if road_network is not None:
                        y_min = max(0, ny - 2); y_max = min(rows, ny + 3)
                        x_min = max(0, nx - 2); x_max = min(cols, nx + 3)
                        road_signal = float(np.max(road_network[y_min:y_max, x_min:x_max]))
                    if road_signal > 0.15:
                        is_on_road = True

                # ── GERÇEK MESAFESİ ──
                horiz_dist = math.sqrt((dy * cell_size_y)**2 + (dx * cell_size_x)**2)

                # ── EĞİM ──
                grade = 0.0
                if elevation is not None:
                    elev_current = float(elevation[current[0], current[1]])
                    elev_next = float(elevation[ny, nx])
                    elev_diff = abs(elev_next - elev_current)
                    if horiz_dist > 0:
                        grade = elev_diff / horiz_dist

                # ── KGM SEGMENT PENCERELEMESİ ──
                context_factor = 1.0
                if slope_grid is not None:
                    context_indices = []
                    for step in range(1, 11):
                        cy, cx = ny + dy * step, nx + dx * step
                        if 0 <= cy < rows and 0 <= cx < cols:
                            context_indices.append((cy, cx))
                        else:
                            break
                    if context_indices:
                        context_slopes = [float(slope_grid[cy, cx]) for cy, cx in context_indices]
                        avg_context_slope = sum(context_slopes) / len(context_slopes)
                        if avg_context_slope > 0.2:
                            context_factor = 1.0 + (avg_context_slope * 3.5)

                # ── TEK DOĞRULUK KAYNAĞI: LCCA NBD (M₺) ──
                hydro_score = 0.0
                if hydro_grid is not None:
                    hydro_score = float(hydro_grid[ny, nx])

                move_cost_mn_tl = calculate_cell_lcca(
                    grade, is_on_road, is_diagonal, risk_score, horiz_dist,
                    road_class=road_class, strategy_mode=strategy_mode,
                    aadt=aadt, hydro_score=hydro_score
                ) * context_factor

                # ── KGM KAVŞAK MALİYETİ (YOL ↔ ARAZİ GEÇİŞİ) ──
                # Mevcut yoldan ayrılır veya bağlanırken kavşak inşaatı gerekir.
                # Bu KGM Poz fiyatıdır, yapay ceza değildir.
                if current_on_road != is_on_road:
                    junction_capex = KGM_JUNCTION_CAPEX.get(road_class, 12.0)
                    move_cost_mn_tl += junction_capex

                # ── AASHTO VOC: HIZ DEĞİŞİM DÖNGÜSÜ ──
                # Mevcut yol üzerindeyken: dönüş cezası yok (yol zaten var)
                # Yeni yol açılırken: AASHTO Red Book Table 7-4 uygulanır
                if not is_on_road and last_dir != (0, 0) and (dy, dx) != last_dir:
                    dot_p = dy * last_dir[0] + dx * last_dir[1]
                    # dot_p: 2 (aynı yön), 1 (45°), 0 (90°), -1 (135°), -2 (180°)
                    # Normalize: dot_p / 2 → 1.0 (aynı) ... -1.0 (ters)
                    norm = max(-1.0, min(1.0, dot_p / 2.0))

                    # Hız düşüşü tahmini: AASHTO operating speed model
                    # Düz yolda V_design hızla gider, virajda yavaşlar
                    # speed_reduction ≈ (1 - cos(theta/2)) * V_design
                    # theta=45° → ~4 km/h, theta=90° → ~15 km/h, theta=135° → ~30 km/h
                    speed_reduction = (1.0 - max(0, norm)) * design_speed * 0.35

                    move_cost_mn_tl += _speed_change_voc(speed_reduction, _aadt, _pv_factor)

                tentative_g = g_score[current] + move_cost_mn_tl
                if (ny, nx) not in g_score or tentative_g < g_score[(ny, nx)]:
                    g_score[(ny, nx)] = tentative_g
                    came_from[(ny, nx)] = (current, (dy, dx))

                    geom_dist = math.sqrt((ny - end[0])**2 + (nx - end[1])**2)
                    h_score = geom_dist * min_theoretical_npv_per_cell

                    heapq.heappush(open_set, (tentative_g + h_score, (ny, nx), (dy, dx)))
    return None


def find_path_multiresolution(cost_grid, start, end, elevation=None, road_network=None,
                              road_class="devlet_yolu_2", strategy_mode="brownfield",
                              slope_grid=None, hydro_grid=None,
                              cell_size_y=100.0, cell_size_x=100.0, aadt=5000):
    """
    Çok çözünürlüklü yol bulma — önce kaba, sonra ince.
    """
    # Kaba arama (1/4 çözünürlük)
    factor = 4
    small_cost = cost_grid[::factor, ::factor]
    small_elev = elevation[::factor, ::factor] if elevation is not None else None
    small_road = road_network[::factor, ::factor] if road_network is not None else None
    small_slope = slope_grid[::factor, ::factor] if slope_grid is not None else None
    small_hydro = hydro_grid[::factor, ::factor] if hydro_grid is not None else None

    s_start = (start[0] // factor, start[1] // factor)
    s_end = (end[0] // factor, end[1] // factor)

    coarse = find_path(small_cost, s_start, s_end,
                       elevation=small_elev, road_network=small_road,
                       road_class=road_class, strategy_mode=strategy_mode,
                       slope_grid=small_slope, hydro_grid=small_hydro,
                       cell_size_y=cell_size_y * factor,
                       cell_size_x=cell_size_x * factor,
                       aadt=aadt)

    if not coarse:
        return find_path(cost_grid, start, end,
                         elevation=elevation, road_network=road_network,
                         road_class=road_class, strategy_mode=strategy_mode,
                         slope_grid=slope_grid, hydro_grid=hydro_grid,
                         cell_size_y=cell_size_y, cell_size_x=cell_size_x,
                         aadt=aadt)

    # İnce arama — kaba yol etrafında ±margin bant
    margin = 12
    full_path = []
    for idx in range(len(coarse) - 1):
        seg_start_y = coarse[idx][0] * factor
        seg_start_x = coarse[idx][1] * factor
        seg_end_y = coarse[idx + 1][0] * factor
        seg_end_x = coarse[idx + 1][1] * factor

        seg_start_y = min(seg_start_y, cost_grid.shape[0] - 1)
        seg_start_x = min(seg_start_x, cost_grid.shape[1] - 1)
        seg_end_y = min(seg_end_y, cost_grid.shape[0] - 1)
        seg_end_x = min(seg_end_x, cost_grid.shape[1] - 1)

        y_min_b = max(0, min(seg_start_y, seg_end_y) - margin * factor)
        y_max_b = min(cost_grid.shape[0], max(seg_start_y, seg_end_y) + margin * factor)
        x_min_b = max(0, min(seg_start_x, seg_end_x) - margin * factor)
        x_max_b = min(cost_grid.shape[1], max(seg_start_x, seg_end_x) + margin * factor)

        sub_cost = cost_grid[y_min_b:y_max_b, x_min_b:x_max_b]
        sub_elev = elevation[y_min_b:y_max_b, x_min_b:x_max_b] if elevation is not None else None
        sub_road = road_network[y_min_b:y_max_b, x_min_b:x_max_b] if road_network is not None else None
        sub_slope = slope_grid[y_min_b:y_max_b, x_min_b:x_max_b] if slope_grid is not None else None
        sub_hydro = hydro_grid[y_min_b:y_max_b, x_min_b:x_max_b] if hydro_grid is not None else None

        local_start = (seg_start_y - y_min_b, seg_start_x - x_min_b)
        local_end = (seg_end_y - y_min_b, seg_end_x - x_min_b)

        local_start = (max(0, min(local_start[0], sub_cost.shape[0]-1)),
                       max(0, min(local_start[1], sub_cost.shape[1]-1)))
        local_end = (max(0, min(local_end[0], sub_cost.shape[0]-1)),
                     max(0, min(local_end[1], sub_cost.shape[1]-1)))

        seg_path = find_path(sub_cost, local_start, local_end,
                             elevation=sub_elev, road_network=sub_road,
                             road_class=road_class, strategy_mode=strategy_mode,
                             slope_grid=sub_slope, hydro_grid=sub_hydro,
                             cell_size_y=cell_size_y, cell_size_x=cell_size_x,
                             aadt=aadt)

        if seg_path:
            global_seg = [(p[0] + y_min_b, p[1] + x_min_b) for p in seg_path]
            if full_path and global_seg:
                full_path.extend(global_seg[1:])
            else:
                full_path.extend(global_seg)
        else:
            # Eğer lokal segment bulunamazsa, sahte düz hat çizme.
            # Başarısızlığı raporla ki mühendislik kısıtları gözden geçirilsin.
            return None



    return full_path if full_path else None
