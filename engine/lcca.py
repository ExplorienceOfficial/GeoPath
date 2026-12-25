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


def _agency_npv(initial, routine, periodic, rehab, interval, years, rate):
    """İdare maliyetinin bugünkü değeri. Sabit fiyat + reel iskonto (enflasyon ayrıca eklenmez)."""
    total = initial
    for y in range(1, years + 1):
        cost = routine + periodic + (rehab if y % interval == 0 and y < years else 0)
        total += cost / (1 + rate) ** y
    return total


def calculate_lcca(route, construction_data=None, analysis_period_years=20, discount_rate=None,
                   detailed_params=None, aadt=None, road_class="devlet_yolu_2", lanes=2):
    """
    Yaşam Döngü Maliyet Analizi (YDMA) — sabit fiyatlarla, reel iskonto oranıyla.
    İdare maliyeti (yatırım + bakım) ile kullanıcı maliyeti (TİG) ayrı raporlanır.
    """
    from engine import unit_prices as U
    rate = U.REAL_DISCOUNT if discount_rate is None else discount_rate
    years = analysis_period_years
    km = route.get("distance_km", 1)
    initial = route.get("cost_million_tl", 0)
    aadt = aadt or (detailed_params or {}).get("aadt") or U.DEFAULT_AADT.get(road_class, 5000)

    lf = lanes / 2
    risk_factor = 1.0 + route.get("risk_score", 0) / 100 * 0.6   # zor arazide bakım pahalıdır
    routine = km * U.ROUTINE_MAINT_KM * lf * risk_factor
    periodic = km * U.PERIODIC_MAINT_KM * lf * risk_factor
    rehab = km * U.REHAB_KM * lf

    # Taşıt işletme gideri: yol sınıfına ve yolun gerçek ortalama eğimine göre
    voc = AASHTO_USER_COSTS[U.VOC_PROFILE.get(road_class, "primary")]
    # Güzergâh ortalaması kullanılırsa %8'lik uzun rampa düz kesimlerle seyrelip kaybolur;
    # etki nokta nokta hesaplanıp ortalanır (yol bulucu ve düşey tasarımla aynı bağıntı).
    factor = 1 + 8 * route.get("grade_excess_mean", max(0.0, route.get("avg_grade_pct", 0) / 100 - 0.03))
    vkm = aadt * 365 * km
    tig = {k: round(vkm * v * factor / 1e6, 2) for k, v in voc.items()}
    tig_year = sum(tig.values())

    npv = _agency_npv(initial, routine, periodic, rehab, 10, years, rate)
    tig_npv = tig_year * U.annuity(rate, years)
    yearly, cum = [], initial
    for y in range(1, years + 1):
        r = rehab if y % 10 == 0 and y < years else 0
        pv = (routine + periodic + r) / (1 + rate) ** y
        cum += pv
        yearly.append({"year": y, "calendar_year": datetime.now().year + y, "routine_m": round(routine, 2),
                       "periodic_m": round(periodic, 2), "rehab_m": round(r, 2),
                       "total_m": round(routine + periodic + r, 2), "pv_cost_m": round(pv, 2),
                       "cumulative_pv_m": round(cum, 2), "tig_m": round(tig_year, 2)})

    # Senaryolar aynı nakit akışı modelinden, farklı bakım politikalarıyla hesaplanır.
    specs = [
        ("Erken Müdahale (Koruyucu Bakım)", "🟢", "Periyodik bakım 2 katına çıkar, ağır onarım 15. yıla ötelenir",
         1.0, 2.0, 0.9, 15),
        ("Standart Bakım", "🟡", "Rutin + periyodik bakım, 10. yılda üstyapı yenileme", 1.0, 1.0, 1.0, 10),
        ("Ertelenmiş Bakım", "🔴", "Periyodik bakım yapılmaz; üstyapı 6 yılda bir %35 daha pahalıya yenilenir",
         1.25, 0.0, 1.35, 6),
    ]
    scen = [{"name": n, "icon": i, "description": d, "npv_million_tl": round(
             _agency_npv(initial, routine * a, periodic * b, rehab * c, iv, years, rate), 1)}
            for n, i, d, a, b, c, iv in specs]
    for s in scen:
        s["savings_vs_deferred"] = round(scen[-1]["npv_million_tl"] - s["npv_million_tl"], 1)

    eac = npv / U.annuity(rate, years)
    return {
        "npv_million_tl": round(npv, 1), "eac_million_tl": round(eac, 1),
        "user_cost_npv_million_tl": round(tig_npv, 1), "total_npv_million_tl": round(npv + tig_npv, 1),
        "initial_cost_million_tl": initial, "analysis_period_years": years,
        "discount_rate_pct": round(rate * 100, 1), "aadt": aadt,
        "cost_breakdown": {"initial": initial, "routine_annual": round(routine, 2),
                           "periodic_annual": round(periodic, 2), "rehab_per_cycle": round(rehab, 2),
                           "tig_annual": round(tig_year, 2)},
        "tig_components": tig, "yearly_projection": yearly, "scenarios": scen,
        "summary": f"İdare maliyeti (NBD): {npv:.1f} M₺ | Yıllık eşdeğer: {eac:.1f} M₺ | "
                   f"Kullanıcı maliyeti (NBD): {tig_npv:.1f} M₺ (YOGT {aadt})",
    }


def budget_impact_analysis(route, year=None):
    """Proje maliyetinin KGM yıllık bütçesine oranı."""
    year = min(max(year or datetime.now().year, min(KGM_BUDGET)), max(KGM_BUDGET))
    budget = KGM_BUDGET[year]
    cost = route.get("cost_million_tl", 0)
    total = budget["total_billion_tl"] * 1000
    maint = total * budget["maintenance_pct"] / 100
    return {"year": year, "total_budget_billion": budget["total_billion_tl"],
            "maintenance_budget_billion": round(maint / 1000, 2), "project_cost_m": cost,
            "budget_impact_pct": round(cost / total * 100, 3),
            "maintenance_impact_pct": round(cost / maint * 100, 2),
            "summary": f"{year} bütçesinin %{cost / total * 100:.2f}'i."}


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

