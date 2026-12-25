"""
GeoPath Engine — Sanat Yapıları ve Kesişimler
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Köprü, viyadük, tünel ve menfezler tasarımdan okunur:
  köprü/menfez → eksenin OSM akarsu hatlarıyla geometrik kesişimi
  viyadük      → kırmızı kotun araziden yüksek kaldığı kesim
  tünel        → kırmızı kotun arazinin derininde kaldığı kesim
"""
import math

import numpy as np

from engine import unit_prices as U
from engine.geo import polyline_crossings, resample, runs

VIADUCT_H = 18.0       # bu dolgu yüksekliğinden sonra viyadük
TUNNEL_H = 30.0        # bu yarma derinliğinden sonra tünel
PORTAL_H = 14.0        # tünel ağzı örtü kalınlığı
MIN_TUNNEL = 120.0
MIN_VIADUCT = 60.0
BRIDGE_MONTHS_PER_KM, TUNNEL_MONTHS_PER_KM = 24, 30


def _segments(items, utm):
    """[{coords}] → (M,4) parça dizisi ve her parçanın öğe indeksi"""
    n = np.array([len(it["coords"]) for it in items], int)
    if not len(n) or n.sum() < 2:
        return np.zeros((0, 4)), np.zeros(0, int)
    p = utm.to_xy(np.concatenate([np.asarray(it["coords"], float).reshape(-1, 2) for it in items]))
    own = np.repeat(np.arange(len(items)), n)
    m = own[1:] == own[:-1]
    return np.hstack([p[:-1], p[1:]])[m], own[1:][m]


def water_crossings(xy, waterways, utm):
    """Akarsu geçişleri: [{station_m, width_m, type, name, length_m}]"""
    seg, own = _segments(waterways, utm)
    res = []
    for s, j, sn in polyline_crossings(xy, seg):
        w = waterways[own[j]]
        if w["tunnel"]:
            continue
        span = w["width_m"] / max(sn, 0.35)
        res.append({"station_m": s, "width_m": w["width_m"], "type": w["type"], "name": w["name"],
                    "length_m": span + (20 if w["type"] != "stream" else 0)})
    # Aynı dereyi menderesler nedeniyle arka arkaya kesen geçişler tek yapıdır.
    out = []
    for c in sorted(res, key=lambda c: c["station_m"]):
        if out and c["station_m"] - out[-1]["station_m"] < 60 and c["type"] == out[-1]["type"]:
            out[-1]["length_m"] = max(out[-1]["length_m"], c["station_m"] - out[-1]["station_m"] + c["length_m"])
            continue
        out.append(c)
    return out


def road_crossings(xy, roads, utm, on_road):
    """Eksenin kestiği mevcut yollar (ana yollarda kavşak, tali yolda alt/üst geçit)."""
    use = [r for r in roads if not r["highway"].endswith("_link") and not r["tunnel"]]
    seg, own = _segments(use, utm)
    out = []
    sta = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(xy, axis=0).T))])
    for s, j, sn in polyline_crossings(xy, seg):
        r = use[own[j]]
        # Üzerinde gidilen yolun kendisiyle sığ açılı "kesişimleri" kavşak değildir.
        if sn < 0.35 or (on_road is not None and on_road[np.searchsorted(sta, s) - 1] and sn < 0.6):
            continue
        out.append({"station_m": s, "class": r["class"], "name": r["name"], "ref": r["ref"],
                    "signal": r["signal"], "angle_deg": round(math.degrees(math.asin(min(1, sn))))})
    # Bölünmüş yolun iki kolu ayrı ayrı kesilir; 250 m içinde en önemlisi kalır.
    keep = []
    for c in sorted(out, key=lambda c: -c["signal"]):
        if all(abs(c["station_m"] - k["station_m"]) > 250 for k in keep):
            keep.append(c)
    return sorted(keep, key=lambda c: c["station_m"])


def existing_mask(xy, items, utm, max_dist=35.0):
    """Eksenin mevcut bir tünel/köprü içinden geçtiği noktalar."""
    if not items:
        return np.zeros(len(xy), bool)
    from scipy.spatial import cKDTree
    P = np.vstack([resample(utm.to_xy(t["coords"]), 10) for t in items if len(t["coords"]) >= 2])
    d, _ = cKDTree(P).query(xy, distance_upper_bound=max_dist)
    return np.isfinite(d)


def _intervals(mask, sta, min_len, gap):
    iv = [[sta[a], sta[b]] for a, b in runs(mask)]
    out = []
    for a, b in iv:
        if out and a - out[-1][1] < gap:
            out[-1][1] = b
        else:
            out.append([a, b])
    return [(a, b) for a, b in out if b - a >= min_len]


def detect(sta, ground, road, water_mask, crossings, ex_tunnel, ex_bridge, lanes, new_tunnel=None,
           on_road=None):
    """
    Yapı listesi ve (tünel, köprü) nokta maskelerini üretir.
    water_mask: eksen noktasının göl/deniz üzerinde olup olmadığı
    new_tunnel: düşey tasarımın tünel seçtiği noktalar; verilmezse yarma derinliğinden bulunur
    on_road: mevcut yol üzerindeki noktalar; burada yeni tünel veya viyadük kurulmaz
    """
    h = road - ground
    items = []
    lf = lanes / 2

    def add(kind, a, b, reason, name="", existing=False):
        L = max(b - a, 1.0)
        unit = U.TUNNEL_KM if kind == "tunnel" else U.BRIDGE_KM
        cost = 0.0 if existing else L / 1000 * unit * lf
        rate = TUNNEL_MONTHS_PER_KM if kind == "tunnel" else BRIDGE_MONTHS_PER_KM
        items.append({"type": kind, "start_m": float(a), "end_m": float(b), "length_m": int(round(L)),
                      "name": name, "existing": existing, "reason": reason,
                      "cost_million_tl": round(cost, 1),
                      "construction_months": 0.0 if existing else round(max(3.0, L / 1000 * rate), 1)})

    for a, b in _intervals(ex_tunnel, sta, 40, 60):
        add("tunnel", a, b, "Mevcut tünel (OpenStreetMap) — yeni inşaat gerektirmez", existing=True)
    for a, b in _intervals(ex_bridge & ~ex_tunnel, sta, 20, 40):
        add("bridge", a, b, "Mevcut köprü (OpenStreetMap) — taşıma gücü kontrol edilmeli", existing=True)

    inside = lambda s, kinds=("tunnel", "bridge", "viaduct"): any(
        i["type"] in kinds and i["start_m"] - 25 <= s <= i["end_m"] + 25 for i in items)

    keep_road = np.zeros(len(sta), bool) if on_road is None else np.asarray(on_road, bool)
    deep = (h < -TUNNEL_H) & ~keep_road if new_tunnel is None else np.asarray(new_tunnel, bool)
    for a, b in _intervals(deep & ~ex_tunnel, sta, 20, 200 if new_tunnel is None else 60):
        i, j = np.searchsorted(sta, [a, b])
        j = min(j, len(sta) - 1)
        # Düşey tasarım tüneli kendisi seçtiyse ağız yeri de onundur; yaklaşım yarması tünel değildir.
        while new_tunnel is None and i > 0 and h[i - 1] < -PORTAL_H and not (ex_tunnel | keep_road)[i - 1]:
            i -= 1
        while new_tunnel is None and j < len(sta) - 1 and h[j + 1] < -PORTAL_H and not (ex_tunnel | keep_road)[j + 1]:
            j += 1
        if sta[j] - sta[i] >= MIN_TUNNEL:
            add("tunnel", sta[i], sta[j],
                f"Kırmızı kot arazinin {abs(h[i:j + 1].min()):.0f} m altında; açık yarma yerine tünel ekonomik")
    for a, b in _intervals(water_mask & ~ex_bridge & ~ex_tunnel, sta, 15, 80):
        if not inside((a + b) / 2):
            add("bridge", a - 10, b + 10, "Göl/deniz geçişi")
    for a, b in _intervals((h > VIADUCT_H) & ~ex_bridge & ~keep_road, sta, MIN_VIADUCT, 60):
        if not inside((a + b) / 2):
            i, j = np.searchsorted(sta, [a, b])
            add("viaduct", a, b, f"Vadi geçişi: kırmızı kot araziden en çok {h[i:j + 1].max():.0f} m yüksek")
    culverts = []
    for c in crossings:
        s = c["station_m"]
        if inside(s):
            continue
        label = {"river": "nehir", "canal": "kanal", "stream": "dere"}[c["type"]]
        if c["type"] == "stream":
            culverts.append(c)
        else:
            half = c["length_m"] / 2
            add("bridge", max(0, s - half), min(sta[-1], s + half),
                f"{c['name'] + ' — ' if c['name'] else ''}{label} geçişi", name=c["name"])
    items.sort(key=lambda i: i["start_m"])
    tun = np.zeros(len(sta), bool)
    bri = np.zeros(len(sta), bool)
    for i in items:
        m = (sta >= i["start_m"]) & (sta <= i["end_m"])
        (tun if i["type"] == "tunnel" else bri)[m] = True
    return items, culverts, tun, bri


TITLES = {"bridge": ("🌉", "Köprü"), "viaduct": ("🌉", "Viyadük"), "tunnel": ("🚇", "Tünel")}


def finalize(items, locate):
    """Arayüz alanlarını ekler. locate(istasyon) → (lat, lng)"""
    for i in items:
        icon, title = TITLES[i["type"]]
        mid = (i["start_m"] + i["end_m"]) / 2
        i["icon"] = icon
        i["title"] = (f"{i['name']} Köprüsü" if i["name"] else title) + (" (mevcut)" if i["existing"] else "")
        i["type_label"] = title
        i["lat"], i["lng"] = locate(mid)
        i["km"] = round(mid / 1000, 2)
        i["start_km"], i["end_km"] = round(i["start_m"] / 1000, 3), round(i["end_m"] / 1000, 3)
    return items
