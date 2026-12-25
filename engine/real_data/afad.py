"""
GeoPath Engine — AFAD Deprem Kataloğu (Türkiye)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Kaynak: AFAD Deprem Dairesi açık veri servisi (deprem.afad.gov.tr)
"""
import datetime
import urllib.parse

import numpy as np

from engine.net import get_json
from engine.real_data.seismic import _window, seismic_field

AFAD_API = "https://deprem.afad.gov.tr/apiv2/event/filter"


def _is_in_turkey(bounds):
    lat = (bounds[0][0] + bounds[1][0]) / 2
    lng = (bounds[0][1] + bounds[1][1]) / 2
    return 35.5 <= lat <= 42.5 and 25.5 <= lng <= 45.5


def fetch_afad_seismic(bounds, grid_size, progress_cb=None):
    """Son 20 yıl M≥2.5. Türkiye dışında veya hata durumunda None."""
    if not _is_in_turkey(bounds):
        return None
    if progress_cb:
        progress_cb("🇹🇷 AFAD deprem kataloğu taranıyor...")
    a, b, c, d = _window(bounds)
    now = datetime.datetime.now()
    q = urllib.parse.urlencode({
        "start": (now - datetime.timedelta(days=20 * 365)).strftime("%Y-%m-%dT00:00:00"),
        "end": now.strftime("%Y-%m-%dT23:59:59"),
        "minlat": round(a, 4), "maxlat": round(b, 4), "minlon": round(c, 4), "maxlon": round(d, 4),
        "minmag": 2.5, "limit": 5000, "orderby": "timedesc"})
    try:
        # AFAD sertifikasının kökü (Kamu SM) Python/Windows deposunda yok; istek
        # yalnızca herkese açık koordinat aralığı içerir.
        data = get_json(f"{AFAD_API}?{q}", timeout=25, verify=False)
    except Exception as e:
        print(f"[AFAD] API hatası: {e}")
        return None
    rows = data if isinstance(data, list) else (data.get("result") or data.get("data") or [])
    ev = []
    for r in rows:
        try:
            ev.append((float(r["latitude"]), float(r["longitude"]),
                       float(r["magnitude"]), max(0.0, float(r.get("depth") or 10))))
        except (KeyError, TypeError, ValueError):
            continue
    if not ev:
        # Servis zaman zaman boş liste döndürüyor. Bu "deprem yok" kanıtı değildir;
        # sıfır risk uydurmak yerine kaynak yok sayılır.
        print("[AFAD] Servis kayıt döndürmedi — kaynak kullanılmıyor")
        return None
    grid = seismic_field(ev, bounds, grid_size)
    print(f"[AFAD] ✓ {len(ev)} deprem | ort {grid.mean():.2f} maks {grid.max():.2f}")
    return grid


def merge_seismic_grids(usgs_grid, afad_grid):
    """Aynı depremler iki katalogda da bulunduğu için toplanmaz, en yükseği alınır."""
    grids = [g for g in (usgs_grid, afad_grid) if g is not None]
    return np.maximum.reduce(grids) if grids else None
