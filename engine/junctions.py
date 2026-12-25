"""
GeoPath Engine — Kavşak Ön Tasarımı
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Eksenin kestiği her ana yol için tip, görüş mesafesi, yardımcı şerit ve aralık denetimi üretir.
Kurallar engine.intersections (eşdüzey) ve engine.interchanges (köprülü) içindedir.

Kesişen yolun trafiği ölçülmediğinden sınıfına göre varsayılır; sonuç ön öneridir.
"""
import numpy as np

from engine import unit_prices as U
from engine.interchanges import (evaluate_interchange_spacing, evaluate_tunnel_interchange_spacing,
                                 get_ramp_design_speed, suggest_interchange_type)
from engine.intersections import (calculate_auxiliary_lane_taper, calculate_intersection_sight_distance,
                                  suggest_roundabout_type, validate_intersection_geometry)

# OSM yol sınıfı → trafik varsayımı için proje sınıfı
_CLASS = {"motorway": "otoyol", "trunk": "devlet_yolu_1", "primary": "devlet_yolu_2"}
_LABEL = {"motorway": "Otoyol", "trunk": "Devlet yolu", "primary": "Devlet yolu"}
TURN_SHARE = 0.20        # dönüş yapan trafik payı (varsayım)
PEAK_SHARE = 0.10        # zirve saat payı (varsayım)


def design(major, sta, latlng, V, road_class, aadt, structures, settlement, lanes=2):
    """major: structures.road_crossings çıktısındaki ana yol kesişimleri."""
    tunnels = [(s["start_m"], s["end_m"]) for s in structures if s["type"] == "tunnel"]
    out = []
    for j in major:
        s = j["station_m"]
        cls = _CLASS.get(j["class"], "il_yolu")
        cross = U.DEFAULT_AADT[cls]
        total = int(aadt + cross)
        urban = bool(np.interp(s, sta, settlement) > 0.4)
        # Mini dönel kavşak yalnız düşük hızda uygundur; bölünmüş yol çok şeritli ada gerektirir.
        rb = suggest_roundabout_type(max(total, 20001 if lanes >= 4 else 15001 if V > 50 else 0))
        grade_sep = "otoyol" in (road_class, cls) or total > 45000
        notes = [f"{w['title']}: {w['detail']}"
                 for w in validate_intersection_geometry(j["angle_deg"], 2.0)["warnings"]]
        d = {"station_m": round(float(s), 1), "km": round(float(s) / 1000, 2),
             "lat": round(float(np.interp(s, sta, latlng[:, 0])), 6),
             "lng": round(float(np.interp(s, sta, latlng[:, 1])), 6),
             "road": " ".join(x for x in (j["ref"], j["name"]) if x) or _LABEL.get(j["class"], "Yol"),
             "angle_deg": j["angle_deg"], "crossing_aadt": cross, "total_aadt": total,
             "grade_separated": grade_sep, "urban": urban,
             "sight_distance_m": calculate_intersection_sight_distance(V, "truck", j["angle_deg"])
             ["required_sight_distance_m"],
             "taper_m": calculate_auxiliary_lane_taper(V)}
        if grade_sep:
            weaving = min(aadt, cross) * TURN_SHARE * PEAK_SHARE
            d["type"] = suggest_interchange_type(4, weaving, "restricted" if urban else "normal")
            d["ramp_speed_kmh"] = get_ramp_design_speed(V).get("mid_kmh")
            d["cost_million_tl"] = U.INTERCHANGE["otoyol"]
            for a, b in tunnels:
                gap = max(a - s, s - b, 0)
                chk = evaluate_tunnel_interchange_spacing(round(gap), V)
                if not chk["is_valid"]:
                    notes.append(chk["detail"])
        else:
            d["type"] = rb["type"]
            d["diameter_m"] = rb["diameter_m"]
            d["cost_million_tl"] = U.INTERCHANGE.get(road_class, U.INTERCHANGE["devlet_yolu_2"])
        d["notes"] = notes
        out.append(d)
    sep = [d for d in out if d["grade_separated"]]
    for a, b in zip(sep, sep[1:]):
        km = round((b["station_m"] - a["station_m"]) / 1000, 2)
        b["notes"] += evaluate_interchange_spacing(km, a["urban"] and b["urban"])["warnings"]
    return out
