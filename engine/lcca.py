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

# Taşıt İşletme Giderleri — KGM referans birim maliyetleri (2024)
VEHICLE_OPERATING_COSTS = {
    # TL / araç-km (yol türüne göre)
    "good_road": {"fuel": 3.8, "tire": 0.4, "maintenance": 0.6, "time_cost": 5.2, "depreciation": 1.1},
    "fair_road": {"fuel": 4.5, "tire": 0.6, "maintenance": 1.0, "time_cost": 6.5, "depreciation": 1.3},
    "poor_road": {"fuel": 5.8, "tire": 1.0, "maintenance": 1.8, "time_cost": 8.5, "depreciation": 1.8},
}


def calculate_lcca(route, construction_data=None, analysis_period_years=20, discount_rate=None):
    """
    Yaşam Döngü Maliyet Analizi (YDMA).
    
    Parameters
    ----------
    route : dict — Rota analiz sonuçları
    construction_data : dict — İnşaat modülü verileri (opsiyonel)
    analysis_period_years : int — Analiz periyodu (varsayılan 20)
    discount_rate : float — Reel iskonto oranı (varsayılan %8)
    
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
    # Risk'e göre yıllık bakım maliyeti tahmini (KGM birim fiyatları bazında)
    annual_routine = distance_km * 0.25  # Rutin bakım: ~250K TL/km/yıl
    annual_periodic = distance_km * 0.08  # Periyodik bakım: ~80K TL/km/yıl
    
    # Risk çarpanı
    risk_factor = 1.0 + (risk_score / 100) * 0.6
    annual_routine *= risk_factor
    annual_periodic *= risk_factor
    
    # Rehabilitasyon maliyetleri (her 7 yılda bir)
    rehab_cost = distance_km * 3.5  # ~3.5M TL/km (frezleme + BSK)
    
    # ── 3. TAŞIT İŞLETME GİDERLERİ (TİG) ──
    road_condition = "good_road" if risk_score < 30 else "fair_road" if risk_score < 60 else "poor_road"
    voc = VEHICLE_OPERATING_COSTS[road_condition]
    avg_aadt = 5000  # Ortalama günlük trafik (varsayılan)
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
