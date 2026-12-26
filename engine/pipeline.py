"""
GeoPath Engine — Analiz Akışı
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
veri → koridor araması → yatay tasarım → düşey tasarım → sanat yapıları → metraj/maliyet
     → iki stratejinin (mevcut yol / yeni yol) karşılaştırılması → raporlar

Eel'den bağımsızdır; komut satırından ve testlerden doğrudan çağrılabilir:
    from engine.pipeline import analyze
    sonuc = analyze({"lat": 39.79, "lng": 32.80}, {"lat": 39.63, "lng": 32.89})
"""
import base64
import datetime
import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace

import numpy as np
from scipy.ndimage import gaussian_filter1d, maximum_filter

from engine import alignment, costing, findings, profile as vprofile, structures as st
from engine import junctions as junctions_mod
from engine import unit_prices as U
from engine.construction import estimate_construction_time, suggest_drilling_points
from engine.asset_manager import generate_asset_report
from engine.eia import generate_eia_report
from engine.explainer import explain_route_selection
from engine.geo import (UTM, cell_size_m, haversine_km, ll_to_rc, rc_to_ll, sample_grid,
                        stations)
from engine.kgm_standards import ROAD_CLASSES, validate_route_geometry
from engine.lane_calculator import calculate_optimal_lanes
from engine.lcca import budget_impact_analysis, calculate_lcca
from engine.pathfinder import PROFILES, Roads, plan_corridor, voc_km
from engine.roadnet import RoadGraph, upgrade_share
from engine.quality_gate import run_quality_gate
from engine.real_data.collector import collect_real_layers
from engine.real_data.landslide import (calculate_landslide_risk, landslide_report_text,
                                        route_landslide_stats)
from engine.real_data.seasonal import apply_seasonal_modifiers, get_season_warnings
from engine.real_data.weather import fetch_weather
from engine.safety_ops import analyze_accident_risk, assess_avalanche_risk, calculate_winter_ops
from engine.strategy_selector import LABELS, get_strategy_description, rank_strategies
from engine.traffic_model import analyze_traffic_demand
from engine.uys import aashto93_thickness, annual_esal, create_homogeneous_sections

PROFILE_WEIGHTS = {
    "balanced": {"slope": 28, "seismic": 25, "soil": 18, "hydrology": 15, "vegetation": 4, "settlement": 10},
    "economic": {"slope": 35, "seismic": 15, "soil": 20, "hydrology": 10, "vegetation": 5, "settlement": 15},
    "safest": {"slope": 20, "seismic": 35, "soil": 20, "hydrology": 15, "vegetation": 3, "settlement": 7},
    "shortest": {"slope": 40, "seismic": 10, "soil": 15, "hydrology": 10, "vegetation": 5, "settlement": 20},
}
RISK_KEYS = ("slope", "seismic", "soil", "hydrology", "vegetation", "settlement")
MAX_GRADE_CAP = 8.0          # proje kuralı: yol eğimi hiçbir koşulda %8'i geçmez
MAX_DISTANCE_KM = 250.0
MIN_DISTANCE_M = 300.0


class AnalysisError(ValueError):
    """Kullanıcıya olduğu gibi gösterilebilecek hata."""


@dataclass
class Context:
    """Bir bölge ve tasarım kararları seti. Rota düzenlemede yeniden kullanılır."""
    bounds: list
    gs: int
    data: dict
    risk_layers: dict
    utm: UTM
    road_class: str
    std: dict
    V: int
    lanes: int
    aadt: int
    heavy_pct: float
    gmax: float
    weights: dict
    params: object
    profile_name: str
    season: str
    start: dict
    end: dict
    waypoints: list
    detailed: dict
    assumptions: list = field(default_factory=list)
    lane_design: dict = None

    @property
    def layers(self):
        return self.data["layers"]


MODE_LABELS = {**LABELS, "manual": "Elle düzenlenen güzergâh"}
# Masaüstü uygulamasının son analizi. Çok kullanıcılı sunucu her analize kendi sözlüğünü `last` ile verir.
_LAST = {"ctx": None, "evs": {}, "strategy": None, "al": None}


# ── Yardımcılar ──────────────────────────────────────────────────────────

def _region(points):
    """Analiz penceresi ve grid boyutu. Kısa kenar, dolaşmaya yetecek kadar genişletilir."""
    lat = [p["lat"] for p in points]
    lng = [p["lng"] for p in points]
    k = math.cos(math.radians(sum(lat) / len(lat)))
    h = (max(lat) - min(lat)) * 111.32
    w = (max(lng) - min(lng)) * 111.32 * k
    big = max(h, w)
    pad = max(3.0, 0.22 * big)
    H = max(h + 2 * pad, 0.65 * (big + 2 * pad))
    W = max(w + 2 * pad, 0.65 * (big + 2 * pad))
    cy, cx = (max(lat) + min(lat)) / 2, (max(lng) + min(lng)) / 2
    bounds = [[cy - H / 2 / 111.32, cx - W / 2 / 111.32 / k], [cy + H / 2 / 111.32, cx + W / 2 / 111.32 / k]]
    gs = int(np.clip(max(H, W) * 1000 / 45, 260, 620))
    return bounds, gs


def _point(p, name):
    try:
        lat, lng = float(p["lat"]), float(p["lng"])
    except (TypeError, KeyError, ValueError):
        raise AnalysisError(f"{name} noktası geçersiz.") from None
    if not (34.5 <= lat <= 43 and 25 <= lng <= 46):
        raise AnalysisError(f"{name} noktası Türkiye sınırlarının dışında.")
    return {"lat": lat, "lng": lng}


def _auto_class(roads, utm, points, distance_km):
    """Uçlara 1.5 km içindeki en iyi yollardan makul sınıf: iki ucun düşüğü esas alınır."""
    order = {"motorway": "otoyol", "trunk": "devlet_yolu_1", "primary": "devlet_yolu_1",
             "secondary": "devlet_yolu_2", "tertiary": "il_yolu", "unclassified": "il_yolu"}
    rank = ["il_yolu", "devlet_yolu_2", "devlet_yolu_1", "otoyol"]
    xy = utm.to_xy([[p["lat"], p["lng"]] for p in points])
    best = [0, 0]
    for r in roads:
        c = rank.index(order.get(r["class"], "il_yolu"))
        if c <= min(best):
            continue
        q = utm.to_xy(r["coords"])
        for i in (0, 1):
            if c > best[i] and np.hypot(*(q - xy[i]).T).min() < 1500:
                best[i] = c
    c = min(best)
    if distance_km > 40:
        c = max(c, 1)
    return rank[min(c, 2)]      # otoyol yalnızca kullanıcı seçerse


def _ints(v):
    """Şerit girdisi int, liste veya boş olabilir."""
    if isinstance(v, (list, tuple)):
        v = max((int(x) for x in v if x), default=None)
    return int(v) if v else None


def _setup(start, end, waypoints, season, profile, road_class, lanes, slope_limit, prefs, detailed,
           custom, cb):
    start, end = _point(start, "Başlangıç"), _point(end, "Bitiş")
    wps = [_point(w, f"{i}. durak") for i, w in enumerate(waypoints or [], 1)]
    pts = [start, *wps, end]
    legs = [haversine_km(a["lat"], a["lng"], b["lat"], b["lng"]) for a, b in zip(pts, pts[1:])]
    if min(legs) * 1000 < MIN_DISTANCE_M:
        raise AnalysisError(f"Ardışık noktalar birbirine çok yakın (en az {MIN_DISTANCE_M:.0f} m olmalı).")
    if sum(legs) > MAX_DISTANCE_KM:
        raise AnalysisError(f"Toplam mesafe {sum(legs):.0f} km. En çok {MAX_DISTANCE_KM:.0f} km desteklenir; "
                            "güzergâhı parçalara bölün.")
    detailed = detailed or {}
    assumptions = []
    bounds, gs = _region(pts)
    cb("📡 Coğrafi veriler toplanıyor...", 8)
    data = collect_real_layers(bounds, gs, season=season, progress_cb=lambda m, *_: cb(m, None), custom=custom)
    utm = UTM.for_points([[p["lat"], p["lng"]] for p in pts])
    layers = data["layers"]

    rc = detailed.get("road_class") or road_class
    if rc not in ROAD_CLASSES:
        rc = _auto_class(data["vectors"]["roads"], utm, [start, end], sum(legs))
        assumptions.append(f"Yol sınıfı uçlardaki mevcut yollara göre seçildi: {ROAD_CLASSES[rc]['label']}")
    std = dict(ROAD_CLASSES[rc])
    for k in ("lane_width", "platform_width"):
        if detailed.get(k):
            std[k] = float(detailed[k])
    if detailed.get("refuge_width") is not None:
        std["median_width"] = float(detailed["refuge_width"])

    # Arazi sınıfı → eğim sınırı ve tasarım hızı
    r, c = ll_to_rc(np.linspace(start["lat"], end["lat"], 80), np.linspace(start["lng"], end["lng"], 80), bounds, gs)
    r, c = np.clip(r, 0, gs - 1).astype(int), np.clip(c, 0, gs - 1).astype(int)
    ts = float(np.mean(maximum_filter(layers["slope"], size=5)[r, c])) * 45
    terrain = detailed.get("terrain") or ("duz" if ts < 6 else "dalgali" if ts < 18 else "daglik")
    lo, hi = std["design_speed_range"]
    V = int(detailed.get("speed") or {"duz": hi, "dalgali": (lo + hi) // 2, "daglik": lo}[terrain])
    if detailed.get("speed"):
        std["min_curve_radius"] = int(V ** 2 / 25.4)
        std["min_curve_radius_min"] = int(V ** 2 / 30.0)
    cls_limit = std["max_grade"] if terrain == "duz" else std["max_grade_mountain"]
    user_limit = detailed.get("max_slope") or slope_limit or MAX_GRADE_CAP
    gmax = min(float(user_limit), MAX_GRADE_CAP)
    if not detailed.get("max_slope"):
        gmax = min(gmax, cls_limit)
    gmax = max(gmax, 2.0) / 100

    aadt = int(detailed.get("aadt") or U.DEFAULT_AADT[rc])
    if U.changed():
        assumptions.append(f"{len(U.changed())} kalemde sizin girdiğiniz birim fiyat kullanıldı")
    if not detailed.get("aadt"):
        assumptions.append(f"Trafik girilmedi; {std['label']} için tipik {aadt:,} araç/gün varsayıldı".replace(",", "."))
    heavy = float(detailed.get("heavy_vehicle_pct") or 15)
    lane_design = calculate_optimal_lanes(
        road_class=rc, aadt=aadt, terrain_type={"duz": "duz", "dalgali": "onduleli", "daglik": "daglik"}[terrain],
        distance_km=round(sum(legs), 1), heavy_vehicle_pct=heavy, lane_width_m=std["lane_width"])
    n_lanes = _ints(detailed.get("lanes")) or lane_design["optimal_lanes"]
    if not detailed.get("platform_width"):
        # Tablo platformu sınıfın tipik şerit sayısı içindir; hesaplanan şeride göre düzelt.
        base = {"otoyol": 4, "devlet_yolu_1": 4}.get(rc, 2)
        std["platform_width"] += (n_lanes - base) * std["lane_width"]

    weights = dict(PROFILE_WEIGHTS.get(profile, PROFILE_WEIGHTS["balanced"]))
    p = replace(PROFILES.get(profile, PROFILES["balanced"]))
    prefs = prefs or {}
    p.settlement *= {"bypass": 3.0, "cut_through": 0.35}.get(prefs.get("bypass_strategy"), 1.0)
    p.tunnel *= {"tunnel": 0.5, "surface": 2.5}.get(prefs.get("tunnel_strategy"), 1.0)
    p.environment *= {"protect": 4.0, "ignore": 0.3}.get(prefs.get("eco_strategy"), 1.0)

    keys = [k for k in RISK_KEYS if k != "slope"]
    risk_layers = {**layers, **apply_seasonal_modifiers({k: layers[k] for k in keys}, season or "auto")}
    return Context(bounds, gs, data, risk_layers, utm, rc, std, V, n_lanes, aadt, heavy, gmax, weights, p,
                   profile if profile in PROFILES else "balanced", season or "auto", start, end, wps, detailed,
                   assumptions, lane_design)


def _snap_endpoint(ctx, p, radius=150.0):
    """Nokta bir yola 150 m'den yakınsa yolun eksenine oturtulur."""
    xy = ctx.utm.to_xy([[p["lat"], p["lng"]]])
    near = [r for r in ctx.data["vectors"]["roads"]
            if abs(r["coords"][0][0] - p["lat"]) < 0.3 and abs(r["coords"][0][1] - p["lng"]) < 0.4]
    q, on = alignment.snap_to_roads(xy, near, ctx.utm, radius, spacing=5.0)
    if not on[0]:
        return [p["lat"], p["lng"]]
    ll = ctx.utm.to_latlng(q)[0]
    return [float(ll[0]), float(ll[1])]


# ── Tasarım ──────────────────────────────────────────────────────────────

def _plans(ctx, mode, ends):
    """Durak durak koridor planı; geçiş yoksa None."""
    cy, cx = cell_size_m(ctx.bounds, ctx.gs)
    rc = [tuple(int(round(float(v))) for v in ll_to_rc(q[0], q[1], ctx.bounds, ctx.gs)) for q in ends]
    g = _road_graph(ctx)
    if "road_nodes" not in ctx.data:
        ll = ctx.utm.to_latlng(g.xy)
        ctx.data["road_nodes"] = Roads.from_graph(g, np.column_stack(ll_to_rc(ll[:, 0], ll[:, 1], ctx.bounds, ctx.gs)))
    roads = ctx.data["road_nodes"]
    out = []
    for a, b in zip(rc, rc[1:]):
        p = plan_corridor(ctx.risk_layers, ctx.weights, a, b, cy, cx, ctx.road_class,
                          ctx.lanes, ctx.aadt, ctx.gmax, mode, ctx.params, roads)
        if p is None:
            return None
        out.append(p)
    return out


def _corridor_design(ctx, ends, plans):
    """Koridor planlarından yatay eksen. ends: uç ve durakların kesin [lat, lng] konumları."""
    cell = math.sqrt(math.prod(cell_size_m(ctx.bounds, ctx.gs)))
    parts, field = [], None
    for plan in plans:
        for road, rc in plan.parts:
            la, ln = rc_to_ll(rc[:, 0], rc[:, 1], ctx.bounds, ctx.gs)
            parts.append((road, ctx.utm.to_xy(np.column_stack([la, ln]))))
        field = plan.field if field is None else np.minimum(field, plan.field)
    fc = alignment.CostField(field, ctx.bounds, ctx.utm, voc_km(ctx.road_class, ctx.aadt) * ctx.params.user_cost, cell)
    xy = ctx.utm.to_xy(ends)
    return alignment.design(parts, xy[0], xy[-1], ctx.utm, ctx.std, ctx.V, fc, cell)


def _road_graph(ctx):
    if "road_graph" not in ctx.data:
        ctx.data["road_graph"] = RoadGraph(ctx.data["vectors"]["roads"], ctx.utm)
    return ctx.data["road_graph"]


def _terrain_grade(sta, ground, step=50.0):
    """Eksen boyunca arazinin 50 m tabanlı en büyük eğimi (%)."""
    t = np.linspace(0, sta[-1], max(2, int(sta[-1] / step) + 1))
    return float(np.abs(np.diff(np.interp(t, sta, ground)) / np.diff(t)).max() * 100)


def _evaluate(ctx, al, mode):
    """Eksenin düşey tasarımı, yapıları, metrajı ve maliyeti."""
    xy, sta = al["xy"], al["sta"]
    ll = ctx.utm.to_latlng(xy)
    ground = ctx.data["dem"].sample(ll[:, 0], ll[:, 1])
    rd, rsig = _road_graph(ctx).distance(xy)
    # Yalnız gerçekten izlenen yol "mevcut" sayılır; üstünden/altından geçilen yol değil.
    on_road = (rd < 22.0) & (al["follow"] if al.get("follow") is not None else True)
    # Tek noktalık kesişimler "mevcut yol" sayılmaz
    on_road = gaussian_filter1d(on_road.astype(float), max(1.0, 60 / max(sta[-1] / len(sta), 1))) > 0.6
    ds = max(sta[-1] / len(sta), 1.0)
    ground = gaussian_filter1d(ground, max(0.5, 25 / ds), mode="nearest")
    S = {k: sample_grid(ctx.layers[k], ll[:, 0], ll[:, 1], ctx.bounds) for k in RISK_KEYS}
    lake = sample_grid(ctx.layers["water_mask"], ll[:, 0], ll[:, 1], ctx.bounds, order=0) > 0.5
    # Akarsu hatları ayrıca vektörle kesiştirilir; burada yalnızca geniş su yüzeyi köprüdür.
    lake &= S["hydrology"] > 0.93
    for a, b in st.runs(lake):
        if sta[b] - sta[a] < 60:
            lake[a:b + 1] = False
    vec = ctx.data["vectors"]
    cross = st.water_crossings(xy, vec["waterways"], ctx.utm)
    ex_t = st.existing_mask(xy, vec["tunnels"], ctx.utm) & on_road
    ex_b = st.existing_mask(xy, vec["bridges"], ctx.utm) & on_road

    clear = np.full(len(sta), np.nan)
    for c in cross:
        i = min(len(sta) - 1, int(np.searchsorted(sta, c["station_m"])))
        clear[i] = ground[i] + (2.0 if c["type"] == "stream" else 5.0)
    clear[lake] = ground[lake] + 5.0
    clear[ex_t | ex_b] = np.nan
    kc, ks = vprofile.required_k(ctx.V, ctx.std)
    W = ctx.std["platform_width"]
    for _ in range(3):
        road, info = vprofile.optimize(sta, ground, W, ctx.lanes, ctx.gmax, kc, ks, on_road, clear, ex_t | ex_b,
                                       voc=voc_km(ctx.road_class, ctx.aadt) * ctx.params.user_cost)
        # Kırmızı kot mevcut yoldan 12 m'den fazla ayrılıyorsa o kesim artık mevcut yol değil, yeni
        # inşaattır (tünel/viyadük olabilir). Yeniden sınıflandırılıp profil tekrar çözülür.
        off = on_road & (np.abs(road - ground) > 12.0) & ~(ex_t | ex_b)
        if (off * np.gradient(sta)).sum() < 60:
            break
        on_road = on_road & ~(gaussian_filter1d(off.astype(float), max(1.0, 80 / ds)) > 0.05)
    items, culverts, tun, bri = st.detect(sta, ground, road, lake, cross, ex_t, ex_b, ctx.lanes,
                                         info["tunnel"], on_road)

    def locate(s):
        return (round(float(np.interp(s, sta, ll[:, 0])), 6), round(float(np.interp(s, sta, ll[:, 1])), 6))
    st.finalize(items, locate)
    # Mevcut yolda platform zaten kurulu; yalnız genişletme ve düzeltme hacmi oluşur.
    up = np.where(on_road, upgrade_share(rsig), 1.0)
    share = np.where(on_road, 0.5 * up, 1.0)
    cut, fill, mass = vprofile.earthwork(sta, ground, road, W, tun | bri, share)
    va = vprofile.report(sta, ground, road, info, W, ctx.gmax, kc, ks, cut, fill)
    ha = alignment.report(al, ctx.V, ctx.std, ctx.road_class)

    seg = np.diff(sta)
    km = sta[-1] / 1000
    on_km = float(seg[on_road[1:]].sum()) / 1000
    # İstinat: yamaç eğimi %35'i aşan açık kesimde şev oturmaz
    terr = S["slope"] * 0.45
    wall = float((np.clip(terr - 0.35, 0, 0.3)[1:] * W * seg * ~(tun | bri)[1:]).sum())
    up_km = float((up[1:] * seg)[on_road[1:]].sum()) / 1000
    junctions = st.road_crossings(xy, vec["roads"], ctx.utm, on_road)
    major = [j for j in junctions if j["signal"] >= 0.65]
    jd = junctions_mod.design(major, sta, ll, ctx.V, ctx.road_class, ctx.aadt, items, S["settlement"],
                              ctx.lanes)
    settle_off = S["settlement"][~on_road]
    q = costing.quantities(round(km, 3), round(on_km, 3), ctx.lanes, round(W, 2), cut, fill, items,
                           len(culverts), float(settle_off.mean()) if len(settle_off) else 0.0, wall,
                           len(major), ctx.road_class, sum(d["cost_million_tl"] for d in jd), round(up_km, 3))
    cost = costing.cost(q)
    g = np.gradient(road, sta) * 100
    V = {k: sample_grid(ctx.risk_layers[k], ll[:, 0], ll[:, 1], ctx.bounds) for k in RISK_KEYS}
    tw = sum(ctx.weights.values())
    comb = sum(V[k] * ctx.weights[k] for k in RISK_KEYS) / tw * 100
    risk = int(round(min(100, 0.5 * comb.mean() + 0.5 * np.percentile(comb, 90))))
    tot = sum(float(V[k].mean()) for k in RISK_KEYS) or 1.0
    safety = analyze_accident_risk(sta, ll, g, al["curves"], ctx.V, S["settlement"], items, major)
    dz = np.diff(road)
    route = {
        "coords": [[round(float(a), 6), round(float(b), 6)] for a, b in ll],
        "distance_km": round(km, 2), "max_slope_pct": round(va["max_grade_pct"], 1),
        "avg_grade_pct": round(float(np.sum(np.abs(dz)) / sta[-1] * 100), 2),
        "terrain_max_slope_pct": round(_terrain_grade(sta, ground), 1),
        "tunnel_max_grade_pct": va["tunnel_max_grade_pct"], "existing_min_radius": ha["existing_min_radius"],
        "risk_score": risk, "cost_million_tl": cost["grand_total"],
        "elevation_profile": [round(float(v), 1) for v in np.interp(np.linspace(0, sta[-1], 120), sta, ground)],
        "dist_profile": [round(float(v), 2) for v in np.linspace(0, km, 120)],
        "layer_costs": {k: {"avg": round(float(V[k].mean()), 4), "score": round(float(V[k].mean()) * 100, 1),
                            "max": round(float(V[k].max()) * 100, 1), "value": round(float(V[k].mean()), 3),
                            "pct": round(float(V[k].mean()) / tot * 100, 1)} for k in RISK_KEYS},
        "total_ascent_m": round(float(dz[dz > 0].sum())), "total_descent_m": round(float(-dz[dz < 0].sum())),
        "settlement_impact": round(float(S["settlement"].mean()) * 100, 1),
        "road_usage_ratio": round(on_km / km, 3), "on_road_km": round(on_km, 2),
        "off_road_km": round(km - on_km, 2), "structures": items,
        "structure_km": q["tunnel_km"] + q["bridge_km"], "safety_score": 100 - safety["risk_score"],
        "geometry_violations": len(ha["feasibility"]["violations"]) + len(va["feasibility"]["violations"]),
    }
    route["grade_excess_mean"] = float(np.sum(np.maximum(np.abs(dz) / seg - 0.03, 0) * seg) / sta[-1])
    lcca = calculate_lcca(route, aadt=ctx.aadt, road_class=ctx.road_class, lanes=ctx.lanes)
    route.update(total_npv_million_tl=lcca["total_npv_million_tl"], agency_npv_million_tl=lcca["npv_million_tl"],
                 user_npv_million_tl=lcca["user_cost_npv_million_tl"])
    return {"mode": mode, "al": al, "ll": ll, "sta": sta, "ground": ground, "road": road, "grade": g,
            "S": S, "comb": comb, "on_road": on_road, "tun": tun, "bri": bri, "route": route, "cost": cost,
            "lcca": lcca, "ha": ha, "va": va, "structures": items, "culverts": culverts, "mass": mass,
            "junctions": junctions, "major": major, "junction_design": jd, "safety": safety, "cut": cut, "fill": fill}


# ── Raporlama ────────────────────────────────────────────────────────────

def _risk_report(route):
    risk = route["risk_score"]
    g, gl, gc = next(v for lim, v in (
        (20, ("A", "Çok Uygun", "#34d399")), (32, ("B", "Uygun", "#a3e635")),
        (45, ("C", "Koşullu Uygun", "#fbbf24")), (60, ("D", "Riskli", "#f97316")),
        (101, ("F", "Çok Riskli", "#f87171"))) if risk <= lim)
    names = {
        "slope": ("Arazi Eğimi", "Eksen boyunca doğal arazinin dikliği"),
        "seismic": ("Deprem Tehlikesi", "Deprem kataloğu ve yüklenen fay hatları"),
        "soil": ("Zemin (tahmin)", "Eğim ve su yakınlığından türetilen ön tahmin"),
        "hydrology": ("Su ve Taşkın", "Akarsu, göl ve sulak alan yakınlığı"),
        "vegetation": ("Bitki Örtüsü", "Orman ve doğal alanlar"),
        "settlement": ("Yerleşim", "İmar alanı ve bina yoğunluğu"),
    }
    cats = []
    for k, (n, d) in names.items():
        lc = route["layer_costs"][k]
        sc = int(round(lc["score"]))
        cats.append({"key": k, "name": n, "desc": f"{d} · en yüksek {lc['max']:.0f}", "score": sc,
                     "level": "Düşük" if sc <= 25 else "Orta" if sc <= 55 else "Yüksek"})
    return {"grade": g, "grade_label": gl, "grade_color": gc, "overall_risk": risk, "categories": cats,
            "summary": f"Güzergâh {route['distance_km']:.1f} km; {gl.lower()}. Yolun en büyük eğimi "
                       f"%{route['max_slope_pct']} (arazide %{route['terrain_max_slope_pct']}), tırmanma "
                       f"{route['total_ascent_m']} m, iniş {route['total_descent_m']} m. "
                       f"Tahmini maliyet {route['cost_million_tl']} M₺."}


def _tech(layers):
    e, s = layers["elevation"], layers["slope"] * 45
    pct = lambda m: round(float(m.mean() * 100), 1)
    return {"elevation": {"min": round(float(e.min()), 1), "max": round(float(e.max()), 1),
                          "avg": round(float(e.mean()), 1), "range": round(float(np.ptp(e)), 1)},
            "slope_classes": {"flat": pct(s < 5), "gentle": pct((s >= 5) & (s < 12)),
                              "moderate": pct((s >= 12) & (s < 25)), "steep": pct((s >= 25) & (s < 40)),
                              "extreme": pct(s >= 40)},
            "terrain_score": round(float(min(100, s.mean() / 30 * 100)), 1)}


def _grids(ctx, ev, n=150):
    """3B model ve ısı haritası için küçültülmüş katmanlar."""
    f = np.linspace(0, ctx.gs - 1, n).round().astype(int)
    ix = np.ix_(f, f)
    L = ctx.layers
    heat = {}
    for k in RISK_KEYS + ("flood_risk",):
        heat[k] = base64.b64encode((np.clip(ctx.risk_layers.get(k, L[k])[ix], 0, 1) * 255)
                                   .astype(np.uint8).tobytes()).decode()
    r, c = ll_to_rc(ev["ll"][:, 0], ev["ll"][:, 1], ctx.bounds, n)
    pick = np.linspace(0, len(r) - 1, min(len(r), 600)).astype(int)
    path = [{"x": round(float(c[i]), 2), "y": round(float(r[i]), 2), "z": round(float(ev["road"][i]), 1)}
            for i in pick]
    return [[round(float(v), 1) for v in row] for row in L["elevation"][ix]], {"n": n, "layers": heat}, path


def _elevation_profile(ev, n=600):
    sta = ev["sta"]
    t = np.linspace(0, sta[-1], min(n, max(50, len(sta))))
    I = lambda a: np.interp(t, sta, a)
    near = np.clip(np.searchsorted(sta, t), 0, len(sta) - 1)
    e, z, g, la, ln, m = I(ev["ground"]), I(ev["road"]), I(ev["grade"]), I(ev["ll"][:, 0]), I(ev["ll"][:, 1]), I(ev["mass"])
    kind = np.where(ev["tun"][near], "tunnel", np.where(ev["bri"][near], "bridge", ""))
    return [{"km": round(float(t[i]) / 1000, 3), "elev": round(float(e[i]), 1), "road_elev": round(float(z[i]), 1),
             "grade": round(float(g[i]), 2), "lat": round(float(la[i]), 6), "lng": round(float(ln[i]), 6),
             "structure": str(kind[i]), "existing": bool(ev["on_road"][near[i]]), "mass": round(float(m[i]))} for i in range(len(t))]


def _legs(ctx, ev):
    """Duraklara göre eksen bölümleri."""
    xy = ev["al"]["xy"]
    cuts = [0]
    for w in ctx.waypoints:
        p = ctx.utm.to_xy([[w["lat"], w["lng"]]])[0]
        cuts.append(int(np.argmin(np.hypot(*(xy - p).T))))
    cuts = sorted(set(cuts + [len(xy) - 1]))
    return [{"coords": ev["route"]["coords"][a:b + 1], "lanes": ctx.lanes,
             "distance_km": round(float(ev["sta"][b] - ev["sta"][a]) / 1000, 2),
             "grade_pct": round(float(np.abs(ev["grade"][a:b + 1]).mean()), 2)}
            for a, b in zip(cuts, cuts[1:]) if b > a]


def _assemble(ctx, ev, alts, strategy, cb):
    route, sta, ll = ev["route"], ev["sta"], ev["ll"]
    route["segments_coords"] = _legs(ctx, ev)
    route["lanes"] = [ctx.lanes] * len(route["segments_coords"])
    prof = _elevation_profile(ev)

    cb("🛣️ Şerit, trafik ve üstyapı hesaplanıyor...", 82)
    ld = calculate_optimal_lanes(
        road_class=ctx.road_class, aadt=ctx.aadt, terrain_type=ctx.lane_design["parameters"]["terrain_type"],
        distance_km=route["distance_km"], heavy_vehicle_pct=ctx.heavy_pct, lane_width_m=ctx.std["lane_width"],
        elevation_profile=prof)
    if ctx.lanes != ld["optimal_lanes"]:
        ld["rationale"] += f" Kullanıcı {ctx.lanes} şerit belirledi; tasarım bu değerle yapıldı."
    ld["design_lanes"] = ctx.lanes
    traffic = analyze_traffic_demand(route, ctx.layers, ctx.bounds, ctx.gs, ctx.start, ctx.end,
                                     ctx.road_class, lanes=ctx.lanes, aadt=ctx.aadt)
    esal20 = annual_esal(ctx.aadt, ctx.heavy_pct, ctx.lanes) * ((1.025 ** 20 - 1) / 0.025)
    soil_mean = float(ev["S"]["soil"].mean())
    pavement = aashto93_thickness(esal20, round(max(3.0, 12 - 10 * soil_mean), 1))
    uys = create_homogeneous_sections(route, station_risk=(sta / 1000, ev["comb"]), aadt=ctx.aadt,
                                      heavy_pct=ctx.heavy_pct, lanes=ctx.lanes)

    cb("🏛️ Standart ve kalite denetimleri...", 87)
    ssd_short = sum(not c["ssd_ok"] for c in ev["al"]["curves"])
    kgm = validate_route_geometry(route, ctx.layers, ctx.bounds, ctx.gs, ctx.road_class, std=ctx.std,
                                  design_speed=ctx.V, aadt=ctx.aadt, lanes=ctx.lanes,
                                  min_radius=ev["ha"]["min_radius"], ssd_short=ssd_short,
                                  climbing=ld["climbing_lanes"])
    qg = run_quality_gate(route, ev["ha"], ev["va"], road_class=ctx.road_class)

    cb("🌿 Çevre, heyelan ve güvenlik analizleri...", 91)
    season = get_season_warnings(ctx.season)
    eia = generate_eia_report(route, ctx.layers, ctx.bounds, ctx.gs, ctx.std["platform_width"])
    lg = calculate_landslide_risk(ctx.risk_layers, season)["grid"]
    lv = sample_grid(lg, ll[:, 0], ll[:, 1], ctx.bounds)
    ls_stats, ls_zones = route_landslide_stats(lv, sta)
    landslide = {**landslide_report_text(ls_stats), "stats": ls_stats, "zones": [
        {"km": round((a + b) / 2000, 2), "lat": float(np.interp((a + b) / 2, sta, ll[:, 0])),
         "lng": float(np.interp((a + b) / 2, sta, ll[:, 1])), "risk_level": "high" if v > 0.65 else "medium",
         "description": f"KM {a / 1000:.1f}–{b / 1000:.1f}: duyarlılık %{v * 100:.0f}"} for a, b, v in ls_zones]}
    cell = math.sqrt(np.prod(cell_size_m(ctx.bounds, ctx.gs)))
    up = maximum_filter(ctx.layers["slope_raw"], size=2 * max(1, int(round(300 / cell))) + 1)
    avalanche = assess_avalanche_risk(sta, ll, ev["ground"], sample_grid(up, ll[:, 0], ll[:, 1], ctx.bounds))
    construction = estimate_construction_time(route, ctx.layers, season)
    drilling = suggest_drilling_points(route, ctx.layers, ctx.bounds, ctx.gs)
    mid = len(ll) // 2
    weather = fetch_weather(float(ll[mid, 0]), float(ll[mid, 1]))

    samples = {**ev["S"], "protected": sample_grid(ctx.layers["landcover"], ll[:, 0], ll[:, 1], ctx.bounds, order=0)}
    points = findings.collect(sta, ll, samples, ev["ground"], ev["road"], ev["grade"], ev["structures"],
                              ev["junction_design"], ev["culverts"], ev["al"]["curves"], ctx.V,
                              ctx.data["fire_points"], ls_zones)
    new = [s for s in ev["structures"] if not s["existing"]]
    by = lambda t: [s["length_m"] for s in new if s["type"] == t]
    txt = [f"{len(v)} {n} ({sum(v)} m)" for n, v in (("köprü", by("bridge")), ("viyadük", by("viaduct")),
                                                     ("tünel", by("tunnel"))) if v]
    route["design_summary"] = {
        "curves": ev["ha"]["curve_count"], "min_radius": ev["ha"]["min_radius"], "design_speed": ctx.V,
        "radius_violations": len(ev["ha"]["feasibility"]["violations"]), "grade_limit": round(ctx.gmax * 100, 1),
        "grade_violation": bool(ev["va"]["feasibility"]["violations"]), "structures": ", ".join(txt)}
    route["cost_data"] = ev["cost"]
    cb("🧠 Karar gerekçeleri hazırlanıyor...", 95)
    xai = explain_route_selection(route, ctx.layers, ctx.weights, ctx.data["data_sources"], season,
                                  confidence_score=ctx.data["data_confidence"])
    del route["cost_data"]
    xai["insights"] = _insights(ctx, ev, alts, strategy)

    elev_grid, heat, path3d = _grids(ctx, ev)
    cf = ev["va"]["cut_fill"]
    sf = 0.15
    earth = {"total_cut_m3": cf["total_cut_m3"], "total_fill_geometric_m3": cf["total_fill_m3"],
             "total_fill_subgrade_m3": 0, "shrinkage_factor": sf,
             "total_fill_required_m3": round(cf["total_fill_m3"] / (1 - sf)),
             "net_volume_m3": round(cf["total_cut_m3"] - cf["total_fill_m3"] / (1 - sf)),
             "platform_width_m": round(ctx.std["platform_width"], 2)}
    result = {
        "status": "success", "route": route, "bounds": ctx.bounds, "risk_report": _risk_report(route),
        "tech_data": _tech(ctx.layers), "cost_data": ev["cost"],
        "timestamp": datetime.datetime.now().strftime("%d.%m.%Y %H:%M"), "critical_points": points,
        "season_info": season, "data_sources": ctx.data["data_sources"], "real_data_used": True,
        "data_confidence": ctx.data["data_confidence"], "custom_applied": ctx.data["custom_applied"],
        "assumptions": ctx.assumptions, "elevation_grid": elev_grid, "heat_layers": heat, "path_3d": path3d,
        "restricted_polygons": ctx.layers["restricted_polygons"], "xai": xai, "profile": ctx.profile_name,
        "road_class": ctx.road_class, "road_class_label": ctx.std["label"], "lanes": route["lanes"],
        "slope_limit": round(ctx.gmax * 100, 1), "design_speed": ctx.V, "lane_design": ld,
        "construction": construction, "structures": ev["structures"], "junctions": ev["junction_design"],
        "drilling": drilling, "eia": eia,
        "landslide": landslide, "weather": weather, "traffic_demand": traffic, "kgm_compliance": kgm,
        "uys_sections": uys, "pavement": pavement, "lcca": ev["lcca"], "budget": budget_impact_analysis(route),
        "asset_report": generate_asset_report(route, ev["structures"]), "safety": ev["safety"],
        "avalanche": avalanche, "winter_ops": calculate_winter_ops(route, weather), "earthworks": earth,
        "engineering_decisions": [], "strategy": strategy, "strategy_text": get_strategy_description(strategy),
        "strategy_mode": ev["mode"], "horizontal_alignment": ev["ha"], "vertical_alignment": ev["va"],
        "quality_gate": qg, "elevation_profile": prof,
        "alternatives": [{
            "mode": a["mode"], "label": MODE_LABELS[a["mode"]], "coords": a["route"]["coords"],
            **{k: a["route"][k] for k in ("distance_km", "cost_million_tl", "risk_score", "max_slope_pct",
                                          "road_usage_ratio", "structure_km", "total_npv_million_tl")}} for a in alts],
        "mode_label": MODE_LABELS[ev["mode"]],
        "road_spans": [[int(a), int(b)] for a, b in st.runs(ev["on_road"])],
    }
    return to_json(result)


def _insights(ctx, ev, alts, strategy):
    """Sağdaki "motor kararları" kartı için kısa, bu analize özgü cümleler."""
    r = ev["route"]
    out = [("info", f"{ctx.gs}×{ctx.gs} hücrelik arazi modeli kuruldu; veri güven puanı %{ctx.data['data_confidence']}.")]
    if alts and strategy:
        out += [("success", x) for x in strategy["reasoning"][:2]]
        for a in alts:
            d = a["route"]["cost_million_tl"] - r["cost_million_tl"]
            out.append(("info", f"{MODE_LABELS[a['mode']]}: {a['route']['distance_km']} km, "
                        f"{abs(d):.0f} M₺ daha {'pahalı' if d > 0 else 'ucuz'}."))
    out += [("info", a + ".") for a in ctx.assumptions]
    out.append(("success" if not ev["va"]["feasibility"]["violations"] else "warn",
                f"Arazide %{r['terrain_max_slope_pct']} olan eğim, tasarımla %{r['max_slope_pct']}'e indirildi "
                f"(sınır %{ctx.gmax * 100:.1f})."))
    hv = ev["ha"]["feasibility"]["violations"]
    out.append(("warn", f"{len(hv)} kurpta asgari yarıçap sağlanamadı; yerel hız sınırı gerekir.") if hv else
               ("success", f"{ev['ha']['curve_count']} kurbun tamamı asgari yarıçapı sağlıyor."))
    ratio = r["structure_km"] / max(r["distance_km"], 0.1)
    if ratio > 0.25:
        out.append(("warn", f"Güzergâhın %{ratio * 100:.0f}'i köprü/tünel gerektiriyor. {ctx.std['label']} standardı bu "
                    "araziye ağır geliyor: daha düşük yol sınıfı seçmek, ara durakla hattı uzatmak veya uç noktayı "
                    "vadi tabanına kaydırmak maliyeti büyük ölçüde düşürür."))
    top = max(ev["cost"]["items"], key=lambda i: i["total"])
    out.append(("info", f"En büyük maliyet kalemi: {top['name']} ({top['total']} M₺)."))
    if ev["structures"]:
        out.append(("info", f"{len(ev['structures'])} sanat yapısı tespit edildi, "
                    f"{sum(s['existing'] for s in ev['structures'])} tanesi mevcut."))
    return [{"type": t, "time": f"{i * 0.3:.1f}", "text": x} for i, (t, x) in enumerate(out)]


def to_json(o):
    """NumPy türlerini ve NaN/inf değerlerini JSON'a uygun hale getirir."""
    if isinstance(o, dict):
        return {str(k): to_json(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [to_json(v) for v in o]
    if isinstance(o, np.ndarray):
        return to_json(o.tolist())
    if isinstance(o, np.bool_):
        return bool(o)
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, (float, np.floating)):
        return float(o) if math.isfinite(o) else None
    return o


def _choose(ctx, evs):
    """Çok kriterli karşılaştırma. Döner: (seçilen, diğerleri, karar raporu)"""
    if len(evs) == 1:
        return next(iter(evs.values())), [], None
    strategy = rank_strategies({m: e["route"] for m, e in evs.items()}, ctx.params.user_cost)
    best = evs[strategy["recommended_mode"]]
    return best, [evs[m] for m in strategy["order"][1:]], strategy


# ── Genel arayüz ─────────────────────────────────────────────────────────

def analyze(start, end, waypoints=None, season="auto", profile="balanced", road_class="auto", lanes=None,
            slope_limit=None, ai_preferences=None, detailed_params=None, custom=(), progress=None, last=None):
    """Uçtan uca analiz. Kullanıcı hatalarında AnalysisError, veri hatasında DataUnavailable yükseltir."""
    cb = progress or (lambda msg, pct=None: None)
    ctx = _setup(start, end, waypoints, season, profile, road_class, lanes, slope_limit, ai_preferences,
                 detailed_params, custom, cb)
    ends = [_snap_endpoint(ctx, p) if i in (0, len(ctx.waypoints) + 1) else [p["lat"], p["lng"]]
            for i, p in enumerate([ctx.start, *ctx.waypoints, ctx.end])]
    evs = {}
    cb("🛣️ Mevcut yola bağlanan, karma ve yeni güzergâhlar aranıyor...", 38)
    _road_graph(ctx)
    modes = ("existing", "brownfield", "greenfield")
    # Aramalar GIL'i bırakır; üç seçenek aynı anda hesaplanır.
    with ThreadPoolExecutor(3) as ex:
        found = list(ex.map(lambda m: _plans(ctx, m, ends), modes))
    for mode, plans, pct in zip(modes, found, (60, 67, 74)):
        if plans:
            cb(f"📏 {MODE_LABELS[mode]}: yatay ve düşey geometri tasarlanıyor...", pct)
            evs[mode] = _evaluate(ctx, _corridor_design(ctx, ends, plans), mode)
    if not evs:
        raise AnalysisError("Bu iki nokta arasında geçilebilir koridor bulunamadı. Uçlardan biri su veya "
                            "yasak bölgeyle çevrili olabilir; noktayı kaydırıp tekrar deneyin.")
    best, alts, strategy = _choose(ctx, evs)
    (_LAST if last is None else last).update(ctx=ctx, evs=evs, strategy=strategy, al=best["al"])
    out = _assemble(ctx, best, alts, strategy, cb)
    cb("✅ Analiz tamamlandı", 100)
    return out


def select_alternative(mode, progress=None, last=None):
    """Son analizin hesaplanmış başka bir seçeneğini asıl güzergâh yapar (veri indirilmez)."""
    last = _LAST if last is None else last
    ctx, evs = last["ctx"], last["evs"]
    if ctx is None or mode not in evs:
        raise AnalysisError("Bu seçenek artık bellekte değil; analizi yeniden çalıştırın.")
    last["al"] = evs[mode]["al"]
    return _assemble(ctx, evs[mode], [e for m, e in evs.items() if m != mode], last["strategy"],
                     progress or (lambda *a: None))


def _merge_edit(xy, axis, pis, ex, tol=3.0):
    """
    Düzenleme tutamaçları hattın seyreltilmiş hâlidir. İki ucu da yerinde duran kesimde
    tasarımın kendi some noktaları (ve mevcut yol işaretleri) aynen kullanılır; yalnız
    kullanıcının oynattığı kesim değişir. Döner: (PI'lar, mevcut_yol_mu)
    """
    near = lambda q: [np.hypot(*(axis - p).T) for p in q]
    d, at_pi = near(xy), np.array([int(np.argmin(v)) for v in near(pis)])
    at = [int(np.argmin(v)) for v in d]
    same = [float(v.min()) < tol for v in d]
    P, E = [xy[0]], [False]
    n = len(xy) - 1
    kept = [same[i] and same[i + 1] and at[i + 1] > at[i] for i in range(n)]
    for i in range(n):
        if kept[i]:
            m = (at_pi > at[i]) & (at_pi < at[i + 1])
            P += list(pis[m])
            E += list(ex[m])
        # İki yanı da dokunulmamış tutamaç yeni bir köşe değildir.
        if i == n - 1 or not (kept[i] and kept[i + 1]):
            P.append(xy[i + 1])
            E.append(False)
    return np.array(P), np.array(E, bool)


def reevaluate(coords, progress=None, last=None):
    """
    Kullanıcının elle düzenlediği hattı son analizin verileriyle yeniden tasarlar.
    Veri indirilmez; yatay/düşey tasarım, metraj ve maliyet baştan hesaplanır.
    """
    cb = progress or (lambda msg, pct=None: None)
    last = _LAST if last is None else last
    ctx = last["ctx"]
    if ctx is None:
        raise AnalysisError("Önce bir analiz çalıştırın.")
    pts = [[float(a), float(b)] for a, b in coords]
    if len(pts) < 2:
        raise AnalysisError("Düzenlenen güzergâh en az iki nokta içermeli.")
    (s, w), (n, e) = ctx.bounds
    if any(not (s <= a <= n and w <= b <= e) for a, b in pts):
        raise AnalysisError("Güzergâh analiz edilen bölgenin dışına taşıyor. Duraklarla yeni analiz başlatın.")
    cb("📏 Düzenlenen güzergâh yeniden tasarlanıyor...", 40)
    xy, base = ctx.utm.to_xy(pts), last["al"]
    P, ex = _merge_edit(xy, base["xy"], base["pis"], base["ex"])
    P, ex = alignment.make_feasible(P, ctx.V, ctx.std, ex=ex)
    al = alignment.build(P, ctx.V, ctx.std, ctx.utm, max(8.0, float(stations(P)[-1]) / 6000), ex)
    ev = _evaluate(ctx, al, "manual")
    last["al"] = al
    out = _assemble(ctx, ev, list(last["evs"].values()), None, cb)
    cb("✅ Güzergâh güncellendi", 100)
    return out
