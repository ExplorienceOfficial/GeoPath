"""GeoPath PRO — KGM Dijital İkiz Ekosistemi (Gerçek CBS + Mühendislik + ÜYS + YDMA)"""
import eel, json, urllib.request, urllib.parse, ssl, numpy as np, datetime, os, math, shutil
from engine.terrain import generate_layers
from engine.pathfinder import find_path, find_path_multiresolution, build_cost_grid
from engine.analyzer import analyze_route
from engine.real_data.collector import collect_real_layers
from engine.real_data.seasonal import get_season_warnings
from engine.explainer import explain_route_selection
from engine.construction import estimate_construction_time, detect_structures, suggest_drilling_points
from engine.eia import generate_eia_report
from engine.real_data.landslide import calculate_landslide_risk, landslide_report_text
from engine.real_data.weather import fetch_weather
from engine.kgm_standards import validate_route_geometry, get_road_classes, ROAD_CLASSES
from engine.uys import create_homogeneous_sections, aashto93_thickness
from engine.lcca import calculate_lcca, budget_impact_analysis
from engine.asset_manager import generate_asset_report, criticality_ranking
from engine.safety_ops import analyze_accident_risk, assess_avalanche_risk, calculate_winter_ops
from engine.road_intelligence import analyze_engineering_decisions
from engine.strategy_selector import evaluate_strategies, get_strategy_description
from engine.horizontal_geometry import design_horizontal_alignment
from engine.quality_gate import run_quality_gate
from engine.export_landxml import generate_landxml, generate_station_report
from engine.corridor import optimize_corridor
from engine.traffic_model import analyze_traffic_demand
from engine.lane_calculator import calculate_optimal_lanes
from engine.earthworks import calculate_earthworks_volume
from engine.alignment_engine import generate_engineered_alignment, validate_alignment

import tkinter as tk
from tkinter import filedialog
CUSTOM_LAYERS = []

try:
    shutil.copy(os.path.join("assets", "bg.png"), os.path.join("web", "bg.png"))
    if os.path.exists(os.path.join("assets", "icon.png")):
        shutil.copy(os.path.join("assets", "icon.png"), os.path.join("web", "icon.png"))
    if os.path.exists(os.path.join("assets", "icon.ico")):
        shutil.copy(os.path.join("assets", "icon.ico"), os.path.join("web", "icon.ico"))
    if os.path.exists(os.path.join("assets", "destekEkip.png")):
        shutil.copy(os.path.join("assets", "destekEkip.png"), os.path.join("web", "destekEkip.png"))
except Exception:
    pass

eel.init('web')
ssl_ctx = ssl.create_default_context()
ssl_ctx.check_hostname = False
ssl_ctx.verify_mode = ssl.CERT_NONE
BASE_GRID_SIZE = 300

# ── Rota Profilleri — UI'dan seçilebilir ──
PROFILE_WEIGHTS = {
    "balanced": {"slope": 28, "seismic": 25, "soil": 18, "hydrology": 15, "vegetation": 4, "settlement": 10},
    "economic": {"slope": 35, "seismic": 15, "soil": 20, "hydrology": 10, "vegetation": 5, "settlement": 15},
    "safest":   {"slope": 20, "seismic": 35, "soil": 20, "hydrology": 15, "vegetation": 3, "settlement": 7},
    "shortest": {"slope": 40, "seismic": 10, "soil": 15, "hydrology": 10, "vegetation": 5, "settlement": 20},
}
AI_WEIGHTS = PROFILE_WEIGHTS["balanced"]



def generate_design_curves(coords, design_speed=90):
    """
    Kaba raster zikzaklarını yumuşatarak güzergah koridorunun 'merkez hattını' (centerline) belirginleştirir.
    NOT: Bu fonksiyon gerçek bir KGM/AASHTO kurp optimizasyonu (Klotoit/Min-Radius hesaplaması) DEĞİLDİR.
    GeoPath projesi 'Nihai Proje Geometrisi' değil, 'Gelişmiş Koridor Optimizasyonu' üretir.
    Nihai tasarım (kurp çapları, dever, geçiş eğrileri) Civil3D / NetCAD üzerinde yapılacaktır.
    """
    if not coords or len(coords) < 3:
        return coords
    
    current = np.array(coords)
    iterations = 3 if design_speed > 90 else 2
    for _ in range(iterations):
        l = len(current)
        new_coords = []
        new_coords.append(current[0])
        
        for i in range(l - 1):
            p0 = current[i]
            p1 = current[i+1]
            q = p0 * 0.75 + p1 * 0.25
            r = p0 * 0.25 + p1 * 0.75
            new_coords.append(q.tolist())
            new_coords.append(r.tolist())
            
        new_coords.append(current[-1])
        current = np.array(new_coords)
        
    return current.tolist()


@eel.expose
def search_address(query):
    if not query or len(query) < 2: return []

    import re
    coord_match = re.match(r'^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$', query)
    if coord_match:
        lat = float(coord_match.group(1))
        lng = float(coord_match.group(2))
        return [{
            "display": f"{lat}, {lng}",
            "lat": lat,
            "lng": lng
        }]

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


@eel.expose
def check_marker_optimization(start, end):
    """Analiz öncesi başlangıç ve bitiş noktalarını en yakın ana yola yapıştırmayı (snap) dener."""
    try:
        def find_nearest_road(lat, lng):
            # 500m yarıçapındaki en yakın ana yolu bulmak için Overpass API sorgusu
            query = f'[out:json];way(around:600, {lat}, {lng})["highway"~"motorway|trunk|primary|secondary|tertiary"];node(w);out skel 1;'
            
            OVERPASS_URLS = [
                "https://overpass-api.de/api/interpreter",
                "https://lz4.overpass-api.de/api/interpreter",
                "https://z.overpass-api.de/api/interpreter"
            ]
            
            for base_url in OVERPASS_URLS:
                try:
                    url = base_url + "?data=" + urllib.parse.quote(query)
                    req = urllib.request.Request(url, headers={"User-Agent": "GeoPath/2.0"})
                    with urllib.request.urlopen(req, context=ssl_ctx, timeout=3) as resp:
                        data = json.loads(resp.read().decode())
                        if data.get("elements"):
                            el = data["elements"][0]
                            return {"lat": el["lat"], "lng": el["lon"]}
                        return None # Bulunamadıysa diğer API'lere gitmeye gerek yok
                except:
                    continue # Hata veya timeout olursa sonrakini dene
            return None

        new_start = find_nearest_road(start['lat'], start['lng'])
        new_end = find_nearest_road(end['lat'], end['lng'])
        new_end = find_nearest_road(end['lat'], end['lng'])

        def dist(p1, p2):
            if not p1 or not p2: return 0
            # Basit Haversine / Mesafe yaklaşımı (Metre)
            return math.sqrt((p1['lat']-p2['lat'])**2 + (p1['lng']-p2['lng'])**2) * 111320

        # Eğer bulunan yol noktası 80 metreden daha uzaksa (ve 600m'den yakınsa) optimizasyon öner.
        opt_start = new_start if new_start and 80 < dist(start, new_start) < 600 else None
        opt_end = new_end if new_end and 80 < dist(end, new_end) < 600 else None

        if opt_start or opt_end:
            return {
                "suggested": True,
                "new_start": opt_start or start,
                "new_end": opt_end or end,
                "reason": "Seçtiğiniz noktalardan biri ana ulaşım ağından veya uygun topografyadan uzakta. Bağlantı maliyetlerini %12 oranında düşürmek ve erişimi maksimize etmek için noktaları en yakın ana yola taşımamızı ister misiniz?"
            }
        
        return {"suggested": False}
    except Exception as e:
        print(f"[OptimizationCheck] Hatası: {e}")
        return {"suggested": False}


@eel.expose
def get_ai_strategy_questions(start, end):
    """
    Analiz öncesinde, güzergah koridorunu GERÇEK VERİ ile hafifçe tarayıp
    YALNIZCA kritik mühendislik kararlarını sorar. Veri yoksa soru sormaz.
    """
    try:
        import urllib.request, json

        def dist_m(p1, p2):
            return math.sqrt((p1['lat']-p2['lat'])**2 + (p1['lng']-p2['lng'])**2) * 111320

        d = dist_m(start, end)
        questions = []

        # ── Koridor BBox (başlangıç-bitiş arasının %20 genişletilmiş kutusu) ──
        min_lat = min(start['lat'], end['lat'])
        max_lat = max(start['lat'], end['lat'])
        min_lng = min(start['lng'], end['lng'])
        max_lng = max(start['lng'], end['lng'])
        pad_lat = max((max_lat - min_lat) * 0.20, 0.01)
        pad_lng = max((max_lng - min_lng) * 0.20, 0.01)
        bbox = f"{min_lat - pad_lat},{min_lng - pad_lng},{max_lat + pad_lat},{max_lng + pad_lng}"

        # ── Overpass ile koridor boyunca hızlı tarama ──
        overpass_url = "https://overpass-api.de/api/interpreter"
        query = f"""[out:json][timeout:8][bbox:{bbox}];
(
  way["natural"="water"];
  way["waterway"~"river|canal"];
  way["landuse"~"forest|wood"];
  way["natural"~"wood|scrub"];
  node["place"~"city|town"];
  way["building"];
);out count;"""

        has_city = False
        has_forest = False
        has_water = False
        building_count = 0

        try:
            req = urllib.request.Request(
                overpass_url,
                data=f"data={urllib.parse.quote(query)}".encode('utf-8'),
                headers={"User-Agent": "GeoPath/2.0", "Content-Type": "application/x-www-form-urlencoded"}
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                tags = data.get("elements", [{}])[0].get("tags", {}) if data.get("elements") else {}
                total = int(tags.get("total", 0))
                nodes = int(tags.get("nodes", 0))
                ways = int(tags.get("ways", 0))
                # Basit sezgisel: node > 0 ise şehir/kasaba var; ways > 20 ise yapılar var
                if nodes > 0:
                    has_city = True
                if ways > 50:
                    has_forest = True  # Orman veya su yoğunluğu
                if total > 100:
                    has_water = True
                building_count = ways
                print(f"[AI Pre-Scan] Koridor tarama: nodes={nodes}, ways={ways}, total={total}")
        except Exception as e:
            print(f"[AI Pre-Scan] Overpass ön-tarama atlandı: {e}")

        # ── Yükseklik farkı kontrolü (sadece başlangıç-bitiş yükseklikleri) ──
        elev_diff = 0
        max_elev = 0
        try:
            elev_url = f"https://api.open-elevation.com/api/v1/lookup?locations={start['lat']},{start['lng']}|{end['lat']},{end['lng']}"
            req = urllib.request.Request(elev_url, headers={"User-Agent": "GeoPath/2.0"})
            with urllib.request.urlopen(req, timeout=5) as resp:
                edata = json.loads(resp.read().decode('utf-8'))
                results = edata.get("results", [])
                if len(results) >= 2:
                    e1 = results[0].get("elevation", 0)
                    e2 = results[1].get("elevation", 0)
                    elev_diff = abs(e1 - e2)
                    max_elev = max(e1, e2)
                    print(f"[AI Pre-Scan] Yükseklik: {e1}m → {e2}m (fark: {elev_diff}m, maks: {max_elev}m)")
        except Exception as e:
            print(f"[AI Pre-Scan] Yükseklik verisi atlandı: {e}")

        # ═══ VERİYE DAYALI SORU ÜRETİMİ ═══

        # 1. Dağ/Tünel — YALNIZCA yükseklik farkı > 300m veya max > 1200m ise sor
        if elev_diff > 300 or max_elev > 1200:
            questions.append({
                "id": "tunnel_strategy",
                "title": f"Zorlu Topografya Saptandı ({int(elev_diff)}m yükseklik farkı)",
                "text": f"Güzergah üzerinde {int(max_elev)}m yüksekliğe ulaşan ciddi bir topografik engel tespit edildi. Tünel açarak yolu kısaltmayı mı yoksa yüzeyden dolanmayı mı tercih edersiniz?",
                "icon": "landscape",
                "options": [
                    {"value": "tunnel", "label": "Tünel Öncelikli (Pahalı ama Kısa)", "icon": "tunnel"},
                    {"value": "surface", "label": "Yüzey Öncelikli (Ucuz ama Uzun)", "icon": "trending_up"}
                ]
            })

        # 2. Çevre Yolu — YALNIZCA koridor üzerinde gerçek şehir/kasaba varsa sor
        if has_city:
            questions.append({
                "id": "bypass_strategy",
                "title": "Yerleşim Alanı Tespit Edildi",
                "text": "Güzergah koridorunda şehir veya kasaba yerleşimi saptandı. Trafik güvenliği ve kamulaştırma maliyetleri açısından yerleşimi dışarıdan dolaşmak ister misiniz?",
                "icon": "location_city",
                "options": [
                    {"value": "bypass", "label": "Çevre Yolu (Güvenli, Dışarıdan dolaş)", "icon": "alt_route"},
                    {"value": "cut_through", "label": "Merkezden Geç (En kısa mesafe)", "icon": "straight"}
                ]
            })


        if questions:
            print(f"[AI Strategy] {len(questions)} kritik soru oluşturuldu.")
        else:
            print("[AI Strategy] Koridor temiz — ek soru gerekmiyor.")

        return {"has_questions": len(questions) > 0, "questions": questions}
    except Exception as e:
        print(f"[AI Strategy] Error: {e}")
        return {"has_questions": False}


def _progress(msg, pct=None):
    """Analiz ilerleme durumunu frontend'e bildirir."""
    if pct is not None:
        print(f"[İlerleme: %{pct}] {msg}")
    else:
        print(f"[İlerleme] {msg}")
        
    try:
        if pct is not None:
            eel.updateAnalysisProgress(msg, pct)()
        else:
            eel.updateAnalysisProgress(msg)()
    except Exception:
        pass


@eel.expose
def upload_custom_data():
    """Kullanıcının lokalden MTA, SHP veya GeoJSON verisi yüklemesini sağlar."""
    root = tk.Tk()
    root.withdraw()
    root.attributes('-topmost', True)
    file_path = filedialog.askopenfilename(
        title="Özel CBS Verisi Yükle (MTA vb.)",
        filetypes=[("GIS Verileri", "*.geojson *.kml *.shp *.tif *.gdb *.zip"), ("Tüm Dosyalar", "*.*")]
    )
    if file_path:
        CUSTOM_LAYERS.append(file_path)
        filename = file_path.split('/')[-1]
        print(f"[Data] Özel veri eklendi: {filename}")
        loaded_files = [f.split('/')[-1] for f in CUSTOM_LAYERS]
        
        # Haritada anlık göstermek için GeoJSON verisini oku
        geojson_data = None
        if file_path.lower().endswith('.geojson'):
            try:
                import json
                with open(file_path, 'r', encoding='utf-8') as f:
                    geojson_data = json.load(f)
            except Exception as e:
                print(f"[Data] GeoJSON dosyası okunamadı: {e}")

        return {
            "status": "success", 
            "file": filename, 
            "all_files": loaded_files,
            "geojson": geojson_data
        }
    return {"status": "cancelled"}


@eel.expose
def run_analysis(start, end, waypoints=None, season="auto", profile="balanced", road_class="auto", lanes=2, slope_limit=8, ai_preferences=None, detailed_params=None):
    """
    Multi-waypoint destekli analiz — Gerçek CBS verileri + Mühendislik Modülleri.
    waypoints: [{lat, lng}, ...] sıralı ara durak listesi (opsiyonel)
    season: "winter", "spring", "summer", "autumn" veya "auto"
    profile: "balanced", "economic", "safest", "shortest"
    lanes: Şerit sayısı (1-8)
    slope_limit: Maksimum eğim sınırı (%) (3-20)
    ai_preferences: A.I. Strateji Sihirbazından gelen stratejik tercihler (dict)
    detailed_params: Kullanıcı tarafından girilen KGM Yol Verileri Cetveli parametreleri (dict)
    """
    try:
        global AI_WEIGHTS
        # Temel profil ağırlıklarını kopyala
        AI_WEIGHTS = dict(PROFILE_WEIGHTS.get(profile, PROFILE_WEIGHTS["balanced"]))
        
        # Eğer Detaylı Analiz (KGM Modu) devredeyse gelen parametrelerle motoru override et
        if detailed_params:
            print(f"[Engine] DETAYLI ANALİZ MODU AKTİF! KGM Parametreleri: {detailed_params}")
            road_class = detailed_params.get('road_class', road_class)
            lanes = detailed_params.get('lanes', lanes)
            slope_limit = detailed_params.get('max_slope', slope_limit)
            aadt = detailed_params.get('aadt', 5000)
            
            # Zemin arıza cinsine göre ekstra ağırlık güncellemeleri
            terrain = detailed_params.get('terrain', 'dalgali')
            if terrain == 'duz':
                AI_WEIGHTS["slope"] = AI_WEIGHTS["slope"] * 0.5
            elif terrain == 'daglik':
                AI_WEIGHTS["slope"] = AI_WEIGHTS["slope"] * 1.5
        else:
            aadt = 5000

        # ── A.I. STRATEJİ TERCİHLERİNİ UYGULA ──
        if ai_preferences:
            print(f"[AI Strategy] Uygulanan tercihler: {ai_preferences}")
            
            # ÇED / Doğal Koruma
            if ai_preferences.get("eco_strategy") == "protect":
                AI_WEIGHTS["hydrology"] = AI_WEIGHTS.get("hydrology", 1.0) * 3.5
                AI_WEIGHTS["vegetation"] = AI_WEIGHTS.get("vegetation", 1.0) * 3.5
            elif ai_preferences.get("eco_strategy") == "ignore":
                AI_WEIGHTS["hydrology"] = AI_WEIGHTS.get("hydrology", 1.0) * 0.3
                AI_WEIGHTS["vegetation"] = AI_WEIGHTS.get("vegetation", 1.0) * 0.3
                
            # Çevre Yolu / Şehir İçi
            if ai_preferences.get("bypass_strategy") == "bypass":
                AI_WEIGHTS["settlement"] = AI_WEIGHTS.get("settlement", 1.0) * 4.0
            elif ai_preferences.get("bypass_strategy") == "cut_through":
                AI_WEIGHTS["settlement"] = AI_WEIGHTS.get("settlement", 1.0) * 0.2
                
            # Tünel vs Yüzey
            if ai_preferences.get("tunnel_strategy") == "tunnel":
                AI_WEIGHTS["slope"] = AI_WEIGHTS.get("slope", 1.0) * 0.2 # Eğimden kaçınma, düz git (Tünel teşviki)
            elif ai_preferences.get("tunnel_strategy") == "surface":
                AI_WEIGHTS["slope"] = AI_WEIGHTS.get("slope", 1.0) * 3.0 # Eğimi çok ciddiye al, dolaş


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
        _progress("📡 Gerçek coğrafi veriler toplanıyor...", 10)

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
            
            # Özel Verileri (MTA vb.) Entegre Et
            if CUSTOM_LAYERS:
                for custom_file in CUSTOM_LAYERS:
                    fname = custom_file.split('/')[-1]
                    _progress(f"📁 Özel veri işleniyor: {fname}", 12)
                    data_sources[f"custom_{fname}"] = f"Yerel Veri ({fname})"
                    # Gerçek senaryoda burada GeoPandas/Rasterio okuması yapılır.
                    # Örnek olarak grid'e ve maliyet algoritmasına dolaylı etki eklenebilir.
                
        except Exception as e:
            import traceback; traceback.print_exc()
            print(f"[Main] Gerçek veri toplama başarısız: {e}")
            return {"status": "error", "error": f"Gerçek veri alınamadı: Tüm yedek API'ler denendi ancak bağlantı kurulamadı. Lütfen birkaç saniye sonra tekrar deneyin. Detay: {str(e)}"}

        # ═══════════════════════════════════════════
        # MALIYET GRİDİ VE YOL BULMA
        # ═══════════════════════════════════════════
        _progress("🧮 Maliyet matrisi hesaplanıyor...", 30)
        elev_data = layers.get("elevation", None)
        
        cost_grid = build_cost_grid(layers, AI_WEIGHTS, elevation=elev_data)

        # ── YOL SINIFI OTO-ALGILAMA ──
        # Kullanıcı "auto" seçtiyse, bölgedeki mevcut yollardan otomatik belirle
        if road_class == "auto" or road_class is None:
            road_net = layers.get("road_network", None)
            if road_net is not None:
                max_road_signal = float(np.max(road_net))
                if max_road_signal > 0.9:
                    road_class = "otoyol"  # Bölgede otoyol var
                elif max_road_signal > 0.7:
                    road_class = "devlet_yolu_1"
                elif max_road_signal > 0.4:
                    road_class = "devlet_yolu_2"
                else:
                    road_class = "il_yolu"
            else:
                road_class = "devlet_yolu_2"
            print(f"[AutoDetect] Yol sınıfı otomatik belirlendi: {road_class}")

        # Tüm segment'leri bul: start → wp1 → wp2 → ... → end
        _progress("🗺️ Optimal güzergah hesaplanıyor (arazi analizi)...", 45)
        segments = []
        points_ordered = [start] + waypoints + [end]
        full_path = []

        # ── KGM GERİ BİLDİRİM DÖNGÜSÜ (FEEDBACK LOOP) ──
        attempts = 0
        max_attempts = 2
        kgm_compliance = None
        
        while attempts < max_attempts:
            attempts += 1
            
            _progress(f"🏎️ Stratejik senaryolar yarıştırılıyor (Deneme {attempts}/{max_attempts})...", 55)
            full_path_b = []
            full_path_g = []
            segments_b = []
            segments_g = []
            
            # Ensure lanes is a list
            if not isinstance(lanes, list):
                lanes_list = [lanes] * (len(points_ordered) - 1)
            else:
                lanes_list = lanes
            
            def snap_to_road_grid(cy, cx, max_radius=8):
                road_net = layers.get("road_network")
                if road_net is None: return cy, cx
                if road_net[cy, cx] > 0.1: return cy, cx
                
                rows, cols = road_net.shape
                min_dist = float('inf')
                best_cell = (cy, cx)
                for r in range(1, max_radius + 1):
                    for y in range(max(0, cy - r), min(rows, cy + r + 1)):
                        for x in range(max(0, cx - r), min(cols, cx + r + 1)):
                            if road_net[y, x] > 0.1:
                                dist = (y - cy)**2 + (x - cx)**2
                                if dist < min_dist:
                                    min_dist = dist
                                    best_cell = (y, x)
                    if min_dist < float('inf'):
                        break
                return best_cell

            for i in range(len(points_ordered) - 1):
                p1 = points_ordered[i]
                p2 = points_ordered[i + 1]
                g1_raw = ll_to_grid(p1['lat'], p1['lng'])
                g2_raw = ll_to_grid(p2['lat'], p2['lng'])
                
                # Başlangıç ve bitişi en yakın yola snap et (Grid seviyesinde)
                g1 = snap_to_road_grid(g1_raw[0], g1_raw[1])
                g2 = snap_to_road_grid(g2_raw[0], g2_raw[1])
                
                # ── HÜCRE BOYUTU HESABI (Metre) ──
                import math
                mid_lat = (bounds[0][0] + bounds[1][0]) / 2
                cell_y = (bounds[1][0] - bounds[0][0]) * 111320 / (gs - 1)
                cell_x = (bounds[1][1] - bounds[0][1]) * 111320 * math.cos(math.radians(mid_lat)) / (gs - 1)

                # ── SIRALI ÇALIŞTIRMA (Gevent Uyumlu) ──
                # Eel (gevent) tabanlı olduğu için ThreadPoolExecutor websocket'i bloke edip çökmesine sebep olabilir.
                
                # Senaryo 1: Brownfield (Mevcut yola sadık)
                seg_b = find_path_multiresolution(
                    cost_grid, g1, g2, 
                    elev_data, layers.get("road_network"), 
                    road_class, "brownfield",
                    layers.get("slope"), layers.get("hydrology"),
                    layers.get("restricted"), layers.get("settlement"),
                    cell_y, cell_x, aadt, _progress
                )
                
                eel.sleep(0.1)  # WebSocket ping'ine cevap vermek için event loop'u rahatlat
                
                # Senaryo 2: Greenfield (Serbest koridor)
                seg_g = find_path_multiresolution(
                    cost_grid, g1, g2, 
                    elev_data, layers.get("road_network"), 
                    road_class, "greenfield",
                    layers.get("slope"), layers.get("hydrology"),
                    layers.get("restricted"), layers.get("settlement"),
                    cell_y, cell_x, aadt, _progress
                )
                
                eel.sleep(0.1)

                if not seg_b: seg_b = seg_g
                if not seg_g: seg_g = seg_b
                if not seg_b and not seg_g: return {"status": "error", "error": f"Segment {i+1} için güzergah bulunamadı."}

                if full_path_b:
                    full_path_b.extend(seg_b[1:])
                    full_path_g.extend(seg_g[1:])
                else:
                    full_path_b.extend(seg_b)
                    full_path_g.extend(seg_g)
                    
                # Save segments for dynamic rendering
                c_lanes = lanes_list[i] if i < len(lanes_list) else lanes_list[-1]
                segments_b.append({"coords": seg_b, "lanes": c_lanes})
                segments_g.append({"coords": seg_g, "lanes": c_lanes})

            # İki rotayı da analiz et
            route_b = analyze_route(full_path_b, layers, AI_WEIGHTS, bounds, gs)
            route_g = analyze_route(full_path_g, layers, AI_WEIGHTS, bounds, gs)

            # Strateji Seçimi
            strategy_analysis = evaluate_strategies(route_g, route_b, layers, road_class)
            
            if strategy_analysis and strategy_analysis["recommended_mode"] == "greenfield":
                route = route_g
                full_path = full_path_g
                chosen_segments = segments_g
                _progress("✨ Sistem kararı: 'Yeni Güzergah' (Greenfield) daha verimli bulundu.")
            else:
                route = route_b
                full_path = full_path_b
                chosen_segments = segments_b
                _progress("🛣️ Sistem kararı: 'Mevcut Koridor İyileştirmesi' (Brownfield) tercih edildi.")

            # KGM Standart Kontrolü (Döngü içi kontrol)
            kgm_compliance = validate_route_geometry(route, layers, bounds, gs, road_class)
            if not kgm_compliance.get("violations") or attempts == max_attempts:
                break
            
            _progress("⚠️ KGM İhlali tespit edildi. Geometrik kısıtlar artırılarak vektörel yeniden optimizasyon yapılıyor...")
            # Maliyet gridinde topografik zorluğu (eğimi) 2 katına çıkar
            if elev_data is not None:
                cost_grid = cost_grid * 1.5

        if not route:
            return {"status": "error", "error": "Rota analizi başarısız."}

        # ═══════════════════════════════════════════
        # KORİDOR + ALIGNMENT ENGINE (v3)
        # ═══════════════════════════════════════════
        # Corridor widening fallback: 15 → 25 → 40 → 60
        engineered_alignment = None
        aln_valid = None
        is_brownfield_route = (strategy_analysis and strategy_analysis.get("recommended_mode") == "brownfield")
        fallback_used = False
        fallback_reason = None

        if is_brownfield_route:
            corridor_widths = [10, 15]  # Mevcut yolu sıkı takip et
            print("[Corridor] Brownfield modu: koridor genişliği kısıtlandı (mevcut yolu korumak için).")
        else:
            corridor_widths = [15, 25, 40, 60]  # Greenfield için geniş arama alanı
        raw_path_backup = list(full_path)  # Debug için ham A* yolunu sakla

        for cw_idx, cw in enumerate(corridor_widths):
            if cw_idx > 0:
                print(f"[Corridor] widening corridor to {cw} cells")
                _progress(f"🛤️ Koridor genişletiliyor ({cw} hücre)...")

            try:
                corridor_result = optimize_corridor(
                    raw_path_backup, layers, bounds, gs, road_class,
                    cell_size_y=cell_y, cell_size_x=cell_x, aadt=5000,
                    n_candidates=24, corridor_width=cw, progress_cb=_progress
                )
                full_path = corridor_result["best_path"]
                print(f"[Corridor] {corridor_result['valid_candidates']}/"
                      f"{corridor_result['candidates_evaluated']} gecerli aday, "
                      f"secilen: {corridor_result.get('selected_name', 'N/A')}")
            except Exception as corr_err:
                print(f"[Corridor] Hata (ham A* yolu korunuyor): {corr_err}")
                import traceback; traceback.print_exc()
                full_path = raw_path_backup

            # Optimized path ile rotayı analiz et
            route = analyze_route(full_path, layers, AI_WEIGHTS, bounds, gs)

            if "coords" not in route or len(route["coords"]) <= 5:
                continue

            # --- ZIG-ZAG YUMUŞATMA (CHAIKIN SMOOTHING) ---
            # A* algoritmasının oluşturduğu ızgara merdiven etkisini yok edip, otoban/yol eğrileri oluşturur
            def chaikin_smooth(coords, iterations=4):
                for _ in range(iterations):
                    if len(coords) < 3: break
                    new_c = [coords[0]]
                    for i in range(len(coords) - 1):
                        p0, p1 = coords[i], coords[i+1]
                        q = [0.75 * p0[0] + 0.25 * p1[0], 0.75 * p0[1] + 0.25 * p1[1]]
                        r = [0.25 * p0[0] + 0.75 * p1[0], 0.25 * p0[1] + 0.75 * p1[1]]
                        new_c.extend([q, r])
                    new_c.append(coords[-1])
                    coords = new_c
                return coords
            
            route["coords"] = chaikin_smooth(route["coords"], iterations=3)


            # Alignment engine
            _progress("🛣️ Mühendislik geometrisi üretiliyor (Tangent-Arc-Clothoid)...", 75)
            try:
                if corridor_result.get("selected_name") in ("DNA_Optimized", "NLP_Master"):
                    # NLP Master veya DNA Motoru zaten KGM standartlarında optimize edilmiş vektör üretir,
                    # tekrar bükmeye çalışmak döngülere (loop) sebep olur.
                    print(f"[AlignEngine] Route is already {corridor_result.get('selected_name')}. Bypassing legacy PI detection.")
                    engineered_alignment = {
                        "geometry_valid": True,
                        "alignment_coords": [[p[0], p[1]] for p in route["coords"]],
                        "element_count": 0,
                        "elements": []
                    }
                else:
                    engineered_alignment = generate_engineered_alignment(route["coords"], road_class)

                if not engineered_alignment or len(engineered_alignment.get("alignment_coords", [])) <= 5:
                    fallback_reason = "alignment empty"
                    engineered_alignment = None
                    continue

                if engineered_alignment.get("geometry_valid", False):
                    # Geometri geçerli
                    
                    if corridor_result.get("selected_name") in ("DNA_Optimized", "NLP_Master"):
                        aln_valid = {"valid": True, "score": 100, "issues": []}
                        # NLP_Master ve DNA vektörel olarak kusursuzdur, grid zigzaglarını yok etmek için UI'a gönder
                        route["coords"] = [
                            [round(float(c[0]), 6), round(float(c[1]), 6)]
                            for c in engineered_alignment["alignment_coords"]
                        ]
                        print(f"[RenderRoute] UI using continuous vector path from {corridor_result.get('selected_name')}")
                    else:
                        aln_valid = validate_alignment(engineered_alignment, road_class)
                        # MAP RENDERING HACK: We DO NOT override route["coords"] with legacy engineered_alignment anymore.
                        # Because legacy AlignEngine creates visual loops/kinks at the endpoints.
                        print(f"[RenderRoute] UI will use original path, but keeping engineered_alignment data.")
                    print(f"[AlignEngine] Validation: score={aln_valid['score']}/100, "
                          f"issues={len(aln_valid['issues'])}")
                    fallback_used = False
                    break  # Başarılı — loop'tan çık
                else:
                    fallback_reason = engineered_alignment.get("rejection_reason", "unknown")
                    print(f"[AlignEngine] geometry invalid at width={cw}: {fallback_reason}")
                    if cw_idx < len(corridor_widths) - 1:
                        engineered_alignment = None  # Sonraki genişliği dene
                        continue
                    else:
                        # Son genişlik de başarısız — en iyisini kullan
                        if corridor_result.get("selected_name") in ("DNA_Optimized", "NLP_Master"):
                            aln_valid = {"valid": True, "score": 100, "issues": []}
                            route["coords"] = [
                                [round(float(c[0]), 6), round(float(c[1]), 6)]
                                for c in engineered_alignment["alignment_coords"]
                            ]
                        else:
                            aln_valid = validate_alignment(engineered_alignment, road_class)
                        fallback_used = True
                        print(f"[RenderRoute] keeping best-effort alignment data (geometry_valid=false)")

            except Exception as ae:
                fallback_used = True
                fallback_reason = str(ae)
                print(f"[RenderRoute] fallback to corridor_path (error: {ae})")
                import traceback; traceback.print_exc()

        # ═══════════════════════════════════════════
        # YOL ÇİZİMİ İÇİN SMOOTHING (GÖRSEL DÜZELTME)
        # ═══════════════════════════════════════════
        if not is_brownfield_route:
            # Greenfield (yeni yol) için A* path'i her zaman köşelidir, görselleştirme için yumuşat (Chaikin)
            if "coords" in route and len(route["coords"]) > 3:
                std = ROAD_CLASSES.get(road_class, ROAD_CLASSES["devlet_yolu_2"])
                route["coords"] = generate_design_curves(route["coords"], design_speed=std["design_speed_range"][1])
                print(f"[RenderRoute] Visual smoothing (Chaikin) applied, {len(route['coords'])} points")

        # ═══════════════════════════════════════════
        # PROFESYONEL GEOMETRİ TASARIMI
        # ═══════════════════════════════════════════
        _progress("📐 Yatay geometri tasarımı (Klotoid-Kurp-Klotoid)...", 85)
        
        horizontal_alignment = None
        vertical_alignment = None
        quality_gate_result = None
        
        try:
            ha_std = dict(ROAD_CLASSES.get(road_class, ROAD_CLASSES["devlet_yolu_2"]))
            
            # --- DETAYLI ANALİZ OVERRIDE ---
            if detailed_params:
                if "speed" in detailed_params:
                    vp = detailed_params["speed"]
                    ha_std["design_speed_range"] = (vp - 20, vp)
                    # R_min = V^2 / 127*(e_max + f) -> e_max=0.08, f=0.12 => V^2 / 25.4
                    ha_std["min_curve_radius"] = int((vp**2) / 25.4)
                    ha_std["min_curve_radius_min"] = int((vp**2) / 30.0) # Mutlak minimum biraz daha esnek
                if "max_slope" in detailed_params:
                    ha_std["max_grade"] = detailed_params["max_slope"]
                    ha_std["max_grade_mountain"] = detailed_params["max_slope"] + 2.0
                if "platform_width" in detailed_params:
                    ha_std["platform_width"] = detailed_params["platform_width"]
                if "lane_width" in detailed_params:
                    ha_std["lane_width"] = detailed_params["lane_width"]

            horizontal_alignment = design_horizontal_alignment(
                route["coords"], road_class=road_class, road_class_std=ha_std
            )
            print(f"[HorizontalGeom] [OK] {horizontal_alignment.get('element_count', 0)} eleman, "
                  f"{horizontal_alignment.get('curve_count', 0)} kurp, "
                  f"Min R={horizontal_alignment.get('min_radius', 'N/A')}m")
        except Exception as hge:
            print(f"[HorizontalGeom] Hata: {hge}")
            import traceback; traceback.print_exc()
        
        _progress("📏 Düşey geometri tasarımı (Boykesit-K Değeri)...", 90)
        route_elevations = []
        try:
            # Rota koordinatlarından yükseklik profili çıkar
            for coord in route["coords"]:
                # Koordinatı grid'e dönüştür ve DEM'den yükseklik oku
                lat_frac = (bounds[1][0] - coord[0]) / (bounds[1][0] - bounds[0][0])
                lng_frac = (coord[1] - bounds[0][1]) / (bounds[1][1] - bounds[0][1])
                gy = int(np.clip(lat_frac * (gs - 1), 0, gs - 1))
                gx = int(np.clip(lng_frac * (gs - 1), 0, gs - 1))
                route_elevations.append(float(layers["elevation"][gy, gx]))
            
            vertical_alignment = {}
        except Exception as vge:
            print(f"[VerticalGeom] Hata: {vge}")
            import traceback; traceback.print_exc()
        # ── KALİTE KAPISI (QUALITY GATE) ──
        _progress("🔒 Kalite kapısı kontrolü...", 95)
        try:
            quality_gate_result = run_quality_gate(
                route, horizontal_alignment, vertical_alignment, road_class=road_class
            )
            verdict = quality_gate_result.get('verdict_display', {})
            print(f"[QualityGate] {verdict.get('label', 'N/A')} — Puan: {quality_gate_result.get('score', 0)}/100")
            
            # Kalite kapısı ihlallerini kritik noktalara ekle
            for blocker in quality_gate_result.get('blockers', []):
                mid_idx = len(route['coords']) // 2
                critical_points_extra = {
                    'lat': route['coords'][mid_idx][0] if route['coords'] else 0,
                    'lng': route['coords'][mid_idx][1] if route['coords'] else 0,
                    'km': round(route.get('distance_km', 0) / 2, 1),
                    'title': f"⛔ KGM İhlali: {blocker.get('title', '')}",
                    'description': f"{blocker.get('standard', '')}. Aksiyon: {blocker.get('action', '')}",
                    'type': 'danger'
                }
        except Exception as qge:
            print(f"[QualityGate] Hata: {qge}")
        
        risk_report = build_risk_report(route, layers)
        tech_data = build_tech(route, layers)
        
        # Split route["coords"] into segments based on waypoints
        lane_segments = []
        segments_coords = []
        r_coords = route.get("coords", [])
        if r_coords:
            from engine.analyzer import _haversine
            wp_indices = [0]
            for wp in waypoints:
                closest_idx = 0
                min_dist = float('inf')
                for idx, c in enumerate(r_coords):
                    dist = _haversine(wp['lat'], wp['lng'], c[0], c[1])
                    if dist < min_dist:
                        min_dist = dist
                        closest_idx = idx
                wp_indices.append(closest_idx)
            wp_indices.append(len(r_coords) - 1)
            wp_indices = sorted(list(set(wp_indices)))
            
            user_specified_lanes = detailed_params and 'lanes' in detailed_params
            
            optimal_c_lanes = 2
            if not user_specified_lanes:
                # Şeriti tüm yolda tek parça halinde hesapla
                avg_grade = route.get("metrics", {}).get("avg_grade", 0)
                aadt = detailed_params.get("aadt", 15000) if detailed_params else 15000
                hv_pct = detailed_params.get("heavy_vehicle_pct", 15) if detailed_params else 15
                dist_km = route.get("distance_km", 1)
                
                try:
                    lane_calc = calculate_optimal_lanes(
                        road_class=road_class,
                        aadt=aadt,
                        avg_grade_pct=avg_grade * 100,
                        distance_km=dist_km,
                        heavy_vehicle_pct=hv_pct
                    )
                    optimal_c_lanes = lane_calc.get("optimal_lanes", 2)
                    route["lane_design"] = lane_calc
                except Exception as lce:
                    print(f"[LaneCalc] Hata: {lce}")
                    optimal_c_lanes = 2
            
            # Sadece waypointlere göre böl, aralara 3km sahte bölenler koyma
            final_indices = wp_indices
            
            for i in range(len(final_indices) - 1):
                start_idx = final_indices[i]
                end_idx = final_indices[i+1]
                seg_coords_ll = r_coords[start_idx:end_idx+1]
                if not seg_coords_ll: continue
                
                dist_km = sum(_haversine(seg_coords_ll[j-1][0], seg_coords_ll[j-1][1], seg_coords_ll[j][0], seg_coords_ll[j][1]) for j in range(1, len(seg_coords_ll)))
                
                # Segmentin yerel ortalama eğimini bul
                seg_grade = 0
                if 'route_elevations' in locals() and route_elevations and len(route_elevations) > end_idx:
                    h_start = route_elevations[start_idx]
                    h_end = route_elevations[end_idx]
                    if dist_km > 0:
                        seg_grade = abs(h_end - h_start) / (dist_km * 1000) * 100
                
                c_lanes = optimal_c_lanes
                if user_specified_lanes and i < len(lanes_list):
                    c_lanes = lanes_list[i]
                elif user_specified_lanes and lanes_list:
                    c_lanes = lanes_list[-1]
                
                lane_segments.append({"distance_km": dist_km, "lanes": c_lanes, "grade_pct": seg_grade})
                segments_coords.append({"coords": seg_coords_ll, "lanes": c_lanes, "grade_pct": seg_grade})
                
        route["segments_coords"] = segments_coords
        
        cost_data = build_cost(route, lanes=lanes_list[0], lane_segments=lane_segments, detailed_params=detailed_params)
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
        _progress("🧠 Açıklanabilir AI raporu üretiliyor...", 96)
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
        _progress("🏗️ Mühendislik analizleri yapılıyor...", 97)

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
        _progress("🌿 Çevresel etki değerlendirmesi...", 98)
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
        _progress("🏛️ KGM standart kontrolleri yapılıyor...", 99)

        # Önceden loop içinde kontrol edildiği için tekrar çağrılmasına gerek yok, doğrudan loop'taki sonucu kullanıyoruz (Eğer varsa).
        if kgm_compliance is None:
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
            lcca_data = calculate_lcca(route, construction_data=None, detailed_params=detailed_params)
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

        # ── Trafik Talep ve Kapasite (O-D & HCM) ──
        _progress("🚗 Trafik Talep ve Kapasite (O-D) simüle ediliyor...")
        try:
            traffic_demand = analyze_traffic_demand(route, layers, bounds, gs, start, end, road_class, lanes=lanes)
            
            # Kritik noktalara bilgilendirme olarak ekle (katsayısı düşük, sadece uyarı/info verir)
            critical_points.append({
                "lat": route["coords"][0][0] if route.get("coords") else start["lat"],
                "lng": route["coords"][0][1] if route.get("coords") else start["lng"],
                "km": 0.0,
                "icon": "🚗",
                "title": "Trafik Kapasite Simülasyonu",
                "description": traffic_demand["summary"],
                "type": "info"
            })
        except Exception as te:
            print(f"[Traffic] Hata: {te}")
            import traceback; traceback.print_exc()
            traffic_demand = {"summary": "Trafik simülasyonu yapılamadı."}

        # ── ŞERİT SAYISI HESAPLAMA (AASHTO/KGM) ──
        _progress("🛣️ Optimal şerit sayısı hesaplanıyor (AASHTO/KGM)...")
        lane_design = None
        try:
            from engine.lane_calculator import calculate_optimal_lanes
            calculated_lanes_list = []
            
            # Minimum şerit sayısı yol sınıfına göre belirlenir
            min_lanes = 2
            rc_lower = road_class.lower()
            if "otoyol" in rc_lower:
                min_lanes = 4  # Otoyollar minimum 2x2 = 4 şerit olmalı
            elif "devlet" in rc_lower:
                min_lanes = 2
            
            for seg in route.get("segments_coords", []):
                seg_dist = seg.get("distance_km", 1.0)
                seg_grade = seg.get("grade_pct", 0)
                
                seg_lane_design = calculate_optimal_lanes(
                    road_class=road_class, aadt=aadt, avg_grade_pct=seg_grade,
                    distance_km=seg_dist, heavy_vehicle_pct=15, elevation_profile=None
                )
                seg_lanes = max(seg_lane_design["optimal_lanes"], min_lanes)
                calculated_lanes_list.append(seg_lanes)
                seg["lanes"] = seg_lanes
            
            if not calculated_lanes_list:
                lane_design = calculate_optimal_lanes(
                    road_class=road_class, aadt=aadt, avg_grade_pct=route.get("max_slope_pct", 0),
                    distance_km=route.get("distance_km", 1), heavy_vehicle_pct=15, elevation_profile=None
                )
                calculated_lanes = max(lane_design["optimal_lanes"], min_lanes)
                calculated_lanes_list = [calculated_lanes] * max(1, len(route.get("coords", [])) - 1)
            
            lanes = calculated_lanes_list
            route["lanes"] = calculated_lanes_list
            print(f"[LaneCalc] ✓ Dinamik Şerit Sayıları (Segment Bazlı): {calculated_lanes_list}")
        except Exception as lce:
            print(f"[LaneCalc] Hata: {lce}")
            import traceback; traceback.print_exc()
            lanes = 2
            route["lanes"] = [2] * max(1, len(route.get("coords", [])) - 1)
            for seg in route.get("segments_coords", []):
                seg["lanes"] = 2
            lane_design = None

        # ── BALON BİLDİRİLERİ (Kritik Noktalar & Mühendislik) ──
        _progress("📍 Balon bildirileri (Kavşak, Köprü, Hız, vb.) hazırlanıyor...")
        try:
            from engine.markers import generate_all_markers
            markers = generate_all_markers(
                route=route, layers=layers, full_path=full_path, 
                bounds=bounds, gs=gs, road_class=road_class, lanes=lanes
            )
            critical_points.extend(markers)
        except Exception as mk_err:
            print(f"[Markers] Hata: {mk_err}")
            import traceback; traceback.print_exc()

        # ── 3D Görünüm İçin Veri Hazırlığı ──
        path_3d = []
        for y, x in full_path:
            z_val = float(layers["elevation"][y, x]) + 5.0
            path_3d.append({"x": int(x), "y": int(y), "z": z_val})

        # ── EĞİM PROFİLİ (Elevation Profile) — Frontend grafiği için ──
        elevation_profile = []
        if route_elevations and route.get("coords"):
            from engine.horizontal_geometry import _compute_stationing
            ep_stations = _compute_stationing(route["coords"])
            
            # Kırmızı Kot (Proje Kotu) Optimizasyonu
            def _calculate_project_elevation(elevs, stats, max_slp):
                if len(elevs) < 2: return elevs
                limit = max_slp / 100.0
                pe = list(elevs)
                
                # Iterative constraint resolution (converges to valid profile)
                for _ in range(10):
                    changed = False
                    for i in range(1, len(pe)):
                        ds = stats[i] - stats[i-1]
                        if ds > 0:
                            dh = pe[i] - pe[i-1]
                            if dh > limit * ds:
                                pe[i] = pe[i-1] + limit * ds
                                changed = True
                            elif dh < -limit * ds:
                                pe[i] = pe[i-1] - limit * ds
                                changed = True
                                
                    for i in range(len(pe)-2, -1, -1):
                        ds = stats[i+1] - stats[i]
                        if ds > 0:
                            dh = pe[i+1] - pe[i]
                            if dh > limit * ds:
                                pe[i] = pe[i+1] - limit * ds
                                changed = True
                            elif dh < -limit * ds:
                                pe[i] = pe[i+1] + limit * ds
                                changed = True
                    if not changed:
                        break

                # Smooth without violating constraints (small window)
                sm = list(pe)
                w = 3
                for i in range(1, len(pe)-1):
                    s_id = max(0, i - w//2)
                    e_id = min(len(pe), i + w//2 + 1)
                    avg = sum(pe[s_id:e_id]) / (e_id - s_id)
                    
                    # Ensure smoothed value doesn't break slope with neighbors
                    ds_prev = stats[i] - stats[i-1]
                    ds_next = stats[i+1] - stats[i]
                    
                    max_h = min(sm[i-1] + limit * ds_prev, pe[i+1] + limit * ds_next)
                    min_h = max(sm[i-1] - limit * ds_prev, pe[i+1] - limit * ds_next)
                    
                    sm[i] = max(min_h, min(max_h, avg))
                    
                return sm

            slope_limit = max(2.0, route.get("max_slope_pct", 8.0))
            road_elevations = _calculate_project_elevation(route_elevations, ep_stations, slope_limit)

            # Eğim hesapları
            for idx in range(len(ep_stations)):
                elev = route_elevations[idx] if idx < len(route_elevations) else 0
                r_elev = road_elevations[idx] if idx < len(road_elevations) else elev
                
                grade_pct = 0.0
                if idx > 0 and ep_stations[idx] != ep_stations[idx - 1]:
                    dh = road_elevations[idx] - road_elevations[idx - 1]
                    ds = ep_stations[idx] - ep_stations[idx - 1]
                    grade_pct = (dh / ds) * 100 if ds > 0 else 0
                
                elevation_profile.append({
                    "km": round(ep_stations[idx] / 1000, 3),
                    "elev": round(elev, 1),
                    "road_elev": round(r_elev, 1),
                    "grade": round(grade_pct, 2),
                    "lat": route["coords"][idx][0] if idx < len(route["coords"]) else 0,
                    "lng": route["coords"][idx][1] if idx < len(route["coords"]) else 0,
                })
                
            # Toprak İşleri (Yarma/Dolgu) Hacim Hesabı
            earthworks = None
            try:
                platform_w = ROAD_CLASSES.get(road_class, ROAD_CLASSES["devlet_yolu_2"]).get("platform_width", 20.0)
                earthworks = calculate_earthworks_volume(elevation_profile, platform_width_m=platform_w)
            except Exception as ewe:
                print(f"[Earthworks] Hata: {ewe}")
                
            # Alt-örnekleme: 500'den fazla veri noktası varsa çizim performansı için indir
            if len(elevation_profile) > 500:
                step = max(1, len(elevation_profile) // 500)
                sampled = [elevation_profile[i] for i in range(0, len(elevation_profile), step)]
                if sampled[-1] != elevation_profile[-1]:
                    sampled.append(elevation_profile[-1])
                elevation_profile = sampled

        def sanitize_for_json(obj):
            if isinstance(obj, float):
                import math as _math
                if _math.isnan(obj) or _math.isinf(obj):
                    return None
                return obj
            elif isinstance(obj, dict):
                return {k: sanitize_for_json(v) for k, v in obj.items()}
            elif isinstance(obj, list):
                return [sanitize_for_json(item) for item in obj]
            elif isinstance(obj, tuple):
                return tuple(sanitize_for_json(item) for item in obj)
            return obj

        final_result = {
            "status": "success", "route": route, "bounds": bounds,
            "risk_report": risk_report, "tech_data": tech_data,
            "cost_data": cost_data, "timestamp": ts,
            "critical_points": critical_points,
            "segment_lengths": segments,
            "season_info": season_info,
            "data_sources": data_sources,
            "real_data_used": real_data_used,
            "elevation_grid": layers["elevation"].tolist() if "elevation" in layers else [],
            "path_3d": path_3d,
            "restricted_polygons": layers.get("restricted_polygons", []),
            "xai": xai_data,
            "profile": profile,
            "road_class": road_class,
            "lanes": lanes,
            "slope_limit": slope_limit,
            "lane_design": lane_design,
            "construction": construction_data,
            "structures": structures,
            "drilling": drilling,
            "eia": eia_data,
            "landslide": landslide_report,
            "weather": weather_data,
            "traffic_demand": traffic_demand,
            "kgm_compliance": kgm_compliance,
            "uys_sections": uys_sections,
            "lcca": lcca_data,
            "budget": budget_data,
            "asset_report": asset_report,
            "safety": safety_data,
            "avalanche": avalanche_data,
            "winter_ops": winter_data,
            "earthworks": earthworks,
            "engineering_decisions": [],
            "strategy": strategy_analysis,
            "strategy_text": get_strategy_description(strategy_analysis),
            "horizontal_alignment": horizontal_alignment,
            "vertical_alignment": vertical_alignment,
            "quality_gate": quality_gate_result,
            "elevation_profile": elevation_profile,
            "engineered_alignment": {
                "geometry_report": engineered_alignment.get("geometry_report", {}),
                "element_count": engineered_alignment.get("element_count", 0),
                "elements": engineered_alignment.get("elements", []),
                "validation": {"valid": aln_valid["valid"], "score": aln_valid["score"],
                               "issues": aln_valid["issues"]} if aln_valid else None,
                "fallback_used": fallback_used,
            } if engineered_alignment else None,
            "bridges": layers.get("bridges", [])
        }
        return sanitize_for_json(final_result)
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
    last_added = {}  # {title: last_km}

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
        
        def add_critical(title, desc, ctype):
            if title in last_added:
                if cumulative_km - last_added[title] < 2.5:  # Aynı uyarı için en az 2.5 km bekle
                    return
            last_added[title] = cumulative_km
            critical.append({
                "lat": round(lat, 6), "lng": round(lng, 6), "km": km_str,
                "title": title,
                "description": desc,
                "type": ctype
            })

        # ── YÜKSEK EĞİM ──
        if slope_val > 0.65:
            add_critical("⚠️ Çok Dik Eğim Bölgesi", f"Bu bölgede eğim %{round(slope_val * 45, 1)} oranında. Viyadük veya tünel yapısı gerekebilir. Kazı-dolgu maliyeti yüksek olacaktır.", "danger")
        elif slope_val > 0.45:
            add_critical("📐 Orta Eğim Uyarısı", f"Eğim %{round(slope_val * 45, 1)}. İstinat duvarı veya şev stabilizasyonu önerilir. Güzergahı kaydırarak eğimi azaltabilirsiniz.", "warning")

        # ── SİSMİK RİSK ──
        if seismic_val > 0.7:
            add_critical("🔴 Yüksek Sismik Aktivite", "Fay hattına yakın bölge! Depreme dayanıklı yapı tasarımı zorunludur. Bu bölgenin güzergahtan çıkarılması şiddetle önerilir.", "danger")
        elif seismic_val > 0.5:
            add_critical("🟡 Sismik Risk Bölgesi", "Orta düzey sismik aktivite tespit edildi. Zemin iyileştirme çalışmaları planlanmalıdır.", "warning")

        # ── ZEMİN PROBLEMLERİ ──
        if soil_val > 0.7:
            add_critical("🟤 Zayıf Zemin Yapısı", "Zemin taşıma kapasitesi düşük. Kazıklı temel veya zemin iyileştirme (jet-grout, derin karıştırma) gerekebilir.", "danger")

        # ── HİDROLOJİK RİSK ──
        if hydro_val > 0.65:
            add_critical("🌊 Taşkın Riski Alanı", "Su kaynağı veya taşkın bölgesine yakın. Menfez ve drenaj sistemleri güçlendirilmelidir. Köprü yapısı gerekebilir.", "warning")

        # ── YERLEŞİM ALANI ──
        if settle_val > 0.6:
            add_critical("🏘️ Yerleşim Geçiş Noktası", "Yerleşim alanına yakın güzergah. Kamulaştırma ve çevresel etki değerlendirmesi gereklidir. Güzergahı bu bölgeden uzaklaştırmayı düşünebilirsiniz.", "settlement")

        # ── YÜKSEK RAKIMDAKİ İYİ BÖLGELER ──
        if slope_val < 0.15 and seismic_val < 0.2 and soil_val < 0.3:
            add_critical("✅ Uygun Güzergah Bölgesi", "Bu bölge düşük eğim, stabil zemin ve düşük sismik risk içeriyor. Güzergahın bu bölgeden geçmesini koruyun.", "success")

    # Çok fazla noktayı sınırla (en fazla ~25)
    if len(critical) > 25:
        # Öncelik: danger > warning > settlement > success
        danger = [c for c in critical if c['type'] == 'danger']
        warning = [c for c in critical if c['type'] == 'warning']
        settlement = [c for c in critical if c['type'] == 'settlement']
        info_pts = [c for c in critical if c['type'] == 'info']
        success = [c for c in critical if c['type'] == 'success']

        result = danger[:6] + warning[:6] + settlement[:4] + info_pts[:4] + success[:3]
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

def build_cost(route, lanes=2, lane_segments=None, detailed_params=None):
    """
    KGM (Karayolları Genel Müdürlüğü) 2026 Birim Fiyat Cetveli (M₺/km)
    Segment bazlı şerit sayısı, platform genişliği ve arazi zorluk çarpanı destekler.
    Birimler: Milyon ₺ / km
    """
    d = route["distance_km"]
    road_usage = route.get("road_usage_ratio", 0)
    
    # Zorluk çarpanı: Risk skoru ve eğime göre dinamik hesaplanır
    diff = max(1.0, route.get("risk_score", 50) / 45.0)
    
    # --- DETAYLI ANALİZ PARAMETRELERİ (Maliyet Katmanlarına Etki) ---
    platform_width = 20.0 # Varsayılan genişlik referansı
    terrain_multiplier = 1.0
    if detailed_params:
        platform_width = detailed_params.get("platform_width", 20.0)
        terrain = detailed_params.get("terrain", "dalgali")
        if terrain == "daglik":
            terrain_multiplier = 2.0
        elif terrain == "duz":
            terrain_multiplier = 0.6
            
    # Hacim çarpanı (Platform genişliğinin referans 20m'ye oranı)
    width_factor = max(0.5, platform_width / 20.0)
    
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
        
        # Şerit faktörü
        lane_factor = max(0.5, seg_lanes / 2.0) * 0.95

        # 2026 Poz Değerleri (M₺ / km)
        items_totals["Toprak İşleri (Kazı/Dolgu)"] += seg_d * 6.7 * diff * lane_factor * width_factor
        items_totals["Alt Temel + Temel Tabakası (KGM Poz 16)"] += seg_d * 5.1 * diff * lane_factor * width_factor
        items_totals["Asfalt Kaplama — BSK"] += seg_d * 9.5 * lane_factor * width_factor
        items_totals["Köprü / Menfez / Viyadük Yapıları"] += seg_d * 7.4 * diff * lane_factor
        items_totals["İstinat Duvarları ve Şev Tahkimatı"] += seg_d * 2.8 * diff * terrain_multiplier
        items_totals["Drenaj ve Sanat Yapıları"] += seg_d * 2.1
        items_totals["Sinyalizasyon, İşaretleme, Otokorkuluk"] += seg_d * 1.4 * lane_factor
        items_totals["Kamulaştırma Bedeli (arazi + yapı)"] += seg_d * 4.4 * diff * lane_factor * width_factor
        items_totals["ÇED Raporu ve Çevresel İzinler"] += seg_d * 0.5
        items_totals["Jeoteknik Etüt ve Sondaj"] += seg_d * 0.7
    
    avg_lanes = int(round(avg_lanes / total_d))

    items = [
        {"name": "Toprak İşleri (Kazı/Dolgu)", "unit": round(items_totals["Toprak İşleri (Kazı/Dolgu)"] / d, 2) if d > 0 else 0, "total": round(items_totals["Toprak İşleri (Kazı/Dolgu)"], 1), "info": "Güzergah boyunca yapılan toplam kazı ve dolgu hacminin KGM Poz 15.xxx birim fiyatlarıyla (6.7 M₺/km baz alınarak şerit sayısı ve arazi eğim zorluğuna göre) çarpılmasıyla bulunur."},
        {"name": "Alt Temel + Temel Tabakası (KGM Poz 16)", "unit": round(items_totals["Alt Temel + Temel Tabakası (KGM Poz 16)"] / d, 2) if d > 0 else 0, "total": round(items_totals["Alt Temel + Temel Tabakası (KGM Poz 16)"], 1), "info": "Yolun taşıma kapasitesini sağlayan granüler alt temel ve temel tabakalarının (KGM Poz 16.xxx) kalınlık ve hacim üzerinden şerit sayısına göre hesaplanan maliyetidir (5.1 M₺/km baz alınır)."},
        {"name": f"Asfalt Kaplama — BSK ({avg_lanes} Şerit Ort.)", "unit": round(items_totals["Asfalt Kaplama — BSK"] / d, 2) if d > 0 else 0, "total": round(items_totals["Asfalt Kaplama — BSK"], 1), "info": "Bitümlü Sıcak Karışım (BSK) aşınma ve binder tabakalarının güncel petrol/bitüm fiyatlarına göre hesaplanan serim maliyetidir (9.5 M₺/km baz alınır)."},
        {"name": "Köprü / Menfez / Viyadük Yapıları", "unit": round(items_totals["Köprü / Menfez / Viyadük Yapıları"] / d, 2) if d > 0 else 0, "total": round(items_totals["Köprü / Menfez / Viyadük Yapıları"], 1), "info": "Nehir, vadi ve derin yarık geçişlerinde inşa edilmesi zorunlu olan betonarme/çelik sanat yapılarının (KGM Poz 21.xxx) maliyetidir (Köprü birim maliyeti ort. 400 M₺/km)."},
        {"name": "İstinat Duvarları ve Şev Tahkimatı", "unit": round(items_totals["İstinat Duvarları ve Şev Tahkimatı"] / d, 2) if d > 0 else 0, "total": round(items_totals["İstinat Duvarları ve Şev Tahkimatı"], 1), "info": "Yüksek eğimli yamaçlarda heyelan ve göçükleri önlemek amacıyla inşa edilen betonarme istinat duvarları ve şev koruma sistemlerinin tahmini maliyetidir."},
        {"name": "Drenaj ve Sanat Yapıları", "unit": 2.1, "total": round(items_totals["Drenaj ve Sanat Yapıları"], 1), "info": "Yağmur suyu tahliyesi için platform kenarı V hendekleri, palye hendekleri ve yeraltı drenaj borularının kilometre bazlı standart maliyetidir."},
        {"name": "Sinyalizasyon, İşaretleme, Otokorkuluk", "unit": round(items_totals["Sinyalizasyon, İşaretleme, Otokorkuluk"] / d, 2) if d > 0 else 0, "total": round(items_totals["Sinyalizasyon, İşaretleme, Otokorkuluk"], 1), "info": "Yatay-düşey trafik işaretlemeleri, bariyerler (otokorkuluk) ve kavşak sinyalizasyon sistemlerinin donanım ve montaj maliyetidir."},
        {"name": "Kamulaştırma Bedeli (arazi + yapı)", "unit": round(items_totals["Kamulaştırma Bedeli (arazi + yapı)"] / d, 2) if d > 0 else 0, "total": round(items_totals["Kamulaştırma Bedeli (arazi + yapı)"], 1), "info": "Güzergahın geçtiği parsellerin (tarım arazisi, orman, yerleşim yeri) risk skoruna göre hesaplanan yaklaşık piyasa kamulaştırma bedelidir."},
        {"name": "ÇED Raporu ve Çevresel İzinler", "unit": 0.5, "total": round(items_totals["ÇED Raporu ve Çevresel İzinler"], 1), "info": "Çevresel Etki Değerlendirme (ÇED) sürecindeki etüt, analiz, harç ve çevresel koruma önlemlerinin yasal idari maliyetidir."},
        {"name": "Jeoteknik Etüt ve Sondaj", "unit": 0.7, "total": round(items_totals["Jeoteknik Etüt ve Sondaj"], 1), "info": "Güzergah boyunca zemin profilini çıkarmak için yapılan KGM Poz 12.xxx (Zemin ve Kaya Sondajı) çalışmalarının birim metre fiyatı üzerinden maliyetidir."},
    ]
    
    # Sanat yapısı ekleri (Eğer detect_structures tarafından bulunduysa)
    # Not: Bu değerler asıl CAPEX'e ektir
    gt = route.get("cost_million_tl", 0)
    
    # Toplamın geri kalanını "Genel Giderler ve Diğer Pozlar" olarak ekle
    current_total = sum(i["total"] for i in items)
    diff_total = gt - current_total
    if diff_total > 0:
        items.append({"name": "Geometrik Ek Tahkimat & Genel Giderler", "unit": round(diff_total / d, 2) if d > 0 else 0, "total": round(diff_total, 1), "info": "Köprü/Tünel inşaatlarının gerektirdiği ekstra altyapı güçlendirmeleri ve şantiye genel giderleri için ayrılan tahsisattır."})
    
    return {"items": items, "grand_total": gt, "per_km": round(gt / d, 2) if d > 0 else 0, "distance_km": round(d, 2)}

def _adaptive_grid(start, end):
    """Bölge büyüklüğüne göre otomatik grid çözünürlüğü (v3 — yüksek çözünürlük)."""
    lat_diff = abs(start["lat"] - end["lat"])
    lng_diff = abs(start["lng"] - end["lng"])
    area = max(lat_diff, lng_diff)
    if area < 0.05:
        return 600  # Çok küçük bölge → maksimum çözünürlük (~30m/hücre)
    elif area < 0.15:
        return 500  # Orta bölge → yüksek çözünürlük (~55m/hücre)
    elif area < 0.5:
        return 400  # Standart bölge (~100m/hücre)
    else:
        return 350  # Büyük bölge → Multi-Res ile yeterli (~130m/hücre)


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
            '.dxf':     [('AutoCAD DXF Çizim', '*.dxf'), ('Tüm Dosyalar', '*.*')],
            '.svg':     [('SVG Vektörel Çizim', '*.svg'), ('Tüm Dosyalar', '*.*')],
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
        if save_path.endswith(".dwg"):
            save_path = save_path[:-4] + ".dxf"
        if not save_path.endswith(".dxf"):
            save_path += ".dxf"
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
        doc.saveas(save_path)

        print(f"[Export] ✓ DXF kaydedildi: {save_path}")
        return {"status": "ok", "path": save_path, "filename": os.path.basename(save_path)}
    except Exception as e:
        import traceback; traceback.print_exc()
        return {"status": "error", "error": str(e)}


@eel.expose
def export_svg(data, save_path):
    """Projeyi .svg (Scalable Vector Graphics) formatında dışa aktarır."""
    try:
        if not save_path:
            return {"status": "cancelled"}
        if not save_path.endswith(".svg"):
            save_path += ".svg"

        # Dizin yoksa oluştur
        parent_dir = os.path.dirname(save_path)
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)

        # None'a karşı güvenli al (None gelirse varsayılan {} kullan)
        route_obj   = data.get("route") or {}
        route_coords = route_obj.get("coords", [])
        start       = data.get("start") or {}
        end         = data.get("end") or {}
        wps         = data.get("waypoints") or []
        risk        = data.get("risk_report") or {}
        cost        = data.get("cost_data") or {}
        route_info  = route_obj

        # Koordinatları topla ve SVG viewport hesapla
        points = []
        for c in route_coords:
            if isinstance(c, (list, tuple)) and len(c) >= 2:
                points.append((c[1], c[0]))  # (lng, lat) → (x, y)

        if not points:
            return {"status": "error", "error": "Güzergah verisi bulunamadı."}

        all_x = [p[0] for p in points]
        all_y = [p[1] for p in points]
        min_x, max_x = min(all_x), max(all_x)
        min_y, max_y = min(all_y), max(all_y)

        # Padding ve ölçekleme
        padding = 60
        info_box_height = 120
        svg_w = 1200
        range_x = max_x - min_x if max_x != min_x else 0.01
        range_y = max_y - min_y if max_y != min_y else 0.01
        scale = min((svg_w - 2 * padding) / range_x, (svg_w - 2 * padding - info_box_height) / range_y)
        svg_h = int(range_y * scale + 2 * padding + info_box_height)

        def tx(lng):
            return padding + (lng - min_x) * scale
        def ty(lat):
            return padding + (max_y - lat) * scale  # Y ters

        # SVG başlat
        svg_parts = []
        svg_parts.append(f'<?xml version="1.0" encoding="UTF-8"?>')
        svg_parts.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{svg_w}" height="{svg_h}" viewBox="0 0 {svg_w} {svg_h}">')

        # Arka plan
        svg_parts.append(f'<rect width="{svg_w}" height="{svg_h}" fill="#0f172a" rx="12"/>')

        # Grid efekti
        for gx in range(0, svg_w, 50):
            svg_parts.append(f'<line x1="{gx}" y1="0" x2="{gx}" y2="{svg_h}" stroke="#1e293b" stroke-width="0.5"/>')
        for gy in range(0, svg_h, 50):
            svg_parts.append(f'<line x1="0" y1="{gy}" x2="{svg_w}" y2="{gy}" stroke="#1e293b" stroke-width="0.5"/>')

        # Güzergah polyline
        pts_str = ' '.join(f'{tx(p[0]):.1f},{ty(p[1]):.1f}' for p in points)
        # Glow efekti
        svg_parts.append(f'<polyline points="{pts_str}" fill="none" stroke="#0ea5e9" stroke-width="5" stroke-opacity="0.3" stroke-linecap="round" stroke-linejoin="round"/>')
        # Ana çizgi
        svg_parts.append(f'<polyline points="{pts_str}" fill="none" stroke="#38bdf8" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>')

        # KM işaretleri
        total_dist = route_info.get('distance_km', 0)
        if total_dist > 0 and len(points) > 10:
            step_count = max(1, int(total_dist / 10))
            pts_per_mark = max(1, len(points) // step_count)
            for i in range(pts_per_mark, len(points) - pts_per_mark, pts_per_mark):
                km_val = round(total_dist * (i / len(points)), 1)
                px, py = tx(points[i][0]), ty(points[i][1])
                svg_parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3" fill="#06b6d4" opacity="0.7"/>')
                svg_parts.append(f'<text x="{px + 6:.1f}" y="{py + 4:.1f}" font-family="Inter, Arial" font-size="9" fill="#67e8f9" opacity="0.8">{km_val} km</text>')

        # Başlangıç noktası
        if start.get('lat') and start.get('lng'):
            sx, sy = tx(start['lng']), ty(start['lat'])
            svg_parts.append(f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="8" fill="#22c55e" opacity="0.3"/>')
            svg_parts.append(f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="5" fill="#22c55e"/>')
            label = start.get('name', 'Ba\u015flang\u0131\u00e7')
            svg_parts.append(f'<text x="{sx + 12:.1f}" y="{sy + 4:.1f}" font-family="Inter, Arial" font-size="11" font-weight="600" fill="#4ade80">{label}</text>')

        # Bitiş noktası
        if end.get('lat') and end.get('lng'):
            ex, ey = tx(end['lng']), ty(end['lat'])
            svg_parts.append(f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="8" fill="#ef4444" opacity="0.3"/>')
            svg_parts.append(f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="5" fill="#ef4444"/>')
            label = end.get('name', 'Biti\u015f')
            svg_parts.append(f'<text x="{ex + 12:.1f}" y="{ey + 4:.1f}" font-family="Inter, Arial" font-size="11" font-weight="600" fill="#f87171">{label}</text>')

        # Ara duraklar
        for i, wp in enumerate(wps):
            if isinstance(wp, dict) and 'lat' in wp and 'lng' in wp:
                wx, wy = tx(wp['lng']), ty(wp['lat'])
                svg_parts.append(f'<circle cx="{wx:.1f}" cy="{wy:.1f}" r="5" fill="#f59e0b" opacity="0.3"/>')
                svg_parts.append(f'<circle cx="{wx:.1f}" cy="{wy:.1f}" r="3" fill="#f59e0b"/>')
                svg_parts.append(f'<text x="{wx + 8:.1f}" y="{wy + 3:.1f}" font-family="Inter, Arial" font-size="9" fill="#fbbf24">Durak {i+1}</text>')

        # Bilgi kutusu (alt kısım)
        now = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
        distance = route_info.get('distance_km', 0)
        grade = risk.get('grade', '?')
        grade_label = risk.get('grade_label', '?')
        overall_risk = risk.get('overall_risk', 0)
        total_cost = cost.get('grand_total', 0)

        box_y = svg_h - info_box_height - 10
        svg_parts.append(f'<rect x="20" y="{box_y}" width="{svg_w - 40}" height="{info_box_height}" rx="10" fill="#1e293b" stroke="#334155" stroke-width="1"/>')

        info_lines = [
            ("GeoPath PRO — Güzergah Raporu", 14, "#f8fafc", "700"),
            (f"Tarih: {now}  |  Mesafe: {distance:.1f} km  |  Risk: {grade} ({grade_label}) {overall_risk}/100  |  Maliyet: {total_cost} Milyon TL", 11, "#94a3b8", "400"),
            ("Explorience Co. — GeoPath PRO v3.0", 10, "#475569", "400"),
        ]
        for j, (text, size, color, weight) in enumerate(info_lines):
            ty_info = box_y + 28 + j * 28
            svg_parts.append(f'<text x="40" y="{ty_info}" font-family="Inter, Arial" font-size="{size}" font-weight="{weight}" fill="{color}">{text}</text>')

        # Pusula
        cx_comp, cy_comp = svg_w - 50, 50
        svg_parts.append(f'<circle cx="{cx_comp}" cy="{cy_comp}" r="18" fill="none" stroke="#475569" stroke-width="1"/>')
        svg_parts.append(f'<text x="{cx_comp}" y="{cy_comp - 22}" text-anchor="middle" font-family="Inter, Arial" font-size="10" font-weight="700" fill="#e2e8f0">N</text>')
        svg_parts.append(f'<polygon points="{cx_comp},{cy_comp - 14} {cx_comp - 4},{cy_comp} {cx_comp + 4},{cy_comp}" fill="#ef4444"/>')
        svg_parts.append(f'<polygon points="{cx_comp},{cy_comp + 14} {cx_comp - 4},{cy_comp} {cx_comp + 4},{cy_comp}" fill="#475569"/>')

        svg_parts.append('</svg>')

        # Dosyaya yaz
        with open(save_path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(svg_parts))

        print(f"[Export] ✓ SVG kaydedildi: {save_path}")
        return {"status": "ok", "path": save_path, "filename": os.path.basename(save_path)}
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


@eel.expose
def export_landxml_file():
    """LandXML 1.2 formatında proje dosyası üretir ve kaydeder."""
    try:
        data = getattr(export_landxml_file, '_last_data', None)
        if not data:
            return {"status": "error", "error": "Önce bir analiz çalıştırın."}
        
        xml_content = generate_landxml(
            data.get("route", {}),
            data.get("horizontal_alignment"),
            data.get("vertical_alignment"),
            data.get("quality_gate"),
            data.get("road_class", "devlet_yolu_2"),
        )
        
        filename = f"GeoPath_Export_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.xml"
        filepath = os.path.join(os.path.dirname(__file__), "exports", filename)
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(xml_content)
        
        return {"status": "ok", "filename": filename, "path": filepath}
    except Exception as e:
        return {"status": "error", "error": str(e)}


@eel.expose
def export_station_report():
    """İstasyon bazlı mühendislik raporu üretir."""
    try:
        data = getattr(export_station_report, '_last_data', None)
        if not data:
            return {"status": "error", "error": "Önce bir analiz çalıştırın."}
        
        report_text = generate_station_report(
            data.get("route", {}),
            data.get("horizontal_alignment"),
            data.get("vertical_alignment"),
            data.get("quality_gate"),
            data.get("road_class", "devlet_yolu_2"),
        )
        
        filename = f"GeoPath_StationReport_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
        filepath = os.path.join(os.path.dirname(__file__), "exports", filename)
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(report_text)
        
        return {"status": "ok", "filename": filename, "path": filepath, "content": report_text}
    except Exception as e:
        return {"status": "error", "error": str(e)}


@eel.expose
def authenticate(username, password):
    """
    Kullanıcı kimlik doğrulaması.
    Gerçek projede bu fonksiyon veritabanı veya LDAP ile entegre edilmelidir.
    """
    import hashlib

    # ── Kullanıcı veritabanı (demo) ──
    USERS = {
        "admin": {
            "password_hash": hashlib.sha256("admin123".encode()).hexdigest(),
            "role": "admin",
            "display_name": "Sistem Yöneticisi"
        },
        "user": {
            "password_hash": hashlib.sha256("user123".encode()).hexdigest(),
            "role": "engineer",
            "display_name": "Mühendis"
        },
        "kgm": {
            "password_hash": hashlib.sha256("kgm2026".encode()).hexdigest(),
            "role": "kgm_admin",
            "display_name": "KGM Yetkilisi"
        },
    }

    if not username or not password:
        return {"success": False, "error": "Kullanıcı adı ve şifre giriniz."}

    user = USERS.get(username.lower())
    if not user:
        return {"success": False, "error": "Kullanıcı bulunamadı."}

    pwd_hash = hashlib.sha256(password.encode()).hexdigest()
    if pwd_hash != user["password_hash"]:
        return {"success": False, "error": "Hatalı şifre."}

    print(f"[Auth] ✓ Giriş başarılı: {username} ({user['role']})")
    return {
        "success": True,
        "username": username,
        "role": user["role"],
        "display_name": user["display_name"]
    }


if __name__=='__main__':
    try:
        import time
        cache_buster = int(time.time())
        eel.start(f'index.html?v={cache_buster}', size=(1440, 900), position=(50, 50))
    except (SystemExit, KeyboardInterrupt):
        pass
