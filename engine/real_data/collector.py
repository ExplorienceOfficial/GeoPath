"""
GeoPath Engine — Gerçek Veri Toplayıcı
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Bütün kaynakları paralel çeker ve tek bir katman sözlüğünde birleştirir.

Yükseklik ve OSM zorunludur: alınamazsa analiz durur. Deprem ve yangın kaynakları
isteğe bağlıdır: alınamazsa katman sabit/boş kabul edilir ve `data_sources` içinde
"Alınamadı" olarak bildirilir. Hiçbir katman rastgele sayıyla doldurulmaz.
"""
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from engine import custom_layers
from engine.real_data.afad import fetch_afad_seismic, merge_seismic_grids
from engine.real_data.elevation import SLOPE_FULL_SCALE, dem_to_grid, load_dem, terrain_grade
from engine.real_data.fire import fetch_active_fires, fires_to_grid
from engine.real_data.osm import fetch_osm_features
from engine.real_data.seasonal import get_season_warnings
from engine.real_data.seismic import fetch_seismic_risk
from engine.real_data.soil import estimate_soil_risk

UNAVAILABLE = "Alınamadı"


class DataUnavailable(RuntimeError):
    """Zorunlu bir veri kaynağına ulaşılamadı."""


def collect_real_layers(bounds, grid_size, season="auto", progress_cb=None, custom=()):
    """
    Döner: {layers, dem, vectors, fire_points, season_info, data_sources, custom_applied,
            data_confidence, real_data_used}
    """
    gs = grid_size
    cb = progress_cb or (lambda *a: None)
    with ThreadPoolExecutor(5) as ex:
        f_dem = ex.submit(load_dem, bounds, cb)
        f_osm = ex.submit(fetch_osm_features, bounds, gs, cb)
        f_usgs = ex.submit(fetch_seismic_risk, bounds, gs, None)
        f_afad = ex.submit(fetch_afad_seismic, bounds, gs, None)
        f_fire = ex.submit(fetch_active_fires, bounds, None, 2, None)
        try:
            dem = f_dem.result()
        except Exception as e:
            raise DataUnavailable(f"Yükseklik verisi alınamadı ({e}).") from e
        osm = f_osm.result()
        if osm is None:
            raise DataUnavailable("OpenStreetMap sunucularına ulaşılamadı. "
                                  "İnternet bağlantınızı kontrol edip birkaç dakika sonra tekrar deneyin.")
        usgs, afad, fires = f_usgs.result(), f_afad.result(), f_fire.result()

    cb("🏗️ Arazi katmanları hesaplanıyor...")
    elevation, sea = dem_to_grid(dem, bounds, gs)
    slope_raw = terrain_grade(elevation, bounds)
    slope = np.clip(slope_raw / SLOPE_FULL_SCALE, 0, 1)
    water = osm["water_mask"] | sea
    hydrology = np.where(sea, 1.0, osm["hydrology"])

    src = {
        "elevation": dem.source,
        "slope": "Yükseklik modelinden türetildi",
        "hydrology": "OpenStreetMap akarsu/göl (ODbL)" + (" + DEM kıyı çizgisi" if sea.any() else ""),
        "settlement": "OpenStreetMap imar alanı ve bina yoğunluğu (ODbL)",
        "vegetation": "OpenStreetMap arazi örtüsü (ODbL)",
        "landcover": "OpenStreetMap tarım/koruma alanları (ODbL)",
        "road_network": "OpenStreetMap karayolu ağı (ODbL)",
        "soil": "Eğim + su yakınlığından tahmin (etüt verisi değil)",
    }
    if osm.get("stale"):
        src["road_network"] += " — eski önbellek"

    seismic = merge_seismic_grids(usgs, afad)
    src["seismic_usgs"] = "USGS deprem kataloğu, 1970–bugün" if usgs is not None else UNAVAILABLE
    src["seismic_afad"] = "AFAD deprem kataloğu, son 20 yıl" if afad is not None else UNAVAILABLE
    if seismic is None:
        # Bilinmiyor: güzergâh seçimini etkilemeyen sabit orta değer.
        seismic = np.full((gs, gs), 0.3)
        src["seismic"] = UNAVAILABLE + " — sabit orta değer kullanıldı"
    else:
        src["seismic"] = "Deprem kataloğundan göreli tehlike"

    soil = estimate_soil_risk(elevation, slope, hydrology, osm["flood_risk"])
    vegetation = osm["vegetation"]
    if fires is None:
        src["fire"] = UNAVAILABLE
    else:
        src["fire"] = f"NASA FIRMS — {len(fires)} aktif nokta" if fires else "NASA FIRMS — aktif yangın yok"
        if fires:
            fg = fires_to_grid(fires, bounds, gs)
            vegetation = np.clip(vegetation - 0.8 * fg, 0, 1)
            soil = np.clip(soil + 0.5 * fg, 0, 1)

    layers = {
        "elevation": elevation, "slope": slope, "slope_raw": slope_raw, "seismic": seismic, "soil": soil,
        "hydrology": hydrology, "vegetation": vegetation, "settlement": osm["settlement"],
        "landcover": osm["landcover"], "flood_risk": osm["flood_risk"],
        "road_network": osm["road_network"], "restricted": osm["restricted"],
        "restricted_polygons": osm["restricted_polygons"], "water_mask": water, "sea_mask": sea,
        "bridge_mask": osm["bridge_mask"],
    }
    applied = custom_layers.apply(layers, custom, bounds, gs) if custom else []
    if custom:
        src["custom"] = (f"Yüklenen dosyalardan {len(applied)} öğe bölgeye işlendi" if applied
                         else "Yüklenen dosyalar bu bölgeyle kesişmiyor")

    # Güven puanı: ölçülmüş veriler tam, tahminler yarım, alınamayanlar sıfır sayılır.
    weights = {"elevation": 30, "road_network": 20, "settlement": 12, "hydrology": 12,
               "vegetation": 6, "seismic": 10, "soil": 7, "fire": 3}
    got = 0.0
    for k, w in weights.items():
        q = 0.0 if UNAVAILABLE in src[k] else 0.5 if k == "soil" or "eski önbellek" in src[k] else 1.0
        if k == "seismic" and q and (usgs is None or afad is None):
            q = 0.7
        if k == "elevation" and dem.resolution_m > 60:
            q = 0.7
        got += w * q
    return {
        "layers": layers, "dem": dem,
        "vectors": {k: osm[k] for k in ("roads", "waterways", "railways", "bridges", "tunnels")},
        "bridges": osm["bridges"], "tunnels": osm["tunnels"],
        "fire_points": fires or [], "season_info": get_season_warnings(season),
        "data_sources": src, "custom_applied": applied,
        "data_confidence": round(got), "real_data_used": True,
    }
