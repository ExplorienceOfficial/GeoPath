"""
GeoPath Engine — Katman Görselleştirici
Normalize edilmiş [0,1] katmanları renkli RGBA PNG'ye dönüştürür (Base64).
"""
import numpy as np
import base64
from io import BytesIO
from PIL import Image

# Her katman için RGBA renk haritaları — (eşik, (R, G, B, A))
COLORMAPS = {
    "slope": [
        (0.0, (52, 211, 153, 15)),
        (0.3, (250, 204, 21, 50)),
        (0.6, (249, 115, 22, 120)),
        (1.0, (220, 38, 38, 190)),
    ],
    "seismic": [
        (0.0, (96, 165, 250, 10)),
        (0.3, (167, 139, 250, 60)),
        (0.7, (236, 72, 153, 130)),
        (1.0, (220, 38, 38, 200)),
    ],
    "soil": [
        (0.0, (217, 119, 6, 15)),
        (0.4, (245, 158, 11, 60)),
        (0.7, (180, 83, 9, 120)),
        (1.0, (120, 53, 15, 180)),
    ],
    "hydrology": [
        (0.0, (56, 189, 248, 0)),
        (0.2, (56, 189, 248, 30)),
        (0.5, (59, 130, 246, 100)),
        (1.0, (29, 78, 216, 200)),
    ],
    "vegetation": [
        (0.0, (74, 222, 128, 0)),
        (0.25, (74, 222, 128, 30)),
        (0.6, (34, 197, 94, 90)),
        (1.0, (22, 101, 52, 170)),
    ],
    "settlement": [
        (0.0, (161, 161, 170, 0)),
        (0.2, (161, 161, 170, 30)),
        (0.5, (113, 113, 122, 90)),
        (1.0, (220, 38, 38, 175)),
    ],
}

def _apply_colormap(layer, stops):
    """Vektörize renk haritası uygulama."""
    h, w = layer.shape
    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    for i in range(len(stops) - 1):
        t0, c0 = stops[i]
        t1, c1 = stops[i + 1]
        mask = (layer >= t0) & (layer < t1 if i < len(stops) - 2 else layer <= t1)
        if not mask.any():
            continue
        factor = np.where(mask, (layer - t0) / max(t1 - t0, 1e-9), 0)
        for ch in range(4):
            rgba[:, :, ch] = np.where(
                mask,
                np.clip(c0[ch] + (c1[ch] - c0[ch]) * factor, 0, 255).astype(np.uint8),
                rgba[:, :, ch]
            )
    return rgba

def layer_to_base64(layer_data, layer_key, target_size=400):
    """
    Normalize [0,1] katmanını renkli RGBA PNG'ye çevirip base64 string döndürür.
    target_size: Görüntü çözünürlüğü (kare piksel)
    """
    stops = COLORMAPS.get(layer_key)
    if stops is None:
        return None
    rgba = _apply_colormap(layer_data, stops)
    img = Image.fromarray(rgba, 'RGBA')
    img = img.resize((target_size, target_size), Image.BILINEAR)
    buf = BytesIO()
    img.save(buf, format='PNG')
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
