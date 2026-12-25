"""
GeoPath Engine — Kalite Kapısı (Quality Gate)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
KGM / AASHTO Hard Feasibility Controller

Bu modül, üretilen güzergahın yayınlanabilir olup olmadığını
kesin mühendislik kriterleriyle belirler.

Kritik bir KGM ihlali varsa rota "YAYINLANAMAZ" olarak işaretlenir.
Ceza/ödül ile yumuşatma YOKTUR — hard constraint mantığıdır.

Kontrol Hiyerarşisi:
  SEVIYE 1 (BLOCKER) — Rota yayınlanamaz, tasarım revizyonu zorunlu
  SEVIYE 2 (MAJOR)   — Rota koşullu yayınlanabilir, KGM onayı gerekir
  SEVIYE 3 (MINOR)   — Uyarı, proje dosyasına not düşülür
"""

def _group(items):
    """Aynı kontrolün tekrar eden bulgularını tek maddede toplar (istasyonlarıyla)."""
    import re
    out = {}
    for it in items:
        kind = re.sub(r"[#\d.,%=<>]+", "", it["title"]).strip()
        out.setdefault((it["code"], kind[:40]), []).append(it)
    res = []
    for group in out.values():
        first = dict(group[0])
        if len(group) > 1:
            first["count"] = len(group)
            first["stations"] = [g.get("station", "") for g in group if g.get("station")][:12]
            first["title"] = f"{len(group)} noktada — {first['title']}"
        res.append(first)
    return res


def run_quality_gate(route, horizontal_alignment, vertical_alignment, road_class="devlet_yolu_2"):
    """
    Tüm mühendislik modüllerinin çıktılarını birleştirerek
    tek bir PASS / CONDITIONAL / FAIL kararı verir.
    
    Parameters:
      route: dict — analyzer.py çıktısı (coords, distance_km, max_slope_pct, ...)
      horizontal_alignment: dict — horizontal_geometry.py çıktısı
      vertical_alignment: dict — vertical_geometry.py çıktısı
      road_class: str
    
    Returns:
      dict: {
        verdict: "PASS" | "CONDITIONAL" | "FAIL",
        publishable: bool,
        blockers: [...],    # SEVIYE 1 — mutlak engel
        majors: [...],      # SEVIYE 2 — koşullu
        minors: [...],      # SEVIYE 3 — bilgi
        score: int,         # 0-100
        summary: str,
        sign_off_required: bool,
      }
    """
    from engine.kgm_standards import ROAD_CLASSES
    std = ROAD_CLASSES.get(road_class, ROAD_CLASSES["devlet_yolu_2"])
    
    blockers = []
    majors = []
    minors = []

    # ═══════════════════════════════════════════
    # SEVIYE 1: BLOCKER KONTROLLERI
    # ═══════════════════════════════════════════
    
    # ── 1.1 Boyuna Eğim: Mutlak Limit (Dağlık Arazi) ──
    max_slope = route.get("max_slope_pct", 0)
    slope_limit = std.get("max_grade_mountain", 8.0)
    if max_slope > slope_limit + 2.0:
        # %2'den fazla aşım → BLOCKER
        blockers.append({
            "code": "QG-B001",
            "category": "Boyuna Eğim",
            "title": f"Eğim sınırı ciddi aşıldı: %{max_slope:.1f} > %{slope_limit + 2:.1f}",
            "standard": f"KGM 2022 §3.2 — {std['label']} maks dağlık eğim: %{slope_limit}",
            "action": "Tünel, viyadük veya güzergah revizyonu zorunlu",
        })
    
    # ── 1.2 Yatay Kurp: Mutlak Min Radius ──
    if horizontal_alignment:
        ha_feasibility = horizontal_alignment.get("feasibility", {})
        ha_violations = ha_feasibility.get("violations", [])
        for v in ha_violations:
            blockers.append({
                "code": "QG-B002",
                "category": "Yatay Geometri",
                "title": v["title"],
                "standard": f"KGM 2022 §4.1 — Min R={std.get('min_curve_radius_min', 120)}m",
                "action": "Kurp yarıçapı artırılmalı veya güzergah kaydırılmalı",
                "station": v.get("station", ""),
            })
    
    # ── 1.3 Düşey Geometri: K Değeri ve Eğim ──
    if vertical_alignment:
        va_feasibility = vertical_alignment.get("feasibility", {})
        va_violations = va_feasibility.get("violations", [])
        for v in va_violations:
            if "GRADE" in v.get("code", ""):
                blockers.append({
                    "code": "QG-B003",
                    "category": "Düşey Eğim",
                    "title": v["title"],
                    "standard": f"KGM 2022 §5.1 — Maks eğim: %{slope_limit}",
                    "action": v.get("detail", "Güzergâh kotu değiştirilmeli, tünel/viyadük değerlendirilmeli"),
                    "station": v.get("station", ""),
                })
            elif "K" in v.get("code", ""):
                blockers.append({
                    "code": "QG-B004",
                    "category": "Düşey Kurp",
                    "title": v["title"],
                    "standard": "KGM 2022 §5.2 — K değeri tablosu",
                    "action": "Düşey kurp uzunluğu artırılmalı",
                    "station": v.get("station", ""),
                })
    
    # ═══════════════════════════════════════════
    # SEVIYE 2: MAJOR KONTROLLER
    # ═══════════════════════════════════════════
    
    # ── 2.1 Eğim: Düz arazi limiti aşımı (dağlık değil) ──
    flat_limit = std.get("max_grade", 6.0)
    if max_slope > flat_limit and max_slope <= slope_limit:
        majors.append({
            "code": "QG-M001",
            "category": "Boyuna Eğim",
            "title": f"En büyük eğim %{max_slope:.1f}: düz arazide sınır %{flat_limit:.0f}, dağlıkta %{slope_limit:.0f}",
            "note": "Dağlık arazi sınıfında kabul edilebilir, arazi sınıflandırması doğrulanmalı",
        })
    
    # ── 2.2 Görüş Mesafesi ──
    if horizontal_alignment:
        ha_warnings = ha_feasibility.get("warnings", [])
        for w in ha_warnings:
            sight = "SSD" in w.get("code", "")
            (majors if sight else minors).append({
                "code": "QG-M002" if sight else "QG-I003",
                "category": "Görüş Mesafesi" if sight else "Yatay Geometri",
                "title": w["title"],
                "note": w.get("detail", "Şev kazısı veya yarıçap büyütme ile çözülebilir"),
                "station": w.get("station", ""),
            })
    
    if vertical_alignment:
        va_warnings = va_feasibility.get("warnings", [])
        for w in va_warnings:
            majors.append({
                "code": "QG-M003",
                "category": "Düşey Geometri",
                "title": w["title"],
                "note": w.get("detail", ""),
                "station": w.get("station", ""),
            })
    
    # ── 2.3 Yatay-Düşey Çakışma ve Uyum (Phase 10) ──
    from engine.geometry_coordination import validate_coordination
    if horizontal_alignment and vertical_alignment:
        hc_list = []
        for c in horizontal_alignment.get("curves", []):
            if "station_m" in c:
                st = float(c["station_m"])
                hc_list.append({"start_m": c.get("start_m", st - 50), "end_m": c.get("end_m", st + 50),
                                "L": c.get("end_m", st + 50) - c.get("start_m", st - 50), "R": c.get("R", 250)})
        
        vc_list = []
        if "vertical_curves" in vertical_alignment:
            for vc in vertical_alignment["vertical_curves"]:
                if "vpi_station" in vc:
                    st = vc["vpi_station"]
                    length = vc.get("length_m", 100)
                    vc_list.append({"start_m": st - length/2, "end_m": st + length/2, "L": length, "type": vc.get("type", "crest")})
                    
        if hc_list and vc_list:
            coord_warnings = validate_coordination(hc_list, vc_list)
            for cw in coord_warnings:
                majors.append({
                    "code": "QG-M004",
                    "category": "Yatay-Düşey Uyum (Çakışma)",
                    "title": cw["title"],
                    "note": cw["detail"],
                })

    # ── 2.4 Kazı-Dolgu Dengesi ──
    if vertical_alignment:
        cf = vertical_alignment.get("cut_fill", {})
        balance = cf.get("balance_m3", 0)
        total_cut = cf.get("total_cut_m3", 1)
        if total_cut > 0 and abs(balance) > total_cut * 0.5:
            majors.append({
                "code": "QG-M005",
                "category": "Kazı-Dolgu",
                "title": f"Kazı-dolgu dengesizliği: {cf.get('balance_status', 'bilinmiyor')} ({abs(balance):.0f} m³)",
                "note": "Mass-haul optimizasyonu veya deponi alanı planlaması gerekli",
            })
    
    # ═══════════════════════════════════════════
    # SEVIYE 3: MINOR (BİLGİLENDİRME)
    # ═══════════════════════════════════════════
    
    # ── 3.1 Kurp Sayısı ──
    if horizontal_alignment:
        curve_count = horizontal_alignment.get("curve_count", 0)
        length_km = horizontal_alignment.get("total_length_km", 1)
        curves_per_km = curve_count / length_km if length_km > 0 else 0
        if curves_per_km > 3:
            minors.append({
                "code": "QG-I001",
                "category": "Geometrik Karmaşıklık",
                "title": f"Yüksek kurp yoğunluğu: {curves_per_km:.1f} kurp/km",
                "note": "Sürücü konforu ve güvenliği açısından değerlendirilmeli",
            })
    
    # ── 3.2 Dever ──
    if horizontal_alignment:
        for c in horizontal_alignment.get("curves", []):
            if c.get("e_pct", 0) > 7.5:
                minors.append({
                    "code": "QG-I002",
                    "category": "Dever",
                    "title": f"Yüksek dever: %{c['e_pct']:.1f} @ {c.get('station_km', '?')}",
                    "note": "Kış koşullarında buzlanma riski değerlendirilmeli",
                })
                break  # İlk örneği say
    
    # ═══════════════════════════════════════════
    # KARAR (VERDICT)
    # ═══════════════════════════════════════════
    
    blockers, majors, minors = _group(blockers), _group(majors), _group(minors)
    if blockers:
        verdict = "FAIL"
        publishable = False
        score = max(0, 100 - len(blockers) * 30 - len(majors) * 10)
    elif majors:
        verdict = "CONDITIONAL"
        publishable = True  # Koşullu onay ile yayınlanabilir
        score = max(40, 100 - len(majors) * 15 - len(minors) * 3)
    else:
        verdict = "PASS"
        publishable = True
        score = max(70, 100 - len(minors) * 5)
    
    # Verdict rengi ve ikonu
    verdict_display = {
        "PASS": {"label": "GEÇTİ ✅", "color": "#10b981", "icon": "verified"},
        "CONDITIONAL": {"label": "KOŞULLU ⚠️", "color": "#f59e0b", "icon": "warning"},
        "FAIL": {"label": "RED ⛔", "color": "#ef4444", "icon": "block"},
    }
    
    summary_parts = []
    if blockers:
        summary_parts.append(f"⛔ {len(blockers)} kritik ihlal (yayınlanamaz)")
    if majors:
        summary_parts.append(f"⚠️ {len(majors)} önemli uyarı")
    if minors:
        summary_parts.append(f"ℹ️ {len(minors)} bilgi notu")
    if not blockers and not majors:
        summary_parts.append("Tüm KGM/AASHTO geometrik kontrolleri geçildi")
    
    return {
        "verdict": verdict,
        "verdict_display": verdict_display[verdict],
        "publishable": publishable,
        "score": score,
        "blockers": blockers,
        "majors": majors,
        "minors": minors,
        "total_issues": len(blockers) + len(majors) + len(minors),
        "sign_off_required": verdict != "PASS",
        "summary": " | ".join(summary_parts),
        "road_class": road_class,
        "road_class_label": std.get("label", road_class),
    }
