"""
GeoPath Engine — Yaşam Döngü Maliyet Analizi (YDMA / LCCA)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Kaynak: KGM Strateji Geliştirme Dairesi Bşk. + AASHTO LCCA Guideline
Alt sistemler:
  1. Net Bugünkü Değer (NBD) hesabı
  2. Yıllık Eşdeğer Maliyet (EAC)
  3. Taşıt İşletme Giderleri (TİG)
  4. 20 yıllık Senaryo simülasyonu (What-if)
  5. KGM Bütçe entegrasyonu (2024-2028 OVP)
"""

import math
from datetime import datetime


# ═══════════════════════════════════════════════════════════
# KGM 2024-2028 BÜTÇE VERİLERİ (OVP Bazlı)
# ═══════════════════════════════════════════════════════════

KGM_BUDGET = {
    2024: {"total_billion_tl": 267.0, "maintenance_pct": 22},
    2025: {"total_billion_tl": 324.0, "maintenance_pct": 23},
    2026: {"total_billion_tl": 380.0, "maintenance_pct": 24},
    2027: {"total_billion_tl": 440.0, "maintenance_pct": 25},
    2028: {"total_billion_tl": 501.0, "maintenance_pct": 25},
}

# TÜFE hedef artış oranları
INFLATION_TARGETS = {2024: 0.33, 2025: 0.25, 2026: 0.18, 2027: 0.14, 2028: 0.10}
DEFAULT_DISCOUNT_RATE = 0.08  # % (Reel iskonto oranı)

# AASHTO / Literatür Karayolu Kullanıcı Maliyetleri (TL / araç-km - 2026 Projeksiyonu)
# %X Yakıt, %Y Zaman, %Z Amortisman dengesini tasarım hızına (Design Speed) ve yol sınıfına göre ayarlar
AASHTO_USER_COSTS = {
    # Otoyol (120 km/h) — Aerodinamik drag nedeniyle yakıt tüketimi ortanın hafif üzeri, ancak zaman maliyeti MİNİMUM.
    "motorway": {"fuel": 6.8, "tire": 0.5, "maintenance": 0.7, "time_cost": 5.0, "depreciation": 1.3}, # 2026 Adjusted
    
    # Devlet Yolu (90-110 km/h) — Yakıt sarfiyatı (km başına) optimum noktada, zaman maliyeti makul. (Optimum TİG noktası)
    "primary": {"fuel": 5.7, "tire": 0.7, "maintenance": 0.8, "time_cost": 7.5, "depreciation": 1.7},
    
    # İl Yolu (70 km/h) — Hız kesiciler, dur-kalk, virajlar nedeniyle zaman maliyeti yüksek, yakıt artar.
    "secondary": {"fuel": 7.5, "tire": 1.0, "maintenance": 1.3, "time_cost": 11.3, "depreciation": 2.2},
    
    # Tali Yol / Dağ Geçidi (40-50 km/h) — Vites küçültme, yavaş tırmanma, en yüksek zaman kaybı, en yüksek motor aşınması.
    "tertiary": {"fuel": 9.6, "tire": 1.7, "maintenance": 2.0, "time_cost": 17.5, "depreciation": 3.0},
}


def calculate_lcca(route, construction_data=None, analysis_period_years=20, discount_rate=None, detailed_params=None):
    """
    Yaşam Döngü Maliyet Analizi (YDMA).
    
    Parameters
    ----------
    route : dict — Rota analiz sonuçları
    construction_data : dict — İnşaat modülü verileri (opsiyonel)
    analysis_period_years : int — Analiz periyodu (varsayılan 20)
    discount_rate : float — Reel iskonto oranı (varsayılan %8)
    detailed_params : dict — UI'dan gelen detaylı analiz parametreleri
    
    Returns
    -------
    dict: {npv, eac, cost_breakdown, yearly_projection, scenarios, tig}
    """
    if discount_rate is None:
        discount_rate = DEFAULT_DISCOUNT_RATE
    
    distance_km = route.get("distance_km", 1)
    cost_million_tl = route.get("cost_million_tl", 0)
    risk_score = route.get("risk_score", 0)
    
    # ── 1. İLK YATIRIM MALİYETİ ──
    initial_cost = cost_million_tl  # Milyon TL
    
    # ── 2. BAKIM-ONARIM MALİYETLERİ ──
    # Risk'e göre yıllık bakım maliyeti tahmini (KGM 2026 birim fiyatları bazında)
    annual_routine = distance_km * 0.42  # Rutin bakım: ~420K TL/km/yıl
    annual_periodic = distance_km * 0.13  # Periyodik bakım: ~130K TL/km/yıl
    
    # Risk çarpanı
    risk_factor = 1.0 + (risk_score / 100) * 0.6
    annual_routine *= risk_factor
    annual_periodic *= risk_factor
    
    # Rehabilitasyon maliyetleri (her 7 yılda bir)
    rehab_cost = distance_km * 5.8  # ~5.8M TL/km (2026 birim fiyat)
    
    # ── 3. TAŞIT İŞLETME GİDERLERİ (TİG) — AASHTO MODELİ ──
    # Rotanın zorluğuna (risk ve eğim) göre potansiyel yol standardı (hız profili) tahmini
    if risk_score < 25:
        target_class = "motorway"   # Düz ova, sıfır risk -> Otoyol (Min Zaman Maliyeti)
    elif risk_score < 50:
        target_class = "primary"    # Standart devlet yolu (Optimum VOC durumu)
    elif risk_score < 75:
        target_class = "secondary"  # Biraz virajlı, engebeli (Yüksek yakıt, düşük hız)
    else:
        target_class = "tertiary"   # Dik dağ geçidi (Ağır amortisman ve çok yüksek zaman kaybı)
        
    voc = AASHTO_USER_COSTS[target_class]
    
    # KGM AADT (Yıllık Ortalama Günlük Trafik) Entegrasyonu
    avg_aadt = 5000
    if detailed_params and "aadt" in detailed_params:
        avg_aadt = detailed_params["aadt"]

    annual_vkm = avg_aadt * 365 * distance_km  # Yıllık toplam araç-km
    
    tig_per_year = {
        "fuel": round(annual_vkm * voc["fuel"] / 1e6, 2),
        "tire": round(annual_vkm * voc["tire"] / 1e6, 2),
        "maintenance": round(annual_vkm * voc["maintenance"] / 1e6, 2),
        "time_cost": round(annual_vkm * voc["time_cost"] / 1e6, 2),
        "depreciation": round(annual_vkm * voc["depreciation"] / 1e6, 2),
    }
    annual_tig_total = sum(tig_per_year.values())
    
    # ── 4. NET BUGÜNKÜ DEĞER (NBD) HESABI ──
    yearly_costs = []
    npv_total = initial_cost  # İlk yatırım zaten yıl 0
    
    for year in range(1, analysis_period_years + 1):
        yearly = annual_routine + annual_periodic
        
        # Rehabilitasyon yılları
        if year % 7 == 0:
            yearly += rehab_cost
        
        # Enflasyon ayarlı maliyet
        inflation = 1.0
        for y in range(year):
            yr = datetime.now().year + y
            inf_rate = INFLATION_TARGETS.get(yr, 0.10)
            inflation *= (1 + inf_rate)
        
        nominal_cost = yearly * inflation
        
        # Bugünkü değere indirgeme
        pv_factor = 1 / (1 + discount_rate) ** year
        pv_cost = nominal_cost * pv_factor
        pv_tig = annual_tig_total * inflation * pv_factor
        
        npv_total += pv_cost
        
        yearly_costs.append({
            "year": year,
            "calendar_year": datetime.now().year + year,
            "routine_m": round(annual_routine * inflation, 2),
            "periodic_m": round(annual_periodic * inflation, 2),
            "rehab_m": round(rehab_cost * inflation, 2) if year % 7 == 0 else 0,
            "total_nominal_m": round(nominal_cost, 2),
            "pv_cost_m": round(pv_cost, 2),
            "tig_m": round(annual_tig_total * inflation, 2),
            "pv_tig_m": round(pv_tig, 2),
        })
    
    npv_total = round(npv_total, 2)
    
    # ── 5. YILLIK EŞDEĞER MALİYET (EAC) ──
    if discount_rate > 0:
        annuity_factor = (discount_rate * (1 + discount_rate) ** analysis_period_years) / \
                         ((1 + discount_rate) ** analysis_period_years - 1)
    else:
        annuity_factor = 1 / analysis_period_years
    eac = round(npv_total * annuity_factor, 2)
    
    # ── 6. SENARYO KARŞILAŞTIRMA (What-if) ──
    scenarios = _generate_scenarios(route, analysis_period_years, discount_rate)
    
    return {
        "npv_million_tl": npv_total,
        "eac_million_tl": eac,
        "initial_cost_million_tl": initial_cost,
        "analysis_period_years": analysis_period_years,
        "discount_rate_pct": round(discount_rate * 100, 1),
        "cost_breakdown": {
            "initial": initial_cost,
            "routine_annual": round(annual_routine, 2),
            "periodic_annual": round(annual_periodic, 2),
            "rehab_per_cycle": round(rehab_cost, 2),
            "tig_annual": round(annual_tig_total, 2),
        },
        "tig_components": tig_per_year,
        "yearly_projection": yearly_costs,
        "scenarios": scenarios,
        "summary": f"Toplam yaşam döngü maliyeti (NBD): {npv_total} M₺ | "
                   f"Yıllık eşdeğer: {eac} M₺ | "
                   f"İlk yatırım payı: %{round(initial_cost / npv_total * 100, 1) if npv_total > 0 else 0}",
    }


def _generate_scenarios(route, period, discount_rate):
    """What-if senaryo üretici."""
    base_cost = route.get("cost_million_tl", 0)
    distance = route.get("distance_km", 1)
    
    scenarios = [
        {
            "name": "Erken Müdahale (Koruyucu Bakım)",
            "icon": "🟢",
            "description": "Her 3 yılda bir koruyucu bakım yapılması durumu",
            "initial_multiplier": 1.05,
            "annual_multiplier": 0.7,
            "rehab_interval": 10,
            "npv_factor": 0.82,
        },
        {
            "name": "Standart Bakım (Mevcut)",
            "icon": "🟡",
            "description": "KGM standart bakım programına göre",
            "initial_multiplier": 1.0,
            "annual_multiplier": 1.0,
            "rehab_interval": 7,
            "npv_factor": 1.0,
        },
        {
            "name": "Ertelenmiş Bakım",
            "icon": "🔴",
            "description": "Bakım %30 ertelenirse — bütçe kısıtı senaryosu",
            "initial_multiplier": 0.95,
            "annual_multiplier": 1.5,
            "rehab_interval": 5,
            "npv_factor": 1.35,
        },
    ]
    
    for s in scenarios:
        s["npv_million_tl"] = round(base_cost * (1 + period * 0.08) * s["npv_factor"], 1)
        s["savings_vs_deferred"] = round(
            scenarios[-1]["npv_factor"] * base_cost * (1 + period * 0.08)
            - s["npv_factor"] * base_cost * (1 + period * 0.08), 1
        ) if s["name"] != "Ertelenmiş Bakım" else 0
    
    return scenarios


def budget_impact_analysis(route, year=2025):
    """
    Proje maliyetinin KGM yıllık bütçesine etkisi.
    """
    budget = KGM_BUDGET.get(year, KGM_BUDGET[2025])
    cost = route.get("cost_million_tl", 0)
    total_budget_m = budget["total_billion_tl"] * 1000
    maintenance_budget_m = total_budget_m * budget["maintenance_pct"] / 100
    
    return {
        "year": year,
        "total_budget_billion": budget["total_billion_tl"],
        "maintenance_budget_billion": round(maintenance_budget_m / 1000, 2),
        "project_cost_m": cost,
        "budget_impact_pct": round(cost / total_budget_m * 100, 4),
        "maintenance_impact_pct": round(cost / maintenance_budget_m * 100, 3),
        "summary": f"{year} bütçesinin %{round(cost / total_budget_m * 100, 3)}'ine karşılık gelir.",
    }



def calculate_cell_lcca(grade, is_on_road, is_diagonal, risk_score, 
                        cell_size_m, road_class="devlet_yolu_2", 
                        strategy_mode="brownfield", aadt=5000, 
                        hydro_score=0.0, restricted_score=0.0,
                        settlement_score=0.0):
    """
    KGM / AASHTO Standartlarına göre 1 hücrenin (Milyon TL) Yaşam Döngüsü NBD'si.
    Bu fonksiyon hem Pathfinder hem de Karar Destek modülleri için TEK DOĞRULUK KAYNAĞIDIR.
    
    Maliyet Kalemleri (yapay ceza yoktur):
      OPEX:  AASHTO VOC — yakıt, lastik, amortisman, zaman (yol sınıfına göre)
      CAPEX: KGM 2026 Birim Fiyat Cetveli
        - Rehabilitasyon:     5.8 M₺/km (Poz 04.xxx)
        - Yeni İnşaat:       40.7 M₺/km (Poz 04.xxx)
        - Yarma/Dolgu Ek:    18.0 M₺/km (Poz 15.xxx, eğim > %4)
        - Tünel:            180.0 M₺/km (Poz 18.xxx, eğim > limit)
        - Köprü/Viyadük:    400.0 M₺/km (Poz 21.xxx, su geçişi)
      Bakım: KGM Bakım Dairesi 2026 Birim Fiyatları
        - Rutin:              0.42 M₺/km/yıl
        - Periyodik:          0.13 M₺/km/yıl
    """
    from engine.kgm_standards import ROAD_CLASSES
    std = ROAD_CLASSES.get(road_class, ROAD_CLASSES["devlet_yolu_2"])
    grade_limit = std["max_grade_mountain"] / 100.0
    
    # cell_size_m zaten pathfinder tarafından (is_diagonal ise sqrt(2)*cell) olarak hesaplanıp geliyor.
    # Bu yüzden tekrar 1.414 ile çarpmak mesafeyi mükerrer hesaplar.
    cell_km = (cell_size_m / 1000.0)

    
    # ══ OPEX: AASHTO TİG (Taşıt İşletme Gideri) ══
    engineered_grade = min(abs(grade), grade_limit)
    
    # Yol sınıfına göre VOC profili
    voc_profile = "primary"
    if road_class == "otoyol": voc_profile = "motorway"
    elif "devlet" in road_class: voc_profile = "primary"
    elif "il" in road_class: voc_profile = "secondary"
    
    voc = AASHTO_USER_COSTS.get(voc_profile, AASHTO_USER_COSTS["primary"])
    base_voc_tl_per_km = sum(voc.values())
    
    # AASHTO eğim-yakıt modeli: %4 üzeri eğimde yakıt tüketimi artar
    # Kaynak: AASHTO Red Book Table 5-6 (Grade Adjustment Factor)
    if engineered_grade > 0.04:
        grade_factor = 1.0 + (engineered_grade - 0.04) * 8.0
        base_voc_tl_per_km *= grade_factor
        
    annual_voc_m = (base_voc_tl_per_km * aadt * 365 * cell_km) / 1e6
    pv_factor_20y = 9.818  # 20 yıl, %8 reel iskonto
    opex_npv = annual_voc_m * pv_factor_20y
    
    # Mevcut yol üzerindeysek OPEX (Taşıt İşletme Gideri) indirimi YOKTUR.
    # Benzin tüketimi aynıdır. Sadece yol daha kaliteli olabilir, ama adaletli olması için çarpan 1.0 bırakıldı.
    if is_on_road and strategy_mode != "greenfield":
        opex_npv *= 1.0
    
    # ══ CAPEX: KGM 2026 Birim Fiyat Cetveli ══
    
    # ── YERLEŞİM MALİYETİ (Her iki dal için ortak hesaplama) ──
    # Mantık: Yerleşimden geçmek pahalı olmalı ama dağdan/tünelden geçmekten UCUZ.
    # Böylece algoritma yerleşimin KENARINDAN/ÇEVRESİNDEN dolaşmayı tercih eder
    # ama asla dağın tepesine çıkmaz.
    # Kademeli: düşük yoğunluk (köy kenarı) = hafif, yüksek yoğunluk (şehir merkezi) = ağır
    settlement_capex = 0.0
    if settlement_score > 0.05:
        # Tünel = 180 M₺/km, Köprü = 400 M₺/km
        # Yerleşim maliyeti: 80-150 M₺/km arası (tünelden düşük, düzlükten çok yüksek)
        # settlement_score: 0.05-1.0 → maliyet: ~4 M₺/km - ~150 M₺/km
        settlement_capex = settlement_score * 150.0 * cell_km
    
    if is_on_road and strategy_mode != "greenfield":
        # ── MEVCUT KORİDOR (Rehabilitasyon) ──
        # KGM Poz 04.xxx: Üstyapı yenileme birim fiyatı
        rehab_cost = 5.8  # M₺/km
        capex_npv = rehab_cost * cell_km
        
        # KGM Bakım Dairesi standart bakım maliyetleri
        annual_maint = (0.42 + 0.13) * cell_km  # Rutin + Periyodik
        capex_npv += annual_maint * pv_factor_20y
        
        # Mevcut yol yerleşim içinden geçiyorsa da ceza uygula
        capex_npv += settlement_capex
        
        # KULLANICI TALEBİ: "Herhangi bir bina yıkmayacak!" 
        # Mevcut toprak/köy yolunu 4 şeritli otoyola çevirirken de binalar yıkılır.
        # Bu yüzden kamulaştırma/yıkım cezasını (risk_score) mevcut yolda da mutlak suretle uygula.
        expropriation_capex = risk_score * 150.0 * cell_km
        capex_npv += expropriation_capex
    else:
        # ── YENİ GÜZERGAH İNŞAATI ──
        # KGM Poz 04.xxx: Çift şeritli yol baz birim fiyat
        base_capex = 120.0 * cell_km

        # KGM Poz 15.xxx: Eğime bağlı yarma/dolgu ek maliyeti
        grade_capex = 0.0
        if abs(grade) > grade_limit:
            # Eğim sınırı aşıldı → Tünel zorunluluğu
            # KGM Poz 18.xxx: Tünel inşaat birim fiyatı ~180 M₺/km
            grade_capex = (180.0 - 40.7) * cell_km
        elif abs(grade) > 0.04:
            # Derin yarma/dolgu gerekli
            # KGM Poz 15.xxx: Ek kübaj birim fiyatı ~18 M₺/km
            grade_capex = 18.0 * cell_km

        # KGM Poz 21.xxx: Su geçişi → Köprü/Viyadük / Deniz Geçişi Engeli
        hydro_capex = 0.0
        if hydro_score > 0.8:
            hydro_capex = 50000.0 * cell_km
            grade_capex = 0.0
        elif hydro_score > 0.0:
            hydro_capex = 400.0 * cell_km * max(hydro_score, 0.2)
            grade_capex = 0.0
            
        # GERÇEKÇİ KAMULAŞTIRMA VE ÇEVRESEL BEDEL
        expropriation_capex = risk_score * 150.0 * cell_km
        
        # ── ÖZEL/KAMU ALANLARI (YASAK BÖLGELER) ──
        restricted_capex = 0.0
        if restricted_score > 0.5:
            restricted_capex = 50000.0 * cell_km
            
        capex_npv = base_capex + grade_capex + hydro_capex + expropriation_capex + settlement_capex + restricted_capex
        
        # KGM Bakım Dairesi standart bakım maliyetleri (yeni yol)
        annual_maint = (0.42 + 0.13) * cell_km
        capex_npv += annual_maint * pv_factor_20y
        
    return capex_npv + opex_npv

