"""
GeoPath Engine — Kavşak, Ada ve Katılım Şeridi Geometrisi (Intersections)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Kaynak: KGM Karayolu Tasarım El Kitabı 2022 (Kavşaklar Bölümü)

- Eşdüzey kavşak kesişim açıları ve eğimleri
- Görüş Üçgeni (DUR Kontrollü) hesaplamaları
- Yardımcı (Hızlanma/Yavaşlama) Şerit Rakortmanları
- Kanalizasyon Adaları ve Dönel Kavşaklar
"""

import math

def validate_intersection_geometry(angle_deg, minor_road_grade_pct):
    """Kavşak Kesişim Açısı ve Tali Yol Eğim Kontrolü"""
    warnings = []
    
    if angle_deg < 75.0:
        warnings.append({
            "code": "INT-ANGLE",
            "title": "Dar Kesişim Açısı",
            "detail": f"Kavşak açısı ({angle_deg}°) 75°'nin altındadır. Tali yolun ana yola bağlantısı kurplarla dikleştirilmelidir."
        })
        
    g = abs(minor_road_grade_pct)
    if g > 6.0:
        warnings.append({
            "code": "INT-GRADE-MAX",
            "title": "Yüksek Tali Yol Eğimi",
            "detail": f"Kavşak bekleme alanında eğim %{minor_road_grade_pct}. Maksimum %6 sınırını aşıyor (Kayma riski)."
        })
    elif g > 3.0:
        warnings.append({
            "code": "INT-GRADE-WARN",
            "title": "Pratik Eğim Sınırı Aşıldı",
            "detail": f"Kavşak bekleme alanında eğim %{minor_road_grade_pct}. İdeal azami %3.0 olmalıdır."
        })
    elif g < 0.5:
        warnings.append({
            "code": "INT-GRADE-MIN",
            "title": "Düşük Eğim (Su Birikmesi)",
            "detail": "Kavşak içinde su göllenmesini önlemek için eğim asgari %0.5 olmalıdır."
        })
        
    return {
        "is_valid": len(warnings) == 0,
        "warnings": warnings
    }

def calculate_intersection_sight_distance(design_speed_kmh, vehicle_type="car", intersection_angle=90.0):
    """
    DUR Kontrollü Kavşak Görüş Mesafesi (b) Hesabı
    """
    gaps = {
        "car": 7.5,
        "truck": 9.5,
        "heavy_truck": 11.5 # WB-12 vb. TIR'lar
    }
    
    tg = gaps.get(vehicle_type, 7.5)
    
    # Temel yaklaşım mesafesi
    b_m = 0.278 * design_speed_kmh * tg
    
    # Dar açı düzeltmesi (w2 = w1 / sin(a))
    if intersection_angle < 75.0:
        rad = math.radians(intersection_angle)
        b_m = b_m / math.sin(rad)
        
    return {
        "required_sight_distance_m": round(b_m, 1),
        "critical_gap_s": tg,
        "vehicle_type": vehicle_type,
        "eye_height_m": 1.08,
        "object_height_m": 1.08
    }

def calculate_auxiliary_lane_taper(design_speed_kmh, lane_width_m=3.50):
    """
    Yardımcı Şerit (Katılma/Ayrılma) Rakortman Uzunluğu
    """
    if design_speed_kmh < 70:
        L = (lane_width_m * (design_speed_kmh ** 2)) / 150.0
    else:
        L = 1.5 * lane_width_m * design_speed_kmh
        
    return round(L, 1)

def evaluate_channelization_island(area_m2, edge_length_m, is_urban=False, is_lit=True):
    """Kanalizasyon (Refüj) Adası Geometrik Limitleri"""
    min_area = 7.0 if is_urban else 9.0
    
    offset_m = 0.6 if is_lit else 1.8
    
    valid_area = area_m2 >= min_area
    valid_edge = edge_length_m >= 3.5
    
    return {
        "is_valid": valid_area and valid_edge,
        "required_min_area_m2": min_area,
        "required_min_edge_m": 3.5,
        "ideal_area_m2": 50.0,
        "nose_offset_m": offset_m,
        "detail": f"Ada alanı {area_m2}m² (Min: {min_area}m²). Kenar {edge_length_m}m (Min: 3.5m). Burun geri çekme: {offset_m}m."
    }

def suggest_roundabout_type(aadt):
    """AADT'ye (YOGT) Göre Dönel Kavşak Tipi Önerisi"""
    if aadt <= 15000:
        return {
            "type": "Mini Dönel Kavşak",
            "diameter_m": "13 - 27",
            "max_capacity": 15000
        }
    elif aadt <= 20000:
        return {
            "type": "Tek Şeritli Dönel Kavşak",
            "diameter_m": "27 - 55",
            "max_capacity": 20000
        }
    elif aadt <= 45000:
        return {
            "type": "Çok Şeritli Dönel Kavşak",
            "diameter_m": "46 - 91",
            "max_capacity": 45000
        }
    else:
        return {
            "type": "Farklı Seviyeli (Köprülü) Kavşak",
            "diameter_m": "N/A",
            "max_capacity": float('inf'),
            "detail": "Kapasite eşdüzey dönel kavşak sınırlarını aşıyor."
        }
