"""
GeoPath Engine — Çevresel Etki Değerlendirmesi (ÇED) Raporu
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Güzergah boyunca etkilenen doğal alanları analiz eder:
  - Orman alanı etkisi
  - Tarım alanı etkisi
  - Su havzası etkisi
  - Yerleşim etkisi
  - ÇED süresi ve maliyet tahmini
"""

import numpy as np


# ─── ÇED REFERANS DEĞERLERİ ───────────────────
# Yol genişliği: ~30m (2 şerit + banket + şev)
ROAD_WIDTH_M = 30
BUFFER_WIDTH_M = 50  # Yapım sırasında etkilenen ek alan

# ÇED süre referansları (ay)
CED_PROCESS_MONTHS = {
    "exempt": 0,        # Muaf
    "selection": 1,     # Seçme-Eleme
    "full": 6,          # Tam ÇED raporu
    "detailed": 12,     # Detaylı ÇED (koruma alanı)
}

# ÇED maliyet referansları (M₺)
CED_COST_BASE = 0.5     # Temel ÇED rapor maliyeti
CED_COST_PER_KM = 0.02  # km başına ek maliyet


def generate_eia_report(route, layers, bounds, grid_size, platform_width_m=ROAD_WIDTH_M - 15):
    """
    Çevresel Etki Değerlendirmesi (ÇED) raporu üretir.

    Parameters
    ----------
    route : dict — Rota analiz sonuçları
    layers : dict — Arazi katmanları
    bounds : list — Bölge sınırları
    grid_size : int

    Returns
    -------
    dict : ÇED rapor verisi
    """
    coords = route.get("coords", [])
    distance_km = route.get("distance_km", 0)
    gs = grid_size

    if not coords or distance_km == 0:
        return {"status": "empty", "impacts": [], "total_area_ha": 0}

    vegetation = layers.get("vegetation", np.zeros((gs, gs)))
    hydrology = layers.get("hydrology", np.zeros((gs, gs)))
    settlement = layers.get("settlement", np.zeros((gs, gs)))
    landcover = layers.get("landcover", np.zeros((gs, gs)))

    lat_range = bounds[1][0] - bounds[0][0]
    lng_range = bounds[1][1] - bounds[0][1]

    # ── Güzergah tampon bölgesi üzerindeki etkileri hesapla ──
    total_width_m = platform_width_m + 15 + BUFFER_WIDTH_M
    total_cells = 0
    forest_cells = 0
    farm_cells = 0
    water_cells = 0
    settlement_cells = 0

    # Her ~500m'de bir örnek al
    sample_step = max(1, len(coords) // (int(distance_km * 2) + 1))

    for i in range(0, len(coords), sample_step):
        lat, lng = coords[i]
        y = int((bounds[1][0] - lat) / lat_range * (gs - 1))
        x = int((lng - bounds[0][1]) / lng_range * (gs - 1))
        y = max(0, min(gs - 1, y))
        x = max(0, min(gs - 1, x))

        # Tampon bölge (yol + çevre etki alanı)
        cell_m = lat_range * 111320 / (gs - 1)
        buffer_cells = max(1, int(round(total_width_m / 2 / cell_m)))
        for dy in range(-buffer_cells, buffer_cells + 1):
            for dx in range(-buffer_cells, buffer_cells + 1):
                ny, nx = y + dy, x + dx
                if 0 <= ny < gs and 0 <= nx < gs:
                    total_cells += 1
                    veg_val = float(vegetation[ny, nx])
                    hydro_val = float(hydrology[ny, nx])
                    settle_val = float(settlement[ny, nx])

                    if veg_val > 0.6:
                        forest_cells += 1
                    elif 0.35 < float(landcover[ny, nx]) < 0.85:
                        farm_cells += 1
                    if hydro_val > 0.5:
                        water_cells += 1
                    if settle_val > 0.4:
                        settlement_cells += 1

    # Alanları hektara çevir (yaklaşık)
    total_area_ha = round(distance_km * 1000 * total_width_m / 10000, 1)

    if total_cells == 0:
        total_cells = 1

    forest_pct = round(forest_cells / total_cells * 100, 1)
    farm_pct = round(farm_cells / total_cells * 100, 1)
    water_pct = round(water_cells / total_cells * 100, 1)
    settle_pct = round(settlement_cells / total_cells * 100, 1)

    forest_ha = round(total_area_ha * forest_pct / 100, 2)
    farm_ha = round(total_area_ha * farm_pct / 100, 2)
    water_ha = round(total_area_ha * water_pct / 100, 2)
    settle_ha = round(total_area_ha * settle_pct / 100, 2)

    # ── Etki kartları oluştur ──
    impacts = []

    # Orman etkisi
    if forest_pct > 0:
        severity = "high" if forest_pct > 30 else "medium" if forest_pct > 10 else "low"
        impacts.append({
            "category": "Orman Alanı",
            "icon": "🌲",
            "area_ha": forest_ha,
            "percentage": forest_pct,
            "severity": severity,
            "description": f"Güzergah boyunca ~{forest_ha} hektar ormanlık alan etkilenecek.",
            "mitigation": "2 kat ağaçlandırma telafisi zorunlu (Orman Kanunu Md.17). Fidanlık maliyeti dahil.",
            "cost_million_tl": round(forest_ha * 0.05, 2),  # Ağaçlandırma + telafi
        })

    # Tarım alanı etkisi
    if farm_pct > 0:
        severity = "high" if farm_pct > 25 else "medium" if farm_pct > 10 else "low"
        impacts.append({
            "category": "Tarım Arazisi",
            "icon": "🌾",
            "area_ha": farm_ha,
            "percentage": farm_pct,
            "severity": severity,
            "description": f"~{farm_ha} hektar tarım arazisi kamulaştırılacak.",
            "mitigation": "Toprak Koruma Kurulu izni gerekli. Üst toprağın sıyrılıp depolanması zorunlu.",
            "cost_million_tl": round(farm_ha * 0.12, 2),
        })

    # Su kaynağı etkisi
    if water_pct > 0:
        severity = "high" if water_pct > 15 else "medium" if water_pct > 5 else "low"
        impacts.append({
            "category": "Su Kaynakları",
            "icon": "💧",
            "area_ha": water_ha,
            "percentage": water_pct,
            "severity": severity,
            "description": f"~{water_ha} hektar su havzası ya da dere yatağı etkileniyor.",
            "mitigation": "DSİ izni zorunlu. Çökelme havuzu ve erozyon kontrol yapıları planlanmalı.",
            "cost_million_tl": round(water_ha * 0.08, 2),
        })

    # Yerleşim etkisi
    if settle_pct > 0:
        severity = "high" if settle_pct > 20 else "medium" if settle_pct > 8 else "low"
        impacts.append({
            "category": "Yerleşim Alanı",
            "icon": "🏘️",
            "area_ha": settle_ha,
            "percentage": settle_pct,
            "severity": severity,
            "description": f"~{settle_ha} hektarlık yerleşim alanı etki bölgesinde.",
            "mitigation": "Gürültü bariyeri, toz önleme perdesi ve sosyal etki analizi gerekli.",
            "cost_million_tl": round(settle_ha * 0.3, 2),
        })

    # ── ÇED sınıfı belirleme ──
    high_impacts = sum(1 for imp in impacts if imp["severity"] == "high")
    if high_impacts >= 2 or forest_pct > 30:
        ced_class = "detailed"
        ced_label = "Detaylı ÇED Raporu Zorunlu"
    elif high_impacts >= 1 or forest_pct > 15:
        ced_class = "full"
        ced_label = "ÇED Raporu Gerekli"
    elif any(imp["severity"] == "medium" for imp in impacts):
        ced_class = "selection"
        ced_label = "ÇED Seçme-Eleme Formatı"
    else:
        ced_class = "exempt"
        ced_label = "ÇED Muafiyeti (Düşük Etki)"

    ced_months = CED_PROCESS_MONTHS.get(ced_class, 6)
    ced_cost = round(CED_COST_BASE + distance_km * CED_COST_PER_KM, 2)
    total_mitigation_cost = round(sum(imp.get("cost_million_tl", 0) for imp in impacts), 2)

    return {
        "status": "ok",
        "total_area_ha": total_area_ha,
        "impacts": impacts,
        "ced_class": ced_class,
        "ced_label": ced_label,
        "ced_months": ced_months,
        "ced_cost_million_tl": ced_cost,
        "mitigation_cost_million_tl": total_mitigation_cost,
        "summary": f"Toplam {total_area_ha} ha etki alanı. {len(impacts)} kategori etkileniyor. {ced_label}.",
    }
