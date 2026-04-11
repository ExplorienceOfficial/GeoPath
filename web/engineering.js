/* ═══════════════════════════════════════════════════════════════════════
   GeoPath PRO — Mühendislik Panelleri Renderer
   İnşaat Süresi · ÇED Raporu · Heyelan · Hava Durumu · Köprü/Tünel · Sondaj
   ═══════════════════════════════════════════════════════════════════════ */

function renderEngineeringPanels(result) {
    renderConstructionPanel(result);
    renderEIAPanel(result);
    renderLandslidePanel(result);
    renderWeatherWidget(result);
    renderStructuresPanel(result);
}

// ── İNŞAAT SÜRESİ ──
function renderConstructionPanel(result) {
    const body = document.getElementById('construction-body');
    if (!body) return;
    const c = result.construction;
    if (!c || !c.phases || c.phases.length === 0) {
        body.innerHTML = '<div class="fp-empty"><span class="material-icons-round">construction</span><p>İnşaat verisi yok</p></div>';
        return;
    }
    let html = `
        <div class="eng-summary-card">
            <div class="eng-big-stat">
                <span class="material-icons-round" style="color:#f59e0b;font-size:28px">schedule</span>
                <div>
                    <div class="eng-big-val">${c.adjusted_months || c.total_months} ay</div>
                    <div class="eng-big-lbl">Tahmini İnşaat Süresi (~${c.years || 0} yıl)</div>
                </div>
            </div>
            <div class="eng-meta-row">
                <span>Zorluk Çarpanı: <strong>${c.difficulty_factor}x</strong></span>
                <span>Mevsim Verimliliği: <strong>${(c.season_efficiency*100).toFixed(0)}%</strong></span>
            </div>
        </div>
        <div class="eng-gantt">
    `;
    const maxM = Math.max(...c.phases.map(p => p.months));
    c.phases.forEach(p => {
        const pct = maxM > 0 ? (p.months / maxM * 100) : 0;
        html += `
            <div class="gantt-row">
                <div class="gantt-label">${p.name}</div>
                <div class="gantt-bar-wrap">
                    <div class="gantt-bar-fill" style="width:${pct}%;background:${p.color}"></div>
                </div>
                <div class="gantt-val">${p.months} ay</div>
            </div>
        `;
    });
    html += '</div>';
    body.innerHTML = html;
}

// ── ÇED RAPORU ──
function renderEIAPanel(result) {
    const body = document.getElementById('eia-body');
    if (!body) return;
    const eia = result.eia;
    if (!eia || eia.status === 'error' || eia.status === 'empty') {
        body.innerHTML = '<div class="fp-empty"><span class="material-icons-round">eco</span><p>ÇED verisi yok</p></div>';
        return;
    }

    const classColors = { exempt: '#10b981', selection: '#f59e0b', full: '#f97316', detailed: '#ef4444' };
    const cc = classColors[eia.ced_class] || '#888';

    let html = `
        <div class="eng-summary-card" style="border-left:3px solid ${cc}">
            <div class="eng-big-stat">
                <span class="material-icons-round" style="color:${cc};font-size:24px">eco</span>
                <div>
                    <div class="eng-big-val" style="font-size:14px">${eia.ced_label}</div>
                    <div class="eng-big-lbl">Toplam etki alanı: ${eia.total_area_ha} ha · ÇED süreci: ${eia.ced_months} ay</div>
                </div>
            </div>
        </div>
    `;

    if (eia.impacts && eia.impacts.length > 0) {
        eia.impacts.forEach(imp => {
            const sevColor = imp.severity === 'high' ? '#ef4444' : imp.severity === 'medium' ? '#f59e0b' : '#10b981';
            html += `
                <div class="eng-impact-card" style="border-left:3px solid ${sevColor}">
                    <div class="eng-impact-head">
                        <span style="font-size:18px">${imp.icon}</span>
                        <strong>${imp.category}</strong>
                        <span class="eng-badge" style="background:${sevColor}15;color:${sevColor}">${imp.area_ha} ha (%${imp.percentage})</span>
                    </div>
                    <p class="eng-impact-desc">${imp.description}</p>
                    <p class="eng-impact-mit"><span class="material-icons-round" style="font-size:12px;color:${sevColor}">shield</span> ${imp.mitigation}</p>
                    <span class="eng-impact-cost">Telafi maliyeti: ${imp.cost_million_tl} M₺</span>
                </div>
            `;
        });
    }
    body.innerHTML = html;
}

// ── HEYELAN ──
function renderLandslidePanel(result) {
    const body = document.getElementById('landslide-body');
    if (!body) return;
    const ls = result.landslide;
    if (!ls || !ls.level) {
        body.innerHTML = '<div class="fp-empty"><span class="material-icons-round">landslide</span><p>Heyelan verisi yok</p></div>';
        return;
    }
    const color = ls.score > 60 ? '#ef4444' : ls.score > 40 ? '#f59e0b' : '#10b981';
    body.innerHTML = `
        <div class="eng-summary-card" style="border-left:3px solid ${color}">
            <div class="eng-big-stat">
                <span style="font-size:28px">${ls.emoji}</span>
                <div>
                    <div class="eng-big-val">${ls.level} <span style="font-size:14px;color:var(--t3)">(${ls.score}/100)</span></div>
                    <div class="eng-big-lbl">${ls.comment}</div>
                </div>
            </div>
        </div>
        <div class="eng-detail-text">${ls.detail}</div>
    `;
}

// ── HAVA DURUMU ──
function renderWeatherWidget(result) {
    const el = document.getElementById('weather-widget');
    if (!el) return;
    const w = result.weather;
    if (!w || !w.current) {
        el.innerHTML = '<span class="material-icons-round" style="font-size:14px">cloud_off</span> Hava durumu yok';
        return;
    }
    const c = w.current;
    const iconUrl = `https://openweathermap.org/img/wn/${c.icon}.png`;
    el.innerHTML = `
        <img src="${iconUrl}" style="width:24px;height:24px;vertical-align:middle" alt="weather">
        <span>${c.temp.toFixed(0)}°C</span>
        <span style="color:var(--t3);font-size:10px">${c.description}</span>
    `;
    el.title = w.summary || '';
}

// ── KÖPRÜ / TÜNEL / VİYADÜK ──
function renderStructuresPanel(result) {
    const body = document.getElementById('structures-body');
    if (!body) return;
    const structs = result.structures || [];
    const drilling = result.drilling || [];

    if (structs.length === 0 && drilling.length === 0) {
        body.innerHTML = '<div class="fp-empty"><span class="material-icons-round">engineering</span><p>Yapı ihtiyacı tespit edilmedi</p></div>';
        return;
    }

    let html = '';

    if (structs.length > 0) {
        html += '<div class="sec-title"><span class="material-icons-round">architecture</span> Tespit Edilen Yapılar</div>';
        structs.forEach(s => {
            const color = s.type === 'bridge' ? '#3b82f6' : s.type === 'tunnel' ? '#8b5cf6' : '#f59e0b';
            html += `
                <div class="eng-struct-card" style="border-left:3px solid ${color}">
                    <div class="eng-struct-head">
                        <span style="font-size:18px">${s.icon}</span>
                        <strong>${s.title}</strong>
                        <span class="eng-badge" style="background:${color}15;color:${color}">km ${s.km}</span>
                    </div>
                    <p class="eng-struct-desc">${s.reason}</p>
                    <div class="eng-struct-stats">
                        <span>📏 ~${s.length_m}m</span>
                        <span>💰 ${s.cost_million_tl} M₺</span>
                        <span>⏱️ ${s.construction_months} ay</span>
                    </div>
                </div>
            `;
        });
    }

    if (drilling.length > 0) {
        html += '<div class="sec-title" style="margin-top:14px"><span class="material-icons-round">hardware</span> Sondaj Noktaları</div>';
        drilling.slice(0, 8).forEach(d => {
            html += `
                <div class="eng-drill-card">
                    <span class="material-icons-round" style="color:#f59e0b;font-size:16px">push_pin</span>
                    <div>
                        <strong>km ${d.km}</strong> · Derinlik: ${d.depth_m}m · Maliyet: ${d.cost_tl} M₺
                        <div class="eng-drill-reason">${d.reason}</div>
                    </div>
                </div>
            `;
        });
    }
    body.innerHTML = html;
}
