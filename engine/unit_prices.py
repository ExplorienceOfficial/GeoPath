"""
GeoPath Engine — Birim Fiyatlar (tek kaynak)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Yol bulucu, düşey tasarım, metraj ve YDMA aynı tabloyu kullanır; böylece rota
seçimini yönlendiren maliyet ile raporlanan maliyet birbiriyle çelişmez.

Değerler projenin "2026 KGM birim fiyat" varsayımlarıdır (ön fizibilite düzeyi);
ihale/keşif için güncel KGM birim fiyat listesiyle değiştirilmelidir.
Referans kesit: 2 şerit, 11 m platform.
"""

# ── Toprak işleri (₺/m³) ──
CUT_M3 = 285.50          # yarma
FILL_M3 = 145.20         # dolgu
BORROW_M3 = 250.00       # ariyet (dışarıdan malzeme)
SPOIL_M3 = 180.00        # depo (fazla malzeme)

# ── Üstyapı ve yol donatısı ──
PAVEMENT_KM = 9.5        # BSK kaplama, 2 şerit (M₺/km)
BASE_KM = 5.1            # alt temel + temel, 11 m platform (M₺/km)
REHAB_KM = 5.8           # mevcut yolda üstyapı yenileme, 2 şerit (M₺/km)
DRAINAGE_KM = 2.1
SIGNAGE_KM = 1.4         # 2 şerit
GEOTECH_KM = 0.7
PERMIT_KM = 0.5
RETAINING_M2 = 9000.0    # istinat duvarı (₺/m² yüzey)

# ── Sanat yapıları (2 şerit, M₺/km) ──
BRIDGE_KM = 400.0
TUNNEL_KM = 180.0
CULVERT_EACH = 1.8       # menfez (M₺/adet)
INTERCHANGE = {"otoyol": 85.0, "devlet_yolu_1": 35.0, "devlet_yolu_2": 12.0, "il_yolu": 5.0}

# ── Kamulaştırma (M₺/ha) ──
LAND_RURAL_HA = 1.5
LAND_URBAN_HA = 60.0     # yerleşim yoğunluğu 1.0 iken (arsa + yapı bedeli)

CONTINGENCY = 0.10       # genel gider ve öngörülemeyen

# ── İşletme dönemi ──
ROUTINE_MAINT_KM = 0.42      # M₺/km/yıl
PERIODIC_MAINT_KM = 0.13
REAL_DISCOUNT = 0.08
ANALYSIS_YEARS = 20


def annuity(rate=None, years=None):
    """Yıllık 1 birimin bugünkü değer katsayısı (20 yıl, %8 → 9.818)."""
    rate = REAL_DISCOUNT if rate is None else rate
    years = ANALYSIS_YEARS if years is None else years
    return (1 - (1 + rate) ** -years) / rate if rate else float(years)


# Yol sınıfına göre tipik YOGT — kullanıcı trafik girmediğinde kullanılan varsayım
DEFAULT_AADT = {"otoyol": 25000, "devlet_yolu_1": 12000, "devlet_yolu_2": 5000, "il_yolu": 2000}
# Yol sınıfı → taşıt işletme gideri profili (engine.lcca.AASHTO_USER_COSTS)
VOC_PROFILE = {"otoyol": "motorway", "devlet_yolu_1": "primary",
               "devlet_yolu_2": "primary", "il_yolu": "secondary"}


# ── Kullanıcı tablosu ────────────────────────────────────────────────────
# Arayüzden düzenlenebilen kalemler: anahtar → (grup, ad, birim)
FIELDS = {
    "CUT_M3": ("Toprak işleri", "Yarma", "₺/m³"),
    "FILL_M3": ("Toprak işleri", "Dolgu", "₺/m³"),
    "BORROW_M3": ("Toprak işleri", "Ariyet (dışarıdan malzeme)", "₺/m³"),
    "SPOIL_M3": ("Toprak işleri", "Depo (fazla malzeme)", "₺/m³"),
    "PAVEMENT_KM": ("Üstyapı ve donatı", "BSK kaplama, 2 şerit", "M₺/km"),
    "BASE_KM": ("Üstyapı ve donatı", "Alt temel + temel, 11 m platform", "M₺/km"),
    "REHAB_KM": ("Üstyapı ve donatı", "Üstyapı yenileme, 2 şerit", "M₺/km"),
    "DRAINAGE_KM": ("Üstyapı ve donatı", "Hendek ve yüzey drenajı", "M₺/km"),
    "SIGNAGE_KM": ("Üstyapı ve donatı", "İşaretleme ve otokorkuluk, 2 şerit", "M₺/km"),
    "GEOTECH_KM": ("Üstyapı ve donatı", "Jeoteknik etüt", "M₺/km"),
    "PERMIT_KM": ("Üstyapı ve donatı", "ÇED ve izinler", "M₺/km"),
    "BRIDGE_KM": ("Sanat yapıları", "Köprü / viyadük, 2 şerit", "M₺/km"),
    "TUNNEL_KM": ("Sanat yapıları", "Tünel, 2 şerit", "M₺/km"),
    "CULVERT_EACH": ("Sanat yapıları", "Menfez", "M₺/adet"),
    "RETAINING_M2": ("Sanat yapıları", "İstinat duvarı", "₺/m²"),
    "INTERCHANGE.otoyol": ("Kavşaklar", "Köprülü kavşak", "M₺/adet"),
    "INTERCHANGE.devlet_yolu_1": ("Kavşaklar", "Eşdüzey, bölünmüş devlet yolu", "M₺/adet"),
    "INTERCHANGE.devlet_yolu_2": ("Kavşaklar", "Eşdüzey, tek platform devlet yolu", "M₺/adet"),
    "INTERCHANGE.il_yolu": ("Kavşaklar", "Eşdüzey, il yolu", "M₺/adet"),
    "LAND_RURAL_HA": ("Kamulaştırma", "Kırsal arazi", "M₺/ha"),
    "LAND_URBAN_HA": ("Kamulaştırma", "Tam yoğun yerleşim", "M₺/ha"),
    "ROUTINE_MAINT_KM": ("İşletme", "Rutin bakım", "M₺/km/yıl"),
    "PERIODIC_MAINT_KM": ("İşletme", "Periyodik bakım", "M₺/km/yıl"),
    "CONTINGENCY": ("Oranlar", "Genel gider ve öngörülemeyen (0,10 = %10)", "oran"),
    "REAL_DISCOUNT": ("Oranlar", "Reel iskonto oranı (0,08 = %8)", "oran"),
}


def _get(key):
    a, _, b = key.partition(".")
    return globals()[a][b] if b else globals()[a]


DEFAULTS = {k: _get(k) for k in FIELDS}


def apply(overrides):
    """
    Kullanıcı fiyatlarını yürürlüğe koyar; listede olmayan kalem varsayılana döner.
    Geçersiz değer varsa hiçbir şeyi değiştirmeden ValueError yükseltir.
    """
    clean = {}
    for k, v in (overrides or {}).items():
        if k not in FIELDS:
            continue
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise ValueError(f"{FIELDS[k][1]}: sayı girin.") from None
        top = 1.0 if FIELDS[k][2] == "oran" else 1e7
        if not 0 <= v <= top or (v == 0 and FIELDS[k][2] != "oran"):
            raise ValueError(f"{FIELDS[k][1]}: değer 0 ile {top:g} arasında olmalı.")
        if v != DEFAULTS[k]:
            clean[k] = v
    for k, d in DEFAULTS.items():
        a, _, b = k.partition(".")
        if b:
            globals()[a][b] = clean.get(k, d)
        else:
            globals()[a] = clean.get(k, d)
    return clean


def table():
    return [{"key": k, "group": g, "name": n, "unit": u, "value": _get(k), "default": DEFAULTS[k]}
            for k, (g, n, u) in FIELDS.items()]


def changed():
    return [k for k in FIELDS if _get(k) != DEFAULTS[k]]
