"""
GeoPath Engine — Koridor Bulucu
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
İki aşamalı A* (Numba JIT):

1. Kaba arama, üç boyutlu: durum = (satır, sütun, YOL KOTU, açık yol/tünel). Yarma, dolgu,
   viyadük ve tünel bedeli yolun kotundan hesaplanır; plato altından geçen tünelin bütün
   uzunluğu, tırmanışı uzatmanın kazancı ve eğim sınırı aramanın içindedir.
2. İnce arama, yön durumlu: kaba koridorun çevresindeki bantta, 1. aşamanın kotuna göre
   metre ölçekli maliyetle. 16 yön (8 komşu + 8 at hareketi, ~22.5°).

Mevcut yollar ızgarayla değil gerçek yol ağıyla (engine.roadnet) temsil edilir. İki aşamada da
arama araziden yol düğümüne girebilir, ağ boyunca ilerler ve herhangi bir düğümden yeni bağlantı
yolu açarak çıkabilir. Üst üste geçen ama bağlı olmayan yollar arasında geçiş yoktur.

Her hareketin maliyeti M₺ cinsinden yaşam döngüsü maliyetidir:
    inşaat + toprak işi/tünel + kamulaştırma + risk + bakım + taşıt işletme gideri
Fiyatlar engine.unit_prices'tan gelir. Mevcut yola girmek/çıkmak bir kavşak bedelidir; yolun
üzerinde gitmek yalnızca yenileme ve sınıfına göre genişletme bedelidir.
"""
import heapq
import math
from dataclasses import dataclass

import numpy as np
from numba import njit
from scipy.ndimage import gaussian_filter
from scipy.spatial import cKDTree

from engine import unit_prices as U
from engine.kgm_standards import ROAD_CLASSES
from engine.lcca import AASHTO_USER_COSTS
from engine.profile import MAX_CUT, TUNNEL_COVER, TUNNEL_GRADE, open_cost
from engine.roadnet import upgrade_share

_DIRECTIONS = [(-1, 0), (-2, 1), (-1, 1), (-1, 2), (0, 1), (1, 2), (1, 1), (2, 1),
               (1, 0), (2, -1), (1, -1), (1, -2), (0, -1), (-1, -2), (-1, -1), (-2, -1)]
_DY = np.array([d[0] for d in _DIRECTIONS], np.int64)
_DX = np.array([d[1] for d in _DIRECTIONS], np.int64)

# 22.5°'lik dönüş adımı başına maliyet (M₺): kurp genişletme, hız kaybı, emniyet.
# 5 adım (112°) ve üzeri tek hücrede dönülemez.
_TURN_COST = np.array([0.0, 0.4, 1.6, 6.0, 20.0])

MAJOR_SIGNAL = 0.65     # kesişince kavşak gerektiren yol sınıfı eşiği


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
    """Yeni yol maliyeti (M₺/km), mevcut yol maliyetinin bileşenleri ve engel maskesi."""
    std = ROAD_CLASSES[road_class]
    lf, W = lanes / 2.0, std["platform_width"]
    zero = np.zeros(layers["elevation"].shape)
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
    new = np.where(get("sea_mask") > 0, new + 4 * bridge, new)
    # Mevcut yol = üstyapı yenileme + sınıfına göre genişletme payı × yeni iş
    keep = U.REHAB_KM * lf + 0.25 * social + 0.5 * risky + maint
    return new, keep, fixed + earth + 0.5 * land, get("restricted") > 0.5


@dataclass
class Roads:
    """Aramanın kullandığı yol ağı: düğüm hücreleri, komşuluk (CSR) ve düğüm maliyetleri."""
    rc: np.ndarray            # (N, 2) kesirli satır, sütun
    ptr: np.ndarray
    nbr: np.ndarray
    length: np.ndarray
    signal: np.ndarray

    @classmethod
    def empty(cls):
        return cls(np.zeros((0, 2)), np.zeros(1, np.int32), np.zeros(0, np.int32), np.zeros(0), np.zeros(0))

    @classmethod
    def from_graph(cls, graph, rc):
        a = (graph.adj + graph.adj.T).tocsr() if graph.adj.nnz else graph.adj
        return cls(np.asarray(rc, float).reshape(-1, 2), a.indptr.astype(np.int32), a.indices.astype(np.int32),
                   a.data.astype(float), graph.signal)


def _by_cell(cells, n_cells):
    """Hücre → içindeki düğümler (CSR). Hücresi −1 olan düğüm ağa kapalıdır."""
    order = np.argsort(cells, kind="stable")
    order = order[cells[order] >= 0]
    ptr = np.zeros(n_cells + 1, np.int64)
    np.add.at(ptr, cells[order] + 1, 1)
    return np.cumsum(ptr).astype(np.int32), order.astype(np.int32)


@njit(nogil=True, cache=True)
def _astar(cost, blocked, major, elev, sy, sx, ey, ex, cy, cx, gmax, voc, turn_cost, junction, cross,
           DY, DX, free_r2, nptr, nbr, nlen, ncost, ncell, cptr, cnode, grade_cost):
    """
    cost, ncost: arazi hücresi ve yol düğümü maliyeti (M₺/km, taşıt gideri hariç).
    Durumlar: R·C·17 arazi durumu (son yön = 16: yönsüz), ardından yol düğümleri.
    """
    R, C = cost.shape
    S = R * C * 17
    N = len(ncost)
    g = np.full(S + N, np.inf, np.float32)
    par = np.full(S + N, -1, np.int32)
    done = np.zeros(S + N, np.bool_)
    lo = np.inf
    for y in range(R):
        for x in range(C):
            if cost[y, x] < lo:
                lo = cost[y, x]
    for i in range(N):
        if ncost[i] < lo:
            lo = ncost[i]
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
        cell = ncell[st - S] if st >= S else st // 17
        y, x = cell // C, cell % C
        if y == ey and x == ex:
            goal = st
            break
        near = min((y - sy) ** 2 + (x - sx) ** 2, (y - ey) ** 2 + (x - ex) ** 2) <= free_r2
        ramp = 0.0 if near else junction
        if st >= S:
            i = st - S
            for e in range(nptr[i], nptr[i + 1]):
                j = nbr[e]
                nc = ncell[j]
                if nc < 0 or done[S + j]:
                    continue
                ny, nx = nc // C, nc % C
                ng = g[st] + (0.5 * (ncost[i] + ncost[j]) + voc) * nlen[e] / 1000.0
                if ng < g[S + j]:
                    g[S + j] = ng
                    par[S + j] = st
                    heapq.heappush(heap, (ng + hk * max(0.0, math.hypot((ny - ey) * cy, (nx - ex) * cx) - cy - cx),
                                          S + j))
            ns = cell * 17 + 16
            if not blocked[y, x] and g[st] + ramp < g[ns]:
                g[ns] = g[st] + ramp
                par[ns] = st
                heapq.heappush(heap, (g[ns] + hk * math.hypot((y - ey) * cy, (x - ex) * cx), ns))
            continue
        d0 = st % 17
        for e in range(cptr[cell], cptr[cell + 1]):
            j = S + cnode[e]
            if not done[j] and g[st] + ramp < g[j]:
                g[j] = g[st] + ramp
                par[j] = st
                heapq.heappush(heap, (g[j] + hk * max(0.0, math.hypot((y - ey) * cy, (x - ex) * cx) - cy - cx), j))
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
            # Bedel iki uç hücrenin ortalamasıdır: A→B ile B→A aynı maliyeti verir.
            c = 0.5 * (cost[y, x] + cost[ny, nx])
            hit = major[ny, nx]
            if DY[d] * DY[d] + DX[d] * DX[d] > 2:
                # At hareketi iki ara hücreye değer; ikisi de denetlenir.
                ay, ax = y + int(DY[d] / 2), x + int(DX[d] / 2)
                by, bx = ny - int(DY[d] / 2), nx - int(DX[d] / 2)
                if blocked[ay, ax] or blocked[by, bx]:
                    continue
                c = 0.5 * c + 0.25 * (cost[ay, ax] + cost[by, bx])
                hit = hit or major[ay, ax] or major[by, bx]
            elif DY[d] != 0 and DX[d] != 0:
                # Çapraz adım, köşeden değen iki hücrenin (akarsu, yasak bölge) arasından sızamaz.
                if blocked[y, nx] and blocked[ny, x]:
                    continue
                c = max(c, min(cost[y, nx], cost[ny, x]))
                hit = hit or (major[y, nx] and major[ny, x])
            L = dist[d]
            v = voc
            if grade_cost > 0:
                gr = abs(elev[ny, nx] - elev[y, x]) / L
                if gr > 0.03:
                    v = voc * (1.0 + 8.0 * (min(gr, gmax) - 0.03))
                if gr > gmax:
                    r = (gr - gmax) / gmax
                    c += min(40.0 * r + 80.0 * r * r, grade_cost)
            step = (c + v) * L / 1000.0 + turn_cost[turn]
            if hit and not major[y, x] and not near:
                step += cross
            ng = g[st] + step
            if ng < g[ns]:
                g[ns] = ng
                par[ns] = st
                heapq.heappush(heap, (ng + hk * math.hypot((ny - ey) * cy, (nx - ex) * cx), ns))
    out = []
    st = goal
    while st >= 0:
        out.append(R * C + st - S if st >= S else st // 17)
        st = par[st]
    return out, (g[goal] if goal >= 0 else np.float32(np.inf))


def _clear_endpoints(blocked, pts, radius=3):
    """Uç nokta yasak alanın içindeyse yakın çevresi açılır (kullanıcı oradan başlamak istiyor)."""
    b = np.array(blocked, bool)
    for y, x in pts:
        if b[y, x]:
            b[max(0, y - radius):y + radius + 1, max(0, x - radius):x + radius + 1] = False
    return b


def search(cost, blocked, start, end, cy, cx, elev=None, major=None, roads=None, ncost=None, node_ok=None,
           road_class="devlet_yolu_2", gmax=0.08, voc=100.0, lanes=2, ramp=0.5):
    """
    İnce arama. elev verilirse arazi eğimi maliyete katılır (kot planı yoksa).
    Döner: ([hücre no veya R·C + düğüm no…] veya None, maliyet)
    """
    R, C = cost.shape
    start, end = tuple(map(int, start)), tuple(map(int, end))
    if start == end:
        return None, 0.0
    b = _clear_endpoints(blocked, (start, end))
    f = lambda a: np.ascontiguousarray(a, dtype=np.float64)
    roads = roads or Roads.empty()
    cells = _node_cells(roads.rc, R, C, node_ok)
    cptr, cnode = _by_cell(cells, R * C)
    inter = U.INTERCHANGE.get(road_class, 12.0)
    out, total = _astar(f(cost), np.ascontiguousarray(b), np.zeros((R, C), np.bool_) if major is None else
                        np.ascontiguousarray(major, dtype=np.bool_), f(cost if elev is None else elev), *start, *end,
                        float(cy), float(cx), float(gmax), float(voc), _TURN_COST, inter * ramp, inter,
                        _DY, _DX, int((600 / max(cy, cx)) ** 2) + 4, roads.ptr, roads.nbr, roads.length,
                        np.zeros(0) if ncost is None else f(ncost), cells, cptr, cnode,
                        0.0 if elev is None else U.TUNNEL_KM * lanes / 2)
    return (out[::-1], float(total)) if out else (None, float("inf"))


def _node_cells(rc, R, C, ok=None):
    r = np.round(rc).astype(np.int64).reshape(-1, 2)
    good = (r[:, 0] >= 0) & (r[:, 0] < R) & (r[:, 1] >= 0) & (r[:, 1] < C)
    if ok is not None:
        good &= ok
    return np.where(good, r[:, 0] * C + r[:, 1], -1)


def _pool(a, k, how):
    h, w = a.shape
    H, W = -(-h // k), -(-w // k)
    a = np.pad(a, ((0, H * k - h), (0, W * k - w)), mode="edge").reshape(H, k, W, k)
    return getattr(a, how)(axis=(1, 3))


# ── Üç boyutlu kaba arama ────────────────────────────────────────────────

@njit(nogil=True, cache=True)
def _astar3(base, tbase, blocked, major, elev, sy, sx, ey, ex, cy, cx, z0, dz, nz, tab, h0,
            cover, gmax, gtun, voc, ct, junction, cross, portal, turn_cost, DY, DX,
            nptr, nbr, nlen, ncost, ncell, nz_el, cptr, cnode, free_r2):
    """
    tab[i]: h = h0 + i·dz kot farkının açık kesit bedeli (M₺/km). Kip 0 açık yol, 1 tünel.
    Durumlar: hücre·kot·kip, ardından yol düğümleri (kotu arazidir).
    """
    R, C = base.shape
    S = R * C * nz * 2
    N = len(ncost)
    g = np.full(S + N, np.inf, np.float32)
    par = np.full(S + N, -1, np.int32)
    done = np.zeros(S + N, np.bool_)
    lo = tbase + ct
    for y in range(R):
        for x in range(C):
            lo = min(lo, base[y, x])
    for i in range(N):
        lo = min(lo, ncost[i])
    hk = (lo + voc) / 1000.0
    nt = len(tab)
    dist = np.empty(16)
    for d in range(16):
        dist[d] = math.hypot(DY[d] * cy, DX[d] * cx)
    slack = cy + cx
    s0 = ((sy * C + sx) * nz + int(round((elev[sy, sx] - z0) / dz))) * 2
    ge = int(round((elev[ey, ex] - z0) / dz))
    g[s0] = 0.0
    heap = [(0.0, s0)]
    goal = -1
    while heap:
        _, st = heapq.heappop(heap)
        if done[st]:
            continue
        done[st] = True
        road = st >= S
        q0, k = 0, 0
        if road:
            cell = ncell[st - S]
        else:
            q0 = st % 2
            k = (st // 2) % nz
            cell = st // 2 // nz
        y, x = cell // C, cell % C
        if y == ey and x == ex and (road or (abs(k - ge) <= 1 and q0 == 0)):
            goal = st
            break
        near = min((y - sy) ** 2 + (x - sx) ** 2, (y - ey) ** 2 + (x - ex) ** 2) <= free_r2
        ramp = 0.0 if near else junction
        if road:
            i = st - S
            for e in range(nptr[i], nptr[i + 1]):
                j = nbr[e]
                nc = ncell[j]
                if nc < 0 or done[S + j]:
                    continue
                ny, nx = nc // C, nc % C
                ng = g[st] + (0.5 * (ncost[i] + ncost[j]) + voc) * nlen[e] / 1000.0
                if ng < g[S + j]:
                    g[S + j] = ng
                    par[S + j] = st
                    heapq.heappush(heap, (ng + hk * max(0.0, math.hypot((ny - ey) * cy, (nx - ex) * cx) - slack), S + j))
            k = int(round((nz_el[i] - z0) / dz))
            ns = (cell * nz + k) * 2
            if 0 <= k < nz and not blocked[y, x] and g[st] + ramp < g[ns]:
                g[ns] = g[st] + ramp
                par[ns] = st
                heapq.heappush(heap, (g[ns] + hk * math.hypot((y - ey) * cy, (x - ex) * cx), ns))
            continue
        if q0 == 0:
            for e in range(cptr[cell], cptr[cell + 1]):
                j = cnode[e]
                # Yola bağlanırken kot tutmalı; fark kısa rampayla kapanabilecek kadar olabilir.
                if done[S + j] or abs(z0 + k * dz - nz_el[j]) > max(8.0, dz):
                    continue
                if g[st] + ramp < g[S + j]:
                    g[S + j] = g[st] + ramp
                    par[S + j] = st
                    heapq.heappush(heap, (g[S + j] + hk * max(0.0, math.hypot((y - ey) * cy, (x - ex) * cx) - slack),
                                          S + j))
        d0 = -1
        if par[st] >= 0 and par[st] < S:
            pc = par[st] // 2 // nz
            vy, vx = y - pc // C, x - pc % C
            for d in range(16):
                if DY[d] == vy and DX[d] == vx:
                    d0 = d
        for d in range(16):
            turn = 0
            if d0 >= 0:
                turn = abs(d - d0)
                if turn > 8:
                    turn = 16 - turn
                if turn > 4:
                    continue
            ny, nx = y + DY[d], x + DX[d]
            if ny < 0 or ny >= R or nx < 0 or nx >= C:
                continue
            L = dist[d]
            knight = DY[d] * DY[d] + DX[d] * DX[d] > 2
            ay, ax = y + int(DY[d] / 2), x + int(DX[d] / 2)
            by, bx = ny - int(DY[d] / 2), nx - int(DX[d] / 2)
            wall = blocked[ny, nx] or (knight and (blocked[ay, ax] or blocked[by, bx])) or \
                (not knight and DY[d] != 0 and DX[d] != 0 and blocked[y, nx] and blocked[ny, x])
            ez = elev[ny, nx]
            b0 = 0.5 * (base[y, x] + base[ny, nx])
            em = ez
            if knight:
                b0 = 0.5 * b0 + 0.25 * (base[ay, ax] + base[by, bx])
                em = 0.5 * (elev[ay, ax] + elev[by, bx])
            for q in range(2):
                if wall:                               # yasak alanın altından tünel de geçirilmez
                    continue
                m = int((gtun if (q or q0) else gmax) * L / dz + 1e-6)
                for dk in range(-m, m + 1):
                    nk = k + dk
                    if nk < 0 or nk >= nz:
                        continue
                    ns = ((ny * C + nx) * nz + nk) * 2 + q
                    if done[ns]:
                        continue
                    z = z0 + nk * dz
                    gr = abs(dk) * dz / L
                    v = voc
                    if gr > 0.03:
                        v = voc * (1.0 + 8.0 * (gr - 0.03))
                    if q:
                        if z - ez > -cover:
                            continue
                        c = tbase + ct
                        if gr > 0.03:
                            c += ct * 6.0 * (gr - 0.03)
                    else:
                        i = int(round((z - ez - h0) / dz))
                        if i < 0 or i >= nt:
                            continue
                        t = tab[i]
                        if knight:                     # adımın ortasındaki arazi de kesilir/doldurulur
                            i = int(round((z - 0.5 * dk * dz - em - h0) / dz))
                            if i < 0 or i >= nt:
                                continue
                            t = 0.5 * (t + tab[i])
                        c = b0 + t
                    step = (c + v) * L / 1000.0 + turn_cost[turn]
                    if q != q0:
                        step += portal
                    if q == 0 and major[ny, nx] and not major[y, x] and not near:
                        step += cross
                    ng = g[st] + step
                    if ng < g[ns]:
                        g[ns] = ng
                        par[ns] = st
                        heapq.heappush(heap, (ng + hk * math.hypot((ny - ey) * cy, (nx - ex) * cx), ns))
    out = []
    st = goal
    while st >= 0:
        out.append(st)
        st = par[st]
    return out


@dataclass
class Plan:
    """Koridor: parçalar [(yol_mu, (N, 2) kesirli satır-sütun)] ve tasarımın maliyet alanı."""
    parts: list
    cost: float
    field: np.ndarray          # yeni yol, M₺/km; planlanan kota göre toprak işi/tünel dahil


def plan_corridor(layers, weights, start, end, cell_y, cell_x, road_class="devlet_yolu_2", lanes=2,
                  aadt=5000, gmax=0.08, mode="brownfield", params=None, roads=None):
    """
    Üç boyutlu kaba arama → kot planı → ince arama. Geçiş yoksa None döner.
    mode: "existing" mevcut yola en çok bağlı kalır, "brownfield" ikisini maliyete göre
    birleştirir, "greenfield" mevcut yolları kullanmaz.
    """
    p = params or CostParams()
    W = ROAD_CLASSES[road_class]["platform_width"]
    lf = lanes / 2
    new, keep, work, blocked = cost_rasters(layers, weights, road_class, lanes, p)
    avoid, ramp = (2.5, 0.25) if mode == "existing" else (1.0, 0.5)
    new = new * avoid
    voc = voc_km(road_class, aadt) * p.user_cost
    elev = gaussian_filter(layers["elevation"], 60 / math.sqrt(cell_y * cell_x))
    R, C = new.shape
    f = lambda q: np.ascontiguousarray(q, dtype=np.float64)
    major = layers.get("road_network", np.zeros((R, C))) >= MAJOR_SIGNAL
    if mode == "greenfield" or roads is None or not len(roads.rc):
        roads = Roads.empty()
    # Düğüm maliyeti: kendi hücresinin koşulları, kendi sınıfının genişletme payı
    r, c = np.clip(np.round(roads.rc).astype(int), 0, [R - 1, C - 1]).T.reshape(2, -1)
    up = upgrade_share(roads.signal)
    ncost = keep[r, c] + up * work[r, c]
    nelev = elev[r, c]
    steep = np.zeros(len(r))
    if len(roads.nbr):
        # Yolun boyuna eğimi: kotlar yol boyunca ~150 m yumuşatılır, piksel gürültüsü eğim sayılmaz.
        a, deg = np.repeat(np.arange(len(r)), np.diff(roads.ptr)), np.maximum(1, np.diff(roads.ptr))
        for _ in range(12):
            nelev = 0.5 * nelev + 0.5 * np.bincount(a, nelev[roads.nbr], len(r)) / deg
        steep = np.bincount(a, np.abs(nelev[a] - nelev[roads.nbr]) / np.maximum(roads.length, 1), len(r)) / deg
        over = np.maximum(0, steep - gmax) / gmax
        ncost = ncost + voc * 8 * np.maximum(0, np.minimum(steep, gmax) - 0.03) + 400.0 * over
    # Askerî/kampüs içi küçük yollar halka açık sayılmaz; ana yollar açıktır.
    # Eğim sınırını belirgin aşan yol kullanılamaz: orada yeni bağlantı yolu açılmalıdır.
    node_ok = ~(blocked[r, c] & (roads.signal < 0.5)) & (steep <= 1.15 * gmax)
    blocked = _clear_endpoints(blocked, (start, end))

    k = max(1, int(math.ceil(max(R, C) / 150)))
    if min(R, C) / k < 12:
        k = 1
    base_c, elev_c = _pool(new + 300.0 * blocked, k, "mean"), _pool(elev, k, "mean")
    bl_c = _pool(blocked.astype(float), k, "mean") > 0.7
    RC, CC = base_c.shape
    a, b = (start[0] // k, start[1] // k), (end[0] // k, end[1] // k)
    if a == b:
        return None
    elev_c[a], elev_c[b] = elev[tuple(start)], elev[tuple(end)]
    bl_c[a] = bl_c[b] = False
    cy, cx = cell_y * k, cell_x * k
    zlo, zhi = float(elev.min()) - 15, float(elev.max()) + 45
    dz = max(gmax * min(cy, cx) / 2, (zhi - zlo) / 260)
    nz = int((zhi - zlo) / dz) + 2
    hs = np.arange(-round(MAX_CUT / dz) * dz, 75, dz)
    # Kot dz adımlarıyla aranır; gerçek tasarım adımın içinde en ucuz kotu seçebilir.
    tab = open_cost(np.sign(hs) * np.maximum(np.abs(hs) - dz / 2, 0), W, lanes) * avoid
    tbase = ((U.PAVEMENT_KM + U.SIGNAGE_KM) * lf + U.BASE_KM * W / 11 + U.GEOTECH_KM
             + (U.ROUTINE_MAINT_KM + U.PERIODIC_MAINT_KM) * U.annuity()) * avoid
    ct = U.TUNNEL_KM * lf * p.tunnel * avoid
    inter = U.INTERCHANGE.get(road_class, 12.0)
    cells = _node_cells(np.floor(np.round(roads.rc) / k), RC, CC, node_ok)
    cptr, cnode = _by_cell(cells, RC * CC)
    out = _astar3(f(base_c), tbase, bl_c, _pool(major, k, "max"), f(elev_c), int(a[0]), int(a[1]), int(b[0]),
                  int(b[1]), float(cy), float(cx), zlo, float(dz), nz, f(tab),
                  float(hs[0]), TUNNEL_COVER, float(gmax), min(float(gmax), TUNNEL_GRADE), float(voc), float(ct),
                  inter * ramp, inter, 0.03 * ct + 2.0, _TURN_COST, _DY, _DX, roads.ptr, roads.nbr, roads.length,
                  f(ncost), cells, f(nelev), cptr, cnode, int((600 / max(cy, cx)) ** 2) + 2)
    if not out:
        return None
    st = np.array(out[::-1])
    S = RC * CC * nz * 2
    isr = st >= S
    g = np.where(isr, 0, st)
    cell = g // 2 // nz
    yx = np.column_stack([cell // CC, cell % CC]) * k + (k - 1) / 2.0
    z, q = zlo + ((g // 2) % nz) * dz, (g % 2).astype(float)
    n = st[isr] - S
    yx[isr], z[isr], q[isr] = roads.rc[n], nelev[n], 0
    yx[0], yx[-1] = start, end
    # Kot planı: her hücre, koridorun kendisine en yakın noktasındaki yol kotunu hedefler.
    sta = np.concatenate([[0], np.cumsum(np.hypot(np.diff(yx[:, 0]) * cell_y, np.diff(yx[:, 1]) * cell_x))])
    t = np.linspace(0, sta[-1], max(2, int(sta[-1] / min(cell_y, cell_x))))
    Y, X, Z, T = (np.interp(t, sta, v) for v in (yx[:, 0], yx[:, 1], z, q))
    gy, gx = np.mgrid[:R, :C]
    d, i = cKDTree(np.column_stack([Y * cell_y, X * cell_x])).query(
        np.column_stack([gy.ravel() * cell_y, gx.ravel() * cell_x]))
    i, d = i.reshape(R, C), d.reshape(R, C)
    h = Z[i] - elev
    tun = (T[i] > 0.5) & (h < -TUNNEL_COVER)
    earth = np.minimum(open_cost(np.clip(h, -MAX_CUT, None), W, lanes) * avoid, ct + 200)
    full = np.where(tun, tbase + ct, new + earth)
    wall = blocked
    band = d < max(6, 3 * k) * max(cell_y, cell_x)
    path, cost = search(full, wall | ~band, start, end, cell_y, cell_x, major=major & ~tun, roads=roads,
                        ncost=ncost, node_ok=node_ok & band[r, c], road_class=road_class, voc=voc, lanes=lanes,
                        ramp=ramp)
    if not path:
        return None
    parts = []
    for v in path:
        road = v >= R * C
        pt = roads.rc[v - R * C] if road else (float(v // C), float(v % C))
        if not parts or parts[-1][0] != road:
            parts.append((road, []))
        if not parts[-1][1] or tuple(parts[-1][1][-1]) != tuple(pt):
            parts[-1][1].append(pt)
    return Plan([(r_, np.array(v, float)) for r_, v in parts], cost, full + 5000.0 * wall)


def find_path(cost_grid, start, end, elevation=None, road_network=None,
              road_class="devlet_yolu_2", strategy_mode="brownfield", restricted_grid=None,
              cell_size_y=100.0, cell_size_x=100.0, aadt=5000, max_grade=0.08):
    """Yalnızca risk ızgarasıyla çalışan sade arayüz (test ve betikler için)."""
    risk = np.asarray(cost_grid, float)
    cost = 40.0 + 150.0 * risk
    if road_network is not None and strategy_mode != "greenfield":
        cost = np.where(road_network > 0.25, 12.0 + 40.0 * risk, cost)
    path, _ = search(cost, np.zeros(risk.shape, bool) if restricted_grid is None else restricted_grid > 0.5,
                     start, end, cell_size_y, cell_size_x, elev=elevation, road_class=road_class, gmax=max_grade,
                     voc=voc_km(road_class, aadt) * 0.5)
    C = risk.shape[1]
    return [(int(v // C), int(v % C)) for v in path] if path else None
