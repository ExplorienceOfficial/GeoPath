/* ═══════════════════════════════════════════════════════════════════
   GeoPath PRO — Rota Karşılaştırma (A/B Compare)
   İki farklı profille analiz yapıp sonuçları yan yana gösterir
   ═══════════════════════════════════════════════════════════════════ */

let compareResult = null;
let compareLayer = null;

async function startCompare() {
    if (!window._lastAnalysisResult) {
        toast('Önce bir analiz yapmalısınız', 'err');
        return;
    }

    const current = window._lastAnalysisResult;
    const currentProfile = current.profile || 'balanced';

    // Mevcut profil dışında alternatif seç
    const profiles = ['balanced', 'economic', 'safest', 'shortest'];
    const altProfiles = profiles.filter(p => p !== currentProfile);

    const panel = document.getElementById('fp-compare');
    const body = document.getElementById('compare-body');
    if (!panel || !body) return;

    body.innerHTML = `
        <div class="compare-select">
            <p style="font-size:12px;color:var(--t2);margin-bottom:10px">
                Mevcut profil: <strong>${_profileLabel(currentProfile)}</strong>. Karşılaştırmak için profil seçin:
            </p>
            ${altProfiles.map(p => `
                <button class="compare-prof-btn" data-profile="${p}" onclick="runCompare('${p}')">
                    <span class="material-icons-round">${_profileIcon(p)}</span>
                    ${_profileLabel(p)}
                </button>
            `).join('')}
        </div>
    `;
    panel.classList.add('open');
}

async function runCompare(altProfile) {
    const body = document.getElementById('compare-body');
    body.innerHTML = '<div class="fp-empty"><span class="material-icons-round spin">sync</span><p>Alternatif rota hesaplanıyor...</p></div>';

    const current = window._lastAnalysisResult;
    try {
        const start = window._lastStart;
        const end = window._lastEnd;
        const waypoints = window._lastWaypoints || [];
        const season = document.getElementById('season-select')?.value || 'auto';

        // Aynı yol sınıfı ve detay parametreleriyle, yalnızca öncelik değiştirilir
        const [, , , detailed] = window._lastRequest || [];
        const altResult = await eel.run_analysis(start, end, waypoints, season, altProfile,
            current.road_class, null, null, null, detailed || null)();

        if (altResult.status !== 'success') {
            body.innerHTML = '<div class="fp-empty"><span class="material-icons-round">error</span><p></p></div>';
            body.querySelector('p').textContent = altResult.error || 'Alternatif rota hesaplanamadı';
            return;
        }

        compareResult = altResult;

        // Alternatif rotayı haritada göster
        if (compareLayer) { map.removeLayer(compareLayer); }
        compareLayer = L.polyline(altResult.route.coords, {
            color: '#f97316', weight: 4, opacity: 0.7, dashArray: '8,6'
        }).addTo(map);

        // Karşılaştırma tablosu
        const cur = window._lastAnalysisResult;
        body.innerHTML = `
            <div class="compare-header">
                <div class="compare-col compare-cur">
                    <span class="material-icons-round">check_circle</span>
                    <strong>${_profileLabel(cur.profile || 'balanced')}</strong>
                    <span class="compare-tag">Mevcut</span>
                </div>
                <div class="compare-vs">VS</div>
                <div class="compare-col compare-alt">
                    <span class="material-icons-round">compare_arrows</span>
                    <strong>${_profileLabel(altProfile)}</strong>
                    <span class="compare-tag alt">Alternatif</span>
                </div>
            </div>
            <table class="compare-table">
                <tbody>
                    ${_cmpRow('Mesafe', `${cur.route.distance_km.toFixed(1)} km`, `${altResult.route.distance_km.toFixed(1)} km`, cur.route.distance_km, altResult.route.distance_km, true)}
                    ${_cmpRow('Risk Skoru', `${cur.route.risk_score}/100`, `${altResult.route.risk_score}/100`, cur.route.risk_score, altResult.route.risk_score, true)}
                    ${_cmpRow('Maks Eğim', `%${cur.route.max_slope_pct}`, `%${altResult.route.max_slope_pct}`, cur.route.max_slope_pct, altResult.route.max_slope_pct, true)}
                    ${_cmpRow('Maliyet', `${cur.route.cost_million_tl} M₺`, `${altResult.route.cost_million_tl} M₺`, cur.route.cost_million_tl, altResult.route.cost_million_tl, true)}
                    ${_cmpRow('İnşaat Süresi', `${cur.construction?.adjusted_months || '?'} ay`, `${altResult.construction?.adjusted_months || '?'} ay`, cur.construction?.adjusted_months || 0, altResult.construction?.adjusted_months || 0, true)}
                    ${_cmpRow('Yapı Sayısı', `${(cur.structures||[]).length}`, `${(altResult.structures||[]).length}`, (cur.structures||[]).length, (altResult.structures||[]).length, true)}
                </tbody>
            </table>
            <button class="compare-clear-btn" onclick="clearCompare()">
                <span class="material-icons-round">close</span> Karşılaştırmayı Kaldır
            </button>
        `;
    } catch (err) {
        console.error('Compare hatası:', err);
        body.innerHTML = '<div class="fp-empty"><span class="material-icons-round">error</span><p>Karşılaştırma hatası</p></div>';
    }
}

function clearCompare() {
    if (compareLayer) { map.removeLayer(compareLayer); compareLayer = null; }
    compareResult = null;
    const panel = document.getElementById('fp-compare');
    if (panel) panel.classList.remove('open');
}

function _cmpRow(label, v1, v2, n1, n2, lowerBetter) {
    if (n1 === n2) return `<tr><td class="cmp-label">${label}</td><td>${v1}</td><td>${v2}</td></tr>`;
    const better1 = lowerBetter ? n1 < n2 : n1 > n2;
    const c1 = better1 ? 'cmp-win' : 'cmp-lose';
    const c2 = better1 ? 'cmp-lose' : 'cmp-win';
    return `<tr><td class="cmp-label">${label}</td><td class="${c1}">${v1}</td><td class="${c2}">${v2}</td></tr>`;
}

function _profileLabel(p) {
    return { balanced: 'Dengeli', economic: 'Ekonomik', safest: 'En Güvenli', shortest: 'En Kısa' }[p] || p;
}
function _profileIcon(p) {
    return { balanced: 'balance', economic: 'savings', safest: 'shield', shortest: 'straighten' }[p] || 'route';
}
