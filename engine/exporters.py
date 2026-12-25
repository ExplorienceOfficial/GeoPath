"""
GeoPath Engine — Dosya Dışa Aktarımı (KMZ, DXF, SVG)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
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
        "cost": cost.get("grand_total", 0)}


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
    kml = (f'<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2"><Document>'
           f"<name>GeoPath PRO — Güzergâh</name><description>{e(info)}</description>"
           f"<Folder><name>Noktalar</name>{''.join(parts)}</Folder>"
           f"<Placemark><name>Güzergâh ({m['km']:.1f} km)</name><description>{e(info)}</description>"
           f"<Style><LineStyle><color>ff2d2de6</color><width>4</width></LineStyle></Style><LineString>"
           f"<tessellate>1</tessellate><coordinates>{line(m['coords'])}</coordinates></LineString></Placemark>"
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
    doc.units = ezdxf.units.M
    msp = doc.modelspace()
    for name, col in (("EKSEN", 1), ("NOKTALAR", 3), ("DURAKLAR", 2), ("BILGI", 5), ("ISTASYON", 4),
                      ("KOPRU", 150), ("TUNEL", 30), ("BOYKESIT_ARAZI", 94), ("BOYKESIT_KIRMIZI_KOT", 1),
                      ("BOYKESIT_CERCEVE", 8)):
        doc.layers.add(name, color=col)
    msp.add_lwpolyline(xy, dxfattribs={"layer": "EKSEN", "lineweight": 50})
    L = float(sta[-1])
    h = min(40.0, max(6.0, L / 1500))

    def at(s):
        i = min(len(sta) - 2, max(0, int(np.searchsorted(sta, s)) - 1))
        d = (xy[i + 1] - xy[i]) / max(1e-9, float(np.hypot(*(xy[i + 1] - xy[i]))))
        return np.array([np.interp(s, sta, xy[:, 0]), np.interp(s, sta, xy[:, 1])]), np.array([-d[1], d[0]])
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
    x0, y0 = float(xy[:, 0].min()), float(xy[:, 1].min()) - h * 12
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
        msp.add_text("BOYKESİT (düşey ölçek x10)", height=h, dxfattribs={"layer": "BILGI"}
                     ).set_placement((x0, yb - h * 2))
        y0 = yb - h * 4
    for j, t in enumerate((f"GeoPath PRO — {m['date']}", f"Koordinat sistemi: WGS84 / UTM {utm.zone}N (EPSG:{utm.epsg})",
                           f"Uzunluk: {L / 1000:.3f} km", f"Risk: {m['grade']} ({m['label']}) {m['risk']}/100",
                           f"Tahmini maliyet: {m['cost']} Milyon TL",
                           "Ön fizibilite çizimidir; uygulama projesi yerine geçmez.")):
        msp.add_text(t, height=h, dxfattribs={"layer": "BILGI"}).set_placement((x0, y0 - j * h * 1.7))
    doc.saveas(path)
    return path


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
         f'<polyline points="{pts}" fill="none" stroke="#38bdf8" stroke-width="3" stroke-linejoin="round"/>']
    for s in m["structures"]:
        if s.get("start_m") is None:
            continue
        sel = q[(sta >= s["start_m"]) & (sta <= s["end_m"])]
        if len(sel) >= 2:
            c = "#fb923c" if s["type"] == "tunnel" else "#e2e8f0"
            o.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in sel)}" fill="none" stroke="{c}" '
                     f'stroke-width="7"><title>{e(s["title"])} {s["length_m"]} m</title></polyline>')
    step = next(v for v in (1, 2, 5, 10, 20, 50, 100) if m["km"] / v <= 15)
    for km in np.arange(step, m["km"], step):
        x, y = np.interp(km * 1000, sta, q[:, 0]), np.interp(km * 1000, sta, q[:, 1])
        o.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="#67e8f9"/>'
                 f'<text x="{x + 7:.1f}" y="{y + 4:.1f}" font-size="10" fill="#67e8f9">{km:.0f} km</text>')
    for (x, y), c, t in ((q[0], "#22c55e", "Başlangıç"), (q[-1], "#ef4444", "Bitiş")):
        o.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="7" fill="{c}"/>'
                 f'<text x="{x + 12:.1f}" y="{y + 4:.1f}" font-size="13" font-weight="600" fill="{c}">{t}</text>')
    by = H - box
    o.append(f'<rect x="20" y="{by}" width="{W - 40}" height="{box - 20}" rx="10" fill="#1e293b"/>'
             f'<text x="40" y="{by + 32}" font-size="16" font-weight="700" fill="#f8fafc">GeoPath PRO — Güzergâh Raporu</text>'
             f'<text x="40" y="{by + 58}" font-size="12" fill="#cbd5e1">{e(m["date"])} · {m["km"]:.1f} km · Risk {e(m["grade"])} '
             f'({e(m["label"])}) {m["risk"]}/100 · {m["cost"]} Milyon ₺</text>'
             f'<text x="40" y="{by + 80}" font-size="10" fill="#94a3b8">Harita verisi © OpenStreetMap katkıcıları (ODbL)</text></svg>')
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
