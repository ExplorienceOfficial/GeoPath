"""
GeoPath Engine — Gerçek Yükseklik ve Eğim Verisi Çekici
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Veri Kaynakları:
1. (Primary) Open-Meteo Elevation API (90m DEM, yüksek hız, 10k/gün limit)
2. (Backup)  OpenTopoData API (NASA SRTM 30m DEM)
"""

import numpy as np
import urllib.request
import urllib.parse
import json
import ssl
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

_ssl_ctx = ssl.create_default_context()
_ssl_ctx.check_hostname = False
_ssl_ctx.verify_mode = ssl.CERT_NONE

# API 1: Open-Meteo
API_OPENMETEO = "https://api.open-meteo.com/v1/elevation"
OM_BATCH_SIZE = 100

# API 2: OpenTopoData
API_OPENTOPO = "https://api.opentopodata.org/v1/srtm30m"
OT_BATCH_SIZE = 100

REQUEST_TIMEOUT = 15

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

def _fetch_batch_openmeteo(batch):
    lats = ",".join(f"{lat:.6f}" for lat, lng in batch)
    lngs = ",".join(f"{lng:.6f}" for lat, lng in batch)
    url = f"{API_OPENMETEO}?latitude={lats}&longitude={lngs}"
    req = urllib.request.Request(url, headers={"User-Agent": "GeoPath/2.0"})
    with urllib.request.urlopen(req, context=_ssl_ctx, timeout=REQUEST_TIMEOUT) as resp:
        data = json.loads(resp.read().decode())
        elevations = data.get("elevation", [])
        # Hatalı/null gelen verileri sıfırla değiştir
        elevations = [float(e) if e is not None else 0.0 for e in elevations]
        time.sleep(0.15) # Thread içi gecikme (Rate limit koruması)
        return elevations

def _fetch_batch_opentopo(batch):
    loc_str = "|".join(f"{lat:.6f},{lng:.6f}" for lat, lng in batch)
    url = f"{API_OPENTOPO}?locations={urllib.parse.quote(loc_str)}"
    req = urllib.request.Request(url, headers={"User-Agent": "GeoPath/2.0"})
    with urllib.request.urlopen(req, context=_ssl_ctx, timeout=REQUEST_TIMEOUT) as resp:
        data = json.loads(resp.read().decode())
        elevations = []
        for result in data.get("results", []):
            elev = result.get("elevation")
            elevations.append(float(elev) if elev is not None else 0.0)
        return elevations

import os
import hashlib

def _get_cache_path(bounds, sample_size):
    # Benzersiz bir önbellek anahtarı oluştur
    b_str = f"{bounds[0][0]:.4f}_{bounds[0][1]:.4f}_{bounds[1][0]:.4f}_{bounds[1][1]:.4f}_{sample_size}"
    h = hashlib.md5(b_str.encode()).hexdigest()
    os.makedirs("scratch", exist_ok=True)
    return f"scratch/elev_cache_{h}.npz"

def fetch_elevation(bounds, grid_size, sample_size=150, progress_cb=None):
    """
    Bölgenin gerçek yükseklik (DEM) verisini çeker ve eğim haritası üretir.
    Denge için örneklem boyutu 150x150 (22,500 nokta - 100m çözünürlük) olarak ayarlandı.
    """
    cache_path = _get_cache_path(bounds, sample_size)
    cache_valid = False

    if os.path.exists(cache_path):
        # 30 günlük önbellek ömrü kontrolü
        file_age_days = (time.time() - os.path.getmtime(cache_path)) / (24 * 3600)
        if file_age_days <= 30:
            cache_valid = True
        else:
            try:
                os.remove(cache_path)
            except Exception:
                pass

    if cache_valid:
        if progress_cb:
            progress_cb("📡 Yükseklik verisi hızlı bir şekilde yüklendi!")
        data = np.load(cache_path)
        elev_small = data['elev_small']
        
        # Tam grid boyutuna interpolasyon (upsample)
        elevation = _upsample(elev_small, grid_size, grid_size)

        # Eğim hesapla (yükseklik gradyanı)
        gy, gx = np.gradient(elevation)
        slope_raw = np.sqrt(gy ** 2 + gx ** 2)
        p98 = np.percentile(slope_raw, 98)
        slope = np.clip(slope_raw / (p98 + 1e-9), 0, 1)

        print(f"[Elevation] ✓ Yükseklik: {elevation.min():.0f}m – {elevation.max():.0f}m | Maks eğim: {slope.max():.2f}")
        return elevation, slope

    if progress_cb:
        progress_cb(f"📡 Yükseklik verileri ({sample_size}x{sample_size} yüksek çözünürlük) derleniyor...")

    lats = np.linspace(bounds[1][0], bounds[0][0], sample_size)
    lngs = np.linspace(bounds[0][1], bounds[1][1], sample_size)

    points = [(lat, lng) for lat in lats for lng in lngs]
    total_points = len(points)

    # 1. Aşama: OpenTopoData (Primary)
    all_elevations = [0.0] * total_points
    success = False

    try:
        batches = [(i, points[i:i + OT_BATCH_SIZE]) for i in range(0, total_points, OT_BATCH_SIZE)]
        completed = 0
        
        # OpenTopoData 1 request/sn limitine sahiptir
        for idx, batch in batches:
            res = _fetch_batch_opentopo(batch)
            if len(res) == len(batch):
                all_elevations[idx:idx + len(res)] = res
            else:
                raise Exception("Eksik veri döndü")
            
            completed += 1
            if progress_cb and completed % 5 == 0:
                progress_cb(f"📡 Veri segmentleri: {completed}/{len(batches)} tamamlandı...")
            
            time.sleep(1.15) # Rate limit koruması
        
        success = True
        if progress_cb:
            progress_cb("📡 Yükseklik verisi başarıyla derlendi!")
            
    except Exception as e:
        print(f"[Elevation] OpenTopoData başarısız oldu: {e}. Yedek olarak Open-Meteo'ya geçiliyor...")
        success = False
    
    # 2. Aşama: Fallback Open-Meteo (Backup)
    if not success:
        batches = [(i, points[i:i + OM_BATCH_SIZE]) for i in range(0, total_points, OM_BATCH_SIZE)]
        completed = 0
        
        for idx, batch in batches:
            try:
                res = _fetch_batch_openmeteo(batch)
                all_elevations[idx:idx + len(res)] = res
            except Exception as e:
                print(f"[Elevation] Open-Meteo Batch hata: {e}")
            
            completed += 1
            if progress_cb and completed % 20 == 0:
                progress_cb(f"📡 Alternatif veri segmentleri: {completed}/{len(batches)} tamamlandı...")
            
            time.sleep(0.05)

    # 2D matrise dönüştür
    elev_small = np.array(all_elevations, dtype=np.float64).reshape(sample_size, sample_size)
    
    # Cache'e kaydet
    np.savez(cache_path, elev_small=elev_small)

    # Tam grid boyutuna interpolasyon (upsample)
    elevation = _upsample(elev_small, grid_size, grid_size)

    # Eğim hesapla (yükseklik gradyanı)
    gy, gx = np.gradient(elevation)
    slope_raw = np.sqrt(gy ** 2 + gx ** 2)
    p98 = np.percentile(slope_raw, 98)
    slope = np.clip(slope_raw / (p98 + 1e-9), 0, 1)

    print(f"[Elevation] ✓ Yükseklik: {elevation.min():.0f}m – {elevation.max():.0f}m | Maks eğim: {slope.max():.2f}")
    return elevation, slope
