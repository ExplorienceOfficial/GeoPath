/* ═══════════════════════════════════════════════════════════════════
   GeoPath PRO — Proje Kaydet / Yükle / Dışa Aktarma Sistemi
   Desteklenen Formatlar: .geopath, .kmz (Google Earth), .dxf (AutoCAD)
   Kayıt konumu: Native Windows "Farklı Kaydet" diyaloğu ile kullanıcı seçer
   ═══════════════════════════════════════════════════════════════════ */

// ═══════════════════════════════════════════
// KAYDET DROPDOWN MENÜSÜ
// ═══════════════════════════════════════════

function initSaveDropdown() {
    const saveBtn = document.getElementById('btn-save');
    if (!saveBtn) return;

    // Wrapper oluştur
    const wrapper = document.createElement('div');
    wrapper.className = 'save-dropdown-wrapper';
    wrapper.id = 'save-dropdown-wrapper';
    saveBtn.parentNode.insertBefore(wrapper, saveBtn);
    wrapper.appendChild(saveBtn);

    // Dropdown menüsü oluştur
    const dropdown = document.createElement('div');
    dropdown.className = 'save-dropdown';
    dropdown.id = 'save-dropdown';
    dropdown.innerHTML = `
        <div class="save-dd-header">
            <span class="material-icons-round">save_alt</span>
            <span>Projeyi Dışa Aktar</span>
        </div>
        <div class="save-dd-item" data-format="geopath" id="save-geopath">
            <div class="save-dd-icon">
                <span class="material-icons-round" style="color:#8b5cf6">description</span>
            </div>
            <div class="save-dd-info">
                <span class="save-dd-title">.geopath</span>
                <span class="save-dd-desc">GeoPath Proje Dosyası</span>
            </div>
            <span class="save-dd-badge badge-primary">Varsayılan</span>
        </div>
        <div class="save-dd-item" data-format="kmz" id="save-kmz">
            <div class="save-dd-icon">
                <span class="material-icons-round" style="color:#34d399">public</span>
            </div>
            <div class="save-dd-info">
                <span class="save-dd-title">.kmz</span>
                <span class="save-dd-desc">Google Earth Dosyası</span>
            </div>
            <span class="save-dd-badge badge-earth">Earth</span>
        </div>
        <div class="save-dd-item" data-format="dwg" id="save-dwg">
            <div class="save-dd-icon">
                <span class="material-icons-round" style="color:#f59e0b">architecture</span>
            </div>
            <div class="save-dd-info">
                <span class="save-dd-title">.dxf</span>
                <span class="save-dd-desc">AutoCAD Çizim Dosyası</span>
            </div>
            <span class="save-dd-badge badge-cad">CAD</span>
        </div>
        <div class="save-dd-item" data-format="svg" id="save-svg">
            <div class="save-dd-icon">
                <span class="material-icons-round" style="color:#a78bfa">image</span>
            </div>
            <div class="save-dd-info">
                <span class="save-dd-title">.svg</span>
                <span class="save-dd-desc">Vektörel Çizim Dosyası</span>
            </div>
            <span class="save-dd-badge badge-svg">SVG</span>
        </div>
        <div class="save-dd-divider"></div>
        <div class="save-dd-item save-dd-all" data-format="all" id="save-all">
            <div class="save-dd-icon">
                <span class="material-icons-round" style="color:#0ea5e9">file_download</span>
            </div>
            <div class="save-dd-info">
                <span class="save-dd-title">Tümünü Kaydet</span>
                <span class="save-dd-desc">.geopath + .kmz + .dxf + .svg</span>
            </div>
        </div>
    `;
    wrapper.appendChild(dropdown);

    // Save butonundan onclick'i kaldır, dropdown aç/kapa yapacak
    saveBtn.removeAttribute('onclick');
    saveBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        dropdown.classList.toggle('open');
    });

    // Dropdown item tıklamaları
    dropdown.querySelectorAll('.save-dd-item').forEach(item => {
        item.addEventListener('click', async (e) => {
            e.stopPropagation();
            const format = item.dataset.format;
            dropdown.classList.remove('open');
            await handleSaveFormat(format);
        });
    });

    // Dışarı tıklayınca kapat
    document.addEventListener('click', (e) => {
        if (!wrapper.contains(e.target)) {
            dropdown.classList.remove('open');
        }
    });

    // ESC ile kapat
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
            dropdown.classList.remove('open');
        }
    });
}

// Sayfa yüklendiğinde dropdown'ı başlat
document.addEventListener('DOMContentLoaded', () => {
    setTimeout(initSaveDropdown, 500);
});

// ═══════════════════════════════════════════
// FORMAT BAZLI KAYDETME
// ═══════════════════════════════════════════

async function handleSaveFormat(format) {
    if (!window._lastAnalysisResult) {
        toast('❌ Kaydedilecek analiz sonucu yok. Önce bir analiz yapın!', 'err');
        return;
    }
    const defaultName = `GeoPath_${new Date().toISOString().slice(0, 10)}`;

    switch (format) {
        case 'geopath': await saveAsGeopath(defaultName); break;
        case 'kmz':     await saveAsKMZ(defaultName);     break;
        case 'dwg':     await saveAsDWG(defaultName);     break;
        case 'svg':     await saveAsSVG(defaultName);     break;
        case 'all':     await saveAllFormats(defaultName); break;
    }
}

// ═══════════════════════════════════════════
// .GEOPATH KAYDET
// ═══════════════════════════════════════════

async function saveAsGeopath(defaultName) {
    try {
        toast('📂 Kaydet konumu seçiliyor...', 'inf');
        const savePath = await eel.ask_save_path(defaultName, '.geopath', 'GeoPath Proje Dosyası')();
        if (!savePath) { toast('⚠️ İptal edildi', 'inf'); return; }

        toast('💾 Kaydediliyor...', 'inf');
        const res = await eel.save_project(buildProjectData(), savePath)();
        if (res.status === 'ok') {
            toast(`✅ Kaydedildi: ${savePath.split(/[/\\]/).pop()}`, 'ok');
        } else {
            toast(`❌ Hata: ${res.error}`, 'err');
        }
    } catch (err) {
        console.error('[Geopath Save]', err);
        toast('❌ .geopath kaydetme hatası', 'err');
    }
}

// ═══════════════════════════════════════════
// .KMZ KAYDET (Google Earth)
// ═══════════════════════════════════════════

async function saveAsKMZ(defaultName) {
    try {
        toast('📂 Kaydet konumu seçiliyor...', 'inf');
        const savePath = await eel.ask_save_path(defaultName, '.kmz', 'Google Earth KMZ')();
        if (!savePath) { toast('⚠️ İptal edildi', 'inf'); return; }

        toast('🌍 KMZ oluşturuluyor...', 'inf');
        const res = await eel.export_kmz(buildExportData(), savePath)();
        if (res.status === 'ok') {
            toast(`✅ Google Earth dosyası kaydedildi: ${savePath.split(/[/\\]/).pop()}`, 'ok');
        } else {
            toast(`❌ KMZ hatası: ${res.error}`, 'err');
        }
    } catch (err) {
        console.error('[KMZ Export]', err);
        toast('❌ .kmz kaydetme hatası', 'err');
    }
}

// ═══════════════════════════════════════════
// .DWG KAYDET (AutoCAD)
// ═══════════════════════════════════════════

async function saveAsDWG(defaultName) {
    try {
        toast('📂 Kaydet konumu seçiliyor...', 'inf');
        const savePath = await eel.ask_save_path(defaultName, '.dxf', 'AutoCAD DXF Çizim Dosyası')();
        if (!savePath) { toast('⚠️ İptal edildi', 'inf'); return; }

        toast('📐 DXF oluşturuluyor...', 'inf');
        const res = await eel.export_dwg(buildExportData(), savePath)();
        if (res.status === 'ok') {
            toast(`✅ AutoCAD dosyası kaydedildi: ${savePath.split(/[/\\]/).pop()}`, 'ok');
        } else {
            toast(`❌ DXF hatası: ${res.error}`, 'err');
        }
    } catch (err) {
        console.error('[DWG Export]', err);
        toast('❌ .dxf kaydetme hatası', 'err');
    }
}

// ═══════════════════════════════════════════
// .SVG KAYDET (Vektörel)
// ═══════════════════════════════════════════

async function saveAsSVG(defaultName) {
    try {
        toast('📂 Kaydet konumu seçiliyor...', 'inf');
        const savePath = await eel.ask_save_path(defaultName, '.svg', 'SVG Vektörel Çizim')();
        if (!savePath) { toast('⚠️ İptal edildi', 'inf'); return; }

        toast('🎨 SVG oluşturuluyor...', 'inf');
        const res = await eel.export_svg(buildExportData(), savePath)();
        if (res.status === 'ok') {
            toast(`✅ SVG dosyası kaydedildi: ${savePath.split(/[/\\]/).pop()}`, 'ok');
        } else {
            toast(`❌ SVG hatası: ${res.error}`, 'err');
        }
    } catch (err) {
        console.error('[SVG Export]', err);
        toast('❌ .svg kaydetme hatası', 'err');
    }
}

// ═══════════════════════════════════════════
// TÜMÜ KAYDET — Her format için ayrı diyalog
// ═══════════════════════════════════════════

async function saveAllFormats(defaultName) {
    let successCount = 0;
    let errors = [];

    // 1. .geopath
    const pathGeo = await eel.ask_save_path(defaultName, '.geopath', '1/3 — GeoPath Proje Dosyası')();
    if (pathGeo) {
        try {
            const r = await eel.save_project(buildProjectData(), pathGeo)();
            if (r.status === 'ok') successCount++;
            else errors.push('.geopath: ' + r.error);
        } catch(e) { errors.push('.geopath: ' + e.message); }
    }

    // 2. .kmz
    const pathKmz = await eel.ask_save_path(defaultName, '.kmz', '2/3 — Google Earth KMZ')();
    if (pathKmz) {
        try {
            const r = await eel.export_kmz(buildExportData(), pathKmz)();
            if (r.status === 'ok') successCount++;
            else errors.push('.kmz: ' + r.error);
        } catch(e) { errors.push('.kmz: ' + e.message); }
    }

    // 3. .dxf
    const pathDwg = await eel.ask_save_path(defaultName, '.dxf', '3/4 — AutoCAD DXF')();
    if (pathDwg) {
        try {
            const r = await eel.export_dwg(buildExportData(), pathDwg)();
            if (r.status === 'ok') successCount++;
            else errors.push('.dxf: ' + r.error);
        } catch(e) { errors.push('.dxf: ' + e.message); }
    }

    // 4. .svg
    const pathSvg = await eel.ask_save_path(defaultName, '.svg', '4/4 — SVG Vektörel')();
    if (pathSvg) {
        try {
            const r = await eel.export_svg(buildExportData(), pathSvg)();
            if (r.status === 'ok') successCount++;
            else errors.push('.svg: ' + r.error);
        } catch(e) { errors.push('.svg: ' + e.message); }
    }

    if (successCount === 4) {
        toast('✅ Tüm formatlar başarıyla kaydedildi!', 'ok');
    } else if (successCount > 0) {
        toast(`⚠️ ${successCount} format kaydedildi.${errors.length ? ' Hata: ' + errors.join(', ') : ''}`, 'inf');
    } else if (errors.length) {
        toast(`❌ Kaydedilemedi: ${errors.join(', ')}`, 'err');
    }
    // successCount=0 ve errors=[] ise kullanıcı hepsini iptal etti, sessiz kal
}

// ═══════════════════════════════════════════
// VERİ HAZIRLAMA
// ═══════════════════════════════════════════

function buildProjectData() {
    return {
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
}

function buildExportData() {
    return {
        start: window._lastStart,
        end: window._lastEnd,
        waypoints: window._lastWaypoints || [],
        route: window._lastAnalysisResult.route,
        risk_report: window._lastAnalysisResult.risk_report,
        cost_data: window._lastAnalysisResult.cost_data,
        profile: window._lastAnalysisResult.profile || 'balanced',
    };
}

// ═══════════════════════════════════════════
// Ctrl+S → Dropdown aç
// ═══════════════════════════════════════════

async function saveCurrentProject() {
    const dropdown = document.getElementById('save-dropdown');
    if (dropdown) {
        dropdown.classList.toggle('open');
    } else {
        if (!window._lastAnalysisResult) {
            toast('Kaydedilecek analiz sonucu yok', 'err');
            return;
        }
        await saveAsGeopath(`GeoPath_${new Date().toISOString().slice(0, 10)}`);
    }
}

// ═══════════════════════════════════════════
// PROJE LİSTELEME / YÜKLEME
// ═══════════════════════════════════════════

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
