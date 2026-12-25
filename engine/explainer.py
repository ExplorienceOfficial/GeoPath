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


def _confidence_level(data_sources, pct=None):
    """Veri güven puanı (toplayıcıdan gelir) ve açıklaması."""
    if not data_sources:
        return 0, "Veri kaynağı bilgisi yok"
    main = {k: v for k, v in data_sources.items() if k not in ("seismic_usgs", "seismic_afad")}
    ok = sum("Alınamadı" not in v for v in main.values())
    pct = round(ok / len(main) * 100) if pct is None else pct
    return pct, f"{ok}/{len(main)} katman için veri alındı; tahmine dayalı katmanlar puanı düşürür"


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

def explain_route_selection(route, layers, weights, data_sources, season_info=None,
                            confidence_score=None):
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
    confidence_pct, confidence_text = _confidence_level(data_sources, confidence_score)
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

    if max_slope > 8:
        slope_comment = (f"Uçlar arasındaki kot farkı nedeniyle yol eğimi %{max_slope}'e çıkıyor; "
                         "ara durak ekleyerek güzergâhı uzatmak eğimi düşürür. ")
    elif max_slope > 5:
        slope_comment = f"Yolun boyuna eğimi en çok %{max_slope}; uzun rampalarda ağır taşıtlar yavaşlar. "
    else:
        slope_comment = f"Yolun boyuna eğimi en çok %{max_slope}; rahat bir profil. "
    elev_comment = f"Toplam tırmanma {total_ascent:.0f} m, iniş {total_descent:.0f} m. "

    return (
        f"{emoji} Güzergâh **{distance_km:.1f} km** uzunluğunda; genel risk seviyesi **{level}** "
        f"({risk_score}/100).\n\n"
        f"Yol bulucu her hareketin yaşam döngüsü maliyetini (inşaat, toprak işi, köprü/tünel, "
        f"kamulaştırma, doğal risk, taşıt işletme gideri) toplayıp en ucuz koridoru seçti. "
        f"Risk katmanları içinde en belirleyici olan **{dominant_name}**.\n\n"
        f"{slope_comment}{elev_comment}\n\n"
        f"Tahmini yatırım **{cost_tl} Milyon ₺**; tasarımdan çıkan metrajların birim fiyatlarla "
        f"çarpımıdır. Ön fizibilite düzeyindedir, kesin keşif yerine geçmez."
    )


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
            "high": "Dik yamaçlar; büyük kazı-dolgu, viyadük veya tünel ihtiyacı doğurur. "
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
    """Motorun izlediği adımlar ve bu güzergâhtaki sonuçları."""
    d = route.get("design_summary", {})
    risk = route.get("risk_score", 0)
    out = []

    def add(title, icon, desc, why, kind="info"):
        out.append({"step": len(out) + 1, "title": title, "icon": icon, "description": desc,
                    "reasoning": why, "type": kind})

    add("Coğrafi Verilerin Toplanması", "satellite_alt",
        "Yükseklik modeli, OpenStreetMap (yol, akarsu, yerleşim, arazi örtüsü), deprem katalogları "
        "ve NASA FIRMS yangın verisi indirildi.",
        "Alınamayan kaynak olursa Veri Kaynakları panelinde açıkça belirtilir; yerine rastgele veri konmaz.")
    add("Maliyet Yüzeyi", "grid_on",
        "Her hücre için yeni yol ve mevcut yolu iyileştirme maliyeti (M₺/km) hesaplandı.",
        "Eğimli yamaçta hafriyat, suda köprü, yerleşimde kamulaştırma bedeli maliyeti yükseltir; "
        "yasak bölgeler tamamen kapatılır.")
    add("Koridor Araması (A*)", "route",
        f"En düşük yaşam döngüsü maliyetli koridor bulundu; "
        f"%{round(route.get('road_usage_ratio', 0) * 100)}'i mevcut yol üzerinde.",
        "Arama yön bilgisini de taşır; böylece keskin dönüş ve kavşak maliyetleri hesaba katılır.",
        "success")
    add("Yatay Geometri", "gesture",
        f"{d.get('curves', 0)} kurp klotoid–daire–klotoid olarak tasarlandı; en küçük yarıçap "
        f"{d.get('min_radius') or '—'} m, tasarım hızı {d.get('design_speed', '—')} km/sa.",
        "Haritada gördüğünüz çizgi tasarlanan eksenin kendisidir; metraj ve CAD çıktıları da ondan üretilir.",
        "warning" if d.get("radius_violations") else "success")
    add("Düşey Geometri", "terrain",
        f"Kırmızı kot doğrusal programlama ile optimize edildi: en büyük eğim "
        f"%{route.get('max_slope_pct', 0)} (sınır %{d.get('grade_limit', '—')}), arazide en dik eğim "
        f"%{route.get('terrain_max_slope_pct', '—')}.",
        "Yarma, dolgu, viyadük ve tünel maliyetleri birlikte en aza indirilir; eğim ve düşey kurp "
        "koşulları çözümün içindedir.", "warning" if d.get("grade_violation") else "success")
    if d.get("structures"):
        add("Sanat Yapıları", "architecture", d["structures"],
            "Köprüler akarsu kesişimlerinden, viyadük ve tüneller kırmızı kot ile arazi farkından belirlenir.")
    add("Risk Değerlendirmesi", "shield", f"Güzergâh boyunca birleşik risk skoru **{risk}/100**.",
        "Katmanların eksen üzerindeki değerlerinin ağırlıklı birleşimidir; en kötü kesimler ayrıca hesaba katılır.",
        "success" if risk < 40 else "warning" if risk < 65 else "danger")
    if season_info:
        add(f"Mevsim Etkisi ({season_info.get('label', '')})", "calendar_month",
            " | ".join(season_info.get("negative", [])[:2]) or "Belirgin olumsuz etki yok",
            "Mevsim çarpanları zemin, su ve bitki örtüsü riskine uygulanır.")
    return out


def _explain_data_sources(data_sources):
    """Kaynak bazında güvenilirlik."""
    out = []
    for key, source in (data_sources or {}).items():
        if key in ("seismic_usgs", "seismic_afad"):
            continue
        if "Alınamadı" in source:
            rel, cls, det = "Alınamadı", "disabled", "Servise ulaşılamadı; katman güzergâh seçimini etkilemedi."
        elif "tahmin" in source:
            rel, cls, det = "Orta (tahmin)", "low", "Ölçüm değil, diğer katmanlardan türetilmiş ön tahmindir."
        else:
            rel, cls, det = "Yüksek", "high", "Açık veri kaynağından bu analiz için alındı."
        out.append({"key": key, "name": LAYER_NAMES_TR.get(key, key.replace("_", " ").title()),
                    "source": source, "reliability": rel, "reliability_class": cls, "detail": det})
    return out


def _explain_cost(route, layer_costs):
    """Maliyetin nereden geldiği: en büyük kalemler ve mevcut yol etkisi."""
    cost = route.get("cost_data", {})
    total = cost.get("grand_total") or route.get("cost_million_tl", 0)
    out = [{"title": "Yöntem", "icon": "calculate",
            "text": "Kalemler, tasarımdan ölçülen miktarların (m³, m², ha, m) birim fiyatlarla çarpımıdır; "
                    "toplam, kalemlerin toplamına eşittir."}]
    top = sorted(cost.get("items", []), key=lambda i: -i["total"])[:3]
    if top and total:
        out.append({"title": "En Büyük Kalemler", "icon": "bar_chart",
                    "text": " · ".join(f"**{i['name']}** {i['total']} M₺ (%{i['total'] / total * 100:.0f})" for i in top)})
    if route.get("road_usage_ratio", 0) > 0.02:
        out.append({"title": "Mevcut Yol Kullanımı", "icon": "add_road",
                    "text": f"{route.get('on_road_km', 0):.1f} km mevcut yol iyileştirilecek, "
                            f"{route.get('off_road_km', 0):.1f} km yeni yol yapılacak."})
    km = route.get("distance_km", 0)
    if km:
        out.append({"title": "Toplam", "icon": "payments",
                    "text": f"**{km:.1f} km** → **{total} Milyon ₺** (km başına {total / km:.1f} M₺)."})
    return out


def _generate_suggestions(route, layer_costs, weights, season_info):
    """AI'ın iyileştirme önerilerini üretir."""
    suggestions = []
    risk_score = route.get("risk_score", 0)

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
