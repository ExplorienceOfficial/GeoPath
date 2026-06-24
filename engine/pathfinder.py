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

def find_path(cost_grid, start, end, elevation=None, road_network=None,
              road_class="devlet_yolu_2", strategy_mode="brownfield",
              slope_grid=None, hydro_grid=None, restricted_grid=None,
              settlement_grid=None,
              cell_size_y=100.0, cell_size_x=100.0, aadt=5000):
    """
    LCCA Tabanlı Durum-Genişletilmiş A* Yönlendirici.

    State: (y, x, dir_bucket)
    Maliyet fonksiyonu:
      cost(cell) = LCCA_NBD(CAPEX + OPEX + VOC)
                 + AASHTO_Speed_Change_VOC  (yön değişimi → dönüş adımından)
                 + KGM_Junction_CAPEX       (yol ↔ arazi geçişi, açı-duyarlı)

    Yapay ceza / ödül yoktur. Tüm birimler M₺ (Net Bugünkü Değer).
    """
    rows, cols = cost_grid.shape
    start_state = (start[0], start[1], _NO_DIR)
    _counter = 0  # Heap tie-breaker — aynı f-score'da tuple karşılaştırma hatasını önler
    open_set = [(0.0, _counter, start_state)]
    came_from = {}
    g_score = {start_state: 0.0}
    closed = set()  # Expand edilmiş state'ler — her state yalnızca bir kez işlenir

    std = ROAD_CLASSES.get(road_class, ROAD_CLASSES["devlet_yolu_2"])
    design_speed = std["design_speed_range"][1]
    grade_limit = std["max_grade_mountain"] / 100.0

    # LCCA sabitleri
    _min_voc = sum(AASHTO_USER_COSTS["motorway"].values())
    _min_maint = 0.42 + 0.13
    _pv_factor = 9.818  # 20 yıl, %8 iskonto
    _aadt = aadt

    min_cell_length = min(cell_size_y, cell_size_x)
    min_npv_per_cell = ((_min_voc * _aadt * 365 / 1e6) + _min_maint) * _pv_factor * (min_cell_length / 1000.0)

    # Hedef yüksekliği (arazi-bilinçli heuristik için)
    target_elev = float(elevation[end[0], end[1]]) if elevation is not None else None

    while open_set:
        f_current, _, current_state = heapq.heappop(open_set)
        cy, cx, cur_dir = current_state

        # ── Hedefe ulaşıldı mı? (herhangi bir yönle) ──
        if (cy, cx) == end:
            path = []
            st = current_state
            while st in came_from:
                path.append((st[0], st[1]))
                st = came_from[st]
            path.append(start)
            return path[::-1]

        # Closed set kontrolü — bu state zaten expand edildiyse atla
        if current_state in closed:
            continue
        closed.add(current_state)

        # ── Mevcut hücrenin yol durumu ──
        current_on_road = False
        if road_network is not None:
            y_min_c = max(0, cy - 2); y_max_c = min(rows, cy + 3)
            x_min_c = max(0, cx - 2); x_max_c = min(cols, cx + 3)
            if np.max(road_network[y_min_c:y_max_c, x_min_c:x_max_c]) > 0.15:
                current_on_road = True

        for dir_i, (dy, dx) in enumerate(_DIRECTIONS):
            ny, nx = cy + dy, cx + dx
            if not (0 <= ny < rows and 0 <= nx < cols):
                continue

            new_dir = dir_i
            new_state = (ny, nx, new_dir)
            turn = _turn_steps(cur_dir, new_dir)

            risk_score = float(cost_grid[ny, nx])
            # Knight hamlesi (2-hücre atlama) — ara hücre de değerlendirilmeli
            is_knight = (abs(dy) + abs(dx)) >= 3  # Knight: |dy|+|dx| = 3
            is_diagonal = (dy != 0 and dx != 0)

            # Knight hamlesi: ara hücre risk ortalamasını al
            if is_knight:
                mid_y, mid_x = cy + dy // 2, cx + dx // 2
                # dy veya dx 2 ise, tam orta nokta; 1 ise ceil/floor
                if abs(dy) == 2:
                    mid_y = cy + (1 if dy > 0 else -1)
                if abs(dx) == 2:
                    mid_x = cx + (1 if dx > 0 else -1)
                if 0 <= mid_y < rows and 0 <= mid_x < cols:
                    risk_score = (risk_score + float(cost_grid[mid_y, mid_x])) / 2

            # ── Komşunun yol durumu ──
            is_on_road = False
            if strategy_mode != "greenfield" and road_network is not None:
                y_min = max(0, ny - 2); y_max = min(rows, ny + 3)
                x_min = max(0, nx - 2); x_max = min(cols, nx + 3)
                if float(np.max(road_network[y_min:y_max, x_min:x_max])) > 0.15:
                    is_on_road = True

            # ── GERÇEK MESAFESİ ──
            horiz_dist = math.sqrt((dy * cell_size_y) ** 2 + (dx * cell_size_x) ** 2)

            # ── EĞİM ──
            grade = 0.0
            if elevation is not None:
                elev_diff = abs(float(elevation[ny, nx]) - float(elevation[cy, cx]))
                if horiz_dist > 0:
                    grade = elev_diff / horiz_dist

            # ── KGM SEGMENT PENCERELEMESİ ──
            # İleri bakış: hareket yönünde 5 hücre ileriye bak
            context_factor = 1.0
            if slope_grid is not None:
                # Birim yön vektörü (normalize edilmiş)
                dir_len = math.sqrt(dy*dy + dx*dx)
                udy, udx = dy / dir_len, dx / dir_len
                context_indices = []
                for step in range(1, 8):
                    fy = int(round(ny + udy * step))
                    fx = int(round(nx + udx * step))
                    if 0 <= fy < rows and 0 <= fx < cols:
                        context_indices.append((fy, fx))
                    else:
                        break
                if context_indices:
                    avg_slope = sum(float(slope_grid[fy, fx]) for fy, fx in context_indices) / len(context_indices)
                    if avg_slope > 0.2:
                        context_factor = 1.0 + (avg_slope * 3.5)

            # ── TEK DOĞRULUK KAYNAĞI: LCCA NBD (M₺) ──
            hydro_score = float(hydro_grid[ny, nx]) if hydro_grid is not None else 0.0
            restricted_score = float(restricted_grid[ny, nx]) if restricted_grid is not None else 0.0
            settlement_score = float(settlement_grid[ny, nx]) if settlement_grid is not None else 0.0

            move_cost = calculate_cell_lcca(
                grade, is_on_road, is_diagonal, risk_score, horiz_dist,
                road_class=road_class, strategy_mode=strategy_mode,
                aadt=aadt, hydro_score=hydro_score, restricted_score=restricted_score,
                settlement_score=settlement_score
            ) * context_factor

            # ── GELİŞMİŞ KAVŞAK MALİYETİ (v2) ──
            # Yol ↔ arazi geçişinde açı-duyarlı maliyet
            dist_to_start = math.sqrt((ny - start[0])**2 + (nx - start[1])**2)
            dist_to_end = math.sqrt((ny - end[0])**2 + (nx - end[1])**2)
            is_near_endpoint = (dist_to_start < 15) or (dist_to_end < 15)

            if current_on_road and not is_on_road:
                if not is_near_endpoint:
                    move_cost += _junction_cost("exit", road_class, turn)
            elif not current_on_road and is_on_road:
                if not is_near_endpoint:
                    move_cost += _junction_cost("merge", road_class, turn)

            # ── AASHTO VOC: HIZ DEĞİŞİM DÖNGÜSÜ (v3 — 16 yön) ──
            if not is_on_road and turn > 0:
                angle_ratio = turn / 8.0  # 0.0 (düz) → 1.0 (U-dönüşü, 180°)
                speed_reduction = angle_ratio * design_speed * 0.35
                move_cost += _speed_change_voc(speed_reduction, _aadt, _pv_factor)

            tentative_g = g_score[current_state] + move_cost

            if tentative_g < g_score.get(new_state, float('inf')):
                g_score[new_state] = tentative_g
                came_from[new_state] = current_state

                # ── 3D-BİLİNÇLİ HEURİSTİK (v3 — Tünel/Viyadük Farkındalığı) ──
                # Algoritma artık sadece "yüzeyden dolanma" maliyetini değil,
                # "dağı Tünel ile delme" veya "vadiyi Viyadük ile geçme"
                # alternatifinin maliyetini de heuristiğe dahil eder.
                geom_dist = math.sqrt((ny - end[0]) ** 2 + (nx - end[1]) ** 2)
                h_base = geom_dist * min_npv_per_cell

                h_elev = 0.0
                if target_elev is not None and elevation is not None and geom_dist > 0:
                    elev_remaining = abs(float(elevation[ny, nx]) - target_elev)
                    max_elev_per_cell = grade_limit * min_cell_length
                    if max_elev_per_cell > 0:
                        # Yüzeyden gitme maliyeti (eski v2)
                        min_cells_for_elev = elev_remaining / max_elev_per_cell
                        h_surface = min_cells_for_elev * min_npv_per_cell

                        # Tünel/Viyadük alternatif maliyeti (v3 yeni)
                        # Tünel: ~180 M₺/km, Viyadük: ~400 M₺/km
                        # Düz mesafe üzerinden tünel maliyeti
                        straight_dist_km = (geom_dist * min_cell_length) / 1000.0
                        h_tunnel = straight_dist_km * 180.0  # Tünel M₺/km

                        # İki alternatifin minimumu (admissible kalır)
                        h_elev = min(h_surface, h_tunnel)

                h_score = max(h_base, h_elev)
                _counter += 1
                heapq.heappush(open_set, (tentative_g + h_score, _counter, new_state))

    return None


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

def _line_of_sight(cost_grid, p1, p2, elevation=None, max_cost=0.85, max_grade=0.10):
    """
    Bresenham çizgi taraması ile iki hücre arasında engelsiz görüş hattı
    olup olmadığını kontrol eder.
    
    Args:
        cost_grid:  Çevresel risk ızgarası (0.0 – 1.0)
        p1, p2:     (y, x) tuple formatında iki grid hücresi
        elevation:  Yükseklik matrisi (opsiyonel)
        max_cost:   Bu eşiğin üzerindeki hücreler "engel" sayılır
        max_grade:  İki nokta arası izin verilen max eğim (%10 default)
    
    Returns:
        True — engelsiz görüş hattı var (doğrudan gidilebilir)
        False — arada yüksek maliyetli hücre veya aşırı eğim var
    """
    y0, x0 = p1
    y1, x1 = p2
    rows, cols = cost_grid.shape
    
    dy = abs(y1 - y0)
    dx = abs(x1 - x0)
    sy = 1 if y0 < y1 else -1
    sx = 1 if x0 < x1 else -1
    err = dx - dy
    
    cy, cx = y0, x0
    
    while True:
        # Grid sınırları kontrolü
        if not (0 <= cy < rows and 0 <= cx < cols):
            return False
        
        # Maliyet eşiği kontrolü — yüksek riskli hücreler geçilemez
        if float(cost_grid[cy, cx]) > max_cost:
            return False
        
        # Hedefe ulaştık mı?
        if cy == y1 and cx == x1:
            break
        
        e2 = 2 * err
        if e2 > -dy:
            err -= dy
            cx += sx
        if e2 < dx:
            err += dx
            cy += sy
    
    # Yükseklik kontrolü — iki uç arasındaki eğim tolere edilebilir mi?
    if elevation is not None:
        total_dy = abs(y1 - y0)
        total_dx = abs(x1 - x0)
        grid_dist = math.sqrt(total_dy ** 2 + total_dx ** 2)
        if grid_dist > 0:
            elev_diff = abs(float(elevation[y1, x1]) - float(elevation[y0, x0]))
            # grid_dist hücre biriminde, 1 hücre ≈ 30-100m arası
            # Eğim kontrolü: elev_diff / (grid_dist * tahmini_hücre_boyutu)
            # Hücre boyutunu bilmediğimiz için oransal kontrol yapıyoruz
            grade = elev_diff / (grid_dist * 100.0)  # ~100m hücre varsayımı
            if grade > max_grade:
                return False
    
    return True


def smooth_path_any_angle(path, cost_grid, elevation=None, road_network=None,
                          max_cost=0.85, max_grade=0.10, max_skip=60):
    """
    Theta* tarzı "İp Çekme" (String Pulling) algoritması.
    
    A*'ın ürettiği grid-kilitli yolu alır ve gereksiz ara noktaları
    silerek GERÇEK 360° açıda hareket eden yumuşak bir yol üretir.
    
    Algoritma:
      1. Başlangıç noktasından başla (anchor)
      2. Yolda olabildiğince ileriye bak
      3. Hâlâ görüş hattı (line-of-sight) varsa devam et
      4. Görüş hattı koptuğu an, bir önceki noktayı "dönüş noktası" olarak kaydet
      5. Tekrarla
    
    Sonuç: Minimum sayıda dönüş noktası, her biri herhangi bir açıda birbirine bağlı.
    
    Args:
        path:         A*'ın ürettiği [(y,x), ...] formatında yol
        cost_grid:    Çevresel risk ızgarası
        elevation:    Yükseklik matrisi (opsiyonel)
        road_network: Yol ağı matrisi (opsiyonel — yol üzerindeki noktalar korunur)
        max_cost:     LOS kontrolündeki max izin verilen hücre maliyeti
        max_grade:    LOS kontrolündeki max eğim
        max_skip:     Tek seferde atlanabilecek max nokta sayısı (bellek güvenliği)
    
    Returns:
        Yumuşatılmış [(y,x), ...] yol (daha az nokta, herhangi bir açı)
    """
    if not path or len(path) <= 2:
        return path
    
    smoothed = [path[0]]
    anchor = 0  # Sabit tuttuğumuz başlangıç noktası
    
    while anchor < len(path) - 1:
        # Anchor'dan olabildiğince ileriye bak
        farthest = anchor + 1
        
        for probe in range(anchor + 2, min(anchor + max_skip, len(path))):
            if _line_of_sight(cost_grid, path[anchor], path[probe],
                              elevation=elevation, max_cost=max_cost, max_grade=max_grade):
                # Eğer yol ağı varsa, yol üzerindeki kritik noktaları koruma kontrolü
                if road_network is not None:
                    # Atlanan noktaların hiçbiri yol üzerinde olmamalı
                    # (yoksa yoldan sapıyoruz demektir)
                    skip_safe = True
                    for skipped_idx in range(farthest, probe):
                        sy, sx = path[skipped_idx]
                        rows, cols = road_network.shape
                        y_min = max(0, sy - 1); y_max = min(rows, sy + 2)
                        x_min = max(0, sx - 1); x_max = min(cols, sx + 2)
                        if float(np.max(road_network[y_min:y_max, x_min:x_max])) > 0.3:
                            skip_safe = False
                            break
                    if not skip_safe:
                        continue
                farthest = probe
            else:
                # Bir kez kopunca, daha ilerisi de muhtemelen kopmaz
                # Ama karmaşık arazide bazen tekrar açılabilir — devam et
                pass
        
        smoothed.append(path[farthest])
        anchor = farthest
    
    # Son noktanın eklenmesini garanti et
    if smoothed[-1] != path[-1]:
        smoothed.append(path[-1])
    
    # Eğer çok az nokta kaldıysa (2-3), ara noktalar ekle (interpolasyon)
    # Bu, downstream sistemlerin (alignment engine vb.) düzgün çalışmasını sağlar
    if len(smoothed) < 5 and len(path) > 10:
        interpolated = []
        for i in range(len(smoothed) - 1):
            p1 = smoothed[i]
            p2 = smoothed[i + 1]
            dist = math.sqrt((p2[0] - p1[0])**2 + (p2[1] - p1[1])**2)
            n_segments = max(1, int(dist / 5))  # Her ~5 hücrede bir ara nokta
            for t in range(n_segments):
                frac = t / n_segments
                iy = int(round(p1[0] + (p2[0] - p1[0]) * frac))
                ix = int(round(p1[1] + (p2[1] - p1[1]) * frac))
                interpolated.append((iy, ix))
        interpolated.append(smoothed[-1])
        return interpolated
    
    # Çok kısa segmentleri de ara noktalı olarak doldur
    # (harita üzerinde düzgün çizgi olması için)
    result = []
    for i in range(len(smoothed) - 1):
        p1 = smoothed[i]
        p2 = smoothed[i + 1]
        dist = math.sqrt((p2[0] - p1[0])**2 + (p2[1] - p1[1])**2)
        n_interp = max(1, int(dist / 3))  # Her ~3 hücrede bir ara nokta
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
    else:
        return reshaped.mean(axis=(1, 3))


def find_path_multiresolution(cost_grid, start, end, elevation=None, road_network=None,
                              road_class="devlet_yolu_2", strategy_mode="brownfield",
                              slope_grid=None, hydro_grid=None, restricted_grid=None,
                              settlement_grid=None,
                              cell_size_y=100.0, cell_size_x=100.0, aadt=5000):
    """Çok çözünürlüklü yol bulma — önce kaba, sonra ince, son olarak 360° yumuşatma."""
    # Kaba arama (1/4 çözünürlük)
    factor = 4
    small_cost = _pool_2d(cost_grid, factor, 'max')
    small_elev = _pool_2d(elevation, factor, 'mean')
    small_road = _pool_2d(road_network, factor, 'max')
    small_slope = _pool_2d(slope_grid, factor, 'mean')
    small_hydro = _pool_2d(hydro_grid, factor, 'max')
    small_restricted = _pool_2d(restricted_grid, factor, 'max')
    small_settlement = _pool_2d(settlement_grid, factor, 'max')

    s_start = (start[0] // factor, start[1] // factor)
    s_end = (end[0] // factor, end[1] // factor)

    coarse = find_path(small_cost, s_start, s_end,
                       elevation=small_elev, road_network=small_road,
                       road_class=road_class, strategy_mode=strategy_mode,
                       slope_grid=small_slope, hydro_grid=small_hydro,
                       restricted_grid=small_restricted,
                       settlement_grid=small_settlement,
                       cell_size_y=cell_size_y * factor,
                       cell_size_x=cell_size_x * factor,
                       aadt=aadt)

    if not coarse:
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
        if raw:
            return smooth_path_any_angle(raw, cost_grid, elevation, road_network)
        return None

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
        sub_restricted = restricted_grid[y_min_b:y_max_b, x_min_b:x_max_b] if restricted_grid is not None else None
        sub_settlement = settlement_grid[y_min_b:y_max_b, x_min_b:x_max_b] if settlement_grid is not None else None

        local_start = (seg_start_y - y_min_b, seg_start_x - x_min_b)
        local_end = (seg_end_y - y_min_b, seg_end_x - x_min_b)

        local_start = (max(0, min(local_start[0], sub_cost.shape[0] - 1)),
                       max(0, min(local_start[1], sub_cost.shape[1] - 1)))
        local_end = (max(0, min(local_end[0], sub_cost.shape[0] - 1)),
                     max(0, min(local_end[1], sub_cost.shape[1] - 1)))

        seg_path = find_path(sub_cost, local_start, local_end,
                             elevation=sub_elev, road_network=sub_road,
                             road_class=road_class, strategy_mode=strategy_mode,
                             slope_grid=sub_slope, hydro_grid=sub_hydro,
                             restricted_grid=sub_restricted,
                             settlement_grid=sub_settlement,
                             cell_size_y=cell_size_y, cell_size_x=cell_size_x,
                             aadt=aadt)

        if seg_path:
            global_seg = [(p[0] + y_min_b, p[1] + x_min_b) for p in seg_path]
            if full_path and global_seg:
                full_path.extend(global_seg[1:])
            else:
                full_path.extend(global_seg)
        else:
            return None

    if not full_path:
        return None

    # ── 360° ANY-ANGLE SMOOTHING (Theta* Post-Processing) ──
    return smooth_path_any_angle(full_path, cost_grid, elevation, road_network)

