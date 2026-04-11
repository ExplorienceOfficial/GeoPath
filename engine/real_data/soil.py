"""
GeoPath Engine — Zemin Sağlamlık Tahmini (Soil Bearing Capacity Estimator)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Veri Kaynağı : Yükseklik, eğim ve hidroloji katmanlarından türetilmiş
               mühendislik hesabı (herhangi bir dış API kullanılmaz).
Lisans       : Kendi algoritmamız — ticari kısıtlama yoktur.

Prensipler (Geoteknik Mühendisliği Temel Kuralları):
  1. Yüksek eğimli yamaçlar → kayalık/sert zemin ama stabilite riski
  2. Düşük kotlu sulak alanlar → kil/silt zemin, düşük taşıma kapasitesi
  3. Orta yükseklik, düşük eğim → iyi zemin (alüvyon/kaya karışımı)
  4. Su kaynağı yakınlığı → zemin suya doygun, oturma riski
  5. Çok yüksek rakım → donmuş/kayalık zemin, kazı zorluğu
"""

import numpy as np


def estimate_soil_risk(elevation, slope, hydrology=None):
    """
    Yükseklik, eğim ve hidroloji katmanlarından zemin sağlamlık
    risk haritası türetir.

    Parameters
    ----------
    elevation : np.ndarray — Metre cinsinden yükseklik
    slope : np.ndarray — 0-1 normalize eğim
    hydrology : np.ndarray veya None — 0-1 normalize su yakınlığı

    Returns
    -------
    np.ndarray : 0-1 normalize zemin riski (1 = çok riskli, 0 = sağlam)
    """
    gs = elevation.shape[0]
    soil = np.zeros((gs, gs), dtype=np.float64)

    # ── 1. Yükseklik etkisi ──
    # Normalize et (0-1)
    e_min, e_max = elevation.min(), elevation.max()
    e_range = e_max - e_min if e_max > e_min else 1.0
    norm_elev = (elevation - e_min) / e_range

    # Çok düşük rakım (denize yakın, bataklık potansiyeli): yüksek risk
    low_elev_risk = np.clip(1.0 - norm_elev * 3, 0, 1) * 0.4

    # Çok yüksek rakım (kayalık, donma): orta risk
    high_elev_risk = np.clip(norm_elev - 0.7, 0, 1) * 0.3

    soil += low_elev_risk + high_elev_risk

    # ── 2. Eğim etkisi ──
    # Dik yamaçlar → heyelan riski, zayıf zemin stabilitesi
    slope_risk = np.clip(slope - 0.2, 0, 1) * 0.5
    soil += slope_risk

    # ── 3. Hidroloji etkisi ──
    if hydrology is not None:
        # Su yakınlığı → zemin suya doygun, oturma/çökme riski
        water_risk = hydrology * 0.4
        soil += water_risk

    # ── 4. Eğim + su kombinasyonu (en tehlikeli durum) ──
    # Dik yamaç + su yakınlığı = toprak kayması (heyelan)
    if hydrology is not None:
        landslide_risk = slope * hydrology * 0.3
        soil += landslide_risk

    # ── 5. Doğal varyasyon (küçük salınım) ──
    # Gerçek dünyada zemin homojen değildir, küçük rastgele
    # farklılıklar ekle (tekrarlanabilirlik için seed)
    seed_val = int(abs(elevation.mean() * 100)) % 100000
    rng = np.random.RandomState(seed_val)
    noise = rng.rand(gs, gs) * 0.08
    soil += noise

    # Normalize (0-1)
    soil = np.clip(soil, 0, 1)

    print(f"[Soil] ✓ Zemin riski: min={soil.min():.2f} maks={soil.max():.2f} ort={soil.mean():.3f}")
    return soil
