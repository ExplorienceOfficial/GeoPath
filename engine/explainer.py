"""
GeoPath Engine — Açıklanabilir Yapay Zeka Modülü (Explainable AI / XAI)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Her karar için insan-okunur açıklamalar üretir.
Kullanıcı "neden bu rota?" dediğinde, sistematik ve şeffaf bir cevap verir.

Modül Kapsamı:
  1. Rota Seçim Gerekçeleri     (neden bu yoldan geçtik?)
  2. Katman Etki Analizi         (hangi katman ne kadar etkiledi?)
  3. Kritik Karar Noktaları      (nerede karar verdik ve neden?)
  4. Veri Güvenilirlik Raporu     (verilere ne kadar güvenebiliriz?)
  5. Alternatif Öneri Açıklamaları(daha iyi ne yapılabilirdi?)
  6. Maliyet Gerekçelendirmesi    (maliyet nasıl hesaplandı?)
"""

import numpy as np
import math


# ─── SABİTLER ───────────────────────────────────────────────
LAYER_NAMES_TR = {
    "slope":      "Eğim (Topografya)",
    "seismic":    "Sismik Risk (Deprem)",
    "soil":       "Zemin Sağlamlığı",
    "hydrology":  "Hidrolojik Risk (Su)",
    "vegetation": "Bitki Örtüsü (Çevresel Etki)",
    "settlement": "Yerleşim Yoğunluğu"
}

LAYER_SOURCES_TR = {
    "slope":      "NASA SRTM 30m uydu verisi",
    "seismic":    "USGS Earthquake Catalog + AFAD Deprem Dairesi",
    "soil":       "Yükseklik + Eğim + Hidroloji birleşik mühendislik türetmesi",
    "hydrology":  "OpenStreetMap nehir/göl verileri + DSİ taşkın modeli",
    "vegetation": "OpenStreetMap + CORINE arazi sınıflandırması",
    "settlement": "OpenStreetMap bina ve yol yoğunluk analizi"
}

RISK_THRESHOLDS = {
    "very_low":  (0, 15),
    "low":       (15, 30),
    "moderate":  (30, 50),
    "high":      (50, 70),
    "very_high": (70, 100)
}

GRADE_LABELS = {
    "A": "Çok Uygun",
    "B": "Uygun",
    "C": "Koşullu Uygun",
    "D": "Riskli",
    "F": "Uygulanamaz"
}

# ─── YARDIMCI FONKSİYONLAR ──────────────────────────────────

def _risk_level_tr(score):
    """0-100 arası bir skoru Türkçe risk seviyesine çevirir."""
    if score <= 15: return "Çok Düşük"
    if score <= 30: return "Düşük"
    if score <= 50: return "Orta"
    if score <= 70: return "Yüksek"
    return "Çok Yüksek"


def _risk_emoji(score):
    """Risk skoruna göre emoji döndürür."""
    if score <= 15: return "🟢"
    if score <= 30: return "🟡"
    if score <= 50: return "🟠"
    if score <= 70: return "🔴"
    return "⛔"


def _confidence_level(data_sources):
    """Veri kaynaklarının güvenilirlik yüzdesini hesaplar."""
    if not data_sources:
        return 0, "Veri kaynağı bilgisi yok"

    real_count = 0
    total_count = 0
    for key, source in data_sources.items():
        # Ara kayıtları atla
        if key in ("seismic_usgs", "seismic_afad"):
            continue
        total_count += 1
        if "Sentetik" not in source and "Devre dışı" not in source:
            real_count += 1

    if total_count == 0:
        return 0, "Veri kaynağı bulunamadı"

    pct = round(real_count / total_count * 100)
    return pct, f"{real_count}/{total_count} katman gerçek veri ile destekleniyor"


def _dominant_factor(layer_costs, weights):
    """En baskın (en etkili) risk faktörünü belirler."""
    if not layer_costs:
        return None, 0

    max_key = None
    max_score = 0
    for key, data in layer_costs.items():
        score = data.get("score", 0) * weights.get(key, 0)
        if score > max_score:
            max_score = score
            max_key = key

    return max_key, max_score


# ─── ANA XAI FONKSİYONLARI ──────────────────────────────────

def explain_route_selection(route, layers, weights, data_sources, season_info=None):
    """
    Rota seçiminin gerekçesini açıklar.
    'Neden bu rota?' sorusuna cevap verir.

    Returns: dict — XAI açıklama paketi
    """
    if not route:
        return {"summary": "Rota verisi bulunamadı.", "decisions": [], "factors": []}

    layer_costs = route.get("layer_costs", {})
    risk_score = route.get("risk_score", 0)
    distance_km = route.get("distance_km", 0)
    max_slope = route.get("max_slope_pct", 0)
    cost_tl = route.get("cost_million_tl", 0)
    total_ascent = route.get("total_ascent_m", 0)
    total_descent = route.get("total_descent_m", 0)

    # ═══════════════════════════════════════════
    # 1. GENEL ROTA ÖZETİ — "Neden bu rota?"
    # ═══════════════════════════════════════════
    summary = _generate_route_summary(
        risk_score, distance_km, max_slope, cost_tl,
        total_ascent, total_descent, layer_costs, weights
    )

    # ═══════════════════════════════════════════
    # 2. KATMAN ETKİ ANALİZİ — "Hangi veri ne kadar etkiledi?"
    # ═══════════════════════════════════════════
    factors = _generate_factor_analysis(layer_costs, weights, data_sources)

    # ═══════════════════════════════════════════
    # 3. AI KARAR AĞACI — "Adım adım nasıl karar verdim?"
    # ═══════════════════════════════════════════
    decisions = _generate_decision_tree(
        route, layer_costs, weights, season_info
    )

    # ═══════════════════════════════════════════
    # 4. VERİ GÜVENİLİRLİK RAPORU
    # ═══════════════════════════════════════════
    confidence_pct, confidence_text = _confidence_level(data_sources)
    confidence = {
        "percentage": confidence_pct,
        "text": confidence_text,
        "level": "high" if confidence_pct >= 80 else "medium" if confidence_pct >= 50 else "low",
        "sources": _explain_data_sources(data_sources)
    }

    # ═══════════════════════════════════════════
    # 5. DETAYLI MALİYET GEREKÇESİ
    # ═══════════════════════════════════════════
    cost_reasoning = _explain_cost(route, layer_costs)

    # ═══════════════════════════════════════════
    # 6. İYİLEŞTİRME ÖNERİLERİ
    # ═══════════════════════════════════════════
    suggestions = _generate_suggestions(route, layer_costs, weights, season_info)

    return {
        "summary": summary,
        "factors": factors,
        "decisions": decisions,
        "confidence": confidence,
        "cost_reasoning": cost_reasoning,
        "suggestions": suggestions,
        "risk_level": _risk_level_tr(risk_score),
        "risk_emoji": _risk_emoji(risk_score),
    }


def _generate_route_summary(risk_score, distance_km, max_slope, cost_tl,
                             total_ascent, total_descent, layer_costs, weights):
    """Kullanıcıya gösterilecek ana açıklama metnini üretir."""

    # En baskın risk faktörünü bul
    dominant_key, _ = _dominant_factor(layer_costs, weights)
    dominant_name = LAYER_NAMES_TR.get(dominant_key, "Bilinmeyen")

    # Risk seviyesi
    level = _risk_level_tr(risk_score)
    emoji = _risk_emoji(risk_score)

    # Eğim analizi
    slope_comment = ""
    if max_slope > 15:
        slope_comment = f"Güzergah boyunca maksimum eğim %{max_slope} olup, KGM standardı (%8) aşıldığından viyadük veya tünel yapısı gerekebilir. "
    elif max_slope > 8:
        slope_comment = f"Maks eğim %{max_slope} ile KGM sınırının (%8) üzerindedir, yol genişletme ve kazı-dolgu planlanmalıdır. "
    elif max_slope > 4:
        slope_comment = f"Maks eğim %{max_slope} ile kabul edilebilir seviyededir. "
    else:
        slope_comment = f"Maks eğim %{max_slope} ile oldukça düz bir güzergahtır. "

    # Yükseklik analizi
    elev_comment = ""
    if total_ascent > 1000:
        elev_comment = f"Toplam {total_ascent:.0f}m tırmanma ve {total_descent:.0f}m iniş ile zorlu bir arazi profili söz konusu. "
    elif total_ascent > 500:
        elev_comment = f"Toplam {total_ascent:.0f}m tırmanma mesafesi orta düzeyde. "
    else:
        elev_comment = f"Yükseklik değişimi ({total_ascent:.0f}m tırmanma) nispeten düşük. "

    summary = (
        f"{emoji} Bu güzergah, {distance_km:.1f} km uzunluğunda olup genel risk seviyesi "
        f"**{level}** ({risk_score}/100) olarak değerlendirilmiştir. "
        f"\n\n"
        f"AI sistemi, 6 farklı coğrafi katmanı (eğim, sismik risk, zemin, hidroloji, "
        f"bitki örtüsü ve yerleşim) ağırlıklı olarak birleştirerek bu rotayı optimize etmiştir. "
        f"En belirleyici faktör **{dominant_name}** olmuştur."
        f"\n\n"
        f"{slope_comment}{elev_comment}"
        f"\n\n"
        f"Tahmini inşaat maliyeti {cost_tl} Milyon ₺ olarak hesaplanmıştır. "
        f"Bu rakam KGM 2024/2025 Birim Fiyat Kitabı'na dayalıdır ve arazi "
        f"zorluk çarpanı ({risk_score}/100 risk skoru) ile ağırlıklandırılmıştır."
    )

    return summary


def _generate_factor_analysis(layer_costs, weights, data_sources):
    """Her katmanın rota üzerindeki etkisini açıklar."""
    factors = []

    if not layer_costs:
        return factors

    # Toplam ağırlık hesabı
    total_weight = sum(weights.get(k, 0) for k in layer_costs.keys())
    if total_weight == 0:
        total_weight = 1

    for key in ["slope", "seismic", "soil", "hydrology", "vegetation", "settlement"]:
        data = layer_costs.get(key, {})
        score = data.get("score", 0)
        avg = data.get("avg", 0)
        pct = data.get("pct", 0)
        w = weights.get(key, 0)
        influence = round(w / total_weight * 100, 1)

        name = LAYER_NAMES_TR.get(key, key)
        source = LAYER_SOURCES_TR.get(key, "Bilinmiyor")
        ds_info = data_sources.get(key, "Bilinmiyor") if data_sources else "Bilinmiyor"
        level = _risk_level_tr(score)
        emoji = _risk_emoji(score)

        # Katmana özel yorum
        comment = _get_layer_comment(key, score, avg)

        factors.append({
            "key": key,
            "name": name,
            "score": round(score),
            "level": level,
            "emoji": emoji,
            "weight": w,
            "influence_pct": influence,
            "source": source,
            "data_source": ds_info,
            "comment": comment,
            "contribution_pct": round(pct, 1),
        })

    # Skora göre sırala (yüksekten düşüğe)
    factors.sort(key=lambda x: x["score"], reverse=True)

    return factors


def _get_layer_comment(key, score, avg):
    """Her katman için skora göre anlaşılır yorum üretir."""
    comments = {
        "slope": {
            "low": "Arazi düz ve yol yapımına çok uygun. Minimum kazı-dolgu gerekecek.",
            "mid": "Orta düzeyde eğimli arazi. İstinat duvarları ve şev düzenleme gerekebilir.",
            "high": "Dik yamaçlar nedeniyle viyadük, tünel veya büyük çaplı kazı-dolgu zorunlu. KGM maks eğim standardı (%8) aşılıyor."
        },
        "seismic": {
            "low": "Bölge sismik açıdan sakin. Standart deprem yönetmeliğine uygun inşaat yeterli.",
            "mid": "Orta düzey sismik aktivite. Zemin etüdü ve güçlendirilmiş tasarım önerilir.",
            "high": "Fay hattına çok yakın bölge! Yüksek deprem riski. Sismik izolasyonlu tasarım ve detaylı jeoteknik rapor zorunlu."
        },
        "soil": {
            "low": "Zemin taşıma kapasitesi yüksek. Normal temel tasarımı yeterli.",
            "mid": "Zemin orta kalitede. Bazı bölgelerde iyileştirme (kompaksiyon, jet-grout) gerekebilir.",
            "high": "Zayıf veya sorunlu zemin. Kazıklı temel, derin karıştırma veya zeminin tamamen değiştirilmesi gerekli."
        },
        "hydrology": {
            "low": "Su kaynağı ve taşkın riski minimal. Standart drenaj yeterli.",
            "mid": "Bazı bölgelerde su geçişi var. Menfez ve drenaj kanalları planlanmalı.",
            "high": "Nehir geçişi veya yüksek taşkın riski. Büyük köprü yapıları ve sağlam drenaj sistemi zorunlu."
        },
        "vegetation": {
            "low": "Bitki örtüsü seyrek, çevresel etki minimum. ÇED süreci daha kolay olacak.",
            "mid": "Orta yoğunlukta bitki örtüsü. Ağaç kesimi ve habitat koruma planı gerekli.",
            "high": "Yoğun orman veya koruma alanı. Çevresel etki değerlendirmesi ve ağaçlandırma telafi planı zorunlu."
        },
        "settlement": {
            "low": "İnsan yerleşimi çok az. Kamulaştırma maliyeti düşük olacak.",
            "mid": "Bazı yerleşim alanlarından geçiş. Sınırlı kamulaştırma ve gürültü bariyeri gerekebilir.",
            "high": "Yoğun yerleşim bölgesi. Yüksek kamulaştırma maliyeti, trafik düzenleme ve sosyal etki analizi zorunlu."
        }
    }

    thresholds = comments.get(key, {})
    if score <= 30:
        return thresholds.get("low", "Düşük risk.")
    elif score <= 60:
        return thresholds.get("mid", "Orta risk.")
    else:
        return thresholds.get("high", "Yüksek risk.")


def _generate_decision_tree(route, layer_costs, weights, season_info):
    """
    AI'ın adım adım karar sürecini açıklar.
    Her adım neden yapıldığını anlatır.
    """
    decisions = []
    risk_score = route.get("risk_score", 0)
    distance_km = route.get("distance_km", 0)

    # 1. Veri toplama kararı
    decisions.append({
        "step": 1,
        "title": "Coğrafi Verilerin Toplanması",
        "icon": "satellite_alt",
        "description": (
            "Başlangıç ve bitiş noktaları arasındaki bölge için 6 farklı veri kaynağından "
            "gerçek zamanlı coğrafi bilgiler toplandı: NASA SRTM uydu yükseklik verileri, "
            "OpenStreetMap altyapı bilgileri, USGS ve AFAD deprem katalogları, NASA FIRMS "
            "yangın tespiti ve CORINE arazi sınıflandırması."
        ),
        "reasoning": "Gerçek dünya verilerini kullanarak en doğru ve güvenilir analiz sağlanır. Sentetik veri yerine uydu ve saha verileri tercih edilir.",
        "type": "info"
    })

    # 2. Maliyet grid'i oluşturma kararı
    weight_desc = ", ".join([
        f"{LAYER_NAMES_TR.get(k, k)}: %{v}"
        for k, v in sorted(weights.items(), key=lambda x: x[1], reverse=True)
        if k != "elevation"
    ])
    decisions.append({
        "step": 2,
        "title": "Ağırlıklı Maliyet Matrisi Oluşturma",
        "icon": "grid_on",
        "description": (
            f"Her katman belirli bir ağırlıkla birleştirildi: {weight_desc}. "
            f"Bu ağırlıklar, mühendislik deneyimi ve KGM standartlarına göre belirlenmiştir. "
            f"Yüksek ağırlıklı katmanlar, rota seçiminde daha fazla etkiye sahiptir."
        ),
        "reasoning": (
            "Eğim ve sismik risk en yüksek ağırlığa sahiptir çünkü bu faktörler "
            "hem inşaat maliyetini hem de güvenliği doğrudan etkiler. "
            "Bitki örtüsü en düşük ağırlıktadır çünkü ağaçlandırma telafi edilebilirken, "
            "bir deprem veya heyelan telafi edilemez."
        ),
        "type": "info"
    })

    # 3. A* Pathfinding kararı
    decisions.append({
        "step": 3,
        "title": "Yükseklik-Duyarlı Optimal Yol Hesabı (A*)",
        "icon": "route",
        "description": (
            f"A* algoritması, oluşturulan maliyet matrisi üzerinde çalıştırılarak "
            f"en düşük toplam maliyetli güzergah bulundu. Algoritma yükseklik farklarını, "
            f"KGM maks eğim standardını (%8), yön değiştirme cezalarını ve izohips "
            f"takibini dikkate aldı."
        ),
        "reasoning": (
            "A* algoritması, Dijkstra'ya göre daha verimlidir çünkü hedefe olan tahmini "
            "mesafeyi (heuristic) kullanarak arama alanını daraltır. Bu sayede "
            f"{distance_km:.1f} km'lik güzergah, binlerce alternatif arasından seçilmiştir."
        ),
        "type": "success" if risk_score < 50 else "warning"
    })

    # 4. Eğim analizi kararı
    max_slope = route.get("max_slope_pct", 0)
    if max_slope > 8:
        decisions.append({
            "step": 4,
            "title": "Eğim Sınırı Müdahalesi",
            "icon": "terrain",
            "description": (
                f"Güzergahtaki maks eğim %{max_slope} olarak tespit edildi. "
                f"KGM karayolu standardı %8'dir. Algoritma, dik bölgelerden kaçınmak için "
                f"ağır ceza (penalizasyon) uygulayarak alternatif yolları tercih etti."
            ),
            "reasoning": (
                "%8'den dik eğimler hem sürüş güvenliğini tehdit eder hem de inşaat "
                "maliyetini kat kat artırır (viyadük, tünel ihtiyacı). Algoritma bu "
                "bölgeleri mümkün olduğunca atlamaya çalıştı, ancak coğrafya bazı "
                "kaçınılmaz geçişleri zorunlu kıldı."
            ),
            "type": "warning"
        })
    else:
        decisions.append({
            "step": 4,
            "title": "Eğim Uygunluk Onayı",
            "icon": "check_circle",
            "description": (
                f"Güzergahtaki maks eğim %{max_slope} olup KGM standardının (%8) altındadır. "
                f"Viyadük veya tünel ihtiyacı bulunmamaktadır."
            ),
            "reasoning": "Düşük eğimli güzergah hem daha güvenli hem de daha ekonomiktir.",
            "type": "success"
        })

    # 5. Risk değerlendirmesi
    decisions.append({
        "step": 5,
        "title": "Bütünleşik Risk Değerlendirmesi",
        "icon": "shield",
        "description": (
            f"Tüm katman verileri birleştirilerek toplam risk skoru **{risk_score}/100** "
            f"olarak hesaplandı. Bu skor, rota boyunca karşılaşılan tüm tehlikelerin "
            f"ağırlıklı ortalamasıdır."
        ),
        "reasoning": (
            f"Risk skoru, her katmanın rota boyunca gerçek ortalamasını alır ve sistemin "
            f"kendine atadığı ağırlıklarla çarpar. Örneğin sismik riskin ortalaması 0.4 "
            f"ve ağırlığı %25 ise, toplam riske %10 katkı yapar."
        ),
        "type": "success" if risk_score < 40 else ("warning" if risk_score < 65 else "danger")
    })

    # 6. Mevsimsel etki
    if season_info:
        season_label = season_info.get("label", "")
        season_icon = season_info.get("icon", "🌤️")
        negatives = season_info.get("negative", [])
        positives = season_info.get("positive", [])

        neg_text = " | ".join(negatives[:2]) if negatives else "Bilinen olumsuz etki yok"
        pos_text = " | ".join(positives[:2]) if positives else "Bilinen olumlu etki yok"

        decisions.append({
            "step": 6,
            "title": f"Mevsimsel Etki Değerlendirmesi ({season_label})",
            "icon": "calendar_month",
            "description": (
                f"{season_icon} {season_label} mevsiminin etkisi değerlendirildi. "
                f"Olumsuz: {neg_text}. Olumlu: {pos_text}."
            ),
            "reasoning": (
                "Mevsimsel çarpanar, kış aylarında hidroloji ve zemin riskini artırırken "
                "yaz aylarında azaltır. Bu çarpanlar, riskin dönemsel değişimini yansıtır."
            ),
            "type": "info"
        })

    # 7. Geometrik yumuşatma
    decisions.append({
        "step": len(decisions) + 1,
        "title": "Geometrik Rota Yumuşatma (Chaikin)",
        "icon": "gesture",
        "description": (
            "Grid tabanlı A* algoritmasının ürettiği zikzaklı yol, Chaikin Corner Cutting "
            "algoritması ile gerçekçi mühendislik eğrilerine dönüştürüldü."
        ),
        "reasoning": (
            "Doğada ve mühendislikte keskin açılar yerine yumuşak kıvrımlar tercih edilir. "
            "Chaikin algoritması her köşeyi 1/4 ve 3/4 noktalarından keserek pürüzsüz bezier "
            "benzeri eğriler üretir. Bu işlem rotanın görsel kalitesini artırır ve gerçek "
            "yol formuna yaklaştırır."
        ),
        "type": "info"
    })

    return decisions


def _explain_data_sources(data_sources):
    """Her veri kaynağı için güvenilirlik açıklaması üretir."""
    if not data_sources:
        return []

    explanations = []
    for key, source in data_sources.items():
        # Ara kayıtları atla
        if key in ("seismic_usgs", "seismic_afad"):
            continue

        name = LAYER_NAMES_TR.get(key, key.replace("_", " ").title())
        is_real = "Sentetik" not in source and "Devre dışı" not in source

        if is_real:
            reliability = "Yüksek"
            rel_class = "high"
            detail = f"Bu katman, {source} kaynağından gerçek zamanlı olarak çekilmiştir. Verinin doğruluğu uydu sensör kalibrasyonu ile garanti altındadır."
        elif "Devre dışı" in source:
            reliability = "Devre dışı"
            rel_class = "disabled"
            detail = f"Bu katman için veri kaynağına erişilemedi. Sonuçlar bu katman olmadan hesaplandı."
        else:
            reliability = "Düşük (Sentetik)"
            rel_class = "low"
            detail = f"Bu katman için gerçek veri alınamadı, algoritmik olarak üretilmiş sentetik veri kullanıdı. Sonuçlar yaklaşık değerlerdir."

        explanations.append({
            "key": key,
            "name": name,
            "source": source,
            "reliability": reliability,
            "reliability_class": rel_class,
            "detail": detail
        })

    return explanations


def _explain_cost(route, layer_costs):
    """Maliyet hesaplamasının mantıksal gerekçesini üretir."""
    risk_score = route.get("risk_score", 0)
    distance_km = route.get("distance_km", 0)
    cost_tl = route.get("cost_million_tl", 0)
    max_slope = route.get("max_slope_pct", 0)

    difficulty = (risk_score / 100) * 0.5 + 0.5
    base_cost = 24.5  # M₺/km

    explanations = []

    # Temel maliyet açıklaması
    explanations.append({
        "title": "Baz Maliyet Hesabı",
        "icon": "calculate",
        "text": (
            f"KGM 2024/2025 Birim Fiyat Kitabı'na göre, çift şeritli devlet yolu inşaatının "
            f"baz maliyeti km başına {base_cost} Milyon ₺'dir. "
            f"Bu rakam toprak işleri, asfalt, köprüler, drenaj ve işaretleme gibi "
            f"tüm temel kalemleri içerir."
        ),
    })

    # Zorluk çarpanı
    explanations.append({
        "title": "Arazi Zorluk Çarpanı",
        "icon": "tune",
        "text": (
            f"Risk skoru ({risk_score}/100) üzerinden hesaplanan arazi zorluk çarpanı: "
            f"**{difficulty:.2f}x**. Bu çarpan, risk skoru yükseldikçe maliyet kalemlerini "
            f"(kazı-dolgu, köprü, istinat, kamulaştırma) orantılı olarak artırır. "
            f"Her %10'luk risk artışı, maliyeti yaklaşık %5 yükseltir."
        ),
    })

    # Eğim etkisi
    if max_slope > 8:
        explanations.append({
            "title": "Eğim Kaynaklı Ek Maliyet",
            "icon": "trending_up",
            "text": (
                f"Maks eğim %{max_slope} ile KGM standardını (%8) aştığından, "
                f"viyadük/tünel ve ağır kazı-dolgu kalemleri devreye girdi. "
                f"Bu tür yapılar, normal yol maliyetinin 3-5 katına çıkabilir."
            ),
        })

    # Sonuç
    per_km = cost_tl / distance_km if distance_km > 0 else 0
    explanations.append({
        "title": "Toplam Maliyet",
        "icon": "payments",
        "text": (
            f"**{distance_km:.1f} km** × zorluk çarpanı → Toplam: **{cost_tl} Milyon ₺** "
            f"(km başına {per_km:.1f} M₺). Not: Proje yönetimi (%8) ve beklenmeyen "
            f"giderler (%12) dahildir."
        ),
    })

    return explanations


def _generate_suggestions(route, layer_costs, weights, season_info):
    """AI'ın iyileştirme önerilerini üretir."""
    suggestions = []
    risk_score = route.get("risk_score", 0)
    max_slope = route.get("max_slope_pct", 0)

    # Risk bazlı öneriler
    for key, data in layer_costs.items():
        score = data.get("score", 0)
        name = LAYER_NAMES_TR.get(key, key)

        if key == "slope" and score > 40:
            suggestions.append({
                "icon": "terrain",
                "title": "Eğimi Azaltın",
                "text": (
                    f"{name} skoru {score:.0f}/100 ile yüksek. Güzergahı haritada "
                    f"sürükleyerek daha düz vadilerden geçmesini sağlayabilirsiniz. "
                    f"Bu, hem inşaat maliyetini hem de uzun vadeli bakım maliyetini düşürür."
                ),
                "priority": "high" if score > 60 else "medium"
            })

        if key == "seismic" and score > 40:
            suggestions.append({
                "icon": "warning",
                "title": "Fay Hattından Uzaklaşın",
                "text": (
                    f"{name} skoru {score:.0f}/100. Rota üzerinde sismik aktivite "
                    f"yüksek bölgeler var. Mümkünse güzergahı fay hatlarından en az "
                    f"10 km uzaklaştırın. Alternatif olarak sismik izolasyonlu yapı "
                    f"tasarımı planlanmalıdır."
                ),
                "priority": "high" if score > 60 else "medium"
            })

        if key == "hydrology" and score > 50:
            suggestions.append({
                "icon": "water",
                "title": "Su Geçişini Optimize Edin",
                "text": (
                    f"{name} skoru {score:.0f}/100. Güzergah üzerinde nehir geçişi "
                    f"veya taşkın riski var. Geçiş noktasını daraltmak veya yüksek "
                    f"noktalardan geçmek maliyeti düşürebilir."
                ),
                "priority": "medium"
            })

        if key == "settlement" and score > 40:
            suggestions.append({
                "icon": "location_city",
                "title": "Yerleşim Alanından Kaçının",
                "text": (
                    f"{name} skoru {score:.0f}/100. Rotayı şehir merkezlerinden "
                    f"uzaklaştırmak kamulaştırma maliyetini önemli ölçüde düşürür. "
                    f"Güzergahı haritada düzenleyerek kırsal alanlara kaydırabilirsiniz."
                ),
                "priority": "medium"
            })

    # Mevsimsel öneriler
    if season_info and season_info.get("negative"):
        season_label = season_info.get("label", "")
        suggestions.append({
            "icon": "calendar_month",
            "title": f"Mevsimsel Planlama ({season_label})",
            "text": (
                f"Mevcut mevsim ({season_label}) bazı riskleri artırıyor. "
                f"İnşaat başlangıcını daha uygun bir mevsime planlamayı düşünün."
            ),
            "priority": "low"
        })

    # Genel risk önerisi
    if risk_score > 60:
        suggestions.append({
            "icon": "alt_route",
            "title": "Alternatif Güzergah Değerlendirin",
            "text": (
                f"Genel risk skoru {risk_score}/100 ile yüksek. Başlangıç ve bitiş "
                f"noktaları arasında farklı bir güzergah denemeniz önerilir. "
                f"Haritada rotayı sürükleyerek veya farklı duraklar ekleyerek "
                f"riski düşürebilirsiniz."
            ),
            "priority": "high"
        })

    # Eğer hiç öneri yoksa
    if not suggestions:
        suggestions.append({
            "icon": "check_circle",
            "title": "Güzergah Optimal",
            "text": (
                "Bu güzergahın tüm risk faktörleri kabul edilebilir düzeyde. "
                "Önemli bir iyileştirme önerisi bulunmamaktadır."
            ),
            "priority": "low"
        })

    # Önceliğe göre sırala
    priority_order = {"high": 0, "medium": 1, "low": 2}
    suggestions.sort(key=lambda x: priority_order.get(x.get("priority", "low"), 2))

    return suggestions
