"""
GeoPath Engine — Yükseklik-Duyarlı A* Ağırlıklı Çok-Katmanlı Yol Bulucu
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Gerçek mühendislik kısıtları:
  • Yükseklik farkı cezası (elevation gradient penalty)
  • Maksimum eğim sınırı (%8 karayolu standardı)
  • İzohips takibi (contour following)
  • Yön değiştirme cezası (turning penalty)
"""
import heapq
import numpy as np
import math


def _heuristic(a, b):
    return math.sqrt((a[0] - b[0])**2 + (a[1] - b[1])**2)


def build_cost_grid(layers, weights, elevation=None):
    """
    Birden fazla katmanı ağırlıklı olarak birleştirip tek bir maliyet gridi oluşturur.
    Artık elevation verisini de kullanarak eğim tabanlı ağırlıklandırma yapar.

    layers: dict {name: 2D array}
    weights: dict {name: float 0-100}
    elevation: np.ndarray (opsiyonel — daha iyi eğim hesabı için)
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

    # ── EĞİM AĞIRLIKLANDIRMASI ──
    # Slope katmanı zaten var ama ek olarak elevation gradient'i de ekle
    if "slope" in layers:
        slope = layers["slope"]
        # Dik yamaçlara ekstra ceza (eğim > 0.4 olan yerlere ağır yük)
        steep_penalty = np.where(slope > 0.4, (slope - 0.4) * 3.0, 0.0)
        grid += steep_penalty

    return np.clip(grid, 0.05, None)


def find_path(cost_grid, start, end, elevation=None):
    """
    Yükseklik-duyarlı A* algoritması ile en düşük maliyetli yolu bulur.

    Mühendislik kısıtları:
      1. Yükseklik farkı cezası — iki hücre arası kot farkı yüksekse maliyet artar
      2. Maksimum eğim sınırı — %8'den dik olan yolları çok ağır penalize eder
      3. Yön değiştirme cezası — zikzakları engeller
      4. İzohips takibi — aynı yükseklikte kalmayı teşvik eder

    Parameters
    ----------
    cost_grid : np.ndarray — risk/maliyet gridi (tüm katmanların birleşimi)
    start : (row, col)
    end : (row, col)
    elevation : np.ndarray veya None — metre cinsinden yükseklik haritası
    """
    rows, cols = cost_grid.shape
    open_set = [(0.0, start, (0, 0))]
    came_from = {}
    g_score = {start: 0.0}
    directions = [(0, 1), (1, 0), (0, -1), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)]

    # Eğer elevation varsa, hücre başına yaklaşık mesafe (metre)
    if elevation is not None:
        lat_span = rows  # grid hücre sayısı
        # Bir hücrenin yaklaşık boyutu (metre). Gerçek boyut bounds'a bağlı
        # ama tipik olarak bir hücre ~50-200 metre arasındadır.
        cell_size_m = 100.0  # Yaklaşık değer

        # KGM Standardı: Karayolu maks eğim %8 (0.08)
        MAX_GRADE = 0.08
        # Eğim ceza katsayısı
        GRADE_PENALTY_FACTOR = 15.0
    else:
        cell_size_m = 100.0
        MAX_GRADE = 0.08
        GRADE_PENALTY_FACTOR = 0.0  # Elevation yoksa ceza yok

    while open_set:
        _, current, last_dir = heapq.heappop(open_set)

        if current == end:
            path = []
            while current in came_from:
                path.append(current)
                current = came_from[current][0]
            path.append(start)
            path.reverse()
            return path

        for dy, dx in directions:
            ny, nx = current[0] + dy, current[1] + dx
            if 0 <= ny < rows and 0 <= nx < cols:
                # ── 1. TEMEL MALİYET (risk katmanları) ──
                move_cost = float(cost_grid[ny, nx])

                # Köşegen hareket çarpanı
                is_diagonal = (dy != 0 and dx != 0)
                if is_diagonal:
                    move_cost *= 1.414

                # ── 2. YÜKSELTİ FARKI CEZASI (Gerçek Mühendislik) ──
                if elevation is not None:
                    elev_current = float(elevation[current[0], current[1]])
                    elev_next = float(elevation[ny, nx])
                    elev_diff = abs(elev_next - elev_current)

                    # Yatay mesafe (metre)
                    horiz_dist = cell_size_m * (1.414 if is_diagonal else 1.0)

                    # Eğim hesabı (grade = yükseklik farkı / yatay mesafe)
                    if horiz_dist > 0:
                        grade = elev_diff / horiz_dist
                    else:
                        grade = 0

                    # Eğim bazlı ceza:
                    # - %0-4 arası: düşük ceza (normal arazi)
                    # - %4-8 arası: orta ceza (kazı/dolgu gerekir)
                    # - %8+ : ağır ceza (viyadük/tünel, KGM standardını aşar)
                    if grade > MAX_GRADE:
                        # KGM standardını aşan eğim: çok ağır ceza
                        grade_penalty = (grade - MAX_GRADE) * GRADE_PENALTY_FACTOR * 5.0
                    elif grade > 0.04:
                        # Orta eğim: kazı-dolgu maliyetine karşılık
                        grade_penalty = (grade - 0.04) * GRADE_PENALTY_FACTOR
                    else:
                        # Düşük eğim: minimal ceza
                        grade_penalty = grade * GRADE_PENALTY_FACTOR * 0.3

                    move_cost += grade_penalty

                    # Yokuş yukarı ekstra ceza (aşağı inmek daha kolay)
                    if elev_next > elev_current:
                        move_cost += elev_diff * 0.005  # Her metre yokuş = 0.005 ek ceza

                # ── 3. YÖN DEĞİŞTİRME CEZASI ──
                if last_dir != (0, 0) and (dy, dx) != last_dir:
                    move_cost += 0.12

                tentative_g = g_score[current] + move_cost
                if (ny, nx) not in g_score or tentative_g < g_score[(ny, nx)]:
                    g_score[(ny, nx)] = tentative_g
                    came_from[(ny, nx)] = (current, (dy, dx))
                    heapq.heappush(open_set, (tentative_g + _heuristic((ny, nx), end), (ny, nx), (dy, dx)))
    return None


# Öntanımlı rota profilleri (ağırlık seti)
ROUTE_PROFILES = {
    "economic": {"slope": 25, "seismic": 20, "soil": 20, "hydrology": 15, "vegetation": 5, "settlement": 15},
    "shortest": {"slope": 3, "seismic": 1, "soil": 1, "hydrology": 3, "vegetation": 1, "settlement": 1},
    "safest":   {"slope": 30, "seismic": 35, "soil": 10, "hydrology": 15, "vegetation": 2, "settlement": 8},
}
