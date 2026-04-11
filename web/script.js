/* ═══════════════════════════════════════════════════════════════
   GEOPATH PRO — APPLICATION CONTROLLER (script.js)
   Splash, Harita, Geocoding, Rota, Tema, Katmanlar, Toast
   ═══════════════════════════════════════════════════════════════ */

// ───────────────────────────────────────────
// 1. SPLASH SCREEN
// ───────────────────────────────────────────
window.addEventListener('load', () => {
    setTimeout(() => {
        const splash = document.getElementById('splash');
        splash.style.opacity = '0';
        setTimeout(() => { splash.style.visibility = 'hidden'; }, 800);
    }, 2200);
});

// ───────────────────────────────────────────
// 2. HARİTA BAŞLATMA
// ───────────────────────────────────────────
const map = L.map('map', {
    zoomControl: false,
    attributionControl: false
}).setView([39.0, 35.5], 6); // Türkiye Merkezi

// Harita Katmanları Sözlüğü
const tileLayers = {
    voyager: L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png', { maxZoom: 19 }),
    satellite: L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', { maxZoom: 18 }),
    topo: L.tileLayer('https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png', { maxZoom: 17 }),
    dark: L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png', { maxZoom: 19 })
};

let currentTileKey = 'voyager';
tileLayers.voyager.addTo(map);

// Özel marker ikonları
function makeIcon(color, size = 20) {
    return L.divIcon({
        className: '',
        html: `<div style="
            width:${size}px; height:${size}px; border-radius:50%;
            background:${color}; border:3px solid #fff;
            box-shadow: 0 2px 12px ${color}80, 0 0 0 4px ${color}30;
        "></div>`,
        iconSize: [size + 6, size + 6],
        iconAnchor: [(size + 6) / 2, (size + 6) / 2]
    });
}

const startIcon = makeIcon('#10b981');
const endIcon = makeIcon('#ef4444');

// ───────────────────────────────────────────
// 3. GLOBAL DEĞİŞKENLER
// ───────────────────────────────────────────
let startMarker = null, endMarker = null;
let startCoords = null, endCoords = null;
let routeLayer = null;
let pickMode = null; // 'start' | 'end' | null
let searchTimeout = null;
let activeProfile = 'driving';

// DOM
const startInput = document.getElementById('start-input');
const endInput = document.getElementById('end-input');
const pickStartBtn = document.getElementById('pick-start');
const pickEndBtn = document.getElementById('pick-end');
const swapBtn = document.getElementById('swap-btn');
const routeBtn = document.getElementById('route-btn');
const clearBtn = document.getElementById('clear-btn');
const resultCard = document.getElementById('result-card');
const startSuggestions = document.getElementById('start-suggestions');
const endSuggestions = document.getElementById('end-suggestions');

// ───────────────────────────────────────────
// 4. TOAST BİLDİRİM SİSTEMİ
// ───────────────────────────────────────────
function showToast(message, type = 'info') {
    const container = document.getElementById('toast-container');
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.textContent = message;
    container.appendChild(toast);
    setTimeout(() => { toast.remove(); }, 3200);
}

// ───────────────────────────────────────────
// 5. TEMA DEĞİŞTİRİCİ
// ───────────────────────────────────────────
document.getElementById('theme-toggle').addEventListener('click', () => {
    const body = document.body;
    body.classList.toggle('dark-theme');
    body.classList.toggle('light-theme');
    const isLight = body.classList.contains('light-theme');
    document.getElementById('theme-icon').textContent = isLight ? 'dark_mode' : 'light_mode';
    showToast(isLight ? 'Açık tema aktif' : 'Koyu tema aktif', 'info');
});

// ───────────────────────────────────────────
// 6. PROFİL (ULAŞIM MODU) SEÇİCİ
// ───────────────────────────────────────────
document.querySelectorAll('.prof-tab').forEach(tab => {
    tab.addEventListener('click', () => {
        document.querySelectorAll('.prof-tab').forEach(t => t.classList.remove('active'));
        tab.classList.add('active');
        activeProfile = tab.dataset.profile;
    });
});

// ───────────────────────────────────────────
// 7. HARİTA KATMAN DEĞİŞTİRİCİ
// ───────────────────────────────────────────
const layerMenu = document.getElementById('layer-menu');
document.getElementById('layer-btn').addEventListener('click', () => {
    layerMenu.classList.toggle('hidden');
});

document.querySelectorAll('.layer-opt').forEach(opt => {
    opt.addEventListener('click', () => {
        const key = opt.dataset.layer;
        if (key === currentTileKey) return;
        map.removeLayer(tileLayers[currentTileKey]);
        tileLayers[key].addTo(map);
        currentTileKey = key;
        document.querySelectorAll('.layer-opt').forEach(o => o.classList.remove('active'));
        opt.classList.add('active');
        layerMenu.classList.add('hidden');
    });
});

// Harita dışı tıklamada menüyü kapat
map.on('click', () => { layerMenu.classList.add('hidden'); });

// ───────────────────────────────────────────
// 8. ADRES ARAMA (Autocomplete + Debounce)
// ───────────────────────────────────────────
function setupAutocomplete(inputEl, sugEl, which) {
    inputEl.addEventListener('input', () => {
        clearTimeout(searchTimeout);
        const q = inputEl.value.trim();
        if (q.length < 2) { sugEl.classList.remove('visible'); return; }
        
        searchTimeout = setTimeout(async () => {
            try {
                const results = await eel.search_address(q)();
                renderSuggestions(results, sugEl, inputEl, which);
            } catch(e) { console.error(e); }
        }, 350);
    });

    // Input dışına tıklandığında önerileri kapat
    document.addEventListener('click', (e) => {
        if (!inputEl.contains(e.target) && !sugEl.contains(e.target)) {
            sugEl.classList.remove('visible');
        }
    });
}

function renderSuggestions(results, sugEl, inputEl, which) {
    sugEl.innerHTML = '';
    if (!results || results.length === 0) { sugEl.classList.remove('visible'); return; }
    
    results.forEach(r => {
        const item = document.createElement('div');
        item.className = 'sug-item';
        item.innerHTML = `<span class="material-icons-round">location_on</span>${truncate(r.display, 70)}`;
        item.addEventListener('click', () => {
            inputEl.value = truncate(r.display, 60);
            sugEl.classList.remove('visible');
            const coords = { lat: r.lat, lng: r.lng };
            
            if (which === 'start') {
                setStartPoint(coords, r.display);
            } else {
                setEndPoint(coords, r.display);
            }
        });
        sugEl.appendChild(item);
    });
    sugEl.classList.add('visible');
}

function truncate(str, len) {
    return str.length > len ? str.substring(0, len) + '…' : str;
}

setupAutocomplete(startInput, startSuggestions, 'start');
setupAutocomplete(endInput, endSuggestions, 'end');

// ───────────────────────────────────────────
// 9. NOKTA AYARLAMA (Marker + Koordinat)
// ───────────────────────────────────────────
function setStartPoint(coords, label) {
    startCoords = coords;
    if (startMarker) map.removeLayer(startMarker);
    startMarker = L.marker([coords.lat, coords.lng], { icon: startIcon }).addTo(map);
    if (label) startInput.value = truncate(label, 60);
    checkReady();
}

function setEndPoint(coords, label) {
    endCoords = coords;
    if (endMarker) map.removeLayer(endMarker);
    endMarker = L.marker([coords.lat, coords.lng], { icon: endIcon }).addTo(map);
    if (label) endInput.value = truncate(label, 60);
    checkReady();
}

function checkReady() {
    routeBtn.disabled = !(startCoords && endCoords);
}

// ───────────────────────────────────────────
// 10. HARİTADAN NOKTA SEÇME (Pick Mode)
// ───────────────────────────────────────────
pickStartBtn.addEventListener('click', () => togglePickMode('start'));
pickEndBtn.addEventListener('click', () => togglePickMode('end'));

function togglePickMode(which) {
    if (pickMode === which) {
        pickMode = null;
        pickStartBtn.classList.remove('active');
        pickEndBtn.classList.remove('active');
        map.getContainer().style.cursor = '';
        return;
    }
    pickMode = which;
    pickStartBtn.classList.toggle('active', which === 'start');
    pickEndBtn.classList.toggle('active', which === 'end');
    map.getContainer().style.cursor = 'crosshair';
    showToast(which === 'start' ? 'Haritada başlangıç noktasına tıklayın' : 'Haritada varış noktasına tıklayın', 'info');
}

map.on('click', (e) => {
    if (!pickMode) return;
    const coords = { lat: e.latlng.lat, lng: e.latlng.lng };
    const label = `${coords.lat.toFixed(5)}, ${coords.lng.toFixed(5)}`;
    
    if (pickMode === 'start') {
        setStartPoint(coords, label);
    } else {
        setEndPoint(coords, label);
    }
    pickMode = null;
    pickStartBtn.classList.remove('active');
    pickEndBtn.classList.remove('active');
    map.getContainer().style.cursor = '';
});

// ───────────────────────────────────────────
// 11. YER DEĞİŞTİR (Swap)
// ───────────────────────────────────────────
swapBtn.addEventListener('click', () => {
    const tmpCoords = startCoords;
    const tmpText = startInput.value;
    const tmpMarker = startMarker;

    startCoords = endCoords;
    startInput.value = endInput.value;
    startMarker = endMarker;

    endCoords = tmpCoords;
    endInput.value = tmpText;
    endMarker = tmpMarker;

    // Marker ikonlarını güncelle
    if (startMarker) { map.removeLayer(startMarker); startMarker = L.marker([startCoords.lat, startCoords.lng], { icon: startIcon }).addTo(map); }
    if (endMarker) { map.removeLayer(endMarker); endMarker = L.marker([endCoords.lat, endCoords.lng], { icon: endIcon }).addTo(map); }
    
    checkReady();
    showToast('Başlangıç ve Varış yer değiştirdi', 'info');
});

// ───────────────────────────────────────────
// 12. KONUM TESPİTİ (GPS)
// ───────────────────────────────────────────
document.getElementById('locate-btn').addEventListener('click', () => {
    if (!navigator.geolocation) {
        showToast('Tarayıcınız konum servislerini desteklemiyor', 'error');
        return;
    }
    navigator.geolocation.getCurrentPosition(
        (pos) => {
            const latlng = [pos.coords.latitude, pos.coords.longitude];
            map.flyTo(latlng, 14, { duration: 1.5 });
            showToast('Konumunuz tespit edildi', 'success');
        },
        () => { showToast('Konum erişimi reddedildi', 'error'); }
    );
});

// ───────────────────────────────────────────
// 13. ROTA HESAPLAMA (Python Bağlantısı)
// ───────────────────────────────────────────
routeBtn.addEventListener('click', async () => {
    if (!startCoords || !endCoords) return;

    // UI: Loading
    routeBtn.disabled = true;
    routeBtn.innerHTML = '<span class="material-icons-round spin">sync</span><span class="btn-text">Hesaplanıyor...</span>';
    resultCard.classList.add('hidden');
    clearBtn.classList.add('hidden');
    if (routeLayer) { map.removeLayer(routeLayer); routeLayer = null; }

    try {
        const result = await eel.calculate_route(startCoords, endCoords, activeProfile)();

        if (result.status === 'success') {
            // Rotayı çiz
            routeLayer = L.polyline(result.route, {
                color: '#3b82f6',
                weight: 5,
                opacity: 0.85,
                className: 'animated-route',
                lineJoin: 'round',
                lineCap: 'round'
            }).addTo(map);

            // Haritayı rotaya odakla
            map.flyToBounds(routeLayer.getBounds(), { padding: [80, 80], duration: 1.5 });

            // İstatistikleri göster
            displayResults(result);
            showToast('Rota başarıyla oluşturuldu!', 'success');

        } else {
            showToast(result.error || 'Rota hesaplanamadı', 'error');
        }
    } catch (err) {
        console.error(err);
        showToast('Bağlantı hatası. Lütfen tekrar deneyin.', 'error');
    }

    // Butonu sıfırla
    routeBtn.disabled = false;
    routeBtn.innerHTML = '<span class="material-icons-round btn-icon">alt_route</span><span class="btn-text">Rotayı Hesapla</span>';
});

// ───────────────────────────────────────────
// 14. SONUÇLARI GÖSTERME
// ───────────────────────────────────────────
function displayResults(data) {
    // Mesafe
    document.getElementById('stat-dist').textContent = formatDistance(data.distance);
    // Süre
    document.getElementById('stat-time').textContent = formatDuration(data.duration);
    // Adım sayısı
    document.getElementById('stat-steps').textContent = data.steps.length;

    // Yol tarifi
    const list = document.getElementById('directions-list');
    list.innerHTML = '';

    data.steps.forEach(step => {
        const item = document.createElement('div');
        item.className = 'dir-item';
        item.innerHTML = `
            <div class="dir-icon"><span class="material-icons-round">${step.icon}</span></div>
            <div>
                <div>${cleanBold(step.instruction)}</div>
                <div class="dir-meta">${formatDistance(step.distance)} · ${formatDuration(step.duration)}</div>
            </div>
        `;
        list.appendChild(item);
    });

    resultCard.classList.remove('hidden');
    clearBtn.classList.remove('hidden');
}

function cleanBold(text) {
    // **text** → <strong>text</strong>
    return text.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
}

function formatDistance(meters) {
    if (meters >= 1000) return (meters / 1000).toFixed(1) + ' km';
    return Math.round(meters) + ' m';
}

function formatDuration(seconds) {
    if (seconds < 60) return Math.round(seconds) + ' sn';
    const mins = Math.round(seconds / 60);
    if (mins < 60) return mins + ' dk';
    const hrs = Math.floor(mins / 60);
    const remMins = mins % 60;
    return hrs + ' sa ' + remMins + ' dk';
}

// ───────────────────────────────────────────
// 15. TEMİZLEME
// ───────────────────────────────────────────
clearBtn.addEventListener('click', () => {
    if (startMarker) { map.removeLayer(startMarker); startMarker = null; }
    if (endMarker) { map.removeLayer(endMarker); endMarker = null; }
    if (routeLayer) { map.removeLayer(routeLayer); routeLayer = null; }
    startCoords = null; endCoords = null;
    startInput.value = ''; endInput.value = '';
    resultCard.classList.add('hidden');
    clearBtn.classList.add('hidden');
    routeBtn.disabled = true;
    showToast('Rota temizlendi', 'info');
});
