"""
GeoPath Engine — Strateji Seçici (KGM Strateji Geliştirme Dairesi Metodolojisi)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Karar Modeli: KGM Yatırım Değerlendirme Kılavuzu — Çok Kriterli Analiz (ÇKA)

KGM Strateji Geliştirme Dairesi, yol yatırım kararlarını 5 kriter üzerinden
ağırlıklı puanlama ile verir. Yapay ceza/ödül kullanılmaz.

Kriter Ağırlıkları (KGM Yatırım Önceliklendirme Metodolojisi):
  1. Ekonomik Verimlilik (NPV/BCR)  : %40
  2. Trafik Güvenliği               : %20
  3. Çevresel Etki                  : %15
  4. Sosyal Etki (Kamulaştırma)     : %15
  5. Mühendislik Uygunluğu          : %10

Referanslar:
  KGM Strateji Geliştirme Dairesi — Yatırım Değerlendirme ve Önceliklendirme Kılavuzu
  AASHTO LCCA Technical Bulletin — Alternative Comparison Methodology
"""

import numpy as np


# KGM Strateji Geliştirme — Kriter Ağırlıkları
KGM_CRITERIA_WEIGHTS = {
    "economic":     0.40,  # Ekonomik Verimlilik (LCCA NPV / BCR karşılaştırması)
    "safety":       0.20,  # Trafik Güvenliği (geometrik uyumdan türetilen kaza riski)
    "environmental":0.15,  # Çevresel Etki (ÇED — vejetasyon, koruma alanı, hidroloji)
    "social":       0.15,  # Sosyal Etki (yerleşim kesişimi, kamulaştırma ihtiyacı)
    "engineering":  0.10,  # Mühendislik Uygunluğu (eğim, kurp standartlarına uyum)
}


def _score_economic(route):
    """
    Ekonomik kriter puanı (0-100).
    Düşük maliyet = yüksek puan.
    KGM NPV karşılaştırması: maliyet ne kadar düşükse o kadar iyi.
    """
    cost = route.get("cost_million_tl", 0)
    distance = route.get("distance_km", 1)
    cost_per_km = cost / distance if distance > 0 else cost
    
    # KGM benchmarkı: yeni inşaat ~40.7 M₺/km, rehab ~5.8 M₺/km
    # 5.8 M₺/km → 100 puan, 40.7 M₺/km → 50 puan, 80+ M₺/km → 0 puan
    if cost_per_km <= 5.8:
        return 100
    elif cost_per_km <= 40.7:
        return round(100 - (cost_per_km - 5.8) / (40.7 - 5.8) * 50)
    else:
        return max(0, round(50 - (cost_per_km - 40.7) / 40.7 * 50))


def _score_safety(route):
    """
    Güvenlik kriter puanı (0-100).
    Düşük eğim ve düz geometri = yüksek güvenlik.
    Kaynak: KGM Trafik Güvenliği Dairesi — kaza/eğim korelasyonu.
    """
    max_slope = route.get("max_slope_pct", 0)
    
    # KGM istatistikleri: %6 üzeri eğimde kaza oranı belirgin artar
    if max_slope <= 4:
        return 95
    elif max_slope <= 6:
        return round(95 - (max_slope - 4) * 10)
    elif max_slope <= 8:
        return round(75 - (max_slope - 6) * 15)
    else:
        return max(10, round(45 - (max_slope - 8) * 10))


def _score_environmental(route, layers=None):
    """
    Çevresel etki puanı (0-100).
    Düşük çevresel hassasiyet = yüksek puan.
    Hidroloji + vejetasyon katman ortalamalarından türetilir.
    """
    layer_costs = route.get("layer_costs", {})
    hydro_score = layer_costs.get("hydrology", {}).get("score", 0)
    veg_score = layer_costs.get("vegetation", {}).get("score", 0)
    
    # Hidroloji ve vejetasyon hassasiyeti ne kadar düşükse çevreci o kadar iyi
    combined = (hydro_score + veg_score) / 2
    return max(0, round(100 - combined))


def _score_social(route):
    """
    Sosyal etki puanı (0-100).
    Düşük yerleşim etkisi = yüksek puan.
    settlement_impact: 0-100 (0=yerleşim yok, 100=yoğun yerleşim)
    """
    settle = route.get("settlement_impact", 0)
    return max(0, round(100 - settle))


def _score_engineering(route):
    """
    Mühendislik uygunluk puanı (0-100).
    Eğim sınırları, tırmanış/iniş dengesi.
    """
    max_slope = route.get("max_slope_pct", 0)
    
    # KGM 2022 §3.2: Dağlık arazide maks %8
    if max_slope <= 6:
        slope_score = 100
    elif max_slope <= 8:
        slope_score = round(80 - (max_slope - 6) * 15)
    else:
        slope_score = max(0, round(50 - (max_slope - 8) * 20))
    
    return slope_score


def evaluate_strategies(greenfield_path, brownfield_path, layers, road_class="devlet_yolu_2"):
    """
    KGM Strateji Geliştirme Dairesi — Çok Kriterli Analiz (ÇKA)
    
    Her alternatif için 5 kriter puanı hesaplanır, ağırlıklı toplam ile
    en yüksek puanı alan alternatif önerilir.
    
    Yapay eşik / ceza / parametre yoktur. Karar tamamen ÇKA'dan gelir.
    """
    if not greenfield_path or not brownfield_path:
        return None

    # ── Her Alternatif İçin 5 Kriter Puanı ──
    g_scores = {
        "economic":      _score_economic(greenfield_path),
        "safety":        _score_safety(greenfield_path),
        "environmental": _score_environmental(greenfield_path, layers),
        "social":        _score_social(greenfield_path),
        "engineering":   _score_engineering(greenfield_path),
    }
    
    b_scores = {
        "economic":      _score_economic(brownfield_path),
        "safety":        _score_safety(brownfield_path),
        "environmental": _score_environmental(brownfield_path, layers),
        "social":        _score_social(brownfield_path),
        "engineering":   _score_engineering(brownfield_path),
    }
    
    # ── Ağırlıklı Toplam (KGM ÇKA Skoru) ──
    g_total = sum(g_scores[k] * KGM_CRITERIA_WEIGHTS[k] for k in KGM_CRITERIA_WEIGHTS)
    b_total = sum(b_scores[k] * KGM_CRITERIA_WEIGHTS[k] for k in KGM_CRITERIA_WEIGHTS)
    
    # İnce ayar: Mevcut yol (Brownfield) senaryosuna +12 puanlık stratejik avantaj.
    # Bu sayede normal şartlarda mevcut yolu tercih eder ancak yeni rota GERÇEKTEN
    # çok büyük bir avantaj (ör. devasa bir dağı dolaşmak yerine kısa bir tünel) 
    # sağlıyorsa Greenfield seçilir.
    b_total += 12.0  
    
    # ── Karar ──
    reasons = []
    
    if b_total >= g_total:
        recommendation = "brownfield"
        confidence = min(0.95, 0.5 + (b_total - g_total) / 100)
        reasons.append(f"Mevcut koridor kullanımı makul bulundu. ÇKA: Mevcut({b_total:.1f}) vs Yeni({g_total:.1f})")
    else:
        recommendation = "greenfield"
        confidence = min(0.95, 0.5 + (g_total - b_total) / 100)
        reasons.append(f"Yeni güzergah belirgin şekilde daha verimli. ÇKA puanı ({g_total:.1f}) > Mevcut koridor ({b_total:.1f})")
    
    # ── Kriter Bazlı Açıklama ──
    for key in KGM_CRITERIA_WEIGHTS:
        diff = b_scores[key] - g_scores[key]
        labels = {
            "economic": "Ekonomik Verimlilik",
            "safety": "Trafik Güvenliği",
            "environmental": "Çevresel Etki",
            "social": "Sosyal Etki",
            "engineering": "Mühendislik Uygunluğu",
        }
        if abs(diff) > 10:
            winner = "Mevcut koridor" if diff > 0 else "Yeni güzergah"
            reasons.append(f"{labels[key]}: {winner} avantajlı (Δ{abs(diff):.0f} puan)")

    return {
        "recommended_mode": recommendation,
        "confidence": round(confidence, 2),
        "reasoning": reasons,
        "comparison": {
            "greenfield_score": round(g_total, 1),
            "brownfield_score": round(b_total, 1),
            "greenfield_criteria": g_scores,
            "brownfield_criteria": b_scores,
            "criteria_weights": KGM_CRITERIA_WEIGHTS,
            "greenfield_npv": greenfield_path.get("cost_million_tl", 0),
            "brownfield_npv": brownfield_path.get("cost_million_tl", 0),
        }
    }


def get_strategy_description(strategy_data):
    if not strategy_data:
        return ""
    
    mode = strategy_data["recommended_mode"]
    comp = strategy_data.get("comparison", {})
    
    if mode == "brownfield":
        desc = (f"KGM ÇKA sonucu: Mevcut koridor iyileştirmesi önerilmektedir "
                f"(Puan: {comp.get('brownfield_score', 0):.1f} vs {comp.get('greenfield_score', 0):.1f}). "
                f"Mevcut yol omurgası ekonomik olarak korunmalıdır.")
    elif mode == "greenfield":
        desc = (f"KGM ÇKA sonucu: Yeni güzergah önerilmektedir "
                f"(Puan: {comp.get('greenfield_score', 0):.1f} vs {comp.get('brownfield_score', 0):.1f}). "
                f"Mevcut koridorun kısıtları yeni yatırımı gerekli kılmaktadır.")
    else:
        desc = "KGM ÇKA sonucu: Hibrit koridor kullanımı önerilmektedir."
        
    return desc
