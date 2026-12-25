"""
GeoPath Engine — Sayısal Yükseklik Modeli (DEM)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Kaynaklar (sırasıyla):
  1. AWS Terrain Tiles (Terrarium) — SRTM/EU-DEM birleşimi, ~30 m, kamu verisi
  2. Open-Meteo Elevation API      — Copernicus 90 m
  3. OpenTopoData                  — SRTM 30 m (yavaş, istek limitli)

Hiçbir aşamada eksik veri sıfırla doldurulmaz: bir kaynak eksik kalırsa sonraki
kaynağa geçilir, hepsi başarısız olursa analiz hata verir.
"""
import io
import math
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from engine.cache import CACHE_DIR
from engine.geo import cell_size_m
from engine.net import get_bytes, get_json

TILE_URL = "https://elevation-tiles-prod.s3.amazonaws.com/terrarium/{z}/{x}/{y}.png"
MAX_ZOOM = 12           # ~30 m; kaynak verinin gerçek çözünürlüğü
MAX_TILES = 80
SLOPE_FULL_SCALE = 0.45  # eğim katmanında 1.0 = %45 arazi eğimi


def _merc(lat, lng, z):
    """Enlem/boylam → z seviyesinde küresel piksel koordinatı."""
    n = 256 * 2 ** z
    lat = np.radians(np.asarray(lat, float))
    return ((np.asarray(lng, float) + 180) / 360 * n,
            (1 - np.log(np.tan(lat) + 1 / np.cos(lat)) / math.pi) / 2 * n)


class DEM:
    """Bellekteki yükseklik mozaiği; istenen her noktada kot okur."""

    def __init__(self, mosaic, sampler, source, resolution_m):
        self.mosaic = mosaic
        self._to_rc = sampler
        self.source = source
        self.resolution_m = resolution_m

    def sample(self, lat, lng, raw=False):
        from scipy.ndimage import map_coordinates
        r, c = self._to_rc(lat, lng)
        h = map_coordinates(self.mosaic, [np.ravel(r), np.ravel(c)], order=1, mode="nearest")
        h = h.reshape(np.shape(r))
        return h if raw else np.maximum(h, 0.0)


def _tile(z, x, y):
    path = os.path.join(CACHE_DIR, "dem", str(z), str(x), f"{y}.png")
    if os.path.exists(path):
        with open(path, "rb") as f:
            blob = f.read()
    else:
        blob = get_bytes(TILE_URL.format(z=z, x=x, y=y), timeout=20)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = f"{path}.{os.getpid()}.tmp"
        with open(tmp, "wb") as f:
            f.write(blob)
        os.replace(tmp, path)
    from PIL import Image
    a = np.asarray(Image.open(io.BytesIO(blob)).convert("RGB"), dtype=np.float32)
    return a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768


def _dem_from_tiles(bounds, progress_cb=None):
    z = MAX_ZOOM
    while True:
        x0, y0 = _merc(bounds[1][0], bounds[0][1], z)
        x1, y1 = _merc(bounds[0][0], bounds[1][1], z)
        tx = range(int(x0 // 256), int(x1 // 256) + 1)
        ty = range(int(y0 // 256), int(y1 // 256) + 1)
        if len(tx) * len(ty) <= MAX_TILES or z <= 7:
            break
        z -= 1
    jobs = [(z, x, y) for y in ty for x in tx]
    if progress_cb:
        progress_cb(f"📡 Yükseklik modeli indiriliyor ({len(jobs)} karo)...")
    with ThreadPoolExecutor(12) as ex:
        tiles = list(ex.map(lambda j: _tile(*j), jobs))
    mosaic = np.vstack([np.hstack(tiles[i * len(tx):(i + 1) * len(tx)]) for i in range(len(ty))])
    ox, oy = tx[0] * 256, ty[0] * 256

    def to_rc(lat, lng):
        px, py = _merc(lat, lng, z)
        return py - oy - 0.5, px - ox - 0.5

    mid = math.radians((bounds[0][0] + bounds[1][0]) / 2)
    res = 156543.034 * math.cos(mid) / 2 ** z
    return DEM(mosaic.astype(np.float64), to_rc,
               f"AWS Terrain Tiles — SRTM/EU-DEM ~{res:.0f} m (açık veri)", res)


def _dem_from_points(bounds, name, fetch, n, batch, workers):
    """Nokta sorgulayan API'lerden n×n'lik DEM kurar. Tek eksik parti bile hatadır."""
    lats = np.linspace(bounds[1][0], bounds[0][0], n)
    lngs = np.linspace(bounds[0][1], bounds[1][1], n)
    pts = [(a, b) for a in lats for b in lngs]
    parts = [pts[i:i + batch] for i in range(0, len(pts), batch)]
    with ThreadPoolExecutor(workers) as ex:
        vals = [v for part in ex.map(fetch, parts) for v in part]
    if len(vals) != len(pts) or any(v is None for v in vals):
        raise RuntimeError(f"{name}: eksik yükseklik verisi")
    grid = np.array(vals, float).reshape(n, n)

    def to_rc(lat, lng):
        return ((bounds[1][0] - np.asarray(lat, float)) / (bounds[1][0] - bounds[0][0]) * (n - 1),
                (np.asarray(lng, float) - bounds[0][1]) / (bounds[1][1] - bounds[0][1]) * (n - 1))

    res = max(cell_size_m(bounds, n))
    return DEM(grid, to_rc, f"{name} (örnekleme ~{res:.0f} m)", res)


def _openmeteo(part):
    q = "latitude=" + ",".join(f"{a:.6f}" for a, _ in part) + \
        "&longitude=" + ",".join(f"{b:.6f}" for _, b in part)
    return get_json(f"https://api.open-meteo.com/v1/elevation?{q}", timeout=20, retries=3)["elevation"]


def _opentopo(part):
    import time
    locs = "%7C".join(f"{a:.6f},{b:.6f}" for a, b in part)
    out = get_json(f"https://api.opentopodata.org/v1/srtm30m?locations={locs}", timeout=20, retries=3)
    time.sleep(1.05)  # servis limiti: 1 istek/sn
    # Deniz üzerindeki noktalar SRTM'de null döner; kot 0 kabul edilir.
    return [0.0 if r["elevation"] is None else r["elevation"] for r in out["results"]]


def load_dem(bounds, progress_cb=None):
    """Bölge için DEM nesnesi döndürür (kenarlarda pay bırakır)."""
    pad = 0.01
    b = [[bounds[0][0] - pad, bounds[0][1] - pad], [bounds[1][0] + pad, bounds[1][1] + pad]]
    errors = []
    for fn in (lambda: _dem_from_tiles(b, progress_cb),
               lambda: _dem_from_points(b, "Open-Meteo Copernicus DEM", _openmeteo, 90, 100, 4),
               lambda: _dem_from_points(b, "OpenTopoData SRTM", _opentopo, 60, 100, 1)):
        try:
            return fn()
        except Exception as e:
            errors.append(str(e))
            print(f"[Elevation] kaynak başarısız, sıradakine geçiliyor: {e}")
            if progress_cb:
                progress_cb("📡 Yedek yükseklik kaynağı deneniyor...")
    raise RuntimeError("Yükseklik verisi hiçbir kaynaktan alınamadı: " + " | ".join(errors))


def terrain_grade(elevation, bounds):
    """Arazi eğimi, oran olarak (0.30 = %30)."""
    cy, cx = cell_size_m(bounds, elevation.shape[0])
    gy, gx = np.gradient(elevation, cy, cx)
    return np.hypot(gy, gx)


def slope_layer(elevation, bounds):
    """0–1 eğim katmanı; 1 = %45 ve üzeri."""
    return np.clip(terrain_grade(elevation, bounds) / SLOPE_FULL_SCALE, 0, 1)


def dem_to_grid(dem, bounds, grid_size):
    """
    DEM'i analiz gridine indirger. Hücre DEM pikselinden büyükse hücre içi
    ortalama alınır; aksi halde tepe/çukur gürültüsü sahte eğim üretir.
    """
    cy, cx = cell_size_m(bounds, grid_size)
    k = max(1, min(6, int(round(max(cy, cx) / dem.resolution_m))))
    n = grid_size
    fr = np.linspace(0, 1, n)
    off = (np.arange(k) - (k - 1) / 2) / k / (n - 1)
    lat = bounds[1][0] - (fr[:, None] + off).ravel() * (bounds[1][0] - bounds[0][0])
    lng = bounds[0][1] + (fr[:, None] + off).ravel() * (bounds[1][1] - bounds[0][1])
    LA, LN = np.meshgrid(lat, lng, indexing="ij")
    raw = dem.sample(LA, LN, raw=True).reshape(n, k, n, k).mean(axis=(1, 3))
    return np.maximum(raw, 0.0), raw < -1.0


def fetch_elevation(bounds, grid_size, sample_size=None, progress_cb=None):
    """Geriye dönük uyumlu arayüz: (yükseklik, eğim) gridleri."""
    dem = load_dem(bounds, progress_cb)
    elevation, _ = dem_to_grid(dem, bounds, grid_size)
    return elevation, slope_layer(elevation, bounds)
