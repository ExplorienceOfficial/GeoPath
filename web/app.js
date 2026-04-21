// SPLASH — Aşamalı yükleme
window.addEventListener('load', () => {
    const statusEl = document.querySelector('.sp-status');
    const msgs = ['Analiz modülleri yükleniyor...', 'Harita servisi bağlanıyor...', 'Hazır!'];
    let i = 0;
    const interval = setInterval(() => {
        i++;
        if (i < msgs.length && statusEl) statusEl.textContent = msgs[i];
        if (i >= msgs.length) clearInterval(interval);
    }, 900);
    setTimeout(() => {
        const s = document.getElementById('splash');
        s.style.opacity = '0';
        setTimeout(() => { s.style.display = 'none'; }, 1000);
    }, 2800);
});

// ═══════════════════════════════════════════
// TÜRKİYE + KKTC SINIR KİLİDİ
// ═══════════════════════════════════════════
const TURKEY_BOUNDS = L.latLngBounds(
    L.latLng(34.5, 25.0),   // Güneybatı köşe (KKTC dahil)
    L.latLng(42.5, 45.5)    // Kuzeydoğu köşe
);
const map = L.map('map', {
    zoomControl: false,
    attributionControl: false,
    maxBounds: TURKEY_BOUNDS.pad(0.01),  // Çok hafif tampon
    maxBoundsViscosity: 1.0,              // Dışarı çıkmayı engelle
    minZoom: 6,
}).setView([39, 35.5], 6);

const tiles = {
    voyager: L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png', { maxZoom: 19 }),
    satellite: L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{x}/{y}', { maxZoom: 18 }),
    topo: L.tileLayer('https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png', { maxZoom: 17 })
};
let curTile = 'voyager'; tiles.voyager.addTo(map);

function mkIcon(c) {
    const svg = `<svg viewBox="0 0 24 24" width="38" height="38" fill="${c}" stroke="#fff" stroke-width="2" style="filter:drop-shadow(0 6px 8px rgba(0,0,0,0.4)); transform: translate(-3px, -3px)"><path d="M12 2C8.13 2 5 5.13 5 9c0 5.25 7 13 7 13s7-7.75 7-13c0-3.87-3.13-7-7-7zm0 9.5c-1.38 0-2.5-1.12-2.5-2.5s1.12-2.5 2.5-2.5 2.5 1.12 2.5 2.5-1.12 2.5-2.5 2.5z"/></svg>`;
    return L.divIcon({
        className: '', html: svg,
        iconSize: [32, 32], iconAnchor: [16, 32] // Nokta atışı için ucu tam piksele hizalı
    });
}

function mkWpIcon(num) {
    const svg = `<svg viewBox="0 0 24 24" width="38" height="38" fill="var(--amber)" stroke="#fff" stroke-width="2" style="filter:drop-shadow(0 6px 8px rgba(0,0,0,0.4)); transform: translate(-3px, -3px)"><path d="M12 2C8.13 2 5 5.13 5 9c0 5.25 7 13 7 13s7-7.75 7-13c0-3.87-3.13-7-7-7z"/><text x="12" y="10.8" font-family="Inter,sans-serif" font-size="10" font-weight="900" fill="#fff" stroke="none" text-anchor="middle">${num}</text></svg>`;
    return L.divIcon({
        className: '', html: svg,
        iconSize: [32, 32], iconAnchor: [16, 32] // Nokta atışı için ucu tam piksele hizalı
    });
}

// STATE
let startMarker = null, endMarker = null, startCoords = null, endCoords = null;
let routeLayer = null, searchTimer = null;
let waypoints = []; // [{coords:{lat,lng}, label:string, marker:L.Marker}]
let waypointMarkers = [];
let criticalMarkers = [];
let isEditMode = false;
let editableRoute = null;
let originalRouteCoords = null;
let wpPickMode = null; // null or {index: number}

window.GEO = { data: null };
const inpS = document.getElementById('inp-start'), inpE = document.getElementById('inp-end');
const crdS = document.getElementById('coord-start'), crdE = document.getElementById('coord-end');
const anaBtn = document.getElementById('analyze-btn'), clrBtn = document.getElementById('clear-btn');
const wpPanel = document.getElementById('waypoints-panel');
const wpDynamicList = document.getElementById('wp-dynamic-list');
const wpToolbar = document.getElementById('waypoints-toolbar');

// TOAST
function toast(m, t = 'inf') {
    const c = document.getElementById('toasts'), e = document.createElement('div');
    e.className = 'toast ' + t; e.textContent = m; c.appendChild(e);
    setTimeout(() => e.remove(), 3200);
}

// ═══════════════════════════════════════════
// SETTINGS PANEL
// ═══════════════════════════════════════════
const settingsBtn = document.getElementById('settings-btn');
const settingsPanel = document.getElementById('settings-panel');

function syncThemeSettingsUI() {
    const isLight = document.body.classList.contains('light-theme');
    const ic = document.getElementById('theme-ic');
    const sub = document.getElementById('theme-sub-label');
    const track = document.getElementById('theme-toggle-track');
    if (ic) ic.textContent = isLight ? 'light_mode' : 'dark_mode';
    if (sub) sub.textContent = isLight ? 'Açık Mod' : 'Koyu Mod';
    if (track) track.classList.toggle('active', isLight);
}

// Settings button toggle
if (settingsBtn && settingsPanel) {
    settingsBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        const open = settingsPanel.classList.toggle('open');
        settingsBtn.classList.toggle('active', open);
    });
    document.addEventListener('click', (e) => {
        if (!document.getElementById('settings-wrapper').contains(e.target)) {
            settingsPanel.classList.remove('open');
            settingsBtn.classList.remove('active');
        }
    });
}

// THEME (settings panel)
const themeSettingsItem = document.getElementById('settings-theme-btn');
if (themeSettingsItem) {
    themeSettingsItem.addEventListener('click', () => {
        const isL = document.body.classList.contains('light-theme');
        document.body.className = isL ? 'dark-theme' : 'light-theme';
        syncThemeSettingsUI();
        toast(isL ? 'Koyu tema' : 'Açık tema');
    });
}
syncThemeSettingsUI();

// MAP TYPE (Google Maps Style)
const layerBtn = document.getElementById('layer-preview-btn');
const layerPanel = document.getElementById('layer-panel');
const layerText = document.querySelector('.layer-preview-text');
const layerImg = document.querySelector('.layer-preview-img');

if (layerBtn) {
    // Show/hide panel with hover/click
    layerBtn.addEventListener('mouseenter', () => layerPanel.classList.remove('layer-panel-hidden'));
    
    // Hide panel when mouse leaves the wrapper
    document.getElementById('layer-control-wrapper').addEventListener('mouseleave', () => {
        layerPanel.classList.add('layer-panel-hidden');
    });

    document.querySelectorAll('.lp-item').forEach(b => {
        b.addEventListener('click', () => {
            const k = b.dataset.t; if (k === curTile) return;
            map.removeLayer(tiles[curTile]); tiles[k].addTo(map); curTile = k;
            document.querySelectorAll('.lp-item').forEach(x => x.classList.remove('active')); 
            b.classList.add('active');
            
            // Update preview button text and icon strictly based on the newly active layer
            if (k === 'voyager') {
                layerImg.className = 'layer-preview-img lp-satellite';
                layerText.textContent = 'Uydu';
            } else if (k === 'satellite') {
                layerImg.className = 'layer-preview-img lp-voyager';
                layerText.textContent = 'Sokak';
            } else if (k === 'topo') {
                layerImg.className = 'layer-preview-img lp-voyager';
                layerText.textContent = 'Sokak';
            }
        });
    });
}

// ZOOM
document.getElementById('zoom-in').addEventListener('click', () => map.zoomIn());
document.getElementById('zoom-out').addEventListener('click', () => map.zoomOut());

// COORD DISPLAY
map.on('mousemove', e => { document.getElementById('coord-text').textContent = `${e.latlng.lat.toFixed(6)}, ${e.latlng.lng.toFixed(6)}`; });

// ICON BAR → FLOATING PANELS
document.querySelectorAll('.ib-btn[data-fp]').forEach(btn => {
    btn.addEventListener('click', () => {
        const fpId = btn.dataset.fp;
        const fp = document.getElementById(fpId);
        const isOpen = fp.classList.contains('open');
        document.querySelectorAll('.fp').forEach(p => p.classList.remove('open'));
        document.querySelectorAll('.ib-btn[data-fp]').forEach(b => b.classList.remove('active'));
        // Also close critical panel
        document.getElementById('critical-panel').classList.add('hidden');
        document.getElementById('critical-btn').classList.remove('active');
        if (!isOpen) { fp.classList.add('open'); btn.classList.add('active'); }
    });
});
// CLOSE BUTTONS
document.querySelectorAll('.fp-close').forEach(btn => {
    btn.addEventListener('click', () => {
        const closeTarget = btn.dataset.close;
        if (closeTarget) {
            document.getElementById(closeTarget).classList.remove('open');
        }
        // Also handle critical panel close
        const cpPanel = btn.closest('#critical-panel');
        if (cpPanel) cpPanel.classList.add('hidden');
        document.querySelectorAll('.ib-btn').forEach(b => b.classList.remove('active'));
    });
});
// Click outside floating panel closes it
document.getElementById('map').addEventListener('click', (e) => {
    // Don't close when in waypoint pick mode
    if (wpPickMode !== null) return;
    document.querySelectorAll('.fp').forEach(p => p.classList.remove('open'));
    document.querySelectorAll('.ib-btn[data-fp]').forEach(b => b.classList.remove('active'));
    document.getElementById('critical-panel').classList.add('hidden');
    document.getElementById('critical-btn').classList.remove('active');
});

// ═══════════════════════════════════════════
// MAP CLICK — Start → Waypoints → End
// ═══════════════════════════════════════════
map.on('click', e => {
    // Waypoint pick mode
    if (wpPickMode !== null) {
        const c = { lat: e.latlng.lat, lng: e.latlng.lng };
        const lbl = `${c.lat.toFixed(5)}, ${c.lng.toFixed(5)}`;
        setWaypoint(wpPickMode.index, c, lbl);
        wpPickMode = null;
        map.getContainer().style.cursor = '';
        toast('✓ Durak konumu belirlendi', 'ok');
        return;
    }
    // Normal mode
    if (isEditMode) return;
    const c = { lat: e.latlng.lat, lng: e.latlng.lng };
    const lbl = `${c.lat.toFixed(5)}, ${c.lng.toFixed(5)}`;
    if (!startCoords) {
        setStart(c); inpS.value = lbl;
        toast('✓ Başlangıç belirlendi. Bitiş noktasına tıklayın.', 'ok');
    } else if (!endCoords) {
        setEnd(c); inpE.value = lbl;
        toast('✓ Bitiş belirlendi. Analiz başlatabilirsiniz!', 'ok');
    }
});

// AUTOCOMPLETE
function setupAC(inp, sugId, which) {
    const sug = document.getElementById(sugId);
    inp.addEventListener('input', () => {
        clearTimeout(searchTimer); const q = inp.value.trim();
        if (q.length < 2) { sug.classList.remove('vis'); return; }
        
        // Klasik loading state
        sug.innerHTML = '<div class="sg-it"><span class="material-icons-round spin" style="font-size:14px; color:var(--t3);">sync</span><span style="color:var(--t3)">Aranıyor...</span></div>';
        sug.classList.add('vis');
        
        searchTimer = setTimeout(async () => {
            try {
                const res = await eel.search_address(q)(); 
                sug.innerHTML = '';
                if (!res || !res.length) { 
                    sug.innerHTML = '<div class="sg-it" style="color:var(--t3);"><span class="material-icons-round">error_outline</span>Sonuç bulunamadı</div>';
                    return; 
                }
                res.forEach(r => {
                    const d = document.createElement('div'); d.className = 'sg-it';
                    const t = r.display.length > 50 ? r.display.substring(0, 50) + '…' : r.display;
                    d.innerHTML = `<span class="material-icons-round">location_on</span>${t}`;
                    d.addEventListener('click', () => {
                        inp.value = t; sug.classList.remove('vis');
                        if (which === 'start') setStart({ lat: r.lat, lng: r.lng });
                        else setEnd({ lat: r.lat, lng: r.lng });
                    }); sug.appendChild(d);
                }); 
            } catch (e) { 
                console.error(e); 
                sug.innerHTML = '<div class="sg-it" style="color:var(--red);"><span class="material-icons-round">wifi_off</span>Bağlantı hatası</div>';
            }
        }, 400); // 400ms debounce (API'yi yormamak için)
    });
    document.addEventListener('click', e => { if (!inp.contains(e.target) && !sug.contains(e.target)) sug.classList.remove('vis'); });
}
setupAC(inpS, 'sug-start', 'start'); setupAC(inpE, 'sug-end', 'end');

// MARKERS
function setStart(c) {
    if (startMarker) map.removeLayer(startMarker);
    startCoords = c;
    startMarker = L.marker([c.lat, c.lng], { icon: mkIcon('var(--grn)') }).addTo(map);
    // Sol tık ile başlangıcı kaldır
    startMarker.on('click', (e) => {
        L.DomEvent.stopPropagation(e);
        map.removeLayer(startMarker);
        startMarker = null;
        startCoords = null;
        inpS.value = '';
        updateWpPanelLabels();
        checkReady();
        toast('Başlangıç noktası kaldırıldı');
    });
    if (!inpS.value) inpS.value = `${c.lat.toFixed(5)}, ${c.lng.toFixed(5)}`;
    updateWpPanelLabels();
    checkReady();
    map.flyTo([c.lat, c.lng], 14, { duration: 0.8 }); // Haritayı o konuma kaydır
}
function setEnd(c) {
    if (endMarker) map.removeLayer(endMarker);
    endCoords = c;
    endMarker = L.marker([c.lat, c.lng], { icon: mkIcon('var(--red)') }).addTo(map);
    // Sol tık ile bitişi kaldır
    endMarker.on('click', (e) => {
        L.DomEvent.stopPropagation(e);
        map.removeLayer(endMarker);
        endMarker = null;
        endCoords = null;
        inpE.value = '';
        updateWpPanelLabels();
        checkReady();
        toast('Bitiş noktası kaldırıldı');
    });
    if (!inpE.value) inpE.value = `${c.lat.toFixed(5)}, ${c.lng.toFixed(5)}`;
    updateWpPanelLabels();
    checkReady();
    map.flyTo([c.lat, c.lng], 14, { duration: 0.8 }); // Haritayı o konuma kaydır
}
function checkReady() { anaBtn.disabled = !(startCoords && endCoords); }

// ═══════════════════════════════════════════
// WAYPOINT SYSTEM
// ═══════════════════════════════════════════

// WP Panel labels
function updateWpPanelLabels() {
    const sl = document.getElementById('wp-start-label');
    const el = document.getElementById('wp-end-label');
    if (sl) sl.textContent = startCoords ? `${inpS.value || startCoords.lat.toFixed(5) + ', ' + startCoords.lng.toFixed(5)}` : 'Başlangıç belirlenmedi';
    if (el) el.textContent = endCoords ? `${inpE.value || endCoords.lat.toFixed(5) + ', ' + endCoords.lng.toFixed(5)}` : 'Bitiş belirlenmedi';
}

// Add waypoint btn in toolbar → open panel
document.getElementById('add-waypoint-btn').addEventListener('click', () => {
    wpPanel.classList.toggle('hidden');
});

// Close waypoint panel
document.getElementById('wp-panel-close').addEventListener('click', () => {
    wpPanel.classList.add('hidden');
});

// Add waypoint from panel
document.getElementById('wp-add-btn').addEventListener('click', () => {
    addWaypoint();
});

function addWaypoint(coords = null, label = '') {
    const idx = waypoints.length;
    const wp = { coords: coords, label: label, marker: null };
    waypoints.push(wp);
    renderWaypointList();
    renderWaypointChips();
    if (coords) {
        placeWaypointMarker(idx);
    }
    checkReady();
    toast(`Durak ${idx + 1} eklendi`, 'ok');
}

function removeWaypoint(idx) {
    // Remove marker
    if (waypoints[idx] && waypoints[idx].marker) {
        map.removeLayer(waypoints[idx].marker);
    }
    waypoints.splice(idx, 1);
    // Re-render
    renderWaypointList();
    renderWaypointChips();
    rebuildWaypointMarkers();
    checkReady();
    toast('Durak kaldırıldı');
}

function setWaypoint(idx, coords, label) {
    if (idx >= 0 && idx < waypoints.length) {
        waypoints[idx].coords = coords;
        waypoints[idx].label = label;
        placeWaypointMarker(idx);
        renderWaypointList();
        renderWaypointChips();
        checkReady();
    }
}

function placeWaypointMarker(idx) {
    const wp = waypoints[idx];
    if (!wp || !wp.coords) return;
    if (wp.marker) map.removeLayer(wp.marker);
    wp.marker = L.marker([wp.coords.lat, wp.coords.lng], {
        icon: mkWpIcon(idx + 1),
        draggable: true
    }).addTo(map);
    
    // Sol tık ile durağı (waypoint) kaldır
    wp.marker.on('click', (e) => {
        L.DomEvent.stopPropagation(e);
        removeWaypoint(idx);
    });

    wp.marker.on('dragend', function (e) {
        const pos = e.target.getLatLng();
        wp.coords = { lat: pos.lat, lng: pos.lng };
        wp.label = `${pos.lat.toFixed(5)}, ${pos.lng.toFixed(5)}`;
        renderWaypointList();
        renderWaypointChips();
    });
}

function rebuildWaypointMarkers() {
    waypoints.forEach((wp, i) => {
        if (wp.marker) map.removeLayer(wp.marker);
        wp.marker = null;
        if (wp.coords) placeWaypointMarker(i);
    });
}

function renderWaypointList() {
    const list = document.getElementById('wp-dynamic-list');
    list.innerHTML = '';
    waypoints.forEach((wp, i) => {
        const div = document.createElement('div');
        div.className = 'wp-dynamic-item';
        const lbl = wp.label || wp.coords ? (wp.label || `${wp.coords.lat.toFixed(5)}, ${wp.coords.lng.toFixed(5)}`) : '';
        div.innerHTML = `
            <div class="wp-num">${i + 1}</div>
            <div class="wp-field">
                <input type="text" placeholder="Durak ${i + 1} — adres veya haritadan seç..." value="${lbl}" data-wp-idx="${i}" autocomplete="off">
                <div class="sugs" id="sug-wp-${i}"></div>
            </div>
            <button class="wp-pick" data-wp-idx="${i}" title="Haritadan seç"><span class="material-icons-round">my_location</span></button>
            <button class="wp-remove" data-wp-idx="${i}" title="Kaldır"><span class="material-icons-round">close</span></button>
        `;
        list.appendChild(div);

        // Setup autocomplete for this wp input
        const inp = div.querySelector('input');
        const sugEl = div.querySelector('.sugs');
        setupWpAC(inp, sugEl, i);

        // Pick from map
        div.querySelector('.wp-pick').addEventListener('click', () => {
            wpPickMode = { index: i };
            map.getContainer().style.cursor = 'crosshair';
            wpPanel.classList.add('hidden');
            toast('Haritadan durak konumu seçin...', 'inf');
        });

        // Remove
        div.querySelector('.wp-remove').addEventListener('click', () => {
            removeWaypoint(i);
        });
    });
    updateWpPanelLabels();
}

function setupWpAC(inp, sugEl, wpIdx) {
    let timer = null;
    inp.addEventListener('input', () => {
        clearTimeout(timer);
        const q = inp.value.trim();
        if (q.length < 2) { sugEl.classList.remove('vis'); return; }
        timer = setTimeout(async () => {
            try {
                const res = await eel.search_address(q)();
                sugEl.innerHTML = '';
                if (!res || !res.length) { sugEl.classList.remove('vis'); return; }
                res.forEach(r => {
                    const d = document.createElement('div'); d.className = 'sg-it';
                    const t = r.display.length > 45 ? r.display.substring(0, 45) + '…' : r.display;
                    d.innerHTML = `<span class="material-icons-round">location_on</span>${t}`;
                    d.addEventListener('click', () => {
                        inp.value = t;
                        sugEl.classList.remove('vis');
                        setWaypoint(wpIdx, { lat: r.lat, lng: r.lng }, t);
                    });
                    sugEl.appendChild(d);
                });
                sugEl.classList.add('vis');
            } catch (e) { console.error(e); }
        }, 350);
    });
    document.addEventListener('click', e => {
        if (!inp.contains(e.target) && !sugEl.contains(e.target)) sugEl.classList.remove('vis');
    });
}

function renderWaypointChips() {
    wpToolbar.innerHTML = '';
    waypoints.forEach((wp, i) => {
        const chip = document.createElement('div');
        chip.className = 'wp-chip';
        const name = wp.label ? (wp.label.length > 15 ? wp.label.substring(0, 15) + '…' : wp.label) : `Durak ${i + 1}`;
        chip.innerHTML = `
            <span class="wp-chip-dot"></span>
            <span>${name}</span>
            <button class="wp-chip-remove" title="Kaldır">&times;</button>
        `;
        chip.querySelector('.wp-chip-remove').addEventListener('click', (e) => {
            e.stopPropagation();
            removeWaypoint(i);
        });
        chip.addEventListener('click', () => {
            if (wp.coords) map.flyTo([wp.coords.lat, wp.coords.lng], 14, { duration: 0.8 });
        });
        wpToolbar.appendChild(chip);
    });
}

// ═══════════════════════════════════════════
// SEASON SELECTOR
// ═══════════════════════════════════════════
const seasonSelect = document.getElementById('season-select');
const seasonIcon = document.querySelector('.season-icon');
const SEASON_ICONS = {
    auto: 'wb_sunny', spring: 'yard', summer: 'wb_sunny',
    autumn: 'eco', winter: 'ac_unit'
};
if (seasonSelect) {
    seasonSelect.addEventListener('change', () => {
        const s = seasonSelect.value;
        if (seasonIcon) seasonIcon.textContent = SEASON_ICONS[s] || 'wb_sunny';
    });
}

// ═══════════════════════════════════════════
// PROGRESS CALLBACK FROM PYTHON
// ═══════════════════════════════════════════
eel.expose(updateAnalysisProgress);
function updateAnalysisProgress(msg) {
    if (anaBtn) {
        anaBtn.innerHTML = `<span class="material-icons-round spin">sync</span>${msg}`;
    }
    // Loading overlay'deki status text'i de güncelle
    const alStatus = document.getElementById('al-status-text');
    if (alStatus) alStatus.textContent = msg;
}

// ═══════════════════════════════════════════
// ANALYZE — Multi-waypoint + Season support
// ═══════════════════════════════════════════
anaBtn.addEventListener('click', async () => {
    if (!startCoords || !endCoords) return;
    anaBtn.disabled = true;

    // ── LOADING OVERLAY ──
    const loadingOverlay = document.createElement('div');
    loadingOverlay.id = 'analysis-loading';
    loadingOverlay.innerHTML = `
        <div class="al-content">
            <div class="al-spinner"></div>
            <div class="al-title">Güzergah Analizi Yapılıyor</div>
            <div class="al-status" id="al-status-text">Veriler toplanıyor...</div>
            <div class="al-bar"><div class="al-bar-fill"></div></div>
        </div>
    `;
    document.body.appendChild(loadingOverlay);

    // Collect all waypoints with coords
    const wpCoords = waypoints.filter(wp => wp.coords).map(wp => wp.coords);
    const season = seasonSelect ? seasonSelect.value : 'auto';
    const profile = document.getElementById('profile-select')?.value || 'balanced';
    const roadClass = document.getElementById('road-class-select')?.value || 'auto';

    try {
        const r = await eel.run_analysis(startCoords, endCoords, wpCoords, season, profile, roadClass)();

        // Loading overlay'i kaldır
        const lo = document.getElementById('analysis-loading');
        if (lo) lo.remove();

        if (r.status === 'success') {
            window.GEO.data = r;
            // Draw route
            if (routeLayer) map.removeLayer(routeLayer);
            routeLayer = L.polyline(r.route.coords, {
                color: '#0ea5e9', weight: 5, opacity: .85,
                className: 'route-line', lineJoin: 'round'
            }).addTo(map);
            map.flyToBounds(routeLayer.getBounds(), { padding: [60, 60], duration: 1.2 });
            if (typeof renderAllPanels === 'function') renderAllPanels(r);

            // Render critical points
            if (r.critical_points) renderCriticalPoints(r.critical_points);

            // Show data source badge
            const dsBadge = document.getElementById('data-source-badge');
            const dsBadgeText = document.getElementById('ds-badge-text');
            if (dsBadge) {
                if (r.real_data_used) {
                    dsBadgeText.textContent = '✓ Gerçek CBS Verileri';
                    dsBadge.classList.remove('hidden');
                    dsBadge.classList.add('ds-real');
                    dsBadge.classList.remove('ds-synthetic');
                } else {
                    dsBadgeText.textContent = '⚠ Sentetik Veri (Çevrimdışı)';
                    dsBadge.classList.remove('hidden');
                    dsBadge.classList.add('ds-synthetic');
                    dsBadge.classList.remove('ds-real');
                }
            }

            // Veri kaynakları panelini doldur
            if (r.data_sources) renderSourcesPanel(r.data_sources);

            // Açıklanabilir AI panelini doldur
            if (r.xai && typeof renderXAIPanel === 'function') renderXAIPanel(r);

            // Mühendislik panellerini doldur
            if (typeof renderEngineeringPanels === 'function') renderEngineeringPanels(r);

            // KGM Dijital İkiz panellerini doldur
            if (typeof renderKGMPanels === 'function') renderKGMPanels(r);

            // Sonuçları global'de sakla (karşılaştırma & dışa aktarma için)
            window._lastAnalysisResult = r;
            window._lastStart = startCoords;
            window._lastEnd = endCoords;
            window._lastWaypoints = wpCoords;
            window._lastRoadClass = roadClass;

            clrBtn.classList.remove('hidden');
            toast('Analiz tamamlandı!', 'ok');

            // Browser notification (uzun analizlerde kullanıcı tab'dan çıkmışsa)
            if (document.hidden && 'Notification' in window && Notification.permission === 'granted') {
                new Notification('GeoPath PRO', { body: 'Güzergah analizi tamamlandı!', icon: 'assets/terrain/icon.png' });
            }
        } else { toast(r.error || 'Hata', 'err'); }
    } catch (e) {
        console.error(e); toast('Bağlantı hatası', 'err');
        const lo = document.getElementById('analysis-loading');
        if (lo) lo.remove();
    }
    anaBtn.disabled = false; anaBtn.innerHTML = '<span class="material-icons-round">insights</span>Analiz Et';
});

// ═══════════════════════════════════════════
// LANE & REGION PLANNER
// ═══════════════════════════════════════════
const editLanesBtn = document.getElementById('edit-lanes-btn');
const laneEditBar = document.getElementById('lane-edit-bar');
const leDoneBtn = document.getElementById('le-done-btn');
const leCancelBtn = document.getElementById('le-cancel-btn');

let isLaneMode = false;
let laneSplitIndices = []; // Indices of originalRouteCoords where splits occur
let laneSegmentLanes = []; // Lane counts for each segment
let lanePolylines = [];
let laneSplitMarkers = [];
let laneLabelMarkers = [];

editLanesBtn.addEventListener('click', () => {
    if (!routeLayer || !window.GEO.data) {
        toast('Önce bir rota analizi yapın', 'err');
        return;
    }
    if (isEditMode) exitEditMode(false);
    if (isLaneMode) {
        exitLaneMode(false);
    } else {
        enterLaneMode();
    }
});

function enterLaneMode() {
    isLaneMode = true;
    editLanesBtn.classList.add('active');
    laneEditBar.classList.remove('hidden');
    wpPanel.classList.add('hidden');
    document.querySelectorAll('.fp').forEach(p => p.classList.remove('open'));
    document.querySelectorAll('.ib-btn[data-fp]').forEach(b => b.classList.remove('active'));

    const coords = window.GEO.data.route.coords;
    if (!originalRouteCoords) originalRouteCoords = coords;
    
    // Initial splits
    laneSplitIndices = [0, coords.length - 1];
    
    if (window.GEO.data.lanesConfig) {
        laneSplitIndices = [...window.GEO.data.lanesConfig.indices];
        laneSegmentLanes = [...window.GEO.data.lanesConfig.lanes];
    } else {
        laneSegmentLanes = [2]; // Default 2
    }

    routeLayer.setStyle({ opacity: 0 });
    renderLaneSegments();
    toast('Rotaya tıklayarak bölgelere ayırın.', 'inf');
}

function exitLaneMode(apply) {
    isLaneMode = false;
    editLanesBtn.classList.remove('active');
    laneEditBar.classList.add('hidden');
    
    clearLaneRender();
    routeLayer.setStyle({ opacity: 0.85 });
    
    if (apply) {
        toast('Şerit maliyetleri hesaplanıyor...', 'inf');
        calculateLaneCost();
    }
}

leDoneBtn.addEventListener('click', () => exitLaneMode(true));
leCancelBtn.addEventListener('click', () => exitLaneMode(false));

function clearLaneRender() {
    lanePolylines.forEach(p => map.removeLayer(p));
    laneSplitMarkers.forEach(m => map.removeLayer(m));
    laneLabelMarkers.forEach(m => map.removeLayer(m));
    lanePolylines = [];
    laneSplitMarkers = [];
    laneLabelMarkers = [];
}

const LANE_COLORS = { 1: '#94a3b8', 2: '#38bdf8', 4: '#34d399', 6: '#fbbf24', 8: '#f43f5e' };

function renderLaneSegments() {
    clearLaneRender();
    const coords = originalRouteCoords;
    
    for (let i = 1; i < laneSplitIndices.length - 1; i++) {
        const idx = laneSplitIndices[i];
        const latlng = [coords[idx][0], coords[idx][1]];
        
        const m = L.marker(latlng, {
            icon: L.divIcon({
                className: '',
                html: '<div class="lane-split-node" title="Bölmeyi kaldır">&times;</div>',
                iconSize: [20, 20], iconAnchor: [10, 10]
            })
        }).addTo(map);
        
        m.on('click', (e) => {
            L.DomEvent.stopPropagation(e);
            laneSplitIndices.splice(i, 1);
            laneSegmentLanes.splice(i, 1);
            renderLaneSegments();
        });
        laneSplitMarkers.push(m);
    }
    
    for (let i = 0; i < laneSplitIndices.length - 1; i++) {
        const startIdx = laneSplitIndices[i];
        const endIdx = laneSplitIndices[i + 1];
        
        const segCoords = coords.slice(startIdx, endIdx + 1).map(c => [c[0], c[1]]);
        const lanes = laneSegmentLanes[i] || 2;
        const color = LANE_COLORS[lanes] || '#0ea5e9';
        
        const line = L.polyline(segCoords, {
            color: color, weight: 6, opacity: 0.9, lineJoin: 'round', className: 'lane-segment-line'
        }).addTo(map);
        
        line.on('click', (e) => {
            L.DomEvent.stopPropagation(e);
            let closestDist = Infinity, closestIdx = startIdx;
            for (let j = startIdx + 1; j < endIdx; j++) {
                const pt = L.latLng(coords[j][0], coords[j][1]);
                const d = pt.distanceTo(e.latlng);
                if (d < closestDist) { closestDist = d; closestIdx = j; }
            }
            if (closestIdx !== startIdx && closestIdx !== endIdx) {
                laneSplitIndices.splice(i + 1, 0, closestIdx);
                laneSegmentLanes.splice(i + 1, 0, lanes);
                renderLaneSegments();
            }
        });
        lanePolylines.push(line);
        
        const midIdx = startIdx + Math.floor((endIdx - startIdx) / 2);
        const midLatlng = [coords[midIdx][0], coords[midIdx][1]];
        
        const lbl = L.marker(midLatlng, {
            icon: L.divIcon({
                className: '',
                html: `<div class="lane-label" style="background:${color}">${lanes} Şerit ▼</div>`,
                iconSize: [80, 24], iconAnchor: [40, 12]
            })
        }).addTo(map);
        
        lbl.on('click', (e) => {
            L.DomEvent.stopPropagation(e);
            const nextMap = { 1:2, 2:4, 4:6, 6:8, 8:1 };
            laneSegmentLanes[i] = nextMap[lanes] || 2;
            renderLaneSegments();
        });
        laneLabelMarkers.push(lbl);
    }
}

async function calculateLaneCost() {
    const coords = originalRouteCoords;
    const segments = [];
    
    for (let i = 0; i < laneSplitIndices.length - 1; i++) {
        const startIdx = laneSplitIndices[i];
        const endIdx = laneSplitIndices[i + 1];
        let dMs = 0;
        for (let j = startIdx; j < endIdx; j++) {
            const p1 = L.latLng(coords[j][0], coords[j][1]);
            const p2 = L.latLng(coords[j+1][0], coords[j+1][1]);
            dMs += p1.distanceTo(p2);
        }
        segments.push({
            distance_km: Math.max(0.001, dMs / 1000.0),
            lanes: laneSegmentLanes[i] || 2
        });
    }
    
    window.GEO.data.lanesConfig = { indices: laneSplitIndices, lanes: laneSegmentLanes, segments };
    
    try {
        const res = await eel.recalculate_cost(window.GEO.data.route, 2, segments)();
        if (res.status === 'success') {
            window.GEO.data.cost_data = res.cost_data;
            if (typeof renderAllPanels === 'function') {
                renderAllPanels(window.GEO.data);
            }
            toast('Şerit konfigürasyonu uygulandı ve maliyet güncellendi!', 'ok');
            document.getElementById('fp-cost').classList.add('open'); // Raporu görmek için otomatik açalım
        } else {
            toast('Maliyet hesaplanırken hata oluştu.', 'err');
        }
    } catch(e) {
        console.error(e);
        toast('Hata', 'err');
    }
}

// ═══════════════════════════════════════════
// ROUTE EDITING
// ═══════════════════════════════════════════
const editRouteBtn = document.getElementById('edit-route-btn');
const routeEditBar = document.getElementById('route-edit-bar');
const reDoneBtn = document.getElementById('re-done-btn');
const reCancelBtn = document.getElementById('re-cancel-btn');

editRouteBtn.addEventListener('click', () => {
    if (!routeLayer || !window.GEO.data) {
        toast('Önce bir rota analizi yapın', 'err');
        return;
    }
    if (isEditMode) {
        exitEditMode(false);
    } else {
        enterEditMode();
    }
});

function enterEditMode() {
    isEditMode = true;
    editRouteBtn.classList.add('active');
    routeEditBar.classList.remove('hidden');
    // Close waypoint panel
    wpPanel.classList.add('hidden');
    // Close floating panels
    document.querySelectorAll('.fp').forEach(p => p.classList.remove('open'));
    document.querySelectorAll('.ib-btn[data-fp]').forEach(b => b.classList.remove('active'));

    // Store original coords for undo
    originalRouteCoords = routeLayer.getLatLngs().map(ll => [ll.lat, ll.lng]);

    // Make polyline editable by adding drag handles
    makeRouteEditable();
    toast('Rota düzenleme modu aktif — yolu sürükleyerek düzenleyin', 'inf');
}

function exitEditMode(apply) {
    isEditMode = false;
    editRouteBtn.classList.remove('active');
    routeEditBar.classList.add('hidden');

    // Remove edit handles
    clearEditHandles();

    if (!apply && originalRouteCoords) {
        // Restore original route
        routeLayer.setLatLngs(originalRouteCoords.map(c => L.latLng(c[0], c[1])));
        toast('Düzenlemeler geri alındı');
    } else {
        // Keep edited route — update the stored data
        const newCoords = routeLayer.getLatLngs().map(ll => [ll.lat, ll.lng]);
        if (window.GEO.data && window.GEO.data.route) {
            window.GEO.data.route.coords = newCoords;
        }
        toast('Rota düzenlemesi onaylandı!', 'ok');
    }
    originalRouteCoords = null;
}

reDoneBtn.addEventListener('click', () => exitEditMode(true));
reCancelBtn.addEventListener('click', () => exitEditMode(false));

// Editable route handles
let editHandles = [];

function makeRouteEditable() {
    clearEditHandles();
    if (!routeLayer) return;

    const latlngs = routeLayer.getLatLngs();
    // Place handles at strategic points along the route
    const handleCount = Math.min(20, Math.max(5, Math.floor(latlngs.length / 5)));
    const step = Math.max(1, Math.floor(latlngs.length / handleCount));

    for (let i = 0; i < latlngs.length; i += step) {
        createEditHandle(i, latlngs[i]);
    }
    // Always add last point
    if (latlngs.length > 1) {
        createEditHandle(latlngs.length - 1, latlngs[latlngs.length - 1]);
    }

    // Also add midpoint handles for inserting new points
    for (let i = 0; i < latlngs.length - step; i += step) {
        const nextI = Math.min(i + step, latlngs.length - 1);
        const mid = L.latLng(
            (latlngs[i].lat + latlngs[nextI].lat) / 2,
            (latlngs[i].lng + latlngs[nextI].lng) / 2
        );
        createMidHandle(i, nextI, mid);
    }
}

function createEditHandle(routeIdx, latlng) {
    const icon = L.divIcon({
        className: '',
        html: '<div class="route-edit-handle"></div>',
        iconSize: [14, 14],
        iconAnchor: [7, 7]
    });

    const marker = L.marker(latlng, { icon, draggable: true, zIndexOffset: 1000 }).addTo(map);

    marker.on('drag', (e) => {
        const pos = e.target.getLatLng();
        const latlngs = routeLayer.getLatLngs();
        if (routeIdx < latlngs.length) {
            latlngs[routeIdx] = pos;
            routeLayer.setLatLngs(latlngs);
        }
    });

    marker.on('dragend', () => {
        // Rebuild handles
        setTimeout(() => makeRouteEditable(), 100);
    });

    editHandles.push(marker);
}

function createMidHandle(fromIdx, toIdx, latlng) {
    const icon = L.divIcon({
        className: '',
        html: '<div class="route-edit-handle" style="opacity:.4;width:8px;height:8px;background:#0ea5e9"></div>',
        iconSize: [12, 12],
        iconAnchor: [6, 6]
    });

    const marker = L.marker(latlng, { icon, draggable: true, zIndexOffset: 999 }).addTo(map);

    marker.on('dragstart', (e) => {
        // Insert this point into the route
        const pos = e.target.getLatLng();
        const latlngs = routeLayer.getLatLngs();
        const insertIdx = Math.min(fromIdx + Math.floor((toIdx - fromIdx) / 2), latlngs.length);
        latlngs.splice(insertIdx, 0, pos);
        routeLayer.setLatLngs(latlngs);
    });

    marker.on('drag', (e) => {
        const latlngs = routeLayer.getLatLngs();
        const pos = e.target.getLatLng();
        // Find closest point in route
        let closest = 0, minDist = Infinity;
        latlngs.forEach((ll, idx) => {
            const d = ll.distanceTo(pos);
            if (d < minDist) { minDist = d; closest = idx; }
        });
        latlngs[closest] = pos;
        routeLayer.setLatLngs(latlngs);
    });

    marker.on('dragend', () => {
        setTimeout(() => makeRouteEditable(), 100);
    });

    editHandles.push(marker);
}

function clearEditHandles() {
    editHandles.forEach(m => map.removeLayer(m));
    editHandles = [];
}

// ═══════════════════════════════════════════
// CRITICAL POINTS
// ═══════════════════════════════════════════
const criticalBtn = document.getElementById('critical-btn');
const criticalPanel = document.getElementById('critical-panel');
const cpCloseBtn = document.getElementById('cp-close');

criticalBtn.addEventListener('click', () => {
    const isHidden = criticalPanel.classList.contains('hidden');
    // Close other panels
    document.querySelectorAll('.fp').forEach(p => p.classList.remove('open'));
    document.querySelectorAll('.ib-btn[data-fp]').forEach(b => b.classList.remove('active'));

    if (isHidden) {
        criticalPanel.classList.remove('hidden');
        criticalBtn.classList.add('active');
    } else {
        criticalPanel.classList.add('hidden');
        criticalBtn.classList.remove('active');
    }
});

cpCloseBtn.addEventListener('click', () => {
    criticalPanel.classList.add('hidden');
    criticalBtn.classList.remove('active');
});

function renderCriticalPoints(points) {
    // Clear old markers
    criticalMarkers.forEach(m => map.removeLayer(m));
    criticalMarkers = [];

    const cpBody = document.getElementById('cp-body');
    if (!points || !points.length) {
        cpBody.innerHTML = '<div class="fp-empty"><span class="material-icons-round">check_circle</span><p>Kritik nokta bulunamadı</p></div>';
        return;
    }

    let html = '';
    points.forEach((pt, i) => {
        const typeClass = pt.type || 'info'; // warning, danger, info, success
        const iconName = {
            'warning': 'warning',
            'danger': 'dangerous',
            'info': 'lightbulb',
            'success': 'tips_and_updates'
        }[typeClass] || 'info';

        html += `
            <div class="cp-card cp-${typeClass}" data-cp-idx="${i}">
                <div class="cp-card-head">
                    <span class="material-icons-round cp-icon">${iconName}</span>
                    <span class="cp-card-title">${pt.title}</span>
                    <span class="cp-card-km">${pt.km} km</span>
                </div>
                <div class="cp-card-body">${pt.description}</div>
                <div class="cp-card-action">
                    <button onclick="focusCriticalPoint(${i})"><span class="material-icons-round">center_focus_strong</span>Haritada Göster</button>
                </div>
            </div>
        `;

        // Add marker on map
        if (pt.lat && pt.lng) {
            const mIcon = L.divIcon({
                className: '',
                html: `<div class="cp-marker cp-m-${typeClass}"><span class="material-icons-round" style="font-size:14px">${iconName}</span></div>`,
                iconSize: [28, 28],
                iconAnchor: [14, 14]
            });
            const marker = L.marker([pt.lat, pt.lng], { icon: mIcon, zIndexOffset: 500 }).addTo(map);
            marker.bindPopup(`<div style="min-width:180px"><strong>${pt.title}</strong><br><small style="color:#666">${pt.km} km</small><p style="margin:6px 0 0;font-size:12px">${pt.description}</p></div>`, {
                className: 'cp-popup',
                maxWidth: 250
            });
            criticalMarkers.push(marker);
        }
    });

    cpBody.innerHTML = html;

    // Click on card → focus on map
    cpBody.querySelectorAll('.cp-card').forEach(card => {
        card.addEventListener('click', () => {
            const idx = parseInt(card.dataset.cpIdx);
            focusCriticalPoint(idx);
        });
    });
}

window.focusCriticalPoint = function (idx) {
    if (criticalMarkers[idx]) {
        const ll = criticalMarkers[idx].getLatLng();
        map.flyTo(ll, 14, { duration: 0.8 });
        criticalMarkers[idx].openPopup();
    }
};

// ═══════════════════════════════════════════
// CLEAR
// ═══════════════════════════════════════════
clrBtn.addEventListener('click', () => {
    if (startMarker) { map.removeLayer(startMarker); startMarker = null; }
    if (endMarker) { map.removeLayer(endMarker); endMarker = null; }
    if (routeLayer) { map.removeLayer(routeLayer); routeLayer = null; }
    // Clear waypoints
    waypoints.forEach(wp => { if (wp.marker) map.removeLayer(wp.marker); });
    waypoints = [];
    renderWaypointList();
    renderWaypointChips();
    // Clear critical markers
    criticalMarkers.forEach(m => map.removeLayer(m));
    criticalMarkers = [];
    // Clear edit handles
    clearEditHandles();
    isEditMode = false;
    editRouteBtn.classList.remove('active');
    routeEditBar.classList.add('hidden');

    startCoords = null; endCoords = null; inpS.value = ''; inpE.value = '';
    crdS.textContent = '—'; crdE.textContent = '—';
    anaBtn.disabled = true; clrBtn.classList.add('hidden'); window.GEO.data = null;
    ['report-body', 'tech-body', 'cost-body'].forEach(id => {
        document.getElementById(id).innerHTML = '<div class="fp-empty"><span class="material-icons-round">hourglass_empty</span><p>Analiz bekleniyor</p></div>';
    });
    // XAI panelini temizle
    const xaiBody = document.getElementById('xai-body');
    if (xaiBody) xaiBody.innerHTML = '<div class="fp-empty"><span class="material-icons-round">psychology</span><p>Analiz sonrası AI açıklamaları burada görünecek</p></div>';
    // Yeni panelleri temizle
    ['construction-body', 'eia-body', 'landslide-body', 'structures-body', 'compare-body',
     'compliance-body', 'uys-body', 'lcca-body', 'safety-body', 'winter-body'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.innerHTML = '<div class="fp-empty"><span class="material-icons-round">hourglass_empty</span><p>Analiz bekleniyor</p></div>';
    });
    // Heatmap temizle
    if (typeof clearHeatmap === 'function') clearHeatmap();
    // Karşılaştırma temizle
    if (typeof clearCompare === 'function') clearCompare();
    // Hava durumu widget
    const ww = document.getElementById('weather-widget');
    if (ww) ww.innerHTML = '<span class="material-icons-round" style="font-size:14px;color:var(--t3)">cloud</span>';
    window._lastAnalysisResult = null;
    document.getElementById('cp-body').innerHTML = '<div class="fp-empty"><span class="material-icons-round">info</span><p>Analiz sonrası kritik noktalar burada görünecek</p></div>';
    document.querySelectorAll('.fp').forEach(p => p.classList.remove('open'));
    document.querySelectorAll('.ib-btn').forEach(b => b.classList.remove('active'));
    criticalPanel.classList.add('hidden');
    wpPanel.classList.add('hidden');
    // Hide data source badge
    const dsBadge = document.getElementById('data-source-badge');
    if (dsBadge) dsBadge.classList.add('hidden');
    
    updateWpPanelLabels();
    toast('Proje sıfırlandı');
});

// ═══════════════════════════════════════════
// 3D VIEWER LOGIC (Three.js — terrain3d.js'den)
// ═══════════════════════════════════════════
const btn3dSidebar = document.getElementById('btn-3d-sidebar');
const modal3dEl = document.getElementById('modal-3d');
const close3dBtnEl = document.getElementById('close-3d-btn');

if (btn3dSidebar && modal3dEl && close3dBtnEl) {
    btn3dSidebar.addEventListener('click', () => {
        if (!window.GEO.data || !window.GEO.data.elevation_grid) {
            toast('Önce bir güzergah analizi yapın', 'err');
            return;
        }
        modal3dEl.classList.remove('hidden');
        if (typeof render3DMap === 'function') {
            setTimeout(() => render3DMap(), 300);
        }
    });

    close3dBtnEl.addEventListener('click', () => {
        modal3dEl.classList.add('hidden');
        if (typeof cleanup3D === 'function') cleanup3D();
    });
}

// ═══════════════════════════════════════════
// VERİ KAYNAKLARI PANELİ
// ═══════════════════════════════════════════
function renderSourcesPanel(dataSources) {
    const body = document.getElementById('sources-body');
    if (!body || !dataSources) return;

    const iconMap = {
        elevation: '⛰️', slope: '📐', hydrology: '💧', settlement: '🏠',
        vegetation: '🌳', landcover: '🌾', seismic: '🌍', seismic_usgs: '🌍',
        seismic_afad: '🌍', soil: '🪨', fire: '🔥'
    };
    const nameMap = {
        elevation: 'Yükseklik', slope: 'Eğim', hydrology: 'Hidroloji',
        settlement: 'Yerleşim', vegetation: 'Vejetasyon', landcover: 'Arazi Örtüsü',
        seismic: 'Sismik Risk', seismic_usgs: 'USGS Deprem', seismic_afad: 'AFAD Deprem',
        soil: 'Zemin', fire: 'Yangın'
    };

    let html = '<div class="src-list">';
    for (const [key, source] of Object.entries(dataSources)) {
        const icon = iconMap[key] || '📌';
        const name = nameMap[key] || key;
        const isSynthetic = source.includes('Sentetik');
        const isDisabled = source.includes('Devre dışı');
        const statusClass = isSynthetic ? 'src-warn' : (isDisabled ? 'src-err' : 'src-ok');
        const statusIcon = isSynthetic ? '⚠️' : (isDisabled ? '❌' : '✅');

        html += `<div class="src-item ${statusClass}">
            <span class="src-icon">${icon}</span>
            <div class="src-info">
                <div class="src-name">${name}</div>
                <div class="src-value">${source}</div>
            </div>
            <span class="src-status">${statusIcon}</span>
        </div>`;
    }
    html += '</div>';
    body.innerHTML = html;
}

// ═══════════════════════════════════════════
// CUSTOM PREMIUM DROPDOWNS
// ═══════════════════════════════════════════
function initCustomSelects() {
    const selects = document.querySelectorAll('.tb-season > select.styled-select');
    
    selects.forEach(select => {
        // Create custom wrapper
        const wrapper = select.parentElement;
        
        // Find existing icon if any
        const icon = wrapper.querySelector('.season-icon');
        
        // Create trigger
        const trigger = document.createElement('div');
        trigger.className = 'cs-trigger';
        
        const label = document.createElement('span');
        label.className = 'label';
        
        const chevron = document.createElement('span');
        chevron.className = 'material-icons-round chevron';
        chevron.textContent = 'expand_more';
        
        // Build initial trigger content
        selectedOpt = select.options[select.selectedIndex];
        label.textContent = selectedOpt ? selectedOpt.text : 'Seçiniz';
        
        trigger.appendChild(label);
        trigger.appendChild(chevron);
        
        // Create menu
        const menu = document.createElement('div');
        menu.className = 'cs-menu';
        
        // Populate options
        Array.from(select.options).forEach((opt, idx) => {
            const optDiv = document.createElement('div');
            optDiv.className = 'cs-option';
            if (opt.selected) optDiv.classList.add('selected');
            optDiv.textContent = opt.text;
            
            optDiv.addEventListener('click', (e) => {
                e.stopPropagation();
                // Update native select
                select.selectedIndex = idx;
                select.dispatchEvent(new Event('change'));
                
                // Update custom UI
                label.textContent = opt.text;
                menu.querySelectorAll('.cs-option').forEach(o => o.classList.remove('selected'));
                optDiv.classList.add('selected');
                wrapper.classList.remove('active-dd');
            });
            menu.appendChild(optDiv);
        });
        
        wrapper.appendChild(trigger);
        wrapper.appendChild(menu);
        
        // Toggle menu
        trigger.addEventListener('click', (e) => {
            e.stopPropagation();
            const isActive = wrapper.classList.contains('active-dd');
            document.querySelectorAll('.tb-season').forEach(s => s.classList.remove('active-dd'));
            if (!isActive) wrapper.classList.add('active-dd');
        });
    });
    
    // Close dropdowns on outside click
    document.addEventListener('click', () => {
        document.querySelectorAll('.tb-season').forEach(s => s.classList.remove('active-dd'));
    });
}
document.addEventListener('DOMContentLoaded', initCustomSelects);
