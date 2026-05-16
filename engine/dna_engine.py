import math
import numpy as np
from engine.horizontal_geometry import _haversine, _bearing

_DEG_TO_M_LAT = 111320.0

def _normalize_angle(angle):
    while angle > math.pi:
        angle -= 2 * math.pi
    while angle <= -math.pi:
        angle += 2 * math.pi
    return angle

def decode_dna_to_alignment(start_pt, end_pt, dna_genes, corridor_bounds=None):
    """
    DNA'yı KGM standartlarinda geometrik primitiflere donusturur.
    dna_genes: list of dicts. Her gen bir PI (Kesişim Noktası) ve Kurp verisidir.
      Örn: [ {"lat": 40.1, "lng": 29.1, "R": 800}, ... ]
    
    Returns: 
      - elements: [ {"type": "tangent", "length": ...}, {"type": "curve", "R": ...} ]
      - coords: Vektorel olarak uretilmis XY koordinat listesi (Harita icin)
      - is_valid: Geometrik kurallar cignendi mi? (Self-intersect vs)
    """
    pis = [start_pt] + [(g["lat"], g["lng"]) for g in dna_genes] + [end_pt]
    radii = [g.get("R", 0) for g in dna_genes]
    
    elements = []
    coords = []
    
    # Boylam icin metre donusum katsayisi
    avg_lat = sum(p[0] for p in pis) / len(pis)
    deg_to_m_lng = 111320.0 * math.cos(math.radians(avg_lat))
    
    def pt_to_m(p):
        return (p[1] * deg_to_m_lng, p[0] * _DEG_TO_M_LAT) # (X, Y)
        
    def m_to_pt(m_pt):
        return (m_pt[1] / _DEG_TO_M_LAT, m_pt[0] / deg_to_m_lng) # (Lat, Lng)

    m_pis = [pt_to_m(p) for p in pis]
    
    is_valid = True
    violations = []
    
    # Baslangictan itibaren ilerle
    current_pt = m_pis[0]
    
    for i in range(1, len(m_pis) - 1):
        p0 = m_pis[i-1]
        p1 = m_pis[i]
        p2 = m_pis[i+1]
        R = radii[i-1]
        
        # Teget dogrulari
        v1 = (p1[0] - p0[0], p1[1] - p0[1])
        v2 = (p2[0] - p1[0], p2[1] - p1[1])
        
        len_v1 = math.hypot(v1[0], v1[1])
        len_v2 = math.hypot(v2[0], v2[1])
        
        if len_v1 < 1.0 or len_v2 < 1.0:
            is_valid = False
            violations.append("COINCIDENT_PI")
            continue
            
        a1 = math.atan2(v1[1], v1[0])
        a2 = math.atan2(v2[1], v2[0])
        delta = _normalize_angle(a2 - a1)
        
        if abs(delta) < 0.01: # Neredeyse duz
            # Sadece teget
            continue
            
        # KGM Standartlarına Göre Klotoid (Spiral) Parametreleri
        # V=90 km/h tasarım hızı
        V = 90
        V_mps = V / 3.6
        C = 1.2 # Yanal ivme değişim hızı (m/s³)
        Ls = (V_mps ** 3) / (C * R) if R > 0 else 0
        Ls = max(Ls, 30.0) # KGM min 30m
        
        # Klotoid Kaydırma (Shift - p) ve Teğet (t)
        p = (Ls ** 2) / (24 * R) if R > 0 else 0
        t = Ls / 2 - (Ls ** 3) / (240 * R ** 2) if R > 0 else 0
        
        # Toplam Kurp Teğet Boyu (T_s) - Spiral + Dairesel Kurp
        T_s = (R + p) * abs(math.tan(delta / 2)) + t
        
        # HARD CONSTRAINT: Teğet boyu, iki PI arasındaki mesafenin yarısından büyük olamaz.
        if T_s > len_v1 * 0.45 or T_s > len_v2 * 0.45:
            is_valid = False
            violations.append(f"INSUFFICIENT_TANGENT (T_s={T_s:.1f}m > limit)")
            # Zorla küçült (Best-effort için)
            T_max = min(len_v1, len_v2) * 0.45
            # Kaba bir yaklaşımla R'yi küçült
            R = (T_max - t) / abs(math.tan(delta / 2)) - p
            if R < 50: R = 50 # Mutlak min
            Ls = max((V_mps ** 3) / (C * R), 30.0) if R > 0 else 30.0
            p = (Ls ** 2) / (24 * R) if R > 0 else 0
            t = Ls / 2 - (Ls ** 3) / (240 * R ** 2) if R > 0 else 0
            T_s = (R + p) * abs(math.tan(delta / 2)) + t
            
        # Spiral Başlangıcı (TS - Tangent to Spiral) ve Bitişi (ST - Spiral to Tangent)
        ts = (p1[0] - (v1[0]/len_v1)*T_s, p1[1] - (v1[1]/len_v1)*T_s)
        st = (p1[0] + (v2[0]/len_v2)*T_s, p1[1] + (v2[1]/len_v2)*T_s)
        
        elements.append({
            "type": "spiral_curve_spiral",
            "PI": m_to_pt(p1),
            "TS": m_to_pt(ts),
            "ST": m_to_pt(st),
            "R": R,
            "Ls": Ls,
            "T_s": T_s,
            "delta_rad": delta
        })
        
        # Harita gösterimi için TS -> PI -> ST
        coords.extend([m_to_pt(ts), m_to_pt(p1), m_to_pt(st)])

    return {"valid": is_valid, "violations": violations, "elements": elements, "coords": coords}
