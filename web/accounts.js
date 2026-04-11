/* ═══════════════════════════════════════════════════════════════════
   GeoPath PRO — Kullanıcı Hesap & Profil Sistemi (localStorage)
   ═══════════════════════════════════════════════════════════════════ */

const STORAGE_KEY = 'geopath_user';

function getUserProfile() {
    try {
        const raw = localStorage.getItem(STORAGE_KEY);
        if (raw) return JSON.parse(raw);
    } catch (e) {}
    return null;
}

function saveUserProfile(profile) {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(profile));
}

function createDefaultProfile(name) {
    const profile = {
        name: name || 'Kullanıcı',
        created: new Date().toISOString(),
        preferences: {
            theme: 'dark',
            lang: 'tr',
            defaultProfile: 'balanced',
            defaultSeason: 'auto',
        },
        history: [],
        favorites: [],
        notes: [],
    };
    saveUserProfile(profile);
    return profile;
}

function addToHistory(analysisResult) {
    const profile = getUserProfile();
    if (!profile) return;

    const entry = {
        id: Date.now(),
        date: new Date().toISOString(),
        start: window._lastStart,
        end: window._lastEnd,
        distance: analysisResult.route?.distance_km,
        risk: analysisResult.route?.risk_score,
        cost: analysisResult.route?.cost_million_tl,
        profile: analysisResult.profile || 'balanced',
    };

    profile.history.unshift(entry);
    // Son 50 analizi tut
    profile.history = profile.history.slice(0, 50);
    saveUserProfile(profile);
}

function addFavorite(name, data) {
    const profile = getUserProfile();
    if (!profile) return;

    profile.favorites.push({
        id: Date.now(),
        name: name,
        date: new Date().toISOString(),
        start: data.start,
        end: data.end,
    });
    saveUserProfile(profile);
}

function addNote(text) {
    const profile = getUserProfile();
    if (!profile) return;

    profile.notes.push({
        id: Date.now(),
        text: text,
        date: new Date().toISOString(),
    });
    saveUserProfile(profile);
}

function deleteNote(id) {
    const profile = getUserProfile();
    if (!profile) return;
    profile.notes = profile.notes.filter(n => n.id !== id);
    saveUserProfile(profile);
}

function renderAccountPanel() {
    const body = document.getElementById('account-body');
    if (!body) return;

    let profile = getUserProfile();
    if (!profile) {
        body.innerHTML = `
            <div style="text-align:center;padding:20px">
                <span class="material-icons-round" style="font-size:40px;color:var(--pri)">person_add</span>
                <p style="color:var(--t2);font-size:12px;margin:12px 0">Profil oluşturun</p>
                <input id="new-user-name" placeholder="Adınız" style="width:100%;padding:8px 12px;background:var(--inp);border:1px solid var(--brd);border-radius:8px;color:var(--t1);margin-bottom:8px;font-size:12px">
                <button onclick="createProfileFromUI()" style="width:100%;padding:8px;background:var(--grad1);color:white;border:none;border-radius:8px;cursor:pointer;font-size:12px">Oluştur</button>
            </div>
        `;
        return;
    }

    let html = `
        <div class="eng-summary-card" style="border-left:3px solid var(--pri)">
            <div class="eng-big-stat">
                <span class="material-icons-round" style="color:var(--pri);font-size:28px">person</span>
                <div>
                    <div class="eng-big-val" style="font-size:16px">${profile.name}</div>
                    <div class="eng-big-lbl">${profile.history.length} analiz · ${profile.favorites.length} favori</div>
                </div>
            </div>
        </div>
    `;

    // Son analizler
    if (profile.history.length > 0) {
        html += '<div class="sec-title"><span class="material-icons-round">history</span> Son Analizler</div>';
        profile.history.slice(0, 5).forEach(h => {
            html += `
                <div class="eng-drill-card">
                    <span class="material-icons-round" style="color:var(--pri);font-size:14px">route</span>
                    <div>
                        <strong>${h.distance?.toFixed(1) || '?'} km</strong> · Risk: ${h.risk || '?'} · ${h.cost || '?'} M₺
                        <div class="eng-drill-reason">${new Date(h.date).toLocaleDateString('tr-TR')}</div>
                    </div>
                </div>
            `;
        });
    }

    body.innerHTML = html;
}

function createProfileFromUI() {
    const name = document.getElementById('new-user-name')?.value || 'Kullanıcı';
    createDefaultProfile(name);
    renderAccountPanel();
    if (typeof toast === 'function') toast('Profil oluşturuldu!', 'ok');
}

// Analiz tamamlandığında history'e ekle
document.addEventListener('geopath:analysis-done', (e) => {
    if (e.detail) addToHistory(e.detail);
});
