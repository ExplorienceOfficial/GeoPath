/* ═══════════════════════════════════════════════════════════════════
   GeoPath PRO — Risk Katmanı Isı Haritası Overlay (Heatmap)
   Her katmanı haritada renkli overlay olarak gösterir
   ═══════════════════════════════════════════════════════════════════ */

let heatmapCanvas = null;
let heatmapOverlay = null;
let heatmapVisible = false;
let currentHeatLayer = 'slope';

const HEAT_COLORS = {
    slope:      { low: [16,185,129], high: [239,68,68] },
    seismic:    { low: [59,130,246], high: [168,85,247] },
    soil:       { low: [251,191,36], high: [185,28,28] },
    hydrology:  { low: [6,182,212], high: [37,99,235] },
    vegetation: { low: [52,211,153], high: [5,150,105] },
    settlement: { low: [148,163,184], high: [239,68,68] },
};

function toggleHeatmap(layerKey) {
    if (!window._lastAnalysisResult) {
        toast('Önce bir analiz yapın', 'err');
        return;
    }

    if (heatmapOverlay && currentHeatLayer === layerKey && heatmapVisible) {
        map.removeLayer(heatmapOverlay);
        heatmapVisible = false;
        document.querySelectorAll('.heat-btn').forEach(b => b.classList.remove('active'));
        return;
    }

    currentHeatLayer = layerKey;
    renderHeatmapOverlay(layerKey);
}

function renderHeatmapOverlay(layerKey) {
    const result = window._lastAnalysisResult;
    if (!result || !result.elevation_grid) return;

    const bounds = result.bounds;
    const grid = result.elevation_grid; // Use grid dimensions
    const gs = grid.length;

    // Canvas oluştur
    if (!heatmapCanvas) {
        heatmapCanvas = document.createElement('canvas');
    }
    heatmapCanvas.width = gs;
    heatmapCanvas.height = gs;
    const ctx = heatmapCanvas.getContext('2d');

    // Renk paleti
    const colors = HEAT_COLORS[layerKey] || HEAT_COLORS.slope;
    const imgData = ctx.createImageData(gs, gs);

    // Katman değerlerini renklere çevir (grid verisi frontend'de yok,
    // sadece elevation var. Bu yüzden elevation'ı örnek overlay olarak kullan)
    for (let y = 0; y < gs; y++) {
        for (let x = 0; x < gs; x++) {
            const idx = (y * gs + x) * 4;

            // Elevation-based heatmap (0-1 normalize)
            let val = 0;
            if (grid[y] && grid[y][x] !== undefined) {
                // Global min/max ile normalize et
                const minE = result.tech_data?.elevation?.min || 0;
                const maxE = result.tech_data?.elevation?.max || 1000;
                val = Math.max(0, Math.min(1, (grid[y][x] - minE) / (maxE - minE + 1)));
            }

            const r = Math.round(colors.low[0] + (colors.high[0] - colors.low[0]) * val);
            const g = Math.round(colors.low[1] + (colors.high[1] - colors.low[1]) * val);
            const b = Math.round(colors.low[2] + (colors.high[2] - colors.low[2]) * val);

            imgData.data[idx] = r;
            imgData.data[idx + 1] = g;
            imgData.data[idx + 2] = b;
            imgData.data[idx + 3] = 140; // Şeffaflık
        }
    }

    ctx.putImageData(imgData, 0, 0);

    // Leaflet overlay
    if (heatmapOverlay) map.removeLayer(heatmapOverlay);

    const mapBounds = [
        [bounds[0][0], bounds[0][1]],
        [bounds[1][0], bounds[1][1]]
    ];

    heatmapOverlay = L.imageOverlay(heatmapCanvas.toDataURL(), mapBounds, {
        opacity: 0.6,
        interactive: false
    }).addTo(map);

    heatmapVisible = true;

    // Aktif butonu işaretle
    document.querySelectorAll('.heat-btn').forEach(b => {
        b.classList.toggle('active', b.dataset.layer === layerKey);
    });
}

function clearHeatmap() {
    if (heatmapOverlay) {
        map.removeLayer(heatmapOverlay);
        heatmapOverlay = null;
        heatmapVisible = false;
    }
    document.querySelectorAll('.heat-btn').forEach(b => b.classList.remove('active'));
}
