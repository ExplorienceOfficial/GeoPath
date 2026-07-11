"""
GeoPath Engine — AFAD Deprem Dairesi Sismik Risk Verisi
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Veri Kaynağı : T.C. AFAD (Afet ve Acil Durum Yönetimi Başkanlığı)
               Deprem Dairesi — Kandilli ile ortak veri
API          : https://deprem.afad.gov.tr/apiv2/event/filter
Lisans       : Kamu verisi — ticari kısıtlama yoktur.
Ticari Kullanım: ✅ Serbesttir (Kamu bilgilendirme verisi).

NOT: AFAD API'si Türkiye odaklıdır. Türkiye dışındaki bölgelerde
     USGS verileri kullanılmaya devam eder.
     Türkiye içi bölgelerde AFAD + USGS birleştirilir (daha doğru sonuç).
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

AFAD_API = "https://deprem.afad.gov.tr/apiv2/event/filter"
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
    Deprem noktasının etrafına büyüklük ve derinliğe bağlı
    sismik risk alanı uygular.
    """
    gs = grid.shape[0]
    radius = int(max(2, magnitude ** 1.8))
    radius = min(radius, gs // 3)

    # Yüzeysel depremler daha tehlikeli
    depth_factor = max(0.3, 1.0 - (depth_km / 100.0))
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


def _is_in_turkey(bounds):
    """Bounding box'ın Türkiye sınırları içinde olup olmadığını kontrol eder."""
    # Türkiye yaklaşık: 36°N-42°N, 26°E-45°E
    center_lat = (bounds[0][0] + bounds[1][0]) / 2
    center_lng = (bounds[0][1] + bounds[1][1]) / 2
    return (35.5 <= center_lat <= 42.5) and (25.5 <= center_lng <= 45.5)


def fetch_afad_seismic(bounds, grid_size, progress_cb=None):
    """
    AFAD Deprem Dairesi'nden Türkiye'ye özel sismik risk verisini çeker.

    Parameters
    ----------
    bounds : [[min_lat, min_lng], [max_lat, max_lng]]
    grid_size : int
    progress_cb : callable(str)

    Returns
    -------
    np.ndarray : grid_size × grid_size, 0-1 normalize sismik risk
                 Türkiye dışında veya hata durumunda None döner.
    """
    if not _is_in_turkey(bounds):
        print("[AFAD] Bölge Türkiye dışında — AFAD verisi atlanıyor")
        return None

    if progress_cb:
        progress_cb("🇹🇷 Yerel sismik aktivite verileri derleniyor...")

    # Sorgulama alanını genişlet (yakın fay etkisi için)
    lat_pad = (bounds[1][0] - bounds[0][0]) * 0.5
    lng_pad = (bounds[1][1] - bounds[0][1]) * 0.5

    # Son 20 yıl, M2.0+
    end_time = datetime.datetime.utcnow()
    start_time = end_time - datetime.timedelta(days=20 * 365)

    params = {
        "start": start_time.strftime("%Y-%m-%dT00:00:00"),
        "end": end_time.strftime("%Y-%m-%dT23:59:59"),
        "minlat": round(bounds[0][0] - lat_pad, 4),
        "maxlat": round(bounds[1][0] + lat_pad, 4),
        "minlon": round(bounds[0][1] - lng_pad, 4),
        "maxlon": round(bounds[1][1] + lng_pad, 4),
        "minmag": 2.0,
        "maxmag": 10.0,
        "limit": 3000,
        "orderby": "timedesc",
    }

    url = f"{AFAD_API}?{urllib.parse.urlencode(params)}"

    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": "GeoPath/2.0",
            "Accept": "application/json"
        })
        with urllib.request.urlopen(req, context=_ssl_ctx, timeout=REQUEST_TIMEOUT) as resp:
            raw = resp.read().decode("utf-8-sig")  # AFAD bazen BOM ile döner
            data = json.loads(raw)
    except Exception as e:
        print(f"[AFAD] API hatası: {e}")
        return None

    # AFAD yanıt formatları değişebilir, esnek ayrıştırma
    events = []
    if isinstance(data, list):
        events = data
    elif isinstance(data, dict):
        events = data.get("result", data.get("events", data.get("data", [])))

    print(f"[AFAD] {len(events)} deprem kaydı alındı")

    # ── Risk gridi oluştur ──
    gs = grid_size
    seismic = np.zeros((gs, gs), dtype=np.float64)

    if not events:
        print("[AFAD] ✓ AFAD'da bu bölgede deprem kaydı yok")
        return seismic

    parsed = 0
    for evt in events:
        try:
            # AFAD alan isimleri
            lat = float(evt.get("latitude", evt.get("lat", 0)))
            lng = float(evt.get("longitude", evt.get("lon", evt.get("lng", 0))))
            mag = float(evt.get("magnitude", evt.get("mag", evt.get("ml", 2.0))))
            depth = float(evt.get("depth", evt.get("depth_km", 10.0)))

            if lat == 0 or lng == 0:
                continue

            gy, gx = _ll_to_grid(lat, lng, bounds, gs)
            _apply_seismic_field(seismic, gy, gx, mag, depth)
            parsed += 1
        except (ValueError, TypeError, KeyError):
            continue

    # Normalize
    mx = seismic.max()
    if mx > 1:
        seismic /= mx

    seismic = np.clip(seismic, 0, 1)

    print(f"[AFAD] ✓ {parsed} deprem işlendi | Maks risk: {seismic.max():.2f} | Ort: {seismic.mean():.3f}")
    return seismic


def merge_seismic_grids(usgs_grid, afad_grid):
    """
    USGS ve AFAD sismik risk gridlerini birleştirir.
    Her hücrede en yüksek risk değerini alır (maksimum birleştirme).
    """
    if usgs_grid is None and afad_grid is None:
        return None
    if usgs_grid is None:
        return afad_grid
    if afad_grid is None:
        return usgs_grid

    # İki kaynaktan en yüksek riski al
    merged = np.maximum(usgs_grid, afad_grid)
    print(f"[Seismic] ✓ USGS + AFAD birleştirildi → Maks: {merged.max():.2f}")
    return merged
