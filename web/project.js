/* ═══════════════════════════════════════════════════════════════════
   GeoPath PRO — Proje Kaydet / Yükle / Dışa Aktarma Sistemi
   Desteklenen biçimler: .geopath, .pdf, .kmz, .dxf, .svg, .xml, .txt, .csv ve hepsi için .zip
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
        <div class="save-dd-item" data-format="pdf">
            <div class="save-dd-icon"><span class="material-icons-round" style="color:#dc2626">picture_as_pdf</span></div>
            <div class="save-dd-info"><span class="save-dd-title">.pdf</span>
                <span class="save-dd-desc">Fizibilite Raporu</span></div>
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
        <div class="save-dd-item" data-format="landxml">
            <div class="save-dd-icon"><span class="material-icons-round" style="color:#ef4444">schema</span></div>
            <div class="save-dd-info"><span class="save-dd-title">.xml</span>
                <span class="save-dd-desc">LandXML — Civil 3D / NetCAD</span></div>
            <span class="save-dd-badge badge-cad">CAD</span>
        </div>
        <div class="save-dd-item" data-format="report">
            <div class="save-dd-icon"><span class="material-icons-round" style="color:#64748b">list_alt</span></div>
            <div class="save-dd-info"><span class="save-dd-title">.txt</span>
                <span class="save-dd-desc">İstasyon Raporu</span></div>
        </div>
        <div class="save-dd-item" data-format="boq">
            <div class="save-dd-icon"><span class="material-icons-round" style="color:#16a34a">table_view</span></div>
            <div class="save-dd-info"><span class="save-dd-title">.csv</span>
                <span class="save-dd-desc">Metraj ve Keşif — Excel</span></div>
        </div>
        <div class="save-dd-divider"></div>
        <div class="save-dd-item save-dd-all" data-format="all" id="save-all">
            <div class="save-dd-icon">
                <span class="material-icons-round" style="color:#0ea5e9">file_download</span>
            </div>
            <div class="save-dd-info">
                <span class="save-dd-title">Tümünü indir (.zip)</span>
                <span class="save-dd-desc">Yukarıdaki dosyaların hepsi tek pakette</span>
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

const EXPORTS = {
    geopath: ['.geopath', 'GeoPath Proje Dosyası', p => eel.save_project(buildProjectData(), p)()],
    kmz: ['.kmz', 'Google Earth KMZ', p => eel.export_kmz(buildExportData(), p)()],
    dwg: ['.dxf', 'AutoCAD DXF Çizim Dosyası', p => eel.export_dwg(buildExportData(), p)()],
    svg: ['.svg', 'SVG Vektörel Çizim', p => eel.export_svg(buildExportData(), p)()],
    landxml: ['.xml', 'LandXML 1.2', p => eel.export_landxml_file(p)()],
    report: ['.txt', 'İstasyon Raporu', p => eel.export_station_report(p)()],
    boq: ['.csv', 'Metraj ve Keşif Özeti', p => eel.export_boq(p)()],
    all: ['.zip', 'Bütün biçimler (ZIP)', p => eel.export_all(buildProjectData(), p)()],
};
let exporting = false;

async function handleSaveFormat(format) {
    if (!window._lastAnalysisResult) { toast('Kaydedilecek sonuç yok. Önce bir analiz yapın.', 'err'); return; }
    if (format === 'pdf') return exportPDF();
    if (exporting) { toast('Önceki dosya hazırlanıyor, biraz bekleyin.', 'inf'); return; }
    const [ext, label, run] = EXPORTS[format];
    exporting = true;
    try {
        const path = await eel.ask_save_path(`GeoPath_${new Date().toISOString().slice(0, 10)}`, ext, label)();
        if (!path) return;
        toast(`${label} hazırlanıyor...`, 'inf');
        const r = await run(path);
        if (r.status === 'ok') toast(`✅ Kaydedildi: ${String(r.path || path).split(/[/\\]/).pop()}`, 'ok', 6000);
        else if (r.status !== 'cancelled') toast(`${label} oluşturulamadı: ${r.error}`, 'err', 7000);
    } catch (e) {
        console.error('[Dışa aktarma]', format, e);
        toast(`${label} oluşturulamadı: ${e?.message || 'bağlantı hatası'}`, 'err', 7000);
    } finally { exporting = false; }
}

// ═══════════════════════════════════════════
// VERİ HAZIRLAMA
// ═══════════════════════════════════════════

function buildProjectData() {
    return {
        version: '3.1',
        created: new Date().toISOString(),
        start: window._lastStart,
        end: window._lastEnd,
        waypoints: window._lastWaypoints || [],
        profile: window._lastAnalysisResult.profile || 'balanced',
        season: document.getElementById('season-select')?.value || 'auto',
        request: window._lastRequest || null,
        result: window._lastAnalysisResult
    };
}

function buildExportData() {
    const r = window._lastAnalysisResult;
    const keys = ['route', 'risk_report', 'cost_data', 'structures', 'elevation_profile', 'horizontal_alignment', 'vertical_alignment',
        'junctions', 'alternatives', 'road_spans', 'earthworks', 'road_class_label', 'design_speed', 'mode_label'];
    return { start: window._lastStart, end: window._lastEnd, waypoints: window._lastWaypoints || [],
        ...Object.fromEntries(keys.map(k => [k, r[k]])) };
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
        await handleSaveFormat('geopath');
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
        body.innerHTML = `<button class="wp-add-btn" id="open-project-file"><span class="material-icons-round">folder_open</span>Dosyadan aç</button>`
            + (projects.length ? '<div class="project-list">' + projects.map((p, i) => `
                <div class="project-card" data-i="${i}" title="${esc(p.path)}">
                    <div class="project-card-head"><span class="material-icons-round" style="color:var(--pri)">folder</span><strong>${esc(p.name)}</strong></div>
                    <div class="project-card-meta"><span>${p.modified}</span><span>${p.size_kb} KB</span></div>
                </div>`).join('') + '</div>'
                : '<div class="fp-empty"><span class="material-icons-round">folder_off</span><p>Kayıtlı proje yok</p></div>');
        document.getElementById('open-project-file').addEventListener('click', () => loadProject(null));
        body.querySelectorAll('.project-card').forEach(c => c.addEventListener('click', () => loadProject(projects[+c.dataset.i].path)));
    } catch (err) {
        body.innerHTML = '<div class="fp-empty"><span class="material-icons-round">error</span><p>Proje listesi alınamadı</p></div>';
    }
}

async function loadProject(path) {
    const res = await eel.load_project(path)();
    if (res.status === 'cancelled') return;
    if (res.status !== 'ok') { toast(`Yükleme hatası: ${res.error}`, 'err', 6000); return; }
    const d = res.data;
    clrBtn.click();
    setStart(d.start); setEnd(d.end);
    (d.waypoints || []).forEach(w => addWaypoint(w, `${w.lat.toFixed(5)}, ${w.lng.toFixed(5)}`));
    if (d.season) document.getElementById('season-select').value = d.season;
    if (d.profile) document.getElementById('profile-select').value = d.profile;
    Object.assign(window, { _lastStart: d.start, _lastEnd: d.end, _lastWaypoints: d.waypoints || [], _lastRequest: d.request });
    if (d.result?.status === 'success') {
        renderResult(d.result);
        toast(`✅ ${res.name} açıldı`, 'ok');
    } else {
        // Eski sürüm dosyaları tam sonuç içermez; girdiler yüklenir, analiz yeniden çalıştırılır.
        toast(`${res.name}: eski biçim. Noktalar yüklendi, "Analiz Et" ile yeniden hesaplayın.`, 'inf', 7000);
    }
}

// Ctrl+S ile kaydet
document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === 's') {
        e.preventDefault();
        saveCurrentProject();
    }
});
