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


# Mevcut yolu kullanma önceliği (güzergâhın tamamı mevcut yoldaysa eklenen ÇKA puanı)
BROWNFIELD_BONUS = 35.0

# KGM Strateji Geliştirme — Kriter Ağırlıkları
KGM_CRITERIA_WEIGHTS = {
    "economic":     0.40,  # Ekonomik Verimlilik (LCCA NPV / BCR karşılaştırması)
    "safety":       0.20,  # Trafik Güvenliği (geometrik uyumdan türetilen kaza riski)
    "environmental":0.15,  # Çevresel Etki (ÇED — vejetasyon, koruma alanı, hidroloji)
    "social":       0.15,  # Sosyal Etki (yerleşim kesişimi, kamulaştırma ihtiyacı)
    "engineering":  0.10,  # Mühendislik Uygunluğu (eğim, kurp standartlarına uyum)
}


def _score_economic(route, best_npv):
    """En düşük yaşam döngüsü maliyetli seçenek 100 alır, diğeri oranla düşer."""
    npv = route.get("total_npv_million_tl") or route.get("cost_million_tl", 0)
    return round(100 * best_npv / npv) if npv > 0 else 0


def _score_safety(route):
    """Eğim ve kurp güvenliği (engine.safety_ops güvenlik skoru varsa o kullanılır)."""
    if route.get("safety_score") is not None:
        return round(route["safety_score"])
    g = route.get("max_slope_pct", 0)
    return max(10, round(95 - max(0, g - 4) * 12))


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
    """Standart ihlalleri ve büyük sanat yapısı ihtiyacı puanı düşürür."""
    s = 100 - 12 * route.get("geometry_violations", 0)
    km = max(route.get("distance_km", 1), 0.1)
    s -= min(30, 100 * route.get("structure_km", 0) / km)
    return max(0, round(s))


def evaluate_strategies(greenfield_path, brownfield_path, layers, road_class="devlet_yolu_2"):
    """
    KGM Strateji Geliştirme Dairesi — Çok Kriterli Analiz (ÇKA)
    
    Her alternatif için 5 kriter puanı hesaplanır, ağırlıklı toplam ile
    en yüksek puanı alan alternatif önerilir.
    
    Mevcut yol önceliği (BROWNFIELD_BONUS) ayrı bir kalem olarak raporlanır.
    """
    if not greenfield_path or not brownfield_path:
        return None

    npv = [r.get("total_npv_million_tl") or r.get("cost_million_tl", 0)
           for r in (greenfield_path, brownfield_path)]
    best_npv = min(npv)

    # ── Her Alternatif İçin 5 Kriter Puanı ──
    g_scores = {
        "economic":      _score_economic(greenfield_path, best_npv),
        "safety":        _score_safety(greenfield_path),
        "environmental": _score_environmental(greenfield_path, layers),
        "social":        _score_social(greenfield_path),
        "engineering":   _score_engineering(greenfield_path),
    }
    
    b_scores = {
        "economic":      _score_economic(brownfield_path, best_npv),
        "safety":        _score_safety(brownfield_path),
        "environmental": _score_environmental(brownfield_path, layers),
        "social":        _score_social(brownfield_path),
        "engineering":   _score_engineering(brownfield_path),
    }
    
    # ── Ağırlıklı Toplam (KGM ÇKA Skoru) ──
    g_total = sum(g_scores[k] * KGM_CRITERIA_WEIGHTS[k] for k in KGM_CRITERIA_WEIGHTS)
    b_total = sum(b_scores[k] * KGM_CRITERIA_WEIGHTS[k] for k in KGM_CRITERIA_WEIGHTS)
    
    # Proje tercihi: altta hazır bir yol varsa (köy yolu bile olsa) onu kullanmak şiddetle
    # tercih edilir. Avantaj, güzergâhın gerçekten mevcut yolu kullanan oranıyla çarpılır;
    # raporda ÇKA puanına karıştırılmadan ayrıca gösterilir.
    bonus = BROWNFIELD_BONUS * brownfield_path.get("road_usage_ratio", 0)
    b_raw = b_total
    b_total += bonus
    
    # ── Karar ──
    reasons = []
    
    if b_total >= g_total:
        recommendation = "brownfield"
        confidence = min(0.95, 0.5 + (b_total - g_total) / 100)
        reasons.append(f"Mevcut koridor kullanımı makul bulundu. ÇKA: Mevcut {b_raw:.1f} + {bonus:.0f} mevcut yol önceliği, Yeni {g_total:.1f}")
    else:
        recommendation = "greenfield"
        confidence = min(0.95, 0.5 + (g_total - b_total) / 100)
        reasons.append(f"Yeni güzergah belirgin şekilde daha verimli. ÇKA puanı ({g_total:.1f}) > Mevcut koridor ({b_raw:.1f} + {bonus:.0f} öncelik)")
    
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
            "brownfield_score": round(b_raw, 1),
            "brownfield_bonus": round(bonus, 1),
            "greenfield_criteria": g_scores,
            "brownfield_criteria": b_scores,
            "criteria_weights": KGM_CRITERIA_WEIGHTS,
            "greenfield_npv": round(npv[0], 1),
            "brownfield_npv": round(npv[1], 1),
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
