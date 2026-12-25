"""
GeoPath Engine — Düşey Tasarım (Kırmızı Kot Optimizasyonu)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Kırmızı kot, doğrusal programlama ile hesaplanır (SciPy/HiGHS):

  en aza indir   Σ wᵢ·|zᵢ − zeminᵢ|  +  λ·Σ |eğim değişimi|
  koşullar       |zᵢ₊₁ − zᵢ| ≤ g_max·ds                     (boyuna eğim)
                 −ds²/(100·K_tepe) ≤ Δ²z ≤ ds²/(100·K_dere)  (düşey kurp)
                 z ≥ su kotu + hava payı                     (köprüler)

Eğim ve K koşulları modelin içindedir: çözüm varsa sağlanmıştır, sonradan düzeltilmez.
wᵢ her turda gerçek kesit maliyetinden güncellenir; derin yarma tünele, yüksek dolgu
viyadüğe dönüştüğünde maliyet artışı durduğu için optimizasyon bunları kendiliğinden seçer.
"""
import numpy as np
from scipy.optimize import linprog
from scipy.sparse import coo_matrix, diags, hstack, identity, vstack

from engine import unit_prices as U
from engine.geo import fmt_station

SIDE_SLOPE_FILL = 2.0     # yatay/düşey (KGM: yüksek dolguda 2Y/1D)
SIDE_SLOPE_CUT = 1.0
LAMBDA = 4.0               # eğim değişimi cezası: büyüdükçe daha az sayıda, daha uzun düşey kurp


def section_area(h, W):
    """Kot farkı h'nin (+dolgu, −yarma) enkesit alanı (m²)."""
    a = np.abs(h)
    return W * a + np.where(h > 0, SIDE_SLOPE_FILL, SIDE_SLOPE_CUT) * a ** 2


def section_cost(h, W, lanes):
    """Kesit maliyeti (M₺/km); viyadük/tünel maliyetiyle sınırlıdır."""
    lf = lanes / 2
    A = section_area(h, W)
    fill = A * (U.FILL_M3 + 0.5 * U.BORROW_M3) / 1000
    cut = A * (U.CUT_M3 + 0.5 * U.SPOIL_M3) / 1000
    return np.where(h > 0, np.minimum(fill, U.BRIDGE_KM * lf), np.minimum(cut, U.TUNNEL_KM * lf))


def _solve(gz, ds, w, gmax, kc, ks, zmin, lam):
    n = len(gz)
    I = identity(n, format="csr")
    D1 = diags([-np.ones(n - 1), np.ones(n - 1)], [0, 1], shape=(n - 1, n), format="csr")
    D2 = diags([np.ones(n - 2), -2 * np.ones(n - 2), np.ones(n - 2)], [0, 1, 2],
               shape=(n - 2, n), format="csr")
    m = n - 2
    Z = lambda r, c: coo_matrix((r, c))
    # x = [z, d⁺, d⁻, c⁺, c⁻, s_eğim, s_uç, s_köprü]
    wet = np.flatnonzero(np.isfinite(zmin))
    ends = coo_matrix(([1.0, 1.0], ([0, 1], [0, n - 1])), shape=(2, n))
    q = len(wet)
    Aeq = vstack([
        hstack([I, -I, I, Z(n, m), Z(n, m), Z(n, 1), Z(n, 4), Z(n, q)]),
        hstack([D2, Z(m, n), Z(m, n), -identity(m), identity(m), Z(m, 1), Z(m, 4), Z(m, q)]),
        hstack([ends, Z(2, n), Z(2, n), Z(2, m), Z(2, m), Z(2, 1),
                coo_matrix(([1, -1, 1, -1], ([0, 0, 1, 1], [0, 1, 2, 3])), shape=(2, 4)), Z(2, q)]),
    ], format="csr")
    beq = np.concatenate([gz, np.zeros(m), gz[[0, -1]]])
    rows = [hstack([sgn * D1, Z(n - 1, 2 * n + 2 * m), -ds * np.ones((n - 1, 1)), Z(n - 1, 4 + q)])
            for sgn in (1, -1)]
    b = [np.full(n - 1, gmax * ds)] * 2
    if q:
        sel = coo_matrix((-np.ones(q), (np.arange(q), wet)), shape=(q, n))
        rows.append(hstack([sel, Z(q, 2 * n + 2 * m + 5), -identity(q)]))
        b.append(-zmin[wet])
    c = np.concatenate([np.zeros(n), w * ds / 1000, w * ds / 1000, np.full(2 * m, lam / ds),
                        [1e7], np.full(4, 50.0), np.full(q, 20.0)])
    bounds = ([(None, None)] * n + [(0, None)] * (2 * n)
              + [(0, ds * ds / (100 * ks))] * m + [(0, ds * ds / (100 * kc))] * m
              + [(0, None)] * (5 + q))
    r = linprog(c, A_ub=vstack(rows, format="csr"), b_ub=np.concatenate(b), A_eq=Aeq, b_eq=beq,
                bounds=bounds, method="highs-ipm" if n > 700 else "highs")
    if r.x is None:
        raise RuntimeError(f"Düşey optimizasyon çözülemedi: {r.message}")
    return r.x[:n], float(r.x[3 * n + 2 * m])


def optimize(sta, ground, W, lanes, gmax, k_crest, k_sag, on_road=None, clearance=None,
             free=None, passes=3):
    """
    sta, ground : eksen istasyonları ve arazi kotları (m)
    gmax        : izin verilen boyuna eğim (oran)
    on_road     : mevcut yol üzerindeki noktalar (hafriyatın çoğu zaten yapılmış)
    clearance   : köprü noktalarında istenen en düşük kot (diğer yerlerde NaN)
    free        : mevcut tünel/köprü içindeki noktalar (araziyle ilişkisiz)
    Döner: (kırmızı kot, bilgi)
    """
    L = float(sta[-1])
    ds = float(np.clip(L / 900, 15.0, 120.0))
    n = max(12, int(round(L / ds)) + 1)
    x = np.linspace(0, L, n)
    ds = x[1] - x[0]
    gz = np.interp(x, sta, ground)
    near = np.clip(np.searchsorted(sta, x), 0, len(sta) - 1)
    f = np.ones(n)
    if on_road is not None:
        f = np.where(np.asarray(on_road)[near], 0.6, 1.0)
    if free is not None:
        f = np.where(np.asarray(free)[near], 0.02, f)
    zmin = np.full(n, np.nan)
    if clearance is not None:
        ok = np.isfinite(clearance)
        for s, v in zip(np.asarray(sta)[ok], np.asarray(clearance)[ok]):
            i = int(round(s / ds))
            zmin[i] = np.nanmax([zmin[i], v]) if np.isfinite(zmin[i]) else v
    w = f * section_cost(np.full(n, 1.0), W, lanes)
    best = None
    for _ in range(passes):
        z, over = _solve(gz, ds, w, gmax, k_crest, k_sag, zmin, lam=LAMBDA * W)
        h = z - gz
        cost = float(np.sum(f * section_cost(h, W, lanes)) * ds / 1000)
        if best is None or cost < best[0]:
            best = (cost, z, over)
        a = np.maximum(np.abs(h), 0.5)
        w = f * np.maximum(section_cost(np.where(h >= 0, a, -a), W, lanes) / a, 0.3)
    cost, z, over = best
    return np.interp(sta, x, z), {"x": x, "z": z, "ds": ds, "grade_excess": over, "cost": cost,
                                     "end_gap": float(max(abs(z[0] - gz[0]), abs(z[-1] - gz[-1])))}


def vertical_curves(x, z, k_crest_req, k_sag_req, tol=2e-5):
    """Kırmızı kottan düşey kurpları (some noktası, L, K, tür) çıkarır."""
    ds = x[1] - x[0]
    g = np.diff(z) / ds
    dg = np.diff(g)
    sign = np.where(dg > tol, 1, np.where(dg < -tol, -1, 0))
    out, i = [], 0
    while i < len(dg):
        if sign[i] == 0:
            i += 1
            continue
        j = i
        while j + 1 < len(dg) and sign[j + 1] == sign[i]:
            j += 1
        g1, g2 = g[i], g[j + 1]
        A = (g2 - g1) * 100
        if abs(A) >= 0.15:
            a, b = x[i + 1] - ds / 2, x[j + 1] + ds / 2
            Lc = b - a
            za = np.interp(a, x, z)
            # Teğetlerin kesişimi (PVI)
            zb = np.interp(b, x, z)
            s = a + ((zb - za) - g2 * Lc) / (g1 - g2) if abs(g1 - g2) > 1e-9 else (a + b) / 2
            s = min(max(s, a), b)
            crest = A < 0
            need = k_crest_req if crest else k_sag_req
            # Ayrık çözümde eğim değişimi istasyonlar arasına yayılır; K gerçek eğrilikten okunur.
            kval = ds * 1.0 / (100 * np.abs(dg[i:j + 1]).max())
            out.append({"station_m": round(float(s), 1), "station_km": fmt_station(s),
                        "vpi_station": round(float(s), 1), "elevation_m": round(float(za + g1 * (s - a)), 2),
                        "type": "crest" if crest else "sag", "grade_in_pct": round(g1 * 100, 2),
                        "grade_out_pct": round(g2 * 100, 2), "A_pct": round(abs(A), 2),
                        "L_m": round(float(Lc), 1), "length_m": round(float(Lc), 1),
                        "K_used": round(float(kval), 1), "K_required": need,
                        "feasible": bool(kval >= need * 0.98)})
        i = j + 1
    return out


def required_k(V, std):
    """Tasarım hızı için asgari K (duruş görüş mesafesinden) ile sınıf değerinin büyüğü."""
    from engine.kgm_standards import _calculate_dgm
    S = _calculate_dgm(V, 0)
    crest = S ** 2 / 442
    sag = max(S ** 2 / (120 + 3.5 * S), V ** 2 / 395)
    return max(std["vertical_curve_k_crest"], round(crest)), max(std["vertical_curve_k_sag"], round(sag))


def earthwork(sta, ground, road, W, exclude=None, factor=None):
    """
    Ortalama alanlar yöntemiyle yarma/dolgu (m³) ve kütle (Brückner) eğrisi.
    exclude: tünel/köprü noktaları. factor: mevcut yolda hacim azaltma katsayısı.
    """
    h = road - ground
    A = section_area(h, W) * (1.0 if factor is None else factor)
    if exclude is not None:
        A = np.where(exclude, 0, A)
    ds = np.diff(sta)
    cut_a, fill_a = np.where(h < 0, A, 0), np.where(h > 0, A, 0)
    cut = (cut_a[1:] + cut_a[:-1]) / 2 * ds
    fill = (fill_a[1:] + fill_a[:-1]) / 2 * ds
    mass = np.concatenate([[0], np.cumsum(cut - fill)])
    return float(cut.sum()), float(fill.sum()), mass


def report(sta, ground, road, info, W, gmax, kc, ks, cut, fill):
    """Arayüz, kalite kapısı ve LandXML'in beklediği `vertical_alignment` sözlüğü."""
    x, z = info["x"], info["z"]
    g = np.diff(z) / info["ds"] * 100
    vcs = vertical_curves(x, z, kc, ks)
    mg = float(np.abs(g).max())
    viol, warn = [], []
    if info["grade_excess"] > 1e-4:
        i = int(np.argmax(np.abs(g)))
        viol.append({"code": "VC-GRADE", "severity": "critical", "station": fmt_station(x[i]),
                     "station_m": round(float(x[i]), 1),
                     "title": f"Boyuna eğim %{mg:.1f} > %{gmax * 100:.1f}",
                     "detail": "Uç noktalar arasındaki kot farkı bu uzunlukta izin verilen eğimle aşılamıyor."})
    if info["end_gap"] > 0.5:
        e = 0.0 if abs(z[0] - ground[0]) > abs(z[-1] - ground[-1]) else float(x[-1])
        viol.append({"code": "VC-GRADE-END", "severity": "critical", "station": fmt_station(e),
                     "station_m": round(e, 1),
                     "title": f"Kot farkı %{gmax * 100:.1f} eğimle aşılamıyor ({info['end_gap']:.0f} m eksik)",
                     "detail": "Yol eğimi sınırda tutuldu; bu uzunlukta uç nokta kotuna ulaşılamıyor. "
                               "Ara durakla hat uzatılmalı veya uç nokta değiştirilmeli."})
    flat = float(np.mean(np.abs(g) < 0.3))
    if flat > 0.25:
        warn.append({"code": "VC-DRAIN", "severity": "warning", "station": "", "station_m": 0,
                     "title": "Düşük boyuna eğim", "detail": f"Güzergâhın %{flat * 100:.0f}'inde eğim "
                     "%0.3'ün altında; yarma kesitlerinde yüzey suyu drenajı ayrıca çözülmeli."})
    bal = cut - fill
    return {
        "method": "LP kırmızı kot optimizasyonu", "vpi_count": len(vcs),
        "crest_count": sum(v["type"] == "crest" for v in vcs),
        "sag_count": sum(v["type"] == "sag" for v in vcs),
        "max_grade_pct": round(mg, 2), "grade_limit_pct": round(gmax * 100, 2),
        "k_crest_min": kc, "k_sag_min": ks, "vertical_curves": vcs,
        "start_elevation_m": round(float(z[0]), 2), "end_elevation_m": round(float(z[-1]), 2),
        "cut_fill": {"total_cut_m3": round(cut), "total_fill_m3": round(fill), "balance_m3": round(bal),
                     "balance_status": "kazı fazlası" if bal > 0 else "dolgu açığı"},
        "feasibility": {"compliant": not viol, "violations": viol, "warnings": warn},
        "summary": f"{len(vcs)} düşey kurp | Maks eğim %{mg:.1f} (limit %{gmax * 100:.1f}) | "
                   + f"Yarma {cut:,.0f} m³ · dolgu {fill:,.0f} m³".replace(",", "."),
    }
