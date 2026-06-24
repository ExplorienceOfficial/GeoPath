"""
GeoPath Engine — Farklı Seviyeli (Köprülü) Kavşaklar ve Rampalar
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Kaynak: KGM Karayolu Tasarım El Kitabı 2022 (Sayfa 165-192)

- Kavşaklar arası mesafeler, Tünel-kavşak uyumu
- Yonca, Trompet, Elmas kavşak tip analizleri
- Şerit Dengesi (Lane Balance)
- Rampa tasarım hızları, eğim ve dever kısıtlamaları
"""

def evaluate_interchange_spacing(dist_km, is_urban=False):
    """Köprülü kavşaklar arası asgari mesafe kontrolü"""
    min_dist = 1.5 if is_urban else 1.75
    ideal_min, ideal_max = 3.0, 5.0
    
    warnings = []
    if dist_km < min_dist:
        warnings.append(f"Mesafe ({dist_km}km) asgari sınırın ({min_dist}km) altındadır. Örülme (weaving) sorunları yaşanabilir.")
    elif dist_km < ideal_min:
        warnings.append(f"Mesafe asgari sınırı geçiyor ancak ideal ({ideal_min}-{ideal_max}km) aralığından daha kısadır.")
        
    return {
        "is_valid": dist_km >= min_dist,
        "warnings": warnings
    }

def evaluate_tunnel_interchange_spacing(tunnel_to_gore_m, main_speed_kmh):
    """Tünel çıkışı ile Kavşak ayrım burnu (gore) arası asgari mesafe (Sayfa 180)"""
    if main_speed_kmh <= 70:
        req_m = 210
    elif main_speed_kmh <= 90:
        req_m = 310
    else:
        req_m = 500
        
    if tunnel_to_gore_m < req_m:
        return {
            "is_valid": False,
            "required_m": req_m,
            "detail": f"Tünel ile kavşak ayrımı arası mesafe çok kısa ({tunnel_to_gore_m}m < {req_m}m). Sürücü tepki süresi yetersiz."
        }
    return {"is_valid": True, "required_m": req_m, "detail": "Tünel çıkışı sonrası kavşak mesafesi yeterlidir."}

def suggest_interchange_type(legs, weaving_volume_vph, right_of_way="normal"):
    """
    Bacak sayısı ve Örülme (Weaving) trafiğine göre Köprülü Kavşak Tipi (Sayfa 166-177)
    """
    if legs == 3:
        return "Trompet (Trumpet) Kavşak"
        
    if right_of_way == "restricted":
        return "Tek Nokta Kavşak (SPUI) veya Elmas (Diamond) Kavşak"
        
    # Tam Yonca Kapasite Kuralı
    if weaving_volume_vph > 1000:
        return "Yönlü (Directional) Kavşak (Örülme hacmi 1000 taşıt/saati aştığı için Tam Yonca kullanılamaz)"
    else:
        return "Tam Yonca (Cloverleaf) Kavşak"

def check_lane_balance(main_lanes_before, main_lanes_after, ramp_lanes):
    """
    Ayrılmalarda Şerit Dengesi Kuralı (Sayfa 181)
    N_sonra + N_rampa <= N_önce + 1
    """
    total_out = main_lanes_after + ramp_lanes
    max_allowed = main_lanes_before + 1
    
    if total_out > max_allowed:
        return {
            "is_balanced": False,
            "detail": f"Şerit Dengesizliği: Çıkan şerit toplamı ({total_out}) ana yoldaki sayıdan (+1) ({max_allowed}) daha fazladır."
        }
    return {"is_balanced": True, "detail": "Şerit dengesi sağlanmaktadır."}

def get_ramp_design_speed(main_speed_kmh, ramp_type="normal"):
    """Rampa Tasarım Hızları (Sayfa 183)"""
    if main_speed_kmh >= 120:
        upper, mid, lower = 120, 90, 70
    elif main_speed_kmh >= 90:
        upper, mid, lower = 90, 70, 50
    elif main_speed_kmh >= 70:
        upper, mid, lower = 70, 50, 40
    else:
        upper, mid, lower = main_speed_kmh, main_speed_kmh, main_speed_kmh
        
    if ramp_type == "loop":
        return {"max_allowed_kmh": 50, "detail": "Döngü (Loop) rampaları için tasarım hızı genelde 50 km/sa ile sınırlıdır."}
        
    return {
        "upper_kmh": upper,
        "mid_kmh": mid,
        "lower_kmh": lower
    }

def evaluate_ramp_grades(design_speed_kmh, is_upgrade=True):
    """Rampa Maksimum Boyuna Eğimleri (Sayfa 186)"""
    if design_speed_kmh >= 70:
        max_g = 3.0 if is_upgrade else 5.0
    elif design_speed_kmh >= 50:
        max_g = 4.0 if is_upgrade else 6.0
    else: # <= 30
        max_g = 6.0 if is_upgrade else 8.0
        
    dir_str = "Çıkış" if is_upgrade else "İniş"
    return {
        "max_grade_pct": max_g,
        "detail": f"V={design_speed_kmh} km/h için Rampada Maksimum {dir_str} Eğimi: %{max_g}"
    }

def get_ramp_gore_superelevation_break(design_speed_kmh):
    """Ana yoldan rampaya geçiş (Gore) çizgisindeki Dever Kırılma Oranları (Sayfa 187)"""
    # Rampa maks deveri genel
    max_super = 8.0
    
    if design_speed_kmh <= 30:
        break_rate = "5.0% - 8.0%"
    else:
        break_rate = "Maksimum 4.0% - 5.0%"
        
    return {
        "max_superelevation_pct": max_super,
        "allowed_break_pct": break_rate,
        "detail": f"Rampa Maks Deveri %{max_super}. Geçiş çizgisindeki kırılma farkı {break_rate} olmalıdır."
    }

def evaluate_ramp_gore_nose(neutral_area_width_m):
    """Rampa Ayrımlarında Fiziksel Burun ve Nötr Alan (Sayfa 188)"""
    is_valid = 1.2 <= neutral_area_width_m <= 2.4
    if is_valid:
        msg = f"Nötr alan genişliği {neutral_area_width_m}m geçerlidir (1.2m - 2.4m arasında)."
    else:
        msg = f"HATA: Fiziksel burun noktasındaki nötr alan genişliği {neutral_area_width_m}m. 1.2m ile 2.4m arasında olmalıdır."
        
    return {"is_valid": is_valid, "detail": msg}

def evaluate_exit_lane_superelevation(is_full_width, cross_slope_diff_pct, design_speed_kmh):
    """
    Ayrılma Kollarında Dever Değişim Kuralları (Sayfa 190-191)
    - Tam genişliğe ulaşana kadar ana yol deveri korunur.
    - Kesitler arası (C-C, D-D) kırılma farkı Maksimum Göreceli Eğim Farkı'nı aşamaz.
    """
    warnings = []
    
    if not is_full_width and cross_slope_diff_pct > 0:
        warnings.append("Tam Genişlik Kuralı İhlali: Şerit tam genişliğine ulaşmadan kendi bağımsız deverini almaya başlamış.")
        
    # Göreceli Eğim Farkı (Tablo 3-10 yaklaşık limitleri - hıza göre)
    max_relative_gradient = 0.50 if design_speed_kmh >= 80 else 0.65 
    
    if cross_slope_diff_pct > max_relative_gradient:
        warnings.append(f"Kırılma Açısı İhlali: Eğim farkı ({cross_slope_diff_pct}%), bu hız için izin verilen maks göreceli eğim farkını ({max_relative_gradient}%) aşıyor.")
        
    return {
        "is_valid": len(warnings) == 0,
        "warnings": warnings,
        "detail": "Dever rakortmanı kurallara uygun." if len(warnings) == 0 else "Dever geçiş (rakortman) ihlalleri bulundu."
    }
