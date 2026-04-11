"""
GeoPath Engine — Sanat Yapıları Varlık Yönetimi (Asset Management)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Kaynak: KGM Sanat Yapıları Dairesi Bşk. + Köprü Deprem Yönetmeliği
Alt Modüller:
  1. Varlık Envanter Modeli (Köprü, Tünel, Menfez, İstinat)
  2. Yapısal Sağlık İndeksi (SHI)
  3. Periyodik Muayene Takip
  4. Deprem Risk Parametreleri
  5. Tünel İşletim Durumu
  6. Kritiklik Sıralama Algoritması
"""

from datetime import datetime, timedelta


# ═══════════════════════════════════════════════════════════
# KGM SANAT YAPISI ENVANTER İSTATİSTİKLERİ (Ocak 2025)
# ═══════════════════════════════════════════════════════════

KGM_ASSET_STATS = {
    "bridges": {"count": 8189, "total_length_km": 0},
    "tunnels": {"count": 449, "total_length_km": 620},
    "culverts": {"count": 0, "note": "Envanter sayıma dahil değil"},
    "retaining_walls": {"count": 0, "note": "Envanter sayıma dahil değil"},
}

# Yapısal Sağlık İndeksi (SHI) — Bileşen ağırlıkları
SHI_WEIGHTS = {
    "bridge": {
        "deck_condition": 0.25,
        "beam_condition": 0.25,
        "bearing_condition": 0.15,
        "substructure": 0.15,
        "foundation": 0.10,
        "seismic_safety": 0.10,
    },
    "tunnel": {
        "lining_condition": 0.25,
        "drainage_system": 0.20,
        "ventilation": 0.15,
        "lighting": 0.10,
        "fire_system": 0.15,
        "portal_stability": 0.15,
    },
}

# Muayene periyotları (ay)
INSPECTION_PERIODS = {
    "routine": 6,        # 6 ayda bir rutin kontrol
    "detailed": 24,      # 2 yılda bir detaylı muayene
    "special": 0,        # Deprem/sel sonrası özel muayene
    "underwater": 60,    # 5 yılda bir sualtı muayenesi (köprü)
}

# Deprem bölgesi risk katsayıları (Köprü Deprem Yönetmeliği)
SEISMIC_ZONE_FACTORS = {
    1: {"label": "Çok Yüksek (1. Derece)", "A0": 0.40, "factor": 1.5, "color": "#dc2626"},
    2: {"label": "Yüksek (2. Derece)", "A0": 0.30, "factor": 1.3, "color": "#f97316"},
    3: {"label": "Orta (3. Derece)", "A0": 0.20, "factor": 1.1, "color": "#f59e0b"},
    4: {"label": "Düşük (4. Derece)", "A0": 0.10, "factor": 1.0, "color": "#10b981"},
}


# ═══════════════════════════════════════════════════════════
# YAPISAL SAĞLIK İNDEKSİ (SHI) HESAPLAMA
# ═══════════════════════════════════════════════════════════

def calculate_shi(asset_type, component_scores):
    """
    Yapısal Sağlık İndeksi hesaplar (0-100).
    
    Parameters
    ----------
    asset_type: "bridge" | "tunnel"
    component_scores: dict — her bileşen için 0-100 puan
        Örn: {"deck_condition": 75, "beam_condition": 60, ...}
    
    Returns
    -------
    dict: {shi, condition_grade, color, components, recommendations}
    """
    weights = SHI_WEIGHTS.get(asset_type, SHI_WEIGHTS["bridge"])
    
    weighted_sum = 0
    total_weight = 0
    components = []
    recommendations = []
    
    for comp_key, weight in weights.items():
        score = component_scores.get(comp_key, 75)  # Varsayılan: 75
        score = max(0, min(100, score))
        weighted_sum += score * weight
        total_weight += weight
        
        # Bileşen detayı
        if score >= 80: level = "İyi"
        elif score >= 60: level = "Orta"
        elif score >= 40: level = "Kötü"
        else: level = "Kritik"
        
        components.append({
            "key": comp_key,
            "label": _component_label(comp_key),
            "score": score,
            "weight": weight,
            "level": level,
        })
        
        # Düşük puanlı bileşenler için öneri
        if score < 40:
            recommendations.append({
                "component": _component_label(comp_key),
                "urgency": "urgent",
                "action": f"{_component_label(comp_key)} acil müdahale gerektiriyor (Puan: {score}/100)",
            })
        elif score < 60:
            recommendations.append({
                "component": _component_label(comp_key),
                "urgency": "planned",
                "action": f"{_component_label(comp_key)} planlı bakım programına alınmalı (Puan: {score}/100)",
            })
    
    shi = round(weighted_sum / total_weight if total_weight > 0 else 0, 1)
    
    # Derece belirleme
    if shi >= 85: grade = {"label": "İYİ", "color": "#10b981", "code": "A"}
    elif shi >= 70: grade = {"label": "KABUL EDİLEBİLİR", "color": "#84cc16", "code": "B"}
    elif shi >= 55: grade = {"label": "ORTA", "color": "#f59e0b", "code": "C"}
    elif shi >= 35: grade = {"label": "KÖTÜ", "color": "#f97316", "code": "D"}
    else: grade = {"label": "KRİTİK", "color": "#ef4444", "code": "F"}
    
    return {
        "shi": shi,
        "grade": grade,
        "components": components,
        "recommendations": recommendations,
        "summary": f"Yapısal Sağlık: {shi}/100 ({grade['label']}). "
                   f"{len(recommendations)} öneri mevcut.",
    }


def generate_asset_report(route, structures, seismic_zone=2):
    """
    Güzergah üzerindeki sanat yapıları için varlık yönetim raporu üretir.
    
    Parameters
    ----------
    route : dict — Rota verileri
    structures : list — Tespit edilen köprü/tünel/viyadükler
    seismic_zone : int — Deprem bölgesi (1-4)
    
    Returns
    -------
    dict: {assets, summary, seismic_info, inspection_schedule}
    """
    zone_info = SEISMIC_ZONE_FACTORS.get(seismic_zone, SEISMIC_ZONE_FACTORS[3])
    
    assets = []
    total_bridge_length = 0
    total_tunnel_length = 0
    
    for i, s in enumerate(structures or []):
        asset = {
            "id": f"SY-{i+1:03d}",
            "type": s.get("type", "bridge"),
            "type_label": _asset_type_label(s.get("type", "bridge")),
            "icon": s.get("icon", "🌉"),
            "title": s.get("title", "Yapı"),
            "km": s.get("km", 0),
            "length_m": s.get("length_m", 0),
            "lat": s.get("lat", 0),
            "lng": s.get("lng", 0),
            "cost_million_tl": s.get("cost_million_tl", 0),
            "construction_months": s.get("construction_months", 0),
            # Deprem parametreleri
            "seismic": {
                "zone": seismic_zone,
                "zone_label": zone_info["label"],
                "design_acceleration": zone_info["A0"],
                "importance_factor": 1.5 if s.get("type") == "bridge" else 1.3,
                "cost_factor": zone_info["factor"],
            },
            # Yapısal sağlık (yeni yapı → tam puan)
            "shi": 100,
            "condition": "YENİ",
        }
        
        if s.get("type") == "bridge":
            total_bridge_length += s.get("length_m", 0)
        elif s.get("type") == "tunnel":
            total_tunnel_length += s.get("length_m", 0)
        
        assets.append(asset)
    
    # Muayene takvimi
    now = datetime.now()
    schedule = [
        {
            "type": "Rutin Kontrol",
            "period": f"Her {INSPECTION_PERIODS['routine']} ay",
            "next_date": (now + timedelta(days=INSPECTION_PERIODS['routine'] * 30)).strftime("%d.%m.%Y"),
            "scope": "Görsel kontrol, deformasyon takibi, drenaj kontrolü",
        },
        {
            "type": "Detaylı Muayene",
            "period": f"Her {INSPECTION_PERIODS['detailed']} ay",
            "next_date": (now + timedelta(days=INSPECTION_PERIODS['detailed'] * 30)).strftime("%d.%m.%Y"),
            "scope": "Çatlak ölçümü, korozyon tespiti, yük testi",
        },
        {
            "type": "Özel Muayene",
            "period": "Deprem / Sel Sonrası",
            "next_date": "—",
            "scope": "Acil hasar tespiti, kullanılabilirlik değerlendirmesi",
        },
    ]
    
    return {
        "assets": assets,
        "summary": {
            "total_structures": len(structures or []),
            "bridges": sum(1 for s in (structures or []) if s.get("type") == "bridge"),
            "tunnels": sum(1 for s in (structures or []) if s.get("type") == "tunnel"),
            "viaducts": sum(1 for s in (structures or []) if s.get("type") == "viaduct"),
            "total_bridge_length_m": total_bridge_length,
            "total_tunnel_length_m": total_tunnel_length,
        },
        "seismic_zone": zone_info,
        "inspection_schedule": schedule,
        "kgm_reference": KGM_ASSET_STATS,
    }


def criticality_ranking(assets):
    """
    Sanat yapılarını kritiklik seviyesine göre sıralar.
    Yüksek kritiklik → önce müdahale.
    """
    for a in assets:
        shi = a.get("shi", 100)
        seismic_factor = a.get("seismic", {}).get("cost_factor", 1.0)
        length_factor = min(2.0, a.get("length_m", 100) / 200)
        
        # Kritiklik = (100 - SHI) × deprem_faktörü × uzunluk_faktörü
        criticality = round((100 - shi) * seismic_factor * length_factor, 1)
        a["criticality_score"] = criticality
        
        if criticality > 80: a["criticality_level"] = {"label": "ÇOK KRİTİK", "color": "#dc2626"}
        elif criticality > 50: a["criticality_level"] = {"label": "KRİTİK", "color": "#f97316"}
        elif criticality > 20: a["criticality_level"] = {"label": "ORTA", "color": "#f59e0b"}
        else: a["criticality_level"] = {"label": "DÜŞÜK", "color": "#10b981"}
    
    return sorted(assets, key=lambda x: x.get("criticality_score", 0), reverse=True)


# ═══════════════════════════════════════════════════════════
# YARDIMCI FONKSİYONLAR
# ═══════════════════════════════════════════════════════════

def _component_label(key):
    return {
        "deck_condition": "Tabliye Durumu",
        "beam_condition": "Kiriş Durumu",
        "bearing_condition": "Mesnet Durumu",
        "substructure": "Altyapı (Ayak/Kenar)",
        "foundation": "Temel Durumu",
        "seismic_safety": "Deprem Güvenliği",
        "lining_condition": "Kaplama (Lining)",
        "drainage_system": "Drenaj Sistemi",
        "ventilation": "Havalandırma",
        "lighting": "Aydınlatma",
        "fire_system": "Yangın Sistemi",
        "portal_stability": "Portal Stabilite",
    }.get(key, key.replace("_", " ").title())


def _asset_type_label(t):
    return {"bridge": "Köprü", "tunnel": "Tünel", "viaduct": "Viyadük",
            "culvert": "Menfez", "retaining_wall": "İstinat Duvarı"}.get(t, t)
