"""Tasarım motoru testleri — internet gerektirmez."""
import json
import math
import xml.etree.ElementTree as ET
import zipfile

import numpy as np
import pytest

from engine import alignment, auth, costing, custom_layers, exporters, pathfinder, pipeline, profile, roadnet
from engine import structures as st
from engine.geo import UTM, polyline_crossings, rdp, stations
from engine.kgm_standards import ROAD_CLASSES
from engine.lcca import calculate_lcca
from engine.real_data import osm
from engine.uys import _aashto93_log_w18, aashto93_thickness

STD = ROAD_CLASSES["devlet_yolu_2"]


# ── Coğrafi hesap ──

def test_utm_known_point_and_roundtrip():
    e, n = UTM(31).forward(48.8582, 2.2945)              # Eyfel Kulesi: 31U 448252 5411933
    assert abs(e - 448252) < 2 and abs(n - 5411933) < 2
    lat, lng = UTM(36).inverse(*UTM(36).forward(39.925, 32.8369))
    assert abs(lat - 39.925) < 1e-8 and abs(lng - 32.8369) < 1e-8


def test_crossings_and_rdp():
    xy = np.array([[0, 0], [100, 0], [200, 0.0]])
    c = polyline_crossings(xy, [[50, -10, 50, 10], [150, 5, 150, 20], [120, -5, 130, 5]])
    assert [round(s) for s, _, _ in c] == [50, 125]
    assert list(rdp(np.array([[0, 0], [50, 1], [100, 0]]), 5)) == [0, 2]


# ── Yatay geometri ──

def _zigzag(seed, n=14):
    r = np.random.default_rng(seed)
    return np.column_stack([np.cumsum(r.uniform(150, 900, n)) + 5e5, np.cumsum(r.uniform(-500, 500, n)) + 4.4e6])


@pytest.mark.parametrize("seed", range(6))
def test_alignment_respects_minimum_radius(seed):
    P = alignment.make_feasible(_zigzag(seed), 70, STD)
    al = alignment.build(P, 70, STD, UTM(36))
    assert np.allclose(al["xy"][0], P[0]) and np.allclose(al["xy"][-1], P[-1], atol=0.01)
    if len(P) > 3:
        assert all(c["feasible"] for c in al["curves"])
    # Eğrilik doğrudan çizilen noktalardan ölçülür; tasarım değerine güvenilmez.
    d = np.diff(al["xy"], axis=0)
    L = np.hypot(*d.T)
    k = np.abs(np.diff(np.unwrap(np.arctan2(d[:, 1], d[:, 0])))) / ((L[1:] + L[:-1]) / 2)
    rmin = min((c["R"] for c in al["curves"]), default=1e9)
    assert 1 / k.max() > 0.93 * rmin
    assert abs(al["elements"][-1]["end_station_m"] - al["sta"][-1]) < 2
    for a, b in zip(al["elements"], al["elements"][1:]):
        assert math.dist(a["end"], b["start"]) < 0.02


# ── Düşey geometri ──

@pytest.mark.parametrize("seed", range(4))
def test_profile_satisfies_grade_and_k(seed):
    r = np.random.default_rng(seed)
    s = np.arange(0, 8001, 20.0)
    g = 900 + 120 * np.sin(s / r.uniform(700, 1500)) + r.normal(0, 2, len(s))
    z, info = profile.optimize(s, g, 11, 2, 0.07, 30, 20)
    dz = np.diff(info["z"])
    assert info["grade_excess"] < 1e-6
    assert np.abs(dz).max() / info["ds"] <= 0.07 + 1e-6
    curv = np.diff(dz) / info["ds"] ** 2
    assert curv.max() <= 1 / (100 * 20) + 1e-7 and curv.min() >= -1 / (100 * 30) - 1e-7
    assert z[0] == pytest.approx(g[0], abs=0.01) and z[-1] == pytest.approx(g[-1], abs=0.01)


def test_profile_reports_impossible_grade():
    s = np.arange(0, 1001, 20.0)
    z, info = profile.optimize(s, np.linspace(0, 200, len(s)), 11, 2, 0.08, 30, 20)
    # Eğim sınırı yine aşılmaz; eksik kalan kot ihlal olarak bildirilir.
    assert np.abs(np.diff(info["z"])).max() / info["ds"] <= 0.08 + 1e-6
    assert info["end_gap"] > 50
    assert profile.report(s, s * 0, z, info, 11, 0.08, 30, 20, 1, 1)["feasibility"]["violations"]


def test_ridge_becomes_tunnel_and_volume_excludes_it():
    s = np.arange(0, 6001, 20.0)
    g = 800 + 260 * np.exp(-((s - 3000) / 350) ** 2)
    z, _ = profile.optimize(s, g, 11, 2, 0.06, 30, 20)
    no = np.zeros(len(s), bool)
    items, _, tun, bri = st.detect(s, g, z, no, [], no, no, 2)
    assert [i["type"] for i in items].count("tunnel") == 1
    with_t = profile.earthwork(s, g, z, 11, tun | bri)[0]
    assert with_t < 0.5 * profile.earthwork(s, g, z, 11)[0]


def test_earthwork_prism():
    s = np.array([0.0, 100.0])
    cut, fill, _ = profile.earthwork(s, np.zeros(2), np.full(2, 2.0), 10)
    assert cut == 0 and fill == pytest.approx((10 * 2 + 2 * 4) * 100)


# ── Yol bulucu ──

def _layers(n=80):
    z = np.zeros((n, n))
    return {"elevation": z + 500.0, "slope": z.copy(), "settlement": z.copy(), "restricted": z.copy(),
            "road_network": z.copy(), "water_mask": z > 1, "hydrology": z.copy()}


W = {"slope": 1, "settlement": 1, "hydrology": 1}


def _roads(lines, sig=0.5):
    """(satır, sütun) çizgilerinden 50 m hücreli yol ağı; ortak uçlar kavşaktır."""
    U36 = UTM(36)
    xy = [np.array([[5e5 + c * 50, 4.4e6 - r * 50] for r, c in ln], float) for ln in lines]
    g = roadnet.RoadGraph([{"coords": [tuple(p) for p in U36.to_latlng(q)], "signal": sig} for q in xy], U36)
    return pathfinder.Roads.from_graph(g, np.column_stack([(4.4e6 - g.xy[:, 1]) / 50, (g.xy[:, 0] - 5e5) / 50]))


def _plan(L, **kw):
    return pathfinder.plan_corridor(L, W, (40, 5), (40, 74), 50, 50, **kw)


def _cells(plan):
    return [tuple(np.round(p).astype(int)) for road, q in plan.parts if not road for p in q]


def _road_share(plan):
    n = [(road, np.hypot(*np.diff(q, axis=0).T).sum()) for road, q in plan.parts if len(q) > 1]
    return sum(v for r, v in n if r) / sum(v for _, v in n)


def test_path_avoids_restricted_and_settlement():
    L = _layers()
    L["restricted"][20:60, 38:42] = 1
    assert all(L["restricted"][c] < 0.5 for c in _cells(_plan(L)))
    L = _layers()
    L["settlement"][30:50, 30:50] = 1
    assert not any(L["settlement"][c] > 0 for c in _cells(_plan(L)))


def test_path_joins_existing_road_and_leaves_it():
    road = _roads([[(47, 0), (47, 79)]])
    p = _plan(_layers(), roads=road)
    # Uçlar yolda değil: bağlantı yolu → mevcut yol → bağlantı yolu
    assert _road_share(p) > 0.6
    assert not p.parts[0][0] and not p.parts[-1][0] and any(r for r, _ in p.parts)
    assert _road_share(_plan(_layers(), roads=road, mode="greenfield")) == 0


def test_no_jump_between_crossing_but_unconnected_roads():
    # İki yol ızgarada kesişir, ortak düğümleri yoktur (üst geçit): birinden diğerine
    # ancak arazi üzerinden bağlantı yoluyla geçilebilir.
    r = _roads([[(40, 5), (40, 40.3)], [(10, 40), (75, 40)]])
    a = np.repeat(np.arange(len(r.rc)), np.diff(r.ptr))
    on_first = np.abs(r.rc[:, 0] - 40) < 1e-6
    vertical = np.abs(r.rc[:, 1] - 40) < 1e-6
    assert not np.any(on_first[a] & ~vertical[a] & vertical[r.nbr] & ~on_first[r.nbr])


def test_too_steep_road_is_not_followed():
    L = _layers()
    L["elevation"] += 300 * np.exp(-((np.arange(80)[None] - 40) / 6.0) ** 2)     # %40'a varan sırt
    p = _plan(L, roads=_roads([[(40, 5), (40, 74)]]))
    on = np.vstack([q for road, q in p.parts if road] or [np.zeros((0, 2))])
    assert not np.any(np.abs(on[:, 1] - 36) < 1.5)


def test_path_blocked_returns_none():
    L = _layers()
    L["restricted"][:, 40:43] = 1
    assert _plan(L) is None


def test_diagonal_barrier_does_not_leak():
    n = 60
    b = np.eye(n, dtype=bool)
    path, _ = pathfinder.search(np.full((n, n), 50.0), b, (5, 40), (40, 5), 50, 50)
    assert path is None


def test_search_cost_is_symmetric():
    r = np.random.default_rng(1)
    c = 30 + 200 * r.random((60, 60))
    no = np.zeros((60, 60), bool)
    a = pathfinder.search(c, no, (5, 5), (50, 52), 50, 50)[1]
    b = pathfinder.search(c, no, (50, 52), (5, 5), 50, 50)[1]
    assert a == pytest.approx(b, rel=1e-3)


# ── Tünel eğimi ──

def test_tunnel_grade_limit_and_no_false_climb():
    """Kullanıcının bildirdiği hata: hat, tepenin içinde %8 ile tırmanıp geri iniyordu."""
    s = np.arange(0, 20700, 20.0)
    g = np.interp(s / 1000, [0, 2, 2.3, 7, 7.3, 7.5, 7.7, 9.1, 9.5, 10.3, 10.6, 11.2, 11.7, 12, 20.7],
                  [710, 700, 670, 690, 680, 880, 1100, 1050, 860, 820, 710, 690, 580, 560, 540])
    z, info = profile.optimize(s, g, 9, 2, 0.08, 20, 15, voc=100)
    t = info["tunnel"]
    assert t.any() and info["end_gap"] < 0.01
    assert np.abs(np.gradient(z, s)[t]).max() <= profile.TUNNEL_GRADE + 1e-6
    assert z[t].max() <= max(g[0], g[-1]) + 5          # uçlardan yükseğe tırmanmaz
    assert (g - z)[~t].max() < profile.MAX_CUT          # derin kesim açık yarma bırakılmaz


def test_existing_road_curves_are_kept():
    a = np.linspace(0, np.pi, 14)
    P = np.column_stack([5e5 + 60 * np.cos(a), 4.4e6 + 60 * np.sin(a)])
    P = np.vstack([[P[0, 0], P[0, 1] - 400], P, [P[-1, 0], P[-1, 1] - 400]])
    ex = np.array([False] + [True] * 14 + [False])
    Q, e = alignment.make_feasible(P, 70, STD, ex=ex)
    al = alignment.build(Q, 70, STD, UTM(36), ex=e)
    assert al["xy"][:, 1].max() > 4.4e6 + 50            # viraj kesilip atılmadı
    assert al["follow"].any() and all(c["feasible"] for c in al["curves"] if c["existing"])


# ── OSM işleme ──

def test_multipolygon_is_filled_with_hole():
    b = [[39.0, 32.0], [39.1, 32.1]]
    pt = lambda a, c: {"lat": 39 + a, "lon": 32 + c}
    ring = [pt(.02, .02), pt(.02, .08), pt(.08, .08), pt(.08, .02), pt(.02, .02)]
    hole = [pt(.045, .045), pt(.045, .055), pt(.055, .055), pt(.055, .045), pt(.045, .045)]
    rel = {"type": "relation", "tags": {"natural": "water"}, "members": [
        {"type": "way", "role": "outer", "geometry": ring[:3]},
        {"type": "way", "role": "outer", "geometry": ring[:1] + ring[:2:-1][1:] + [ring[2]]},
        {"type": "way", "role": "inner", "geometry": hole}]}
    lake = osm.rasterize([rel], b, 101)["lake_mask"]
    assert lake[30, 30] and not lake[50, 50] and not lake[5, 5]
    assert 0.3 < lake.mean() < 0.4


# ── Özel katmanlar ──

def test_custom_layers_change_analysis_layers():
    fc = custom_layers.load_file("ornek_veriler/ankara_kapsamli_etud_verisi.geojson")
    assert {x["kind"] for x in custom_layers.summarize(fc)} == {"restricted", "fault", "utility"}
    z = np.zeros((200, 200))
    L = {k: z.copy() for k in ("seismic", "soil", "restricted", "settlement")} | {"restricted_polygons": []}
    done = custom_layers.apply(L, [fc], [[39.6, 32.6], [40.0, 33.1]], 200)
    assert len(done) == 5 and L["restricted"].max() == 1 and L["seismic"].max() > 0.9


def test_custom_layer_rejects_unsupported(tmp_path):
    p = tmp_path / "x.shp"
    p.write_text("x")
    with pytest.raises(ValueError, match="desteklenmiyor"):
        custom_layers.load_file(str(p))


def test_kml(tmp_path):
    p = tmp_path / "a.kml"
    p.write_text('<kml xmlns="http://www.opengis.net/kml/2.2"><Placemark><name>Test Fayı</name><LineString>'
                 "<coordinates>32,39,0 32.1,39.1,0</coordinates></LineString></Placemark></kml>", encoding="utf-8")
    assert custom_layers.summarize(custom_layers.load_file(str(p)))[0]["kind"] == "fault"


# ── Maliyet ──

def _q(**kw):
    a = dict(length_km=10, on_road_km=4, lanes=2, platform_w=11, cut_m3=1e5, fill_m3=8e4, structures=[
        {"type": "tunnel", "length_m": 500, "existing": False}, {"type": "bridge", "length_m": 100, "existing": True}],
        culverts=3, settle_mean=0.1, wall_m2=0, junctions=1, road_class="devlet_yolu_2")
    return costing.quantities(**{**a, **kw})


def test_total_equals_sum_and_existing_structures_are_free():
    c = costing.cost(_q())
    assert c["grand_total"] == pytest.approx(sum(i["total"] for i in c["items"]), abs=0.05)
    assert next(i for i in c["items"] if i["name"] == "Tünel")["total"] == 90.0
    assert not any("Köprü" in i["name"] for i in c["items"])
    assert costing.cost(_q(), lanes=4)["grand_total"] > c["grand_total"]


def test_lcca_uses_constant_prices():
    r = calculate_lcca({"distance_km": 10, "cost_million_tl": 100, "risk_score": 0}, aadt=5000)
    annual = 10 * 0.55
    expect = 100 + annual * 9.818 + 58 / 1.08 ** 10
    assert r["npv_million_tl"] == pytest.approx(expect, rel=0.01)


def test_aashto93_solution_satisfies_equation():
    p = aashto93_thickness(10, 8)
    assert _aashto93_log_w18(p["sn_required"], 12000, -1.282) == pytest.approx(7.0, abs=0.02)
    assert p["sn_provided"] >= p["sn_required"]


# ── Uçtan uca (sahte veriyle) ──

class _Dem:
    source, resolution_m = "test", 30

    def sample(self, lat, lng, raw=False):
        return 900 + 60 * np.sin(np.asarray(lat) * 300) + 40 * np.cos(np.asarray(lng) * 250)


@pytest.fixture
def fake_data(monkeypatch):
    def collect(bounds, gs, season="auto", progress_cb=None, custom=()):
        la = np.linspace(bounds[1][0], bounds[0][0], gs)[:, None]
        ln = np.linspace(bounds[0][1], bounds[1][1], gs)[None, :]
        z = np.zeros((gs, gs))
        from engine.real_data.elevation import terrain_grade
        el = _Dem().sample(la, ln) + z
        raw = terrain_grade(el, bounds)
        road = [(39.80, 32.80), (39.77, 32.82), (39.74, 32.83), (39.70, 32.86)]
        els = [{"type": "way", "tags": {"highway": "primary", "name": "D750"},
                "geometry": [{"lat": a, "lon": b} for a, b in road]},
               {"type": "way", "tags": {"waterway": "river", "name": "Test <Çayı>"},
                "geometry": [{"lat": 39.755, "lon": 32.7}, {"lat": 39.755, "lon": 32.95}]}]
        o = osm.rasterize(els, bounds, gs)
        L = {"elevation": el, "slope": np.clip(raw / .45, 0, 1), "slope_raw": raw, "seismic": z + .2, "soil": z + .2,
             "sea_mask": z > 1, **{k: o[k] for k in ("hydrology", "vegetation", "settlement", "landcover", "flood_risk",
                                                    "road_network", "restricted", "restricted_polygons", "water_mask",
                                                    "bridge_mask")}}
        return {"layers": L, "dem": _Dem(), "vectors": {k: o[k] for k in ("roads", "waterways", "railways", "bridges",
                "tunnels")}, "fire_points": [], "data_sources": {"elevation": "test"}, "custom_applied": [],
                "data_confidence": 90}
    monkeypatch.setattr(pipeline, "collect_real_layers", collect)
    monkeypatch.setattr(pipeline, "fetch_weather", lambda *a: {"current": None, "available": False})


A, B = {"lat": 39.80, "lng": 32.80}, {"lat": 39.70, "lng": 32.86}


def test_pipeline_end_to_end(fake_data, tmp_path):
    msgs = []
    r = pipeline.analyze(A, B, progress=lambda m, p=None: msgs.append(p))
    json.dumps(r, allow_nan=False)
    R = r["route"]
    assert msgs[-1] == 100 and r["status"] == "success"
    assert R["max_slope_pct"] <= 8.0 and R["max_slope_pct"] <= r["slope_limit"] + 0.05
    assert R["cost_million_tl"] == r["cost_data"]["grand_total"]
    assert 12 < R["distance_km"] < 20
    assert any("Test" in s["title"] for s in r["structures"])

    # Dışa aktarım: özel karakterli adlar dosyayı bozmamalı
    data = {**r, "start": A, "end": B}
    with zipfile.ZipFile(exporters.export_kmz(data, str(tmp_path / "a"))) as z:
        ET.fromstring(z.read("doc.kml"))
    ET.parse(exporters.export_svg(data, str(tmp_path / "a")))
    import ezdxf
    doc = ezdxf.readfile(exporters.export_dxf(data, str(tmp_path / "a.dwg")))
    pl = doc.modelspace().query('LWPOLYLINE[layer=="EKSEN"]')[0].get_points("xy")
    assert stations(np.array(pl))[-1] / 1000 == pytest.approx(R["distance_km"], abs=0.05)

    from engine.export_landxml import generate_landxml, generate_station_report
    root = ET.fromstring(generate_landxml(R, r["horizontal_alignment"], r["vertical_alignment"]))
    ns = "{http://www.landxml.org/schema/LandXML-1.2}"
    geom = list(root.iter(ns + "CoordGeom"))[0]
    ends = [(g.find(ns + "Start").text, g.find(ns + "End").text) for g in geom]
    assert all(math.dist([float(v) for v in a[1].split()], [float(v) for v in b[0].split()]) < 0.02
               for a, b in zip(ends, ends[1:]))
    assert "YATAY GEOMETR" in generate_station_report(R, r["horizontal_alignment"], r["vertical_alignment"], r["quality_gate"])

    # Elle düzenleme aynı motordan geçer
    e = pipeline.reevaluate([[39.80, 32.80], [39.75, 32.80], [39.70, 32.86]])
    assert e["strategy_mode"] == "manual" and e["route"]["distance_km"] == pytest.approx(13.1, abs=0.2)


def test_detailed_mode_with_empty_lanes(fake_data):
    r = pipeline.analyze(A, B, waypoints=[{"lat": 39.75, "lng": 32.85}], detailed_params={
        "road_class": "devlet_yolu_1", "aadt": 20000, "speed": 90, "terrain": "dalgali", "max_slope": 12,
        "lanes": [], "platform_width": 22, "lane_width": 3.5, "refuge_width": 3})
    assert r["slope_limit"] == 8.0                      # %8 kuralı kullanıcı girdisiyle aşılamaz
    assert len(r["route"]["segments_coords"]) == 2 and r["traffic_demand"]["aadt"] == 20000


@pytest.mark.parametrize("a,b", [(A, A), (A, {"lat": 50, "lng": 10}), (A, {}), (A, {"lat": 37.0, "lng": 36.0})])
def test_bad_input_gives_readable_error(a, b):
    with pytest.raises(pipeline.AnalysisError):
        pipeline.analyze(a, b)


def test_auth(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "USERS_FILE", str(tmp_path / "u.json"))
    assert auth.authenticate("Admin", "admin123")["success"]
    assert "admin123" not in (tmp_path / "u.json").read_text()
    for _ in range(5):
        assert not auth.authenticate("admin", "x")["success"]
    assert "bekleyin" in auth.authenticate("admin", "admin123")["error"]


# ── Kavşak, birim fiyat, metraj ──

def _cross(s, cls, angle=85):
    return {"station_m": s, "class": cls, "name": "", "ref": "X", "signal": .9, "angle_deg": angle}


def test_junction_types_and_spacing():
    from engine import junctions
    sta, ll = np.array([0, 10000.]), np.array([[39.8, 32.8], [39.7, 32.8]])
    tun = [{"type": "tunnel", "start_m": 2100, "end_m": 2600}]
    a, b, c = junctions.design([_cross(2000, "motorway"), _cross(3000, "motorway"), _cross(8000, "primary", 50)],
                               sta, ll, 80, "devlet_yolu_2", 5000, tun, np.zeros(2))
    assert a["grade_separated"] and any("Tünel" in n for n in a["notes"])
    assert any("asgari sınırın" in n for n in b["notes"])              # 1 km arayla iki köprülü kavşak
    assert not c["grade_separated"] and "Dönel" in c["type"] and any("75°" in n for n in c["notes"])
    assert a["cost_million_tl"] > c["cost_million_tl"]
    low = [_cross(5000, "secondary")]
    kind = lambda V, lanes: junctions.design(low, sta, ll, V, "il_yolu", 1000, [], np.zeros(2), lanes)[0]["type"]
    assert kind(50, 2).startswith("Mini") and kind(80, 2).startswith("Tek") and kind(80, 4).startswith("Çok")


def test_unit_price_overrides_reach_cost_and_reset():
    from engine import unit_prices as U
    q = costing.quantities(10, 0, 2, 11, 1e5, 1e5, [], 0, 0, 0, 1, "devlet_yolu_2")
    base, ann = costing.cost(q)["grand_total"], U.annuity()
    try:
        assert U.apply({"CUT_M3": "571", "REAL_DISCOUNT": 0.04, "BILINMEYEN": 1}) == {"CUT_M3": 571, "REAL_DISCOUNT": 0.04}
        assert costing.cost(q)["grand_total"] > base and U.annuity() > ann
        for bad in ("abc", -1, 0, float("nan")):
            with pytest.raises(ValueError):
                U.apply({"FILL_M3": bad})
        assert U.CUT_M3 == 571                                        # hatalı girişte tablo değişmez
    finally:
        U.apply({})
    assert costing.cost(q)["grand_total"] == base and not U.changed()


def test_settings_file(tmp_path, monkeypatch):
    from engine import settings
    monkeypatch.setattr(settings, "SETTINGS_FILE", str(tmp_path / "d" / "s.json"))
    monkeypatch.delenv("NASA_FIRMS_KEY", raising=False)
    assert settings.firms_key() == ""
    settings.update(nasa_firms_key="k", unit_prices={"CUT_M3": 1})
    settings.update(unit_prices=None)
    assert settings.load() == {"nasa_firms_key": "k"}


def test_boq_csv_sums_to_total(fake_data, tmp_path):
    import csv
    r = pipeline.analyze(A, B)
    r["structures"][0]["title"] = "=1+1"
    with open(exporters.export_boq(r, str(tmp_path / "m")), encoding="utf-8-sig") as f:
        rows = list(csv.reader(f, delimiter=";"))
    i = next(k for k, x in enumerate(rows) if x and x[0] == "MALİYET KALEMİ")
    j = next(k for k, x in enumerate(rows) if x and x[0] == "GENEL TOPLAM")
    num = lambda s: float(s.replace(",", "."))
    assert sum(num(x[1]) for x in rows[i + 1:j]) == pytest.approx(num(rows[j][1]), abs=0.05)
    assert any(x and x[0] == "'=1+1" for x in rows)


def test_edit_keeps_untouched_part():
    axis = np.column_stack([np.linspace(0, 1000, 101), np.zeros(101)])
    pis = np.array([[0, 0], [200, 1.0], [400, 1.0], [700, 1.0], [1000, 0]])
    ex = np.array([False, True, True, True, False])
    P, e = pipeline._merge_edit(np.array([[0, 0], [300, 0], [500, 0], [750, 300], [1000.0, 0]]), axis, pis, ex)
    # İlk 500 m aynen durur; 300'deki tutamaç yeni köşe üretmez, 700'deki eski PI kalkar.
    assert P.tolist() == [[0, 0], [200, 1], [400, 1], [500, 0], [750, 300], [1000, 0]]
    assert e.tolist() == [False, True, True, False, False, False]


def test_web_function(fake_data, monkeypatch):
    """api/index.py: akış, seçenekler, bellek boşken yeniden kurma, dışa aktarma ve hatalı istek."""
    import gzip
    import importlib.util
    import io
    import json
    import os
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "api", "index.py")
    spec = importlib.util.spec_from_file_location("geopath_web", path)
    web = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(web)

    def call(fn, *args, zipped=False):
        body = json.dumps({"fn": fn, "args": args}).encode()
        body = gzip.compress(body) if zipped else body
        status = []
        env = {"REQUEST_METHOD": "POST", "CONTENT_LENGTH": str(len(body)), "wsgi.input": io.BytesIO(body)}
        out = b"".join(web.app(env, lambda s, h: status.append(s)))
        if status[0] != "200 OK":
            return status[0]
        return [json.loads(x) for x in gzip.decompress(out).splitlines()]

    req = {"args": [A, B, [], "auto", "balanced", "auto", None, None, None, None], "prices": None, "custom": []}
    rows = call("analyze", req, zipped=True)
    r = next(x["r"] for x in rows if "r" in x)
    alts = [x["alt"] for x in rows if "alt" in x]
    assert r["status"] == "success" and any("p" in x for x in rows)
    assert {a["strategy_mode"] for a in alts} == {a["mode"] for a in r["alternatives"]}
    # Başka bir sunucu örneğine düşen istek girdiden yeniden kurulur
    web._sessions.clear()
    again = call("select", req, r["strategy_mode"])[-1]["r"]
    assert again["route"]["cost_million_tl"] == r["route"]["cost_million_tl"]
    e = call("reevaluate", req, r["strategy_mode"], [[39.80, 32.80], [39.75, 32.80], [39.70, 32.86]])[-1]["r"]
    assert e["strategy_mode"] == "manual"
    full = {**r, "start": A, "end": B}
    for kind in web.EXPORTS:
        out = call("export", kind, {"start": A, "end": B, "waypoints": [], "result": r} if kind == "zip" else full)[0]["r"]
        assert out["status"] == "ok", (kind, out)
    assert call("analyze", {**req, "args": [A, A, []]})[-1]["r"]["status"] == "error"
    assert call("__import__", "os").startswith("404")


def test_osm_uses_next_server_when_first_hangs(monkeypatch):
    import threading
    import urllib.error
    from engine.real_data import osm
    hang = threading.Event()

    def fake(url, **kw):
        if url == "a":
            hang.wait(5)
        if url == "b":
            raise OSError("kapalı")
        return {"elements": [url]}
    monkeypatch.setattr(osm, "get_json", fake)
    monkeypatch.setattr(osm, "OVERPASS_URLS", ["a", "b", "c"])
    monkeypatch.setattr(osm, "HEDGE_S", 0.05)
    assert osm._race(b"") == ["c"]
    assert osm.OVERPASS_URLS == ["c", "a", "b"]
    hang.set()
    monkeypatch.setattr(osm, "RETRY_WAIT_S", 0)
    calls = []

    def busy(url, **kw):                               # ilk turda hepsi yoğun, ikincide biri yanıtlıyor
        calls.append(url)
        if len(calls) <= 3:
            raise urllib.error.HTTPError(url, 504, "yoğun", {}, None)
        return {"elements": [1]}
    monkeypatch.setattr(osm, "get_json", busy)
    assert osm._race(b"") == [1] and len(calls) >= 4
    monkeypatch.setattr(osm, "get_json", lambda url, **kw: {"elements": []})
    assert osm._race(b"") is None


def test_dxf_opens_on_the_drawing(fake_data, tmp_path):
    """AutoCAD açılışında çizim görünmeli, Türkçe yazı tipi ve pafta bulunmalı."""
    import ezdxf
    from engine import exporters
    r = pipeline.analyze(A, B)
    doc = ezdxf.readfile(exporters.export_dxf({**r, "start": A, "end": B}, str(tmp_path / "a")))
    assert not doc.audit().errors
    x, y = doc.modelspace().query('LWPOLYLINE[layer=="EKSEN"]')[0].get_points("xy")[0]
    view = doc.viewports.get("*Active")[0].dxf
    assert abs(view.center.x - x) < view.height * 2 and abs(view.center.y - y) < view.height
    assert doc.styles.get("Standard").dxf.font == "arial.ttf" and "PAFTA" in doc.layout_names()


def test_runs_cover_whole_axis():
    from engine.exporters import _runs
    assert _runs([[2, 5], [7, 9]], 10) == [(0, 2, False), (2, 5, True), (5, 7, False), (7, 9, True)]
    assert _runs(None, 4) == [(0, 3, False)] and _runs([[0, 3]], 4) == [(0, 3, True)]
