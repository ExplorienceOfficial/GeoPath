import math
import numpy as np

def _haversine(lat1, lon1, lat2, lon2):
    R = 6371.0
    rl1, rl2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lat2 - lat1)
    dn = math.radians(lon2 - lon1)
    a = math.sin(dl / 2) ** 2 + math.cos(rl1) * math.cos(rl2) * math.sin(dn / 2) ** 2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

def _grid_to_ll(y, x, bounds, gs):
    lat_frac = y / max(1, gs - 1)
    lng_frac = x / max(1, gs - 1)
    lat = bounds[1][0] - lat_frac * (bounds[1][0] - bounds[0][0])
    lng = bounds[0][1] + lng_frac * (bounds[1][1] - bounds[0][1])
    return lat, lng

def generate_all_markers(route, layers, full_path, bounds, gs, road_class, lanes):
    """
    Consolidates all map markers (junctions, bridges, tunnels, speed limits) into a single array.
    Classifies them and assigns standard icons.
    """
    markers = []
    
    if not full_path or len(full_path) < 2:
        return markers

    elevation = layers.get("elevation")
    hydrology = layers.get("hydrology")
    slope_l = layers.get("slope")
    settlement = layers.get("settlement")
    road_net = layers.get("road_network")

    n = len(full_path)
    check_step = max(1, n // 50)
    total_km = 0.0
    p_lat, p_lng = _grid_to_ll(full_path[0][0], full_path[0][1], bounds, gs)

    was_on_road = False
    was_in_water = False
    was_in_settle = False
    steep_streak = 0
    steep_s_km = 0.0
    steep_s_elev = 0.0

    # 1. Engineering Decisions & Infrastructure (Bridges, Tunnels, Junctions)
    for i in range(1, n):
        y, x = full_path[i]
        lat, lng = _grid_to_ll(y, x, bounds, gs)
        step_km = _haversine(p_lat, p_lng, lat, lng)
        total_km += step_km
        p_lat, p_lng = lat, lng

        # Tunnel / Steep Terrain Check
        if slope_l is not None:
            if float(slope_l[y, x]) > 0.6:
                if steep_streak == 0:
                    steep_s_km = total_km
                    steep_s_elev = float(elevation[y, x]) if elevation is not None else 0
                steep_streak += 1
            else:
                if steep_streak > 5:
                    e_now = float(elevation[y, x]) if elevation is not None else 0
                    markers.append({
                        "lat": round(lat, 6), "lng": round(lng, 6), "km": round(steep_s_km, 1),
                        "type": "tunnel",
                        "icon": "tunnel",
                        "title": "Tünel Portalı veya Derin Yarma (Poz 17.xxx)",
                        "description": f"KM {round(steep_s_km, 1)} civarında yüksek eğimli geçiş tespit edildi.",
                        "severity": "high"
                    })
                steep_streak = 0

        km_s = round(total_km, 1)

        # Water Crossings (Bridges / Culverts)
        if hydrology is not None:
            h_val = float(hydrology[y, x])
            if h_val > 0.6 and not was_in_water:
                markers.append({
                    "lat": round(lat, 6), "lng": round(lng, 6), "km": km_s,
                    "type": "bridge" if h_val > 0.8 else "culvert",
                    "icon": "bridge" if h_val > 0.8 else "water_drop",
                    "title": "Köprü (Poz 21.xxx)" if h_val > 0.8 else "Sanat Yapısı (Menfez)",
                    "description": f"KM {km_s}'de sulak/nehir geçişi tespit edildi.",
                    "severity": "warning" if h_val > 0.8 else "info"
                })
            was_in_water = h_val > 0.6

        # Junctions / Overpasses
        if road_net is not None:
            r_val = float(road_net[y, x])
            is_on_road = r_val > 0.4
            if is_on_road and not was_on_road:
                markers.append({
                    "lat": round(lat, 6), "lng": round(lng, 6), "km": km_s,
                    "type": "junction", "icon": "roundabout_right",
                    "title": "Kavşak / Bağlantı Noktası",
                    "description": f"KM {km_s}'de mevcut yol ile kesişim. Kavşak veya katılım/ayrılma tasarımı gereklidir.",
                    "severity": "warning"
                })
            was_on_road = is_on_road
            
        # Settlements
        if settlement is not None:
            s_val = float(settlement[y, x])
            is_settle = s_val > 0.1
            if is_settle and not was_in_settle:
                markers.append({
                    "lat": round(lat, 6), "lng": round(lng, 6), "km": km_s,
                    "type": "settlement", "icon": "location_city",
                    "title": "Yerleşim Yeri Geçişi",
                    "description": f"KM {km_s}'de meskun mahal sınırlarına giriliyor.",
                    "severity": "warning"
                })
            was_in_settle = is_settle

    # 2. Speed Limits
    dist_km = route.get("distance_km", 0)
    coords = route.get("coords", [])
    if coords and dist_km > 0:
        base_speed = 90
        rc = road_class.lower()
        lanes_count = lanes if isinstance(lanes, int) else (lanes[0] if isinstance(lanes, list) and len(lanes) > 0 else 2)
        if "otoyol" in rc:
            base_speed = 130 if lanes_count >= 6 else 120
        elif "devlet" in rc:
            base_speed = 110 if lanes_count >= 4 else 90
        elif "il_yolu" in rc:
            base_speed = 90
        else:
            base_speed = 70
        
        # Start marker
        markers.append({
            "lat": coords[0][0], "lng": coords[0][1], "km": 0.0,
            "type": "speed_limit", "icon": "speed",
            "title": f"Hız Sınırı: {base_speed} km/s",
            "description": "Güzergah başlangıcı.",
            "severity": "info"
        })
        
        # Every 10 km
        if dist_km > 10:
            num_signs = int(dist_km // 10)
            for i in range(1, num_signs + 1):
                target_km = i * 10
                idx = int((target_km / dist_km) * (len(coords) - 1))
                markers.append({
                    "lat": coords[idx][0], "lng": coords[idx][1], "km": float(target_km),
                    "type": "speed_limit", "icon": "speed",
                    "title": f"Hız Sınırı: {base_speed} km/s",
                    "description": f"KM {target_km} levhası.",
                    "severity": "info"
                })

    print(f"[Markers] Toplam {len(markers)} adet işaretçi üretildi.")
    return markers
