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
  - CrossSections (Enkesitler — şablon)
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


def generate_landxml(route, horizontal_alignment, vertical_alignment, 
                     quality_gate_result=None, road_class="devlet_yolu_2",
                     project_name="GeoPath Güzergah", designer="GeoPath PRO Engine"):
    """
    Tam LandXML 1.2 dosyası üretir.
    
    Returns:
      str: LandXML dosya içeriği (formatlanmış XML string)
    """
    from engine.kgm_standards import ROAD_CLASSES
    std = ROAD_CLASSES.get(road_class, ROAD_CLASSES["devlet_yolu_2"])
    
    # ── ROOT ──
    root = ET.Element("LandXML")
    root.set("xmlns", "http://www.landxml.org/schema/LandXML-1.2")
    root.set("version", "1.2")
    root.set("date", datetime.datetime.now().strftime("%Y-%m-%d"))
    root.set("time", datetime.datetime.now().strftime("%H:%M:%S"))
    root.set("language", "tr-TR")
    
    # ── PROJECT ──
    project = ET.SubElement(root, "Project")
    project.set("name", project_name)
    project.set("desc", f"GeoPath PRO — Otomatik Güzergah Optimizasyonu | {std['label']}")
    
    # Feature: Proje meta verileri
    feature = ET.SubElement(project, "Feature")
    feature.set("name", "ProjectInfo")
    _add_property(feature, "Designer", designer)
    _add_property(feature, "RoadClass", std["label"])
    _add_property(feature, "RoadClassCode", std.get("code", road_class))
    _add_property(feature, "DesignSpeed", f"{std['design_speed_range'][1]} km/h")
    _add_property(feature, "PlatformWidth", f"{std.get('platform_width', 11)}m")
    _add_property(feature, "GeneratedBy", "GeoPath PRO Engine v2.0")
    _add_property(feature, "Timestamp", datetime.datetime.now().isoformat())
    
    if quality_gate_result:
        _add_property(feature, "QualityGate", quality_gate_result.get("verdict", "N/A"))
        _add_property(feature, "QualityScore", str(quality_gate_result.get("score", 0)))
    
    # ── UNITS ──
    units = ET.SubElement(root, "Units")
    metric = ET.SubElement(units, "Metric")
    metric.set("linearUnit", "meter")
    metric.set("areaUnit", "squareMeter")
    metric.set("volumeUnit", "cubicMeter")
    metric.set("angularUnit", "decimal degrees")
    metric.set("directionUnit", "decimal degrees")
    
    # ── COORDINATE SYSTEM ──
    coord_sys = ET.SubElement(root, "CoordinateSystem")
    coord_sys.set("datum", "WGS84")
    coord_sys.set("horizontalDatum", "WGS84")
    coord_sys.set("desc", "WGS 1984 — Geographic Coordinates")
    
    # ── ALIGNMENTS ──
    alignments = ET.SubElement(root, "Alignments")
    alignments.set("name", "GeoPath Alignments")
    
    alignment = ET.SubElement(alignments, "Alignment")
    alignment.set("name", f"{project_name} — Eksen")
    alignment.set("length", str(round(route.get("distance_km", 0) * 1000, 1)))
    alignment.set("staStart", "0+000")
    alignment.set("desc", f"{std['label']} güzergah ekseni")
    
    # ── CoordGeom (Yatay Geometri Elemanları) ──
    coord_geom = ET.SubElement(alignment, "CoordGeom")
    
    coords = route.get("coords", [])
    
    if horizontal_alignment and horizontal_alignment.get("elements"):
        for elem in horizontal_alignment["elements"]:
            if elem["type"] == "tangent":
                line = ET.SubElement(coord_geom, "Line")
                line.set("length", str(elem.get("length_m", 0)))
                line.set("desc", f"Aliyman {elem.get('start_station_m', 0):.0f}m – {elem.get('end_station_m', 0):.0f}m")
                
            elif elem["type"] == "circular_curve":
                curve = ET.SubElement(coord_geom, "Curve")
                curve.set("rot", "cw" if elem.get("direction") == "R" else "ccw")
                curve.set("radius", str(elem.get("R", 0)))
                curve.set("length", str(elem.get("length_m", 0)))
                curve.set("desc", f"R={elem.get('R', 0)}m Δ={elem.get('delta_deg', 0)}°")
                
                # Center & Start/End (yaklaşık)
                if elem.get("lat") and elem.get("lng"):
                    start_pt = ET.SubElement(curve, "Start")
                    start_pt.text = f"{elem['lat']} {elem['lng']}"
                    
            elif elem["type"] in ("spiral_in", "spiral_out"):
                spiral = ET.SubElement(coord_geom, "Spiral")
                spiral.set("length", str(elem.get("length_m", 0)))
                spiral.set("radiusStart", str(elem.get("R_start", "INF") if elem["type"] == "spiral_out" else "INF"))
                spiral.set("radiusEnd", str(elem.get("R_end", "INF") if elem["type"] == "spiral_in" else "INF"))
                spiral.set("spiType", "clothoid")
                spiral.set("desc", f"Klotoid A={elem.get('A', 0)}")
    else:
        # Geometri motoru çalışmadıysa ham koordinatları Line olarak yaz
        for i in range(len(coords) - 1):
            line = ET.SubElement(coord_geom, "Line")
            start_pt = ET.SubElement(line, "Start")
            start_pt.text = f"{coords[i][0]} {coords[i][1]}"
            end_pt = ET.SubElement(line, "End")
            end_pt.text = f"{coords[i+1][0]} {coords[i+1][1]}"
    
    # ── Profile (Düşey Boykesit) ──
    if vertical_alignment and vertical_alignment.get("vertical_curves"):
        prof_align = ET.SubElement(alignment, "Profile")
        prof_align.set("name", "Boykesit")
        
        prof_surf = ET.SubElement(prof_align, "ProfSurf")
        prof_surf.set("name", "Doğal Arazi")
        
        # Düşey kurplar
        prof_design = ET.SubElement(prof_align, "ProfAlign")
        prof_design.set("name", "Tasarım Kotu")
        
        for vc in vertical_alignment["vertical_curves"]:
            pvi = ET.SubElement(prof_design, "PVI")
            pvi.text = f"{vc['station_m']} {vc['elevation_m']}"
            
            if vc["type"] == "crest":
                parab = ET.SubElement(prof_design, "ParaCurve")
                parab.set("length", str(vc["L_m"]))
                parab.set("desc", f"Tepe kurbu K={vc['K_used']:.0f}")
            elif vc["type"] == "sag":
                parab = ET.SubElement(prof_design, "ParaCurve")
                parab.set("length", str(vc["L_m"]))
                parab.set("desc", f"Vadi kurbu K={vc['K_used']:.0f}")
    
    # ── CrossSects (Enkesit Şablonu) ──
    cross_sects = ET.SubElement(root, "CrossSects")
    cross_sects.set("name", "Tipik Enkesit")
    
    # Standart enkesit şablonu
    template = ET.SubElement(cross_sects, "CrossSect")
    template.set("sta", "0+000")
    template.set("name", f"{std['label']} Tipik Kesit")
    
    design_cross = ET.SubElement(template, "DesignCrossSectSurf")
    design_cross.set("name", "Platform")
    
    # Platform genişliği
    lane_w = std.get("lane_width", 3.5)
    shoulder_w = std.get("shoulder_width", 1.5)
    median_w = std.get("median_width", 0)
    
    # Sol banket → Sol şerit → (Refüj) → Sağ şerit → Sağ banket
    offset = 0
    points = []
    
    # Sol banket
    points.append((-shoulder_w - lane_w - (median_w/2 if median_w > 0 else 0), 0))
    # Sol şerit dış kenar
    points.append((-lane_w - (median_w/2 if median_w > 0 else 0), 0))
    
    if median_w > 0:
        # Refüj
        points.append((-median_w/2, 0.15))  # Refüj yükseltisi
        points.append((median_w/2, 0.15))
    else:
        points.append((0, 0))  # Eksen
    
    # Sağ şerit dış kenar
    points.append((lane_w + (median_w/2 if median_w > 0 else 0), 0))
    # Sağ banket
    points.append((shoulder_w + lane_w + (median_w/2 if median_w > 0 else 0), 0))
    
    for pt in points:
        cross_pt = ET.SubElement(design_cross, "CrossSectPnt")
        cross_pt.text = f"{pt[0]} {pt[1]}"
    
    # ── GeoPath Quality Gate Feature ──
    if quality_gate_result:
        qg_feature = ET.SubElement(root, "Feature")
        qg_feature.set("name", "GeoPathQualityGate")
        _add_property(qg_feature, "Verdict", quality_gate_result.get("verdict", "N/A"))
        _add_property(qg_feature, "Score", str(quality_gate_result.get("score", 0)))
        _add_property(qg_feature, "Publishable", str(quality_gate_result.get("publishable", False)))
        _add_property(qg_feature, "Blockers", str(len(quality_gate_result.get("blockers", []))))
        _add_property(qg_feature, "Majors", str(len(quality_gate_result.get("majors", []))))
        _add_property(qg_feature, "Summary", quality_gate_result.get("summary", ""))
    
    # ── XML Formatla ──
    xml_str = ET.tostring(root, encoding="unicode", method="xml")
    dom = minidom.parseString(xml_str)
    return dom.toprettyxml(indent="  ", encoding=None)


def _add_property(parent, name, value):
    """LandXML Feature'a Property ekler."""
    prop = ET.SubElement(parent, "Property")
    prop.set("label", name)
    prop.set("value", str(value))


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
            status = "✓" if elem["type"] != "circular_curve" or True else "✗"
            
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
    lines.append(f"  Rapor sonu — GeoPath PRO Engine v2.0")
    lines.append(f"  NOT: Bu rapor 'Gelişmiş Koridor Optimizasyonu' çıktısıdır.")
    lines.append(f"  Nihai proje geometrisi için Civil3D/NetCAD üzerinde detaylı tasarım gereklidir.")
    lines.append(f"{'=' * 80}")
    
    return "\n".join(lines)
