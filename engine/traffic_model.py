"""
GeoPath Engine — Trafik Akım Modeli ve Kapasite Analizi
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Kaynak: KGM 2022 Karayolu Tasarım El Kitabı — Bölüm 2 (Sayfa 15-19)

Temel Değişkenler:
  q = u × k   (Hacim = Hız × Yoğunluk)
  YOGT = Toplam Yıllık Trafik / 365
  K-Faktörü = Tasarım Saatlik Hacmi (30. en yüksek saat) / YOGT

Hız Türleri:
  - Seyahat Hızı: Toplam süre (bekleme dahil) / mesafe
  - Seyir Hızı: Sadece hareket süresi / mesafe
  - İşletme Hızı (V85): Araçların %85'inin altında kaldığı hız
  - Tasarım Hızı: V85'e eşit veya büyük olmalıdır

Alt Modüller:
  1. Trafik Akımı Temel Bağıntıları (q, u, k)
  2. YOGT ve K-Faktörü Hesaplama
  3. Hizmet Seviyesi (LOS) Analizi
  4. Kapasite Analizi
  5. Hız Profili Tahmini
"""

import math


# ═══════════════════════════════════════════════════════════
# 1. TRAFİK AKIM TEMELLERİ
# ═══════════════════════════════════════════════════════════

# Greenshields Modeli Parametreleri (Hız-Yoğunluk İlişkisi)
# u = u_f × (1 - k/k_j)
# u_f: Serbest akım hızı (km/h)
# k_j: Tıkanıklık yoğunluğu (araç/km)

def traffic_flow_basic(speed_kmh, density_veh_per_km):
    """
    Temel trafik akım bağıntısı: q = u × k
    
    Parameters
    ----------
    speed_kmh : float — Akım hızı (km/h)
    density_veh_per_km : float — Yoğunluk (araç/km)
    
    Returns
    -------
    float : Hacim (araç/saat)
    """
    return speed_kmh * density_veh_per_km


def greenshields_speed(free_flow_speed, density, jam_density):
    """
    Greenshields Doğrusal Hız-Yoğunluk Modeli.
    u = u_f × (1 - k / k_j)
    
    Parameters
    ----------
    free_flow_speed : float — Serbest akım hızı u_f (km/h)
    density : float — Mevcut yoğunluk k (araç/km)
    jam_density : float — Tıkanıklık yoğunluğu k_j (araç/km)
    
    Returns
    -------
    float : Tahmini hız (km/h)
    """
    if jam_density <= 0:
        return 0
    ratio = min(1.0, max(0.0, density / jam_density))
    return free_flow_speed * (1.0 - ratio)


def greenshields_capacity(free_flow_speed, jam_density):
    """
    Greenshields modeline göre maksimum kapasite.
    q_max = u_f × k_j / 4
    Kapasite, hız-yoğunluk eğrisinin tepe noktasındaki hacimdir.
    """
    return free_flow_speed * jam_density / 4.0


# ═══════════════════════════════════════════════════════════
# 2. YOGT VE K-FAKTÖRÜ
# ═══════════════════════════════════════════════════════════

# K-Faktörü Referans Aralıkları (KGM 2022 Tablo 2-2)
K_FACTOR_RANGES = {
    "kent_disi":     {"min": 0.09, "max": 0.16, "default": 0.12,
                      "label": "Kent Dışı Yollar"},
    "rekreasyon":    {"min": 0.15, "max": 0.21, "default": 0.18,
                      "label": "Rekreasyon / Turizm Yolları"},
    "kentsel":       {"min": 0.07, "max": 0.12, "default": 0.09,
                      "label": "Kentsel Yollar"},
}


def calculate_yogt(total_annual_volume):
    """
    YOGT (Yıllık Ortalama Günlük Trafik) hesabı.
    YOGT = Toplam yıllık trafik hacmi / 365
    """
    return round(total_annual_volume / 365.0)


def calculate_design_hourly_volume(yogt, k_factor=0.12):
    """
    Tasarım Saatlik Hacmi (DHV) hesabı.
    DHV = YOGT × K
    K: Yılın en yüksek 30. saatinin YOGT'ye oranı.
    
    Kent dışı yollarda K tipik olarak %9-%16,
    rekreasyon/turizm yollarında %15-%21 arasıdır.
    """
    return round(yogt * k_factor)


def estimate_k_factor(road_type="kent_disi"):
    """Yol tipine göre varsayılan K-Faktörü döndürür."""
    info = K_FACTOR_RANGES.get(road_type, K_FACTOR_RANGES["kent_disi"])
    return info["default"]


# ═══════════════════════════════════════════════════════════
# 3. HIZ TÜRLERİ
# ═══════════════════════════════════════════════════════════

def travel_speed(distance_km, total_time_hours):
    """
    Seyahat Hızı (km/h).
    Tüm bekleme ve duraklamalar dahil toplam süreye bölünür.
    """
    if total_time_hours <= 0:
        return 0
    return round(distance_km / total_time_hours, 1)


def running_speed(distance_km, running_time_hours):
    """
    Seyir Hızı (km/h).
    Sadece aracın hareket halinde olduğu süreye bölünür.
    """
    if running_time_hours <= 0:
        return 0
    return round(distance_km / running_time_hours, 1)


def operating_speed_v85(speed_samples):
    """
    İşletme Hızı V85 (km/h).
    Serbest akım koşullarında araçların %85'inin altında kaldığı hız.
    
    Parameters
    ----------
    speed_samples : list[float] — Ölçülen hız örnekleri
    
    Returns
    -------
    float : V85 hız değeri
    """
    if not speed_samples:
        return 0
    sorted_speeds = sorted(speed_samples)
    index = int(len(sorted_speeds) * 0.85)
    return sorted_speeds[min(index, len(sorted_speeds) - 1)]


def validate_design_speed(design_speed, v85):
    """
    Tasarım hızının işletme hızına (V85) uygunluğunu kontrol eder.
    KGM 2022: Tasarım hızı ≥ V85 olmalıdır.
    """
    is_valid = design_speed >= v85
    return {
        "valid": is_valid,
        "design_speed": design_speed,
        "v85": v85,
        "gap": round(design_speed - v85, 1),
        "message": f"Tasarım hızı ({design_speed} km/h) {'≥' if is_valid else '<'} "
                   f"İşletme hızı V85 ({v85} km/h) — "
                   f"{'UYGUN ✓' if is_valid else 'UYGUN DEĞİL ✗ — Tasarım hızı artırılmalıdır'}",
    }


# ═══════════════════════════════════════════════════════════
# 4. ARAZİYE GÖRE TASARIM HIZI STANDARTLARI
# ═══════════════════════════════════════════════════════════

# KGM 2022 Tablo 2-3: Arazi sınıfına göre tasarım hızları (km/h)
TERRAIN_SPEED_TABLE = {
    # road_class: {terrain_type: design_speed}
    "otoyol": {
        "duz": 120, "onduleli": 110, "daglik": 100,
    },
    "devlet_yolu_1": {
        "duz": 110, "onduleli": 90, "daglik": 80,
    },
    "devlet_yolu_2": {
        "duz": 80, "onduleli": 70, "daglik": 60,
    },
    "il_yolu": {
        "duz": 70, "onduleli": 60, "daglik": 50,
    },
}


def get_design_speed_by_terrain(road_class, terrain_type="duz"):
    """
    Arazi sınıfına göre tasarım hızını döndürür.
    
    terrain_type: 'duz', 'onduleli', 'daglik'
    """
    class_speeds = TERRAIN_SPEED_TABLE.get(road_class, TERRAIN_SPEED_TABLE["devlet_yolu_2"])
    return class_speeds.get(terrain_type, class_speeds.get("duz", 80))


def estimate_terrain_type(avg_grade_pct):
    """
    Ortalama eğim yüzdesinden arazi tipini tahmin eder.
    """
    if avg_grade_pct <= 2.0:
        return "duz"
    elif avg_grade_pct <= 5.0:
        return "onduleli"
    else:
        return "daglik"


# ═══════════════════════════════════════════════════════════
# 5. HİZMET SEVİYESİ (LOS) — GELİŞTİRİLMİŞ MODEL
# ═══════════════════════════════════════════════════════════

# Yol sınıfı başına şerit kapasiteleri (araç/saat/şerit)
LANE_CAPACITY = {
    "otoyol": 2200,
    "devlet_yolu_1": 1800,
    "devlet_yolu_2": 1400,
    "il_yolu": 1000,
}

# İdeal Yol Koşulları — Kapasitenin en yüksek olduğu durum (KGM 2022 Sayfa 29)
IDEAL_ROAD_CONDITIONS = {
    "min_lane_width_m": 3.60,       # Min şerit genişliği
    "min_shoulder_width_m": 1.80,   # Min banket genişliği
    "heavy_vehicle_pct": 0,         # Sadece otomobil (ağır taşıt yok)
    "terrain": "duz",               # Tamamen düz arazi
    "traffic_control": False,       # Trafik kontrol engeli yok
    "note": "İdeal kapasite sadece bu koşulların tamamı sağlandığında geçerlidir.",
}

# Bölünmüş Yollarda Yoğunluk Bazlı LOS Eşik Değerleri (oto/km/şerit)
# KGM 2022 Sayfa 30
DENSITY_LOS_THRESHOLDS = {
    "A": {"max_density": 7,   "label": "Serbest Akım — Sürücüler manevra yapmakta tamamen özgür"},
    "B": {"max_density": 11,  "label": "Karalı Akım — Serbest hız, düşük yoğunluk"},
    "C": {"max_density": 16,  "label": "Karalı Akım — Manevra serbestliği azalıyor"},
    "D": {"max_density": 22,  "label": "Yüksek Yoğunluklu Karalı Akım — Hız düşüşü belirgin"},
    "E": {"max_density": 28,  "label": "Kapasitede — Kararsız akım, küçük olaylar tıkanıklık yaratır"},
    "F": {"max_density": 999, "label": "Tıkanıklık — Dur-kalk, talep kapasiteyi aşıyor"},
}

# Tasarım LOS Önerileri (KGM 2022 Sayfa 30)
# Kent dışı 1. Sınıf bölünmüş yollarda:
#   Düz arazi → LOS B hedeflenmelidir
#   Dağlık arazi → LOS C hedeflenmelidir
DESIGN_LOS_TARGETS = {
    "otoyol": {"duz": "B", "onduleli": "B", "daglik": "C"},
    "devlet_yolu_1": {"duz": "B", "onduleli": "C", "daglik": "C"},
    "devlet_yolu_2": {"duz": "C", "onduleli": "C", "daglik": "D"},
    "il_yolu": {"duz": "C", "onduleli": "D", "daglik": "D"},
}


def calculate_los_detailed(aadt, road_class, lanes=2, k_factor=0.12,
                           directional_split=0.60, peak_hour_factor=0.92,
                           heavy_vehicle_pct=15):
    """
    Geliştirilmiş Hizmet Seviyesi (LOS) analizi.
    
    Pipeline:
      1. YOGT → DHV (K-Faktörü ile)
      2. DHV → Yönlü Hacim (D-Faktörü ile)
      3. Ağır taşıt düzeltmesi (PCE — Passenger Car Equivalent)
      4. PHF (Peak Hour Factor) düzeltmesi
      5. v/c oranı hesabı → LOS sınıflandırması
    
    Returns
    -------
    dict: {los, vc_ratio, dhv, directional_volume, adjusted_volume, 
           capacity, summary}
    """
    if isinstance(lanes, list):
        lanes = int(max(lanes)) if lanes else 2
    else:
        lanes = int(lanes)
    # 1. Tasarım Saatlik Hacmi
    dhv = aadt * k_factor
    
    # 2. Yönlü hacim (genellikle %55-%70 ana yön payı)
    directional_volume = dhv * directional_split
    
    # 3. Ağır taşıt düzeltmesi (PCE = 1.5 ortalama)
    pce = 1.0 + (heavy_vehicle_pct / 100.0) * 0.5
    adjusted_volume = directional_volume * pce
    
    # 4. PHF düzeltmesi
    design_volume = adjusted_volume / peak_hour_factor
    
    # 5. Kapasite ve v/c
    cap_per_lane = LANE_CAPACITY.get(road_class, 1400)
    # Bölünmüş yollarda her yön ayrı, bölünmemişte toplam
    if road_class in ("otoyol", "devlet_yolu_1"):
        # Bölünmüş — her yöndeki şerit sayısı
        directional_lanes = max(1, lanes // 2)
    else:
        # Bölünmemiş — toplam şerit karşı yön dahil
        directional_lanes = max(1, lanes // 2)
    
    total_capacity = cap_per_lane * directional_lanes
    vc_ratio = design_volume / total_capacity if total_capacity > 0 else 999
    
    # LOS Sınıflandırması — Çift yöntem: v/c oranı + yoğunluk bazlı
    # Yoğunluk hesabı: d = DHV_directional / (speed * lanes)
    estimated_speed = cap_per_lane * 0.06  # Yaklaşık akım hızı (km/h)
    if estimated_speed > 0 and directional_lanes > 0:
        density_per_lane_km = design_volume / (estimated_speed * directional_lanes)
    else:
        density_per_lane_km = 0
    
    # Yoğunluk bazlı LOS (bölünmüş yollar — oto/km/şerit)
    density_los = "F"
    density_label = DENSITY_LOS_THRESHOLDS["F"]["label"]
    for grade_key in ["A", "B", "C", "D", "E"]:
        if density_per_lane_km <= DENSITY_LOS_THRESHOLDS[grade_key]["max_density"]:
            density_los = grade_key
            density_label = DENSITY_LOS_THRESHOLDS[grade_key]["label"]
            break
    
    # v/c bazlı LOS (genel)
    if vc_ratio <= 0.35:
        vc_los = "A"
    elif vc_ratio <= 0.54:
        vc_los = "B"
    elif vc_ratio <= 0.77:
        vc_los = "C"
    elif vc_ratio <= 0.93:
        vc_los = "D"
    elif vc_ratio <= 1.0:
        vc_los = "E"
    else:
        vc_los = "F"
    
    # Bölünmüş yollarda yoğunluk bazlı, diğerlerinde v/c bazlı kullan
    if road_class in ("otoyol", "devlet_yolu_1"):
        los = density_los
        label = density_label
        los_method = "density"
    else:
        los = vc_los
        label = DENSITY_LOS_THRESHOLDS.get(vc_los, DENSITY_LOS_THRESHOLDS["F"])["label"]
        los_method = "vc_ratio"
    
    return {
        "los": los,
        "los_label": label,
        "los_method": los_method,
        "vc_ratio": round(vc_ratio, 3),
        "density_per_lane_km": round(density_per_lane_km, 1),
        "density_los": density_los,
        "vc_los": vc_los,
        "aadt": aadt,
        "dhv": round(dhv),
        "directional_volume": round(directional_volume),
        "pce_factor": round(pce, 2),
        "adjusted_volume": round(adjusted_volume),
        "design_volume": round(design_volume),
        "capacity_per_lane": cap_per_lane,
        "total_directional_capacity": total_capacity,
        "k_factor": k_factor,
        "directional_split": directional_split,
        "heavy_vehicle_pct": heavy_vehicle_pct,
        "ideal_conditions": IDEAL_ROAD_CONDITIONS,
        "summary": f"Hizmet Seviyesi {los} ({los_method}) — "
                   f"v/c = {vc_ratio:.2f} | "
                   f"Yoğunluk = {round(density_per_lane_km, 1)} oto/km/şerit | "
                   f"DHV = {round(dhv)} araç/saat | {label}",
    }


# ═══════════════════════════════════════════════════════════
# 6. ANA ANALİZ FONKSİYONU
# ═══════════════════════════════════════════════════════════

def analyze_traffic_demand(route, layers, bounds, gs, start, end,
                           road_class, lanes=2, aadt=None):
    """
    Trafik talep ve kapasite analizi.
    
    Güzergah verileri ve yol sınıfına göre:
      - YOGT projeksiyonu
      - K-Faktörü tahmini
      - Hizmet Seviyesi (LOS) analizi
      - Trafik akım profili
      - Hız-Hacim-Yoğunluk bağıntıları
    
    Returns
    -------
    dict: {yogt, dhv, los, speed_profile, flow_model, summary}
    """
    distance_km = route.get("distance_km", 1)
    max_slope_pct = route.get("max_slope_pct", 0)
    
    # AADT tahmin (verilmemişse popülasyon bazlı kaba tahmin)
    if aadt is None:
        aadt = 5000  # Varsayılan
    
    # Arazi tipi tahmini
    terrain = estimate_terrain_type(max_slope_pct)
    design_speed = get_design_speed_by_terrain(road_class, terrain)
    
    # K-Faktörü
    k_factor = estimate_k_factor("kent_disi")
    dhv = calculate_design_hourly_volume(aadt, k_factor)
    
    # Hizmet Seviyesi (Geliştirilmiş)
    los_result = calculate_los_detailed(
        aadt=aadt,
        road_class=road_class,
        lanes=lanes,
        k_factor=k_factor,
    )
    
    # Greenshields Trafik Akım Modeli
    free_flow = design_speed
    jam_density = 160  # araç/km (tipik tıkanıklık yoğunluğu)
    capacity = greenshields_capacity(free_flow, jam_density)
    
    # Akım profili oluştur (yoğunluğa göre)
    flow_profile = []
    for density_pct in range(0, 101, 5):
        k = jam_density * density_pct / 100
        u = greenshields_speed(free_flow, k, jam_density)
        q = traffic_flow_basic(u, k)
        flow_profile.append({
            "density_pct": density_pct,
            "density_veh_km": round(k, 1),
            "speed_kmh": round(u, 1),
            "flow_veh_h": round(q, 0),
        })
    
    return {
        "aadt": aadt,
        "yogt": aadt,
        "dhv": dhv,
        "k_factor": k_factor,
        "terrain_type": terrain,
        "terrain_label": {"duz": "Düz", "onduleli": "Ondüleli", "daglik": "Dağlık"}.get(terrain),
        "design_speed_kmh": design_speed,
        "los": los_result,
        "flow_model": {
            "free_flow_speed": free_flow,
            "jam_density": jam_density,
            "capacity_veh_h": round(capacity),
            "formula": "q = u × k (Hacim = Hız × Yoğunluk)",
            "profile": flow_profile,
        },
        "lanes": lanes,
        "road_class": road_class,
        "distance_km": distance_km,
        "summary": f"{lanes} şeritli {road_class} — YOGT: {aadt} araç/gün | "
                   f"DHV: {dhv} araç/saat | "
                   f"LOS: {los_result['los']} ({los_result['los_label']}) | "
                   f"Tasarım hızı: {design_speed} km/h ({terrain})",
    }
