"""
GeoPath Engine — Üstyapı Yönetim Sistemi (ÜYS)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Kaynak: KGM ÜYS Rehberi (Teknik Araştırma Dairesi Bşk.)
Alt Modüller:
  1. Üstyapı Kondisyon İndeksi (PCI) hesaplama
  2. IRI (Düzgünsüzlük) sınıflandırma
  3. Yapısal Yeterlilik Puanı (SN — FWD tabanlı)
  4. Rutting (Tekerlek İzi) risk değerlendirme
  5. Homojen Kesim oluşturma
  6. Bakım-Onarım Stratejisi önerisi (M&R)
  7. Bozulma Tahmin Modeli (HDM-4 bazlı basitleştirilmiş)
"""

import numpy as np
from datetime import datetime


# ═══════════════════════════════════════════════════════════
# KGM ÜYS — PERFORMANS SINIR DEĞERLERİ
# ═══════════════════════════════════════════════════════════

IRI_THRESHOLDS = {
    # IRI (m/km) — KGM sınıflandırma
    "otoyol": {"good": 2.5, "fair": 4.0, "poor": 6.0},
    "devlet_yolu": {"good": 3.5, "fair": 5.0, "poor": 7.0},
    "il_yolu": {"good": 4.5, "fair": 6.5, "poor": 8.5},
}

RUTTING_THRESHOLDS = {
    # Tekerlek izi derinliği (mm)
    "good": 6, "fair": 12, "poor": 20, "critical": 30,
}

SKID_THRESHOLDS = {
    # Kayma direnci (SN — Pendülüm)
    "dangerous": 35, "warning": 45, "acceptable": 55,
}

# ÜYS Bakım-Onarım Strateji Matrisi
MR_STRATEGIES = {
    # (PCI aralığı): strateji
    "excellent": {"label": "Koruyucu Bakım", "icon": "🟢", "cost_factor": 0.05,
                  "actions": ["Çatlak doldurma", "Fog seal uygulaması", "Mikrosüzme"]},
    "good":      {"label": "Önleyici Bakım", "icon": "🟡", "cost_factor": 0.15,
                  "actions": ["İnce kaplama (thin overlay)", "Slurry seal", "Chip seal"]},
    "fair":      {"label": "Rehabilitasyon", "icon": "🟠", "cost_factor": 0.45,
                  "actions": ["Frezleme + BSK kaplama", "Leveling course", "Drenaj iyileştirme"]},
    "poor":      {"label": "Ağır Rehabilitasyon", "icon": "🔴", "cost_factor": 0.75,
                  "actions": ["Tam derinlik frezleme", "Temel takviyesi", "Alt temel iyileştirme"]},
    "critical":  {"label": "Yeniden Yapım", "icon": "⛔", "cost_factor": 1.0,
                  "actions": ["Tam yeniden yapım", "Zemin iyileştirme", "Yeni üstyapı tasarımı"]},
}

# ═══════════════════════════════════════════════════════════
# ÜSTYAPI KONDİSYON HESAPLAMA
# ═══════════════════════════════════════════════════════════

def calculate_pci(distress_data):
    """
    ASTM D6433 standardına göre Üstyapı Kondisyon İndeksi (PCI) hesaplar.
    
    Parameters
    ----------
    distress_data : list[dict]
        Her biri:  {type, severity, extent_pct}
        type: "fatigue_cracking" | "rutting" | "patching" | "pothole" | "raveling" | ...
        severity: "low" | "medium" | "high"
        extent_pct: 0-100 (etkilenen yüzey yüzdesi)
    
    Returns
    -------
    dict: {pci, condition, mr_strategy, deductions}
    """
    # ASTM D6433 bozulma düşüş değerleri (basitleştirilmiş)
    DEDUCT_VALUES = {
        "fatigue_cracking": {"low": 15, "medium": 35, "high": 60},
        "block_cracking":   {"low": 5,  "medium": 15, "high": 30},
        "rutting":          {"low": 10, "medium": 25, "high": 50},
        "pothole":          {"low": 20, "medium": 40, "high": 65},
        "patching":         {"low": 3,  "medium": 10, "high": 20},
        "raveling":         {"low": 5,  "medium": 15, "high": 35},
        "longitudinal_crack": {"low": 8, "medium": 18, "high": 35},
        "transverse_crack": {"low": 5,  "medium": 12, "high": 25},
        "bleeding":         {"low": 2,  "medium": 8,  "high": 18},
        "depression":       {"low": 8,  "medium": 20, "high": 40},
    }
    
    deductions = []
    total_deduct = 0
    
    for d in distress_data:
        dtype = d.get("type", "")
        severity = d.get("severity", "low")
        extent = d.get("extent_pct", 0)
        
        if dtype in DEDUCT_VALUES:
            base = DEDUCT_VALUES[dtype].get(severity, 10)
            # Yayılım oranına göre düşüş = base × (extent/100)^0.5
            dv = round(base * (min(extent, 100) / 100) ** 0.5, 1)
            total_deduct += dv
            deductions.append({
                "type": dtype,
                "severity": severity,
                "extent_pct": extent,
                "deduct_value": dv,
            })
    
    # Corrected Deduct Value (CDV) — basitleştirilmiş
    if len(deductions) > 1:
        cdv = total_deduct * (0.85 + 0.15 / len(deductions))
    else:
        cdv = total_deduct
    
    pci = max(0, min(100, round(100 - cdv)))
    
    # Kondisyon sınıfı
    if pci >= 85: cond = "excellent"
    elif pci >= 70: cond = "good"
    elif pci >= 55: cond = "fair"
    elif pci >= 25: cond = "poor"
    else: cond = "critical"
    
    strategy = MR_STRATEGIES.get(cond, MR_STRATEGIES["fair"])
    
    return {
        "pci": pci,
        "condition": cond,
        "condition_label": strategy["label"],
        "icon": strategy["icon"],
        "deductions": deductions,
        "total_deduct": round(total_deduct, 1),
        "mr_strategy": strategy,
    }


def classify_iri(iri_value, road_type="devlet_yolu"):
    """IRI değerini KGM sınıflandırmasına göre sınıflar."""
    thresholds = IRI_THRESHOLDS.get(road_type, IRI_THRESHOLDS["devlet_yolu"])
    if iri_value <= thresholds["good"]:
        return {"level": "İyi", "color": "#10b981", "icon": "🟢", "score": 90}
    elif iri_value <= thresholds["fair"]:
        return {"level": "Orta", "color": "#f59e0b", "icon": "🟡", "score": 60}
    elif iri_value <= thresholds["poor"]:
        return {"level": "Kötü", "color": "#f97316", "icon": "🟠", "score": 35}
    else:
        return {"level": "Çok Kötü", "color": "#ef4444", "icon": "🔴", "score": 10}


def classify_rutting(depth_mm):
    """Tekerlek izi derinliğini sınıflar."""
    if depth_mm <= RUTTING_THRESHOLDS["good"]:
        return {"level": "İyi", "color": "#10b981", "score": 95}
    elif depth_mm <= RUTTING_THRESHOLDS["fair"]:
        return {"level": "Orta", "color": "#f59e0b", "score": 65}
    elif depth_mm <= RUTTING_THRESHOLDS["poor"]:
        return {"level": "Kötü", "color": "#f97316", "score": 30}
    else:
        return {"level": "Kritik", "color": "#ef4444", "score": 5}


def classify_skid(sn_value):
    """Kayma direnci değerini sınıflar."""
    if sn_value >= SKID_THRESHOLDS["acceptable"]:
        return {"level": "Uygun", "color": "#10b981", "score": 90}
    elif sn_value >= SKID_THRESHOLDS["warning"]:
        return {"level": "Dikkat", "color": "#f59e0b", "score": 55}
    else:
        return {"level": "Tehlikeli", "color": "#ef4444", "score": 15}


# ═══════════════════════════════════════════════════════════
# BOZULMA TAHMİN MODELİ (HDM-4 Basitleştirilmiş)
# ═══════════════════════════════════════════════════════════

def predict_deterioration(current_iri, age_years, traffic_esal_millions, climate_zone="temperate"):
    """
    HDM-4 tabanlı basitleştirilmiş IRI bozulma projeksiyonu.
    5 yıllık tahmin üretir.
    
    Parameters
    ----------
    current_iri : float — Mevcut IRI (m/km)
    age_years : int — Üstyapı yaşı
    traffic_esal_millions : float — Yıllık standart dingil yükü (milyon ESAL)
    climate_zone : str — İklim bölgesi
    
    Returns
    -------
    list[dict]: Yıllık IRI projeksiyonu [{year, iri, condition}]
    """
    climate_factor = {"dry": 0.8, "temperate": 1.0, "wet": 1.3, "freeze_thaw": 1.5}
    cf = climate_factor.get(climate_zone, 1.0)
    
    # HDM-4 rough model: IRI(t) = IRI_0 × e^(0.02 × t × ESAL_factor × CF)
    projections = []
    base_year = datetime.now().year
    
    for y in range(6):
        t = age_years + y
        iri_proj = current_iri * (1 + 0.015 * t * traffic_esal_millions * cf)
        iri_proj = round(min(iri_proj, 20.0), 2)  # Cap at 20
        condition = classify_iri(iri_proj)
        projections.append({
            "year": base_year + y,
            "years_from_now": y,
            "iri": iri_proj,
            "condition": condition["level"],
            "icon": condition["icon"],
            "color": condition["color"],
        })
    
    return projections


# ═══════════════════════════════════════════════════════════
# HOMOJEN KESİM OLUŞTURMA
# ═══════════════════════════════════════════════════════════

def create_homogeneous_sections(route, section_length_km=2.0):
    """
    Güzergahı homojen kesimlere böler (ÜYS standart yaklaşımı).
    Her kesim kendi IRI, risk ve kondisyon puanıyla temsil edilir.
    """
    distance_km = route.get("distance_km", 0)
    risk_score = route.get("risk_score", 0)
    
    if distance_km <= 0:
        return []
    
    n_sections = max(1, int(distance_km / section_length_km))
    sections = []
    
    for i in range(n_sections):
        km_start = round(i * section_length_km, 1)
        km_end = round(min((i + 1) * section_length_km, distance_km), 1)
        
        # Simüle edilmiş varyasyon (gerçek projede sahadan gelecek)
        variation = np.random.RandomState(seed=i + int(risk_score)).normal(0, 0.1)
        section_risk = max(0, min(100, risk_score + variation * 20))
        
        # IRI tahmini (risk'ten türetilmiş)
        iri_est = 2.0 + section_risk * 0.06 + abs(variation) * 2
        iri_class = classify_iri(iri_est)
        
        sections.append({
            "id": i + 1,
            "km_start": km_start,
            "km_end": km_end,
            "length_km": round(km_end - km_start, 1),
            "risk_score": round(section_risk, 1),
            "iri_estimate": round(iri_est, 2),
            "iri_class": iri_class,
        })
    
    return sections


# ═══════════════════════════════════════════════════════════
# ÜSTYAPI TASARIM HESABI (AASHTO 93 Basitleştirilmiş)
# ═══════════════════════════════════════════════════════════

def aashto93_thickness(esal_millions, cbr_percent, reliability=90, service_life_years=20):
    """
    AASHTO 1993 yöntemine göre esnek üstyapı tabaka kalınlığı hesabı.
    
    Parameters
    ----------
    esal_millions : float — 20 yıllık toplam ESAL (milyon)
    cbr_percent : float — Taban zemini CBR değeri (%)
    reliability : int — Güvenilirlik (%)
    service_life_years : int
    
    Returns
    -------
    dict: {sn_required, layers, total_thickness_cm}
    """
    # CBR → Taban Zemini Resilient Modülü
    mr_psi = 1500 * cbr_percent  # Yaklaşık
    
    # AASHTO 93 SN hesabı (basitleştirilmiş)
    w18 = esal_millions * 1e6
    zr = {80: -0.841, 85: -1.037, 90: -1.282, 95: -1.645}.get(reliability, -1.282)
    s0 = 0.45  # Standart sapma
    psi_init = 4.2
    psi_term = 2.5
    delta_psi = psi_init - psi_term
    
    # SN denklemi (iteratif yerine yaklaşık)
    log_w18 = np.log10(max(w18, 1))
    sn = 0.5 * (log_w18 - zr * s0 - 7.5 * np.log10(mr_psi / 3000) + 2.0)
    sn = max(2.0, min(8.0, round(sn, 2)))
    
    # Tabaka tasarımı
    layers = [
        {"name": "BSK Aşınma", "material": "Bitümlü Sıcak Karışım (TMA/PMB)",
         "a_coeff": 0.44, "min_cm": 5, "color": "#333"},
        {"name": "BSK Binder", "material": "Bitümlü Sıcak Karışım (Binder)",
         "a_coeff": 0.40, "min_cm": 8, "color": "#555"},
        {"name": "Plent-Mix Temel", "material": "Bitüm Bağlayıcılı Temel",
         "a_coeff": 0.30, "min_cm": 15, "color": "#888"},
        {"name": "Granüler Alt Temel", "material": "Kırmataş (KGM Poz 16)",
         "a_coeff": 0.11, "min_cm": 20, "color": "#aaa"},
    ]
    
    # Kalınlık dağıtımı
    remaining_sn = sn
    total_cm = 0
    for layer in layers:
        needed_h_inch = remaining_sn / layer["a_coeff"]
        h_cm = max(layer["min_cm"], round(needed_h_inch * 2.54, 0))
        provided_sn = (h_cm / 2.54) * layer["a_coeff"]
        remaining_sn = max(0, remaining_sn - provided_sn)
        layer["thickness_cm"] = int(h_cm)
        layer["provided_sn"] = round(provided_sn, 2)
        total_cm += h_cm
    
    return {
        "sn_required": sn,
        "mr_psi": round(mr_psi, 0),
        "cbr": cbr_percent,
        "esal_millions": esal_millions,
        "reliability": reliability,
        "layers": layers,
        "total_thickness_cm": int(total_cm),
        "design_life_years": service_life_years,
    }
