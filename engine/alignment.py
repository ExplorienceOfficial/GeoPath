"""
GeoPath Engine — Yatay Güzergâh Tasarımı
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Koridor yolunu gerçek karayolu geometrisine dönüştürür:

  ızgara yolu → yol eksenine oturtma → some noktaları (PI) → maliyete göre PI iyileştirme
  → her PI'da klotoid–daire–klotoid → istasyonlanmış eksen

Bütün hesap UTM düzleminde metre cinsindendir. Haritada çizilen, boykesiti çıkarılan,
maliyeti hesaplanan ve LandXML/DXF'e yazılan eksen AYNI eksendir.

Kaynaklar: KGM Karayolu Tasarım El Kitabı (yatay geometri), AASHTO Green Book Böl. 3
"""
import math

import numpy as np
from numba import njit

from engine import kgm_standards as K
from engine.geo import fmt_station, rdp, resample, sample_grid, stations

MIN_SPIRAL = 30.0
EXISTING_RMIN = 15.0       # mevcut yolda korunan en dar kurp (m); altı ızgara gürültüsüdür


# ── 1. Yol eksenine oturtma ──────────────────────────────────────────────

def snap_to_roads(xy, roads, utm, max_dist, spacing=12.0):
    """
    Mevcut yol üzerindeki ızgara noktalarını gerçek OSM eksenine taşır.
    Döner: (xy, yol_üzerinde_mi)
    """
    pts = []
    for r in roads:
        p = utm.to_xy(r["coords"])
        if len(p) >= 2:
            pts.append(resample(p, spacing))
    if not pts:
        return xy, np.zeros(len(xy), bool)
    from scipy.spatial import cKDTree
    P = np.vstack(pts)
    d, i = cKDTree(P).query(xy, distance_upper_bound=max_dist)
    on = np.isfinite(d)
    out = xy.copy()
    out[on] = P[i[on]]
    return out, on


# ── 2. Maliyet yüzeyi (PI iyileştirme için) ──────────────────────────────

class CostField:
    """Yol bulucunun planlanan kota göre maliyet alanını sürekli koordinatlarda okur."""

    def __init__(self, field, bounds, utm, voc, cell):
        self.c, self.b, self.utm, self.voc, self.cell = field, bounds, utm, voc, cell

    def line(self, xy):
        p = resample(np.asarray(xy, float), 0.8 * self.cell)
        ll = self.utm.to_latlng(p)
        c = sample_grid(self.c, ll[:, 0], ll[:, 1], self.b, order=0)
        L = np.hypot(*np.diff(p, axis=0).T)
        return float(np.sum(((c[1:] + c[:-1]) / 2 + self.voc) * L) / 1000)


def _deflection(a, b, c):
    """İşaretli sapma açısı (rad). Pozitif = sola (saat yönü tersine)."""
    u, v = b - a, c - b
    return math.atan2(u[0] * v[1] - u[1] * v[0], float(u @ v))


def refine_pis(pis, locked, field, sweeps=3):
    """
    Serbest PI'ları maliyeti azaltan yönde kaydırır, gereksiz olanları siler
    (koordinat inişi). Kilitli noktalara (uçlar, mevcut yol) dokunmaz.
    """
    P = [np.array(p, float) for p in pis]
    lock = list(locked)
    bend = lambda a, b, c: 6.0 * abs(_deflection(a, b, c)) ** 1.5

    def local(i, p):
        a, c = P[i - 1], P[i + 1]
        v = field.line([a, p, c]) + bend(a, p, c)
        if i >= 2:
            v += bend(P[i - 2], a, p)
        if i + 2 < len(P):
            v += bend(p, c, P[i + 2])
        return v

    for step in [2.5, 1.2, 0.6][:sweeps]:
        i = 1
        while i < len(P) - 1:
            if lock[i]:
                i += 1
                continue
            a, c = P[i - 1], P[i + 1]
            best, best_p = local(i, P[i]), P[i]
            straight = field.line([a, c])
            if i >= 2:
                straight += bend(P[i - 2], a, c)
            if i + 2 < len(P):
                straight += bend(a, c, P[i + 2])
            if straight <= best * 1.002:
                del P[i], lock[i]
                continue
            for k in range(8):
                t = k * math.pi / 4
                q = P[i] + step * field.cell * np.array([math.cos(t), math.sin(t)])
                v = local(i, q)
                if v < best:
                    best, best_p = v, q
            P[i] = best_p
            i += 1
    return np.array(P), lock


# ── 3. Kurp hesabı ───────────────────────────────────────────────────────

@njit(cache=True)
def spiral_length(V, R):
    """Asgari klotoid boyu: yanal ivme değişimi (C=1.2 m/s³), yanal ötelenme (0.20 m), 30 m."""
    return max(MIN_SPIRAL, 0.0214 * V ** 3 / (R * 1.2), math.sqrt(24 * 0.20 * R))


@njit(cache=True)
def _spiral_for(V, R, delta):
    """
    Dairesel yay kalacak biçimde klotoid boyu. Klotoidler sapmanın en çok %80'ini alır;
    yer yoksa klotoidsiz (basit) kurp kurulur.
    """
    Ls = min(spiral_length(V, R), 0.8 * delta * R)
    return Ls if Ls >= 15 else 0.0


@njit(cache=True)
def curve_tangent(R, Ls, delta):
    """PI'dan klotoid başlangıcına mesafe: Ts = (R+p)·tan(Δ/2) + k"""
    p = Ls ** 2 / (24 * R) - Ls ** 4 / (2688 * R ** 3)
    k = Ls / 2 - Ls ** 3 / (240 * R ** 2)
    return (R + p) * math.tan(delta / 2) + k


def desired_radius(delta, std):
    """Küçük sapmalarda geniş, büyük sapmalarda en küçüğe yakın yarıçap."""
    deg = math.degrees(delta)
    f = 3.0 if deg < 10 else 2.2 if deg < 25 else 1.6 if deg < 50 else 1.25 if deg < 80 else 1.0
    R = std["min_curve_radius"] * f
    # Çok küçük sapmada kısa kurp "kırık" görünür: boy ≥ 150 + 30·(5−Δ) m
    if deg < 5:
        R = max(R, (150 + 30 * (5 - deg)) / delta)
    return R


@njit(cache=True)
def _max_radius_for(T, V, delta, R_hi):
    """Teğet boyu T'ye sığan en büyük yarıçap (ikiye bölme)."""
    if curve_tangent(R_hi, _spiral_for(V, R_hi, delta), delta) <= T:
        return R_hi
    lo, hi = 1.0, R_hi
    for _ in range(40):
        m = (lo + hi) / 2
        if curve_tangent(m, _spiral_for(V, m, delta), delta) <= T:
            lo = m
        else:
            hi = m
    return lo


MIN_DEFLECTION = math.radians(0.5)


def _rmin(std, ex, n):
    """PI başına mutlak asgari yarıçap: mevcut yolda yolun kendi kurbu korunur."""
    r = np.full(n, float(std["min_curve_radius_min"]))
    if ex is not None:
        r[np.asarray(ex, bool)] = EXISTING_RMIN
    return r


def fit_radii(P, V, std):
    """Her iç PI için komşu teğetlere sığan yarıçap. Döner: (yarıçaplar, sapmalar)"""
    n, V = len(P), float(V)
    D = np.hypot(*np.diff(P, axis=0).T)
    dl = np.array([0.0] + [_deflection(P[i - 1], P[i], P[i + 1]) for i in range(1, n - 1)] + [0.0])
    want = np.zeros(n)
    Tw = np.zeros(n)
    for i in range(1, n - 1):
        a = abs(dl[i])
        if a < MIN_DEFLECTION:
            continue
        want[i] = desired_radius(a, std)
        Tw[i] = curve_tangent(want[i], _spiral_for(V, want[i], a), a)
    R = np.zeros(n)
    for i in range(1, n - 1):
        if want[i] == 0:
            continue
        # Ortak teğet, iki kurbun ihtiyacı oranında paylaşılır.
        avail = min(D[j] * (1.0 if Tw[i] + Tw[k] <= D[j] else Tw[i] / (Tw[i] + Tw[k]))
                    for j, k in ((i - 1, i - 1), (i, i + 1)))
        R[i] = _max_radius_for(avail * 0.999, float(V), abs(dl[i]), want[i])
    return R, dl


def _merge_options(P, i, ex):
    """Sığmayan PI için geometri alternatifleri."""
    n = len(P)
    yield np.delete(P, i, axis=0), np.delete(ex, i)
    for a, b in ((i - 1, i), (i, i + 1)):
        if a < 1 or b > n - 2:
            continue
        base, e = np.delete(P, b, axis=0), np.delete(ex, b)
        e[a] = ex[a] and ex[b]
        mid = base.copy()
        mid[a] = (P[a] + P[b]) / 2
        yield mid, e
        u, v = P[a] - P[a - 1], P[b + 1] - P[b]
        den = u[0] * v[1] - u[1] * v[0]
        if abs(den) > 1e-6 * math.hypot(*u) * math.hypot(*v):
            w = P[b] - P[a - 1]
            t = (w[0] * v[1] - w[1] * v[0]) / den
            X = P[a - 1] + t * u
            if t > 0 and (P[b + 1] - X) @ v > 0 and math.hypot(*(X - (P[a] + P[b]) / 2)) < \
                    3 * math.hypot(*(P[a] - P[b])) + 200:
                x = base.copy()
                x[a] = X
                yield x, e


def make_feasible(P, V, std, field=None, ex=None):
    """
    Bütün kurplar mutlak asgari yarıçapı sağlayana dek PI'ları birleştirir/siler.
    Seçenekler arasından en düşük maliyetli olan alınır.
    """
    P = np.asarray(P, float)
    keep = ex is not None
    ex = np.zeros(len(P), bool) if ex is None else np.asarray(ex, bool)
    cost = field.line if field else (lambda q: float(stations(q)[-1]) / 1000)
    while len(P) > 3:
        R, dl = fit_radii(P, V, std)
        Rmin = _rmin(std, ex, len(P))
        short = [(R[i] / Rmin[i], i) for i in range(1, len(P) - 1)
                 if abs(dl[i]) >= MIN_DEFLECTION and R[i] < Rmin[i] * 0.999]
        if not short:
            break
        _, i = min(short)

        # Yalnız komşuluk değişir; uzun hatta bütün ekseni her seçenekte yeniden puanlamak gereksizdir.
        a, b = max(0, i - 6), min(len(P), i + 7)

        def score(o):
            q, e = o
            r, d = fit_radii(q, V, std)
            rm = _rmin(std, e, len(q))
            miss = sum(max(0.0, 1 - r[j] / rm[j]) for j in range(1, len(q) - 1)
                       if abs(d[j]) >= MIN_DEFLECTION)
            return cost(q) + 25.0 * miss
        q, e = min(_merge_options(P[a:b], i - a, ex[a:b]), key=score)
        P, ex = np.vstack([P[:a], q, P[b:]]), np.concatenate([ex[:a], e, ex[b:]])
    return (P, ex) if keep else P


def polish(P, V, std, field, sweeps=(1.5, 0.7), ex=None):
    """
    Uygulanabilir geometri üzerinde son iyileştirme: bütün iç PI'lar (yol üzerindekiler dahil)
    maliyeti düşüren yönde kayar; asgari yarıçapı bozan hareketler reddedilir.
    """
    P = np.asarray(P, float).copy()
    n = len(P)
    Rmin = _rmin(std, ex, n)
    if n < 3:
        return P

    def ok(Q, i):
        a, b = max(0, i - 3), min(n, i + 4)
        r, d = fit_radii(Q[a:b], V, std)
        lo, hi = (1 if a == 0 else 2), (b - a - 1 if b == n else b - a - 2)
        return all(abs(d[j]) < MIN_DEFLECTION or r[j] >= Rmin[a + j] for j in range(lo, hi))
    for step in sweeps:
        for i in range(1, n - 1):
            if ex is not None and ex[i]:
                continue
            base = field.line(P[i - 1:i + 2])
            best, bp = base * 0.995, None
            for k in range(8):
                Q = P.copy()
                Q[i] += step * field.cell * np.array([math.cos(k * math.pi / 4), math.sin(k * math.pi / 4)])
                v = field.line(Q[i - 1:i + 2])
                if v < best and ok(Q, i):
                    best, bp = v, Q[i]
            if bp is not None:
                P[i] = bp
    return P


# ── 4. Eksen üretimi ─────────────────────────────────────────────────────

def _curve_points(TS, th, R, Ls, delta, sgn, step):
    """Klotoid–daire–klotoid noktaları: eğrilik fonksiyonunun kesin yön integrali."""
    Lc = R * delta - Ls
    L = 2 * Ls + Lc
    n = max(8, int(math.ceil(L / step)))
    s = np.linspace(0, L, n * 4 + 1)

    def head(s):
        if Ls == 0:
            return s / R
        a = np.where(s < Ls, s ** 2 / (2 * R * Ls), 0)
        b = np.where((s >= Ls) & (s <= Ls + Lc), Ls / (2 * R) + (s - Ls) / R, 0)
        r = L - s
        c = np.where(s > Ls + Lc, delta - r ** 2 / (2 * R * Ls), 0)
        return a + b + c
    mid = (s[1:] + s[:-1]) / 2
    ds = np.diff(s)
    # Simpson: alt aralık başına yön ~sabit eğrilikli; hata < 1 mm
    f = lambda t: np.column_stack([np.cos(th + sgn * head(t)), np.sin(th + sgn * head(t))])
    inc = (f(s[:-1]) + 4 * f(mid) + f(s[1:])) * ds[:, None] / 6
    xy = TS + np.vstack([[0, 0], np.cumsum(inc, axis=0)])
    if Ls == 0:
        kap = np.full(len(s), 1 / R)
    else:
        kap = np.clip(np.minimum(s, L - s) / (R * Ls), 0, 1 / R)
    return xy[::4], sgn * kap[::4], L, Lc


def _superelevation(V, R):
    e = V ** 2 / (127 * R) - K.get_lateral_friction(V)
    return max(0.025, min(0.08, e))


def _curve_record(R, Ls, Lc, delta, sgn, V, std, existing=False):
    ew = math.degrees(delta)
    clear = std["lane_width"] / 2 + std["shoulder_width"] + 2.0   # iç kenarda engelsiz mesafe
    S_av = R / 28.65 * math.degrees(math.acos(max(-1.0, 1 - clear / R)))
    S_req = K._calculate_dgm(V, 0)
    e = _superelevation(V, R)
    try:
        w = K.calculate_curve_widening(R, design_vehicle="WB-19", num_lanes=2)
        wid, wdet = w["widening_m"], w["detail"]
    except Exception:
        wid, wdet = 0.0, ""
    safe_v = math.sqrt(127 * R * (0.08 + K.get_lateral_friction(V)))
    return {
        "R": round(R, 1), "T": round(curve_tangent(R, Ls, delta), 1), "L": round(Lc, 1),
        "E": round(R * (1 / math.cos(delta / 2) - 1), 2), "M": round(R * (1 - math.cos(delta / 2)), 2),
        "Ls": round(Ls, 1), "A": round(math.sqrt(R * Ls), 1), "e": round(e * 100, 1),
        "e_pct": round(e * 100, 1), "widening_m": round(wid, 2), "widening_detail": wdet,
        "delta_deg": round(ew, 2), "delta_dir": "L" if sgn > 0 else "R",
        "ssd_required": round(S_req), "ssd_available": round(S_av, 1), "ssd_ok": S_av >= S_req,
        "R_min_kgm": std["min_curve_radius"], "safe_speed_kmh": int(min(V, safe_v) // 5 * 5),
        "existing": bool(existing),
        "feasible": existing or R >= std["min_curve_radius_min"] * 0.995,
    }


def build(P, V, std, utm, step=10.0, ex=None):
    """PI'lardan istasyonlanmış eksen. Döner: dict (xy, sta, kappa, elements, curves, …)"""
    P, V = np.asarray(P, float), float(V)
    R, dl = fit_radii(P, V, std)
    pts, kap, elements, curves = [P[0][None]], [np.zeros(1)], [], []
    sta, cur = 0.0, P[0]

    def ll(q):
        a = utm.to_latlng(q)[0]
        return [round(float(a[0]), 7), round(float(a[1]), 7)]

    def add(kind, L, a, b, **kw):
        nonlocal sta
        elements.append({"type": kind, "start_station_m": round(sta, 2), "end_station_m": round(sta + L, 2),
                         "length_m": round(L, 2), "start": [round(float(v), 3) for v in a],
                         "end": [round(float(v), 3) for v in b], **kw})
        sta += L

    def tangent(to):
        nonlocal cur
        d = math.hypot(*(to - cur))
        if d > 0.05:
            n = max(1, int(math.ceil(d / (step * 2.5))))
            t = np.linspace(0, 1, n + 1)[1:, None]
            pts.append(cur + t * (to - cur))
            kap.append(np.zeros(n))
            add("tangent", d, cur, to)
        cur = to

    for i in range(1, len(P) - 1):
        dlt = abs(dl[i])
        if dlt < MIN_DEFLECTION:
            tangent(P[i])
            continue
        r, sgn = R[i], (1 if dl[i] > 0 else -1)
        Ls = _spiral_for(V, r, dlt)
        Ts = curve_tangent(r, Ls, dlt)
        u = (P[i] - P[i - 1]) / math.hypot(*(P[i] - P[i - 1]))
        v = (P[i + 1] - P[i]) / math.hypot(*(P[i + 1] - P[i]))
        TS, ST = P[i] - Ts * u, P[i] + Ts * v
        tangent(TS)
        q, k, L, Lc = _curve_points(TS, math.atan2(u[1], u[0]), r, Ls, dlt, sgn, step)
        q = q + np.linspace(0, 1, len(q))[:, None] * (ST - q[-1])   # seri kesme hatası (mm)
        pts.append(q[1:])
        kap.append(k[1:])
        rec = _curve_record(r, Ls, Lc, dlt, sgn, V, std, ex is not None and ex[i])
        s_mid = sta + L / 2
        rec.update(station_m=round(s_mid, 1), station_km=fmt_station(s_mid),
                   start_m=round(sta, 1), end_m=round(sta + L, 1))
        rec["lat"], rec["lng"] = ll(q[len(q) // 2])
        curves.append(rec)
        # Ara noktalar: SC ve CS
        ss = stations(q)
        at = lambda s: np.array([np.interp(s, ss, q[:, 0]), np.interp(s, ss, q[:, 1])])
        SC, CS = at(Ls), at(Ls + Lc)
        rot = "L" if sgn > 0 else "R"
        th0 = math.atan2(u[1], u[0])
        if Ls:
            add("spiral_in", Ls, TS, SC, A=rec["A"], R_end=rec["R"], direction=rot)
        ths = th0 + sgn * Ls / (2 * r)
        ctr = SC + r * np.array([-math.sin(ths), math.cos(ths)]) * sgn
        add("circular_curve", Lc, SC, CS, R=rec["R"], delta_deg=rec["delta_deg"], direction=rot,
            e_pct=rec["e_pct"], T=rec["T"], E=rec["E"], M=rec["M"], widening_m=rec["widening_m"],
            center=[round(float(c), 3) for c in ctr], lat=rec["lat"], lng=rec["lng"])
        if Ls:
            add("spiral_out", Ls, CS, ST, A=rec["A"], R_start=rec["R"], direction=rot)
        cur = ST
    tangent(P[-1])
    xy, kappa = np.vstack(pts), np.concatenate(kap)
    # Eleman sınırlarında oluşan < 1 m aralıklı noktalar türevleri bozar
    s = stations(xy)
    keep = np.concatenate([[True], np.diff(s) > 1.0])
    keep[-1] = True
    if len(s) > 2 and s[-1] - s[np.flatnonzero(keep)[-2]] <= 1.0:
        keep[np.flatnonzero(keep)[-2]] = False
    keep[0] = True
    xy, kappa = xy[keep], kappa[keep]
    follow = None
    if ex is not None:                               # iki ucu da mevcut yolda olan kesimler
        follow = np.zeros(len(xy), bool)
        at = [int(np.argmin(np.hypot(*(xy - p).T))) for p in P]
        e = np.asarray(ex, bool)
        for i in range(len(P) - 1):
            if e[i] and e[i + 1] and at[i + 1] > at[i]:
                follow[at[i]:at[i + 1] + 1] = True
    return {"follow": follow, "ex": np.zeros(len(P), bool) if ex is None else np.asarray(ex, bool), "xy": xy, "sta": stations(xy), "kappa": kappa, "elements": elements,
            "curves": curves, "pis": P}


# ── 5. Denetim ───────────────────────────────────────────────────────────

def check(al, V, std):
    """KGM yatay geometri denetimleri: (ihlaller, uyarılar)"""
    viol, warn = [], []

    def add(dst, code, c, title, detail):
        dst.append({"code": code, "severity": "critical" if dst is viol else "warning",
                    "station": c.get("station_km", ""), "station_m": c.get("station_m", 0),
                    "lat": c.get("lat", 0), "lng": c.get("lng", 0), "title": title, "detail": detail})
    cs = al["curves"]
    tight = [c for c in cs if c["existing"] and c["R"] < std["min_curve_radius_min"] * 0.995]
    if tight:
        t = min(tight, key=lambda c: c["R"])
        add(warn, "HC-EXIST", t, f"Mevcut yolda {len(tight)} dar kurp korundu",
            f"En darı R={t['R']:.0f} m; yerel hız {t['safe_speed_kmh']} km/sa ile sınırlanmalı. "
            "Yolun kendi geometrisi olduğu için yeniden yapım maliyetine katılmadı.")
    for i, c in enumerate(cs, 1):
        if c["existing"]:
            continue
        if not c["feasible"]:
            add(viol, f"HC-{i:03d}", c, f"Kurp #{i}: R={c['R']:.0f} m < {std['min_curve_radius_min']} m",
                f"Sapma {c['delta_deg']:.0f}°. Yerel hız {c['safe_speed_kmh']} km/sa ile sınırlanmalı "
                "veya güzergâh kaydırılmalı.")
        if not c["ssd_ok"]:
            add(warn, f"HC-SSD-{i:03d}", c, f"Kurp #{i}: Duruş görüş mesafesi yetersiz",
                f"Gerekli {c['ssd_required']} m, mevcut ~{c['ssd_available']:.0f} m. "
                "İç şevde görüş kazısı gerekir.")
    for e in al["elements"]:
        if e["type"] == "tangent" and e["length_m"] > 20 * V:
            add(warn, "HC-TAN-MAX", {"station_km": fmt_station(e["start_station_m"]),
                                     "station_m": e["start_station_m"]},
                f"Uzun aliyman: {e['length_m']:.0f} m", f"Önerilen en fazla 20×V = {20 * V:.0f} m.")
    for i, (a, b) in enumerate(zip(cs, cs[1:]), 1):
        gap = b["start_m"] - a["end_m"]
        if a["delta_dir"] == b["delta_dir"] and 1 < gap < 2 * V:
            add(warn, f"HC-BRK-{i:03d}", a, "Kırık kurp (broken-back)",
                f"Aynı yönlü iki kurp arasında yalnızca {gap:.0f} m aliyman var; tek kurpta birleştirilmeli.")
    return viol, warn


def report(al, V, std, road_class):
    """Arayüz ve kalite kapısının beklediği `horizontal_alignment` sözlüğü."""
    viol, warn = check(al, V, std)
    L = float(al["sta"][-1])
    cs = al["curves"]
    rmin = min((c["R"] for c in cs if not c["existing"]), default=None)
    rex = min((c["R"] for c in cs if c["existing"]), default=None)
    dmax = max((c["delta_deg"] for c in cs), default=0)
    parts = [f"Toplam uzunluk: {L / 1000:.2f} km", f"{len(cs)} kurp, {len(al['elements'])} eleman"]
    if rmin:
        parts.append(f"En küçük yarıçap: {rmin:.0f} m (sınır {std['min_curve_radius_min']} m)")
    parts.append(f"⛔ {len(viol)} yarıçap ihlali" if viol else "✅ Bütün kurplar asgari yarıçapı sağlıyor")
    return {
        "total_length_m": round(L, 1), "total_length_km": round(L / 1000, 2),
        "element_count": len(al["elements"]), "curve_count": len(cs),
        "tangent_count": sum(e["type"] == "tangent" for e in al["elements"]),
        "elements": al["elements"], "curves": cs, "min_radius": rmin, "existing_min_radius": rex,
        "max_deflection": round(dmax, 1), "design_speed": V, "road_class": road_class,
        "feasibility": {"compliant": not viol, "violations": viol, "warnings": warn},
        "summary": " | ".join(parts),
    }


def _pis(parts, cell):
    """
    Koridor parçalarından some noktaları (PI). Mevcut yol parçasında PI'lar yolun kendi
    ekseninden alınır (3 m sapma); yeni parçada ızgara merdiveni yumuşatılıp seyreltilir.
    Döner: (PI'lar, mevcut_yol_mu)
    """
    P, ex = [], []
    for k, (road, q) in enumerate(parts):
        if road:
            if len(q) < 2:
                continue
            q = q[rdp(q, 3.0)]
        else:
            # Bağlantı yolu, izlenen yolun uç düğümünde başlar ve biter.
            if k > 0:
                q = np.vstack([parts[k - 1][1][-1], q[1:]])
            if k < len(parts) - 1:
                q = np.vstack([q[:-1], parts[k + 1][1][0]])
            if len(q) > 6:
                sm = q.copy()
                sm[1:-1] = 0.25 * q[:-2] + 0.5 * q[1:-1] + 0.25 * q[2:]
                q = sm
            if len(q) > 2:
                q = q[rdp(q, max(25.0, 0.8 * cell))]
        for p in q:
            if P and math.hypot(*(p - P[-1])) < (4.0 if road else 0.5 * cell):
                if road:
                    P[-1], ex[-1] = p, True
                continue
            P.append(p)
            ex.append(road)
    return np.array(P, float).reshape(-1, 2), np.array(ex, bool)


def design(parts, start, end, utm, std, V, field, cell):
    """
    Uçtan uca yatay tasarım. parts: [(mevcut_yol_mu, (N, 2) UTM noktaları)];
    start, end: kesin uç konumları (UTM).
    """
    P, ex = _pis(parts, cell)
    # Izgara hücresinin merkezi yerine gerçek uç nokta: yakındaki PI'lar uca katılır.
    far = (np.hypot(*(P - start).T) > 0.6 * cell) & (np.hypot(*(P - end).T) > 0.6 * cell)
    if len(P):
        P, ex = P[far], ex[far]
    P = np.vstack([start, P, end])
    ex = np.concatenate([[False], ex, [False]])
    lock = list(ex)
    lock[0] = lock[-1] = True
    P, lock = refine_pis(P, lock, field)
    ex = np.array(lock, bool)
    ex[[0, -1]] = False
    P, ex = make_feasible(P, V, std, field, ex)
    P, ex = make_feasible(polish(P, V, std, field, ex=ex), V, std, field, ex)
    al = build(P, V, std, utm, max(8.0, float(stations(P)[-1]) / 6000), ex)
    al["snapped_ratio"] = float(ex.mean())
    return al
