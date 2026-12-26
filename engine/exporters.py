"""
GeoPath Engine — Dosya Dışa Aktarımı (KMZ, DXF, SVG, CSV, ZIP)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Her fonksiyon hedef yola yazar ve yazdığı yolu döndürür; hata durumunda istisna atar.
CAD çıktıları UTM (WGS84) metre koordinatlarındadır, derece değil.
"""
import datetime
import os
import zipfile
from xml.sax.saxutils import escape

import numpy as np

from engine.geo import UTM, fmt_station, stations


def _ensure(path, ext):
    if not path.lower().endswith(ext):
        path += ext
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    return path


def _meta(data):
    r, risk, cost = data.get("route") or {}, data.get("risk_report") or {}, data.get("cost_data") or {}
    coords = [(float(c[0]), float(c[1])) for c in r.get("coords") or [] if len(c) >= 2]
    if len(coords) < 2:
        raise ValueError("Güzergâh verisi bulunamadı.")
    return {
        "coords": coords, "start": data.get("start") or {}, "end": data.get("end") or {},
        "waypoints": [w for w in data.get("waypoints") or [] if isinstance(w, dict) and "lat" in w],
        "structures": data.get("structures") or r.get("structures") or [],
        "profile": data.get("elevation_profile") or [],
        "date": datetime.datetime.now().strftime("%d.%m.%Y %H:%M"),
        "km": r.get("distance_km") or 0, "grade": risk.get("grade", "?"),
        "label": risk.get("grade_label", "?"), "risk": risk.get("overall_risk", 0),
        "cost": cost.get("grand_total", 0), "junctions": data.get("junctions") or [],
        "curves": (data.get("horizontal_alignment") or {}).get("curves") or [],
        "vpis": (data.get("vertical_alignment") or {}).get("vertical_curves") or [],
        "alternatives": [a for a in data.get("alternatives") or [] if len(a.get("coords") or []) >= 2],
        "width": float((data.get("earthworks") or {}).get("platform_width_m") or 0),
        "class": data.get("road_class_label") or "", "speed": data.get("design_speed"),
        "option": data.get("mode_label") or "Güzergâh", "runs": _runs(data.get("road_spans"), len(coords))}


def _runs(spans, n):
    """Ekseni ardışık (başlangıç, bitiş, mevcut_yol_mu) parçalarına böler; uç noktalar ortaktır."""
    out, at = [], 0
    for a, b in sorted((max(0, int(a)), min(n - 1, int(b))) for a, b in spans or []):
        a = max(a, at)
        if b <= a:
            continue
        if a > at:
            out.append((at, a, False))
        out.append((a, b, True))
        at = b
    if at < n - 1:
        out.append((at, n - 1, False))
    return out


def export_kmz(data, path):
    m = _meta(data)
    path = _ensure(path, ".kmz")
    e = lambda s: escape(str(s))
    info = f"Tarih: {m['date']}\nMesafe: {m['km']:.1f} km\nRisk: {m['grade']} ({m['label']}) {m['risk']}/100\n" \
           f"Maliyet: {m['cost']} Milyon TL"

    def pin(name, lat, lng, icon, desc=""):
        return (f"<Placemark><name>{e(name)}</name><description>{e(desc)}</description><Style><IconStyle>"
                f"<Icon><href>http://maps.google.com/mapfiles/kml/paddle/{icon}.png</href></Icon></IconStyle></Style>"
                f"<Point><coordinates>{lng},{lat},0</coordinates></Point></Placemark>")
    parts = [pin("Başlangıç", *m["coords"][0], "grn-circle"), pin("Bitiş", *m["coords"][-1], "red-circle")]
    parts += [pin(f"Durak {i}", w["lat"], w["lng"], "ylw-circle") for i, w in enumerate(m["waypoints"], 1)]
    line = lambda cs: " ".join(f"{b:.7f},{a:.7f},0" for a, b in cs)
    lls = np.array(m["coords"])
    sta = stations(UTM.for_points(m["coords"]).to_xy(lls))
    segs = []
    for s in m["structures"]:
        a, b = s.get("start_m"), s.get("end_m")
        if a is None or b is None:
            continue
        sel = lls[(sta >= a - 15) & (sta <= b + 15)]
        if len(sel) >= 2:
            col = "ff00a5ff" if s["type"] == "tunnel" else "ffff9632"
            segs.append(f"<Placemark><name>{e(s['title'])} ({s['length_m']} m)</name>"
                        f"<description>{e(s.get('reason', ''))}</description><Style><LineStyle><color>{col}</color>"
                        f"<width>7</width></LineStyle></Style><LineString><tessellate>1</tessellate><coordinates>"
                        f"{line(sel)}</coordinates></LineString></Placemark>")
    def path_mark(name, cs, color, width, visible=1):
        return (f"<Placemark><name>{e(name)}</name><visibility>{visible}</visibility><Style><LineStyle><color>{color}</color>"
                f"<width>{width}</width></LineStyle></Style><LineString><tessellate>1</tessellate><coordinates>{line(cs)}"
                f"</coordinates></LineString></Placemark>")
    runs = [path_mark(f"{'Mevcut yol' if old else 'Yeni yol'} · {fmt_station(sta[a])} – {fmt_station(sta[b])}",
                      m["coords"][a:b + 1], "ffd8641f" if old else "ff0c58ea", 5) for a, b, old in m["runs"]]
    alts = [path_mark(f"{a.get('label', 'Seçenek')} ({a.get('distance_km', '?')} km, {a.get('cost_million_tl', '?')} M₺)",
                      a["coords"], "ff888888", 3, 0) for a in m["alternatives"]]
    crosses = [pin(f"Kavşak: {j.get('road', '')}", j["lat"], j["lng"], "wht-circle", j.get("type", ""))
               for j in m["junctions"] if "lat" in j]
    kml = (f'<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2"><Document>'
           f"<name>GeoPath PRO — Güzergâh</name><description>{e(info)}</description>"
           f"<Folder><name>Noktalar</name>{''.join(parts)}</Folder>"
           f"<Folder><name>{e(m['option'])} ({m['km']:.1f} km)</name><description>{e(info)}</description>{''.join(runs)}</Folder>"
           f"<Folder><name>Kavşaklar</name>{''.join(crosses)}</Folder>"
           f"<Folder><name>Diğer seçenekler</name><visibility>0</visibility>{''.join(alts)}</Folder>"
           f"<Folder><name>Sanat Yapıları</name>{''.join(segs)}</Folder></Document></kml>")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("doc.kml", kml)
    return path


def export_dxf(data, path):
    import ezdxf
    m = _meta(data)
    if path.lower().endswith(".dwg"):
        path = path[:-4]
    path = _ensure(path, ".dxf")
    utm = UTM.for_points(m["coords"])
    xy = utm.to_xy(m["coords"])
    sta = stations(xy)
    doc = ezdxf.new("R2010", setup=True)
    doc.styles.get("Standard").dxf.font = "arial.ttf"      # txt.shx Türkçe harfleri "?" gösterir
    doc.units = ezdxf.units.M
    msp = doc.modelspace()
    for name, col in (("EKSEN", 1), ("NOKTALAR", 3), ("DURAKLAR", 2), ("BILGI", 5), ("ISTASYON", 4),
                      ("KOPRU", 150), ("TUNEL", 30), ("BOYKESIT_ARAZI", 94), ("BOYKESIT_KIRMIZI_KOT", 1),
                      ("BOYKESIT_CERCEVE", 8), ("BOYKESIT_EGIM", 6), ("YOL_KENARI_YENI", 30), ("YOL_KENARI_MEVCUT", 5),
                      ("EKSEN_3B", 9), ("KURP", 6), ("KAVSAK", 2), ("DIGER_SECENEKLER", 8), ("PAFTA", 7)):
        doc.layers.add(name, color=col)
    doc.layers.get("EKSEN_3B").off()
    doc.layers.add("GORUNUM", color=8).dxf.plot = 0          # pafta pencerelerinin çerçevesi basılmaz
    msp.add_lwpolyline(xy, dxfattribs={"layer": "EKSEN", "lineweight": 50})
    L = float(sta[-1])
    h = min(40.0, max(6.0, L / 1500))

    def at(s):
        i = min(len(sta) - 2, max(0, int(np.searchsorted(sta, s)) - 1))
        d = (xy[i + 1] - xy[i]) / max(1e-9, float(np.hypot(*(xy[i + 1] - xy[i]))))
        return np.array([np.interp(s, sta, xy[:, 0]), np.interp(s, sta, xy[:, 1])]), np.array([-d[1], d[0]])
    # Platform kenarları gerçek genişlikte; mevcut ve yeni kesimler ayrı katmanda
    if m["width"] > 0:
        t = np.gradient(xy, axis=0)
        t /= np.maximum(np.hypot(t[:, 0], t[:, 1]), 1e-9)[:, None]
        nr = np.column_stack([-t[:, 1], t[:, 0]]) * m["width"] / 2
        for a, b, old in m["runs"]:
            for side in (1, -1):
                msp.add_lwpolyline((xy + side * nr)[a:b + 1],
                                   dxfattribs={"layer": "YOL_KENARI_MEVCUT" if old else "YOL_KENARI_YENI"})
    if m["profile"]:
        pk = [q["km"] * 1000 for q in m["profile"]]
        z = np.interp(sta, pk, [q.get("road_elev", q["elev"]) for q in m["profile"]])
        msp.add_polyline3d(np.column_stack([xy, z]), dxfattribs={"layer": "EKSEN_3B"})
    for a in m["alternatives"]:
        q = utm.to_xy(a["coords"])
        msp.add_lwpolyline(q, dxfattribs={"layer": "DIGER_SECENEKLER", "linetype": "DASHED", "ltscale": h})
        msp.add_text(a.get("label", "Seçenek"), height=h, dxfattribs={"layer": "DIGER_SECENEKLER"}
                     ).set_placement(q[len(q) // 2] + h)
    for c in m["curves"]:
        if c.get("L", 0) >= h * 2:                          # kısa kurplarda etiketler üst üste biner
            p, nrm = at(c["station_m"])
            msp.add_text(f"R={c['R']:.0f} L={c['L']:.0f}", height=h * 0.4, dxfattribs={"layer": "KURP"}
                         ).set_placement(p - nrm * h * 1.2)
    for j in m["junctions"]:
        p = utm.to_xy([[j["lat"], j["lng"]]])[0]
        msp.add_circle(p, h * 0.5, dxfattribs={"layer": "KAVSAK"})
        msp.add_text(f"{j.get('road', '')} — {j.get('type', '')}", height=h * 0.4, dxfattribs={"layer": "KAVSAK"}
                     ).set_placement(p + h * 0.6)
    step = 100 if L < 5000 else 500 if L < 50000 else 1000
    for s in np.arange(0, L + 1, step):
        p, nrm = at(s)
        msp.add_line(p - nrm * h * 0.6, p + nrm * h * 0.6, dxfattribs={"layer": "ISTASYON"})
        msp.add_text(fmt_station(s), height=h * 0.6, dxfattribs={
            "layer": "ISTASYON", "rotation": float(np.degrees(np.arctan2(nrm[1], nrm[0])))}
        ).set_placement(p + nrm * h * 0.8)
    for s in m["structures"]:
        if s.get("start_m") is None:
            continue
        lay = "TUNEL" if s["type"] == "tunnel" else "KOPRU"
        ss = np.unique(np.concatenate([[s["start_m"]], sta[(sta > s["start_m"]) & (sta < s["end_m"])], [s["end_m"]]]))
        pts = np.column_stack([np.interp(ss, sta, xy[:, 0]), np.interp(ss, sta, xy[:, 1])])
        if len(pts) >= 2:
            msp.add_lwpolyline(pts, dxfattribs={"layer": lay, "const_width": h * 0.5})
        p, nrm = at((s["start_m"] + s["end_m"]) / 2)
        msp.add_text(f"{s['title']} L={s['length_m']} m", height=h * 0.7, dxfattribs={"layer": lay}
                     ).set_placement(p - nrm * h * 2.5)
    for name, p in (("BAŞLANGIÇ", xy[0]), ("BİTİŞ", xy[-1])):
        msp.add_circle(p, h * 0.8, dxfattribs={"layer": "NOKTALAR"})
        msp.add_text(name, height=h, dxfattribs={"layer": "NOKTALAR"}).set_placement(p + h * 1.2)
    for i, w in enumerate(m["waypoints"], 1):
        p = utm.to_xy([[w["lat"], w["lng"]]])[0]
        msp.add_circle(p, h * 0.6, dxfattribs={"layer": "DURAKLAR"})
        msp.add_text(f"DURAK {i}", height=h, dxfattribs={"layer": "DURAKLAR"}).set_placement(p + h)

    # Boykesit: planın altında, düşey 10 kat büyütülmüş
    drawn = np.vstack([xy, *(utm.to_xy(a["coords"]) for a in m["alternatives"])])
    lo, hi = drawn.min(0) - h * 4, drawn.max(0) + h * 4
    tall = max(hi[1] - lo[1], (hi[0] - lo[0]) * PLAN_MM[1] / PLAN_MM[0]) * 1.06        # paftadaki plan penceresi
    x0, y0 = float(xy[:, 0].min()), float((lo[1] + hi[1] - tall) / 2) - h * 6
    if m["profile"]:
        P = np.array([[q["km"] * 1000, q["elev"], q.get("road_elev", q["elev"])] for q in m["profile"]], float)
        base = np.floor(P[:, 1:].min() / 10) * 10
        top = np.ceil(P[:, 1:].max() / 10) * 10
        yb = y0 - (top - base) * 10
        for col, lay in ((1, "BOYKESIT_ARAZI"), (2, "BOYKESIT_KIRMIZI_KOT")):
            msp.add_lwpolyline(np.column_stack([x0 + P[:, 0], yb + (P[:, col] - base) * 10]), dxfattribs={"layer": lay})
        msp.add_lwpolyline([(x0, yb), (x0 + L, yb), (x0 + L, yb + (top - base) * 10), (x0, yb + (top - base) * 10)],
                           close=True, dxfattribs={"layer": "BOYKESIT_CERCEVE"})
        gap = max(10.0, np.ceil((top - base) / 100) * 10)
        for z in np.arange(base, top + 1, gap):
            y = yb + (z - base) * 10
            msp.add_line((x0, y), (x0 + L, y), dxfattribs={"layer": "BOYKESIT_CERCEVE"})
            msp.add_text(f"{z:.0f} m", height=h * 0.7, dxfattribs={"layer": "BOYKESIT_CERCEVE"}
                         ).set_placement((x0 - h * 5, y))
        for s in np.arange(0, L + 1, step * 2):
            msp.add_line((x0 + s, yb), (x0 + s, yb + (top - base) * 10), dxfattribs={"layer": "BOYKESIT_CERCEVE"})
            msp.add_text(fmt_station(s), height=h * 0.5, dxfattribs={"layer": "BOYKESIT_CERCEVE"}
                         ).set_placement((x0 + s, yb - h * 0.9))
        for s in m["structures"]:
            if s.get("start_m") is not None:
                msp.add_lwpolyline([(x0 + s["start_m"], yb + h * 0.4), (x0 + s["end_m"], yb + h * 0.4)], dxfattribs={
                    "layer": "TUNEL" if s["type"] == "tunnel" else "KOPRU", "const_width": h * 0.6})
        # Someler arasında kırmızı kot eğimi
        vs = m["vpis"]
        for a, b in zip(vs, vs[1:]):
            if b["station_m"] - a["station_m"] >= h * 6:
                mid = (a["station_m"] + b["station_m"]) / 2
                y = yb + (np.interp(mid, P[:, 0], P[:, 2]) - base) * 10
                msp.add_text(f"%{a['grade_out_pct']:.2f}", height=h * 0.5, dxfattribs={"layer": "BOYKESIT_EGIM"}
                             ).set_placement((x0 + mid, y + h))
        msp.add_text("BOYKESİT (düşey ölçek x10)", height=h, dxfattribs={"layer": "BILGI"}
                     ).set_placement((x0, yb - h * 2))
        y0 = yb - h * 4
        split = yb + (top - base) * 10 + h
    else:
        split = y0
    notes = (f"GeoPath PRO — {m['date']}", f"{m['option']} · {m['class']} · {m['speed'] or '?'} km/sa",
             f"Koordinat sistemi: WGS84 / UTM {utm.zone}N (EPSG:{utm.epsg})", f"Uzunluk: {L / 1000:.3f} km",
             f"Risk: {m['grade']} ({m['label']}) {m['risk']}/100", f"Tahmini maliyet: {m['cost']} Milyon TL",
             "Ön fizibilite çizimidir; uygulama projesi yerine geçmez.")
    for j, t in enumerate(notes):
        msp.add_text(t, height=h, dxfattribs={"layer": "BILGI"}).set_placement((x0, y0 - j * h * 1.7))
    _sheet(doc, lo, hi, x0, L, split, y0 + h * 2, h, notes)
    # Çizim, UTM konumunda açılsın (varsayılan görünüm 0,0'a bakar ve boş görünür)
    from ezdxf import zoom
    box = zoom.extents(msp, factor=1.05)
    if box is not None and box.has_data:
        doc.header["$EXTMIN"], doc.header["$EXTMAX"] = tuple(box.extmin), tuple(box.extmax)
    doc.saveas(path)
    return path


PLAN_MM = (811, 368)          # paftadaki plan penceresi


def _sheet(doc, lo, hi, x0, L, split, bottom, h, notes):
    """A1 yatay pafta: üstte plan, altta boykesit penceresi, sağ altta künye."""
    lay = doc.layout("Layout1")
    doc.layouts.rename("Layout1", "PAFTA")
    lay.page_setup(size=(841, 594), margins=(0, 0, 0, 0), units="mm")
    att = {"layer": "PAFTA"}
    for a, b in (((10, 10), (831, 584)), ((10, 10), (831, 60))):
        lay.add_lwpolyline([a, (b[0], a[1]), b, (a[0], b[1])], close=True, dxfattribs=att)

    def window(center, size, lo, hi):
        w, hh = hi[0] - lo[0], hi[1] - lo[1]
        view = max(hh, w * size[1] / size[0]) * 1.06
        vp = lay.add_viewport(center=center, size=size, view_center_point=((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2),
                              view_height=view)
        vp.dxf.layer = "GORUNUM"
        return view / size[1] * 1000                         # ölçek paydası
    plan = window((420.5, 395), PLAN_MM, lo, hi)
    window((420.5, 135), (811, 140), (x0 - h * 6, bottom), (x0 + L, split))
    for i, t in enumerate(notes):
        lay.add_text(t, height=4.5, dxfattribs=att).set_placement((18 + (i // 4) * 330, 49 - (i % 4) * 10))
    lay.add_text(f"PLAN  yaklaşık 1/{round(plan, -2):.0f}", height=5, dxfattribs=att).set_placement((18, 572))
    lay.add_text("BOYKESİT", height=5, dxfattribs=att).set_placement((18, 207))


def export_svg(data, path):
    m = _meta(data)
    path = _ensure(path, ".svg")
    e = lambda s: escape(str(s))
    xy = UTM.for_points(m["coords"]).to_xy(m["coords"])
    lo, hi = xy.min(0), xy.max(0)
    W, pad, box = 1200, 60, 120
    span = np.maximum(hi - lo, 1.0)
    k = min((W - 2 * pad) / span[0], 1000 / span[1])
    H = int(span[1] * k + 2 * pad + box)
    q = np.column_stack([pad + (xy[:, 0] - lo[0]) * k, pad + (hi[1] - xy[:, 1]) * k])
    sta = stations(xy)
    pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in q)
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
         'font-family="Inter, Arial, sans-serif">', f'<rect width="{W}" height="{H}" rx="12" fill="#0f172a"/>',
         f'<polyline points="{pts}" fill="none" stroke="#020617" stroke-width="7" stroke-linejoin="round"/>']
    for a, b, old in m["runs"]:
        o.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in q[a:b + 1])}" fill="none" '
                 f'stroke="{"#38bdf8" if old else "#fb7a3c"}" stroke-width="4" stroke-linejoin="round"/>')
    for s in m["structures"]:
        if s.get("start_m") is None:
            continue
        sel = q[(sta >= s["start_m"]) & (sta <= s["end_m"])]
        if len(sel) >= 2:
            c = "#c084fc" if s["type"] == "tunnel" else "#2dd4bf"
            o.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in sel)}" fill="none" stroke="{c}" '
                     f'stroke-width="7"><title>{e(s["title"])} {s["length_m"]} m</title></polyline>')
    step = next(v for v in (1, 2, 5, 10, 20, 50, 100) if m["km"] / v <= 15)
    for km in np.arange(step, m["km"], step):
        x, y = np.interp(km * 1000, sta, q[:, 0]), np.interp(km * 1000, sta, q[:, 1])
        o.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="#67e8f9"/>'
                 f'<text x="{x + 6:.1f}" y="{y - 9:.1f}" font-size="11" fill="#67e8f9">{km:.0f} km</text>')
    for (x, y), c, t in ((q[0], "#22c55e", "Başlangıç"), (q[-1], "#ef4444", "Bitiş")):
        o.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="7" fill="{c}"/>'
                 f'<text x="{x:.1f}" y="{y + 24:.1f}" font-size="13" font-weight="600" text-anchor="middle" fill="{c}">{t}</text>')
    by = H - box
    bar = next((v for v in (50, 20, 10, 5, 2, 1, .5, .2, .1) if v * 1000 * k <= 220), .1)     # km
    bx = W - pad - bar * 1000 * k
    o.append(f'<path d="M{bx:.1f} {pad - 22}v8h{bar * 1000 * k:.1f}v-8" fill="none" stroke="#cbd5e1" stroke-width="2"/>'
             f'<text x="{bx:.1f}" y="{pad - 28}" font-size="12" fill="#cbd5e1">{bar:g} km</text>'
             f'<path d="M{pad - 20} {pad + 8}l8 -30l8 30l-8 -7z" fill="#cbd5e1"/>'
             f'<text x="{pad - 16}" y="{pad + 24}" font-size="12" fill="#cbd5e1">K</text>')
    o.append(f'<rect x="20" y="{by}" width="{W - 40}" height="{box - 20}" rx="10" fill="#1e293b"/>'
             f'<text x="40" y="{by + 32}" font-size="16" font-weight="700" fill="#f8fafc">GeoPath PRO — Güzergâh Raporu</text>'
             f'<text x="40" y="{by + 58}" font-size="12" fill="#cbd5e1">{e(m["date"])} · {m["km"]:.1f} km · Risk {e(m["grade"])} '
             f'({e(m["label"])}) {m["risk"]}/100 · {m["cost"]} Milyon ₺</text>'
             f'<text x="40" y="{by + 80}" font-size="10" fill="#94a3b8">Harita verisi © OpenStreetMap katkıcıları (ODbL)</text>')
    for i, (c, t) in enumerate((("#38bdf8", "Mevcut yol"), ("#fb7a3c", "Yeni yol"), ("#c084fc", "Tünel"), ("#2dd4bf", "Köprü"))):
        o.append(f'<rect x="{W - 480 + i * 110}" y="{by + 26}" width="16" height="5" fill="{c}"/>'
                 f'<text x="{W - 458 + i * 110}" y="{by + 33}" font-size="12" fill="#cbd5e1">{t}</text>')
    o.append("</svg>")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(o))
    return path


def export_boq(result, path):
    """
    Metraj ve keşif özeti. Türkçe Excel'in doğrudan açtığı biçim: noktalı virgül ayraç,
    ondalık virgül, UTF-8 BOM.
    """
    import csv
    path = _ensure(path, ".csv")
    q, c, r = result["cost_data"]["quantities"], result["cost_data"], result["route"]

    def n(v, d=2):
        return f"{v:.{d}f}".replace(".", ",")

    def safe(v):                                  # OSM adları Excel'de formül olarak çalışmasın
        v = str(v)
        return "'" + v if v[:1] in ("=", "+", "-", "@") else v
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["GeoPath metraj ve keşif özeti (ön fizibilite)", result.get("timestamp", "")])
        w.writerow(["Yol sınıfı", result.get("road_class_label") or result["road_class"]])
        w.writerow(["Uzunluk (km)", n(r["distance_km"])])
        w.writerow([])
        w.writerow(["METRAJ", "Miktar", "Birim"])
        for name, v, u, d in (("Yeni yol", q["new_km"], "km", 3), ("Mevcut koridor", q["on_road_km"], "km", 3),
                              ("Yarma", q["cut_m3"], "m³", 0), ("Dolgu", q["fill_m3"], "m³", 0),
                              ("Yeni tünel", q["tunnel_km"] * 1000, "m", 0),
                              ("Yeni köprü ve viyadük", q["bridge_km"] * 1000, "m", 0),
                              ("Menfez", q["culverts"], "adet", 0), ("İstinat duvarı", q["wall_m2"], "m²", 0),
                              ("Ana yol kavşağı", q["junctions"], "adet", 0)):
            w.writerow([name, n(v, d), u])
        w.writerow([])
        w.writerow(["MALİYET KALEMİ", "Tutar (M₺)", "Dayanak"])
        for i in c["items"]:
            w.writerow([i["name"], n(i["total"], 1), i["info"]])
        w.writerow(["GENEL TOPLAM", n(c["grand_total"], 1), ""])
        w.writerow([])
        w.writerow(["SANAT YAPISI", "KM", "Boy (m)", "Tutar (M₺)", "Durum"])
        for s in result["structures"]:
            w.writerow([safe(s["title"]), n(s["km"]), n(s["length_m"], 0),
                        n(0 if s["existing"] else s["cost_million_tl"], 1), "mevcut" if s["existing"] else "yeni"])
        w.writerow([])
        w.writerow(["KAVŞAK", "KM", "Önerilen tip", "Toplam YOGT (varsayım)", "Tutar (M₺)"])
        for j in result.get("junctions") or []:
            w.writerow([safe(j["road"]), n(j["km"]), j["type"], j["total_aadt"], n(j["cost_million_tl"], 1)])
    return path


def write_text(builder, r, path):
    """LandXML ve istasyon raporu gibi metin üreten fonksiyonların çıktısını dosyaya yazar."""
    with open(path, "w", encoding="utf-8") as f:
        f.write(builder(r["route"], r["horizontal_alignment"], r["vertical_alignment"], r["quality_gate"],
                        r["road_class"]))
    return path


def export_all(project, path):
    """Bütün biçimleri tek ZIP dosyasında toplar. `project`: .geopath içeriği (girdiler + result)."""
    import json
    import tempfile
    from engine.export_landxml import generate_landxml, generate_station_report
    r = project["result"]
    data = {**r, **{k: project.get(k) for k in ("start", "end", "waypoints")}}
    path = _ensure(path, ".zip")
    with tempfile.TemporaryDirectory() as d, zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        at = lambda name: os.path.join(d, name)
        for f in (export_dxf(data, at("GeoPath_AutoCAD.dxf")), export_kmz(data, at("GeoPath_GoogleEarth.kmz")),
                  export_svg(data, at("GeoPath_Plan.svg")), export_boq(r, at("GeoPath_Metraj_Kesif.csv")),
                  write_text(generate_landxml, r, at("GeoPath_LandXML.xml")),
                  write_text(generate_station_report, r, at("GeoPath_Istasyon_Raporu.txt"))):
            z.write(f, os.path.basename(f))
        z.writestr("GeoPath_Proje.geopath", json.dumps(project, ensure_ascii=False))
    return path
