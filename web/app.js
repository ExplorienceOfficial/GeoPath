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

const tiles = {
    voyager: L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png', { maxZoom: 22 }),
    satellite: L.layerGroup([
        L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', { maxNativeZoom: 18, maxZoom: 22 }),
        L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/voyager_only_labels/{z}/{x}/{y}{r}.png', { maxNativeZoom: 19, maxZoom: 22, opacity: 1 })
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
    if (anaBtn) {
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
            <div class="aiw-q-head"><span class="material-icons-round">${q.icon}</span>${q.title}</div>
            <div class="aiw-q-text">${q.text}</div>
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
    startAnalysisProcess();
});

document.getElementById('amode-detailed-btn')?.addEventListener('click', () => {
    amodeModal.classList.add('hidden');
    damodeModal.classList.remove('hidden');
});

document.getElementById('damode-start-btn')?.addEventListener('click', () => {
    damodeModal.classList.add('hidden');

    // Gather detailed params
    const daContainer = document.getElementById('da-lanes-container');
    const laneSelects = daContainer.querySelectorAll('.segment-lane-select');
    const lanesArray = Array.from(laneSelects).map(sel => parseInt(sel.value || 2));

    detailedAnalysisParams = {
        road_class: document.getElementById('da-road-class').value,
        aadt: parseInt(document.getElementById('da-aadt').value || 5000),
        speed: parseInt(document.getElementById('da-speed').value || 110),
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

            // Strateji yoksa veya atlandıysa marker snapping'i sor
            const check = await eel.check_marker_optimization(startCoords, endCoords)();
            // User requested to hide this for now
            if (false && check && check.suggested) {
                optData = check;
                const m = document.getElementById('optimization-modal');
                const rt = document.getElementById('opt-reason-text');
                if (m && rt) {
                    rt.textContent = check.reason;
                    m.classList.remove('hidden');
                    return; // Bekle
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
    const slopeLimit = parseFloat(document.getElementById('slope-limit-input')?.value || 8);

    try {
        let lanesArray = [2];
        if (detailedAnalysisParams) {
            lanesArray = detailedAnalysisParams.lanes;
        } else {
            const qaContainer = document.getElementById('qa-lanes-container');
            if (qaContainer) {
                const laneSelects = qaContainer.querySelectorAll('.segment-lane-select');
                if (laneSelects.length > 0) {
                    lanesArray = Array.from(laneSelects).map(sel => parseInt(sel.value || 2));
                }
            }
        }
        
        const r = await eel.run_analysis(
            startCoords,
            endCoords,
            wpCoords,
            season,
            profile,
            roadClass,
            lanesArray,
            slopeLimit,
            Object.keys(aiPreferences).length > 0 ? aiPreferences : null,
            detailedAnalysisParams
        )();

        // Loading overlay'i kaldır
        const lo = document.getElementById('analysis-loading');
        if (lo) lo.remove();

        if (r.status === 'success') {
            window.GEO.data = r;

            // Analiz bittiğinde sol ikon çubuğunu görünür yap
            const iconBar = document.getElementById('icon-bar');
            if (iconBar) iconBar.style.display = 'flex';

            // Analiz tamamlandığında Özel Veri Yükle butonunu tamamen gizle (artık veri eklenmeyecek)
            const uploadBtn = document.getElementById('btn-upload-data');
            if (uploadBtn) {
                uploadBtn.style.display = 'none';
            }

            // Draw route — profesyonel yol görünümü (Catmull-Rom Spline ile yumuşatılmış)
            if (routeLayer) map.removeLayer(routeLayer);
            if (window.junctionLayerGroup) map.removeLayer(window.junctionLayerGroup);
            if (window.globalMarkerCluster) map.removeLayer(window.globalMarkerCluster);
            
            window.globalMarkerCluster = L.markerClusterGroup({
                spiderfyOnMaxZoom: true,
                showCoverageOnHover: false,
                zoomToBoundsOnClick: true,
                maxClusterRadius: 35,
                iconCreateFunction: function(cluster) {
                    return L.divIcon({
                        html: `<div class="cluster-icon" style="background:var(--grad1); color:#fff; width:34px; height:34px; border-radius:50%; display:flex; align-items:center; justify-content:center; font-weight:700; box-shadow:0 4px 12px rgba(0,0,0,0.3); border:2px solid #fff;">${cluster.getChildCount()}</div>`,
                        className: '',
                        iconSize: L.point(34, 34)
                    });
                }
            });
            map.addLayer(window.globalMarkerCluster);
            window.junctionLayerGroup = window.globalMarkerCluster;
            
            // ── CATMULL-ROM SPLİNE İNTERPOLASYONU ──
            // Grid tabanlı A* çıktısını yumuşak, eğrilik-sürekli bir karayolu geometrisine dönüştürür
            const _catmullRomSpline = (points, numPointsBetween = 6) => {
                if (points.length < 3) return points;
                const result = [points[0]];
                
                for (let i = 0; i < points.length - 1; i++) {
                    const p0 = points[Math.max(0, i - 1)];
                    const p1 = points[i];
                    const p2 = points[Math.min(points.length - 1, i + 1)];
                    const p3 = points[Math.min(points.length - 1, i + 2)];
                    
                    // Centripetal Catmull-Rom (alpha=0.5) — daha doğal eğrilik
                    for (let t = 1; t <= numPointsBetween; t++) {
                        const s = t / numPointsBetween;
                        const s2 = s * s;
                        const s3 = s2 * s;
                        
                        const lat = 0.5 * (
                            (2 * p1[0]) +
                            (-p0[0] + p2[0]) * s +
                            (2*p0[0] - 5*p1[0] + 4*p2[0] - p3[0]) * s2 +
                            (-p0[0] + 3*p1[0] - 3*p2[0] + p3[0]) * s3
                        );
                        const lng = 0.5 * (
                            (2 * p1[1]) +
                            (-p0[1] + p2[1]) * s +
                            (2*p0[1] - 5*p1[1] + 4*p2[1] - p3[1]) * s2 +
                            (-p0[1] + 3*p1[1] - 3*p2[1] + p3[1]) * s3
                        );
                        result.push([lat, lng]);
                    }
                }
                return result;
            };
            
            // Koordinatları aralıklı örnekle (çok fazla spline noktası olmasın)
            const _subsample = (coords, maxPoints = 200) => {
                if (coords.length <= maxPoints) return coords;
                const step = Math.max(1, Math.floor(coords.length / maxPoints));
                const sampled = [];
                for (let i = 0; i < coords.length; i += step) sampled.push(coords[i]);
                if (sampled[sampled.length-1] !== coords[coords.length-1]) sampled.push(coords[coords.length-1]);
                return sampled;
            };
            
            // 1) Tüm rotayı TEK BİR SÜREKLİ ÇİZGİ olarak yumuşat
            const globalSampled = _subsample(r.route.coords, 300);
            const globalSmoothed = _catmullRomSpline(globalSampled, 8);
            
            // Helper: Verilen koordinata en yakın smoothed noktayı bul
            const getClosestSmoothedIdx = (latlng) => {
                let minD = Infinity;
                let bestI = 0;
                for (let i = 0; i < globalSmoothed.length; i++) {
                    const d = Math.pow(globalSmoothed[i][0] - latlng[0], 2) + Math.pow(globalSmoothed[i][1] - latlng[1], 2);
                    if (d < minD) { minD = d; bestI = i; }
                }
                return bestI;
            };

            // ── YOL ÇİZİMİ: road-renderer.js modülüne devredildi ──
            const _currentRoadClass = r.road_class || 'devlet_yolu_2';
            const _drawRoadStyle = (smoothedSlice, layerGroup, lanes) => {
                GeoRoadRenderer.drawAsphaltRoad(smoothedSlice, layerGroup, lanes, _currentRoadClass);
            };
            
            const calculatedLanes = r.lane_design ? r.lane_design.optimal_lanes : (Array.isArray(r.lanes) ? r.lanes[0] : r.lanes) || 2;
            
            let firstCoord, lastCoord;
            routeLayer = L.featureGroup().addTo(map);

            let activeLanes = [];

            if (r.route.segments_coords && r.route.segments_coords.length > 0) {
                // Segmentleri sürekli çizgi (globalSmoothed) üzerinden dilimleyerek çiz
                r.route.segments_coords.forEach((seg, idx) => {
                    const startIdx = getClosestSmoothedIdx(seg.coords[0]);
                    const endIdx = getClosestSmoothedIdx(seg.coords[seg.coords.length - 1]);
                    // İndeksleri sırala
                    const s = Math.min(startIdx, endIdx);
                    const e = Math.max(startIdx, endIdx);
                    
                    // Kopukluk olmaması için bir sonraki segmentle üst üste binmesi adına e + 2'ye kadar dilimle
                    const smoothedSlice = globalSmoothed.slice(s, Math.min(e + 2, globalSmoothed.length));
                    
                    const segLanes = seg.lanes || calculatedLanes;
                    activeLanes.push(segLanes);
                    _drawRoadStyle(smoothedSlice, routeLayer, segLanes);
                });
                firstCoord = r.route.segments_coords[0].coords[0];
                const lastSegCoords = r.route.segments_coords[r.route.segments_coords.length - 1].coords;
                lastCoord = lastSegCoords[lastSegCoords.length - 1];
            } else {
                activeLanes.push(calculatedLanes);
                _drawRoadStyle(globalSmoothed, routeLayer, calculatedLanes);
                firstCoord = globalSmoothed[0];
                lastCoord = globalSmoothed[globalSmoothed.length - 1];
            }
            
            // Marker'ları pürüzsüzleştirilmiş çizgiye oturtmak için globalSmoothed'u sakla
            window.lastGlobalSmoothed = globalSmoothed;

            // Legend'i güncelle ve göster
            // updateLaneLegend(activeLanes);

            // Tırmanma şeritlerini (Climbing Lanes) haritada görselleştir
            if (r.lane_design && r.lane_design.climbing_lanes && r.lane_design.climbing_lanes.length > 0 && r.elevation_profile) {
                r.lane_design.climbing_lanes.forEach(cl => {
                    // start_km ve end_km arasindaki koordinatlari bul
                    const clCoords = [];
                    r.elevation_profile.forEach(ep => {
                        if (ep.km >= cl.start_km && ep.km <= cl.end_km && ep.lat && ep.lng) {
                            clCoords.push([ep.lat, ep.lng]);
                        }
                    });
                    
                    if (clCoords.length > 1) {
                        // Tırmanma şeridi görseli (Turuncu kalın çizgiler - rotayı kapatmaması için biraz sağa veya şeffaf eklenebilir, şimdilik dashArray korundu)
                        const clPolyline = L.polyline(clCoords, {
                            color: '#fb923c', // Orange
                            weight: 4, // Biraz daha ince yapıldı
                            opacity: 0.8,
                            dashArray: '5, 15', // Daha seyrek kesik çizgi
                            lineJoin: 'round'
                        }).addTo(routeLayer);
                        
                        clPolyline.bindTooltip(`<b>🚚 Tırmanma Şeridi (+1 Şerit)</b><br>Uzunluk: ${cl.length_m}m<br>Eğim: %${cl.grade_pct}`, {sticky: true});
                    }
                });
            }
            
            // Profil verilerini global değişkene kaydet ki butona basılınca açılabilsin
            window.lastElevationData = r.elevation_profile || null;
            window.lastEarthworksData = r.earthworks || null;

            // Arayüzdeki pinleri (marker) yolun tam başladığı ve bittiği yere görsel olarak hizala (Snap)
            if (firstCoord && startMarker) {
                startMarker.setLatLng([firstCoord[0], firstCoord[1]]);
            }
            if (lastCoord && endMarker) {
                endMarker.setLatLng([lastCoord[0], lastCoord[1]]);
            }

            // ── BALON BİLDİRİLERİ (Kavşak, Köprü, Hız, vb.) ──
            if (!document.getElementById('geopath-marker-css')) {
                const style = document.createElement('style');
                style.id = 'geopath-marker-css';
                style.innerHTML = `
                    .custom-map-emoji-marker { background: transparent; border: none; }
                    .custom-tooltip-no-padding { padding: 0 !important; border: none !important; background: transparent !important; box-shadow: none !important; }
                    .custom-tooltip-no-padding::before { display: none !important; }
                `;
                document.head.appendChild(style);
            }

            if (window.markersLayerGroup) map.removeLayer(window.markersLayerGroup);
            window.markersLayerGroup = L.layerGroup().addTo(map);

            
            if (r.critical_points && r.critical_points.length > 0) {
                console.log("MARKERS GELDİ:", r.critical_points);
                r.critical_points.forEach(cp => {
                    if (cp.lat && cp.lng) {
                        
                        // ── INFRASTRUCTURE VISUALIZATION: road-renderer.js tarafından ayrıca çizilecek ──
                        // Köprü/Tünel/Kavşak yapıları artık renderStructuresOnRoad ile toplu çiziliyor
                        if (cp.type === 'bridge' || cp.type === 'tunnel' || cp.type === 'junction') {
                            // Bu yapı tipleri için teardrop pin gösterme, kendi özel markerları var
                            return;
                        }
                        const finalIcon = cp.icon || 'location_on';
                        const bgColors = { "high": "#fee2e2", "warning": "#fef9c3", "info": "#e0f2fe", "default": "#ffffff" };
                        const textColors = { "high": "#991b1b", "warning": "#854d0e", "info": "#075985", "default": "#334155" };
                        const sev = cp.severity || "default";
                        const markerColors = { "high": "#ef4444", "warning": "#f97316", "info": "#3b82f6", "success": "#10b981", "default": "#64748b" };
                        const mColor = markerColors[sev] || markerColors["default"];
                        
                        // CSS Teardrop Pin (Leaflet Awesome-Markers style)
                        const iconHtml = `
<div style="width: 36px; height: 36px; position: relative; filter: drop-shadow(0 3px 4px rgba(0,0,0,0.3));">
    <div style="
        position: absolute;
        left: 5px;
        top: 2px;
        width: 26px;
        height: 26px;
        background-color: ${mColor};
        border-radius: 50% 50% 50% 0;
        border: 2px solid white;
        transform: rotate(-45deg);
    "></div>
    <span class="material-icons-round" style="
        position: absolute;
        left: 10px;
        top: 7px;
        font-size: 16px;
        color: white;
    ">${finalIcon}</span>
</div>
`;
                        const divIcon = L.divIcon({
                            html: iconHtml,
                            className: 'custom-map-material-marker',
                            iconSize: [36, 36],
                            iconAnchor: [18, 34],
                            popupAnchor: [0, -34]
                        });

                        
                        const popupHtml = `
                            <div style="background:${bgColors[sev]}; padding: 12px; border-radius: 6px; border-left: 4px solid ${textColors[sev]}; min-width: 180px;">
                                <div style="font-weight: 700; font-size: 14px; color: ${textColors[sev]}; margin-bottom: 4px; display: flex; align-items: center; gap: 6px;">
                                    <span class="material-icons-round" style="font-size: 18px;">${finalIcon}</span> <span>${cp.title}</span>
                                </div>
                                <div style="font-size: 12px; color: #475569; margin-bottom: 6px; line-height: 1.4;">
                                    ${cp.description}
                                </div>
                                <div style="font-size: 11px; color: #64748b; font-weight: 600;">
                                    Konum: KM ${cp.km}
                                </div>
                            </div>
                        `;

                        // Popup'ı açarken haritanın kaymasını önlemek için autoPan'i kapattık
                        // Marker ekle
                        L.marker([cp.lat, cp.lng], { icon: divIcon })
                            .addTo(window.markersLayerGroup)
                            .bindPopup(popupHtml, {
                                className: 'custom-popup-no-padding',
                                offset: [0, -10],
                                autoPan: false
                            });
                    }
                });
            }
            
            // ── YAPI GÖRSELLERİNİ YOL ÜZERİNDE ÇİZ (Köprü/Tünel/Kavşak) ──
            if (r.critical_points && globalSmoothed && typeof getClosestSmoothedIdx === 'function') {
                GeoRoadRenderer.renderStructuresOnRoad(
                    r.critical_points, globalSmoothed, routeLayer, getClosestSmoothedIdx
                );
            }
            
            map.flyToBounds(routeLayer.getBounds(), { padding: [60, 60], duration: 1.2 });
            if (typeof renderAllPanels === 'function') renderAllPanels(r);

            // Draw restricted polygons
            if (window.restrictedLayerGroup) map.removeLayer(window.restrictedLayerGroup);
            window.restrictedLayerGroup = L.layerGroup().addTo(map);
            if (r.restricted_polygons && r.restricted_polygons.length > 0) {
                r.restricted_polygons.forEach(rp => {
                    const latlngs = rp.coords.map(c => [c.lat, c.lng]);
                    const poly = L.polygon(latlngs, {
                        color: '#ef4444',
                        weight: 2,
                        opacity: 0.8,
                        fillColor: '#ef4444',
                        fillOpacity: 0.3,
                        dashArray: '5, 5'
                    }).addTo(window.restrictedLayerGroup);
                    poly.bindTooltip(`<div style="font-weight:700; color:#ef4444;"><span class="material-icons-round" style="font-size:14px; vertical-align:middle;">lock</span> ${rp.name}</div><div style="font-size:11px; color:#666;">Özel/Kamu Alanı (Girilemez)</div>`, { sticky: true });
                });
            }

            // Show data source badge
            const dsBadge = document.getElementById('data-source-badge');
            const dsBadgeText = document.getElementById('ds-badge-text');
            if (dsBadge) {
                const confBadge = document.getElementById('data-confidence-badge');
                const confValText = document.getElementById('dc-val-text');
                const confFill = document.querySelector('.dc-fill');

                let confidenceScore = 0;

                if (r.real_data_used) {
                    dsBadgeText.textContent = '✓ Gerçek CBS Verileri';
                    dsBadge.classList.remove('hidden');
                    dsBadge.classList.add('ds-real');
                    dsBadge.classList.remove('ds-synthetic');
                    confidenceScore = 98; // Yüksek çözünürlük
                } else {
                    dsBadgeText.textContent = '⚠ Sentetik Veri (Çevrimdışı)';
                    dsBadge.classList.remove('hidden');
                    dsBadge.classList.add('ds-synthetic');
                    dsBadge.classList.remove('ds-real');
                    confidenceScore = 74; // Düşük çözünürlük
                }

                // Güvenilirlik çemberini güncelle
                if (confBadge && confValText && confFill) {
                    confBadge.classList.remove('hidden');
                    const tooltip = document.getElementById('dc-tooltip-text');

                    // Renk ayarı
                    if (confidenceScore > 90) confFill.style.stroke = 'var(--grn)';
                    else if (confidenceScore > 60) confFill.style.stroke = 'var(--amber)';
                    else confFill.style.stroke = 'var(--red)';

                    // Animasyonu başlatmak için kısa bir gecikme
                    setTimeout(() => {
                        confFill.style.strokeDasharray = `${confidenceScore}, 100`;

                        // Sayı sayma efekti
                        let current = 0;
                        const interval = setInterval(() => {
                            if (current >= confidenceScore) {
                                clearInterval(interval);
                                confValText.textContent = `${confidenceScore}%`;
                                if (tooltip) tooltip.textContent = `Veri Çözünürlüğü: ${confidenceScore}%`;
                            } else {
                                current += 2;
                                if (current > confidenceScore) current = confidenceScore;
                                confValText.textContent = `${current}%`;
                            }
                        }, 20);
                    }, 300);
                }
            }

            // Veri kaynakları panelini doldur
            if (r.data_sources) renderSourcesPanel(r.data_sources);

            // Açıklanabilir AI panelini doldur (XAI kartı)
            if (typeof renderXAIPanel === 'function') renderXAIPanel(r);

            // Mühendislik panellerini doldur
            if (typeof renderEngineeringPanels === 'function') renderEngineeringPanels(r);

            // KGM Dijital İkiz panellerini doldur
            if (typeof renderKGMPanels === 'function') renderKGMPanels(r);

            // Eğim profili (boykesit) grafiğini göster
            if (r.elevation_profile && typeof showElevationProfile === 'function') {
                showElevationProfile(r.elevation_profile, r.earthworks);
            }

            // Güzergah Denetim panelini doldur
            if (typeof renderRouteInspector === 'function') renderRouteInspector(r);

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

            // Show the FAB
            const fab = document.getElementById('route-edit-fab');
            if (fab) fab.classList.remove('hidden');
        } else { toast(r.error || 'Hata', 'err'); }
            // ── ZOOM-ADAPTİF GENİŞLİK: road-renderer.js modülüne devredildi ──
            GeoRoadRenderer.attachZoomListener(map, () => routeLayer);
            map.fire('zoomend');

    } catch (e) {
        console.error(e); toast('Bağlantı hatası', 'err');
        const lo = document.getElementById('analysis-loading');
        if (lo) lo.remove();
    }
    anaBtn.disabled = false; anaBtn.innerHTML = '<span class="material-icons-round">insights</span>Analiz Et';
};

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

// ── GHOST LINE (Original route shadow) ──
let ghostLine = null;
// ── EDIT POLYLINE (Draggable copy) ──
let editLine = null;
let editDragging = false;
let editDragIdx = -1;
let editCoords = []; // Working copy of coordinates

function enterEditMode() {
    isEditMode = true;
    if (routeFab) routeFab.classList.add('hidden');
    routeEditBar.classList.remove('hidden');
    wpPanel.classList.add('hidden');
    document.querySelectorAll('.fp').forEach(p => p.classList.remove('open'));
    document.querySelectorAll('.ib-btn[data-fp]').forEach(b => b.classList.remove('active'));

    // Store original coords for undo
    originalRouteCoords = routeLayer.getLatLngs().map(ll => [ll.lat, ll.lng]);

    // ── GHOST LINE: Dashed original route ──
    ghostLine = L.polyline(
        originalRouteCoords.map(c => [c[0], c[1]]),
        { color: '#94a3b8', weight: 3, opacity: 0.5, dashArray: '8 6', interactive: false, className: 'ghost-route' }
    ).addTo(map);

    // ── EDITABLE LINE: Thick, interactive copy ──
    editCoords = originalRouteCoords.map(c => L.latLng(c[0], c[1]));
    routeLayer.setStyle({ opacity: 0 }); // Hide the real route

    editLine = L.polyline(editCoords, {
        color: '#0ea5e9', weight: 6, opacity: 1.0, className: 'edit-route-line'
    }).addTo(map);

    // ── MOUSE INTERACTION on Edit Line ──
    editLine.on('mousedown', onEditLineMouseDown);
    map.on('mousemove', onEditLineMouseMove);
    map.on('mouseup', onEditLineMouseUp);

    map.getContainer().style.cursor = 'grab';
    toast('Yolun herhangi bir noktasını tut-çek-bırak ile düzenleyin', 'inf');
}

function exitEditMode(apply) {
    isEditMode = false;
    routeEditBar.classList.add('hidden');
    if (routeFab) routeFab.classList.remove('hidden');

    // Clean up ghost + edit line
    if (ghostLine) { map.removeLayer(ghostLine); ghostLine = null; }
    if (editLine) {
        editLine.off('mousedown', onEditLineMouseDown);
        map.off('mousemove', onEditLineMouseMove);
        map.off('mouseup', onEditLineMouseUp);
        map.removeLayer(editLine);
        editLine = null;
    }
    map.getContainer().style.cursor = '';

    if (!apply && originalRouteCoords) {
        routeLayer.setLatLngs(originalRouteCoords.map(c => L.latLng(c[0], c[1])));
        routeLayer.setStyle({ opacity: 0.85 });
        toast('Düzenlemeler geri alındı');
    } else if (apply) {
        // Apply the edited polyline to the real route
        const newCoords = editCoords.map(ll => [ll.lat, ll.lng]);
        routeLayer.setLatLngs(newCoords.map(c => L.latLng(c[0], c[1])));
        routeLayer.setStyle({ opacity: 0.85 });
        if (window.GEO.data && window.GEO.data.route) {
            window.GEO.data.route.coords = newCoords;
        }
        toast('Rota düzenlemesi onaylandı!', 'ok');
    } else {
        routeLayer.setStyle({ opacity: 0.85 });
    }
    originalRouteCoords = null;
    editCoords = [];
    editDragging = false;
    editDragIdx = -1;
}

if (reDoneBtn) reDoneBtn.addEventListener('click', () => exitEditMode(true));
if (reCancelBtn) reCancelBtn.addEventListener('click', () => exitEditMode(false));

// ── DRAG LOGIC: Find closest point on polyline & drag it ──
function onEditLineMouseDown(e) {
    L.DomEvent.stopPropagation(e);
    L.DomEvent.preventDefault(e);

    const clickLatLng = e.latlng;
    // Find the closest vertex
    let minDist = Infinity;
    let closestIdx = 0;
    for (let i = 0; i < editCoords.length; i++) {
        const d = clickLatLng.distanceTo(editCoords[i]);
        if (d < minDist) { minDist = d; closestIdx = i; }
    }

    // Also check if we're closer to a segment midpoint → insert a new vertex
    let insertIdx = -1;
    for (let i = 0; i < editCoords.length - 1; i++) {
        const midLat = (editCoords[i].lat + editCoords[i + 1].lat) / 2;
        const midLng = (editCoords[i].lng + editCoords[i + 1].lng) / 2;
        const midDist = clickLatLng.distanceTo(L.latLng(midLat, midLng));
        if (midDist < minDist * 0.8) {
            // We're closer to a segment than to any vertex → insert new vertex
            insertIdx = i + 1;
            minDist = midDist;
        }
    }

    if (insertIdx > 0) {
        editCoords.splice(insertIdx, 0, L.latLng(clickLatLng.lat, clickLatLng.lng));
        editDragIdx = insertIdx;
    } else {
        editDragIdx = closestIdx;
    }

    editDragging = true;
    map.dragging.disable(); // Disable map panning while dragging
    map.getContainer().style.cursor = 'grabbing';
}

function onEditLineMouseMove(e) {
    if (!editDragging || editDragIdx < 0) return;

    const pos = e.latlng;

    // Influence radius: also smoothly adjust neighbouring points
    const influence = 5; // Number of neighbours on each side
    const totalWeight = [];
    for (let delta = -influence; delta <= influence; delta++) {
        const idx = editDragIdx + delta;
        if (idx < 0 || idx >= editCoords.length) continue;
        // Gaussian-ish falloff: center = 1.0, edges → 0
        const t = Math.abs(delta) / (influence + 1);
        const w = Math.pow(1 - t, 2.5); // Smooth cubic falloff
        totalWeight.push({ idx, w });
    }

    // Compute displacement from original drag point
    const origPt = editCoords[editDragIdx];
    const dLat = pos.lat - origPt.lat;
    const dLng = pos.lng - origPt.lng;

    // Apply weighted displacement (center moves full, neighbours partially)
    for (const { idx, w } of totalWeight) {
        editCoords[idx] = L.latLng(
            editCoords[idx].lat + dLat * w,
            editCoords[idx].lng + dLng * w
        );
    }

    editLine.setLatLngs(editCoords);
}

function onEditLineMouseUp(e) {
    if (!editDragging) return;
    editDragging = false;
    editDragIdx = -1;
    map.dragging.enable();
    map.getContainer().style.cursor = 'grab';
}

// ── LEGACY STUBS (prevent errors from old code references) ──
let editHandles = [];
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

const fabToggleGraph = document.getElementById('fab-toggle-graph');
if (fabToggleGraph) {
    fabToggleGraph.addEventListener('click', () => {
        const panel = document.getElementById('elev-profile');
        if (panel) {
            if (panel.classList.contains('hidden')) {
                // If we have data stored from the last run, show it
                if (window.lastElevationData) {
                    if (window.showElevationProfile) window.showElevationProfile(window.lastElevationData, window.lastEarthworksData);
                } else {
                    panel.classList.remove('hidden');
                }
            } else {
                panel.classList.add('hidden');
            }
        }
    });
}

function renderCriticalPoints(points) {
    // Kümeleme (Clustering) iptal edildi. Uyarı baloncukları haritada tam noktasına sabitlenecek.
    if (!window.criticalLayerGroup) {
        window.criticalLayerGroup = L.layerGroup();
        map.addLayer(window.criticalLayerGroup);
    }
    
    criticalClusterGroup = window.criticalLayerGroup;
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
            'success': 'tips_and_updates',
            'settlement': 'home'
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

            // Marker'ı yumuşatılmış yola (spline) oturt (böylece rotadan uzakta havada kalmaz)
            let renderLat = pt.lat;
            let renderLng = pt.lng;
            if (window.lastGlobalSmoothed) {
                let minD = Infinity;
                for (let j = 0; j < window.lastGlobalSmoothed.length; j++) {
                    const d = Math.pow(window.lastGlobalSmoothed[j][0] - pt.lat, 2) + Math.pow(window.lastGlobalSmoothed[j][1] - pt.lng, 2);
                    if (d < minD) { minD = d; renderLat = window.lastGlobalSmoothed[j][0]; renderLng = window.lastGlobalSmoothed[j][1]; }
                }
            }

            const marker = L.marker([renderLat, renderLng], { icon: mIcon });
            marker.bindPopup(`<div style="min-width:180px"><strong>${pt.title}</strong><br><small style="color:#666">${pt.km} km</small><p style="margin:6px 0 0;font-size:12px">${pt.description}</p></div>`, {
                className: 'cp-popup',
                maxWidth: 250
            });
            criticalClusterGroup.addLayer(marker);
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
    if (criticalMarkers[idx] && criticalClusterGroup) {
        criticalClusterGroup.zoomToShowLayer(criticalMarkers[idx], () => {
            criticalMarkers[idx].openPopup();
        });
    }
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
    // Clear edit handles
    clearEditHandles();
    isEditMode = false;
    routeEditBar.classList.add('hidden');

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

window.renderXAIPanel = function (r) {
    if (!xaiCard || !xaiLogContainer) return;

    // Görünür yap
    xaiCard.classList.remove('hidden');
    xaiLogContainer.innerHTML = '';

    // Eğer backend'den hazır cümleler gelmişse
    let insights = r.xai?.insights || [];

    // Eğer backend'den gelmemişse veya boşsa, mevcut verilerden dinamik cümleler üretelim
    if (insights.length === 0) {
        insights.push({ type: 'info', time: '00.00', text: 'Konumsal veritabanı tarandı. Yükseklik ve eğim modelleri haritaya eşlendi.' });

        if (r.route?.max_slope_pct > 8) {
            insights.push({ type: 'warn', time: '00.02', text: 'Belirlenen rotada KGM standartlarını (%8) aşan eğim bölgeleri tespit edildi. NLP Master güzergahı yumuşatmaya çalıştı ancak topografya sınırlayıcı oldu.' });
        } else {
            insights.push({ type: 'success', time: '00.03', text: 'Topografik eğim optimizasyonu başarılı. Maksimum eğim %8 sınırının altında tutuldu.' });
        }

        if (r.cost_data?.grand_total > 500) {
            insights.push({ type: 'warn', time: '00.04', text: `Toplam maliyet yüksek (${r.cost_data.grand_total} M₺). Yapay zeka, viyadük ve tünel maliyetlerinden kaçınmak için daha dolambaçlı bir yüzey rotası öneriyor.` });
        }

        if (r.risk_report?.grade === 'A' || r.risk_report?.grade === 'B') {
            insights.push({ type: 'success', time: '00.05', text: 'Heyelan ve sismik risk haritaları incelendi. Seçilen koridor "Yüksek Güvenli" olarak derecelendirildi.' });
        } else if (r.risk_report) {
            insights.push({ type: 'warn', time: '00.05', text: 'Güzergah üzerinde yüksek riskli bölgeler tespit edildi. Geoteknik zemin etüdü yapılması zorunludur.' });
        }

        insights.push({ type: 'info', time: '00.08', text: 'Tüm ağırlıklı algoritmalar işlendi. Optimal güzergah vizyonu ekrana yansıtıldı.' });
    }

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
                    <div class="xai-log-time">${item.time || '00:00'} sn</div>
                    <div>${item.text}</div>
                </div>
            `;
            xaiLogContainer.appendChild(el);
            // Otomatik aşağı kaydır
            const xaiBody = document.querySelector('.xai-body');
            if (xaiBody) xaiBody.scrollTop = xaiBody.scrollHeight;
        }, delay);
        delay += 600; // Her log 600ms arayla düşsün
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
                toast(`Özel CBS verisi (${res.file}) başarıyla eklendi ve bir sonraki analize dahil edilecek.`, 'ok');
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
                                    pop += `<b style="color:#0ea5e9">${k}:</b> ${feature.properties[k]}<br>`;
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
                toast('Veri yüklenirken bir hata oluştu.', 'err');
            }
        } catch (error) {
            console.error(error);
            toast('Özel veri yüklenemedi.', 'err');
        }
    });
}
