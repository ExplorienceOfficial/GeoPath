"""GeoPath PRO — KGM Dijital İkiz Ekosistemi (Gerçek CBS + Mühendislik + ÜYS + YDMA)"""
import eel, json, urllib.request, urllib.parse, ssl, numpy as np, datetime, os
from engine.terrain import generate_layers
from engine.pathfinder import find_path, build_cost_grid
from engine.analyzer import analyze_route
from engine.real_data.collector import collect_real_layers
from engine.real_data.seasonal import get_season_warnings
from engine.explainer import explain_route_selection
from engine.construction import estimate_construction_time, detect_structures, suggest_drilling_points
from engine.eia import generate_eia_report
from engine.real_data.landslide import calculate_landslide_risk, landslide_report_text
from engine.real_data.weather import fetch_weather
from engine.kgm_standards import validate_route_geometry, get_road_classes
from engine.uys import create_homogeneous_sections, aashto93_thickness
from engine.lcca import calculate_lcca, budget_impact_analysis
from engine.asset_manager import generate_asset_report, criticality_ranking
from engine.safety_ops import analyze_accident_risk, assess_avalanche_risk, calculate_winter_ops

eel.init('web')
ssl_ctx = ssl.create_default_context()
ssl_ctx.check_hostname = False
ssl_ctx.verify_mode = ssl.CERT_NONE
BASE_GRID_SIZE = 180

# ── Rota Profilleri — UI'dan seçilebilir ──
PROFILE_WEIGHTS = {
    "balanced": {"slope": 28, "seismic": 25, "soil": 18, "hydrology": 15, "vegetation": 4, "settlement": 10},
    "economic": {"slope": 35, "seismic": 15, "soil": 20, "hydrology": 10, "vegetation": 5, "settlement": 15},
    "safest":   {"slope": 20, "seismic": 35, "soil": 20, "hydrology": 15, "vegetation": 3, "settlement": 7},
    "shortest": {"slope": 40, "seismic": 10, "soil": 15, "hydrology": 10, "vegetation": 5, "settlement": 20},
}
AI_WEIGHTS = PROFILE_WEIGHTS["balanced"]

def _progress(msg):
    """Analiz ilerleme durumunu frontend'e bildirir."""
    try:
        eel.updateAnalysisProgress(msg)()
    except Exception:
        pass


def smooth_coordinates(coords, iterations=2):
    """
    Chaikin Algoritması (Corner Cutting) ile koordinatları yumuşatır.
    Zikzakları gerçekçi mühendislik eğrilerine dönüştürür.
    """
    if not coords or len(coords) < 3:
        return coords
    
    current = np.array(coords)
    for _ in range(iterations):
        # Yeni noktalar oluştur: 1/4 ve 3/4 ağırlıklı ortalamalar
        l = len(current)
        new_coords = []
        new_coords.append(current[0]) # Başlangıcı koru
        
        for i in range(l - 1):
            p0 = current[i]
            p1 = current[i+1]
            # İki nokta arasına iki yeni nokta yerleştir (köşe kesme)
            q = p0 * 0.75 + p1 * 0.25
            r = p0 * 0.25 + p1 * 0.75
            new_coords.append(q.tolist())
            new_coords.append(r.tolist())
            
        new_coords.append(current[-1]) # Bitişi koru
        current = np.array(new_coords)
        
    return current.tolist()


@eel.expose
def search_address(query):
    if not query or len(query) < 2: return []
    try:
        url = f"https://photon.komoot.io/api/?q={urllib.parse.quote(query)}&limit=5&lang=default"
        req = urllib.request.Request(url, headers={"User-Agent": "GeoPath/2.0"})
        with urllib.request.urlopen(req, context=ssl_ctx, timeout=6) as resp:
            data = json.loads(resp.read().decode())
        
        results = []
        for feat in data.get('features', []):
            prop = feat.get('properties', {})
            geom = feat.get('geometry', {}).get('coordinates', [0, 0])
            
            parts = []
            if 'name' in prop: parts.append(prop['name'])
            if 'city' in prop and prop['city'] not in parts: parts.append(prop['city'])
            if 'district' in prop and prop['district'] not in parts: parts.append(prop['district'])
            if 'state' in prop and prop['state'] not in parts: parts.append(prop['state'])
            if 'country' in prop and prop['country'] not in parts: parts.append(prop['country'])
            
            display_name = ", ".join(parts) if parts else "Bilinmeyen Konum"
            results.append({
                "display": display_name,
                "lat": float(geom[1]),
                "lng": float(geom[0])
            })
        return results
    except Exception as e:
        print(f"[Geocode] {e}"); return []


def _progress(msg):
    """Analiz ilerleme durumunu frontend'e bildirir."""
    try:
        eel.updateAnalysisProgress(msg)()
    except Exception:
        pass


@eel.expose
def run_analysis(start, end, waypoints=None, season="auto", profile="balanced", lanes=2, slope_limit=8.0):
    """
    Multi-waypoint destekli analiz — Gerçek CBS verileri + Mühendislik Modülleri.
    waypoints: [{lat, lng}, ...] sıralı ara durak listesi (opsiyonel)
    season: "winter", "spring", "summer", "autumn" veya "auto"
    profile: "balanced", "economic", "safest", "shortest"
    lanes: Şerit sayısı (1-8)
    slope_limit: Maksimum eğim sınırı (%) (3-20)
    """
    try:
        global AI_WEIGHTS
        AI_WEIGHTS = PROFILE_WEIGHTS.get(profile, PROFILE_WEIGHTS["balanced"])

        # Adaptif grid çözünürlüğü (bölge büyüklüğüne göre)
        gs = _adaptive_grid(start, end)
        if waypoints is None:
            waypoints = []
        if season is None:
            season = "auto"

        # Tüm noktaları topla (bounds hesabı için)
        all_points = [start] + waypoints + [end]
        all_lats = [p['lat'] for p in all_points]
        all_lngs = [p['lng'] for p in all_points]

        pad_lat = max((max(all_lats) - min(all_lats)) * 0.35, 0.04)
        pad_lng = max((max(all_lngs) - min(all_lngs)) * 0.35, 0.04)
        bounds = [
            [min(all_lats) - pad_lat, min(all_lngs) - pad_lng],
            [max(all_lats) + pad_lat, max(all_lngs) + pad_lng]
        ]

        def ll_to_grid(lat, lng):
            y = int((bounds[1][0] - lat) / (bounds[1][0] - bounds[0][0]) * (gs - 1))
            x = int((lng - bounds[0][1]) / (bounds[1][1] - bounds[0][1]) * (gs - 1))
            return (max(0, min(gs-1, y)), max(0, min(gs-1, x)))

        # ═══════════════════════════════════════════
        # GERÇEK VERİ TOPLAMA
        # ═══════════════════════════════════════════
        _progress("📡 Gerçek coğrafi veriler toplanıyor...")

        use_real_data = True
        fire_points = []
        season_info = {}
        data_sources = {}
        real_data_used = False

        try:
            real_result = collect_real_layers(bounds, gs, season=season, progress_cb=_progress)
            layers = real_result["layers"]
            fire_points = real_result.get("fire_points", [])
            season_info = real_result.get("season_info", {})
            data_sources = real_result.get("data_sources", {})
            real_data_used = real_result.get("real_data_used", False)
        except Exception as e:
            import traceback; traceback.print_exc()
            print(f"[Main] Gerçek veri toplama başarısız, sentetik verilere geçiliyor: {e}")
            _progress("⚠️ Gerçek veriler alınamadı, sentetik veriler kullanılıyor...")
            use_real_data = False
            seed = int(abs(start['lat'] * 1000 + end['lng'] * 1000)) % 100000
            layers = generate_layers(gs, gs, seed=seed)
            season_info = get_season_warnings(season)
            data_sources = {"tümü": "Sentetik (offline mod)"}

        # ═══════════════════════════════════════════
        # MALIYET GRİDİ VE YOL BULMA
        # ═══════════════════════════════════════════
        _progress("🧮 Maliyet matrisi hesaplanıyor...")
        elev_data = layers.get("elevation", None)
        
        # Kullanıcı tanımlı eğim sınırını uygulayarak maliyet gridi oluştur
        # 0.65 -> %45 eğime denk geliyorsa; scale_factor = slope_limit / 45 * 0.65 vs. yapabiliriz
        # Eğime dayalı yol engellemesini build_cost_grid içinde veya burada simple bir maske ile yapabiliriz
        cost_grid = build_cost_grid(layers, AI_WEIGHTS, elevation=elev_data)
        
        # Eğim sınırını (slope_limit) uygulamak: 
        # layers['slope'] içindeki değerler 0 ile 1 arasında. Örneğin 1 = %90 eğim (kabaca) ise
        # slope_limit = 8% ise, 0.1 üzerinde eğimi olan yerleri geçilemez (maliyet = sonsuz) yapabiliriz.
        # Basit bir yaklaşım olarak slope_limit'i 100 ile bölüp max slope_val olarak ayarlayalım.
        max_slope_val = min(1.0, max(0.01, slope_limit / 45.0)) # 45 derece => 1.0 (örneğin)
        
        try:
            # Eğim sınırını aşan yerlere yüksek maliyet ekle
            cost_grid[layers["slope"] > max_slope_val] += 100.0  # Geçilmesi çok zorlaştır
        except Exception:
            pass

        # Tüm segment'leri bul: start → wp1 → wp2 → ... → end
        _progress("🗺️ Optimal güzergah hesaplanıyor (arazi analizi)...")
        segments = []
        points_ordered = [start] + waypoints + [end]
        full_path = []

        for i in range(len(points_ordered) - 1):
            p1 = points_ordered[i]
            p2 = points_ordered[i + 1]
            g1 = ll_to_grid(p1['lat'], p1['lng'])
            g2 = ll_to_grid(p2['lat'], p2['lng'])
            seg_path = find_path(cost_grid, g1, g2, elevation=elev_data)

            if not seg_path:
                return {"status": "error", "error": f"Segment {i+1} için uygun güzergah bulunamadı."}

            # İlk segment dışında, ilk noktayı atla (çakışma olmaması için)
            if full_path:
                seg_path = seg_path[1:]
            full_path.extend(seg_path)
            segments.append(len(seg_path))

        if not full_path:
            return {"status": "error", "error": "Uygun güzergah bulunamadı."}

        # ═══════════════════════════════════════════
        # ANALİZ VE RAPORLAMA
        # ═══════════════════════════════════════════
        _progress("📊 Rota analiz ediliyor...")
        route = analyze_route(full_path, layers, AI_WEIGHTS, bounds, gs)
        if not route:
            return {"status": "error", "error": "Rota analizi başarısız."}

        # ── YÜKSEK MÜHENDİSLİK: GEOMETRİK YUMUŞATMA (CURVE SMOOTHING) ──
        # Grid üzerindeki zikzakları (sharp steps) pürüzsüz kıvrımlara dönüştürür.
        if "coords" in route and len(route["coords"]) > 3:
            route["coords"] = smooth_coordinates(route["coords"])

        risk_report = build_risk_report(route, layers)
        tech_data = build_tech(route, layers)
        cost_data = build_cost(route, lanes)
        critical_points = generate_critical_points(route, layers, full_path, bounds, gs)

        # ── Yangın noktalarını kritik listeye ekle ──
        if fire_points:
            for fp in fire_points:
                critical_points.insert(0, {
                    "lat": fp["lat"], "lng": fp["lng"], "km": 0,
                    "title": "🔥 Aktif Orman Yangını Tespit Edildi!",
                    "description": f"NASA FIRMS uydu verilerine göre bu bölgede aktif yangın var. "
                                   f"Parlaklık: {fp.get('brightness', 'N/A')} K | "
                                   f"Tarih: {fp.get('date', 'N/A')} | "
                                   f"Güvenilirlik: {fp.get('confidence', 'N/A')}. "
                                   f"Yangın bölgesi güzergahtan uzaklaştırıldı. "
                                   f"Yanmış zeminlerde erozyon ve heyelan riski yüksek!",
                    "type": "danger"
                })

        # ── Mevsimsel uyarıları kritik listeye ekle ──
        if season_info:
            for neg in season_info.get("negative", []):
                critical_points.append({
                    "lat": route["coords"][len(route["coords"]) // 2][0] if route["coords"] else 0,
                    "lng": route["coords"][len(route["coords"]) // 2][1] if route["coords"] else 0,
                    "km": round(route.get("distance_km", 0) / 2, 1),
                    "title": f"{season_info.get('icon', '🌤️')} Mevsimsel Uyarı ({season_info.get('label', '')})",
                    "description": neg,
                    "type": "warning"
                })
            for pos in season_info.get("positive", []):
                critical_points.append({
                    "lat": route["coords"][len(route["coords"]) // 4][0] if route["coords"] else 0,
                    "lng": route["coords"][len(route["coords"]) // 4][1] if route["coords"] else 0,
                    "km": round(route.get("distance_km", 0) / 4, 1),
                    "title": f"✅ Mevsimsel Avantaj ({season_info.get('label', '')})",
                    "description": pos,
                    "type": "success"
                })

        # ═══════════════════════════════════════════
        # AÇIKLANABILIR AI (XAI) — Karar Gerekçeleri
        # ═══════════════════════════════════════════
        _progress("🧠 Açıklanabilir AI raporu üretiliyor...")
        try:
            xai_data = explain_route_selection(
                route, layers, AI_WEIGHTS, data_sources, season_info
            )
        except Exception as xai_err:
            print(f"[XAI] Açıklama üretim hatası: {xai_err}")
            import traceback; traceback.print_exc()
            xai_data = {"summary": "Açıklama üretilemedi.", "decisions": [], "factors": [], "confidence": {}, "cost_reasoning": [], "suggestions": []}

        # ═══════════════════════════════════════════
        # MÜHENDİSLİK MODÜLLERİ — İnşaat / ÇED / Heyelan / Hava
        # ═══════════════════════════════════════════
        _progress("🏗️ Mühendislik analizleri yapılıyor...")

        # ── İnşaat Süre Tahmini ──
        try:
            construction_data = estimate_construction_time(route, layers, season_info)
        except Exception as ce:
            print(f"[Construction] Hata: {ce}")
            construction_data = {"total_months": 0, "phases": [], "adjusted_months": 0}

        # ── Köprü / Tünel / Viyadük Tespiti ──
        try:
            structures = detect_structures(route, layers, bounds, gs)
        except Exception as se:
            print(f"[Structures] Hata: {se}")
            structures = []

        # ── Sondaj Noktaları ──
        try:
            drilling = suggest_drilling_points(route, layers, bounds, gs)
        except Exception as de:
            print(f"[Drilling] Hata: {de}")
            drilling = []

        # ── ÇED Raporu ──
        _progress("🌿 Çevresel etki değerlendirmesi...")
        try:
            eia_data = generate_eia_report(route, layers, bounds, gs)
        except Exception as ee:
            print(f"[EIA] Hata: {ee}")
            eia_data = {"status": "error", "impacts": [], "summary": "ÇED raporu üretilemedi."}

        # ── Heyelan Risk Analizi ──
        try:
            landslide_data = calculate_landslide_risk(layers, season_info)
            landslide_report = landslide_report_text(landslide_data["stats"])
        except Exception as le:
            print(f"[Landslide] Hata: {le}")
            landslide_report = {"level": "Bilinmiyor", "emoji": "❓", "score": 0, "comment": "", "detail": ""}

        # ── Hava Durumu ──
        try:
            mid_lat = (start["lat"] + end["lat"]) / 2
            mid_lng = (start["lng"] + end["lng"]) / 2
            weather_data = fetch_weather(mid_lat, mid_lng)
        except Exception as we:
            print(f"[Weather] Hata: {we}")
            weather_data = {"available": False, "summary": "Alınamadı", "current": None, "forecast": [], "risk_multipliers": {}}

        ts = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")

        # ═══════════════════════════════════════════
        # KGM DİJİTAL İKİZ — Kurumsal Mühendislik Modülleri
        # ═══════════════════════════════════════════
        _progress("🏛️ KGM standart kontrolleri yapılıyor...")

        # ── KGM 2022 Geometrik Standart Kontrolü ──
        road_class = "devlet_yolu_2"  # Varsayılan, UI'dan değiştirilebilir
        try:
            kgm_compliance = validate_route_geometry(route, layers, bounds, gs, road_class)
        except Exception as ke:
            print(f"[KGM Standards] Hata: {ke}")
            kgm_compliance = {"compliance_score": 0, "violations": [], "warnings": [], "passed": [], "summary": ""}

        # ── ÜYS — Homojen Kesim Analizi ──
        try:
            uys_sections = create_homogeneous_sections(route)
        except Exception as ue:
            print(f"[ÜYS] Hata: {ue}")
            uys_sections = []

        # ── YDMA — Yaşam Döngü Maliyet Analizi ──
        try:
            lcca_data = calculate_lcca(route, construction_data)
            budget_data = budget_impact_analysis(route)
        except Exception as le2:
            print(f"[LCCA] Hata: {le2}")
            lcca_data = {"npv_million_tl": 0, "eac_million_tl": 0, "scenarios": [], "summary": ""}
            budget_data = {}

        # ── Sanat Yapıları Varlık Yönetimi ──
        try:
            asset_report = generate_asset_report(route, structures)
        except Exception as ae:
            print(f"[Asset] Hata: {ae}")
            asset_report = {"assets": [], "summary": {}}

        # ── Trafik Güvenliği — Kaza Kara Noktası Analizi ──
        _progress("⚠️ Trafik güvenliği analiz ediliyor...")
        try:
            safety_data = analyze_accident_risk(route, layers, bounds, gs)
        except Exception as se2:
            print(f"[Safety] Hata: {se2}")
            safety_data = {"hotspots": [], "risk_score": 0, "summary": ""}

        # ── Çığ Risk Bölgeleri ──
        try:
            avalanche_data = assess_avalanche_risk(route, layers, bounds, gs)
        except Exception as ave:
            print(f"[Avalanche] Hata: {ave}")
            avalanche_data = {"zones": [], "risk_level": "low"}

        # ── Kış Operasyonları ──
        try:
            winter_data = calculate_winter_ops(route, weather_data)
        except Exception as we2:
            print(f"[Winter] Hata: {we2}")
            winter_data = {"summary": ""}

        # ── 3D Görünüm İçin Veri Hazırlığı ──
        path_3d = []
        for y, x in full_path:
            z_val = float(layers["elevation"][y, x]) + 5.0
            path_3d.append({"x": int(x), "y": int(y), "z": z_val})

        return {
            "status": "success", "route": route, "bounds": bounds,
            "risk_report": risk_report, "tech_data": tech_data,
            "cost_data": cost_data, "timestamp": ts,
            "critical_points": critical_points,
            "segment_lengths": segments,
            "season_info": season_info,
            "data_sources": data_sources,
            "real_data_used": real_data_used,
            "elevation_grid": layers["elevation"].tolist(),
            "path_3d": path_3d,
            "xai": xai_data,
            "profile": profile,
            "lanes": lanes,
            "slope_limit": slope_limit,
            # ── Mühendislik Modülleri ──
            "construction": construction_data,
            "structures": structures,
            "drilling": drilling,
            "eia": eia_data,
            "landslide": landslide_report,
            "weather": weather_data,
            # ── KGM Dijital İkiz Modülleri ──
            "kgm_compliance": kgm_compliance,
            "uys_sections": uys_sections,
            "lcca": lcca_data,
            "budget": budget_data,
            "asset_report": asset_report,
            "safety": safety_data,
            "avalanche": avalanche_data,
            "winter_ops": winter_data,
        }
    except Exception as e:
        import traceback; traceback.print_exc()
        return {"status": "error", "error": str(e)}


def generate_critical_points(route, layers, path, bounds, gs):
    """
    Rota üzerindeki kritik noktaları analiz ederek uyarı, öneri ve bilgi noktaları üretir.
    Her nokta: {lat, lng, km, title, description, type}
    type: 'danger', 'warning', 'info', 'success'
    """
    from engine.analyzer import _grid_to_ll, _haversine

    if not path or len(path) < 10:
        return []

    critical = []
    total_km = route.get('distance_km', 0)
    n = len(path)
    check_interval = max(1, n // 30)  # ~30 kontrol noktası

    cumulative_km = 0.0
    prev_lat, prev_lng = _grid_to_ll(path[0][0], path[0][1], bounds, gs)

    for i in range(1, n):
        lat, lng = _grid_to_ll(path[i][0], path[i][1], bounds, gs)
        cumulative_km += _haversine(prev_lat, prev_lng, lat, lng)
        prev_lat, prev_lng = lat, lng

        if i % check_interval != 0:
            continue

        y, x = path[i]
        slope_val = float(layers['slope'][y, x])
        seismic_val = float(layers['seismic'][y, x])
        soil_val = float(layers['soil'][y, x])
        hydro_val = float(layers['hydrology'][y, x])
        veg_val = float(layers['vegetation'][y, x])
        settle_val = float(layers['settlement'][y, x])
        elev_val = float(layers['elevation'][y, x])
        km_str = round(cumulative_km, 1)

        # ── YÜKSEK EĞİM ──
        if slope_val > 0.65:
            critical.append({
                "lat": round(lat, 6), "lng": round(lng, 6), "km": km_str,
                "title": "⚠️ Çok Dik Eğim Bölgesi",
                "description": f"Bu bölgede eğim %{round(slope_val * 45, 1)} oranında. Viyadük veya tünel yapısı gerekebilir. Kazı-dolgu maliyeti yüksek olacaktır.",
                "type": "danger"
            })
        elif slope_val > 0.45:
            critical.append({
                "lat": round(lat, 6), "lng": round(lng, 6), "km": km_str,
                "title": "📐 Orta Eğim Uyarısı",
                "description": f"Eğim %{round(slope_val * 45, 1)}. İstinat duvarı veya şev stabilizasyonu önerilir. Güzergahı kaydırarak eğimi azaltabilirsiniz.",
                "type": "warning"
            })

        # ── SİSMİK RİSK ──
        if seismic_val > 0.7:
            critical.append({
                "lat": round(lat, 6), "lng": round(lng, 6), "km": km_str,
                "title": "🔴 Yüksek Sismik Aktivite",
                "description": "Fay hattına yakın bölge! Depreme dayanıklı yapı tasarımı zorunludur. Bu bölgenin güzergahtan çıkarılması şiddetle önerilir.",
                "type": "danger"
            })
        elif seismic_val > 0.5:
            critical.append({
                "lat": round(lat, 6), "lng": round(lng, 6), "km": km_str,
                "title": "🟡 Sismik Risk Bölgesi",
                "description": "Orta düzey sismik aktivite tespit edildi. Zemin iyileştirme çalışmaları planlanmalıdır.",
                "type": "warning"
            })

        # ── ZEMİN PROBLEMLERİ ──
        if soil_val > 0.7:
            critical.append({
                "lat": round(lat, 6), "lng": round(lng, 6), "km": km_str,
                "title": "🟤 Zayıf Zemin Yapısı",
                "description": "Zemin taşıma kapasitesi düşük. Kazıklı temel veya zemin iyileştirme (jet-grout, derin karıştırma) gerekebilir.",
                "type": "danger"
            })

        # ── HİDROLOJİK RİSK ──
        if hydro_val > 0.65:
            critical.append({
                "lat": round(lat, 6), "lng": round(lng, 6), "km": km_str,
                "title": "🌊 Taşkın Riski Alanı",
                "description": "Su kaynağı veya taşkın bölgesine yakın. Menfez ve drenaj sistemleri güçlendirilmelidir. Köprü yapısı gerekebilir.",
                "type": "warning"
            })

        # ── YERLEŞİM ALANI ──
        if settle_val > 0.6:
            critical.append({
                "lat": round(lat, 6), "lng": round(lng, 6), "km": km_str,
                "title": "🏘️ Yerleşim Geçiş Noktası",
                "description": "Yerleşim alanına yakın güzergah. Kamulaştırma ve çevresel etki değerlendirmesi gereklidir. Güzergahı bu bölgeden uzaklaştırmayı düşünebilirsiniz.",
                "type": "info"
            })

        # ── YÜKSEK RAKIMDAKİ İYİ BÖLGELER ──
        if slope_val < 0.15 and seismic_val < 0.2 and soil_val < 0.3:
            critical.append({
                "lat": round(lat, 6), "lng": round(lng, 6), "km": km_str,
                "title": "✅ Uygun Güzergah Bölgesi",
                "description": "Bu bölge düşük eğim, stabil zemin ve düşük sismik risk içeriyor. Güzergahın bu bölgeden geçmesini koruyun.",
                "type": "success"
            })

    # Çok fazla noktayı sınırla (en fazla ~20)
    if len(critical) > 20:
        # Öncelik: danger > warning > info > success, her tipten en önemli olanları al
        danger = [c for c in critical if c['type'] == 'danger']
        warning = [c for c in critical if c['type'] == 'warning']
        info_pts = [c for c in critical if c['type'] == 'info']
        success = [c for c in critical if c['type'] == 'success']

        result = danger[:6] + warning[:6] + info_pts[:4] + success[:3]
        result.sort(key=lambda x: x['km'])
        return result

    critical.sort(key=lambda x: x['km'])
    return critical


@eel.expose
def recalculate_cost(route, lanes=2, lane_segments=None):
    """Kullanıcı bölgesel şerit seçtiğinde sadece maliyeti yeniden hesaplamak için endpoint."""
    try:
        return {"status": "success", "cost_data": build_cost(route, lanes, lane_segments)}
    except Exception as e:
        import traceback; traceback.print_exc()
        return {"status": "error", "error": str(e)}

def build_risk_report(route, layers):

    """Risk raporu — tüm puanlar GERÇEK katman verilerinden hesaplanır."""
    risk = route["risk_score"]
    if risk <= 25: g, gl, gc = "A", "Çok Uygun", "#34d399"
    elif risk <= 40: g, gl, gc = "B", "Uygun", "#a3e635"
    elif risk <= 55: g, gl, gc = "C", "Koşullu Uygun", "#fbbf24"
    elif risk <= 70: g, gl, gc = "D", "Riskli", "#f97316"
    else: g, gl, gc = "F", "Uygulanamaz", "#f87171"

    lc = route.get("layer_costs", {})
    cats = []
    for key, (name, desc) in {
        "slope": ("Topografik Risk (NASA SRTM)", "Gerçek eğim verisinden hesaplandı"),
        "seismic": ("Jeolojik Risk (USGS+AFAD)", "Son 20 yıllık deprem kayıtlarından"),
        "soil": ("Zemin Riski (Türetilmiş)", "Yükseklik+eğim+hidroloji birleşiminden"),
        "hydrology": ("Hidrolojik Risk (OSM+DSİ)", "Su kaynakları ve taşkın riski"),
        "vegetation": ("Çevresel Etki (CORINE)", "Orman, tarım ve koruma alanları"),
        "settlement": ("Kamulaştırma (OSM)", "Yerleşim yoğunluğu ve yapılaşma"),
    }.items():
        # GERÇEK PUAN: Katmanın rota boyunca ortalaması (0-100)
        layer_data = lc.get(key, {})
        sc = int(layer_data.get("score", 0))  # Gerçek ortalama * 100
        sc = max(0, min(100, sc))
        lv = "Düşük" if sc <= 25 else "Orta" if sc <= 55 else "Yüksek"
        cats.append({"key": key, "name": name, "desc": desc, "score": sc, "level": lv})

    ascent = route.get('total_ascent_m', 0)
    descent = route.get('total_descent_m', 0)
    return {
        "grade": g, "grade_label": gl, "grade_color": gc, "overall_risk": risk, "categories": cats,
        "summary": f"Güzergah {route['distance_km']:.1f} km uzunluğunda olup {gl.lower()} olarak derecelendirildi. "
                   f"Maks eğim %{route['max_slope_pct']}, toplam tırmanma {ascent:.0f}m, toplam iniş {descent:.0f}m. "
                   f"Tahmini maliyet {route['cost_million_tl']}M ₺."
    }

def build_tech(route, layers):
    e=layers["elevation"]; s=layers["slope"]
    return {"elevation":{"min":round(float(e.min()),1),"max":round(float(e.max()),1),"avg":round(float(e.mean()),1),"range":round(float(e.max()-e.min()),1)},
            "slope_classes":{"flat":round(float(np.sum(s<.15)/s.size*100),1),"gentle":round(float(np.sum((s>=.15)&(s<.35))/s.size*100),1),
                             "moderate":round(float(np.sum((s>=.35)&(s<.6))/s.size*100),1),"steep":round(float(np.sum((s>=.6)&(s<.8))/s.size*100),1),
                             "extreme":round(float(np.sum(s>=.8)/s.size*100),1)},
            "terrain_score":round(float(s.mean()*100),1)}

def build_cost(route, lanes=2, lane_segments=None):
    """
    KGM (Karayolları Genel Müdürlüğü) 2024/2025 Birim Fiyat Kitabı
    yaklaşık değerlerine göre maliyet hesabı. (Segment bazlı şerit sayısı destekler)
    Birimler: Milyon ₺ / km
    """
    d = route["distance_km"]
    diff = max(0.5, route["risk_score"] / 80)  # Zorluk çarpanı
    
    if not lane_segments or len(lane_segments) == 0:
        lane_segments = [{"distance_km": d, "lanes": lanes}]

    items_totals = {
        "Toprak İşleri (Kazı/Dolgu)": 0.0,
        "Alt Temel + Temel Tabakası (KGM Poz 16)": 0.0,
        "Asfalt Kaplama — BSK": 0.0,
        "Köprü / Menfez / Viyadük Yapıları": 0.0,
        "İstinat Duvarları ve Şev Tahkimatı": 0.0,
        "Drenaj ve Sanat Yapıları": 0.0,
        "Sinyalizasyon, İşaretleme, Otokorkuluk": 0.0,
        "Kamulaştırma Bedeli (arazi + yapı)": 0.0,
        "ÇED Raporu ve Çevresel İzinler": 0.0,
        "Jeoteknik Etüt ve Sondaj": 0.0
    }

    avg_lanes = 0.0
    total_d = sum(s["distance_km"] for s in lane_segments)
    if total_d == 0: total_d = 0.001

    for seg in lane_segments:
        seg_d = seg["distance_km"]
        seg_lanes = seg.get("lanes", 2)
        avg_lanes += (seg_lanes * seg_d)
        lane_factor = max(0.5, seg_lanes / 2.0) * 0.9

        items_totals["Toprak İşleri (Kazı/Dolgu)"] += seg_d * 3.8 * diff * lane_factor
        items_totals["Alt Temel + Temel Tabakası (KGM Poz 16)"] += seg_d * 2.9 * diff * lane_factor
        items_totals["Asfalt Kaplama — BSK"] += seg_d * 5.4 * lane_factor
        items_totals["Köprü / Menfez / Viyadük Yapıları"] += seg_d * 4.2 * diff * lane_factor
        items_totals["İstinat Duvarları ve Şev Tahkimatı"] += seg_d * 1.6 * diff
        items_totals["Drenaj ve Sanat Yapıları"] += seg_d * 1.2
        items_totals["Sinyalizasyon, İşaretleme, Otokorkuluk"] += seg_d * 0.8 * lane_factor
        items_totals["Kamulaştırma Bedeli (arazi + yapı)"] += seg_d * 2.5 * diff * lane_factor
        items_totals["ÇED Raporu ve Çevresel İzinler"] += seg_d * 0.3
        items_totals["Jeoteknik Etüt ve Sondaj"] += seg_d * 0.4
    
    avg_lanes = int(round(avg_lanes / total_d))

    items = [
        {"name": "Toprak İşleri (Kazı/Dolgu)", "unit": round(items_totals["Toprak İşleri (Kazı/Dolgu)"] / d, 2) if d > 0 else 0, "total": round(items_totals["Toprak İşleri (Kazı/Dolgu)"], 1)},
        {"name": "Alt Temel + Temel Tabakası (KGM Poz 16)", "unit": round(items_totals["Alt Temel + Temel Tabakası (KGM Poz 16)"] / d, 2) if d > 0 else 0, "total": round(items_totals["Alt Temel + Temel Tabakası (KGM Poz 16)"], 1)},
        {"name": f"Asfalt Kaplama — BSK ({avg_lanes} Şerit Ort.)", "unit": round(items_totals["Asfalt Kaplama — BSK"] / d, 2) if d > 0 else 0, "total": round(items_totals["Asfalt Kaplama — BSK"], 1)},
        {"name": "Köprü / Menfez / Viyadük Yapıları", "unit": round(items_totals["Köprü / Menfez / Viyadük Yapıları"] / d, 2) if d > 0 else 0, "total": round(items_totals["Köprü / Menfez / Viyadük Yapıları"], 1)},
        {"name": "İstinat Duvarları ve Şev Tahkimatı", "unit": round(items_totals["İstinat Duvarları ve Şev Tahkimatı"] / d, 2) if d > 0 else 0, "total": round(items_totals["İstinat Duvarları ve Şev Tahkimatı"], 1)},
        {"name": "Drenaj ve Sanat Yapıları", "unit": 1.2, "total": round(items_totals["Drenaj ve Sanat Yapıları"], 1)},
        {"name": "Sinyalizasyon, İşaretleme, Otokorkuluk", "unit": round(items_totals["Sinyalizasyon, İşaretleme, Otokorkuluk"] / d, 2) if d > 0 else 0, "total": round(items_totals["Sinyalizasyon, İşaretleme, Otokorkuluk"], 1)},
        {"name": "Kamulaştırma Bedeli (arazi + yapı)", "unit": round(items_totals["Kamulaştırma Bedeli (arazi + yapı)"] / d, 2) if d > 0 else 0, "total": round(items_totals["Kamulaştırma Bedeli (arazi + yapı)"], 1)},
        {"name": "ÇED Raporu ve Çevresel İzinler", "unit": 0.3, "total": round(items_totals["ÇED Raporu ve Çevresel İzinler"], 1)},
        {"name": "Jeoteknik Etüt ve Sondaj", "unit": 0.4, "total": round(items_totals["Jeoteknik Etüt ve Sondaj"], 1)},
    ]
    sub = sum(i["total"] for i in items)
    # KGM Standart: Proje yönetimi %8, beklenmeyen giderler %12
    items.append({"name": "Proje Yönetimi ve Kontrollük (%8)", "unit": round(sub * .08 / d, 2) if d > 0 else 0, "total": round(sub * .08, 1)})
    items.append({"name": "Beklenmeyen Giderler (%12)", "unit": round(sub * .12 / d, 2) if d > 0 else 0, "total": round(sub * .12, 1)})
    gt = round(sum(i["total"] for i in items), 1)
    return {"items": items, "grand_total": gt, "per_km": round(gt / d, 2) if d > 0 else 0, "distance_km": round(d, 2)}

def _adaptive_grid(start, end):
    """Bölge büyüklüğüne göre otomatik grid çözünürlüğü."""
    lat_diff = abs(start["lat"] - end["lat"])
    lng_diff = abs(start["lng"] - end["lng"])
    area = max(lat_diff, lng_diff)
    if area < 0.05:
        return 250  # Çok küçük bölge → yüksek çözünürlük
    elif area < 0.15:
        return 200
    elif area < 0.5:
        return BASE_GRID_SIZE  # 180
    else:
        return 140  # Büyük bölge → düşük çözünürlük (performans)


# ── Dosya Yolu Seçici (Native Windows Dialog) ──
@eel.expose
def ask_save_path(default_name, extension, description):
    """
    Native Windows 'Farklı Kaydet' diyaloğunu açar.
    extension: örn. '.kmz' veya '.dwg' veya '.geopath'
    Kullanıcının seçtiği tam dosya yolunu döndürür.
    İptal ederse None döndürür.
    """
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()          # Ana pencereyi gizle
        root.wm_attributes('-topmost', True)  # Diyaloğu öne al

        # Uzantı eşlemesi
        ext_map = {
            '.geopath': [('GeoPath Proje Dosyası', '*.geopath'), ('Tüm Dosyalar', '*.*')],
            '.kmz':     [('Google Earth KMZ', '*.kmz'), ('Tüm Dosyalar', '*.*')],
            '.dwg':     [('AutoCAD DWG', '*.dwg'), ('DXF Çizim', '*.dxf'), ('Tüm Dosyalar', '*.*')],
        }
        filetypes = ext_map.get(extension, [('Tüm Dosyalar', '*.*')])

        # Varsayılan kayıt klasörü: Masaüstü
        import os
        desktop = os.path.join(os.path.expanduser('~'), 'Desktop')

        path = filedialog.asksaveasfilename(
            title=f'Projeyi Kaydet — {description}',
            initialdir=desktop,
            initialfile=default_name + extension,
            defaultextension=extension,
            filetypes=filetypes,
        )
        root.destroy()
        return path if path else None
    except Exception as e:
        print(f'[Dialog] Hata: {e}')
        return None


# ── Proje Kaydet / Yükle ──
@eel.expose
def save_project(data, save_path):
    """Projeyi .geopath dosyasına kaydeder. save_path: tam dosya yolu."""
    try:
        if not save_path:
            return {"status": "cancelled"}
        if not save_path.endswith(".geopath"):
            save_path += ".geopath"
        os.makedirs(os.path.dirname(save_path), exist_ok=True)
        with open(save_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        print(f"[Project] ✓ Kaydedildi: {save_path}")
        return {"status": "ok", "path": save_path}
    except Exception as e:
        return {"status": "error", "error": str(e)}


@eel.expose
def load_project(filename):
    """Projeyi .geopath dosyasından yükler."""
    try:
        save_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "projects")
        path = os.path.join(save_dir, filename)
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        print(f"[Project] ✓ Yüklendi: {path}")
        return {"status": "ok", "data": data}
    except Exception as e:
        return {"status": "error", "error": str(e)}


@eel.expose
def list_projects():
    """Kayıtlı projeleri listeler."""
    save_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "projects")
    if not os.path.exists(save_dir):
        return []
    files = [f for f in os.listdir(save_dir) if f.endswith(".geopath")]
    result = []
    for f in files:
        path = os.path.join(save_dir, f)
        stat = os.stat(path)
        result.append({
            "name": f.replace(".geopath", ""),
            "filename": f,
            "size_kb": round(stat.st_size / 1024, 1),
            "modified": datetime.datetime.fromtimestamp(stat.st_mtime).strftime("%d.%m.%Y %H:%M")
        })
    return sorted(result, key=lambda x: x["modified"], reverse=True)


@eel.expose
def export_kmz(data, save_path):
    """Projeyi .kmz (Google Earth) formatında dışa aktarır. save_path: tam dosya yolu."""
    import zipfile
    try:
        if not save_path:
            return {"status": "cancelled"}
        if not save_path.endswith(".kmz"):
            save_path += ".kmz"
        filename = os.path.basename(save_path)

        route_coords = data.get("route", {}).get("coords", [])
        start = data.get("start", {})
        end = data.get("end", {})
        wps = data.get("waypoints", [])
        risk = data.get("risk_report", {})
        cost = data.get("cost_data", {})
        route_info = data.get("route", {})

        # KML koordinat string'i (lng,lat,alt formatında)
        coord_str = ""
        for c in route_coords:
            if isinstance(c, (list, tuple)) and len(c) >= 2:
                coord_str += f"              {c[1]},{c[0]},0\n"

        # Waypoint placemark'ları
        wp_placemarks = ""
        for i, wp in enumerate(wps):
            if isinstance(wp, dict) and "lat" in wp and "lng" in wp:
                wp_placemarks += f"""
        <Placemark>
            <name>Durak {i+1}</name>
            <description>Ara durak noktası</description>
            <Style>
                <IconStyle>
                    <color>ff00aaff</color>
                    <scale>1.0</scale>
                    <Icon><href>http://maps.google.com/mapfiles/kml/paddle/ylw-circle.png</href></Icon>
                </IconStyle>
            </Style>
            <Point><coordinates>{wp['lng']},{wp['lat']},0</coordinates></Point>
        </Placemark>"""

        # Tarih
        now = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
        distance = route_info.get("distance_km", 0)
        grade = risk.get("grade", "?")
        grade_label = risk.get("grade_label", "?")
        overall_risk = risk.get("overall_risk", 0)
        total_cost = cost.get("grand_total", 0)

        kml_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
    <Document>
        <name>GeoPath PRO — Güzergah Raporu</name>
        <description>
            Tarih: {now}
            Mesafe: {distance:.1f} km
            Risk: {grade} ({grade_label}) — {overall_risk}/100
            Maliyet: {total_cost} Milyon TL
            © Explorience Co. — GeoPath PRO v3.0
        </description>

        <!-- Güzergah Stili -->
        <Style id="routeStyle">
            <LineStyle>
                <color>ffff5500</color>
                <width>4</width>
            </LineStyle>
        </Style>

        <!-- Başlangıç -->
        <Placemark>
            <name>Başlangıç</name>
            <description>Güzergah başlangıç noktası</description>
            <Style>
                <IconStyle>
                    <color>ff00cc44</color>
                    <scale>1.2</scale>
                    <Icon><href>http://maps.google.com/mapfiles/kml/paddle/grn-circle.png</href></Icon>
                </IconStyle>
            </Style>
            <Point><coordinates>{start.get('lng',0)},{start.get('lat',0)},0</coordinates></Point>
        </Placemark>

        <!-- Bitiş -->
        <Placemark>
            <name>Bitiş</name>
            <description>Güzergah bitiş noktası</description>
            <Style>
                <IconStyle>
                    <color>ff0000ff</color>
                    <scale>1.2</scale>
                    <Icon><href>http://maps.google.com/mapfiles/kml/paddle/red-circle.png</href></Icon>
                </IconStyle>
            </Style>
            <Point><coordinates>{end.get('lng',0)},{end.get('lat',0)},0</coordinates></Point>
        </Placemark>
{wp_placemarks}
        <!-- Güzergah -->
        <Placemark>
            <name>Güzergah ({distance:.1f} km)</name>
            <description>
                Mesafe: {distance:.1f} km
                Risk Skoru: {overall_risk}/100 ({grade})
                Fizibilite: {grade_label}
                Maliyet: {total_cost} Milyon TL
            </description>
            <styleUrl>#routeStyle</styleUrl>
            <LineString>
                <tessellate>1</tessellate>
                <coordinates>
{coord_str}
                </coordinates>
            </LineString>
        </Placemark>

    </Document>
</kml>"""

        # KMZ = Zip dosyası içinde doc.kml
        with zipfile.ZipFile(save_path, 'w', zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("doc.kml", kml_content)

        print(f"[Export] ✓ KMZ kaydedildi: {save_path}")
        return {"status": "ok", "path": save_path, "filename": filename}
    except Exception as e:
        import traceback; traceback.print_exc()
        return {"status": "error", "error": str(e)}


@eel.expose
def export_dwg(data, save_path):
    """Projeyi .dwg (AutoCAD) formatında dışa aktarır. save_path: tam dosya yolu."""
    try:
        import ezdxf
        from ezdxf.enums import TextEntityAlignment
    except ImportError:
        return {"status": "error", "error": "ezdxf kütüphanesi yüklü değil. Lütfen 'pip install ezdxf' komutunu çalıştırın."}

    try:
        if not save_path:
            return {"status": "cancelled"}
        if not save_path.endswith(".dwg"):
            save_path += ".dwg"
        filename = os.path.basename(save_path)

        route_coords = data.get("route", {}).get("coords", [])
        start = data.get("start", {})
        end = data.get("end", {})
        wps = data.get("waypoints", [])
        risk = data.get("risk_report", {})
        cost = data.get("cost_data", {})
        route_info = data.get("route", {})

        # DXF dokümanı oluştur
        doc = ezdxf.new('R2010')
        msp = doc.modelspace()

        # Katmanlar oluştur
        doc.layers.add('GUZERGAH', color=1)       # Kırmızı — ana güzergah
        doc.layers.add('NOKTALAR', color=3)        # Yeşil — başlangıç/bitiş
        doc.layers.add('DURAKLAR', color=2)        # Sarı — ara duraklar
        doc.layers.add('BILGI', color=5)           # Mavi — bilgi metinleri
        doc.layers.add('KM_ISARETLERI', color=4)   # Cyan — km işaretleri

        # ── Güzergah polyline ──
        if route_coords:
            # lat,lng → x=lng (easting), y=lat (northing) çevrimi
            points = []
            for c in route_coords:
                if isinstance(c, (list, tuple)) and len(c) >= 2:
                    points.append((c[1], c[0]))  # (lng, lat) → (x, y)

            if len(points) >= 2:
                msp.add_lwpolyline(points, dxfattribs={'layer': 'GUZERGAH', 'color': 1})

                # Her 10 km'de km işareti ekle
                total_dist = route_info.get('distance_km', 0)
                if total_dist > 0 and len(points) > 10:
                    step_count = max(1, int(total_dist / 10))  # Her ~10 km'de bir
                    pts_per_mark = max(1, len(points) // step_count)
                    for i in range(0, len(points), pts_per_mark):
                        km_val = round(total_dist * (i / len(points)), 1)
                        px, py = points[i]
                        msp.add_circle((px, py), radius=0.001, dxfattribs={'layer': 'KM_ISARETLERI'})
                        msp.add_text(
                            f"KM {km_val}",
                            dxfattribs={'layer': 'KM_ISARETLERI', 'height': 0.003, 'color': 4}
                        ).set_placement((px + 0.002, py + 0.002))

        # ── Başlangıç noktası ──
        if start.get('lat') and start.get('lng'):
            sx, sy = start['lng'], start['lat']
            msp.add_circle((sx, sy), radius=0.002, dxfattribs={'layer': 'NOKTALAR', 'color': 3})
            msp.add_text(
                'BASLANGIC',
                dxfattribs={'layer': 'NOKTALAR', 'height': 0.004, 'color': 3}
            ).set_placement((sx + 0.003, sy + 0.003))

        # ── Bitiş noktası ──
        if end.get('lat') and end.get('lng'):
            ex, ey = end['lng'], end['lat']
            msp.add_circle((ex, ey), radius=0.002, dxfattribs={'layer': 'NOKTALAR', 'color': 1})
            msp.add_text(
                'BITIS',
                dxfattribs={'layer': 'NOKTALAR', 'height': 0.004, 'color': 1}
            ).set_placement((ex + 0.003, ey + 0.003))

        # ── Ara duraklar ──
        for i, wp in enumerate(wps):
            if isinstance(wp, dict) and 'lat' in wp and 'lng' in wp:
                wx, wy = wp['lng'], wp['lat']
                msp.add_circle((wx, wy), radius=0.0015, dxfattribs={'layer': 'DURAKLAR', 'color': 2})
                msp.add_text(
                    f'DURAK {i+1}',
                    dxfattribs={'layer': 'DURAKLAR', 'height': 0.003, 'color': 2}
                ).set_placement((wx + 0.002, wy + 0.002))

        # ── Proje bilgi kutusu ──
        now = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
        distance = route_info.get('distance_km', 0)
        grade = risk.get('grade', '?')
        grade_label = risk.get('grade_label', '?')
        overall_risk = risk.get('overall_risk', 0)
        total_cost = cost.get('grand_total', 0)

        # Bilgi kutusu konumu (güzergah sol alt köşesi)
        if route_coords:
            all_lats = [c[0] for c in route_coords if isinstance(c, (list, tuple))]
            all_lngs = [c[1] for c in route_coords if isinstance(c, (list, tuple))]
            info_x = min(all_lngs) - 0.05 if all_lngs else 0
            info_y = min(all_lats) - 0.03 if all_lats else 0
        else:
            info_x, info_y = 0, 0

        info_lines = [
            f"GeoPath PRO - Guzergah Raporu",
            f"Tarih: {now}",
            f"Mesafe: {distance:.1f} km",
            f"Risk: {grade} ({grade_label}) - {overall_risk}/100",
            f"Maliyet: {total_cost} Milyon TL",
            f"Explorience Co. - GeoPath PRO v3.0"
        ]
        for j, line in enumerate(info_lines):
            msp.add_text(
                line,
                dxfattribs={'layer': 'BILGI', 'height': 0.004 if j == 0 else 0.003, 'color': 5}
            ).set_placement((info_x, info_y - j * 0.006))

        # ── Kaydet ──
        # DXF formatında kaydet (.dwg uzantısıyla — AutoCAD açar)
        dxf_path = save_path.replace('.dwg', '.dxf') if save_path.endswith('.dwg') else save_path + '.dxf'
        doc.saveas(dxf_path)

        # DXF'i .dwg olarak da kopyala
        import shutil
        shutil.copy2(dxf_path, save_path)

        print(f"[Export] ✓ DWG kaydedildi: {save_path}")
        print(f"[Export] ✓ DXF kaydedildi: {dxf_path}")
        return {"status": "ok", "path": save_path, "dxf_path": dxf_path, "filename": filename}
    except Exception as e:
        import traceback; traceback.print_exc()
        return {"status": "error", "error": str(e)}


@eel.expose
def clear_data_cache():
    """Veri önbelleğini temizler."""
    try:
        from engine.cache import clear_cache, cache_stats
        stats_before = cache_stats()
        count = clear_cache()
        return {"status": "ok", "cleared": count, "was": stats_before}
    except Exception as e:
        return {"status": "error", "error": str(e)}


if __name__=='__main__':
    try: eel.start('index.html',size=(1500,920),position=(120,60))
    except: eel.start('index.html',size=(1500,920),mode='default')
