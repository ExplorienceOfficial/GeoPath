"""
GeoPath Engine — Gerçek Sismik Risk Verisi Çekici
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Veri Kaynağı : USGS Earthquake Hazards Program — FDSN Event Web Service
Lisans       : Public Domain (ABD Hükümeti)
Ticari Kullanım: ✅ Tamamen serbesttir, hiçbir kısıtlama yoktur.
API Dokümanı : https://earthquake.usgs.gov/fdsnws/event/1/

Çalışma Prensibi:
  Son 15 yıldaki depremlerin konumlarını ve büyüklüklerini çeker.
  Her deprem noktasının etrafına büyüklüğe orantılı bir tehlike alanı uygular.
  Deprem yoğunluğu + büyüklüğü → sismik risk haritası oluşturur.
"""

import numpy as np
import urllib.request
import urllib.parse
import json
import ssl
import math
import datetime

_ssl_ctx = ssl.create_default_context()
_ssl_ctx.check_hostname = False
_ssl_ctx.verify_mode = ssl.CERT_NONE

USGS_API = "https://earthquake.usgs.gov/fdsnws/event/1/query"
REQUEST_TIMEOUT = 20


def _ll_to_grid(lat, lng, bounds, gs):
    """Enlem/boylam → grid dönüşümü."""
    lat_range = bounds[1][0] - bounds[0][0]
    lng_range = bounds[1][1] - bounds[0][1]
    if lat_range == 0 or lng_range == 0:
        return (0, 0)
    y = int((bounds[1][0] - lat) / lat_range * (gs - 1))
    x = int((lng - bounds[0][1]) / lng_range * (gs - 1))
    return (max(0, min(gs - 1, y)), max(0, min(gs - 1, x)))


def _apply_seismic_field(grid, cy, cx, magnitude, depth_km):
    """
    Deprem noktasının etrafına büyüklüğe ve derinliğe bağlı
    sismik risk alanı uygular.
    """
    gs = grid.shape[0]

    # Büyüklüğe göre etki yarıçapı (grid hücreleri cinsinden)
    # M3 → ~3 hücre, M5 → ~10 hücre, M7 → ~25 hücre
    radius = int(max(2, magnitude ** 1.8))
    radius = min(radius, gs // 3)

    # Yüzeysel depremler daha tehlikeli
    depth_factor = max(0.3, 1.0 - (depth_km / 100.0))

    # Büyüklüğe göre şiddet (logaritmik ölçek)
    intensity = min(1.0, (magnitude - 1.5) / 5.5) * depth_factor

    y_min = max(0, cy - radius)
    y_max = min(gs, cy + radius + 1)
    x_min = max(0, cx - radius)
    x_max = min(gs, cx + radius + 1)

    for y in range(y_min, y_max):
        for x in range(x_min, x_max):
            dist = math.sqrt((y - cy) ** 2 + (x - cx) ** 2)
            if dist <= radius:
                val = intensity * math.exp(-(dist ** 2) / (2 * (radius / 2.5) ** 2))
                grid[y, x] = min(1.0, grid[y, x] + val)


def fetch_seismic_risk(bounds, grid_size, progress_cb=None):
    """
    USGS deprem kataloğundan bölgenin sismik risk haritasını üretir.

    Parameters
    ----------
    bounds : [[min_lat, min_lng], [max_lat, max_lng]]
    grid_size : int
    progress_cb : callable(str)

    Returns
    -------
    np.ndarray : grid_size × grid_size, 0-1 normalize sismik risk
                 Başarısız olursa None döner.
    """
    if progress_cb:
        progress_cb("🌍 Bölgesel fay hattı ve sismik risk verileri derleniyor...")

    # Sorgulama alanını biraz genişlet (yakın depremler de etkili)
    lat_pad = (bounds[1][0] - bounds[0][0]) * 0.5
    lng_pad = (bounds[1][1] - bounds[0][1]) * 0.5

    # Son 15 yıl, M2.5+
    end_time = datetime.datetime.utcnow()
    start_time = end_time - datetime.timedelta(days=15 * 365)

    params = {
        "format": "geojson",
        "starttime": start_time.strftime("%Y-%m-%d"),
        "endtime": end_time.strftime("%Y-%m-%d"),
        "minlatitude": bounds[0][0] - lat_pad,
        "maxlatitude": bounds[1][0] + lat_pad,
        "minlongitude": bounds[0][1] - lng_pad,
        "maxlongitude": bounds[1][1] + lng_pad,
        "minmagnitude": 2.5,
        "orderby": "magnitude",
        "limit": 2000,
    }

    url = f"{USGS_API}?{urllib.parse.urlencode(params)}"

    try:
        req = urllib.request.Request(url, headers={"User-Agent": "GeoPath/2.0"})
        with urllib.request.urlopen(req, context=_ssl_ctx, timeout=REQUEST_TIMEOUT) as resp:
            data = json.loads(resp.read().decode())
    except Exception as e:
        print(f"[Seismic] USGS API hatası: {e}")
        return None

    features = data.get("features", [])
    print(f"[Seismic] {len(features)} deprem kaydı alındı")

    # ── Risk gridi oluştur ──
    gs = grid_size
    seismic = np.zeros((gs, gs), dtype=np.float64)

    if not features:
        # Deprem kaydı yoksa çok düşük bir baz risk uygula
        seismic += 0.05
        print("[Seismic] ✓ Bölgede deprem kaydı yok — düşük risk")
        return seismic

    for feat in features:
        props = feat.get("properties", {})
        geom = feat.get("geometry", {}).get("coordinates", [0, 0, 0])

        lng = geom[0]
        lat = geom[1]
        depth_km = max(0, geom[2]) if len(geom) > 2 else 10.0
        magnitude = props.get("mag", 2.5)

        if magnitude is None:
            magnitude = 2.5

        # Grid koordinatına çevir
        gy, gx = _ll_to_grid(lat, lng, bounds, gs)
        _apply_seismic_field(seismic, gy, gx, magnitude, depth_km)

    # Normalize
    mx = seismic.max()
    if mx > 1:
        seismic /= mx

    seismic = np.clip(seismic, 0, 1)

    print(f"[Seismic] ✓ Maks risk: {seismic.max():.2f} | Ort risk: {seismic.mean():.3f}")
    return seismic
