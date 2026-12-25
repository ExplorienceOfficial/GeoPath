"""
GeoPath Engine — Metraj ve Maliyet
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Maliyet, tasarımdan çıkan miktarlarla (m³, m², ha, m) birim fiyatların çarpımıdır.
Genel toplam her zaman kalemlerin toplamına eşittir.
"""
from engine import unit_prices as U


def quantities(length_km, on_road_km, lanes, platform_w, cut_m3, fill_m3, structures, culverts,
               settle_mean, wall_m2, junctions, road_class, junction_cost=None, upgrade_km=None):
    """Güzergâhın ölçülebilir büyüklükleri; şerit değişince maliyet bundan yeniden hesaplanır."""
    tun = sum(s["length_m"] for s in structures if s["type"] == "tunnel" and not s["existing"]) / 1000
    bri = sum(s["length_m"] for s in structures if s["type"] != "tunnel" and not s["existing"]) / 1000
    new_km = max(0.0, length_km - on_road_km)
    return {"length_km": length_km, "on_road_km": on_road_km, "new_km": new_km, "lanes": lanes,
            "platform_width_m": platform_w, "cut_m3": cut_m3, "fill_m3": fill_m3,
            "tunnel_km": tun, "bridge_km": bri, "culverts": culverts, "settlement_mean": settle_mean,
            "wall_m2": wall_m2,
            "upgrade_km": 0.15 * on_road_km if upgrade_km is None else upgrade_km, "junctions": junctions, "road_class": road_class,
            "junction_cost": junctions * U.INTERCHANGE.get(road_class, 12.0) if junction_cost is None else junction_cost}


def cost(q, lanes=None):
    """
    quantities() çıktısından kalem kalem maliyet (M₺).
    `lanes` verilirse platform ve hafriyat kaba oranla ölçeklenir (hızlı "ya şöyle olsaydı").
    """
    L0 = q["lanes"]
    jc = q.get("junction_cost", q["junctions"] * U.INTERCHANGE.get(q["road_class"], 12.0))
    L = lanes or L0
    lf = L / 2
    W = q["platform_width_m"] + (L - L0) * 3.5
    ws = W / q["platform_width_m"]
    km, new, old = max(q["length_km"], 0.01), q["new_km"], q["on_road_km"]
    open_km = max(0.0, new - q["tunnel_km"] - q["bridge_km"])
    cut, fill = q["cut_m3"] * ws, q["fill_m3"] * ws
    net = cut - fill
    haul = max(net, 0) * U.SPOIL_M3 + max(-net, 0) * U.BORROW_M3
    upg = q.get("upgrade_km", 0.15 * old)
    ha = (new * (W + 15) + upg * W * 0.5) / 10
    land = U.LAND_RURAL_HA + q["settlement_mean"] ** 1.5 * U.LAND_URBAN_HA
    m3 = lambda v: f"{v:,.0f} m³".replace(",", ".")
    tr = lambda v, d=1: f"{v:.{d}f}".replace(".", ",")
    rows = [
        ("Toprak İşleri (Yarma/Dolgu)", (cut * U.CUT_M3 + fill * U.FILL_M3 + haul) / 1e6,
         f"{m3(cut)} yarma × {U.CUT_M3:.0f} ₺ + {m3(fill)} dolgu × {U.FILL_M3:.0f} ₺ + "
         f"{m3(abs(net))} {'depo' if net > 0 else 'ariyet'}. Hacimler kırmızı kot tasarımından."),
        ("Alt Temel + Temel Tabakası", (open_km + q["tunnel_km"]) * U.BASE_KM * W / 11,
         f"{tr(open_km + q['tunnel_km'])} km yeni yol, {tr(W)} m platform."),
        (f"Asfalt Kaplama — BSK ({L} şerit)", new * U.PAVEMENT_KM * lf,
         f"{tr(new)} km × {L} şerit yeni kaplama."),
        ("Mevcut Yol Üstyapı Yenileme", old * U.REHAB_KM * lf,
         f"{tr(old)} km mevcut koridor × {U.REHAB_KM} M₺/km (2 şerit eşdeğeri)."),
        ("Mevcut Yol Genişletme ve Güçlendirme", upg * (U.BASE_KM * W / 11 + (U.PAVEMENT_KM + U.SIGNAGE_KM) * lf * 0.5),
         f"{tr(old)} km mevcut yolun {tr(upg)} km eşdeğeri; toprak yolda payı yüksek, devlet yolunda düşüktür."),
        ("Köprü / Viyadük", q["bridge_km"] * U.BRIDGE_KM * lf,
         f"{q['bridge_km'] * 1000:.0f} m yeni köprü ve viyadük × {U.BRIDGE_KM:.0f} M₺/km (2 şerit)."),
        ("Tünel", q["tunnel_km"] * U.TUNNEL_KM * lf,
         f"{q['tunnel_km'] * 1000:.0f} m yeni tünel × {U.TUNNEL_KM:.0f} M₺/km (2 şerit)."),
        ("Menfez ve Drenaj", q["culverts"] * U.CULVERT_EACH + (new + 0.3 * old) * U.DRAINAGE_KM,
         f"{q['culverts']} dere geçişi menfezi + hendek ve yüzey drenajı."),
        ("İstinat Duvarları", q["wall_m2"] * U.RETAINING_M2 / 1e6,
         f"{q['wall_m2']:.0f} m² duvar yüzeyi (dik yamaçta şevin sığmadığı kesimler)."),
        ("Kavşak Düzenlemeleri", jc, f"{q['junctions']} ana yol kesişimi; tipine göre köprülü veya eşdüzey."),
        ("Sinyalizasyon, İşaretleme, Otokorkuluk", km * U.SIGNAGE_KM * lf, "Güzergâh boyunca."),
        ("Kamulaştırma", ha * land,
         f"{tr(ha)} ha × {tr(land)} M₺/ha (yerleşim yoğunluğuna göre)."),
        ("ÇED, Etüt ve Sondaj", km * (U.PERMIT_KM + U.GEOTECH_KM), "Çevresel izinler, jeoteknik etüt."),
    ]
    rows = [(n, round(v, 1), i) for n, v, i in rows if v >= 0.05]
    sub = sum(v for _, v, _ in rows)
    rows.append(("Genel Gider ve Öngörülemeyen", round(sub * U.CONTINGENCY, 1),
                 f"Ara toplamın %{U.CONTINGENCY * 100:.0f}'u."))
    total = round(sum(v for _, v, _ in rows), 1)
    return {"items": [{"name": n, "unit": round(v / km, 2), "total": v, "info": i} for n, v, i in rows],
            "grand_total": total, "per_km": round(total / km, 2), "distance_km": round(km, 2),
            "lanes": L, "quantities": q}
