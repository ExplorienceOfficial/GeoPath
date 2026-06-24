"""
GeoPath Engine — Yol Tesisleri ve Park Alanları (Rest Stops) Tasarımı
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Kaynak: KGM Karayolu Tasarım El Kitabı 2022 (Sayfa 87-88)

- Dinlenme alanları, otopark cepleri frekansı ve yer seçimi
"""

import math

def get_parking_area_frequency(aadt):
    """
    YOGT'ye (Yıllık Ortalama Günlük Trafik) göre park alanı sıklığı (km).
    """
    if aadt <= 3000:
        return 15.0
    return 10.0

def distance_between_points(p1, p2):
    """İki GPS / Kartezyen nokta arası basit Öklid mesafesi"""
    return math.hypot(p2[0] - p1[0], p2[1] - p1[1])

def evaluate_parking_locations(route_points, aadt, settlements=None):
    """
    Bir güzergah üzerinde park alanları (dinlenme cepleri) için ideal konumları bulur.
    route_points: list of dicts. [{'station_km': 0, 'x': 100, 'y': 200, 'long_slope': 3.0, 'sight_dist_m': 400}, ...]
    settlements: list of dicts. [{'name': 'Ankara', 'x': 500, 'y': 600}, ...]
    """
    frequency_km = get_parking_area_frequency(aadt)
    suggested_parking = []
    
    # Hedef kilometre istasyonu
    target_km = frequency_km
    
    for i, pt in enumerate(route_points):
        station = pt.get("station_km", 0)
        
        # Hedef kilometreye ulaştıysak uygunluk testine başla
        if station >= target_km:
            valid = True
            reasons = []
            
            # Kural 1: Eğim Limitleri (Boyuna eğim maks %8)
            long_slope = pt.get("long_slope", 0)
            if abs(long_slope) > 8.0:
                valid = False
                reasons.append(f"Boyuna eğim çok yüksek (%{long_slope} > %8)")
                
            # Kural 2: Görüş Mesafesi (Asgari 300m)
            sight = pt.get("sight_dist_m", 500)
            if sight < 300:
                valid = False
                reasons.append(f"Görüş mesafesi yetersiz ({sight}m < 300m)")
                
            # Kural 3: Yerleşim Yerlerine Uzaklık (Meskun mahalle en az 5 km)
            if settlements and valid:
                pt_coords = (pt.get("x", 0), pt.get("y", 0))
                for s in settlements:
                    s_coords = (s.get("x", 0), s.get("y", 0))
                    # Not: Bu x,y koordinatlarının metre cinsinden olduğunu varsayıyoruz (UTM gibi).
                    dist_to_settlement_km = distance_between_points(pt_coords, s_coords) / 1000.0
                    if dist_to_settlement_km < 5.0:
                        valid = False
                        reasons.append(f"{s.get('name')} yerleşimine çok yakın ({round(dist_to_settlement_km, 1)}km < 5km)")
                        break
            
            if valid:
                suggested_parking.append({
                    "station_km": round(station, 2),
                    "x": pt.get("x"),
                    "y": pt.get("y"),
                    "frequency_target_km": target_km,
                    "design_rules": {
                        "turning_radius_m": ">= 9m",
                        "cross_slope_pct": "1% - 5% (Önerilen: 2%)",
                        "pavement_type": "Ana yol ile aynı (Asfalt/Beton)",
                        "layout": "Karşılıklı veya Değiş-Tokuşlu"
                    }
                })
                # Bir sonraki park alanını hedefle
                target_km += frequency_km
                
    return suggested_parking
