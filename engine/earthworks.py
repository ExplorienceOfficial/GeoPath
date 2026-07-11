"""
GeoPath Engine — Zemin Mekaniği, Şev Oranları ve Drenaj Hendekleri
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Kaynak: KGM Karayolu Tasarım El Kitabı 2022 (Sayfa 77-81)

- Dolgu ve Yarma şev oranları
- Yüksek dolgularda palye (kademe) şartları
- Beton kaplamalı drenaj hendek kuralları
"""

def evaluate_fill_slope(height_m):
    """
    Dolgu (Fill) Şev Oranları - KGM Sayfa 77
    Yüksekliğe göre Yatay/Düşey (Y/D) oranını ve palye gerekliliğini döner.
    """
    h = abs(height_m)
    
    requires_bench = False
    bench_compaction_m = None
    
    if h <= 1.50:
        ratio = "4Y/1D"
    elif h <= 5.00:
        ratio = "3Y/1D"
    else:
        # KGM standartlarında genellikle 2Y/1D veya 1.5Y/1D yüksek dolgularda kullanılır (zemin raporuna göre)
        # El kitabındaki kuralı tam uygulamak gerekirse, 10 metreden sonra palye (bench) zorunludur.
        ratio = "2Y/1D" # Varsayılan yüksek dolgu eğimi
        if h > 10.0:
            requires_bench = True
            bench_compaction_m = "0.40 - 0.80"
            
    return {
        "type": "fill",
        "height_m": h,
        "slope_ratio": ratio,
        "requires_bench": requires_bench,
        "bench_compaction_m": bench_compaction_m,
        "detail": f"Dolgu yüksekliği {h}m. Şev oranı {ratio} olarak tasarlanmalıdır." + 
                  (" Kademelendirme (palye) zorunludur." if requires_bench else "")
    }

def evaluate_cut_slope(soil_type="normal"):
    """
    Yarma (Cut) Şev Oranları - KGM Sayfa 78
    1Y/5D yasaktır. 1Y/4D sadece sağlam kayalık/sığ yarmalarda.
    """
    if soil_type == "rock":
        ratio = "1Y/4D"
        reinforcement = "Çelik ağ veya Püskürtme beton (Zemin çivisi L=4m, 2x2m grid)"
    else:
        # Toprak/Yumuşak zemin için tipik KGM yarma oranları 1Y/1D, 2Y/1D vb.
        ratio = "1Y/1D veya 2Y/1D (Zemin etüdüne göre)"
        reinforcement = "Gerekli görülürse istinat duvarı"
        
    return {
        "type": "cut",
        "soil_type": soil_type,
        "slope_ratio": ratio,
        "forbidden_ratio": "1Y/5D",
        "reinforcement": reinforcement,
        "detail": f"Yarma yüzeyi. {ratio} uygulanır. 1Y/5D kesinlikle kullanılamaz. {reinforcement}."
    }
    
def get_curb_dimensions():
    """Beton Bordür Standartları - KGM Sayfa 78"""
    return {
        "length_mm": 750,
        "total_height_mm": 300,
        "buried_height_mm": 150,
        "visible_height_mm": 150,
        "top_width_mm": 120
    }

def get_ditch_dimensions(ditch_type="v_type"):
    """
    Drenaj Hendeği Boyutları - KGM Sayfa 80-83
    """
    if ditch_type == "v_type":
        # Standart V Tipi (Kafa veya Dolgu taban hendeği)
        return {
            "bottom_width_m": 0.50,
            "depth_m": 0.50,
            "side_slope": "1:1"
        }
    elif ditch_type == "bench":
        # Palye Hendeği
        return {
            "bottom_width_m": 0.15,
            "top_width_m": 0.60,
            "depth_m": 0.30,
            "inner_cross_slope_pct": 5.0
        }
    elif ditch_type == "subsurface":
        # Yeraltı / Yarma altı drenajı
        return {
            "pipe_diameter_cm": 15,
            "lean_concrete_cm": 10,
            "fill_material": "Sıkıştırılmış kaba/ince filtre malzemesi"
        }
    return {}

def evaluate_drainage_ditch(longitudinal_grade_pct, ditch_type="v_type"):
    """
    Yarma Şevi Drenaj Hendeği Kaplama Şartı - KGM Sayfa 79-81
    """
    g = abs(longitudinal_grade_pct)
    
    needs_concrete = False
    reason = ""
    
    if g <= 0.5:
        needs_concrete = True
        reason = "Eğim %0.5'ten küçük. Çökelti birikmesini önlemek için."
    elif g > 4.0:
        needs_concrete = True
        reason = "Eğim %4'ten büyük. Suyun enerjisiyle zeminin oyulmasını önlemek için."
        
    dims = get_ditch_dimensions(ditch_type)
        
    if needs_concrete:
        return {
            "lined_with_concrete": True,
            "concrete_thickness_cm": 15,
            "concrete_class": "C 30/37",
            "reason": reason,
            "dimensions": dims
        }
    else:
        return {
            "lined_with_concrete": False,
            "reason": "Eğim %0.5 - %4.0 arasında. Ekonomik açıdan toprak (kaplamasız) hendek bırakılabilir.",
            "dimensions": dims
        }

def suggest_retaining_wall(slope_height_m, soil_condition="normal", space_constrained=False):
    """
    İstinat (Dayanma) Duvarı Tipleri - KGM Sayfa 89-90
    Yüksek şevler veya dar kamulaştırma alanlarında duvar önerir.
    """
    h = abs(slope_height_m)
    walls = [
        "Harçlı taş duvarlar",
        "Betonarme duvarlar",
        "Donatılı toprak (Prekast Panel) duvarlar",
        "Gabion (tel kafes içi taş dolgu) duvarlar",
        "Kazıklı perde duvarlar"
    ]
    
    if h < 3.0 and soil_condition != "weak":
        suggestion = "Harçlı taş duvar veya Gabion duvar (Ekonomik ve esnek)"
    elif h <= 8.0:
        suggestion = "Betonarme duvar veya Donatılı toprak duvar"
    else:
        if space_constrained:
            suggestion = "Kazıklı perde duvar veya Ankrajlı betonarme duvar (Dar alan, yüksek yük)"
        else:
            suggestion = "Donatılı toprak (Prekast panel) veya Kademeli betonarme duvar"
            
    return {
        "required": True,
        "height_m": h,
        "suggested_type": suggestion,
        "all_types": walls
    }

def calculate_earthworks_volume(elevation_profile, platform_width_m, subgrade_thickness_m=0.60, shrinkage_factor=0.15, side_slope=2.0):
    """
    Ortalama Alanlar Yöntemi (Average End Area Method) ile Yarma ve Dolgu hacimlerini hesaplar.
    
    Subgrade (Altyapı) dolgusu: Yolun sağlamlığı için her halükarda serilen sabit tabaka.
    Geometrik Dolgu: Proje kotunu sağlamak için gereken dolgu.
    """
    total_cut_m3 = 0.0
    total_fill_geometric_m3 = 0.0
    total_fill_subgrade_m3 = 0.0
    
    if not elevation_profile or len(elevation_profile) < 2:
        return {
            "total_cut_m3": 0, "total_fill_geometric_m3": 0, "total_fill_subgrade_m3": 0,
            "fill_geometric_required_m3": 0, "fill_subgrade_required_m3": 0,
            "total_fill_required_m3": 0, "net_volume_m3": 0, "platform_width_m": platform_width_m
        }

    # Trapezoid kesit alanı hesabı
    def _calc_area(h_diff):
        h_abs = abs(h_diff)
        return (platform_width_m * h_abs) + (side_slope * (h_abs ** 2))

    p0 = elevation_profile[0]
    h0 = p0.get("road_elev", p0.get("elev", 0)) - p0.get("elev", 0)
    
    area_cut_0 = _calc_area(h0) if h0 < -0.05 else 0
    area_fill_0 = _calc_area(h0) if h0 > 0.05 else 0

    for i in range(1, len(elevation_profile)):
        p1 = elevation_profile[i]
        
        # Mesafe (L) metre cinsinden
        L = (p1.get("km", 0) - p0.get("km", 0)) * 1000.0
        if L <= 0:
            continue
            
        h1 = p1.get("road_elev", p1.get("elev", 0)) - p1.get("elev", 0)
        
        area_cut_1 = _calc_area(h1) if h1 < -0.05 else 0
        area_fill_1 = _calc_area(h1) if h1 > 0.05 else 0
        
        # Ortalama Alanlar Formülü: V = ((A1 + A2) / 2) * L
        vol_cut = ((area_cut_0 + area_cut_1) / 2.0) * L
        vol_fill = ((area_fill_0 + area_fill_1) / 2.0) * L
        
        total_cut_m3 += vol_cut
        total_fill_geometric_m3 += vol_fill
        
        # Altyapı/Platform dolgusu hacmi (sabit kesit * L)
        vol_subgrade = platform_width_m * subgrade_thickness_m * L
        total_fill_subgrade_m3 += vol_subgrade
        
        p0 = p1
        area_cut_0 = area_cut_1
        area_fill_0 = area_fill_1
        
    # Sıkışma Faktörü Uygulaması (Gerekli Malzeme = Hesaplanan / (1 - Sf))
    fill_geometric_required = total_fill_geometric_m3 / (1.0 - shrinkage_factor)
    fill_subgrade_required = total_fill_subgrade_m3 / (1.0 - shrinkage_factor)
    total_fill_required = fill_geometric_required + fill_subgrade_required
    
    return {
        "total_cut_m3": round(total_cut_m3, 0),
        "total_fill_geometric_m3": round(total_fill_geometric_m3, 0),
        "total_fill_subgrade_m3": round(total_fill_subgrade_m3, 0),
        "shrinkage_factor": shrinkage_factor,
        "fill_geometric_required_m3": round(fill_geometric_required, 0),
        "fill_subgrade_required_m3": round(fill_subgrade_required, 0),
        "total_fill_required_m3": round(total_fill_required, 0),
        "net_volume_m3": round(total_cut_m3 - total_fill_required, 0),
        "platform_width_m": platform_width_m
    }
