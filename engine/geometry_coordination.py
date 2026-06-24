"""
GeoPath Engine — Yatay ve Düşey Eksen Uyumu (Coordination)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Kaynak: KGM Karayolu Tasarım El Kitabı 2022 (Sayfa 71-75)

Yatay kurplar ile düşey kurpların çakışma kuralları ve optik yanılma kontrolleri.
"""

def validate_coordination(horizontal_curves, vertical_curves):
    """
    Yatay ve Düşey kurpların koordinasyon (uyum) durumunu denetler.
    
    horizontal_curves: list of dicts. [{'start_m': 100, 'end_m': 300, 'L': 200, 'R': 250}, ...]
    vertical_curves: list of dicts. [{'start_m': 150, 'end_m': 250, 'L': 100, 'type': 'crest', 'dip_station': 200}, ...]
    
    Returns: warnings list
    """
    warnings = []
    
    for vc in vertical_curves:
        vc_start = vc.get("start_m", 0)
        vc_end = vc.get("end_m", 0)
        vc_len = vc.get("L", 0)
        vc_type = vc.get("type", "crest")
        dip_m = vc.get("dip_station", vc_start + vc_len/2)
        
        for hc in horizontal_curves:
            hc_start = hc.get("start_m", 0)
            hc_end = hc.get("end_m", 0)
            hc_len = hc.get("L", 0)
            hc_R = hc.get("R", float('inf'))
            
            # Kesişim (Overlap) var mı?
            overlap = max(0, min(vc_end, hc_end) - max(vc_start, hc_start))
            
            if overlap > 0:
                # Kural 1: Yatay kurp, düşey kurptan daha uzun olmalıdır
                if hc_len <= vc_len:
                    warnings.append({
                        "code": "COORD-LEN",
                        "severity": "warning",
                        "station": f"{int(max(vc_start, hc_start))} - {int(min(vc_end, hc_end))}",
                        "title": "Uyum Hatası: Yatay Kurp Kısa",
                        "detail": f"Çakışan bölgede Yatay Kurp ({round(hc_len)}m), Düşey Kurptan ({round(vc_len)}m) daha kısa olamaz. "
                                  f"Sürücü yokuşa girmeden viraja girmeli ve yokuş bittikten sonra virajdan çıkmalıdır."
                    })
                
                is_sharp_hc = hc_R < 500  # Keskin kurp eşiği (hıza göre değişebilir, genel 500m)
                
                # Kural 2: Gizli Viraj (Crest curve starting point)
                if vc_type == "crest" and is_sharp_hc:
                    # Düşey kurbun başı ile yatay kurbun başı çok yakınsa
                    dist_starts = abs(vc_start - hc_start)
                    if dist_starts < 30:
                        warnings.append({
                            "code": "COORD-HIDDEN",
                            "severity": "critical",
                            "station": f"{int(vc_start)}",
                            "title": "Gizli Viraj Riski",
                            "detail": f"Tepe düşey kurpu başlangıcına keskin yatay kurp (R={round(hc_R)}m) denk gelmektedir. "
                                      f"Ufuk çizgisi virajı gizleyebilir."
                        })
                
                # Kural 3: Hız Çukuru Riski (Sag curve dip point)
                if vc_type == "sag" and is_sharp_hc:
                    # Dere kurbunun dip noktası virajın içinde veya başındaysa
                    if hc_start <= dip_m <= hc_end:
                        warnings.append({
                            "code": "COORD-DIP",
                            "severity": "high",
                            "station": f"{int(dip_m)}",
                            "title": "Hız Çukuru Riski",
                            "detail": f"Dere kurbunun dip noktasına keskin yatay kurp (R={round(hc_R)}m) denk gelmektedir. "
                                      f"Araçların en yüksek hıza ulaştığı noktada viraja girmesi yoldan çıkma riskini artırır."
                        })
                        
    return warnings
