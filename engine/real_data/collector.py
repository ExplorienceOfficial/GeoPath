"""
GeoPath Engine — Gerçek Veri Toplayıcı (Real Data Collector / Orchestrator)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Tüm gerçek veri modüllerini koordine eder ve tek bir katman sözlüğü üretir.
Herhangi bir modül başarısız olursa, o katman için sentetik (fallback) veri kullanır.

Lisans Özeti (Veri Kaynakları):
  ┌──────────────────────┬────────────────────┬─────────────────────┐
  │ Kaynak               │ Lisans             │ Ticari Kullanım     │
  ├──────────────────────┼────────────────────┼─────────────────────┤
  │ NASA SRTM (DEM)      │ Public Domain      │ ✅ Serbest          │
  │ OpenStreetMap+CORINE  │ ODbL v1.0          │ ✅ Atıf ile serbest │
  │ USGS Deprem          │ Public Domain      │ ✅ Serbest          │
  │ AFAD Deprem (TR)     │ Kamu verisi        │ ✅ Serbest          │
  │ NASA FIRMS           │ Public Domain      │ ✅ Serbest          │
  │ Zemin Tahmini        │ Kendi algoritması  │ ✅ Serbest          │
  │ Mevsimsel Çarpanlar  │ Kendi algoritması  │ ✅ Serbest          │
  └──────────────────────┴────────────────────┴─────────────────────┘
"""

import numpy as np
import traceback

from engine.real_data.elevation import fetch_elevation
from engine.real_data.osm import fetch_osm_features
from engine.real_data.seismic import fetch_seismic_risk
from engine.real_data.afad import fetch_afad_seismic, merge_seismic_grids
from engine.real_data.fire import fetch_active_fires, fires_to_grid
from engine.real_data.soil import estimate_soil_risk
from engine.real_data.seasonal import apply_seasonal_modifiers, get_season_warnings
from engine.real_data.local_osm import fetch_local_osm_masks


def _synthetic_fallback(layer_name, grid_size, seed=42):
    """Gerçek veri alınamazsa basit sentetik katman üretir."""
    rng = np.random.RandomState(seed)
    noise = rng.rand(grid_size, grid_size) * 0.5
    print(f"  ⚠ {layer_name}: Sentetik fallback kullanılıyor")
    return noise


def collect_real_layers(bounds, grid_size, season="auto", progress_cb=None):
    """
    Tüm gerçek coğrafi veri kaynaklarından katmanları toplar.

    Parameters
    ----------
    bounds : [[min_lat, min_lng], [max_lat, max_lng]]
    grid_size : int
    season : str — "winter", "spring", "summer", "autumn", "auto"
    progress_cb : callable(str) — İlerleme geri çağrısı

    Returns
    -------
    dict : {
        "layers": {
            "elevation": np.ndarray,
            "slope": np.ndarray,
            "seismic": np.ndarray,
            "soil": np.ndarray,
            "hydrology": np.ndarray,
            "vegetation": np.ndarray,
            "settlement": np.ndarray,
        },
        "fire_points": list[dict],        # Aktif yangın noktaları
        "season_info": dict,              # Mevsim bilgisi ve uyarılar
        "data_sources": dict,             # Her katmanın veri kaynağı
        "real_data_used": bool,           # En az 1 gerçek veri var mı
    }
    """
    gs = grid_size
    seed = int(abs(bounds[0][0] * 1000 + bounds[1][1] * 1000)) % 100000

    data_sources = {}
    any_real = False

    print("\n" + "═" * 60)
    print("  GeoPath — GERÇEK VERİ TOPLAMA BAŞLADI")
    print("═" * 60)
    print(f"  Bölge: {bounds[0]} → {bounds[1]}")
    print(f"  Grid: {gs}×{gs} | Mevsim: {season}")
    print("─" * 60)

    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # 1. YÜKSEKLİK VE EĞİM (NASA SRTM)
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    try:
        elevation, slope = fetch_elevation(bounds, gs, progress_cb=progress_cb)
        data_sources["elevation"] = "NASA SRTM 30m (Public Domain)"
        data_sources["slope"] = "NASA SRTM 30m türetilmiş eğim"
        any_real = True
    except Exception as e:
        print(f"[Collector] Yükseklik hatası: {e}")
        traceback.print_exc()
        elevation = _synthetic_fallback("elevation", gs, seed) * 2500 + 200
        gy, gx = np.gradient(elevation)
        slope = np.sqrt(gy ** 2 + gx ** 2)
        slope = np.clip(slope / (np.percentile(slope, 98) + 1e-9), 0, 1)
        data_sources["elevation"] = "Sentetik (fallback)"
        data_sources["slope"] = "Sentetik (fallback)"

    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # 2. OSM VERİLERİ (Hidroloji, Yerleşim, Vejetasyon, Arazi, Taşkın)
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    try:
        osm_result = fetch_osm_features(bounds, gs, progress_cb=progress_cb)
        if osm_result:
            hydrology = osm_result["hydrology"]
            settlement = osm_result["settlement"]
            vegetation = osm_result["vegetation"]
            landcover = osm_result.get("landcover", np.zeros((gs, gs)))
            flood_risk = osm_result.get("flood_risk", np.zeros((gs, gs)))
            road_network = osm_result.get("road_network", np.zeros((gs, gs)))
            existing_bridges = osm_result.get("bridges", [])
            existing_tunnels = osm_result.get("tunnels", [])

            # DSİ tarzı taşkın modeli: flood_risk'i hidrolojiye ekle
            hydrology = np.clip(hydrology + flood_risk * 0.4, 0, 1)

            data_sources["hydrology"] = "OpenStreetMap + DSİ Taşkın Modeli (ODbL)"
            data_sources["settlement"] = "OpenStreetMap (ODbL)"
            data_sources["vegetation"] = "OpenStreetMap + CORINE Sınıflandırma (ODbL)"
            data_sources["landcover"] = "CORINE Tarzı OSM Arazi Sınıfı (ODbL)"
            data_sources["road_network"] = "OpenStreetMap Karayolu Ağı (ODbL)"
            any_real = True
        else:
            raise ValueError("OSM boş sonuç döndü")
    except Exception as e:
        print(f"[Collector] OSM hatası: {e}")
        traceback.print_exc()
        hydrology = _synthetic_fallback("hydrology", gs, seed + 1)
        settlement = _synthetic_fallback("settlement", gs, seed + 2)
        vegetation = _synthetic_fallback("vegetation", gs, seed + 3)
        landcover = _synthetic_fallback("landcover", gs, seed + 6) * 0.3
        flood_risk = np.zeros((gs, gs))
        road_network = np.zeros((gs, gs))
        existing_bridges = []
        existing_tunnels = []
        data_sources["hydrology"] = "Sentetik (fallback)"
        data_sources["settlement"] = "Sentetik (fallback)"
        data_sources["vegetation"] = "Sentetik (fallback)"
        data_sources["landcover"] = "Sentetik (fallback)"
        data_sources["road_network"] = "Sentetik (fallback)"

    try:
        local_osm_masks = fetch_local_osm_masks(bounds, gs, progress_cb=progress_cb)
        if local_osm_masks:
            building_mask = local_osm_masks["building_mask"]
            road_block_mask = local_osm_masks["road_block_mask"]
            road_access_mask = local_osm_masks["road_access_mask"]
            data_sources["building_mask"] = "Yerel Geofabrik OSM bina katmani (ODbL)"
            data_sources["road_constraints"] = "Yerel Geofabrik OSM yol kisitlari (ODbL)"
            any_real = True
        else:
            building_mask = np.zeros((gs, gs), dtype=bool)
            road_block_mask = np.zeros((gs, gs), dtype=bool)
            road_access_mask = np.zeros((gs, gs), dtype=bool)
    except Exception as e:
        print(f"[Collector] Yerel OSM maske hatasi: {e}")
        building_mask = np.zeros((gs, gs), dtype=bool)
        road_block_mask = np.zeros((gs, gs), dtype=bool)
        road_access_mask = np.zeros((gs, gs), dtype=bool)

    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # 3. SİSMİK RİSK (USGS + AFAD)
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    usgs_seismic = None
    afad_seismic = None

    # 3a. USGS (Global)
    try:
        usgs_seismic = fetch_seismic_risk(bounds, gs, progress_cb=progress_cb)
        if usgs_seismic is not None:
            data_sources["seismic_usgs"] = "USGS Earthquake Catalog (Public Domain)"
            any_real = True
    except Exception as e:
        print(f"[Collector] USGS sismik hatası: {e}")

    # 3b. AFAD (Türkiye'ye özel — daha detaylı)
    try:
        afad_seismic = fetch_afad_seismic(bounds, gs, progress_cb=progress_cb)
        if afad_seismic is not None:
            data_sources["seismic_afad"] = "AFAD Deprem Dairesi (Kamu Verisi)"
            any_real = True
    except Exception as e:
        print(f"[Collector] AFAD sismik hatası: {e}")

    # 3c. Birleştir (USGS + AFAD → Maksimum risk)
    seismic = merge_seismic_grids(usgs_seismic, afad_seismic)
    if seismic is not None:
        data_sources["seismic"] = (
            "USGS + AFAD Birleşik Sismik Risk" if (usgs_seismic is not None and afad_seismic is not None)
            else data_sources.get("seismic_usgs", data_sources.get("seismic_afad", "Sismik Veri"))
        )
    else:
        seismic = _synthetic_fallback("seismic", gs, seed + 4) * 0.3
        data_sources["seismic"] = "Sentetik (fallback)"

    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # 4. ZEMİN TAHMİNİ (Türetilmiş)
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    try:
        if progress_cb:
            progress_cb("🏗️ Zemin sağlamlığı hesaplanıyor...")
        soil = estimate_soil_risk(elevation, slope, hydrology)
        data_sources["soil"] = "Geoteknik mühendislik türetmesi"
    except Exception as e:
        print(f"[Collector] Zemin hatası: {e}")
        soil = _synthetic_fallback("soil", gs, seed + 5)
        data_sources["soil"] = "Sentetik (fallback)"

    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # 5. YANGIN TESPİTİ (NASA FIRMS)
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    fire_points = []
    fire_grid = np.zeros((gs, gs), dtype=np.float64)
    try:
        fire_points = fetch_active_fires(bounds, progress_cb=progress_cb)
        if fire_points:
            fire_grid = fires_to_grid(fire_points, bounds, gs)
            data_sources["fire"] = "NASA FIRMS VIIRS (Public Domain)"
            any_real = True

            # Yangın bölgelerini vejetasyon katmanından çıkar (yanmış = bitki yok)
            # ve zemin riskine ekle (kül olan zemin stabilitesini kaybeder)
            vegetation = np.clip(vegetation - fire_grid * 0.8, 0, 1)
            soil = np.clip(soil + fire_grid * 0.5, 0, 1)
        else:
            # API çalıştı ama yangın yok = başarılı
            data_sources["fire"] = "NASA FIRMS — Aktif yangın yok"
            any_real = True
    except Exception as e:
        print(f"[Collector] Yangın verisi hatası: {e}")
        data_sources["fire"] = "Devre dışı"

    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # 6. MEVSİMSEL ÇARPANLAR
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    if progress_cb:
        progress_cb("🌤️ Mevsimsel etkiler hesaplanıyor...")

    pre_season_layers = {
        "elevation": elevation,
        "slope": slope,
        "seismic": seismic,
        "soil": soil,
        "hydrology": hydrology,
        "vegetation": vegetation,
        "settlement": settlement,
    }

    modified_layers = apply_seasonal_modifiers(pre_season_layers, season)

    # Elevation ve road_network'u mevsimsel çarpandan muaf tut
    # (fiziksel yükseklik ve mevcut yollar mevsimle değişmez)
    modified_layers["elevation"] = elevation
    modified_layers["road_network"] = road_network
    modified_layers["building_mask"] = building_mask
    modified_layers["road_block_mask"] = road_block_mask
    modified_layers["road_access_mask"] = road_access_mask

    # Mevsim bilgisi
    season_info = get_season_warnings(season)

    print("─" * 60)
    # Sadece ana katmanları say (ara kayıtları sayma)
    main_layers = ["elevation", "slope", "hydrology", "settlement", "vegetation",
                   "landcover", "seismic", "soil", "fire", "road_network",
                   "building_mask", "road_constraints"]
    real_count = 0
    total_count = 0
    for key in main_layers:
        if key in data_sources:
            total_count += 1
            val = data_sources[key]
            if "Sentetik" not in val and "Devre dışı" not in val:
                real_count += 1
    print(f"  ✓ TAMAMLANDI: {real_count}/{total_count} katman gerçek veri")
    if fire_points:
        print(f"  🔥 {len(fire_points)} aktif yangın noktası tespit edildi!")
    print("═" * 60 + "\n")

    return {
        "layers": modified_layers,
        "fire_points": fire_points,
        "season_info": season_info,
        "data_sources": data_sources,
        "real_data_used": any_real,
        "bridges": existing_bridges,
        "tunnels": existing_tunnels,
    }

