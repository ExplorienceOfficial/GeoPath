"""
GeoPath Engine — Gerçek Yükseklik ve Eğim Verisi Çekici
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Veri Kaynağı : OpenTopoData API  →  NASA SRTM 30m DEM
Lisans       : Public Domain (ABD Hükümeti — NASA/USGS)
Ticari Kullanım: ✅ Serbesttir, telif ücreti yoktur.
Üretim Notu  : Yüksek trafikli dağıtım için opentopodata sunucusu
               kendinize ait bir makinede barındırılabilir (self-host).
               https://www.opentopodata.org/#host-your-own
"""

import numpy as np
import urllib.request
import urllib.parse
import json
import ssl
import time

# ── SSL bağlamı (kurumsal proxy/firewall sorunlarını önler) ──
_ssl_ctx = ssl.create_default_context()
_ssl_ctx.check_hostname = False
_ssl_ctx.verify_mode = ssl.CERT_NONE

# ── Yapılandırma ──
# Üretim ortamında kendi sunucunuzu kullanmak için bu URL'yi değiştirin.
API_BASE = "https://api.opentopodata.org/v1/srtm30m"
BATCH_SIZE = 100        # API başına maks konum sayısı
RATE_DELAY = 1.15       # İstekler arası bekleme (saniye)
REQUEST_TIMEOUT = 20    # Bağlantı zaman aşımı (saniye)


def _upsample(small, rows, cols):
    """Küçük 2D matrisi bilinear interpolasyon ile büyütür."""
    sr, sc = small.shape
    if sr < 2 or sc < 2:
        return np.full((rows, cols), small.mean())
    y = np.linspace(0, sr - 1, rows)
    x = np.linspace(0, sc - 1, cols)
    y0 = np.floor(y).astype(int)
    y1 = np.minimum(y0 + 1, sr - 1)
    x0 = np.floor(x).astype(int)
    x1 = np.minimum(x0 + 1, sc - 1)
    fy = (y - y0).reshape(-1, 1)
    fx = (x - x0).reshape(1, -1)
    return (small[np.ix_(y0, x0)] * (1 - fy) * (1 - fx) +
            small[np.ix_(y1, x0)] * fy * (1 - fx) +
            small[np.ix_(y0, x1)] * (1 - fy) * fx +
            small[np.ix_(y1, x1)] * fy * fx)


def fetch_elevation(bounds, grid_size, sample_size=60, progress_cb=None):
    """
    Bölgenin gerçek yükseklik (DEM) verisini çeker ve eğim haritası üretir.

    Parameters
    ----------
    bounds : [[min_lat, min_lng], [max_lat, max_lng]]
    grid_size : int — Çıktı matris boyutu (grid_size × grid_size)
    sample_size : int — API'den çekilecek örnekleme noktası boyutu (sample×sample)
    progress_cb : callable(str) — İlerleme geri bildirimi (opsiyonel)

    Returns
    -------
    (elevation, slope) : tuple[np.ndarray, np.ndarray]
        elevation : metre cinsinden yükseklik (grid_size × grid_size)
        slope     : 0-1 normalize eğim (grid_size × grid_size)
    """
    if progress_cb:
        progress_cb("📡 Yükseklik verileri çekiliyor (NASA SRTM)...")

    # Grid noktalarını oluştur
    # Satır 0 = kuzey (max_lat), Satır N = güney (min_lat)
    lats = np.linspace(bounds[1][0], bounds[0][0], sample_size)   # Kuzey → Güney
    lngs = np.linspace(bounds[0][1], bounds[1][1], sample_size)   # Batı  → Doğu

    points = []
    for lat in lats:
        for lng in lngs:
            points.append((lat, lng))

    # API çağrıları (batch'ler halinde)
    all_elevations = []
    total_batches = (len(points) + BATCH_SIZE - 1) // BATCH_SIZE

    for batch_idx in range(0, len(points), BATCH_SIZE):
        batch = points[batch_idx:batch_idx + BATCH_SIZE]
        batch_num = batch_idx // BATCH_SIZE + 1

        if progress_cb:
            progress_cb(f"📡 Yükseklik verisi: {batch_num}/{total_batches}")

        loc_str = "|".join(f"{lat:.6f},{lng:.6f}" for lat, lng in batch)
        url = f"{API_BASE}?locations={urllib.parse.quote(loc_str)}"

        try:
            req = urllib.request.Request(url, headers={"User-Agent": "GeoPath/2.0"})
            with urllib.request.urlopen(req, context=_ssl_ctx, timeout=REQUEST_TIMEOUT) as resp:
                data = json.loads(resp.read().decode())

            for result in data.get("results", []):
                elev = result.get("elevation")
                all_elevations.append(float(elev) if elev is not None else 0.0)

            # Eksik sonuç varsa sıfırla doldur
            expected = len(batch)
            received = len(data.get("results", []))
            if received < expected:
                all_elevations.extend([0.0] * (expected - received))

        except Exception as e:
            print(f"[Elevation] Batch {batch_num} hata: {e}")
            all_elevations.extend([0.0] * len(batch))

        # API hız sınırına uy
        if batch_idx + BATCH_SIZE < len(points):
            time.sleep(RATE_DELAY)

    # 2D matrise dönüştür
    if len(all_elevations) != sample_size * sample_size:
        print(f"[Elevation] Beklenen {sample_size**2} nokta, alınan {len(all_elevations)}")
        # Eksik/fazla düzelt
        all_elevations = all_elevations[:sample_size * sample_size]
        while len(all_elevations) < sample_size * sample_size:
            all_elevations.append(0.0)

    elev_small = np.array(all_elevations, dtype=np.float64).reshape(sample_size, sample_size)

    # Tam grid boyutuna interpolasyon (upsample)
    elevation = _upsample(elev_small, grid_size, grid_size)

    # Eğim hesapla (yükseklik gradyanı)
    gy, gx = np.gradient(elevation)
    slope_raw = np.sqrt(gy ** 2 + gx ** 2)
    p98 = np.percentile(slope_raw, 98)
    slope = np.clip(slope_raw / (p98 + 1e-9), 0, 1)

    print(f"[Elevation] ✓ Yükseklik: {elevation.min():.0f}m – {elevation.max():.0f}m | Maks eğim: {slope.max():.2f}")
    return elevation, slope
