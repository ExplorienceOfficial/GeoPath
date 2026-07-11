/* ═══════════════════════════════════════════════════════════════════════
   GeoPath PRO — Mühendislik Panelleri Renderer
   İnşaat Süresi · ÇED Raporu · Heyelan · Hava Durumu · Köprü/Tünel · Sondaj
   ═══════════════════════════════════════════════════════════════════════ */

function renderEngineeringPanels(result) {
    renderLaneDesignPanel(result);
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

// ── ŞERİT SAYISI ANALİZİ (AASHTO/KGM) ──
function renderLaneDesignPanel(result) {
    const body = document.getElementById('lane-design-body');
    if (!body) return;
    const ld = result.lane_design;
    if (!ld) {
        body.innerHTML = '<div class="fp-empty"><span class="material-icons-round">add_road</span><p>Şerit analizi verisi yok</p></div>';
        return;
    }

    const fs = ld.formula_steps;
    const los = ld.los_analysis;
    const params = ld.parameters;
    const cb = ld.cost_benefit;

    // LOS renkleri
    const losColors = { A:'#10b981', B:'#22d3ee', C:'#f59e0b', D:'#f97316', E:'#ef4444', F:'#dc2626' };
    const losColor = losColors[los.achieved_los] || '#888';
    const targetColor = losColors[los.target_los] || '#888';

    let html = '';

    // ── 1. BÜyük Özet Kartı ──
    html += `
        <div class="eng-summary-card" style="border-left:3px solid #8b5cf6">
            <div style="display:flex; align-items:center; gap:16px; flex-wrap:wrap">
                <div style="text-align:center; min-width:80px">
                    <div style="font-size:42px; font-weight:800; color:#8b5cf6; line-height:1">${ld.optimal_lanes}</div>
                    <div style="font-size:11px; color:var(--t3); margin-top:4px">ŞERİT</div>
                    <div style="font-size:10px; color:var(--t3)">${ld.is_divided ? 'Bölünmüş' : 'Bölünmemiş'}</div>
                </div>
                <div style="flex:1; min-width:200px">
                    <div style="display:flex; gap:12px; flex-wrap:wrap; margin-bottom:8px">
                        <span class="ep-stat-badge" style="background:${losColor}22; color:${losColor}; font-weight:700; padding:4px 10px; border-radius:8px; font-size:13px">
                            LOS ${los.achieved_los}
                        </span>
                        <span class="ep-stat-badge" style="background:var(--s1); padding:4px 10px; border-radius:8px; font-size:12px; color:var(--t2)">
                            v/c = ${los.vc_ratio}
                        </span>
                        <span class="ep-stat-badge" style="background:var(--s1); padding:4px 10px; border-radius:8px; font-size:12px; color:var(--t2)">
                            ${params.terrain_label} Arazi
                        </span>
                    </div>
                    <div style="font-size:12px; color:var(--t3); line-height:1.5">
                        ${los.target_met 
                            ? `<span style="color:#10b981">✓</span> Hedef LOS ${los.target_los} karşılanıyor` 
                            : `<span style="color:#ef4444">✗</span> Hedef LOS ${los.target_los} karşılanamıyor!`
                        }
                        &nbsp;·&nbsp; Yer: ${params.distance_km} km &nbsp;·&nbsp; Ağır Araç: %${params.heavy_vehicle_pct}
                    </div>
                </div>
            </div>
        </div>
    `;

    // ── 2. AADT Projeksiyonu ──
    html += `
        <div style="background:var(--s1); border-radius:10px; padding:12px 14px; margin-bottom:10px">
            <div style="font-size:12px; font-weight:600; color:var(--t2); margin-bottom:8px">
                <span class="material-icons-round" style="font-size:16px; vertical-align:-3px; color:#8b5cf6">trending_up</span>
                YOGT Projeksiyonu (${fs.projection_years} Yıl)
            </div>
            <div style="display:flex; align-items:center; gap:8px">
                <div style="text-align:center">
                    <div style="font-size:18px; font-weight:700; color:var(--t1)">${fs.aadt_current.toLocaleString('tr-TR')}</div>
                    <div style="font-size:10px; color:var(--t3)">Mevcut (araç/gün)</div>
                </div>
                <div style="flex:1; height:2px; background:linear-gradient(90deg, #8b5cf6, #ec4899); border-radius:2px; position:relative">
                    <span class="material-icons-round" style="position:absolute; top:-9px; right:-4px; font-size:18px; color:#ec4899">arrow_forward</span>
                </div>
                <div style="text-align:center">
                    <div style="font-size:18px; font-weight:700; color:#ec4899">${fs.aadt_projected.toLocaleString('tr-TR')}</div>
                    <div style="font-size:10px; color:var(--t3)">${fs.projection_years} Yıl Sonra</div>
                </div>
            </div>
            <div style="font-size:10px; color:var(--t3); margin-top:6px; text-align:center">
                Yıllık büyüme oranı: %${fs.growth_rate_pct}
            </div>
        </div>
    `;

    // ── 3. Formül Adımları Tablosu ──
    html += `
        <div style="background:var(--s1); border-radius:10px; padding:12px 14px; margin-bottom:10px">
            <div style="font-size:12px; font-weight:600; color:var(--t2); margin-bottom:10px">
                <span class="material-icons-round" style="font-size:16px; vertical-align:-3px; color:#8b5cf6">calculate</span>
                Formül: N = DDHV / (c<sub>i</sub> × f<sub>w</sub> × f<sub>HV</sub> × f<sub>p</sub>)
            </div>
            <table style="width:100%; font-size:11px; border-collapse:collapse">
                <tr style="border-bottom:1px solid var(--s2)">
                    <td style="padding:5px 0; color:var(--t3)">DHV = YOGT × K</td>
                    <td style="padding:5px 0; text-align:right; font-weight:600; color:var(--t1)">${fs.aadt_projected.toLocaleString('tr-TR')} × ${fs.K_factor} = <strong>${fs.DHV.toLocaleString('tr-TR')}</strong> araç/saat</td>
                </tr>
                <tr style="border-bottom:1px solid var(--s2)">
                    <td style="padding:5px 0; color:var(--t3)">DDHV = DHV × D</td>
                    <td style="padding:5px 0; text-align:right; font-weight:600; color:var(--t1)">${fs.DHV.toLocaleString('tr-TR')} × ${fs.D_factor} = <strong>${fs.DDHV.toLocaleString('tr-TR')}</strong> araç/saat</td>
                </tr>
                <tr style="border-bottom:1px solid var(--s2)">
                    <td style="padding:5px 0; color:var(--t3)">c<sub>i</sub> (İdeal Kapasite, LOS ${los.target_los})</td>
                    <td style="padding:5px 0; text-align:right; font-weight:600; color:var(--t1)"><strong>${fs.c_i}</strong> araç/saat/şerit</td>
                </tr>
                <tr style="border-bottom:1px solid var(--s2)">
                    <td style="padding:5px 0; color:var(--t3)">f<sub>w</sub> (Şerit Genişliği: ${params.lane_width_m}m)</td>
                    <td style="padding:5px 0; text-align:right; font-weight:600; color:var(--t1)">${fs.f_w}</td>
                </tr>
                <tr style="border-bottom:1px solid var(--s2)">
                    <td style="padding:5px 0; color:var(--t3)">f<sub>HV</sub> (Ağır Araç %${params.heavy_vehicle_pct}, PCE=${params.pce_value})</td>
                    <td style="padding:5px 0; text-align:right; font-weight:600; color:var(--t1)">${fs.f_HV}</td>
                </tr>
                <tr style="border-bottom:1px solid var(--s2)">
                    <td style="padding:5px 0; color:var(--t3)">f<sub>p</sub> (Sürücü Popülasyonu)</td>
                    <td style="padding:5px 0; text-align:right; font-weight:600; color:var(--t1)">${fs.f_p}</td>
                </tr>
                <tr style="background:rgba(139,92,246,0.08); border-radius:6px">
                    <td style="padding:8px 0; font-weight:700; color:#8b5cf6">N = DDHV / (c<sub>i</sub>×f<sub>w</sub>×f<sub>HV</sub>×f<sub>p</sub>)</td>
                    <td style="padding:8px 0; text-align:right; font-weight:800; font-size:14px; color:#8b5cf6">
                        ${fs.DDHV} / ${fs.effective_capacity} = <strong>${fs.N_raw}</strong>
                        → ⌈${fs.N_raw}⌉ = ${fs.N_directional} şerit/yön → <strong>${fs.N_total} şerit toplam</strong>
                    </td>
                </tr>
            </table>
        </div>
    `;

    // ── 4. Tırmanma Şeridi Önerileri ──
    if (ld.climbing_lanes && ld.climbing_lanes.length > 0) {
        html += `
            <div style="background:rgba(251,191,36,0.08); border-radius:10px; padding:12px 14px; margin-bottom:10px; border-left:3px solid #fbbf24">
                <div style="font-size:12px; font-weight:600; color:#f59e0b; margin-bottom:8px">
                    <span class="material-icons-round" style="font-size:16px; vertical-align:-3px">local_shipping</span>
                    Tırmanma Şeridi Önerileri (${ld.climbing_lanes.length} bölge)
                </div>
        `;
        ld.climbing_lanes.forEach(cl => {
            html += `
                <div style="background:var(--s1); border-radius:8px; padding:8px 12px; margin-bottom:6px; font-size:11px">
                    <div style="font-weight:600; color:var(--t1); margin-bottom:4px">
                        Km ${cl.start_km} – ${cl.end_km} &nbsp;·&nbsp; ${cl.length_m}m &nbsp;·&nbsp; Ort. %${cl.avg_grade_pct}
                    </div>
                    <div style="color:var(--t3)">${cl.reason}</div>
                </div>
            `;
        });
        html += '</div>';
    }

    // ── 5. Maliyet-Fayda Özeti ──
    if (cb) {
        const recColors = { standard:'#10b981', climbing_lane_alternative:'#f59e0b', consider_lower:'#3b82f6' };
        const recIcons = { standard:'check_circle', climbing_lane_alternative:'lightbulb', consider_lower:'savings' };
        html += `
            <div style="background:var(--s1); border-radius:10px; padding:12px 14px; margin-bottom:10px">
                <div style="font-size:12px; font-weight:600; color:var(--t2); margin-bottom:8px">
                    <span class="material-icons-round" style="font-size:16px; vertical-align:-3px; color:${recColors[cb.recommendation] || '#888'}">
                        ${recIcons[cb.recommendation] || 'info'}
                    </span>
                    Maliyet-Fayda Değerlendirmesi
                </div>
                <div style="font-size:11px; color:var(--t2); line-height:1.6">
                    ${cb.recommendation_text}
                </div>
                ${cb.estimated_extra_cost_mtl > 0 ? `
                    <div style="display:flex; gap:16px; margin-top:8px; font-size:11px; color:var(--t3)">
                        <span>Ek şerit maliyeti: <strong>${cb.estimated_extra_cost_mtl} M₺</strong></span>
                        ${cb.climbing_total_km > 0 ? `<span>Tırmanma şeridi alt.: <strong>${cb.climbing_lane_cost_mtl} M₺</strong></span>` : ''}
                    </div>
                ` : ''}
            </div>
        `;
    }

    // ── 6. Karar Gerekçesi ──
    if (ld.rationale) {
        html += `
            <div style="background:var(--s1); border-radius:10px; padding:12px 14px; margin-bottom:10px">
                <div style="font-size:12px; font-weight:600; color:var(--t2); margin-bottom:6px">
                    <span class="material-icons-round" style="font-size:16px; vertical-align:-3px; color:#8b5cf6">gavel</span>
                    Mühendislik Karar Gerekçesi
                </div>
                <div style="font-size:11px; color:var(--t3); line-height:1.6">${ld.rationale}</div>
            </div>
        `;
    }

    body.innerHTML = html;
}
