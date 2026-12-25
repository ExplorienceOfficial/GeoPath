/* ═══════════════════════════════════════════════════════════
   GeoPath PRO — Güzergah Denetim Paneli (Route Inspector)
   Detaylı, km bazlı, filtrelenebilir, haritada odaklanabilir
   ═══════════════════════════════════════════════════════════ */

function renderRouteInspector(r) {
    const body = document.getElementById('inspector-body');
    if (!body) return;

    // ── TÜM VERİ KAYNAKLARINI BİRLEŞTİR ──
    const items = [];

    // 1. Kritik noktalar (danger, warning, info, success)
    if (r.critical_points && r.critical_points.length) {
        r.critical_points.forEach(cp => {
            items.push({
                km: cp.km || 0,
                lat: cp.lat,
                lng: cp.lng,
                type: ['danger', 'warning', 'success', 'info'].includes(cp.type) ? cp.type : cp.type === 'settlement' ? 'warning' : 'engineering',
                icon: `<span class="material-icons-round" style="font-size:18px;color:var(--t2)">${cp.icon || 'place'}</span>`,
                title: cp.title || 'Kritik Nokta',
                description: cp.description || '',
                source: 'Kritik Nokta Analizi',
                category: 'critical'
            });
        });
    }

    // 2. Eğim profili uyarıları — aşırı eğimli noktalar
    if (r.elevation_profile && r.elevation_profile.length) {
        r.elevation_profile.forEach(ep => {
            if (Math.abs(ep.grade) > 8) {
                items.push({
                    km: ep.km,
                    lat: ep.lat,
                    lng: ep.lng,
                    type: Math.abs(ep.grade) > 12 ? 'danger' : 'warning',
                    icon: '⛰️',
                    title: `Yüksek Boyuna Eğim: %${ep.grade.toFixed(1)}`,
                    description: `Bu noktada boyuna eğim %${Math.abs(ep.grade).toFixed(1)} seviyesinde. KGM standardı maksimum %${Math.abs(ep.grade) > 12 ? '12 (Kritik ihlal)' : '8 (Uyarı)'}.`,
                    details: {
                        'Yükseklik': `${ep.elev} m`,
                        'Boyuna Eğim': `%${ep.grade.toFixed(2)}`,
                        'İstasyon': `KM ${ep.km.toFixed(3)}`
                    },
                    source: 'Eğim Profili',
                    category: 'slope'
                });
            }
        });
    }

    // 3. Risk raporu kategorileri
    if (r.risk_report && r.risk_report.categories) {
        r.risk_report.categories.forEach(cat => {
            if (cat.score > 40) {
                items.push({
                    km: 0,
                    lat: r.route?.coords?.[0]?.[0] || 0,
                    lng: r.route?.coords?.[0]?.[1] || 0,
                    type: cat.score > 70 ? 'danger' : cat.score > 50 ? 'warning' : 'info',
                    icon: cat.key === 'seismic' ? '🌍' : cat.key === 'slope' ? '⛰️' : cat.key === 'hydrology' ? '💧' : '⚠️',
                    title: `${cat.name}: Skor ${cat.score}/100`,
                    description: cat.desc,
                    details: {
                        'Kategori': cat.name,
                        'Skor': `${cat.score}/100`,
                        'Seviye': cat.level
                    },
                    source: 'Risk Analizi',
                    category: 'risk'
                });
            }
        });
    }

    // 4. Mühendislik karar noktaları
    if (r.engineering_decisions && r.engineering_decisions.length) {
        r.engineering_decisions.forEach(ed => {
            items.push({
                km: ed.km || 0,
                lat: ed.lat,
                lng: ed.lng,
                type: 'engineering',
                icon: ed.icon || '🔧',
                title: ed.title || 'Mühendislik Kararı',
                description: ed.description || '',
                source: 'Mühendislik Karar Zekâsı',
                category: 'engineering'
            });
        });
    }

    // 5. Yapı tespitleri (Köprü, Tünel, Viyadük)
    if (r.structures?.length) {
        r.structures.forEach(s => {
            items.push({
                km: s.km || 0,
                lat: s.lat || 0,
                lng: s.lng || 0,
                type: 'info',
                icon: s.type === 'tunnel' ? '🚇' : s.type === 'bridge' ? '🌉' : '🏗️',
                title: `${s.type_label || s.type}: ${s.length_m || '?'}m`,
                description: s.reason || `${s.type_label || s.type} yapısı tespit edildi.`,
                details: {
                    'Tip': s.type_label || s.type,
                    'Uzunluk': `${s.length_m || '?'} m`,
                    'Maliyet': s.existing ? 'Mevcut yapı' : `${s.cost_million_tl} M₺`
                },
                source: 'Yapı Tespiti',
                category: 'structure'
            });
        });
    }

    // 6. Heyelan risk bölgeleri
    if (r.landslide && r.landslide.zones && r.landslide.zones.length) {
        r.landslide.zones.forEach(z => {
            items.push({
                km: z.km || 0,
                lat: z.lat || 0,
                lng: z.lng || 0,
                type: z.risk_level === 'high' ? 'danger' : 'warning',
                icon: '🏔️',
                title: `Heyelan Riski: ${z.risk_level === 'high' ? 'Yüksek' : 'Orta'}`,
                description: z.description || 'Heyelan potansiyeli tespit edildi.',
                source: 'Heyelan Analizi',
                category: 'landslide'
            });
        });
    }

    // 7. Trafik güvenliği kara noktaları
    if (r.safety && r.safety.hotspots && r.safety.hotspots.length) {
        r.safety.hotspots.forEach(hs => {
            items.push({
                km: hs.km || 0,
                lat: hs.lat || 0,
                lng: hs.lng || 0,
                type: 'danger',
                icon: '🚨',
                title: `Kaza Kara Noktası: ${hs.name || 'Bölge'}`,
                description: hs.description || 'Yüksek kaza potansiyeli.',
                source: 'Trafik Güvenliği',
                category: 'safety'
            });
        });
    }

    // 8. Çığ risk bölgeleri
    if (r.avalanche && r.avalanche.zones && r.avalanche.zones.length) {
        r.avalanche.zones.forEach(z => {
            items.push({
                km: z.km || 0,
                lat: z.lat || 0,
                lng: z.lng || 0,
                type: 'danger',
                icon: '❄️',
                title: 'Çığ Riski',
                description: z.description || 'Çığ potansiyeli tespit edildi.',
                source: 'Çığ Analizi',
                category: 'avalanche'
            });
        });
    }

    // 9. KGM Uygunluk ihlalleri
    if (r.kgm_compliance && r.kgm_compliance.violations && r.kgm_compliance.violations.length) {
        r.kgm_compliance.violations.forEach(v => {
            items.push({
                km: v.km || 0,
                lat: v.lat || 0,
                lng: v.lng || 0,
                type: 'warning',
                icon: '⚖️',
                title: `KGM İhlali: ${v.title}`,
                description: `${v.detail} ${v.recommendation || ''}`,
                details: {
                    'Ölçülen': v.measured || '-',
                    'Standart': v.standard || '-'
                },
                source: 'KGM Standart Kontrolü',
                category: 'compliance'
            });
        });
    }

    // 10. Yatay/Düşey aliyman fizibilite ihlalleri
    if (r.horizontal_alignment?.feasibility?.violations) {
        r.horizontal_alignment.feasibility.violations.forEach(v => {
            items.push({
                km: (v.station_m || 0) / 1000, lat: v.lat || 0, lng: v.lng || 0,
                type: 'warning', icon: '↩️',
                title: `Yatay geometri: ${v.title}`,
                description: v.detail || '',
                source: 'Geometrik Doğrulama',
                category: 'alignment'
            });
        });
    }
    if (r.vertical_alignment?.feasibility?.violations) {
        r.vertical_alignment.feasibility.violations.forEach(v => {
            items.push({
                km: (v.station_m || 0) / 1000, lat: v.lat || 0, lng: v.lng || 0,
                type: 'warning', icon: '📐',
                title: `Düşey geometri: ${v.title}`,
                description: v.detail || '',
                source: 'Geometrik Doğrulama',
                category: 'alignment'
            });
        });
    }

    // ── KM'ye göre sırala ──
    items.sort((a, b) => a.km - b.km);

    // ── ÖZET İSTATİSTİKLER ──
    const countDanger = items.filter(i => i.type === 'danger').length;
    const countWarning = items.filter(i => i.type === 'warning').length;
    const countInfo = items.filter(i => i.type === 'info' || i.type === 'success').length;
    const countEng = items.filter(i => i.type === 'engineering').length;

    if (items.length === 0) {
        body.innerHTML = '<div class="fp-empty"><span class="material-icons-round">check_circle</span><p>Rota üzerinde herhangi bir uyarı tespit edilmedi</p></div>';
        return;
    }

    // ── HTML OLUŞTUR ──
    let h = '';

    // Özet kartlar
    h += `<div class="ri-summary">
        <div class="ri-stat"><div class="ri-stat-val" style="color:var(--red)">${countDanger}</div><div class="ri-stat-lbl">Tehlike</div></div>
        <div class="ri-stat"><div class="ri-stat-val" style="color:var(--amber)">${countWarning}</div><div class="ri-stat-lbl">Uyarı</div></div>
        <div class="ri-stat"><div class="ri-stat-val" style="color:var(--pri)">${countInfo}</div><div class="ri-stat-lbl">Bilgi</div></div>
        <div class="ri-stat"><div class="ri-stat-val" style="color:#8b5cf6">${countEng}</div><div class="ri-stat-lbl">Mühendislik</div></div>
    </div>`;

    // Toolbar (arama + filtreler)
    h += `<div class="ri-toolbar">
        <input type="text" class="ri-search" id="ri-search" placeholder="Ara... (örn: eğim, tünel, köprü)">
        <button class="ri-filter-btn active" data-filter="all">Tümü (${items.length})</button>
        <button class="ri-filter-btn" data-filter="danger" style="--fc:var(--red)">🔴 Tehlike</button>
        <button class="ri-filter-btn" data-filter="warning" style="--fc:var(--amber)">🟡 Uyarı</button>
        <button class="ri-filter-btn" data-filter="info" style="--fc:var(--pri)">🔵 Bilgi</button>
        <button class="ri-filter-btn" data-filter="engineering" style="--fc:#8b5cf6">🟣 Müh.</button>
    </div>`;

    // Kartlar
    h += '<div id="ri-cards-container">';
    items.forEach((item, idx) => {
        const sevClass = item.type === 'danger' ? 'sev-danger' :
                         item.type === 'warning' ? 'sev-warning' :
                         item.type === 'engineering' ? 'sev-eng' :
                         item.type === 'success' ? 'sev-success' : 'sev-info';

        h += `<div class="ri-card" data-idx="${idx}" data-type="${item.type}" data-text="${esc((item.title + ' ' + item.description + ' ' + item.source).toLowerCase())}">
            <div class="ri-card-head">
                <div class="ri-severity ${sevClass}"></div>
                <span class="ri-card-icon">${item.icon}</span>
                <div class="ri-card-info">
                    <div class="ri-card-title">${esc(item.title)}</div>
                    <div class="ri-card-meta">
                        <span class="ri-card-km">KM ${item.km.toFixed(1)}</span>
                        <span>${item.source}</span>
                    </div>
                </div>
                <div class="ri-card-actions">`;

        // Haritada odaklanma butonu
        if (item.lat && item.lng) {
            h += `<button class="ri-focus-btn" title="Haritada göster" onclick="event.stopPropagation(); riMapFocus(${item.lat}, ${item.lng})">
                <span class="material-icons-round">my_location</span>
            </button>`;
        }

        h += `</div>
            </div>
            <div class="ri-card-detail">
                <p>${esc(item.description)}</p>`;

        // Detay satırları
        if (item.details) {
            h += '<div style="margin-top:8px">';
            for (const [key, val] of Object.entries(item.details)) {
                h += `<div class="ri-detail-row">
                    <span class="ri-detail-key">${key}</span>
                    <span class="ri-detail-val">${val}</span>
                </div>`;
            }
            h += '</div>';
        }

        // Koordinat bilgisi
        if (item.lat && item.lng) {
            h += `<div style="margin-top:6px;font-size:9px;color:var(--t3)">
                📍 ${item.lat.toFixed(6)}, ${item.lng.toFixed(6)}
            </div>`;
        }

        h += `</div>
        </div>`;
    });
    h += '</div>';

    body.innerHTML = h;

    // ── ETKİLEŞİMLER ──

    // Kart genişletme (tıklama)
    body.querySelectorAll('.ri-card').forEach(card => {
        card.addEventListener('click', (e) => {
            // Focus butonuna basıldıysa genişletme
            if (e.target.closest('.ri-focus-btn')) return;
            card.classList.toggle('expanded');
        });
    });

    // Arama
    const searchInput = document.getElementById('ri-search');
    if (searchInput) {
        searchInput.addEventListener('input', () => {
            riFilterCards();
        });
    }

    // Filtre butonları
    body.querySelectorAll('.ri-filter-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            body.querySelectorAll('.ri-filter-btn').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            riFilterCards();
        });
    });
}

function riFilterCards() {
    const body = document.getElementById('inspector-body');
    if (!body) return;

    const searchVal = (document.getElementById('ri-search')?.value || '').toLowerCase().trim();
    const activeFilter = body.querySelector('.ri-filter-btn.active')?.dataset.filter || 'all';
    const cards = body.querySelectorAll('.ri-card');
    let visibleCount = 0;

    cards.forEach(card => {
        const type = card.dataset.type;
        const text = card.dataset.text;

        const matchFilter = activeFilter === 'all' || type === activeFilter;
        const matchSearch = !searchVal || text.includes(searchVal);

        if (matchFilter && matchSearch) {
            card.style.display = '';
            visibleCount++;
        } else {
            card.style.display = 'none';
        }
    });

    // Boş durum
    let emptyMsg = body.querySelector('.ri-empty-filter');
    if (visibleCount === 0) {
        if (!emptyMsg) {
            emptyMsg = document.createElement('div');
            emptyMsg.className = 'ri-empty-filter';
            emptyMsg.textContent = 'Filtreye uygun sonuç bulunamadı.';
            document.getElementById('ri-cards-container')?.appendChild(emptyMsg);
        }
    } else if (emptyMsg) {
        emptyMsg.remove();
    }
}

// Haritada odaklanma
function riMapFocus(lat, lng) {
    if (window.map) {
        window.map.flyTo([lat, lng], 15, { duration: 1 });
        // Geçici marker oluştur
        const marker = L.circleMarker([lat, lng], {
            radius: 12,
            color: '#f59e0b',
            weight: 3,
            fillColor: '#fbbf24',
            fillOpacity: 0.4,
            className: 'ri-pulse-marker'
        }).addTo(window.map);

        // 5 saniye sonra kaldır
        setTimeout(() => { window.map.removeLayer(marker); }, 5000);
    }
}
