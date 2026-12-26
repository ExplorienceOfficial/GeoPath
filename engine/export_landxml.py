"""
GeoPath Engine — LandXML / CAD Uyumlu Çıktı Üreteci
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
LandXML 1.2 Standardına Uygun Proje Çıktısı

Bu modül, GeoPath alignment tasarımını Civil3D, NetCAD ve diğer
karayolu tasarım yazılımlarının doğrudan okuyabileceği
LandXML formatında dışa aktarır.

Desteklenen Elemanlar:
  - Alignment (Yatay Güzergah)
  - Profile (Düşey Boykesit)
  - CoordGeom (Geometrik Elemanlar)
  
Referanslar:
  LandXML.org Schema 1.2
  Autodesk Civil3D Import/Export Spesifikasyonu
  NetCAD — LandXML Uyumlu İçe Aktarma
"""

import xml.etree.ElementTree as ET
from xml.dom import minidom
import datetime
import math


def _spiral_pi(e):
    """Klotoidin iki ucundaki teğetlerin kesişimi (LandXML <PI>)."""
    a, b = e["start"], e["end"]
    R = e.get("R_end") or e.get("R_start")
    th = e["length_m"] / (2 * R)                       # toplam sapma
    dx, dy = b[0] - a[0], b[1] - a[1]
    chord, brg = math.hypot(dx, dy), math.atan2(dy, dx)
    # Kirişin düz uçtaki teğetle açısı ≈ θ/3, eğri uçtakiyle ≈ 2θ/3
    entry = th / 3 if e["type"] == "spiral_in" else 2 * th / 3
    t = chord * math.sin(th - entry) / math.sin(th)
    d = brg - entry * (1 if e["direction"] == "L" else -1)
    return a[0] + t * math.cos(d), a[1] + t * math.sin(d)


def generate_landxml(route, horizontal_alignment, vertical_alignment, quality_gate_result=None,
                     road_class="devlet_yolu_2", project_name="GeoPath Güzergâh"):
    """
    LandXML 1.2: yatay eksen (Line/Spiral/Curve) ve kırmızı kot (PVI/ParaCurve).
    Koordinatlar WGS84/UTM metre, LandXML düzeninde "kuzey doğu" sırasındadır.
    """
    from engine.geo import UTM
    from engine.kgm_standards import ROAD_CLASSES
    if not horizontal_alignment or not horizontal_alignment.get("elements"):
        raise ValueError("Yatay geometri bulunamadı.")
    std = ROAD_CLASSES.get(road_class, ROAD_CLASSES["devlet_yolu_2"])
    utm = UTM.for_points(route["coords"])
    now = datetime.datetime.now()
    f = lambda v: f"{v:.4f}"
    ne = lambda p: f"{p[1]:.4f} {p[0]:.4f}"

    def sub(parent, tag, text=None, **attrs):
        el = ET.SubElement(parent, tag, {k: str(v) for k, v in attrs.items()})
        el.text = text
        return el
    root = ET.Element("LandXML", {"xmlns": "http://www.landxml.org/schema/LandXML-1.2", "version": "1.2",
                                  "date": now.strftime("%Y-%m-%d"), "time": now.strftime("%H:%M:%S"),
                                  "language": "Turkish", "readOnly": "false"})
    sub(sub(root, "Units"), "Metric", linearUnit="meter", areaUnit="squareMeter", volumeUnit="cubicMeter",
        temperatureUnit="celsius", pressureUnit="milliBars", angularUnit="decimal degrees",
        directionUnit="decimal degrees")
    sub(root, "CoordinateSystem", desc=f"WGS 84 / UTM zone {utm.zone}N", epsgCode=utm.epsg)
    sub(root, "Project", name=project_name, desc=f"{std['label']} — ön fizibilite")
    sub(root, "Application", name="GeoPath PRO", version="3.1", manufacturer="Explorience Co.")
    L = horizontal_alignment["elements"][-1]["end_station_m"]
    al = sub(sub(root, "Alignments"), "Alignment", name="Eksen", length=f(L), staStart="0.0000",
             desc=std["label"])
    cg = sub(al, "CoordGeom")
    for e in horizontal_alignment["elements"]:
        a, b, ln, sta = e["start"], e["end"], f(e["length_m"]), f(e["start_station_m"])
        if e["type"] == "tangent":
            el, mid = sub(cg, "Line", length=ln, staStart=sta), None
        else:
            rot = "cw" if e["direction"] == "R" else "ccw"
            if e["type"] == "circular_curve":
                el = sub(cg, "Curve", rot=rot, crvType="arc", radius=f(e["R"]), length=ln, staStart=sta)
                mid = ("Center", e["center"])
            else:
                rs, re_ = ("INF", f(e["R_end"])) if e["type"] == "spiral_in" else (f(e["R_start"]), "INF")
                el = sub(cg, "Spiral", length=ln, radiusStart=rs, radiusEnd=re_, rot=rot, spiType="clothoid",
                         staStart=sta)
                mid = ("PI", _spiral_pi(e))
        sub(el, "Start", ne(a))
        if mid:
            sub(el, mid[0], ne(mid[1]))
        sub(el, "End", ne(b))
    if vertical_alignment and "start_elevation_m" in vertical_alignment:
        pa = sub(sub(al, "Profile", name="Boykesit"), "ProfAlign", name="Kırmızı Kot")
        sub(pa, "PVI", f"{0:.4f} {vertical_alignment['start_elevation_m']:.4f}")
        for v in vertical_alignment["vertical_curves"]:
            sub(pa, "ParaCurve", f"{v['station_m']:.4f} {v['elevation_m']:.4f}", length=f(v["L_m"]))
        sub(pa, "PVI", f"{L:.4f} {vertical_alignment['end_elevation_m']:.4f}")
    return minidom.parseString(ET.tostring(root, encoding="unicode")).toprettyxml(indent="  ")


def generate_station_report(route, horizontal_alignment, vertical_alignment, 
                            quality_gate_result=None, road_class="devlet_yolu_2"):
    """
    İstasyon bazlı mühendislik raporu üretir (text format).
    KGM proje dosyası formatına yakın yapıda.
    
    Returns: str (metin rapor)
    """
    from engine.kgm_standards import ROAD_CLASSES
    std = ROAD_CLASSES.get(road_class, ROAD_CLASSES["devlet_yolu_2"])
    
    lines = []
    lines.append("=" * 80)
    lines.append(f"  GeoPath PRO — İSTASYON BAZLI MÜHENDİSLİK RAPORU")
    lines.append(f"  Tarih: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}")
    lines.append(f"  Yol Sınıfı: {std['label']} ({std.get('code', road_class)})")
    lines.append(f"  Tasarım Hızı: {std['design_speed_range'][0]}-{std['design_speed_range'][1]} km/h")
    lines.append("=" * 80)
    
    # ── Genel Bilgiler ──
    lines.append(f"\n  Toplam Uzunluk: {route.get('distance_km', 0):.2f} km")
    lines.append(f"  Maks Eğim: %{route.get('max_slope_pct', 0):.1f}")
    lines.append(f"  Toplam Tırmanış: {route.get('total_ascent_m', 0):.0f}m")
    lines.append(f"  Toplam İniş: {route.get('total_descent_m', 0):.0f}m")
    
    # ── Kalite Kapısı ──
    if quality_gate_result:
        verdict = quality_gate_result.get("verdict_display", {})
        lines.append(f"\n{'─' * 80}")
        lines.append(f"  KALİTE KAPISI: {verdict.get('label', 'N/A')} (Puan: {quality_gate_result.get('score', 0)}/100)")
        lines.append(f"  {quality_gate_result.get('summary', '')}")
        
        if quality_gate_result.get("blockers"):
            lines.append(f"\n  ⛔ KRİTİK İHLALLER ({len(quality_gate_result['blockers'])} adet):")
            for b in quality_gate_result["blockers"]:
                lines.append(f"    [{b['code']}] {b['title']}")
                lines.append(f"      Standart: {b['standard']}")
                lines.append(f"      Aksiyon: {b['action']}")
    
    # ── Yatay Geometri ──
    if horizontal_alignment:
        lines.append(f"\n{'─' * 80}")
        lines.append(f"  YATAY GEOMETRİ (PLAN)")
        lines.append(f"  {horizontal_alignment.get('summary', '')}")
        lines.append(f"\n  {'İSTASYON':<15} {'TİP':<18} {'UZUNLUK':<10} {'R (m)':<10} {'Δ (°)':<10} {'e (%)':<8} {'A':<8} {'DURUM':<10}")
        lines.append(f"  {'─' * 95}")
        
        kept = [(c["start_m"], c["end_m"]) for c in horizontal_alignment.get("curves", []) if c.get("existing")]
        for elem in horizontal_alignment.get("elements", []):
            sta = f"{int(elem.get('start_station_m', 0) // 1000)}+{int(elem.get('start_station_m', 0) % 1000):03d}"
            etype = {
                "tangent": "Aliyman",
                "spiral_in": "Klotoid (Giriş)",
                "circular_curve": "Dairesel Kurp",
                "spiral_out": "Klotoid (Çıkış)",
            }.get(elem["type"], elem["type"])
            
            length = f"{elem.get('length_m', 0):.1f}m"
            R = f"{elem.get('R', '')}" if elem["type"] == "circular_curve" else ""
            delta = f"{elem.get('delta_deg', '')}" if elem["type"] == "circular_curve" else ""
            e = f"{elem.get('e_pct', '')}" if elem["type"] == "circular_curve" else ""
            A = f"{elem.get('A', '')}" if "spiral" in elem["type"] else ""
            status = ""
            if elem["type"] == "circular_curve":
                status = ("mevcut yol" if any(a <= elem["start_station_m"] + elem["length_m"] / 2 <= b for a, b in kept)
                          else "✓" if elem["R"] >= std["min_curve_radius_min"] * 0.995 else "✗")
            
            lines.append(f"  {sta:<15} {etype:<18} {length:<10} {R:<10} {delta:<10} {e:<8} {A:<8} {status:<10}")
    
    # ── Düşey Geometri ──
    if vertical_alignment:
        lines.append(f"\n{'─' * 80}")
        lines.append(f"  DÜŞEY GEOMETRİ (BOYKESİT)")
        lines.append(f"  {vertical_alignment.get('summary', '')}")
        lines.append(f"\n  {'İSTASYON':<15} {'KOT (m)':<12} {'TİP':<12} {'EĞİM GİR (%)':<14} {'EĞİM ÇIK (%)':<14} {'K':<8} {'L (m)':<10} {'DURUM':<10}")
        lines.append(f"  {'─'*95}")
        
        for vc in vertical_alignment.get("vertical_curves", []):
            sta = vc.get("station_km", "")
            elev = f"{vc.get('elevation_m', 0):.1f}"
            vtype = "Tepe" if vc["type"] == "crest" else "Vadi"
            gi = f"{vc.get('grade_in_pct', 0):.2f}"
            go = f"{vc.get('grade_out_pct', 0):.2f}"
            k = f"{vc.get('K_used', 0):.0f}"
            l = f"{vc.get('L_m', 0):.1f}"
            status = "✓" if vc.get("feasible", False) else "✗"
            
            lines.append(f"  {sta:<15} {elev:<12} {vtype:<12} {gi:<14} {go:<14} {k:<8} {l:<10} {status:<10}")
    
    # ── Kazı-Dolgu ──
    if vertical_alignment and vertical_alignment.get("cut_fill"):
        cf = vertical_alignment["cut_fill"]
        lines.append(f"\n{'─' * 80}")
        lines.append(f"  KAZI-DOLGU ÖZETİ")
        lines.append(f"  Toplam Kazı:  {cf.get('total_cut_m3', 0):>12,.0f} m³")
        lines.append(f"  Toplam Dolgu: {cf.get('total_fill_m3', 0):>12,.0f} m³")
        lines.append(f"  Denge:        {cf.get('balance_m3', 0):>12,.0f} m³ ({cf.get('balance_status', '')})")
    
    lines.append(f"\n{'=' * 80}")
    lines.append(f"  Rapor sonu — GeoPath PRO v3.1")
    lines.append(f"  NOT: Bu rapor 'Gelişmiş Koridor Optimizasyonu' çıktısıdır.")
    lines.append(f"  Nihai proje geometrisi için Civil3D/NetCAD üzerinde detaylı tasarım gereklidir.")
    lines.append(f"{'=' * 80}")
    
    return "\n".join(lines)
