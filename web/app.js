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

    // ── USER SESSION DISPLAY ──
    try {
        const user = JSON.parse(sessionStorage.getItem('geopath_user') || '{}');
        const nameEl = document.getElementById('user-display-name');
        const avatarEl = document.getElementById('user-avatar');
        if (nameEl && user.display_name) nameEl.textContent = user.display_name;
        if (avatarEl && user.username) avatarEl.textContent = user.username.charAt(0).toUpperCase();
    } catch (e) { /* ignore */ }
});

// ── LOGOUT ──
document.getElementById('btn-logout')?.addEventListener('click', () => {
    if (confirm('Çıkış yapmak istediğinize emin misiniz?')) {
        sessionStorage.removeItem('geopath_user');
        window.location.href = '/auth/login.html';
    }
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
// id="map" olan <div> yüzünden window.map aksi halde DOM öğesini gösterir.
window.map = map;
L.control.attribution({ prefix: false, position: 'bottomleft' })
    .addAttribution('© OpenStreetMap katkıcıları (ODbL) · Uydu © Esri · Arazi © OpenTopoMap (CC-BY-SA)').addTo(map);

// Dış kaynaklı metinleri (OSM adları, dosya öznitelikleri) HTML'e güvenle yazmak için
function esc(v) {
    return String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

const tiles = {
    voyager: L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { maxNativeZoom: 19, maxZoom: 22, crossOrigin: true }),
    satellite: L.layerGroup([
        L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', { maxNativeZoom: 18, maxZoom: 22, crossOrigin: true }),
        L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}', { maxNativeZoom: 18, maxZoom: 22 }),
        L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}', { maxNativeZoom: 18, maxZoom: 22 })
    ]),
    topo: L.tileLayer('https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png', { maxNativeZoom: 17, maxZoom: 22 })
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
let criticalClusterGroup = null;
let isEditMode = false;
let wpPickMode = null; // null or {index: number}

window.GEO = { data: null };
const inpS = document.getElementById('inp-start'), inpE = document.getElementById('inp-end');
const crdS = document.getElementById('coord-start'), crdE = document.getElementById('coord-end');
const anaBtn = document.getElementById('analyze-btn'), clrBtn = document.getElementById('clear-btn');
const wpPanel = document.getElementById('waypoints-panel');
const wpDynamicList = document.getElementById('wp-dynamic-list');
const wpToolbar = document.getElementById('waypoints-toolbar');

// TOAST
function toast(m, t = 'inf', ms = 3200) {
    const c = document.getElementById('toasts'), e = document.createElement('div');
    e.className = 'toast ' + t; e.textContent = m; c.appendChild(e);
    setTimeout(() => e.remove(), ms);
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
        document.body.classList.toggle('dark-theme', isL);
        document.body.classList.toggle('light-theme', !isL);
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

        if (isOpen) {
            fp.classList.remove('open');
            btn.classList.remove('active');
        } else {
            fp.classList.add('open');
            btn.classList.add('active');
            // Bring to front
            highestZIndex++;
            fp.style.zIndex = highestZIndex;
        }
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
// Click outside logic removed to allow user to manage windows freely.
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
                    d.innerHTML = `<span class="material-icons-round">location_on</span>${esc(t)}`;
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
                <input type="text" placeholder="Durak ${i + 1} — adres veya haritadan seç..." value="${esc(lbl)}" data-wp-idx="${i}" autocomplete="off">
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
                    d.innerHTML = `<span class="material-icons-round">location_on</span>${esc(t)}`;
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
            <span>${esc(name)}</span>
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
        // Sync to toolbar
        const tb = document.getElementById('season-select-tb');
        if (tb) {
            tb.value = s;
            const wrapper = tb.parentElement;
            const label = wrapper.querySelector('.cs-trigger .label');
            if (label) label.textContent = tb.options[tb.selectedIndex].text;
            wrapper.querySelectorAll('.cs-option').forEach(opt => {
                opt.classList.toggle('selected', opt.textContent === label.textContent);
            });
        }
    });
}

// Global sync function for toolbar -> settings panel
window.syncSettings = function (type, val) {
    if (type === 'season') {
        const sel = document.getElementById('season-select');
        if (sel) { sel.value = val; sel.dispatchEvent(new Event('change')); }
    }
};

// ═══════════════════════════════════════════
// PROGRESS CALLBACK FROM PYTHON
// ═══════════════════════════════════════════
eel.expose(updateAnalysisProgress);
function updateAnalysisProgress(msg, pct) {
    if (anaBtn?.disabled) {   // rota düzenlemesi de ilerleme gönderir; o sırada düğme değişmez
        anaBtn.innerHTML = `<span class="material-icons-round spin">sync</span>Analiz Ediliyor...`;
    }

    // Logları paragraf yapma, sadece anlık işlemi göster
    const alLogs = document.getElementById('al-logs');
    if (alLogs) {
        // Gereksiz tekrar eden ilerleme mesajlarını atla
        if (msg.includes('Yükseklik verisi:') || msg.includes('Deneme') || msg.includes('İşleniyor')) {
            // pass
        } else {
            let cleanMsg = msg.replace(/^[^a-zA-ZğüşıöçĞÜŞİÖÇ0-9]+/, '').trim();
            if (cleanMsg.endsWith('...')) cleanMsg = cleanMsg.slice(0, -3) + '...';
            if (cleanMsg.length > 0) cleanMsg = cleanMsg.charAt(0).toUpperCase() + cleanMsg.slice(1);

            // Append yerine direkt içeriği değiştir (sadece aktif olanı yazsın)
            alLogs.innerHTML = `<span class="al-log-sentence" style="font-weight:500; color:var(--t2);">${cleanMsg}</span>`;
        }
    }

    // Loading overlay'deki status text'i progress bar ile değiştir
    const alStatus = document.getElementById('al-status-text');
    if (alStatus) {
        if (pct !== undefined && pct !== null) {
            alStatus.innerHTML = `
                <div style="width:100%; max-width: 200px; background: #e2e8f0; border-radius: 6px; height: 16px; margin-top: 6px; overflow: hidden; position: relative;">
                    <div style="width: ${pct}%; background: #0ea5e9; height: 100%; transition: width 0.4s ease;"></div>
                    <span style="position: absolute; width: 100%; text-align: center; top: 0; left: 0; font-size: 10px; line-height: 16px; color: ${pct > 55 ? '#fff' : '#334155'}; font-weight: 600;">%${pct}</span>
                </div>
            `;
            // Alttaki belirsiz loader çizgisini de yüzdelik yapalım
            const loaderRunner = document.querySelector('.al-loader-runner');
            if (loaderRunner) {
                loaderRunner.style.animation = 'none';
                loaderRunner.style.width = pct + '%';
            }
        } else {
            // PCT yoksa fallback olarak sadece metin
            alStatus.textContent = msg;
        }
    }
}

// ═══════════════════════════════════════════
// ANALYZE — Multi-waypoint + Season support
// ═══════════════════════════════════════════

let optData = null;
let ignoreOpt = false;
let aiStrategyData = [];
let aiPreferences = {};

document.getElementById('aiw-close-btn')?.addEventListener('click', () => {
    document.getElementById('ai-wizard-modal').classList.add('hidden');
    anaBtn.disabled = false;
    anaBtn.innerHTML = '<span class="material-icons-round">insights</span>Analiz Et';
});

document.getElementById('aiw-start-btn')?.addEventListener('click', () => {
    document.getElementById('ai-wizard-modal').classList.add('hidden');
    ignoreOpt = true;
    anaBtn.disabled = false;
    anaBtn.click();
});

function renderAIWizard(questions) {
    aiStrategyData = questions;
    aiPreferences = {};
    const body = document.getElementById('aiw-body');
    const btn = document.getElementById('aiw-start-btn');
    const status = document.getElementById('aiw-status');
    if (!body || !btn) return;

    body.innerHTML = '';
    // Buton her zaman aktif — kullanıcı hiçbir soruya cevap vermeden de başlatabilir
    btn.disabled = false;
    btn.style.opacity = '1';
    btn.style.cursor = 'pointer';
    if (status) {
        status.textContent = "Seçim yapmadan da devam edebilirsiniz";
        status.style.color = 'var(--t3)';
    }

    questions.forEach((q, idx) => {
        const card = document.createElement('div');
        card.className = 'aiw-q-card';
        card.dataset.qid = q.id;
        card.innerHTML = `
            <div class="aiw-q-head"><span class="material-icons-round">${q.icon}</span>${esc(q.title)}</div>
            <div class="aiw-q-text">${esc(q.text)}</div>
            <div class="aiw-options" id="opts-${idx}"></div>
        `;
        const optsDiv = card.querySelector('.aiw-options');
        q.options.forEach(opt => {
            const ob = document.createElement('button');
            ob.className = 'aiw-opt-btn';
            ob.innerHTML = `<span class="material-icons-round">${opt.icon}</span><span>${opt.label}</span>`;
            ob.onclick = () => {
                // Seçili olan "Geç" butonunun da seçimini kaldır
                optsDiv.querySelectorAll('.aiw-opt-btn').forEach(b => b.classList.remove('selected'));
                ob.classList.add('selected');
                aiPreferences[q.id] = opt.value;
                updateWizardStatus();
            };
            optsDiv.appendChild(ob);
        });
        // "Geç" butonu — bu soruyu boş bırakıp algoritmaya karar verdirmek için
        const skipBtn = document.createElement('button');
        skipBtn.className = 'aiw-opt-btn aiw-skip-btn';
        skipBtn.innerHTML = `<span class="material-icons-round">skip_next</span><span>Geç (A.I. Karar Versin)</span>`;
        skipBtn.onclick = () => {
            optsDiv.querySelectorAll('.aiw-opt-btn').forEach(b => b.classList.remove('selected'));
            skipBtn.classList.add('selected');
            delete aiPreferences[q.id]; // Tercih silindi, algoritma kendi karar verecek
            updateWizardStatus();
        };
        optsDiv.appendChild(skipBtn);
        body.appendChild(card);
    });

    function updateWizardStatus() {
        const answered = Object.keys(aiPreferences).length;
        const total = questions.length;
        if (status) {
            if (answered === total) {
                status.textContent = `${answered}/${total} soru yanıtlandı — Hazır`;
                status.style.color = 'var(--grn)';
            } else if (answered > 0) {
                status.textContent = `${answered}/${total} soru yanıtlandı`;
                status.style.color = 'var(--amber)';
            } else {
                status.textContent = "Seçim yapmadan da devam edebilirsiniz";
                status.style.color = 'var(--t3)';
            }
        }
    }
}

document.getElementById('opt-close-btn')?.addEventListener('click', () => {
    document.getElementById('optimization-modal').classList.add('hidden');
    anaBtn.disabled = false;
    anaBtn.innerHTML = '<span class="material-icons-round">insights</span>Analiz Et';
});
document.getElementById('opt-ignore-btn')?.addEventListener('click', () => {
    document.getElementById('optimization-modal').classList.add('hidden');
    ignoreOpt = true;
    anaBtn.disabled = false;
    anaBtn.click();
});
document.getElementById('opt-accept-btn')?.addEventListener('click', () => {
    document.getElementById('optimization-modal').classList.add('hidden');
    if (optData && optData.suggested) {
        setStart(optData.new_start);
        setEnd(optData.new_end);
        map.flyToBounds([optData.new_start, optData.new_end], { padding: [60, 60], duration: 1.2 });
    }
    ignoreOpt = true;
    setTimeout(() => {
        anaBtn.disabled = false;
        anaBtn.click();
    }, 1000); // 1 saniye bekle harita kaysın
});

// --- Modal logic for Analysis Modes ---
let detailedAnalysisParams = null;
const amodeModal = document.getElementById('analysis-mode-modal');
const damodeModal = document.getElementById('detailed-analysis-modal');

document.getElementById('amode-close-btn')?.addEventListener('click', () => {
    amodeModal.classList.add('hidden');
    anaBtn.disabled = false;
});

document.getElementById('damode-close-btn')?.addEventListener('click', () => {
    damodeModal.classList.add('hidden');
    anaBtn.disabled = false;
});

document.getElementById('damode-cancel-btn')?.addEventListener('click', () => {
    damodeModal.classList.add('hidden');
    anaBtn.disabled = false;
});

document.getElementById('amode-quick-btn')?.addEventListener('click', () => {
    amodeModal.classList.add('hidden');
    detailedAnalysisParams = null;
    aiPreferences = {};   // önceki analizin tercihleri taşınmasın
    startAnalysisProcess();
});

document.getElementById('amode-detailed-btn')?.addEventListener('click', () => {
    amodeModal.classList.add('hidden');
    damodeModal.classList.remove('hidden');
});

document.getElementById('damode-start-btn')?.addEventListener('click', () => {
    damodeModal.classList.add('hidden');
    aiPreferences = {};

    // Gather detailed params
    const daContainer = document.getElementById('da-lanes-container');
    const laneSelects = daContainer.querySelectorAll('.segment-lane-select');
    const lanesArray = Array.from(laneSelects).map(sel => parseInt(sel.value || 2));

    detailedAnalysisParams = {
        road_class: document.getElementById('da-road-class').value,
        aadt: parseInt(document.getElementById('da-aadt').value || 5000),
        speed: parseInt(document.getElementById('da-speed').value) || null,
        terrain: document.getElementById('da-terrain').value,
        max_slope: parseFloat(document.getElementById('da-max-slope').value || 8),
        lanes: lanesArray, // Artik dizi olarak gidiyor
        lane_width: parseFloat(document.getElementById('da-lane-width').value || 3.5),
        platform_width: parseFloat(document.getElementById('da-platform-width').value || 25.0),
        refuge_width: parseFloat(document.getElementById('da-refuge-width').value || 4.0)
    };

    startAnalysisProcess();
});

function renderSegmentLaneSelectors() {
    // Kullanıcı bu özelliği (segment bazlı şerit seçimi) istemediği için kapatıldı
    const qaContainer = document.getElementById('qa-lanes-container');
    const daContainer = document.getElementById('da-lanes-container');
    if (qaContainer) qaContainer.innerHTML = '';
    if (daContainer) daContainer.innerHTML = '';
}

anaBtn.addEventListener('click', () => {
    if (!startCoords || !endCoords) {
        toast('Lütfen Başlangıç ve Bitiş noktalarını seçin.', 'err');
        return;
    }
    // Show Analysis Mode Selection Modal instead of directly starting
    if (!ignoreOpt) {
        renderSegmentLaneSelectors();
        amodeModal.classList.remove('hidden');
        anaBtn.disabled = true;
    } else {
        // If ignoreOpt is true, it means we are returning from AI strategy wizard
        startAnalysisProcess();
    }
});

async function startAnalysisProcess() {
    if (!startCoords || !endCoords) return;
    anaBtn.disabled = true;

    if (!ignoreOpt) {
        anaBtn.innerHTML = `<span class="material-icons-round spin">sync</span>A.I. Tarama...`;
        try {
            // İlk önce stratejik kararları soralım
            const strategyCheck = await eel.get_ai_strategy_questions(startCoords, endCoords)();
            if (strategyCheck && strategyCheck.has_questions) {
                renderAIWizard(strategyCheck.questions);
                const m = document.getElementById('ai-wizard-modal');
                if (m) {
                    m.classList.remove('hidden');
                    return; // Sihirbazı bekle
                }
            }

        } catch (e) { console.error("Optimization/Strategy check failed:", e); }
    }
    ignoreOpt = false;

    // ── LOADING OVERLAY ──
    const loadingOverlay = document.createElement('div');
    loadingOverlay.id = 'analysis-loading';
    loadingOverlay.innerHTML = `
        <div class="al-container" id="al-container" onclick="this.classList.toggle('expanded')" title="Detayları görmek için tıklayın">
            <div class="al-header">
                <div class="al-icon-ring">
                    <span class="material-icons-round al-pulse-icon">satellite_alt</span>
                </div>
                <div class="al-text-group" style="flex:1">
                    <div class="al-title">
                        <span>Güzergah Analizi Yapılıyor <span id="al-timer" style="font-weight:700; color:var(--primary); margin-left:4px;">(00:00)</span></span>
                        <span class="material-icons-round al-expand-icon">chevron_right</span>
                    </div>
                    <div class="al-status" id="al-status-text">Veriler toplanıyor...</div>
                </div>
            </div>
            <div class="al-logs-container">
                <div class="al-logs" id="al-logs"></div>
            </div>
            <div class="al-loader-line">
                <div class="al-loader-runner"></div>
            </div>
        </div>
    `;
    document.body.appendChild(loadingOverlay);

    // Timer Logic
    const analysisStartTime = Date.now();
    const analysisTimerInterval = setInterval(() => {
        const timerEl = document.getElementById('al-timer');
        if (timerEl) {
            const diff = Math.floor((Date.now() - analysisStartTime) / 1000);
            const m = String(Math.floor(diff / 60)).padStart(2, '0');
            const s = String(diff % 60).padStart(2, '0');
            timerEl.innerText = `(${m}:${s})`;
        } else {
            clearInterval(analysisTimerInterval);
        }
    }, 1000);

    // Collect all waypoints with coords
    const wpCoords = waypoints.filter(wp => wp.coords).map(wp => wp.coords);
    const season = document.getElementById('season-select')?.value || 'auto';
    const profile = document.getElementById('profile-select')?.value || 'balanced';
    const roadClass = document.getElementById('road-class-select')?.value || 'auto';
    const slopeLimit = null;   // sınıf ve arazi tipine göre motor belirler (en çok %8)

    try {
        const r = await eel.run_analysis(
            startCoords,
            endCoords,
            wpCoords,
            season,
            profile,
            roadClass,
            detailedAnalysisParams?.lanes?.length ? detailedAnalysisParams.lanes : null,
            slopeLimit,
            Object.keys(aiPreferences).length > 0 ? aiPreferences : null,
            detailedAnalysisParams
        )();

        // Loading overlay'i kaldır
        const lo = document.getElementById('analysis-loading');
        if (lo) lo.remove();

        if (r.status === 'success') {
            window._lastStart = startCoords;
            window._lastEnd = endCoords;
            window._lastWaypoints = wpCoords;
            window._lastRequest = [season, profile, roadClass, detailedAnalysisParams];
            renderResult(r);
            document.dispatchEvent(new CustomEvent('geopath:analysis-done', { detail: r }));
            clrBtn.classList.remove('hidden');
            toast('Analiz tamamlandı!', 'ok');

            // Browser notification (uzun analizlerde kullanıcı tab'dan çıkmışsa)
            if (document.hidden && 'Notification' in window && Notification.permission === 'granted') {
                new Notification('GeoPath PRO', { body: 'Güzergah analizi tamamlandı!', icon: 'assets/terrain/icon.png' });
            }

        } else { toast(r.error || 'Hata', 'err', 7000); }

    } catch (e) {
        console.error(e); toast('Bağlantı hatası', 'err');
        const lo = document.getElementById('analysis-loading');
        if (lo) lo.remove();
    }
    anaBtn.disabled = false; anaBtn.innerHTML = '<span class="material-icons-round">insights</span>Analiz Et';
};

// ═══════════════════════════════════════════
// SONUCU ÇİZ — analiz, rota düzenleme ve proje açma aynı yolu kullanır
// ═══════════════════════════════════════════
function renderResult(r, { fly = true } = {}) {
    window.GEO.data = r;
    window._lastAnalysisResult = r;
    window._lastRoadClass = r.road_class;
    document.getElementById('icon-bar').style.display = 'flex';
    if (typeof clearHeatmap === 'function') clearHeatmap();

    // Tasarlanan eksen aynen çizilir (yeniden yumuşatma yapılmaz)
    const coords = r.route.coords;
    if (routeLayer) map.removeLayer(routeLayer);
    routeLayer = L.featureGroup().addTo(map);
    drawAlternative(r);
    (r.route.segments_coords?.length ? r.route.segments_coords : [{ coords, lanes: 2 }]).forEach(seg =>
        GeoRoadRenderer.drawAsphaltRoad(seg.coords, routeLayer, seg.lanes, r.road_class));

    const sliceKm = (a, b) => (r.elevation_profile || [])
        .filter(p => p.km >= a && p.km <= b).map(p => [p.lat, p.lng]);
    (r.lane_design?.climbing_lanes || []).forEach(cl => {
        const c = sliceKm(cl.start_km, cl.end_km);
        if (c.length > 1) L.polyline(c, { color: '#fb923c', weight: 4, opacity: 0.8, dashArray: '5, 15' })
            .bindTooltip(`<b>Tırmanma şeridi</b><br>${cl.length_m} m · ortalama %${cl.avg_grade_pct}`, { sticky: true })
            .addTo(routeLayer);
    });
    GeoRoadRenderer.renderStructuresOnRoad(r.critical_points || [], coords, routeLayer, r.route.distance_km);
    GeoRoadRenderer.attachZoomListener(map, () => routeLayer);
    GeoRoadRenderer.updateZoom(map, routeLayer);

    if (startMarker) startMarker.setLatLng(coords[0]);
    if (endMarker) endMarker.setLatLng(coords[coords.length - 1]);
    renderCriticalPoints(r.critical_points);
    drawRestricted(r.restricted_polygons);
    if (fly) map.flyToBounds(L.latLngBounds(coords), { padding: [60, 60], duration: 1.2 });

    renderConfidence(r);
    window.lastElevationData = r.elevation_profile || null;
    window.lastEarthworksData = r.earthworks || null;
    // Bir panelin hatası diğerlerini engellemesin
    [() => renderAllPanels(r), () => renderSourcesPanel(r.data_sources), () => renderXAIPanel(r),
     () => renderInsightCard(r), () => renderEngineeringPanels(r), () => renderKGMPanels(r),
     () => showElevationProfile(r.elevation_profile, r.earthworks), () => renderRouteInspector(r)]
        .forEach(f => { try { f(); } catch (e) { console.error('[Panel]', e); } });
    routeFab?.classList.remove('hidden');
    clrBtn.classList.remove('hidden');
}

const MODE_LABEL = { brownfield: 'Mevcut koridor', greenfield: 'Yeni güzergâh', manual: 'Düzenlenmiş güzergâh' };

function drawAlternative(r) {
    if (window._altLayer) { map.removeLayer(window._altLayer); window._altLayer = null; }
    const a = r.alternative;
    if (!a) return;
    window._altLayer = L.polyline(a.coords, { color: '#7c3aed', weight: 4, opacity: 0.65, dashArray: '8 8' })
        .bindTooltip(`<b>Seçilmeyen alternatif: ${MODE_LABEL[a.mode] || ''}</b><br>${a.distance_km} km · `
            + `${a.cost_million_tl} M₺ · risk ${a.risk_score}/100`, { sticky: true })
        .addTo(map);
}

function drawRestricted(polys) {
    if (window.restrictedLayerGroup) map.removeLayer(window.restrictedLayerGroup);
    window.restrictedLayerGroup = L.layerGroup().addTo(map);
    (polys || []).forEach(rp => {
        L.polygon(rp.coords.map(c => [c.lat, c.lng]), {
            color: '#ef4444', weight: 1, opacity: 0.7, fillColor: '#ef4444', fillOpacity: 0.18, dashArray: '4 4'
        }).bindTooltip(`<b style="color:#ef4444">${esc(rp.name)}</b><br><small>${rp.type === 'custom'
            ? 'Yüklenen koruma/yasak alanı' : 'Kamu/özel alan'} — güzergâha kapalı</small>`, { sticky: true })
            .addTo(window.restrictedLayerGroup);
    });
}

function renderConfidence(r) {
    const dsBadge = document.getElementById('data-source-badge');
    const box = document.getElementById('data-confidence-badge');
    const missing = Object.values(r.data_sources || {}).filter(v => v.includes('Alınamadı')).length;
    if (dsBadge) {
        document.getElementById('ds-badge-text').textContent = missing
            ? `Gerçek CBS verisi · ${missing} kaynak alınamadı` : 'Gerçek CBS verisi';
        dsBadge.classList.remove('hidden');
        dsBadge.classList.toggle('ds-real', !missing);
        dsBadge.classList.toggle('ds-synthetic', !!missing);
    }
    if (!box) return;
    const v = r.data_confidence ?? 0, fill = box.querySelector('.dc-fill');
    box.classList.remove('hidden');
    fill.style.stroke = v >= 85 ? 'var(--grn)' : v >= 60 ? 'var(--amber)' : 'var(--red)';
    fill.style.strokeDasharray = `${v}, 100`;
    document.getElementById('dc-val-text').textContent = `${v}%`;
    document.getElementById('dc-tooltip-text').textContent = `Veri güven puanı: %${v}`;
}

// UI Elements
const fabRoute = document.getElementById('fab-edit-route');
const routeFab = document.getElementById('route-edit-fab');

// ═══════════════════════════════════════════
// ROUTE EDITING
// ═══════════════════════════════════════════
const routeEditBar = document.getElementById('route-edit-bar');
const reDoneBtn = document.getElementById('re-done-btn');
const reCancelBtn = document.getElementById('re-cancel-btn');

if (fabRoute) {
    fabRoute.addEventListener('click', () => {
        if (!routeLayer || !window.GEO.data) return toast('Önce bir rota analizi yapın', 'err');
        if (isEditMode) exitEditMode(false); else enterEditMode();
    });
}

let editState = null;   // { pts, handles, mids, line, ghost }

/** Çizgiyi az sayıda tutamaca indirger (Douglas–Peucker, metre toleranslı). */
function simplifyLine(coords, tolM) {
    const p = coords.map(c => map.project(L.latLng(c), 16));
    const mpp = 156543.03 * Math.cos(coords[0][0] * Math.PI / 180) / 2 ** 16;
    return L.LineUtil.simplify(p, tolM / mpp).map(q => { const ll = map.unproject(q, 16); return [ll.lat, ll.lng]; });
}

function enterEditMode() {
    const coords = window.GEO.data.route.coords;
    let tol = 40, pts = simplifyLine(coords, tol);
    while (pts.length > 45) pts = simplifyLine(coords, tol *= 1.6);
    isEditMode = true;
    routeFab?.classList.add('hidden');
    routeEditBar.classList.remove('hidden');
    wpPanel.classList.add('hidden');
    document.querySelectorAll('.fp').forEach(p => p.classList.remove('open'));
    if (window.criticalLayerGroup) map.removeLayer(window.criticalLayerGroup);
    map.removeLayer(routeLayer);
    editState = {
        pts, handles: L.layerGroup().addTo(map),
        ghost: L.polyline(coords, { color: '#94a3b8', weight: 4, opacity: 0.6, dashArray: '8 6', interactive: false }).addTo(map),
        line: L.polyline(pts, { color: '#0ea5e9', weight: 5 }).addTo(map)
    };
    drawEditHandles();
    toast('Mavi noktaları sürükleyin. Küçük noktalar yeni köşe ekler, sağ tık köşeyi siler.', 'inf', 6000);
}

function drawEditHandles() {
    const st = editState;
    st.handles.clearLayers();
    st.line.setLatLngs(st.pts);
    const icon = (cls, n) => L.divIcon({ className: `edit-handle ${cls}`, iconSize: [n, n] });
    st.pts.forEach((p, i) => {
        const end = i === 0 || i === st.pts.length - 1;
        const m = L.marker(p, { icon: icon(end ? 'end' : 'vertex', end ? 16 : 14), draggable: !end }).addTo(st.handles);
        if (!end) {
            m.on('drag', e => { st.pts[i] = [e.latlng.lat, e.latlng.lng]; st.line.setLatLngs(st.pts); });
            m.on('dragend', drawEditHandles);
            m.on('contextmenu', e => { L.DomEvent.stop(e); st.pts.splice(i, 1); drawEditHandles(); });
        }
        if (i < st.pts.length - 1) {
            const q = st.pts[i + 1];
            let added = false;
            const mid = L.marker([(p[0] + q[0]) / 2, (p[1] + q[1]) / 2], { icon: icon('mid', 10), draggable: true }).addTo(st.handles);
            mid.on('drag', e => {
                const c = [e.latlng.lat, e.latlng.lng];
                if (added) st.pts[i + 1] = c; else { st.pts.splice(i + 1, 0, c); added = true; }
                st.line.setLatLngs(st.pts);
            });
            mid.on('dragend', drawEditHandles);
        }
    });
}

async function exitEditMode(apply) {
    const st = editState;
    if (!st) return;
    if (apply) {
        reDoneBtn.disabled = true;
        toast('Güzergâh yeniden tasarlanıyor...', 'inf');
        let r;
        try { r = await eel.reevaluate_route(st.pts)(); } catch (e) { r = { status: 'error', error: 'Bağlantı hatası' }; }
        reDoneBtn.disabled = false;
        if (r.status !== 'success') { toast(r.error || 'Hesaplanamadı', 'err', 7000); return; }
        const old = window.GEO.data.route.cost_million_tl;
        closeEdit();
        renderResult(r, { fly: false });
        const d = r.route.cost_million_tl - old;
        toast(`Güncellendi: ${r.route.distance_km} km, maliyet ${d >= 0 ? '+' : ''}${d.toFixed(0)} M₺`, 'ok', 6000);
    } else {
        closeEdit();
        routeLayer.addTo(map);
        if (window.criticalLayerGroup) window.criticalLayerGroup.addTo(map);
        routeFab?.classList.remove('hidden');
        toast('Düzenleme iptal edildi');
    }
}

function closeEdit() {
    if (!editState) return;
    [editState.handles, editState.ghost, editState.line].forEach(l => map.removeLayer(l));
    editState = null;
    isEditMode = false;
    routeEditBar.classList.add('hidden');
}

reDoneBtn?.addEventListener('click', () => exitEditMode(true));
reCancelBtn?.addEventListener('click', () => exitEditMode(false));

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

const fabToggleGraph = document.getElementById('fab-toggle-graph');
if (fabToggleGraph) {
    fabToggleGraph.addEventListener('click', () => {
        const panel = document.getElementById('elev-profile');
        if (panel) {
            if (panel.classList.contains('hidden')) window.showElevationProfile(window.lastElevationData, window.lastEarthworksData);
            else window.hideElevationProfile();
        }
    });
}

const FINDING_STYLE = {
    danger: ['#ef4444', 'dangerous'], warning: ['#f59e0b', 'warning'], info: ['#0ea5e9', 'lightbulb'],
    success: ['#10b981', 'check_circle'], settlement: ['#f59e0b', 'home'], bridge: ['#3b82f6', 'water'],
    tunnel: ['#f97316', 'subway'], junction: ['#22c55e', 'merge'], speed_limit: ['#64748b', 'speed']
};

function renderCriticalPoints(points) {
    if (window.criticalLayerGroup) map.removeLayer(window.criticalLayerGroup);
    // Kümeleme eklentisi internetten gelir; yüklenemezse noktalar kümesiz gösterilir.
    const cluster = L.markerClusterGroup || (() => Object.assign(L.featureGroup(),
        { zoomToShowLayer(m, cb) { map.setView(m.getLatLng(), Math.max(map.getZoom(), 14)); cb(); } }));
    window.criticalLayerGroup = criticalClusterGroup = cluster({
        maxClusterRadius: 32, showCoverageOnHover: false,
        iconCreateFunction: c => L.divIcon({ className: '', iconSize: [30, 30],
            html: `<div class="cp-cluster">${c.getChildCount()}</div>` })
    }).addTo(map);
    criticalMarkers = [];
    const cpBody = document.getElementById('cp-body');
    if (!points?.length) {
        cpBody.innerHTML = '<div class="fp-empty"><span class="material-icons-round">check_circle</span><p>Kritik nokta bulunamadı</p></div>';
        return;
    }
    cpBody.innerHTML = points.map((pt, i) => {
        const [, ic] = FINDING_STYLE[pt.type] || FINDING_STYLE.info;
        const cls = ['danger', 'warning', 'success', 'settlement'].includes(pt.type) ? pt.type : 'info';
        return `<div class="cp-card cp-${cls}" data-cp-idx="${i}">
            <div class="cp-card-head"><span class="material-icons-round cp-icon">${pt.icon || ic}</span>
                <span class="cp-card-title">${esc(pt.title)}</span><span class="cp-card-km">km ${pt.km}</span></div>
            <div class="cp-card-body">${esc(pt.description)}</div></div>`;
    }).join('');
    points.forEach((pt, i) => {
        const [col, ic] = FINDING_STYLE[pt.type] || FINDING_STYLE.info;
        const mk = L.marker([pt.lat, pt.lng], { icon: L.divIcon({ className: '', iconSize: [26, 26],
            html: `<div class="cp-pin" style="background:${col}"><span class="material-icons-round">${pt.icon || ic}</span></div>` }) })
            .bindPopup(`<div style="min-width:180px"><strong>${esc(pt.title)}</strong><br><small style="color:#64748b">km ${pt.km}</small>`
                + `<p style="margin:6px 0 0;font-size:12px">${esc(pt.description)}</p></div>`, { className: 'cp-popup', maxWidth: 260 });
        criticalClusterGroup.addLayer(mk);
        criticalMarkers[i] = mk;
    });
    cpBody.querySelectorAll('.cp-card').forEach(card =>
        card.addEventListener('click', () => focusCriticalPoint(+card.dataset.cpIdx)));
}

window.focusCriticalPoint = function (idx) {
    const mk = criticalMarkers[idx];
    if (mk) criticalClusterGroup.zoomToShowLayer(mk, () => mk.openPopup());
};

// ═══════════════════════════════════════════
// CLEAR
// ═══════════════════════════════════════════
clrBtn.addEventListener('click', () => {
    if (startMarker) { map.removeLayer(startMarker); startMarker = null; }
    if (endMarker) { map.removeLayer(endMarker); endMarker = null; }
    if (routeLayer) { map.removeLayer(routeLayer); routeLayer = null; }
    if (window.junctionLayerGroup) { map.removeLayer(window.junctionLayerGroup); window.junctionLayerGroup = null; }
    // Clear waypoints
    waypoints.forEach(wp => { if (wp.marker) map.removeLayer(wp.marker); });
    waypoints = [];
    renderWaypointList();
    renderWaypointChips();
    // Clear critical markers
    if (criticalClusterGroup) {
        criticalClusterGroup.clearLayers();
    }
    criticalMarkers = [];
    closeEdit();
    ['_altLayer', 'restrictedLayerGroup'].forEach(k => { if (window[k]) { map.removeLayer(window[k]); window[k] = null; } });
    document.getElementById('data-confidence-badge')?.classList.add('hidden');
    xaiCard?.classList.add('hidden');
    aiPreferences = {};

    // Hide route FAB & elevation profile
    if (routeFab) routeFab.classList.add('hidden');
    if (typeof hideElevationProfile === 'function') hideElevationProfile();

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
        seismic_afad: '🌍', soil: '🪨', fire: '🔥', road_network: '🛣️', custom: '📁'
    };
    const nameMap = {
        elevation: 'Yükseklik', slope: 'Eğim', hydrology: 'Hidroloji',
        settlement: 'Yerleşim', vegetation: 'Vejetasyon', landcover: 'Arazi Örtüsü',
        seismic: 'Sismik Risk', seismic_usgs: 'USGS Deprem', seismic_afad: 'AFAD Deprem',
        soil: 'Zemin', fire: 'Yangın', road_network: 'Karayolu Ağı', custom: 'Yüklenen Katmanlar'
    };

    let html = '<div class="src-list">';
    for (const [key, source] of Object.entries(dataSources)) {
        const icon = iconMap[key] || '📌';
        const name = nameMap[key] || key;
        const isSynthetic = /tahmin|sabit orta/.test(source);
        const isDisabled = source.includes('Alınamadı');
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
        const selectedOpt = select.options[select.selectedIndex];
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
document.addEventListener('DOMContentLoaded', () => {
    initCustomSelects();
    initDraggablePanels();
});

// ═══════════════════════════════════════════
// PANEL YÖNETİMİ (Drag & Drop + Z-Index)
// ═══════════════════════════════════════════
let highestZIndex = 1000;

function initDraggablePanels() {
    document.querySelectorAll('.fp').forEach(panel => {
        const head = panel.querySelector('.fp-head');
        if (!head) return;

        head.style.cursor = 'grab';
        let pos1 = 0, pos2 = 0, pos3 = 0, pos4 = 0;

        head.onmousedown = function (e) {
            // Buton veya input'lara tıklanmışsa sürükleme yapma
            if (e.target.closest('button') || e.target.closest('input')) return;
            e.preventDefault();

            // Paneli en öne getir
            highestZIndex++;
            panel.style.zIndex = highestZIndex;

            head.style.cursor = 'grabbing';
            pos3 = e.clientX;
            pos4 = e.clientY;

            document.onmouseup = closeDragElement;
            document.onmousemove = elementDrag;
        };

        function elementDrag(e) {
            e.preventDefault();
            pos1 = pos3 - e.clientX;
            pos2 = pos4 - e.clientY;
            pos3 = e.clientX;
            pos4 = e.clientY;

            // Eğer panel önceden right/bottom ile konumlanmışsa, onları ezip top/left'e çeviriyoruz
            const rect = panel.getBoundingClientRect();
            panel.style.bottom = 'auto';
            panel.style.right = 'auto';
            panel.style.transform = 'none';

            let newTop = rect.top - pos2;
            let newLeft = rect.left - pos1;

            // Ekran dışına taşmasını engelle
            newTop = Math.max(0, Math.min(newTop, window.innerHeight - 50));
            newLeft = Math.max(0, Math.min(newLeft, window.innerWidth - 100));

            panel.style.top = newTop + "px";
            panel.style.left = newLeft + "px";
        }

        function closeDragElement() {
            document.onmouseup = null;
            document.onmousemove = null;
            head.style.cursor = 'grab';
        }

        // Tıklandığında da öne getir (başlık dışında bir yerine tıklandığında)
        panel.addEventListener('mousedown', () => {
            highestZIndex++;
            panel.style.zIndex = highestZIndex;
        });
    });
}

// ═══════════════════════════════════════════
// MOTOR KARARLARI (XAI INSIGHT CARD) MANTIĞI
// ═══════════════════════════════════════════

const xaiCard = document.getElementById('xai-card');
const xaiToggleBtn = document.getElementById('xai-toggle-btn');
const xaiLogContainer = document.getElementById('xai-log-container');

if (xaiToggleBtn) {
    xaiToggleBtn.addEventListener('click', () => {
        xaiCard.classList.toggle('expanded');
    });
}

window.renderInsightCard = function (r) {
    if (!xaiCard || !xaiLogContainer) return;

    // Görünür yap
    xaiCard.classList.remove('hidden');
    xaiLogContainer.innerHTML = '';

    // Eğer backend'den hazır cümleler gelmişse
    let insights = r.xai?.insights || [];

    // Logları ekrana sırayla yazdır (animasyon efekti için)
    let delay = 0;
    insights.forEach(item => {
        setTimeout(() => {
            const el = document.createElement('div');
            el.className = 'xai-log-item';

            let icon = 'info';
            if (item.type === 'warn') icon = 'warning';
            if (item.type === 'success') icon = 'check_circle';

            el.innerHTML = `
                <div class="xai-log-icon ${item.type}">
                    <span class="material-icons-round" style="font-size:14px">${icon}</span>
                </div>
                <div class="xai-log-content">
                    <div class="xai-log-time">Karar</div>
                    <div>${esc(item.text)}</div>
                </div>
            `;
            xaiLogContainer.appendChild(el);
            // Otomatik aşağı kaydır
            const xaiBody = document.querySelector('.xai-body');
            if (xaiBody) xaiBody.scrollTop = xaiBody.scrollHeight;
        }, delay);
        delay += 250; // Her log 600ms arayla düşsün
    });

    // Panel kapalıysa otomatik genişlesin
    setTimeout(() => {
        if (!xaiCard.classList.contains('expanded')) {
            xaiCard.classList.add('expanded');
        }
    }, 1000);
};

// ═══════════════════════════════════════════
// ÖZEL VERİ YÜKLEME (MTA, SHP, GeoJSON vb.)
// ═══════════════════════════════════════════
window.loadedCustomFiles = window.loadedCustomFiles || [];
window.updateUploadBtnTitle = function () {
    const btn = document.getElementById('btn-upload-data');
    if (!btn) return;
    if (window.loadedCustomFiles && window.loadedCustomFiles.length > 0) {
        btn.title = "Yüklenen Katmanlar:\n" + window.loadedCustomFiles.map(f => "• " + f).join('\n') + "\n\n(Yeni eklemek için tıklayın)";
        const subtitle = btn.querySelector('.fu-subtitle');
        if (subtitle) {
            subtitle.innerText = `${window.loadedCustomFiles.length} KATMAN HAZIR`;
            subtitle.style.color = '#34d399'; // Canlı yeşil
        }
    } else {
        btn.title = "Dışarıdan Özel CBS Verisi Yükle (MTA, GeoJSON vb.)";
    }
};

const btnUploadData = document.getElementById('btn-upload-data');
if (btnUploadData) {
    btnUploadData.addEventListener('click', async () => {
        try {
            const res = await eel.upload_custom_data()();
            if (res && res.status === 'success') {
                toast(`${res.file} eklendi. ` + res.summary.map(x => `${x.count}× ${x.label}`).join(' · '), 'ok', 8000);
                if (res.all_files) {
                    window.loadedCustomFiles = res.all_files;
                    window.updateUploadBtnTitle();
                }

                // Haritada anında göster
                if (res.geojson && typeof L !== 'undefined' && typeof map !== 'undefined') {
                    const customLayer = L.geoJSON(res.geojson, {
                        style: function (feature) {
                            // Geometri tipine göre otomatik şık renklendirme
                            if (feature.geometry && feature.geometry.type === 'LineString') {
                                return { color: '#ef4444', weight: 4, opacity: 0.8, dashArray: '5, 5' }; // Çizgi (Fay vs)
                            } else if (feature.geometry && feature.geometry.type === 'Polygon') {
                                return { color: '#f59e0b', weight: 2, fillColor: '#f59e0b', fillOpacity: 0.3 }; // Poligon (Sit Alanı vs)
                            }
                            return { color: '#3b82f6', weight: 3 };
                        },
                        onEachFeature: function (feature, layer) {
                            if (feature.properties) {
                                let pop = '<div style="font-size:11px;font-family:inherit;"><b>ÖZEL KATMAN VERİSİ</b><br><hr style="margin:4px 0;border:none;border-top:1px solid #ccc;">';
                                for (let k in feature.properties) {
                                    pop += `<b style="color:#0ea5e9">${esc(k)}:</b> ${esc(feature.properties[k])}<br>`;
                                }
                                pop += '</div>';
                                layer.bindPopup(pop);
                            }
                        }
                    }).addTo(map);

                    // Haritayı yüklenen verinin konumuna kaydır
                    if (customLayer.getBounds().isValid()) {
                        map.fitBounds(customLayer.getBounds(), { padding: [50, 50] });
                    }
                }
            } else if (res && res.status === 'cancelled') {
                // Kullanıcı iptal etti
            } else {
                toast(res?.error || 'Veri yüklenirken bir hata oluştu.', 'err', 8000);
            }
        } catch (error) {
            console.error(error);
            toast('Özel veri yüklenemedi.', 'err');
        }
    });
}
