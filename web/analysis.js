/* GeoPath PRO — Floating Panel Renderers (Risk, Teknik, Maliyet) */

const LBL={slope:'Eğim',seismic:'Sismik',soil:'Zemin',hydrology:'Hidroloji',vegetation:'Bitki',settlement:'Yerleşim'};
const CLR={slope:'#f87171',seismic:'#a78bfa',soil:'#fbbf24',hydrology:'#60a5fa',vegetation:'#34d399',settlement:'#94a3b8'};

function renderAllPanels(result){
    renderReport(result);
    renderTech(result);
    renderCost(result);
    setupFilters();
}

// ═══ RISK RAPORU ═══
function renderReport(r){
    const body=document.getElementById('report-body');
    const rpt=r.risk_report,rt=r.route;
    if(!rpt||!rt){body.innerHTML='<div class="fp-empty"><span class="material-icons-round">error</span><p>Veri yok</p></div>';return}
    let h='';
    h+=`<div class="rpt-grade"><div class="grade-circle" style="background:${rpt.grade_color}">${rpt.grade}</div><div class="grade-info"><h3>Fizibilite: ${rpt.grade_label}</h3><p>Genel Risk: <strong>${rpt.overall_risk}/100</strong></p></div></div>`;
    h+=`<div class="stat-grid">
        <div class="sg-card"><span class="material-icons-round sg-card-ic">straighten</span><div><p class="sg-card-val">${rt.distance_km.toFixed(1)} km</p><p class="sg-card-lbl">Mesafe</p></div></div>
        <div class="sg-card"><span class="material-icons-round sg-card-ic">trending_up</span><div><p class="sg-card-val">%${rt.max_slope_pct}</p><p class="sg-card-lbl">Maks Eğim</p></div></div>
        <div class="sg-card"><span class="material-icons-round sg-card-ic">warning</span><div><p class="sg-card-val">${rt.risk_score}/100</p><p class="sg-card-lbl">Risk</p></div></div>
        <div class="sg-card"><span class="material-icons-round sg-card-ic">payments</span><div><p class="sg-card-val">${rt.cost_million_tl}M ₺</p><p class="sg-card-lbl">Maliyet</p></div></div>
    </div>`;

    h+=`<p class="sec-title"><span class="material-icons-round">shield</span>Risk Kategori Dökümü</p>`;
    h+=`<table class="risk-tbl" id="risk-table"><thead><tr><th>Kategori</th><th style="width:80px">Skor</th><th>Seviye</th></tr></thead><tbody>`;
    rpt.categories.forEach(c=>{
        const cls=c.level==='Düşük'?'low':c.level==='Orta'?'mid':'high';
        h+=`<tr data-filter="${c.name.toLowerCase()}"><td><strong>${c.name}</strong><br><span style="font-size:9px;color:var(--t3)">${c.desc}</span></td><td><div class="risk-bar"><div class="risk-bar-fill" style="width:${c.score}%;background:${CLR[c.key]||'#888'}"></div></div></td><td><span class="risk-lvl ${cls}">${c.level}</span></td></tr>`;
    });
    h+=`</tbody></table>`;

    h+=`<p class="sec-title"><span class="material-icons-round">donut_large</span>Risk Katmanlarının Payı</p>`;
    if(rt.layer_costs){for(const[k,d] of Object.entries(rt.layer_costs)){h+=`<div class="cb-row"><span class="cb-label">${LBL[k]||k}</span><div class="cb-track"><div class="cb-fill" style="width:${d.pct}%;background:${CLR[k]||'#888'}"></div></div><span class="cb-pct">${d.pct.toFixed(1)}%</span></div>`}}

    h+=`<div class="summary-box">${rpt.summary}</div>`;
    if(r.timestamp)h+=`<p class="ts-badge">📅 ${r.timestamp}</p>`;
    body.innerHTML=h;
}

// ═══ TEKNİK DETAY ═══
function renderTech(r){
    const body=document.getElementById('tech-body');
    const t=r.tech_data,rt=r.route;
    if(!t||!rt){body.innerHTML='<div class="fp-empty"><span class="material-icons-round">build</span><p>Veri yok</p></div>';return}
    let h='';
    h+=`<p class="sec-title"><span class="material-icons-round">terrain</span>Yükseklik İstatistikleri</p>`;
    h+=`<div class="tech-grid">
        <div class="tg"><p class="tg-val">${t.elevation.min}m</p><p class="tg-lbl">Minimum</p></div>
        <div class="tg"><p class="tg-val">${t.elevation.max}m</p><p class="tg-lbl">Maksimum</p></div>
        <div class="tg"><p class="tg-val">${t.elevation.avg}m</p><p class="tg-lbl">Ortalama</p></div>
        <div class="tg"><p class="tg-val">${t.elevation.range}m</p><p class="tg-lbl">Fark</p></div>
    </div>`;

    h+=`<div class="chart-wrap"><h4><span class="material-icons-round">show_chart</span>Yükseklik Profili</h4><canvas id="elev-chart" height="130"></canvas></div>`;

    h+=`<p class="sec-title"><span class="material-icons-round">landscape</span>Eğim Sınıflandırması</p>`;
    const sc=t.slope_classes;
    [{l:'Düz (<%5)',v:sc.flat,c:'#34d399'},{l:'Hafif (%5-12)',v:sc.gentle,c:'#a3e635'},{l:'Orta (%12-25)',v:sc.moderate,c:'#fbbf24'},{l:'Dik (%25-40)',v:sc.steep,c:'#f97316'},{l:'Çok Dik (>%40)',v:sc.extreme,c:'#f87171'}].forEach(s=>{
        h+=`<div class="slope-bar"><span class="slope-bar-lbl">${s.l}</span><div class="slope-bar-track"><div class="slope-bar-fill" style="width:${s.v}%;background:${s.c}"></div></div><span class="cb-pct">${s.v}%</span></div>`;
    });

    h+=`<div style="margin-top:12px"><div class="tg"><p class="tg-val">${t.terrain_score}/100</p><p class="tg-lbl">Arazi Zorluk Skoru</p></div></div>`;
    body.innerHTML=h;
    setTimeout(()=>drawElevChart(rt.elevation_profile,rt.dist_profile),60);
}

// ═══ MALİYET ═══
function renderCost(r){
    const body=document.getElementById('cost-body');
    const c=r.cost_data;
    if(!c){body.innerHTML='<div class="fp-empty"><span class="material-icons-round">payments</span><p>Veri yok</p></div>';return}
    let h='';
    h+=`<div class="cost-hl"><p class="big">${c.grand_total} Milyon ₺</p><p class="sub">Toplam Tahmini Maliyet · ${c.distance_km} km · ${c.per_km} M₺/km</p></div>`;
    h+=`<p class="sec-title"><span class="material-icons-round">receipt_long</span>Kalem Bazlı Döküm</p>`;
    h+=`<table class="cost-tbl" id="cost-table"><thead><tr><th>Kalem</th><th style="text-align:right">M₺/km</th><th style="text-align:right">Toplam</th></tr></thead><tbody>`;
    c.items.forEach(i=>{
        let encodedInfo = encodeURIComponent(i.info || '');
        let infoIcon = i.info ? `<span class="material-icons-round" onclick="showCostInfo(decodeURIComponent('${encodeURIComponent(i.name)}'), decodeURIComponent('${encodedInfo}'))" style="font-size:14px;color:#94a3b8;cursor:pointer;vertical-align:middle;margin-left:4px;transition:color 0.2s;" onmouseover="this.style.color='var(--blue)'" onmouseout="this.style.color='#94a3b8'">info</span>` : '';
        h+=`<tr data-filter="${i.name.toLowerCase()}"><td>${i.name}${infoIcon}</td><td style="text-align:right">${i.unit}</td><td style="text-align:right">${i.total} M₺</td></tr>`
    });
    h+=`<tr class="tot"><td>GENEL TOPLAM</td><td></td><td style="text-align:right">${c.grand_total} M₺</td></tr></tbody></table>`;
    body.innerHTML=h;
}

// ═══ FİLTRELEME ═══
function setupFilters(){
    const fRisk=document.getElementById('filter-risk');
    const fCost=document.getElementById('filter-cost');
    if(fRisk)fRisk.oninput=()=>filterTable('risk-table',fRisk.value);
    if(fCost)fCost.oninput=()=>filterTable('cost-table',fCost.value);
}
function filterTable(tableId,query){
    const tbl=document.getElementById(tableId);if(!tbl)return;
    const q=query.toLowerCase().trim();
    tbl.querySelectorAll('tbody tr').forEach(tr=>{
        if(tr.classList.contains('tot')){tr.style.display='';return}
        const f=tr.dataset.filter||'';
        tr.style.display=!q||f.includes(q)?'':'none';
    });
}

// ═══ CANVAS: YÜKSEKLİK PROFİLİ ═══
function drawElevChart(elev,dist){
    const cv=document.getElementById('elev-chart');
    if(!cv||!elev||elev.length<2)return;
    const ctx=cv.getContext('2d');
    const dpr=window.devicePixelRatio||1;
    const rect=cv.getBoundingClientRect();
    cv.width=rect.width*dpr;cv.height=130*dpr;cv.style.height='130px';ctx.scale(dpr,dpr);
    const W=rect.width,H=130,pT=10,pB=24,pL=34,pR=6,cW=W-pL-pR,cH=H-pT-pB;
    ctx.clearRect(0,0,W,H);
    const mn=Math.min(...elev),mx=Math.max(...elev),rn=mx-mn||1,mD=dist[dist.length-1]||1;
    const isDk=document.body.classList.contains('dark-theme');
    ctx.strokeStyle=isDk?'rgba(255,255,255,.06)':'rgba(0,0,0,.05)';ctx.lineWidth=1;
    for(let i=0;i<=4;i++){const y=pT+(cH/4)*i;ctx.beginPath();ctx.moveTo(pL,y);ctx.lineTo(W-pR,y);ctx.stroke()}
    const pts=[];ctx.beginPath();
    for(let i=0;i<elev.length;i++){const x=pL+(dist[i]/mD)*cW,y=pT+cH-((elev[i]-mn)/rn)*cH;pts.push({x,y});i===0?ctx.moveTo(x,y):ctx.lineTo(x,y)}
    ctx.strokeStyle='#0ea5e9';ctx.lineWidth=2;ctx.lineJoin='round';ctx.stroke();
    ctx.lineTo(pts[pts.length-1].x,pT+cH);ctx.lineTo(pts[0].x,pT+cH);ctx.closePath();
    const g=ctx.createLinearGradient(0,pT,0,pT+cH);g.addColorStop(0,'rgba(14,165,233,.18)');g.addColorStop(1,'rgba(14,165,233,.01)');ctx.fillStyle=g;ctx.fill();
    ctx.fillStyle=isDk?'#6a6a8e':'#8a8aaa';ctx.font='9px Inter';
    ctx.textAlign='right';for(let i=0;i<=4;i++)ctx.fillText(Math.round(mn+(rn/4)*(4-i))+'m',pL-4,pT+(cH/4)*i+3);
    ctx.textAlign='center';for(let i=0;i<=4;i++)ctx.fillText((mD/4*i).toFixed(1)+'km',pL+(cW/4)*i,H-6);
}

// ═══ MALİYET BİLGİ MODALI ═══
window.showCostInfo = function(name, info) {
    let overlay = document.getElementById('cost-info-modal');
    if(!overlay) {
        overlay = document.createElement('div');
        overlay.id = 'cost-info-modal';
        overlay.className = 'geo-modal-overlay';
        overlay.innerHTML = `
            <div class="geo-modal" style="max-width: 420px; padding: 24px;">
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:16px;">
                    <div style="display:flex; align-items:center; gap:8px;">
                        <span class="material-icons-round" style="color:var(--blue);">info</span>
                        <h3 id="cim-title" style="margin:0; font-size:16px; color:var(--text); font-weight:700;"></h3>
                    </div>
                    <button onclick="document.getElementById('cost-info-modal').style.display='none'" style="background:none; border:none; color:var(--text-light); cursor:pointer; padding:4px;"><span class="material-icons-round">close</span></button>
                </div>
                <p id="cim-desc" style="color:var(--text-light); font-size:14px; line-height:1.6; margin:0;"></p>
            </div>
        `;
        document.body.appendChild(overlay);
        // click outside to close
        overlay.addEventListener('click', e => {
            if(e.target === overlay) overlay.style.display='none';
        });
    }
    document.getElementById('cim-title').textContent = name;
    document.getElementById('cim-desc').textContent = info;
    overlay.style.display = 'flex';
};

document.getElementById('settings-theme-btn')?.addEventListener('click', () => {
    const r = window._lastAnalysisResult;
    if (r) setTimeout(() => drawElevChart(r.route.elevation_profile, r.route.dist_profile), 50);
});
