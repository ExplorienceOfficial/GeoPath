/* ═══════════════════════════════════════════════════════════════════
   GeoPath PRO — Proje Kaydet / Yükle Sistemi
   ═══════════════════════════════════════════════════════════════════ */

async function saveCurrentProject() {
    if (!window._lastAnalysisResult) {
        toast('Kaydedilecek analiz sonucu yok', 'err');
        return;
    }

    const name = prompt('Proje adı:', `GeoPath_${new Date().toISOString().slice(0,10)}`);
    if (!name) return;

    const projectData = {
        version: '3.0',
        created: new Date().toISOString(),
        start: window._lastStart,
        end: window._lastEnd,
        waypoints: window._lastWaypoints || [],
        profile: window._lastAnalysisResult.profile || 'balanced',
        season: document.getElementById('season-select')?.value || 'auto',
        result: {
            route: window._lastAnalysisResult.route,
            risk_report: window._lastAnalysisResult.risk_report,
            cost_data: window._lastAnalysisResult.cost_data,
            construction: window._lastAnalysisResult.construction,
            eia: window._lastAnalysisResult.eia,
            landslide: window._lastAnalysisResult.landslide,
            xai: window._lastAnalysisResult.xai,
        }
    };

    try {
        const res = await eel.save_project(projectData, name)();
        if (res.status === 'ok') {
            toast(`✅ Proje kaydedildi: ${name}`, 'ok');
        } else {
            toast(`Kaydetme hatası: ${res.error}`, 'err');
        }
    } catch (err) {
        toast('Kaydetme hatası', 'err');
    }
}

async function showProjectList() {
    const panel = document.getElementById('fp-projects');
    const body = document.getElementById('projects-body');
    if (!panel || !body) return;

    panel.classList.add('open');
    body.innerHTML = '<div class="fp-empty"><span class="material-icons-round spin">sync</span><p>Projeler yükleniyor...</p></div>';

    try {
        const projects = await eel.list_projects()();
        if (!projects || projects.length === 0) {
            body.innerHTML = '<div class="fp-empty"><span class="material-icons-round">folder_off</span><p>Kayıtlı proje yok</p></div>';
            return;
        }

        let html = '<div class="project-list">';
        projects.forEach(p => {
            html += `
                <div class="project-card" onclick="loadProject('${p.filename}')">
                    <div class="project-card-head">
                        <span class="material-icons-round" style="color:var(--pri)">folder</span>
                        <strong>${p.name}</strong>
                    </div>
                    <div class="project-card-meta">
                        <span>${p.modified}</span>
                        <span>${p.size_kb} KB</span>
                    </div>
                </div>
            `;
        });
        html += '</div>';
        body.innerHTML = html;
    } catch (err) {
        body.innerHTML = '<div class="fp-empty"><span class="material-icons-round">error</span><p>Proje listesi alınamadı</p></div>';
    }
}

async function loadProject(filename) {
    try {
        const res = await eel.load_project(filename)();
        if (res.status === 'ok') {
            toast(`✅ Proje yüklendi: ${filename.replace('.geopath', '')}`, 'ok');
            // Proje verilerini geri yükle gerekirse burada yapılır
        } else {
            toast(`Yükleme hatası: ${res.error}`, 'err');
        }
    } catch (err) {
        toast('Yükleme hatası', 'err');
    }
}

// Ctrl+S ile kaydet
document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === 's') {
        e.preventDefault();
        saveCurrentProject();
    }
});
