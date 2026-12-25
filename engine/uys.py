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

def annual_esal(aadt, heavy_pct=15, lanes=2):
    """Proje şeridindeki yıllık eşdeğer standart dingil (milyon). Ağır taşıt başına ~1.7 ESAL."""
    lane_share = 1.0 if lanes <= 2 else 0.9
    return aadt * heavy_pct / 100 * 365 * 0.5 * lane_share * 1.7 / 1e6


def create_homogeneous_sections(route, section_length_km=2.0, station_risk=None, aadt=5000,
                                heavy_pct=15, lanes=2, horizon=10):
    """
    Güzergâhı homojen kesimlere böler.
    station_risk: (km dizisi, 0–100 risk dizisi) — kesim riski gerçek katman verisinden okunur.
    iri_estimate: üstyapı yapıldıktan `horizon` yıl sonra beklenen IRI (yeni kaplama 1.5 m/km).
    """
    distance_km = route.get("distance_km", 0)
    if distance_km <= 0:
        return []
    n = max(1, int(np.ceil(distance_km / section_length_km - 0.25)))
    edges = np.linspace(0, distance_km, n + 1)
    esal = annual_esal(aadt, heavy_pct, lanes)
    out = []
    for i in range(n):
        a, b = float(edges[i]), float(edges[i + 1])
        risk = float(route.get("risk_score", 0))
        if station_risk is not None:
            km, r = station_risk
            sel = (km >= a) & (km <= b)
            if sel.any():
                risk = float(np.mean(r[sel]))
        # Zayıf zemin ve ıslak kesim bozulmayı hızlandırır
        cf = 1.0 + risk / 100
        iri = min(12.0, 1.5 * np.exp(0.025 * horizon * cf) + 0.12 * horizon * esal * cf / 5)
        out.append({"id": i + 1, "km_start": round(a, 1), "km_end": round(b, 1),
                    "length_km": round(b - a, 1), "risk_score": round(risk, 1),
                    "iri_estimate": round(float(iri), 2), "iri_class": classify_iri(float(iri)),
                    "horizon_years": horizon})
    return out


def _aashto93_log_w18(sn, mr_psi, zr, s0=0.45, dpsi=1.7):
    return (zr * s0 + 9.36 * np.log10(sn + 1) - 0.20
            + np.log10(dpsi / 2.7) / (0.40 + 1094 / (sn + 1) ** 5.19)
            + 2.32 * np.log10(mr_psi) - 8.07)


def aashto93_thickness(esal_millions, cbr_percent, reliability=90, service_life_years=20):
    """
    AASHTO 1993 esnek üstyapı tasarımı: gerekli yapısal sayı (SN) tasarım denkleminin
    sayısal çözümüdür; tabakalar asgari kalınlıklardan başlayıp SN'yi karşılayana dek artırılır.
    """
    mr_psi = 1500 * cbr_percent
    zr = {50: 0.0, 80: -0.841, 85: -1.037, 90: -1.282, 95: -1.645}.get(reliability, -1.282)
    target = np.log10(max(esal_millions, 0.01) * 1e6)
    lo, hi = 1.0, 12.0
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if _aashto93_log_w18(mid, mr_psi, zr) < target else (lo, mid)
    sn = round(hi, 2)
    layers = [
        {"name": "BSK Aşınma", "material": "Bitümlü sıcak karışım", "a_coeff": 0.44, "thickness_cm": 5,
         "max_cm": 5, "color": "#333"},
        {"name": "BSK Binder", "material": "Bitümlü sıcak karışım", "a_coeff": 0.40, "thickness_cm": 6,
         "max_cm": 10, "color": "#555"},
        {"name": "Bitümlü Temel", "material": "Bitüm bağlayıcılı temel", "a_coeff": 0.30, "thickness_cm": 8,
         "max_cm": 20, "color": "#777"},
        {"name": "Plent-Miks Temel", "material": "Granüler temel", "a_coeff": 0.14, "thickness_cm": 15,
         "max_cm": 30, "color": "#999"},
        {"name": "Alt Temel", "material": "Granüler alt temel", "a_coeff": 0.11, "thickness_cm": 20,
         "max_cm": 60, "color": "#bbb"},
    ]
    have = lambda: sum(l["thickness_cm"] / 2.54 * l["a_coeff"] for l in layers)
    for l in (layers[4], layers[3], layers[2], layers[1]):   # önce ucuz tabakalar
        while have() < sn and l["thickness_cm"] < l["max_cm"]:
            l["thickness_cm"] += 1
    for l in layers:
        l["provided_sn"] = round(l["thickness_cm"] / 2.54 * l["a_coeff"], 2)
        del l["max_cm"]
    return {"sn_required": sn, "sn_provided": round(have(), 2), "mr_psi": round(mr_psi), "cbr": cbr_percent,
            "esal_millions": round(esal_millions, 2), "reliability": reliability, "layers": layers,
            "total_thickness_cm": sum(l["thickness_cm"] for l in layers),
            "design_life_years": service_life_years}
