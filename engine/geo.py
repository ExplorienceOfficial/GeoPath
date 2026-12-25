"""
GeoPath Engine — Coğrafi Hesap Çekirdeği
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
WGS84 ↔ UTM dönüşümü (Krüger serisi, ~mm hassasiyet), grid dönüşümleri ve
çoklu çizgi (polyline) işlemleri. Mühendislik geometrisi derece cinsinden değil
metre cinsinden, UTM düzleminde kurulur.
"""
import math

import numpy as np

_A = 6378137.0
_F = 1 / 298.257223563
_K0 = 0.9996
_N = _F / (2 - _F)
_AA = _A / (1 + _N) * (1 + _N ** 2 / 4 + _N ** 4 / 64)
_ALPHA = (_N / 2 - 2 * _N ** 2 / 3 + 5 * _N ** 3 / 16,
          13 * _N ** 2 / 48 - 3 * _N ** 3 / 5,
          61 * _N ** 3 / 240)
_BETA = (_N / 2 - 2 * _N ** 2 / 3 + 37 * _N ** 3 / 96,
         _N ** 2 / 48 + _N ** 3 / 15,
         17 * _N ** 3 / 480)
_DELTA = (2 * _N - 2 * _N ** 2 / 3 - 2 * _N ** 3,
          7 * _N ** 2 / 3 - 8 * _N ** 3 / 5,
          56 * _N ** 3 / 15)
_E2N = 2 * math.sqrt(_N) / (1 + _N)


def utm_zone(lng):
    return int(math.floor((lng + 180) / 6)) + 1


class UTM:
    """Tek bir UTM dilimine sabitlenmiş projeksiyon (kuzey yarıküre)."""

    def __init__(self, zone):
        self.zone = int(zone)
        self.lon0 = math.radians(self.zone * 6 - 183)
        self.epsg = 32600 + self.zone

    @classmethod
    def for_points(cls, coords):
        return cls(utm_zone(float(np.mean([c[1] for c in coords]))))

    def forward(self, lat, lng):
        """(enlem, boylam) → (doğu, kuzey) metre."""
        phi = np.radians(np.asarray(lat, float))
        lam = np.radians(np.asarray(lng, float)) - self.lon0
        s = np.sin(phi)
        t = np.sinh(np.arctanh(s) - _E2N * np.arctanh(_E2N * s))
        xi = np.arctan2(t, np.cos(lam))
        eta = np.arctanh(np.sin(lam) / np.sqrt(1 + t * t))
        e, n = eta.copy(), xi.copy()
        for j, a in enumerate(_ALPHA, 1):
            e = e + a * np.cos(2 * j * xi) * np.sinh(2 * j * eta)
            n = n + a * np.sin(2 * j * xi) * np.cosh(2 * j * eta)
        return 500000.0 + _K0 * _AA * e, _K0 * _AA * n

    def inverse(self, east, north):
        """(doğu, kuzey) metre → (enlem, boylam)."""
        xi = np.asarray(north, float) / (_K0 * _AA)
        eta = (np.asarray(east, float) - 500000.0) / (_K0 * _AA)
        xp, ep = xi.copy(), eta.copy()
        for j, b in enumerate(_BETA, 1):
            xp = xp - b * np.sin(2 * j * xi) * np.cosh(2 * j * eta)
            ep = ep - b * np.cos(2 * j * xi) * np.sinh(2 * j * eta)
        chi = np.arcsin(np.sin(xp) / np.cosh(ep))
        phi = chi.copy()
        for j, d in enumerate(_DELTA, 1):
            phi = phi + d * np.sin(2 * j * chi)
        lam = self.lon0 + np.arctan2(np.sinh(ep), np.cos(xp))
        return np.degrees(phi), np.degrees(lam)

    def to_xy(self, coords):
        """[[lat, lng], …] → (N, 2) metre dizisi."""
        c = np.asarray(coords, float).reshape(-1, 2)
        e, n = self.forward(c[:, 0], c[:, 1])
        return np.column_stack([e, n])

    def to_latlng(self, xy):
        xy = np.asarray(xy, float).reshape(-1, 2)
        lat, lng = self.inverse(xy[:, 0], xy[:, 1])
        return np.column_stack([lat, lng])


def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 6371.0 * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


# ── Grid ─────────────────────────────────────────────────────────────────

def cell_size_m(bounds, gs):
    """Hücre boyutu (düşey_m, yatay_m)."""
    mid = math.radians((bounds[0][0] + bounds[1][0]) / 2)
    return ((bounds[1][0] - bounds[0][0]) * 111320 / (gs - 1),
            (bounds[1][1] - bounds[0][1]) * 111320 * math.cos(mid) / (gs - 1))


def ll_to_rc(lat, lng, bounds, gs):
    """Enlem/boylam → kesirli (satır, sütun). Sınır dışı değerler kırpılmaz."""
    r = (bounds[1][0] - np.asarray(lat, float)) / (bounds[1][0] - bounds[0][0]) * (gs - 1)
    c = (np.asarray(lng, float) - bounds[0][1]) / (bounds[1][1] - bounds[0][1]) * (gs - 1)
    return r, c


def rc_to_ll(r, c, bounds, gs):
    lat = bounds[1][0] - np.asarray(r, float) / (gs - 1) * (bounds[1][0] - bounds[0][0])
    lng = bounds[0][1] + np.asarray(c, float) / (gs - 1) * (bounds[1][1] - bounds[0][1])
    return lat, lng


def sample_grid(grid, lat, lng, bounds, order=1):
    """Grid katmanını verilen noktalarda okur (order=1 çift doğrusal, 0 en yakın)."""
    from scipy.ndimage import map_coordinates
    r, c = ll_to_rc(lat, lng, bounds, grid.shape[0])
    return map_coordinates(np.asarray(grid, float), [np.atleast_1d(r), np.atleast_1d(c)],
                           order=order, mode="nearest")


# ── Polyline ─────────────────────────────────────────────────────────────

def stations(xy):
    """Metre cinsinden kümülatif istasyonlar."""
    xy = np.asarray(xy, float)
    return np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(xy, axis=0).T))])


def interpolate_at(xy, sta, targets):
    return np.column_stack([np.interp(targets, sta, xy[:, 0]), np.interp(targets, sta, xy[:, 1])])


def resample(xy, step):
    sta = stations(xy)
    n = max(2, int(math.ceil(sta[-1] / step)) + 1)
    t = np.linspace(0, sta[-1], n)
    return interpolate_at(np.asarray(xy, float), sta, t)


def rdp(xy, eps):
    """Ramer–Douglas–Peucker; korunacak noktaların indeksleri (yinelemesiz)."""
    xy = np.asarray(xy, float)
    keep = np.zeros(len(xy), bool)
    keep[[0, -1]] = True
    stack = [(0, len(xy) - 1)]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        p, q = xy[a], xy[b]
        d = q - p
        seg = xy[a + 1:b] - p
        L2 = float(d @ d)
        if L2 == 0:
            dist = np.hypot(seg[:, 0], seg[:, 1])
        else:
            u = np.clip(seg @ d / L2, 0, 1)
            off = seg - u[:, None] * d
            dist = np.hypot(off[:, 0], off[:, 1])
        i = int(np.argmax(dist))
        if dist[i] > eps:
            k = a + 1 + i
            keep[k] = True
            stack += [(a, k), (k, b)]
    return np.flatnonzero(keep)


def polyline_crossings(xy, segs, chunk=400):
    """
    Güzergâh ile çok sayıda doğru parçasının kesişimleri.

    xy   : (N, 2) güzergâh
    segs : (M, 4) [x1, y1, x2, y2]
    Döner: [(istasyon_m, parça_indeksi, sinüs(kesişim açısı)), …] istasyona göre sıralı
    """
    xy = np.asarray(xy, float)
    segs = np.asarray(segs, float).reshape(-1, 4)
    if len(xy) < 2 or not len(segs):
        return []
    sta = stations(xy)
    out = []
    lo = np.minimum(segs[:, :2], segs[:, 2:])
    hi = np.maximum(segs[:, :2], segs[:, 2:])
    for i0 in range(0, len(xy) - 1, chunk):
        part = xy[i0:i0 + chunk + 1]
        a0, a1 = part.min(0), part.max(0)
        idx = np.flatnonzero(((lo <= a1) & (hi >= a0)).all(1))
        if not len(idx):
            continue
        p, r = part[:-1], np.diff(part, axis=0)
        q, s = segs[idx, :2], segs[idx, 2:] - segs[idx, :2]
        den = r[:, None, 0] * s[None, :, 1] - r[:, None, 1] * s[None, :, 0]
        w = q[None] - p[:, None]
        with np.errstate(divide="ignore", invalid="ignore"):
            t = (w[..., 0] * s[None, :, 1] - w[..., 1] * s[None, :, 0]) / den
            u = (w[..., 0] * r[:, None, 1] - w[..., 1] * r[:, None, 0]) / den
        hit = (den != 0) & (t >= 0) & (t < 1) & (u >= 0) & (u <= 1)
        for i, j in zip(*np.nonzero(hit)):
            L = math.hypot(*r[i])
            sn = abs(den[i, j]) / (L * math.hypot(*s[j]) + 1e-12)
            out.append((float(sta[i0 + i] + t[i, j] * L), int(idx[j]), float(sn)))
    return sorted(out)


def runs(mask):
    """Boolean dizideki ardışık True blokları: [(ilk, son), …] (son dahil)."""
    m = np.concatenate([[False], np.asarray(mask, bool), [False]]).astype(int)
    d = np.diff(m)
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1) - 1))


def fmt_station(m):
    return f"{int(m // 1000)}+{int(m % 1000):03d}"
