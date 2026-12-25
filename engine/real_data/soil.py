"""
GeoPath Engine — Zemin Riski Tahmini
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Eğim ve su yakınlığından türetilen ön tahmin katmanıdır; jeoteknik etüt veya jeoloji
haritası verisi DEĞİLDİR. Sondaj noktalarını önceliklendirmek için kullanılır.

  • Düz ve suya yakın tabanlar → alüvyon, yumuşak/suya doygun zemin
  • Çok dik yamaçlar           → stabilite riski
  • Dik + ıslak                → heyelan eğilimi
"""
import numpy as np


def estimate_soil_risk(elevation, slope, hydrology=None, flood_risk=None):
    """slope: 0–1 (1 = %45 arazi eğimi). Döner: 0–1 zemin riski."""
    water = np.zeros_like(slope) if hydrology is None else hydrology
    if flood_risk is not None:
        water = np.maximum(water, flood_risk)
    flat = np.clip(1 - slope / 0.12, 0, 1)            # ~%5 eğime kadar taban arazi
    steep = np.clip((slope - 0.5) / 0.5, 0, 1)        # %22 eğimden sonra artar
    soil = 0.15 + 0.10 * flat + 0.55 * flat * water + 0.25 * water + 0.45 * steep + 0.4 * slope * water
    return np.clip(soil, 0, 1)
