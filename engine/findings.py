"""
GeoPath Engine — Güzergâh Bulguları
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Haritadaki işaretçiler ve "Kritik Noktalar" listesi. Her bulgu tasarımdaki gerçek
bir istasyona bağlıdır; bölge ortalamasından veya örneklemeden üretilmez.
"""
import numpy as np

from engine.geo import runs

SEVERITY = {"danger": "high", "warning": "warning", "info": "info", "success": "success",
            "settlement": "warning"}


def _merge_runs(mask, sta, min_len, gap):
    out = []
    for a, b in runs(mask):
        if out and sta[a] - sta[out[-1][1]] < gap:
            out[-1] = (out[-1][0], b)
        else:
            out.append((a, b))
    return [(a, b) for a, b in out if sta[b] - sta[a] >= min_len]


def collect(sta, latlng, samples, ground, road, grade, structures, junctions, culverts, curves,
            V, fires, landslide_zones):
    """samples: eksen boyunca katman değerleri {soil, seismic, settlement, vegetation, …}"""
    out = []
    n = len(sta)

    def at(s):
        i = min(n - 1, int(np.searchsorted(sta, s)))
        return round(float(latlng[i, 0]), 6), round(float(latlng[i, 1]), 6)

    def put(s, kind, icon, title, desc, sev=None, **kw):
        lat, lng = at(s)
        out.append({"lat": lat, "lng": lng, "km": round(s / 1000, 2), "type": kind, "icon": icon,
                    "title": title, "description": desc, "severity": sev or SEVERITY.get(kind, "info"), **kw})

    for s in structures:
        kind = "tunnel" if s["type"] == "tunnel" else "bridge"
        cost = "" if s["existing"] else f" Tahmini {s['cost_million_tl']} M₺."
        put((s["start_m"] + s["end_m"]) / 2, kind, "subway" if kind == "tunnel" else "water",
            f"{s['title']} — {s['length_m']} m", f"{s['reason']}.{cost}", "info",
            start_km=s["start_km"], end_km=s["end_km"], length_m=s["length_m"], structure=s["type"],
            existing=s["existing"])
    for j in junctions:
        put(j["station_m"], "junction", "merge", f"Kavşak: {j['road']}",
            f"{j['angle_deg']}° kesişim. Ön öneri: {j['type']}. Trafik etüdüyle kesinleştirilmeli."
            + "".join(" " + n for n in j["notes"]))
    for c in culverts:
        put(c["station_m"], "info", "water_drop", "Menfez" + (f" — {c['name']}" if c["name"] else ""),
            "Dere geçişi. Kesit, 100 yıllık taşkın debisine göre hesaplanmalı.")

    h = road - ground
    for a, b in _merge_runs(np.abs(h) > 12, sta, 80, 100):
        k = a + int(np.argmax(np.abs(h[a:b + 1])))
        mid = (sta[a] + sta[b]) / 2
        if any(s["start_m"] - 30 <= mid <= s["end_m"] + 30 for s in structures):
            continue
        cut = h[k] < 0
        put(sta[k], "warning", "landscape", f"Derin {'yarma' if cut else 'dolgu'}: {abs(h[k]):.0f} m",
            f"{sta[b] - sta[a]:.0f} m boyunca. " + ("Palyeli şev ve drenaj hendeği gerekir." if cut
                                                    else "Kademeli dolgu ve oturma kontrolü gerekir."))
    for a, b in _merge_runs(np.abs(grade) >= 6, sta, 300, 80):
        g = float(np.abs(grade[a:b + 1]).max())
        put((sta[a] + sta[b]) / 2, "warning", "trending_up", f"Dik rampa: %{g:.1f}",
            f"{sta[b] - sta[a]:.0f} m boyunca %6 ve üzeri eğim. Tırmanma şeridi değerlendirilmeli.")
    for c in curves:
        if not c["feasible"]:
            put(c["station_m"], "danger", "turn_sharp_right", f"Yetersiz yarıçap: R={c['R']:.0f} m",
                f"Asgari {c['R_min_kgm']} m öneriliyor; bu kurpta güvenli hız {c['safe_speed_kmh']} km/sa.")

    for key, th, kind, icon, title, desc in (
        ("seismic", 0.6, "danger", "crisis_alert", "Yüksek sismik tehlike",
         "Yoğun deprem kaydı veya fay yakınlığı. Köprü ve viyadükler için sahaya özel deprem çalışması gerekir."),
        ("soil", 0.65, "warning", "layers", "Zayıf zemin olasılığı",
         "Düz ve ıslak taban arazi. Sondajla doğrulanmalı; zemin iyileştirme gerekebilir."),
        ("settlement", 0.4, "settlement", "location_city", "Yerleşim geçişi",
         "Kamulaştırma, gürültü ve yaya güvenliği önlemleri gerekir."),
        ("protected", 0.8, "danger", "park", "Koruma alanı",
         "Doğa koruma statüsündeki alan. ÇED ve ilgili bakanlık izni gerekir."),
    ):
        if key not in samples:
            continue
        for a, b in _merge_runs(samples[key] > th, sta, 100, 300)[:6]:
            put((sta[a] + sta[b]) / 2, kind, icon, title, f"KM {sta[a] / 1000:.1f}–{sta[b] / 1000:.1f}. {desc}")
    for a, b, v in landslide_zones[:6]:
        put((a + b) / 2, "danger" if v > 0.65 else "warning", "landslide", "Heyelan duyarlılığı",
            f"KM {a / 1000:.1f}–{b / 1000:.1f} arasında dik ve/veya ıslak yamaç (duyarlılık %{v * 100:.0f}).")

    step = 10000 if sta[-1] > 15000 else 1e12
    for s in np.arange(0, sta[-1], step):
        put(s, "speed_limit", "speed", f"Hız sınırı: {V} km/sa", "Tasarım hızına göre.", "info")
    for f in fires:
        out.append({"lat": f["lat"], "lng": f["lng"], "km": 0, "type": "danger", "icon": "local_fire_department",
                    "title": "Aktif yangın noktası", "severity": "high",
                    "description": f"NASA FIRMS tespiti ({f.get('date', '')}), güven: {f.get('confidence', '-')}."})
    out.sort(key=lambda p: p["km"])
    return out
