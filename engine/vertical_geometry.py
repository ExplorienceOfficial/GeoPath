"""
GeoPath Engine — Düşey Geometri ve Profil (Kırmızı Kot) Tasarımı
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Kaynak: KGM Karayolu Tasarım El Kitabı 2022 (Bölüm 3 ve Sayfa 63-70)

- Düşey Kurp (Tepe ve Dere) asgari uzunluk hesapları
- Görüş mesafelerine (DGM, GGM, Far Işığı) göre kontroller
- Parabolik kırmızı kot hesaplamaları
"""

import math

def calculate_K_factor(L, A):
    """Düşey kurp katsayısını hesaplar (K = L / A)"""
    if A == 0:
        return float('inf')
    return L / A

def generate_profile_points(L, G1, G2, H_vpc, start_station, step=10):
    """
    Parabolik düşey kurp üzerindeki kırmızı kot (yükseklik) noktalarını üretir.
    Formül: y = ((G2 - G1) / 2L) * x^2 + G1 * x + H_vpc
    G1, G2 yüzde değil, ondalık (ratio) olarak verilmelidir (Örn: %4 için 0.04).
    L: metre.
    """
    points = []
    # Parabol katsayısı
    a = (G2 - G1) / (2 * L)
    
    num_steps = int(L // step)
    for i in range(num_steps + 1):
        x = i * step
        if x > L:
            x = L
        y = a * (x ** 2) + G1 * x + H_vpc
        points.append({
            "station": start_station + x,
            "elevation": round(y, 3),
            "x": x
        })
    
    # Son noktayı (Bitiş) ekle
    if points[-1]["x"] < L:
        x = L
        y = a * (x ** 2) + G1 * x + H_vpc
        points.append({
            "station": start_station + x,
            "elevation": round(y, 3),
            "x": x
        })
        
    return points

def min_crest_curve_length(A, DGM, GGM=None, V_design=0):
    """
    Tepe (Crest) Düşey Kurp asgari uzunluğunu hesaplar. (KGM Sayfa 65-66)
    h1=1.08m (göz), h2=0.20m (engel)
    """
    A_pct = abs(A)
    if A_pct == 0:
        return 0
        
    # DGM'ye göre (h1=1.08, h2=0.20 -> Sabit 442)
    # L_dgm1: DGM < L varsayımı
    L_dgm1 = (A_pct * (DGM ** 2)) / 442
    # L_dgm2: DGM > L varsayımı
    L_dgm2 = 2 * DGM - (442 / A_pct)
    
    L_dgm = L_dgm1 if DGM < L_dgm1 else max(L_dgm2, 0)
    
    L_ggm = 0
    if GGM is not None and GGM > 0:
        # GGM'ye göre (h1=1.08, h2=1.08 -> Sabit 864)
        L_ggm1 = (A_pct * (GGM ** 2)) / 864
        L_ggm2 = 2 * GGM - (864 / A_pct)
        L_ggm = L_ggm1 if GGM < L_ggm1 else max(L_ggm2, 0)
    
    # Mutlak Minimum Limit
    L_abs_min = 0.6 * V_design
    
    return max(L_dgm, L_ggm, L_abs_min)

def min_sag_curve_length(A, V_design, headlight_d):
    """
    Dere (Sag) Düşey Kurp asgari uzunluğunu hesaplar. (KGM Sayfa 66-67)
    Far ışığı görüş (d) ve Konfor kriteri
    """
    A_pct = abs(A)
    if A_pct == 0:
        return 0
        
    # Far Görüşüne Göre (h=0.60, sapma=1°)
    denom = 120 + 3.5 * headlight_d
    L_far1 = (A_pct * (headlight_d ** 2)) / denom
    L_far2 = 2 * headlight_d - (denom / A_pct)
    
    L_far = L_far1 if headlight_d < L_far1 else max(L_far2, 0)
    
    # Konfor Kriteri
    L_konfor = (A_pct * (V_design ** 2)) / 395
    
    # Mutlak Minimum Limit
    L_abs_min = 0.6 * V_design
    
    return max(L_far, L_konfor, L_abs_min)

def min_underpass_curve_length(A, DGM, clearance=5.0):
    """
    Dere Kurpu Üzerinde Alt Geçit Varsa Kısıtlaması (KGM Sayfa 67-68)
    h1=2.40m, h2=0.60m
    """
    A_pct = abs(A)
    if A_pct == 0:
        return 0
        
    denom = 800 * (clearance - 1.5)
    if denom <= 0:
        return float('inf') # Hata durumu (gabari çok düşük)
        
    L_alt1 = (A_pct * (DGM ** 2)) / denom
    L_alt2 = 2 * DGM - (denom / A_pct)
    
    L_alt = L_alt1 if DGM < L_alt1 else max(L_alt2, 0)
    return L_alt

def validate_vertical_alignment(vpis, design_speed):
    """
    Düşey Eksen KGM Tasarım Kurallarını Doğrular (Sayfa 68-70)
    vpis: list of dicts. Her biri bir VPI (Düşey Kurp Noktası) bilgisini içerir.
    [{"station": 0, "elevation": 100}, {"station": 500, "elevation": 120, "L": 150}, ...]
    """
    warnings = []
    
    if len(vpis) < 2:
        return warnings
        
    # Eğimleri Hesapla
    grades = []
    for i in range(len(vpis)-1):
        p1, p2 = vpis[i], vpis[i+1]
        dist = p2["station"] - p1["station"]
        diff = p2["elevation"] - p1["elevation"]
        g = diff / dist if dist > 0 else 0
        grades.append(g * 100) # yüzde
        
        # Hidroplaning riski (Sayfa 70 kuralı: boyuna eğim > %0.5 olmalı)
        if abs(g * 100) < 0.5:
            warnings.append({
                "code": "VC-DRAIN",
                "severity": "warning",
                "station": f"{p1['station']} - {p2['station']}",
                "title": "Drenaj Sorunu: Çok Düşük Eğim",
                "detail": f"Boyuna eğim |{round(g*100, 2)}%| < 0.5%. Su birikintisi (hidroplan) riski yüksektir."
            })
            
    # Kurpları Değerlendir
    for i in range(1, len(vpis)-1):
        g1 = grades[i-1]
        g2 = grades[i]
        vpi = vpis[i]
        
        A = g2 - g1
        L = vpi.get("L", 0)
        curve_type = "crest" if A < 0 else "sag" if A > 0 else "flat"
        
        if A == 0 or L == 0:
            continue
            
        K = calculate_K_factor(L, abs(A))
        vpis[i]["K"] = K
        vpis[i]["A"] = A
        vpis[i]["type"] = curve_type
        
    # Kırık Kurp (Broken-Back) & Ondülasyon (Hidden-dip) Kontrolü
    for i in range(1, len(vpis)-2):
        vpi1 = vpis[i]
        vpi2 = vpis[i+1]
        
        if "type" not in vpi1 or "type" not in vpi2:
            continue
            
        tangent_between = vpi2["station"] - vpi1["station"] - (vpi1.get("L", 0)/2) - (vpi2.get("L", 0)/2)
        
        if vpi1["type"] == vpi2["type"]:
            if tangent_between > 0 and tangent_between < (6 * design_speed): # Yatay gibi düşeyde de kısa mesafe
                warnings.append({
                    "code": "VC-BRK",
                    "severity": "warning",
                    "station": f"{vpi1['station']} - {vpi2['station']}",
                    "title": "Düşey Kırık Kurp (Broken-Back)",
                    "detail": f"Aynı yönlü ({vpi1['type']}) iki düşey kurp arasında kısa aliyiman ({round(tangent_between)}m). KGM Sayfa 69 uyarınca birleştirilmelidir."
                })
        else:
            if tangent_between > 0 and tangent_between < (3 * design_speed):
                warnings.append({
                    "code": "VC-WAVE",
                    "severity": "warning",
                    "station": f"{vpi1['station']} - {vpi2['station']}",
                    "title": "Ondülasyon (Dalgalı Profil)",
                    "detail": "Peş peşe gelen tepe ve dere kurpları arasında yeterli mesafe yok. Sürücü optik yanılma yaşayabilir (Gizlenmiş-iniş)."
                })

    return warnings
