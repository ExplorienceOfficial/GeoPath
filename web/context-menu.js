/* GeoPath PRO — Harita Sağ Tık (Context Menu) ve Ekstra Özellikler */

// Sağ tık menüsü için HTML şablonu oluştur
const contextMenuHTML = `
    <div id="map-context-menu" class="hidden">
        <div class="cm-header">Koordinat Noktası</div>
        <div class="cm-coords" id="cm-coords-text">--</div>
        <div class="cm-divider"></div>
        
        <div class="cm-item" id="cm-start">
            <span class="material-icons-round" style="color:var(--grn)">play_circle</span>
            Buradan Başla
        </div>
        <div class="cm-item" id="cm-end">
            <span class="material-icons-round" style="color:var(--red)">stop_circle</span>
            Burada Bitir
        </div>
        <div class="cm-item" id="cm-waypoint">
            <span class="material-icons-round" style="color:var(--amber)">add_location_alt</span>
            Durak Olarak Ekle
        </div>
        
        <div class="cm-divider"></div>

        <div class="cm-item" id="cm-measure">
            <span class="material-icons-round" style="color:var(--pri)">straighten</span>
            <span id="cm-measure-text">Mesafe Ölçümünü Başlat</span>
        </div>
        <div class="cm-item" id="cm-clear">
            <span class="material-icons-round" style="color:var(--t3)">delete_sweep</span>
            Haritayı Temizle
        </div>
    </div>
`;
document.body.insertAdjacentHTML('beforeend', contextMenuHTML);

const rMenu = document.getElementById('map-context-menu');
const cmCoordsText = document.getElementById('cm-coords-text');

let rightClickLatLng = null;

// Mesafe ölçümü için state değişkenleri
let isMeasuring = false;
let measurePoints = [];
let measurePolyline = null;
let measureMarkers = [];
let measureTooltip = null;

// Haritada sağ tık yapıldığında menüyü aç
map.on('contextmenu', (e) => {
    rightClickLatLng = e.latlng;
    
    // Klasik menü pozisyonu hesaplama (Pencere dışına taşmasını engelle)
    rMenu.classList.remove('hidden');
    
    let x = e.originalEvent.pageX;
    let y = e.originalEvent.pageY;
    
    const menuWidth = rMenu.offsetWidth;
    const menuHeight = rMenu.offsetHeight;
    
    if (x + menuWidth > window.innerWidth) x = window.innerWidth - menuWidth - 10;
    if (y + menuHeight > window.innerHeight) y = window.innerHeight - menuHeight - 10;
    
    rMenu.style.left = x + 'px';
    rMenu.style.top = y + 'px';
    
    // Koordinat metnini güncelle
    cmCoordsText.textContent = `${e.latlng.lat.toFixed(5)}, ${e.latlng.lng.toFixed(5)}`;
});

// Menü dışına veya haritaya tıklandığında menüyü kapat
map.on('click', closeContextMenu);
map.on('dragstart', closeContextMenu);
map.on('zoomstart', closeContextMenu);
document.addEventListener('click', (e) => {
    if (!rMenu.contains(e.target)) {
        closeContextMenu();
    }
});

function closeContextMenu() {
    rMenu.classList.add('hidden');
}

// ══════ MENU İŞLEMLERİ ══════

// 1. Buradan Başla
document.getElementById('cm-start').addEventListener('click', () => {
    if (rightClickLatLng) {
        setStart({ lat: rightClickLatLng.lat, lng: rightClickLatLng.lng });
        document.getElementById('inp-start').value = `${rightClickLatLng.lat.toFixed(5)}, ${rightClickLatLng.lng.toFixed(5)}`;
        toast('✓ Başlangıç noktası ayarlandı', 'ok');
    }
    closeContextMenu();
});

// 2. Burada Bitir
document.getElementById('cm-end').addEventListener('click', () => {
    if (rightClickLatLng) {
        setEnd({ lat: rightClickLatLng.lat, lng: rightClickLatLng.lng });
        document.getElementById('inp-end').value = `${rightClickLatLng.lat.toFixed(5)}, ${rightClickLatLng.lng.toFixed(5)}`;
        toast('✓ Bitiş noktası ayarlandı', 'ok');
    }
    closeContextMenu();
});

// 3. Durak Ekle
document.getElementById('cm-waypoint').addEventListener('click', () => {
    if (rightClickLatLng) {
        addWaypoint(
            { lat: rightClickLatLng.lat, lng: rightClickLatLng.lng }, 
            `${rightClickLatLng.lat.toFixed(5)}, ${rightClickLatLng.lng.toFixed(5)}`
        );
    }
    closeContextMenu();
});

// 4. Haritayı Temizle
document.getElementById('cm-clear').addEventListener('click', () => {
    document.getElementById('clear-btn').click(); // Ana clear butonu fonksiyonunu tetikler
    stopMeasuring(); // Varsa ölçümü de temizle
    closeContextMenu();
});

// 5. Uzaklık Ölç (Mesafe cetveli)
const measureBtnText = document.getElementById('cm-measure-text');
document.getElementById('cm-measure').addEventListener('click', () => {
    closeContextMenu();
    if (isMeasuring) {
        stopMeasuring();
    } else {
        startMeasuring();
    }
});

function startMeasuring() {
    isMeasuring = true;
    measureBtnText.textContent = 'Mesafe Ölçümünü Bitir / Temizle';
    document.getElementById('cm-measure').querySelector('.material-icons-round').style.color = 'var(--red)';
    map.getContainer().style.cursor = 'crosshair';
    toast('Mesafe ölçümü başladı. Haritada noktalara tıklayın.', 'inf');
    
    // Ölçüm için özel tıklama event'i
    map.on('click', handleMeasureClick);
    map.on('mousemove', handleMeasureMove);
}

function stopMeasuring() {
    isMeasuring = false;
    measureBtnText.textContent = 'Mesafe Ölçümünü Başlat';
    document.getElementById('cm-measure').querySelector('.material-icons-round').style.color = 'var(--pri)';
    map.getContainer().style.cursor = '';
    
    map.off('click', handleMeasureClick);
    map.off('mousemove', handleMeasureMove);
    
    if (measurePolyline) { map.removeLayer(measurePolyline); measurePolyline = null; }
    measureMarkers.forEach(m => map.removeLayer(m));
    measureMarkers = [];
    measurePoints = [];
    if (measureTooltip) { map.removeLayer(measureTooltip); measureTooltip = null; }
}

function handleMeasureClick(e) {
    // Normal modda çalışırken startMeasuring yapıldıysa
    if (!isMeasuring) return;
    
    // Normal harita 'click' dinleyicisinin start/end noktası atamasını engellemek için
    // olay zincirini durduruyoruz (app.js'deki normal davranışın önüne geçer)
    L.DomEvent.stopPropagation(e.originalEvent);

    measurePoints.push(e.latlng);
    
    // Küçük nokta ekle
    const mIcon = L.divIcon({
        className: '',
        html: '<div style="width:10px;height:10px;border-radius:50%;background:var(--pri);border:2px solid #fff;box-shadow:0 0 5px rgba(0,0,0,0.5);"></div>',
        iconSize: [10, 10],
        iconAnchor: [5, 5]
    });
    const marker = L.marker(e.latlng, { icon: mIcon, interactive: false }).addTo(map);
    measureMarkers.push(marker);
    
    updateMeasureLine();
}

function handleMeasureMove(e) {
    if (!isMeasuring || measurePoints.length === 0) return;
    
    const currentPoints = [...measurePoints, e.latlng];
    
    // Çizgiyi anlık olarak güncelle
    if (measurePolyline) map.removeLayer(measurePolyline);
    measurePolyline = L.polyline(currentPoints, {
        color: 'var(--pri)',
        weight: 3,
        dashArray: '5, 5',
        opacity: 0.8
    }).addTo(map);
    
    // Toplam mesafeyi hesapla (WGS84 yeryüzü eğimine göre gerçek Haversine mesafesi)
    let totalDist = 0;
    for (let i = 0; i < currentPoints.length - 1; i++) {
        totalDist += currentPoints[i].distanceTo(currentPoints[i+1]);
    }
    
    // Metni formatla
    const distText = totalDist > 1000 ? (totalDist/1000).toFixed(2) + ' km' : Math.round(totalDist) + ' m';
    
    // İmlecin yanına tooltip koy
    if (measureTooltip) {
        measureTooltip.setLatLng(e.latlng);
        measureTooltip.setContent(`<div style="font-weight:bold;font-size:12px;color:var(--t1)">${distText}</div>`);
    } else {
        measureTooltip = L.tooltip({ permanent: true, direction: 'right', className: 'measure-tt', offset: [15, 0] })
            .setLatLng(e.latlng)
            .setContent(`<div style="font-weight:bold;font-size:12px;color:var(--t1)">${distText}</div>`)
            .addTo(map);
    }
}

function updateMeasureLine() {
    if (measurePolyline) map.removeLayer(measurePolyline);
    if (measurePoints.length > 1) {
        measurePolyline = L.polyline(measurePoints, {
            color: 'var(--pri)',
            weight: 3,
            dashArray: '5, 5'
        }).addTo(map);
    }
}
