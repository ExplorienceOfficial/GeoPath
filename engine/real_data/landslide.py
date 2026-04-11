"""
GeoPath Engine — Heyelan Risk Modeli (Landslide Risk)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Eğim + zemin doygunluğu + hidroloji + sismik aktivite birleştirilerek
heyelan duyarlılık haritası üretir.

Basitleştirilmiş Newmark yönteminden esinlenmiştir.
Türkiye'nin %27'si heyelan duyarlı alandır.
"""

import numpy as np


def calculate_landslide_risk(layers, season_info=None):
    """
    Birleşik heyelan duyarlılık haritası üretir.

    Parameters
    ----------
    layers : dict — slope, soil, hydrology, seismic katmanları (0-1 arası)
    season_info : dict — mevsimsel çarpanlar

    Returns
    -------
    dict : {
        grid: np.ndarray (0-1),
        critical_points: list,
        stats: dict
    }
    """
    slope = layers.get("slope", np.zeros((180, 180)))
    soil = layers.get("soil", np.zeros((180, 180)))
    hydro = layers.get("hydrology", np.zeros((180, 180)))
    seismic = layers.get("seismic", np.zeros((180, 180)))

    gs = slope.shape[0]

    # ── Heyelan Duyarlılık Formülü ──
    # Ağırlıklar: Eğim %40, Zemin %25, Hidroloji %20, Sismik %15
    # Kaynak: Türkiye Heyelan Duyarlılık Haritası parametreleri
    w_slope = 0.40
    w_soil = 0.25
    w_hydro = 0.20
    w_seismic = 0.15

    landslide_grid = (
        slope * w_slope +
        soil * w_soil +
        hydro * w_hydro +
        seismic * w_seismic
    )

    # Mevsimsel çarpan (ilkbahar ve sonbahar heyelan riskini artırır)
    season_mult = 1.0
    if season_info:
        label = season_info.get("label", "").lower()
        if "ilkbahar" in label or "spring" in label:
            season_mult = 1.4
        elif "sonbahar" in label or "autumn" in label:
            season_mult = 1.3
        elif "kış" in label or "winter" in label:
            season_mult = 1.1

    landslide_grid = np.clip(landslide_grid * season_mult, 0, 1)

    # Eğim eşiği: %25'in altındaki düz alanlar heyelan riski çok düşük
    flat_mask = slope < 0.25
    landslide_grid[flat_mask] *= 0.3

    # ── Kritik heyelan noktaları tespit et ──
    critical_points = []
    threshold = 0.6
    # Grid'i 10x10 bloklara böl ve yüksek risk bölgeleri bul
    block = max(1, gs // 10)
    for by in range(0, gs, block):
        for bx in range(0, gs, block):
            region = landslide_grid[by:by+block, bx:bx+block]
            if region.size > 0 and np.mean(region) > threshold:
                cy, cx = by + block // 2, bx + block // 2
                critical_points.append({
                    "grid_y": int(cy), "grid_x": int(cx),
                    "risk": round(float(np.mean(region)), 3),
                    "max_risk": round(float(np.max(region)), 3),
                    "area_pct": round(float(np.sum(region > threshold) / region.size * 100), 1)
                })

    # ── İstatistikler ──
    stats = {
        "mean_risk": round(float(np.mean(landslide_grid)), 3),
        "max_risk": round(float(np.max(landslide_grid)), 3),
        "high_risk_pct": round(float(np.sum(landslide_grid > 0.6) / landslide_grid.size * 100), 1),
        "very_high_risk_pct": round(float(np.sum(landslide_grid > 0.8) / landslide_grid.size * 100), 1),
        "critical_zones": len(critical_points),
        "season_multiplier": season_mult,
    }

    return {
        "grid": landslide_grid,
        "critical_points": sorted(critical_points, key=lambda x: x["risk"], reverse=True),
        "stats": stats,
    }


def landslide_report_text(stats):
    """Heyelan istatistiklerinden Türkçe rapor metni üretir."""
    risk = stats["mean_risk"] * 100
    high = stats["high_risk_pct"]
    zones = stats["critical_zones"]

    if risk < 20:
        level = "Çok Düşük"
        emoji = "🟢"
        comment = "Bölgede heyelan duyarlılığı minimum seviyede."
    elif risk < 40:
        level = "Düşük"
        emoji = "🟡"
        comment = "Sınırlı heyelan riski mevcut. Standart önlemler yeterli."
    elif risk < 60:
        level = "Orta"
        emoji = "🟠"
        comment = "Heyelan riski orta düzeyde. İstinat duvarı ve drenaj planlanmalı."
    elif risk < 80:
        level = "Yüksek"
        emoji = "🔴"
        comment = "Yüksek heyelan riski! Detaylı jeoteknik etüd zorunlu. Kazıklı temel önerilir."
    else:
        level = "Çok Yüksek"
        emoji = "⛔"
        comment = "Çok yüksek heyelan riski! Güzergah değişikliği veya tünel çözümü değerlendirilmeli."

    return {
        "level": level,
        "emoji": emoji,
        "score": round(risk),
        "comment": comment,
        "detail": f"Bölgenin %{high}'i yüksek heyelan riski taşıyor. {zones} kritik heyelan bölgesi tespit edildi.",
    }
