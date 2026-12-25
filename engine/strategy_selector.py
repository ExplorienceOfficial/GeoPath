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


def _decision_cost(route, min_user, user_weight):
    """
    Karara esas maliyet (M₺): idarenin 20 yıllık gideri + en kısa seçeneğe göre fazladan
    taşıt işletme gideri. Her seçenekte ortak olan taşıt gideri katılırsa toplamın %80'ini
    oluşturur ve iki kat pahalı bir yol bile "neredeyse eşit" görünür.
    """
    agency = route.get("agency_npv_million_tl") or route.get("cost_million_tl", 0)
    return agency + user_weight * (route.get("user_npv_million_tl", 0) - min_user)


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


LABELS = {"existing": "Mevcut yol ağırlıklı", "brownfield": "Karma güzergâh", "greenfield": "Yeni güzergâh"}
CRITERIA = {"economic": "Ekonomik verimlilik", "safety": "Trafik güvenliği", "environmental": "Çevresel etki",
            "social": "Sosyal etki", "engineering": "Mühendislik uygunluğu"}


def rank_strategies(routes, user_weight=0.5):
    """
    Seçenekleri beş ölçütle puanlar. routes: {mod: rota}. Mevcut yol önceliği
    (BROWNFIELD_BONUS × mevcut yolu kullanma oranı) ayrı bir kalem olarak raporlanır.
    """
    mu = min(r.get("user_npv_million_tl", 0) for r in routes.values())
    dc = {m: _decision_cost(r, mu, user_weight) for m, r in routes.items()}
    low = max(min(dc.values()), 0.01)
    rows = {}
    for m, r in routes.items():
        crit = {"economic": round(100 * low / max(dc[m], 0.01)), "safety": _score_safety(r),
                "environmental": _score_environmental(r), "social": _score_social(r),
                "engineering": _score_engineering(r)}
        score = sum(crit[k] * w for k, w in KGM_CRITERIA_WEIGHTS.items())
        bonus = BROWNFIELD_BONUS * r.get("road_usage_ratio", 0)
        # Standart ihlali olan seçenek, ihlalsiz seçenek varken önerilmez.
        rows[m] = {"mode": m, "label": LABELS.get(m, m), "criteria": crit, "score": round(score, 1),
                   "bonus": round(bonus, 1), "total": round(score + bonus - 15 * min(3, r.get("geometry_violations", 0)), 1),
                   "decision_cost": round(dc[m], 1), "cost": r.get("cost_million_tl"),
                   "distance_km": r.get("distance_km"), "road_usage": r.get("road_usage_ratio", 0)}
    order = sorted(rows, key=lambda m: -rows[m]["total"])
    a, b = rows[order[0]], rows[order[1]]
    reasons = [f"{a['label']} {a['total']:.0f} puanla önde; en yakın seçenek {b['label'].lower()} {b['total']:.0f} puan."]
    if a["bonus"] >= 1:
        reasons.append(f"Güzergâhın %{a['road_usage'] * 100:.0f}'i mevcut yolu kullanıyor (+{a['bonus']:.0f} öncelik puanı).")
    for k, name in CRITERIA.items():
        d = a["criteria"][k] - b["criteria"][k]
        if abs(d) > 10:
            reasons.append(f"{name}: {(a if d > 0 else b)['label'].lower()} {abs(d):.0f} puan daha iyi.")
    return {"recommended_mode": order[0], "order": order, "options": [rows[m] for m in order],
            "confidence": round(min(0.95, 0.5 + (a["total"] - b["total"]) / 60), 2),
            "reasoning": reasons, "criteria_weights": KGM_CRITERIA_WEIGHTS, "criteria_labels": CRITERIA}


def get_strategy_description(s):
    if not s:
        return ""
    return f"{s['options'][0]['label']} öneriliyor. " + " ".join(s["reasoning"])
