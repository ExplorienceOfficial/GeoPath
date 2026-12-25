"""
GeoPath Engine — Koridor Bulucu (yön durumlu A*, Numba JIT)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Durum = (satır, sütun, geliş yönü); 16 yön (8 komşu + 8 at hareketi, ~22.5°).
Yön durumda tutulduğu için dönüş ve kavşak maliyetleri doğru hesaplanır.

Her hareketin maliyeti M₺ cinsinden yaşam döngüsü maliyetidir:
    inşaat + toprak işi/tünel + kamulaştırma + risk + bakım + taşıt işletme gideri
Fiyatlar engine.unit_prices'tan gelir.

Boyuna eğim: arazi, izin verilen yol eğiminden dikse fark yarma/dolgu ile, belirli
bir noktadan sonra tünelle geçilir; bu nedenle aşım yasak değil pahalıdır. Yolun
kendi eğimi engine.profile'da sınırlanır ve limiti hiçbir koşulda aşmaz.
"""
import heapq
import math
from dataclasses import dataclass

import numpy as np
from numba import njit
from scipy.ndimage import gaussian_filter, maximum_filter

from engine import unit_prices as U
from engine.kgm_standards import ROAD_CLASSES
from engine.lcca import AASHTO_USER_COSTS

_DIRECTIONS = [(-1, 0), (-2, 1), (-1, 1), (-1, 2), (0, 1), (1, 2), (1, 1), (2, 1),
               (1, 0), (2, -1), (1, -1), (1, -2), (0, -1), (-1, -2), (-1, -1), (-2, -1)]
_DY = np.array([d[0] for d in _DIRECTIONS], np.int64)
_DX = np.array([d[1] for d in _DIRECTIONS], np.int64)

# 22.5°'lik dönüş adımı başına maliyet (M₺): kurp genişletme, hız kaybı, emniyet.
# 5 adım (112°) ve üzeri tek hücrede dönülemez.
_TURN_COST = np.array([0.0, 0.4, 1.6, 6.0, 20.0])

ROAD_THRESHOLD = 0.25


@dataclass
class CostParams:
    """Profil ve strateji tercihlerinin maliyet modeline etkisi."""
    user_cost: float = 0.5     # taşıt işletme giderinin ağırlığı (yüksek → kısa rota)
    risk: float = 1.0          # doğal risk ağırlığı
    settlement: float = 1.0    # yerleşimden kaçınma
    tunnel: float = 1.0        # tünel/derin yarma isteksizliği
    environment: float = 1.0   # orman, tarım, su


PROFILES = {
    "balanced": CostParams(),
    "economic": CostParams(user_cost=0.2, risk=0.7),
    "safest": CostParams(user_cost=0.35, risk=3.0, settlement=1.3, tunnel=1.2),
    "shortest": CostParams(user_cost=1.2, risk=0.4, settlement=0.7, tunnel=0.8),
}


def build_cost_grid(layers, weights, elevation=None):
    """Katmanların ağırlıklı ortalaması: 0.05–1 arası göreli risk ızgarası."""
    use = {k: w for k, w in weights.items() if k in layers and k != "elevation" and w > 0}
    if not use:
        return np.full(next(iter(layers.values())).shape, 0.5)
    tot = sum(use.values())
    return np.clip(sum(layers[k] * (w / tot) for k, w in use.items()), 0.05, 1.0)


def voc_km(road_class, aadt):
    """Taşıt işletme giderinin 20 yıllık bugünkü değeri (M₺/km)."""
    per_vkm = sum(AASHTO_USER_COSTS[U.VOC_PROFILE.get(road_class, "primary")].values())
    return per_vkm * aadt * 365 / 1e6 * U.annuity()


def cost_rasters(layers, weights, road_class, lanes, params):
    """(yeni yol, mevcut yol üzeri, yol maskesi, engel maskesi) — maliyetler M₺/km."""
    std = ROAD_CLASSES[road_class]
    lf, W = lanes / 2.0, std["platform_width"]
    shape = layers["elevation"].shape
    zero = np.zeros(shape)
    get = lambda k: layers.get(k, zero)
    risk = build_cost_grid({k: layers[k] for k in weights if k in layers and k != "slope"},
                           {k: w for k, w in weights.items() if k != "slope"})
    settle, water = get("settlement"), get("water_mask") > 0
    env = 0.6 * get("vegetation") + 0.4 * get("landcover")

    maint = (U.ROUTINE_MAINT_KM + U.PERIODIC_MAINT_KM) * U.annuity()
    fixed = ((U.PAVEMENT_KM + U.SIGNAGE_KM) * lf + U.BASE_KM * W / 11
             + U.DRAINAGE_KM + U.GEOTECH_KM + U.PERMIT_KM)
    # Yamaçta yarım dolgu-yarım yarma kesit alanı ≈ W²·s/8; şev açıldıkça büyür.
    s = layers["slope"] * 0.45 if "slope" in layers else zero
    area = W ** 2 * s / (8 * np.maximum(0.15, 1 - 1.5 * s)) + 0.5 * W
    earth = area * (U.CUT_M3 + U.FILL_M3) / 2 / 1000
    corridor_ha = (W + 15) / 10.0                      # km başına kamulaştırma alanı
    land = corridor_ha * (U.LAND_RURAL_HA + settle ** 1.5 * U.LAND_URBAN_HA * params.settlement)
    # Yerleşimden geçişin sosyal maliyeti: "bina yıkılmasın" önceliği
    social = 250.0 * settle * params.settlement
    risky = 60.0 * risk * params.risk + 15.0 * env * params.environment

    new = fixed + earth + land + social + risky + maint
    bridge = U.BRIDGE_KM * lf
    new = np.where(water, fixed + bridge + risky + maint, new)
    sea = get("sea_mask") > 0
    new = np.where(sea, new + 4 * bridge, new)

    # Mevcut koridor: üstyapı yenileme + kısmi genişletme; arsa büyük ölçüde kamuya ait.
    road = U.REHAB_KM * lf + 0.15 * (fixed + earth + land) + 0.25 * social + 0.5 * risky + maint
    on_road = get("road_network") > ROAD_THRESHOLD
    # Yola paralel akan dere yol şeridine taşabilir; mevcut köprü yoksa geçiş yeni köprüdür.
    on_road &= ~water | (get("bridge_mask") > 0)
    blocked = get("restricted") > 0.5
    return new, road, on_road, blocked


@njit(nogil=True, cache=True)
def _astar(new, road, on_road, blocked, elev, sy, sx, ey, ex, cy, cx,
           gmax, voc, tunnel, kx, turn_cost, junction, DY, DX, free_r2):
    R, C = new.shape
    n_state = R * C * 17
    g = np.full(n_state, np.inf, np.float32)
    par = np.full(n_state, -1, np.int32)
    done = np.zeros(n_state, np.bool_)
    lo = np.inf
    for y in range(R):
        for x in range(C):
            v = road[y, x] if on_road[y, x] and road[y, x] < new[y, x] else new[y, x]
            if v < lo:
                lo = v
    hk = (lo + voc) / 1000.0
    s0 = (sy * C + sx) * 17 + 16
    g[s0] = 0.0
    heap = [(0.0, s0)]
    dist = np.empty(16)
    for d in range(16):
        dist[d] = math.hypot(DY[d] * cy, DX[d] * cx)
    goal = -1
    while heap:
        _, st = heapq.heappop(heap)
        if done[st]:
            continue
        done[st] = True
        d0 = st % 17
        cell = st // 17
        y, x = cell // C, cell % C
        if y == ey and x == ex:
            goal = st
            break
        here = on_road[y, x]
        for d in range(16):
            turn = 0
            if d0 != 16:
                turn = abs(d - d0)
                if turn > 8:
                    turn = 16 - turn
                if turn > 4:
                    continue
            ny, nx = y + DY[d], x + DX[d]
            if ny < 0 or ny >= R or nx < 0 or nx >= C:
                continue
            ns = (ny * C + nx) * 17 + d
            if done[ns] or blocked[ny, nx]:
                continue
            on = here and on_road[ny, nx]
            c = road[ny, nx] if on else new[ny, nx]
            if DY[d] * DY[d] + DX[d] * DX[d] > 2:
                # At hareketi iki ara hücreye değer; ikisi de denetlenir.
                ay, ax = y + int(DY[d] / 2), x + int(DX[d] / 2)
                by, bx = ny - int(DY[d] / 2), nx - int(DX[d] / 2)
                if blocked[ay, ax] or blocked[by, bx]:
                    continue
                if on and not (on_road[ay, ax] or on_road[by, bx]):
                    on = False
                    c = new[ny, nx]
                m = 0.5 * (road[ay, ax] + road[by, bx]) if on else 0.5 * (new[ay, ax] + new[by, bx])
                c = 0.5 * (c + m)
            L = dist[d]
            gr = abs(elev[ny, nx] - elev[y, x]) / L
            v = voc * (1.0 + 8.0 * (min(gr, gmax) - 0.03)) if gr > 0.03 else voc
            if gr > gmax:
                r = (gr - gmax) / gmax
                ex_c = kx * (40.0 * r + 80.0 * r * r)
                if ex_c > tunnel:
                    ex_c = tunnel
                c += 0.5 * ex_c if on else ex_c
            step = (c + v) * L / 1000.0
            step += turn_cost[turn] * (0.4 if on else 1.0)
            if here != on_road[ny, nx]:
                d1 = (ny - sy) ** 2 + (nx - sx) ** 2
                d2 = (ny - ey) ** 2 + (nx - ex) ** 2
                if d1 > free_r2 and d2 > free_r2:
                    step += junction
            ng = g[st] + step
            if ng < g[ns]:
                g[ns] = ng
                par[ns] = st
                h = math.hypot((ny - ey) * cy, (nx - ex) * cx) * hk
                heapq.heappush(heap, (ng + h, ns))
    out = []
    st = goal
    while st >= 0:
        out.append((st // 17) // C * C + (st // 17) % C)
        st = par[st]
    return out, (g[goal] if goal >= 0 else np.float32(np.inf))


def _clear_endpoints(blocked, pts, radius=3):
    """Uç nokta yasak alanın içindeyse yakın çevresi açılır (kullanıcı oradan başlamak istiyor)."""
    b = blocked.copy()
    for y, x in pts:
        if b[y, x]:
            b[max(0, y - radius):y + radius + 1, max(0, x - radius):x + radius + 1] = False
    return b


def search(new, road, on_road, blocked, elev, start, end, cy, cx,
           road_class="devlet_yolu_2", gmax=0.08, voc=100.0, lanes=2, tunnel_factor=1.0, strict=False):
    """Tek çözünürlükte arama. Döner: ([(satır, sütun)…] veya None, toplam maliyet)."""
    start, end = tuple(map(int, start)), tuple(map(int, end))
    if start == end:
        return None, 0.0
    b = _clear_endpoints(np.asarray(blocked, bool), (start, end))
    f = lambda a: np.ascontiguousarray(a, dtype=np.float64)
    cells, cost = _astar(f(new), f(road), np.ascontiguousarray(on_road, dtype=np.bool_), b, f(elev),
                         *start, *end, float(cy), float(cx), float(gmax), float(voc),
                         1e9 if strict else U.TUNNEL_KM * lanes / 2 * tunnel_factor,
                         3.0 if strict else 1.0, _TURN_COST,
                         U.INTERCHANGE.get(road_class, 12.0) * 0.5, _DY, _DX,
                         int((600 / max(cy, cx)) ** 2) + 4)
    if not cells:
        return None, float("inf")
    C = new.shape[1]
    return [(c // C, c % C) for c in reversed(cells)], float(cost)


def _pool(a, k, how):
    h, w = a.shape
    H, W = -(-h // k), -(-w // k)
    a = np.pad(a, ((0, H * k - h), (0, W * k - w)), mode="edge").reshape(H, k, W, k)
    return getattr(a, how)(axis=(1, 3))


def find_corridor(layers, weights, start, end, cell_y, cell_x, road_class="devlet_yolu_2",
                  lanes=2, aadt=5000, gmax=0.08, mode="brownfield", params=None, factor=3,
                  strict=False):
    """
    Kaba arama → çevresindeki bantta ince arama. Bantta yol yoksa tüm gridde arar.
    mode="greenfield" mevcut yolların maliyet avantajını kapatır.
    strict=True: eğim aşımı tünel bedeliyle sınırlanmaz. Uzun süren tırmanışta tünel de
    çözüm değildir (o da aynı eğim sınırına tabidir); hat uzatılarak yükselmek gerekir.
    """
    p = params or CostParams()
    new, road, on_road, blocked = cost_rasters(layers, weights, road_class, lanes, p)
    if mode == "greenfield":
        on_road = np.zeros_like(on_road)
    # Eğim kararı ~100 m ölçeğindeki araziye göre verilir; piksel gürültüsüne değil.
    elev = gaussian_filter(layers["elevation"], 60 / math.sqrt(cell_y * cell_x))
    kw = dict(road_class=road_class, gmax=gmax, voc=voc_km(road_class, aadt) * p.user_cost,
              lanes=lanes, tunnel_factor=p.tunnel, strict=strict)
    if min(new.shape) >= 200 and factor > 1:
        k = factor
        roadmin = _pool(np.where(on_road, road, np.inf), k, "min")
        c_on = np.isfinite(roadmin)
        c_new = _pool(new + 300.0 * blocked, k, "mean")
        coarse, _ = search(c_new, np.where(c_on, roadmin, c_new), c_on,
                           _pool(blocked.astype(float), k, "mean") > 0.7, _pool(elev, k, "mean"),
                           (start[0] // k, start[1] // k), (end[0] // k, end[1] // k),
                           cell_y * k, cell_x * k, **kw)
        if coarse:
            band = np.zeros(new.shape, bool)
            for y, x in coarse:
                band[min(y * k + k // 2, band.shape[0] - 1), min(x * k + k // 2, band.shape[1] - 1)] = True
            band = maximum_filter(band, size=2 * max(8, 5 * k) + 1)
            path, cost = search(new, road, on_road, blocked | ~band, elev, start, end,
                                cell_y, cell_x, **kw)
            if path:
                return path, cost
    return search(new, road, on_road, blocked, elev, start, end, cell_y, cell_x, **kw)


def find_path(cost_grid, start, end, elevation=None, road_network=None,
              road_class="devlet_yolu_2", strategy_mode="brownfield", restricted_grid=None,
              cell_size_y=100.0, cell_size_x=100.0, aadt=5000, max_grade=0.08):
    """Yalnızca risk ızgarasıyla çalışan sade arayüz (test ve betikler için)."""
    risk = np.asarray(cost_grid, float)
    new = 40.0 + 150.0 * risk
    on = np.zeros(risk.shape, bool)
    if road_network is not None and strategy_mode != "greenfield":
        on = road_network > ROAD_THRESHOLD
    path, _ = search(new, 12.0 + 40.0 * risk, on,
                     np.zeros(risk.shape, bool) if restricted_grid is None else restricted_grid > 0.5,
                     np.zeros(risk.shape) if elevation is None else elevation, start, end,
                     cell_size_y, cell_size_x, road_class=road_class, gmax=max_grade,
                     voc=voc_km(road_class, aadt) * 0.5)
    return path
