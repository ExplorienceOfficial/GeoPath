/* ═══════════════════════════════════════════════════════════════════════
   GeoPath PRO — KGM Dijital İkiz Dashboard Renderer
   Standart Kontrol · ÜYS · YDMA · Sanat Yapıları · Güvenlik · Kış Ops
   ═══════════════════════════════════════════════════════════════════════ */

function renderKGMPanels(result) {
    renderCompliancePanel(result);
    renderUYSPanel(result);
    renderLCCAPanel(result);
    renderSafetyPanel(result);
    renderWinterPanel(result);
}

// ═══════════════════════════════════════════
// KGM 2022 STANDART UYUMLULUK
// ═══════════════════════════════════════════
function renderCompliancePanel(result) {
    const body = document.getElementById('compliance-body');
    if (!body) return;
    const c = result.kgm_compliance;
    if (!c || !c.grade) {
        body.innerHTML = '<div class="fp-empty"><span class="material-icons-round">gavel</span><p>Standart kontrol verisi yok</p></div>';
        return;
    }
    let html = `
        <div class="kgm-grade-card" style="border-left:4px solid ${c.grade.color}">
            <div class="kgm-grade-row">
                <span style="font-size:32px">${c.grade.icon}</span>
                <div>
                    <div class="kgm-grade-label" style="color:${c.grade.color}">${c.grade.label}</div>
                    <div class="kgm-grade-score">${c.compliance_score}/100 Uyumluluk</div>
                </div>
            </div>
            <div class="kgm-class-info">
                <span class="material-icons-round" style="font-size:14px">info</span>
                ${c.road_class_info?.label || ''} · ${c.road_class_info?.design_speed || ''}
            </div>
        </div>
    `;

    // İhlaller
    if (c.violations && c.violations.length > 0) {
        html += '<div class="kgm-section-title" style="color:#ef4444"><span class="material-icons-round">error</span> İhlaller</div>';
        c.violations.forEach(v => {
            html += `
                <div class="kgm-check-card kgm-violation">
                    <div class="kgm-check-head">
                        <span>${v.icon || '🚫'}</span>
                        <strong>${v.title}</strong>
                        <span class="kgm-code">${v.code}</span>
                    </div>
                    <div class="kgm-check-std">${v.standard}</div>
                    <div class="kgm-check-val">Ölçülen: <strong>${v.measured}</strong></div>
                    <div class="kgm-check-detail">${v.detail}</div>
                    <div class="kgm-check-rec"><span class="material-icons-round" style="font-size:12px">lightbulb</span> ${v.recommendation}</div>
                </div>
            `;
        });
    }

    // Uyarılar
    if (c.warnings && c.warnings.length > 0) {
        html += '<div class="kgm-section-title" style="color:#f59e0b"><span class="material-icons-round">warning</span> Uyarılar</div>';
        c.warnings.forEach(w => {
            html += `
                <div class="kgm-check-card kgm-warning">
                    <div class="kgm-check-head"><span>${w.icon || '⚠️'}</span><strong>${w.title}</strong></div>
                    <div class="kgm-check-std">${w.standard}</div>
                    <div class="kgm-check-detail">${w.detail}</div>
                </div>
            `;
        });
    }

    // Geçenler
    if (c.passed && c.passed.length > 0) {
        html += '<div class="kgm-section-title" style="color:#10b981"><span class="material-icons-round">check_circle</span> Geçen Kontroller</div>';
        c.passed.forEach(p => {
            html += `<div class="kgm-check-card kgm-passed"><strong>${p.title}</strong> — ${p.detail}</div>`;
        });
    }

    body.innerHTML = html;
}

// ═══════════════════════════════════════════
// ÜYS — Homojen Kesimler
// ═══════════════════════════════════════════
function renderUYSPanel(result) {
    const body = document.getElementById('uys-body');
    if (!body) return;
    const sections = result.uys_sections;
    if (!sections || sections.length === 0) {
        body.innerHTML = '<div class="fp-empty"><span class="material-icons-round">view_timeline</span><p>ÜYS verisi yok</p></div>';
        return;
    }

    let html = `<div class="kgm-section-title"><span class="material-icons-round">view_timeline</span> Homojen Kesimler (${sections.length} adet)</div>`;
    html += '<div class="uys-grid">';
    sections.forEach(s => {
        const ic = s.iri_class || {};
        html += `
            <div class="uys-section-card" style="border-left:3px solid ${ic.color || '#888'}">
                <div class="uys-sec-head">
                    <strong>Kesim ${s.id}</strong>
                    <span style="color:${ic.color}">${ic.icon || ''} ${ic.level || ''}</span>
                </div>
                <div class="uys-sec-meta">
                    <span>KM ${s.km_start}—${s.km_end}</span>
                    <span>IRI (${s.horizon_years || 10}. yıl): ${s.iri_estimate} m/km</span>
                    <span>Risk: ${s.risk_score}</span>
                </div>
            </div>
        `;
    });
    html += '</div>';
    const p = result.pavement;
    if (p) html += `<div class="kgm-section-title"><span class="material-icons-round">layers</span> Üstyapı Tasarımı (AASHTO 93)</div>
        <div class="kgm-check-card">SN gerekli <strong>${p.sn_required}</strong>, sağlanan <strong>${p.sn_provided}</strong> ·
        ${p.esal_millions} milyon ESAL / 20 yıl · CBR %${p.cbr} (tahmin)
        ${p.layers.map(l => `<div style="display:flex;justify-content:space-between;border-left:10px solid ${l.color};padding:3px 8px;margin-top:3px"><span>${l.name}</span><strong>${l.thickness_cm} cm</strong></div>`).join('')}</div>`;
    body.innerHTML = html;
}

// ═══════════════════════════════════════════
// YDMA — Yaşam Döngü Maliyet Analizi
// ═══════════════════════════════════════════
function renderLCCAPanel(result) {
    const body = document.getElementById('lcca-body');
    if (!body) return;
    const lcca = result.lcca;
    const budget = result.budget;
    if (!lcca || !lcca.npv_million_tl) {
        body.innerHTML = '<div class="fp-empty"><span class="material-icons-round">trending_up</span><p>YDMA verisi yok</p></div>';
        return;
    }

    let html = `
        <div class="eng-summary-card" style="border-left:3px solid #8b5cf6">
            <div class="eng-big-stat">
                <span class="material-icons-round" style="color:#8b5cf6;font-size:28px">account_balance</span>
                <div>
                    <div class="eng-big-val">${lcca.npv_million_tl} M₺</div>
                    <div class="eng-big-lbl">İdare maliyeti, bugünkü değer (${lcca.analysis_period_years} yıl · %${lcca.discount_rate_pct} iskonto)</div>
                </div>
            </div>
            <div class="eng-meta-row">
                <span>Yıllık Eşdeğer: <strong>${lcca.eac_million_tl} M₺</strong></span>
                <span>İlk Yatırım: <strong>${lcca.initial_cost_million_tl} M₺</strong></span>
                <span>Kullanıcı maliyeti: <strong>${lcca.user_cost_npv_million_tl} M₺</strong></span>
            </div>
        </div>
    `;

    // Senaryo karşılaştırma
    if (lcca.scenarios && lcca.scenarios.length > 0) {
        html += '<div class="kgm-section-title"><span class="material-icons-round">compare</span> What-if Senaryoları</div>';
        lcca.scenarios.forEach(s => {
            html += `
                <div class="kgm-check-card" style="border-left:3px solid ${s.name.includes('Erken') ? '#10b981' : s.name.includes('Ertelen') ? '#ef4444' : '#f59e0b'}">
                    <div class="kgm-check-head">
                        <span>${s.icon}</span>
                        <strong>${s.name}</strong>
                        <span class="eng-badge" style="background:#8b5cf615;color:#8b5cf6">${s.npv_million_tl} M₺</span>
                    </div>
                    <div class="kgm-check-detail">${s.description}</div>
                    ${s.savings_vs_deferred > 0 ? `<div class="kgm-check-rec" style="color:#10b981">💰 Ertelenmiş bakıma göre ${s.savings_vs_deferred} M₺ tasarruf</div>` : ''}
                </div>
            `;
        });
    }

    // Bütçe etkisi
    if (budget && budget.budget_impact_pct) {
        html += `
            <div class="eng-summary-card" style="border-left:3px solid #06b6d4;margin-top:10px">
                <div class="kgm-check-head">
                    <span class="material-icons-round" style="color:#06b6d4;font-size:16px">pie_chart</span>
                    <strong>KGM ${budget.year} Bütçe Etkisi</strong>
                </div>
                <div class="kgm-check-detail">
                    Toplam bütçenin %${budget.budget_impact_pct}'i · 
                    Bakım bütçesinin %${budget.maintenance_impact_pct}'i
                </div>
            </div>
        `;
    }

    body.innerHTML = html;
}

// ═══════════════════════════════════════════
// TRAFİK GÜVENLİĞİ — KKNO
// ═══════════════════════════════════════════
function renderSafetyPanel(result) {
    const body = document.getElementById('safety-body');
    if (!body) return;
    const s = result.safety;
    const av = result.avalanche;
    if (!s) {
        body.innerHTML = '<div class="fp-empty"><span class="material-icons-round">shield</span><p>Güvenlik verisi yok</p></div>';
        return;
    }

    const safetyScore = Math.max(0, 100 - (s.risk_score || 0));
    const safetyColor = safetyScore >= 70 ? '#10b981' : safetyScore >= 40 ? '#f59e0b' : '#ef4444';

    let html = `
        <div class="eng-summary-card" style="border-left:3px solid ${safetyColor}">
            <div class="eng-big-stat">
                <span class="material-icons-round" style="color:${safetyColor};font-size:28px">shield</span>
                <div>
                    <div class="eng-big-val">${safetyScore}/100 <span style="font-size:12px;color:var(--t3)">Güvenlik Skoru</span></div>
                    <div class="eng-big-lbl">${s.total_hotspots || 0} potansiyel kara nokta · ${s.rumble_strip_locations || 0} sarsma bandı önerisi</div>
                </div>
            </div>
        </div>
    `;

    // Kaza kara noktaları
    if (s.hotspots && s.hotspots.length > 0) {
        html += '<div class="kgm-section-title" style="color:#ef4444"><span class="material-icons-round">warning</span> Kaza Kara Noktaları</div>';
        s.hotspots.slice(0, 6).forEach(h => {
            html += `
                <div class="kgm-check-card" style="border-left:3px solid ${h.color}">
                    <div class="kgm-check-head">
                        <span>📍</span>
                        <strong>KM ${h.km}</strong>
                        <span class="eng-badge" style="background:${h.color}15;color:${h.color}">Risk: ${h.risk_score}</span>
                    </div>
                    <div class="kgm-check-detail">${h.factors.join(' · ')}</div>
                    <div class="kgm-check-rec"><span class="material-icons-round" style="font-size:12px">lightbulb</span> ${h.recommendation}</div>
                </div>
            `;
        });
    }

    // Kaçış rampaları
    if (s.escape_ramp_suggestions && s.escape_ramp_suggestions.length > 0) {
        html += '<div class="kgm-section-title" style="color:#f97316"><span class="material-icons-round">emergency</span> Kaçış Rampası Önerileri</div>';
        s.escape_ramp_suggestions.forEach(r => {
            html += `<div class="kgm-check-card kgm-passed">🚧 <strong>KM ${r.km}</strong> — ${r.reason}</div>`;
        });
    }

    // Çığ bölgeleri
    if (av && av.zones && av.zones.length > 0) {
        html += `<div class="kgm-section-title" style="color:#3b82f6"><span class="material-icons-round">ac_unit</span> Çığ Risk Bölgeleri (${av.total_zones})</div>`;
        av.zones.slice(0, 5).forEach(z => {
            html += `
                <div class="kgm-check-card" style="border-left:3px solid ${z.color}">
                    <span style="font-size:14px">${z.label}</span> · KM ${z.km} · ${z.elevation_m}m · ${z.action}
                </div>
            `;
        });
    }

    body.innerHTML = html;
}

// ═══════════════════════════════════════════
// KIŞ OPERASYONLARI
// ═══════════════════════════════════════════
function renderWinterPanel(result) {
    const body = document.getElementById('winter-body');
    if (!body) return;
    const w = result.winter_ops;
    if (!w || !w.salt_tons) {
        body.innerHTML = '<div class="fp-empty"><span class="material-icons-round">ac_unit</span><p>Kış operasyon verisi yok</p></div>';
        return;
    }

    body.innerHTML = `
        <div class="eng-summary-card" style="border-left:3px solid #06b6d4">
            <div class="eng-big-stat">
                <span style="font-size:28px">❄️</span>
                <div>
                    <div class="eng-big-val">${w.total_cost_million_tl} M₺</div>
                    <div class="eng-big-lbl">Sezonluk Karla Mücadele Maliyeti</div>
                </div>
            </div>
            <div class="eng-meta-row">
                <span>Tuz: <strong>${w.salt_tons} ton</strong></span>
                <span>Solüsyon: <strong>${w.brine_m3} m³</strong></span>
                <span>Operasyon: <strong>${w.season_operations}×</strong></span>
            </div>
        </div>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-top:8px">
            <div class="uys-section-card"><strong>Ekipman</strong><br>${w.equipment_cost} M₺</div>
            <div class="uys-section-card"><strong>İşçilik</strong><br>${w.labor_cost} M₺</div>
            <div class="uys-section-card"><strong>Yakıt</strong><br>${w.fuel_cost} M₺</div>
            <div class="uys-section-card"><strong>Tuz</strong><br>${w.salt_cost} M₺</div>
        </div>
    `;
}
