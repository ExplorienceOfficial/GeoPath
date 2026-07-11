"""
GeoPath Engine — Arazi Katman Üreteci (Terrain Layer Generator)
Her katman 0-1 arasında normalize edilmiş 2D numpy dizisi döndürür.
"""
import numpy as np

def _upsample(small, rows, cols):
    """Küçük bir gridi bilinear interpolasyonla büyütür (vektörize)."""
    sr, sc = small.shape
    y = np.linspace(0, sr - 1, rows)
    x = np.linspace(0, sc - 1, cols)
    y0 = np.floor(y).astype(int); y1 = np.minimum(y0 + 1, sr - 1)
    x0 = np.floor(x).astype(int); x1 = np.minimum(x0 + 1, sc - 1)
    fy = (y - y0).reshape(-1, 1)
    fx = (x - x0).reshape(1, -1)
    return (small[np.ix_(y0, x0)] * (1 - fy) * (1 - fx) +
            small[np.ix_(y1, x0)] * fy * (1 - fx) +
            small[np.ix_(y0, x1)] * (1 - fy) * fx +
            small[np.ix_(y1, x1)] * fy * fx)

def _octave_noise(rows, cols, octaves=4, base=6):
    """Çoklu frekans katmanlı doğal görünümlü gürültü üretir."""
    result = np.zeros((rows, cols))
    amp = 1.0; total = 0.0
    for i in range(octaves):
        sc = max(3, base + i * 3)
        small = np.random.rand(sc, sc)
        result += amp * _upsample(small, rows, cols)
        total += amp; amp *= 0.5
    return result / total

def generate_layers(rows, cols, seed=None):
    """
    6 analiz katmanı üretir. Her biri [0, 1] aralığında normalize edilmiştir.
    Returns: dict  {name: 2D np.array}
    """
    if seed is not None:
        np.random.seed(seed)

    yy, xx = np.meshgrid(np.arange(rows), np.arange(cols), indexing='ij')

    # 1. YÜKSEKLİK (Elevation) — metre cinsinden ham veri
    elevation = _octave_noise(rows, cols, 5, 5) * 2500 + 200

    # 2. EĞİM (Slope) — yükseklik gradyanından türetilir
    gy, gx = np.gradient(elevation)
    slope = np.sqrt(gy**2 + gx**2)
    slope = np.clip(slope / np.percentile(slope, 98), 0, 1)

    # 3. SİSMİK RİSK — temel gürültü + fay hatları
    seismic = _octave_noise(rows, cols, 3, 5) * 0.3
    for _ in range(np.random.randint(3, 6)):
        angle = np.random.uniform(0, np.pi)
        offset = np.random.uniform(-0.3, 0.3) * rows
        dist = np.abs(np.cos(angle) * (yy - rows / 2) + np.sin(angle) * (xx - cols / 2) - offset)
        width = np.random.uniform(6, 18)
        seismic = np.maximum(seismic, np.clip(1 - dist / width, 0, 1) * 0.9)
    seismic = np.clip(seismic, 0, 1)

    # 4. ZEMİN SAĞLAMLIĞI (Soil) — farklı frekans gürültüsü
    soil = _octave_noise(rows, cols, 3, 8)
    soil = np.clip(soil, 0, 1)

    # 5. HİDROLOJİ (Su Kaynakları) — alçak alanlar + vadi dipleri
    norm_elev = (elevation - elevation.min()) / (elevation.max() - elevation.min() + 1e-9)
    hydro_base = np.clip(1 - norm_elev - 0.35, 0, 1) * 1.5
    # Rastgele nehir kanalları
    for _ in range(np.random.randint(2, 5)):
        angle = np.random.uniform(0, np.pi)
        offset = np.random.uniform(-0.4, 0.4) * rows
        dist = np.abs(np.cos(angle) * (yy - rows / 2) + np.sin(angle) * (xx - cols / 2) - offset)
        hydro_base = np.maximum(hydro_base, np.clip(1 - dist / 4, 0, 1) * 0.8)
    hydrology = np.clip(hydro_base, 0, 1)

    # 6. BİTKİ ÖRTÜSÜ (Vegetation) — orta yükseklik + gürültü
    vegetation = _octave_noise(rows, cols, 3, 6) * (1 - slope * 0.7)
    vegetation = np.clip(vegetation, 0, 1)

    # 7. YERLEŞIM ALANI (Settlement) — gaussian kümeler
    settlement = np.zeros((rows, cols))
    for _ in range(np.random.randint(4, 9)):
        cy = np.random.randint(min(15, rows - 1), max(16, rows - 15)) if rows > 30 else np.random.randint(0, rows)
        cx = np.random.randint(min(15, cols - 1), max(16, cols - 15)) if cols > 30 else np.random.randint(0, cols)
        r = np.random.uniform(8, 22)
        dist = np.sqrt((yy - cy)**2 + (xx - cx)**2)
        settlement += np.exp(-(dist**2) / (2 * r**2))
    if settlement.max() > 0:
        settlement = settlement / settlement.max()

    restricted = np.logical_or(slope > 0.8, hydrology > 0.7).astype(float)

    return {
        "elevation": elevation,
        "slope": slope,
        "seismic": seismic,
        "soil": soil,
        "hydrology": hydrology,
        "vegetation": vegetation,
        "settlement": settlement,
        "restricted": restricted
    }
