"""
GeoPath Engine — Mevsimsel Etki Çarpanları (Seasonal Impact Modifiers)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Veri Kaynağı : İnşaat mühendisliği standartları ve iklim bilimi prensipleri
Lisans       : Kendi algoritmamız — ticari kısıtlama yoktur.

Her mevsim, her risk katmanının ağırlığını farklı etkiler:
  • Kış   : Don-çözülme döngüsü, çığ, buzlanma
  • İlkbahar : Kar erimesi, taşkın, zemin suya doygunluk
  • Yaz   : Kuraklık, orman yangını riski, düşük su
  • Sonbahar : Yoğun yağış, heyelan, zemin gevşemesi
"""

import numpy as np
import datetime


# ── Mevsimsel çarpan matrisi ──
# Her mevsim için her katmanın risk çarpanı
# > 1.0 = risk artışı (negatif etki)
# < 1.0 = risk azalması (pozitif etki / fırsat)
SEASONAL_MULTIPLIERS = {
    "winter": {
        "slope": 1.35,        # Buzlanma, dik yollarda kayma riski artar
        "seismic": 1.0,       # Deprem mevsimden bağımsız
        "soil": 1.25,         # Donmuş zemin, kazı zorluğu artar
        "hydrology": 0.7,     # Su kaynakları donmuş, taşkın riski düşer
        "vegetation": 0.3,    # Bitki inşaata engel değil (yaprak dökümü)
        "settlement": 1.0,    # Mevsimden bağımsız
    },
    "spring": {
        "slope": 1.15,        # Çamur kayması riski (erime suyu)
        "seismic": 1.0,
        "soil": 1.4,          # Zemin suya doygun, taşıma kapasitesi düşer
        "hydrology": 1.6,     # Kar erimesi + yağmur = sel/taşkın riski çok yüksek
        "vegetation": 0.7,    # Vejetasyon henüz sık değil
        "settlement": 1.0,
    },
    "summer": {
        "slope": 0.85,        # Kuru zemin, stabil yamaçlar (pozitif)
        "seismic": 1.0,
        "soil": 0.75,         # Kuru, sert zemin, iyi taşıma (pozitif)
        "hydrology": 0.5,     # Su seviyeleri düşük (pozitif)
        "vegetation": 1.3,    # Sık bitki örtüsü, temizleme maliyeti artar
        "settlement": 1.0,
    },
    "autumn": {
        "slope": 1.25,        # Islak yamaçlar, yaprak döküntüsü
        "seismic": 1.0,
        "soil": 1.2,          # Yağmur sonrası zemin yumuşar
        "hydrology": 1.3,     # Sonbahar yağışları, dere-nehir taşkını
        "vegetation": 0.8,    # Yaprak dökümü başladı
        "settlement": 1.0,
    },
}

# Mevsim açıklamaları (UI için)
SEASON_INFO = {
    "winter": {
        "label": "Kış",
        "icon": "❄️",
        "positive": [
            "Su kaynakları donmuş — taşkın riski minimum",
            "Bitki örtüsü engel oluşturmuyor — temizleme maliyeti düşük",
        ],
        "negative": [
            "Buzlanma nedeniyle dik yamaçlarda işçi güvenliği riski",
            "Donmuş zemin kazı maliyetini %25 artırır",
            "Çığ riski yüksek rakımlı bölgelerde tehlikeli",
        ],
    },
    "spring": {
        "label": "İlkbahar",
        "icon": "🌸",
        "positive": [
            "Bitki örtüsü henüz sık değil — arazi temizliği kolay",
        ],
        "negative": [
            "Kar erimesi + yağmur = sel riski çok yüksek",
            "Zemin suya doygun — temel kazı çökmesi tehlikesi",
            "Kuru dere yatakları tehlikeli su akışı gösterebilir",
            "Çamur kayması riski yamaçlarda yüksek",
        ],
    },
    "summer": {
        "label": "Yaz",
        "icon": "☀️",
        "positive": [
            "Zemin kuru ve sert — ideal kazı ve temel dökümü koşulları",
            "Su seviyeleri düşük — köprü inşaatı için uygun",
            "Yamaçlar stabil — dik güzergahlar daha güvenli",
        ],
        "negative": [
            "Orman yangını riski yüksek — ormanlık güzergahlarda dikkat",
            "Yoğun bitki örtüsü — arazi temizleme maliyeti artar",
        ],
    },
    "autumn": {
        "label": "Sonbahar",
        "icon": "🍁",
        "positive": [
            "Yaprak dökümü ile arazi görünürlüğü artar",
        ],
        "negative": [
            "Yoğun yağışlar zemin stabilitesini bozar",
            "Islak yamaçlarda heyelan tetiklenme riski",
            "Dere ve nehirlerde ani taşkın olasılığı",
        ],
    },
}


def detect_current_season():
    """Sistem tarihinden mevcut mevsimi otomatik belirler (Kuzey Yarıküre)."""
    month = datetime.datetime.now().month
    if month in (12, 1, 2):
        return "winter"
    elif month in (3, 4, 5):
        return "spring"
    elif month in (6, 7, 8):
        return "summer"
    else:
        return "autumn"


def apply_seasonal_modifiers(layers, season="auto"):
    """
    Tüm analiz katmanlarına mevsimsel çarpanları uygular.

    Parameters
    ----------
    layers : dict — {name: np.ndarray} formatında katman sözlüğü
    season : str — "winter", "spring", "summer", "autumn" veya "auto"

    Returns
    -------
    dict : Mevsimsel çarpanlar uygulanmış katman sözlüğü (orijinal değiştirilmez)
    """
    if season == "auto":
        season = detect_current_season()

    if season not in SEASONAL_MULTIPLIERS:
        print(f"[Seasonal] Geçersiz mevsim: {season}, varsayılan kullanılıyor")
        season = detect_current_season()

    multipliers = SEASONAL_MULTIPLIERS[season]
    info = SEASON_INFO.get(season, {})

    print(f"[Seasonal] Mevsim: {info.get('icon', '')} {info.get('label', season)}")

    modified = {}
    for key, layer in layers.items():
        if key in multipliers:
            mult = multipliers[key]
            modified[key] = np.clip(layer * mult, 0, 1)

            direction = "↑" if mult > 1.0 else "↓" if mult < 1.0 else "="
            print(f"  {key}: ×{mult:.2f} {direction}")
        else:
            modified[key] = layer

    return modified


def resolve_season(season="auto"):
    """'auto' veya geçersiz değer için takvimdeki mevsimi döndürür."""
    return season if season in SEASONAL_MULTIPLIERS else detect_current_season()


def get_season_warnings(season="auto"):
    """
    Mevsime özel pozitif ve negatif uyarı mesajlarını döndürür.

    Returns
    -------
    dict : {"label", "icon", "positive": [str], "negative": [str]}
    """
    key = resolve_season(season)
    return {**SEASON_INFO[key], "key": key}
