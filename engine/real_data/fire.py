"""
GeoPath Engine — NASA FIRMS Anlık Yangın Tespit Modülü
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Veri Kaynağı : NASA FIRMS (Fire Information for Resource Management System)
               MODIS & VIIRS uydu termal algılayıcıları
Lisans       : Public Domain (ABD Hükümeti — NASA)
Ticari Kullanım: ✅ Tamamen serbesttir.

API Anahtarı : NASA FIRMS kullanmak için ücretsiz bir MAP_KEY gereklidir.
               https://firms.modaps.eosdis.nasa.gov/api/area/
               Anahtar, ortam değişkeni olarak ayarlanabilir: NASA_FIRMS_KEY
               Anahtar yoksa yangın tespiti devre dışı kalır (hata vermez).
"""

import numpy as np
import urllib.request
import urllib.parse
import json
import ssl
import os
import csv
import io

_ssl_ctx = ssl.create_default_context()
_ssl_ctx.check_hostname = False
_ssl_ctx.verify_mode = ssl.CERT_NONE

# NASA FIRMS API — Güncel v2 endpoint
FIRMS_BASE = "https://firms.modaps.eosdis.nasa.gov/api/area/csv"
REQUEST_TIMEOUT = 20

# Ücretsiz API anahtarı (https://firms.modaps.eosdis.nasa.gov/api/ adresinden alınır)
DEFAULT_API_KEY = "aa771d612cfc823eddaad749c6fb488c"


def fetch_active_fires(bounds, api_key=None, days=2, progress_cb=None):
    """
    NASA FIRMS'ten bölgedeki aktif yangın noktalarını çeker.

    Parameters
    ----------
    bounds : [[min_lat, min_lng], [max_lat, max_lng]]
    api_key : str — NASA FIRMS MAP_KEY
    days : int — Son kaç günlük veri (1-10)
    progress_cb : callable(str)

    Returns
    -------
    list[dict] : Yangın noktaları listesi. Hata durumunda boş liste.
    """
    key = api_key or os.environ.get("NASA_FIRMS_KEY", DEFAULT_API_KEY)
    if not key:
        print("[Fire] NASA FIRMS API anahtarı yok — devre dışı")
        return []

    if progress_cb:
        progress_cb("🔥 Aktif orman yangını riskleri kontrol ediliyor...")

    days = max(1, min(10, days))

    # Koordinatları doğru formata çevir: west,south,east,north (lng,lat,lng,lat)
    west = round(bounds[0][1], 4)
    south = round(bounds[0][0], 4)
    east = round(bounds[1][1], 4)
    north = round(bounds[1][0], 4)

    # Alan çok büyük olmamalı (FIRMS max ~10 derece genişlik)
    if abs(east - west) > 10 or abs(north - south) > 10:
        cx, cy = (west + east) / 2, (south + north) / 2
        west, east = round(cx - 5, 4), round(cx + 5, 4)
        south, north = round(cy - 5, 4), round(cy + 5, 4)

    area_str = f"{west},{south},{east},{north}"

    # Sırayla farklı kaynakları dene (güncel source ID'leri)
    sources = ["VIIRS_SNPP_NRT", "VIIRS_NOAA20_NRT", "MODIS_NRT", "VIIRS_SNPP_SP"]
    raw = None

    for source in sources:
        url = f"{FIRMS_BASE}/{key}/{source}/{area_str}/{days}"
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": "GeoPath-PRO/3.0 (+https://geopath.app)",
                "Accept": "text/csv"
            })
            with urllib.request.urlopen(req, context=_ssl_ctx, timeout=REQUEST_TIMEOUT) as resp:
                raw = resp.read().decode()
                if raw and not raw.startswith("<!") and "error" not in raw.lower() and len(raw) > 50:
                    print(f"[Fire] {source} kaynağından veri alındı")
                    break
                else:
                    print(f"[Fire] {source} geçersiz yanıt, diğer kaynak deneniyor...")
                    raw = None
        except urllib.error.HTTPError as he:
            print(f"[Fire] {source} HTTP {he.code}: {he.reason}")
            raw = None
        except Exception as e:
            print(f"[Fire] {source} hatası: {e}")
            raw = None

    if not raw:
        print("[Fire] Tüm FIRMS kaynakları başarısız — yangın verisi devre dışı")

        return []

    # CSV yanıtını ayrıştır
    fires = []
    try:
        reader = csv.DictReader(io.StringIO(raw))
        for row in reader:
            try:
                lat = float(row.get("latitude", 0))
                lng = float(row.get("longitude", 0))
                brightness = float(row.get("bright_ti4", row.get("brightness", 0)))
                confidence = row.get("confidence", "nominal")
                acq_date = row.get("acq_date", "")

                if (bounds[0][0] <= lat <= bounds[1][0] and
                        bounds[0][1] <= lng <= bounds[1][1]):
                    fires.append({
                        "lat": lat, "lng": lng,
                        "brightness": brightness,
                        "confidence": confidence,
                        "date": acq_date,
                    })
            except (ValueError, TypeError):
                continue

    except Exception as e:
        print(f"[Fire] FIRMS veri ayrıştırma hatası: {e}")
        if raw:
            print(f"[Fire] Yanıt başlangıcı: {raw[:300]}")
        return []

    print(f"[Fire] ✓ {len(fires)} aktif yangın noktası tespit edildi")
    return fires


def fires_to_grid(fires, bounds, grid_size):
    """
    Yangın noktalarını grid üzerinde tehlike alanı olarak işaretler.

    Returns
    -------
    np.ndarray : grid_size × grid_size, 0-1 arasında yangın tehlike haritası
    """
    import math

    gs = grid_size
    fire_grid = np.zeros((gs, gs), dtype=np.float64)

    if not fires:
        return fire_grid

    for fire in fires:
        lat = fire["lat"]
        lng = fire["lng"]

        lat_range = bounds[1][0] - bounds[0][0]
        lng_range = bounds[1][1] - bounds[0][1]
        if lat_range == 0 or lng_range == 0:
            continue

        y = int((bounds[1][0] - lat) / lat_range * (gs - 1))
        x = int((lng - bounds[0][1]) / lng_range * (gs - 1))
        y = max(0, min(gs - 1, y))
        x = max(0, min(gs - 1, x))

        # Parlaklığa göre tehlike yarıçapı (yüksek sıcaklık = büyük yangın)
        brightness = fire.get("brightness", 300)
        radius = max(3, min(15, int((brightness - 280) / 20)))
        intensity = min(1.0, (brightness - 280) / 100)

        # Güvenilirlik çarpanı
        conf = fire.get("confidence", "nominal")
        if conf in ("high", "h"):
            conf_mult = 1.0
        elif conf in ("nominal", "n"):
            conf_mult = 0.7
        else:
            conf_mult = 0.4

        # Etki alanı uygula
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                ny, nx = y + dy, x + dx
                if 0 <= ny < gs and 0 <= nx < gs:
                    dist = math.sqrt(dy ** 2 + dx ** 2)
                    if dist <= radius:
                        val = intensity * conf_mult * math.exp(-(dist ** 2) / (2 * (radius / 2) ** 2))
                        fire_grid[ny, nx] = min(1.0, fire_grid[ny, nx] + val)

    return np.clip(fire_grid, 0, 1)
