"""
GeoPath Engine — Düşey Optimizasyon Motoru (Earthwork & Structure Optimizer)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Bu modül, yatay güzergahın boykesit profilini alarak; KGM standartlarına uygun
maksimum eğimleri ve düşey kurp (K) değerlerini korurken, toplam Kazı-Dolgu
(Cut-Fill) hafriyat maliyetini, Brükner (Mass Haul) nakliyesini ve Sanat Yapısı
(Tünel/Viyadük) maliyetlerini minimize eden bir 3D optimizasyon gerçekleştirir.
"""

import math
import random
import numpy as np

# KGM 2024 Birim Fiyatları (Örnek Ortalama - M₺/m³)
COST_KAZI_M3 = 285.50
COST_DOLGU_M3 = 145.20
COST_BORROW_M3 = 250.00  # Ariyet (Dışarıdan malzeme getirme)
COST_SPOIL_M3 = 180.00   # Depo (Fazla malzemeyi dökme)
COST_NAKLIYE_M3_KM = 25.00 # km başına taşıma maliyeti (Overhaul)

# Sanat Yapısı Birim Fiyatları
COST_VIYADUK_M2 = 45000.0  # Viyadük m² maliyeti
COST_TUNEL_M = 850000.0    # Tünel m maliyeti (NATM vb.)
PLATFORM_WIDTH = 12.0

def _get_k_min(design_speed, curve_type):
    K_VALUES = {
        50:  {"crest": 11,  "sag": 12},
        60:  {"crest": 18,  "sag": 17},
        70:  {"crest": 30,  "sag": 23},
        80:  {"crest": 45,  "sag": 30},
        90:  {"crest": 60,  "sag": 37},
        100: {"crest": 90,  "sag": 45},
        110: {"crest": 120, "sag": 55},
        120: {"crest": 160, "sag": 65},
    }
    speeds = sorted(K_VALUES.keys())
    s = min(max(design_speed, speeds[0]), speeds[-1])
    for i in range(len(speeds) - 1):
        if speeds[i] <= s <= speeds[i+1]:
            return K_VALUES[speeds[i]][curve_type]
    return K_VALUES[90][curve_type]


def build_design_profile(stations, vpis, design_speed):
    n_stat = len(stations)
    design_elev = np.zeros(n_stat)
    
    grades = []
    for i in range(len(vpis) - 1):
        ds = vpis[i+1][0] - vpis[i][0]
        dh = vpis[i+1][1] - vpis[i][1]
        grades.append((dh / ds * 100) if ds > 0 else 0.0)
        
    curves = []
    for i in range(1, len(vpis) - 1):
        g1 = grades[i-1]
        g2 = grades[i]
        A = g2 - g1
        
        if abs(A) < 0.1:
            curves.append(None)
            continue
            
        curve_type = "crest" if A < 0 else "sag"
        k_min = _get_k_min(design_speed, curve_type)
        
        L = k_min * abs(A)
        L = max(30.0, L)
        
        max_L1 = (vpis[i][0] - vpis[i-1][0]) * 0.9
        max_L2 = (vpis[i+1][0] - vpis[i][0]) * 0.9
        L = min(L, max_L1, max_L2)
        
        if L <= 0.001:
            curves.append(None)
            continue
        
        pvc_stat = vpis[i][0] - L/2
        pvt_stat = vpis[i][0] + L/2
        pvc_elev = vpis[i][1] - (g1/100) * (L/2)
        
        curves.append({
            "vpi_stat": vpis[i][0], "pvc_stat": pvc_stat, "pvt_stat": pvt_stat,
            "pvc_elev": pvc_elev, "g1": g1, "g2": g2, "A": A, "L": L
        })
        
    vpi_idx = 0
    for k, st in enumerate(stations):
        while vpi_idx < len(vpis)-2 and st >= vpis[vpi_idx+1][0]:
            vpi_idx += 1
            
        base_elev = vpis[vpi_idx][1] + (grades[vpi_idx]/100) * (st - vpis[vpi_idx][0])
        design_elev[k] = base_elev
        
        if vpi_idx < len(curves) and curves[vpi_idx] is not None:
            c = curves[vpi_idx]
            if c["pvc_stat"] <= st <= c["pvt_stat"]:
                x = st - c["pvc_stat"]
                y_offset = (c["A"] / (200 * c["L"])) * (x**2)
                design_elev[k] = c["pvc_elev"] + (c["g1"]/100) * x + y_offset
                
        if vpi_idx > 0 and curves[vpi_idx-1] is not None:
            c = curves[vpi_idx-1]
            if c["pvc_stat"] <= st <= c["pvt_stat"]:
                x = st - c["pvc_stat"]
                y_offset = (c["A"] / (200 * c["L"])) * (x**2)
                design_elev[k] = c["pvc_elev"] + (c["g1"]/100) * x + y_offset
                
    return design_elev


def evaluate_earthwork_and_structures(stations, nat_elevs, des_elevs):
    """
    3D Hacim hesabı, Tünel/Viyadük tespiti ve Mass Haul (Brükner) Maliyeti hesaplar.
    """
    total_cut_m3 = 0.0
    total_fill_m3 = 0.0
    structure_cost = 0.0
    earthwork_cost = 0.0
    
    # Brükner (Mass Haul) Nakliye Matrisi için bloklar
    cut_blocks = []
    fill_blocks = []
    
    for i in range(1, len(stations)):
        ds = stations[i] - stations[i-1]
        diff1 = des_elevs[i-1] - nat_elevs[i-1]
        diff2 = des_elevs[i] - nat_elevs[i]
        
        avg_diff = (diff1 + diff2) / 2.0
        abs_h = abs(avg_diff)
        
        # Sanat Yapısı (Kırılma Noktası / Break-even) Kontrolü
        # Viyadük sınırı (örnek: 20m dolgudan fazlası viyadük olsun)
        if avg_diff > 20.0:
            structure_cost += (PLATFORM_WIDTH * ds) * COST_VIYADUK_M2
            continue # Toprak işi yok
            
        # Tünel sınırı (örnek: 30m yarmadan fazlası tünel olsun)
        if avg_diff < -30.0:
            structure_cost += ds * COST_TUNEL_M
            continue # Toprak işi yok
            
        # Toprak İşi Hacmi (Trapezoidal 1:1.5 şev varsayımı)
        area = (PLATFORM_WIDTH + 2 * abs_h * 1.5) * abs_h / 2
        vol = area * ds
        
        stat_mid = (stations[i] + stations[i-1]) / 2.0
        
        if avg_diff < 0:
            total_cut_m3 += vol
            earthwork_cost += vol * COST_KAZI_M3
            cut_blocks.append({"station": stat_mid, "vol": vol})
        else:
            total_fill_m3 += vol
            earthwork_cost += vol * COST_DOLGU_M3
            fill_blocks.append({"station": stat_mid, "vol": vol})
            
    # Brükner (Mass Haul) Optimizasyonu - Serbest Taşıma & Ariyet/Depo
    transport_cost = 0.0
    
    # Basit bir LIFO/FIFO nakliye eşleştirmesi (Gerçekte doğrusal programlama ile çözülür)
    # Burada kaba bir yaklaşım yapıyoruz: Kümeler arası taşıma
    remaining_fill = sum(b["vol"] for b in fill_blocks)
    remaining_cut = sum(b["vol"] for b in cut_blocks)
    
    # Dengeleme (Borrow/Spoil)
    if remaining_fill > remaining_cut:
        # Dolgu ihtiyacı daha fazla -> Ariyet Ocağından (Borrow) getir
        borrow_vol = remaining_fill - remaining_cut
        transport_cost += borrow_vol * COST_BORROW_M3
    elif remaining_cut > remaining_fill:
        # Kazı fazlası var -> Depoya (Spoil) at
        spoil_vol = remaining_cut - remaining_fill
        transport_cost += spoil_vol * COST_SPOIL_M3
        
    # Overhaul (Aşırı Taşıma) - Mevcut Kazıların Dolguya Nakliyesi
    matched_vol = min(remaining_cut, remaining_fill)
    if matched_vol > 0:
        # Tüm güzergah uzunluğu üzerinden ortalama nakliye mesafesi varsayımı
        avg_haul_distance_km = (stations[-1] - stations[0]) / 3.0 / 1000.0
        transport_cost += matched_vol * avg_haul_distance_km * COST_NAKLIYE_M3_KM
        
    total_cost = earthwork_cost + transport_cost + structure_cost
    return total_cost, total_cut_m3, total_fill_m3


def optimize_vertical_profile(stations, natural_elevs, design_speed, max_grade_pct=8.0, progress_cb=None):
    total_len = stations[-1]
    vpi_spacing = 500.0
    vpis = [[stations[0], natural_elevs[0]]]
    
    curr_st = vpi_spacing
    while curr_st < total_len - 250:
        idx = (np.abs(np.array(stations) - curr_st)).argmin()
        vpis.append([stations[idx], natural_elevs[idx]])
        curr_st += vpi_spacing
    vpis.append([stations[-1], natural_elevs[-1]])
    
    def calc_cost(test_vpis):
        des = build_design_profile(stations, test_vpis, design_speed)
        
        grade_penalty = 0
        for i in range(len(test_vpis)-1):
            ds = test_vpis[i+1][0] - test_vpis[i][0]
            dh = test_vpis[i+1][1] - test_vpis[i][1]
            g = abs(dh/ds*100) if ds>0 else 0
            if g > max_grade_pct:
                grade_penalty += (g - max_grade_pct)**2 * 1000000
                
        total_m_cost, cut, fill = evaluate_earthwork_and_structures(stations, natural_elevs, des)
        cost = total_m_cost + grade_penalty
        return cost, des, cut, fill
        
    best_vpis = [[v[0], v[1]] for v in vpis]
    best_cost, best_des, b_cut, b_fill = calc_cost(best_vpis)
    
    if progress_cb:
        progress_cb(f"🌍 Düşey opt. başlıyor... İlk maliyet: {best_cost/1e6:.1f} M TL")
        
    temp = 100.0
    cooling_rate = 0.92
    iterations = 80
    
    curr_vpis = [[v[0], v[1]] for v in best_vpis]
    curr_cost = best_cost
    
    for it in range(iterations):
        idx = random.randint(1, len(curr_vpis)-2)
        delta = random.uniform(-15.0, 15.0)
        
        new_vpis = [[v[0], v[1]] for v in curr_vpis]
        new_vpis[idx][1] += delta
        
        # Sanat yapısına (viyadük/tünel) izin verdiğimiz için 40m kısıtını KADIRDIK.
        # Maliyet fonksiyonu viyadük veya tünel yapmaya değer mi diye kendi karar verecek.
        # nat_idx = (np.abs(np.array(stations) - new_vpis[idx][0])).argmin()
        # nat_elev = natural_elevs[nat_idx]
        # if abs(new_vpis[idx][1] - nat_elev) > 40: continue
            
        new_cost, new_des, n_cut, n_fill = calc_cost(new_vpis)
        
        if new_cost < curr_cost or random.random() < math.exp((curr_cost - new_cost) / temp):
            curr_vpis = new_vpis
            curr_cost = new_cost
            if curr_cost < best_cost:
                best_cost = curr_cost
                best_vpis = [[v[0], v[1]] for v in curr_vpis]
                best_des = new_des
                b_cut, b_fill = n_cut, n_fill
                
        temp *= cooling_rate
        
    if progress_cb:
        progress_cb(f"✅ Düşey opt. bitti! Kazı: {b_cut:.0f}m³, Dolgu: {b_fill:.0f}m³, Toplam Maliyet: {best_cost/1e6:.1f} M TL")
        
    return best_vpis, best_des
