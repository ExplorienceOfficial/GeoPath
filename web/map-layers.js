/* GeoPath PRO — Harita Katman Overlay Yöneticisi (map-layers.js) */

let layerOverlays = {}; // { slope: L.imageOverlay, ... }

/**
 * Python'dan gelen base64 heatmap görsellerini harita üzerine çizer.
 */
function renderLayerOverlays(layerImages, bounds) {
    clearLayerOverlays();

    const mapBounds = [
        [bounds[0][0], bounds[0][1]],
        [bounds[1][0], bounds[1][1]]
    ];

    for (const [key, b64] of Object.entries(layerImages)) {
        if (!b64) continue;

        // Sidebar'daki checkbox'a göre görünürlüğü belirle
        const ctrl = document.querySelector(`.layer-ctrl[data-layer="${key}"]`);
        const isChecked = ctrl ? ctrl.querySelector('input[type=checkbox]').checked : true;

        const overlay = L.imageOverlay(b64, mapBounds, {
            opacity: isChecked ? 0.5 : 0,
            interactive: false
        });
        overlay.addTo(map);
        layerOverlays[key] = overlay;
    }

    // Checkbox'lar değiştiğinde katman görünürlüğü güncelle
    setupLayerToggleListeners();
}

function clearLayerOverlays() {
    Object.values(layerOverlays).forEach(o => {
        if (map.hasLayer(o)) map.removeLayer(o);
    });
    layerOverlays = {};
}

function setupLayerToggleListeners() {
    document.querySelectorAll('.layer-ctrl').forEach(ctrl => {
        const key = ctrl.dataset.layer;
        const cb = ctrl.querySelector('input[type=checkbox]');

        // Eski listener'ı kaldırmak zor olduğundan, sadece bir kez eklendiğinden emin ol
        if (cb.dataset.listenerBound) return;
        cb.dataset.listenerBound = 'true';

        cb.addEventListener('change', () => {
            if (layerOverlays[key]) {
                layerOverlays[key].setOpacity(cb.checked ? 0.5 : 0);
            }
        });
    });
}
