"""
GeoPath Engine — Sismik Tehlike Katmanı (USGS + AFAD katalogları)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Aletsel deprem kataloğundan göreli tehlike göstergesi üretir. Bu katman TBDY-2018
deprem tehlike haritasının yerine geçmez; koridorları birbiriyle kıyaslamak içindir.

Yöntem: her deprem büyüklüğüne göre üstel ağırlık alır (M5 = 1, birim büyüklük başına
~5.6 kat), etkisi km cinsinden gerçek uzaklıkla azalır. Değer = 1 − exp(−Σ etki).
"""
import datetime
import math
import urllib.parse

import numpy as np

from engine.net import get_json

USGS_API = "https://earthquake.usgs.gov/fdsnws/event/1/query"


def seismic_field(events, bounds, gs):
    """events: [(lat, lng, büyüklük, derinlik_km)] → gs×gs, 0–1"""
    acc = np.zeros((gs, gs))
    if not len(events):
        return acc + 0.02
    ev = np.asarray(events, float)
    lat = np.linspace(bounds[1][0], bounds[0][0], gs)
    lng = np.linspace(bounds[0][1], bounds[1][1], gs)
    kx = 111.32 * math.cos(math.radians((bounds[0][0] + bounds[1][0]) / 2))
    w = 10 ** (0.75 * (ev[:, 2] - 5)) * np.clip(1.2 - ev[:, 3] / 100, 0.3, 1.0)
    sig = 3.0 * 10 ** (0.25 * np.clip(ev[:, 2] - 4, -1, 4))  # etki yarıçapı, km
    # Gauss çekirdeği ayrıştırılabilir: exp(-dy²)·exp(-dx²) → tek matris çarpımı
    Gy = np.exp(-((lat[:, None] - ev[None, :, 0]) * 111.32) ** 2 / (2 * sig ** 2))
    Gx = np.exp(-((lng[:, None] - ev[None, :, 1]) * kx) ** 2 / (2 * sig ** 2))
    return np.clip(1 - np.exp(-(Gy * w) @ Gx.T), 0.02, 1)


def _window(bounds, pad_km=30):
    p = pad_km / 111.32
    q = p / math.cos(math.radians(bounds[0][0]))
    return bounds[0][0] - p, bounds[1][0] + p, bounds[0][1] - q, bounds[1][1] + q


def fetch_seismic_risk(bounds, grid_size, progress_cb=None):
    """USGS kataloğu, 1970'ten bugüne M≥3. Başarısız olursa None."""
    if progress_cb:
        progress_cb("🌍 USGS deprem kataloğu taranıyor...")
    a, b, c, d = _window(bounds)
    q = urllib.parse.urlencode({
        "format": "geojson", "starttime": "1970-01-01",
        "endtime": datetime.date.today().isoformat(),
        "minlatitude": a, "maxlatitude": b, "minlongitude": c, "maxlongitude": d,
        "minmagnitude": 3.0, "orderby": "magnitude", "limit": 5000})
    try:
        feats = get_json(f"{USGS_API}?{q}", timeout=25)["features"]
    except Exception as e:
        print(f"[Seismic] USGS hatası: {e}")
        return None
    ev = []
    for f in feats:
        g, m = f["geometry"]["coordinates"], f["properties"].get("mag")
        if m is not None:
            ev.append((g[1], g[0], m, max(0, g[2] if g[2] is not None else 10)))
    grid = seismic_field(ev, bounds, grid_size)
    print(f"[Seismic] ✓ USGS {len(ev)} deprem | ort {grid.mean():.2f} maks {grid.max():.2f}")
    return grid
