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
    const b64 = result?.heat_layers?.layers?.[layerKey];
    if (!b64) { toast('Bu projede ısı haritası verisi yok; analizi yeniden çalıştırın', 'err'); return; }
    const n = result.heat_layers.n;
    const raw = atob(b64);
    heatmapCanvas = heatmapCanvas || document.createElement('canvas');
    heatmapCanvas.width = heatmapCanvas.height = n;
    const ctx = heatmapCanvas.getContext('2d');
    const img = ctx.createImageData(n, n);
    const { low, high } = HEAT_COLORS[layerKey] || HEAT_COLORS.slope;
    for (let i = 0; i < n * n; i++) {
        const v = raw.charCodeAt(i) / 255;
        for (let c = 0; c < 3; c++) img.data[i * 4 + c] = Math.round(low[c] + (high[c] - low[c]) * v);
        img.data[i * 4 + 3] = v < 0.02 ? 0 : Math.round(50 + 185 * v);   // değer yoksa harita görünür kalır
    }
    ctx.putImageData(img, 0, 0);
    if (heatmapOverlay) map.removeLayer(heatmapOverlay);
    heatmapOverlay = L.imageOverlay(heatmapCanvas.toDataURL(), result.bounds, { opacity: 0.7, interactive: false }).addTo(map);
    heatmapVisible = true;
    document.querySelectorAll('.heat-btn').forEach(b => b.classList.toggle('active', b.dataset.layer === layerKey));
}

function clearHeatmap() {
    if (heatmapOverlay) {
        map.removeLayer(heatmapOverlay);
        heatmapOverlay = null;
        heatmapVisible = false;
    }
    document.querySelectorAll('.heat-btn').forEach(b => b.classList.remove('active'));
}
