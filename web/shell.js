/* GeoPath PRO — Kabuk davranışı: seçenek kartları, tek çekmece, planlama yardımcıları */
(function () {
    const $ = id => document.getElementById(id);
    const nf = (v, d = 0) => v == null ? '—' : Number(v).toLocaleString('tr-TR', { maximumFractionDigits: d });
    const root = document.documentElement;

    // ── Tek çekmece: bir rapor açılınca diğeri kapanır ──
    const drawers = [...document.querySelectorAll('.fp'), $('critical-panel')];
    const isOpen = d => d.id === 'critical-panel' ? !d.classList.contains('hidden') : d.classList.contains('open');
    const button = d => d.id === 'critical-panel' ? $('critical-btn') : document.querySelector(`.ib-btn[data-fp="${d.id}"]`);
    const close = d => d.id === 'critical-panel' ? d.classList.add('hidden') : d.classList.remove('open');
    let current = null;
    function sync() {
        const open = drawers.filter(isOpen);
        const next = open.find(d => d !== current) || open[0] || null;
        open.filter(d => d !== next).forEach(close);
        current = next;
        drawers.forEach(d => button(d)?.classList.toggle('active', d === next));
        root.style.setProperty('--drawer', next ? next.offsetWidth + 'px' : '0px');
    }
    const watch = new MutationObserver(sync);
    drawers.forEach(d => watch.observe(d, { attributes: true, attributeFilter: ['class'] }));
    document.addEventListener('keydown', e => { if (e.key === 'Escape' && current) close(current); });

    // ── Planlama ──
    const hint = () => {
        const w = waypoints.some(x => !x.coords);
        $('pl-hint').textContent = !startCoords ? 'Adres yazın, koordinat yapıştırın veya haritaya tıklayın.'
            : !endCoords ? 'Şimdi bitiş noktasını seçin.'
                : w ? 'Konumu seçilmemiş duraklar analize katılmaz.' : 'Hazır. Noktaları değiştirmek için işaretçiye tıklayın.';
    };
    const baseReady = window.checkReady;
    window.checkReady = function () { baseReady(); hint(); };
    $('swap-btn').addEventListener('click', () => {
        const [a, b, ta, tb] = [startCoords, endCoords, inpS.value, inpE.value];
        if (!a && !b) return;
        [startMarker, endMarker].forEach(m => m && map.removeLayer(m));
        startMarker = endMarker = startCoords = endCoords = null;
        inpS.value = tb; inpE.value = ta;
        if (b) setStart(b);
        if (a) setEnd(a);
        waypoints.reverse(); rebuildWaypointMarkers(); renderWaypointList();
        fitPlan();
    });
    function fitPlan() {
        const p = [startCoords, ...waypoints.map(w => w.coords), endCoords].filter(Boolean);
        if (p.length > 1) map.flyToBounds(L.latLngBounds(p.map(c => [c.lat, c.lng])), { padding: [70, 70], duration: .7 });
    }
    window.fitPlan = fitPlan;
    $('fit-route').addEventListener('click', () => {
        const r = window.GEO.data;
        if (r) map.flyToBounds(L.latLngBounds(r.route.coords), { padding: [50, 50], duration: .7 }); else fitPlan();
    });
    $('open-detailed').addEventListener('click', () => {
        if (!startCoords || !endCoords) { toast('Önce başlangıç ve bitiş noktalarını seçin', 'err'); return; }
        damodeModal.classList.remove('hidden');
    });

    // ── Sonuç özeti ──
    /** Güzergâhın dizilişi: [tür, uzunluk payı] — boykesitteki gerçek sıra */
    function strip(profile) {
        const out = [];
        (profile || []).forEach((p, i) => {
            if (!i) return;
            const k = p.structure === 'tunnel' ? 'tn' : p.structure === 'bridge' ? 'br' : p.existing ? 'ex' : 'nw';
            const d = p.km - profile[i - 1].km, last = out[out.length - 1];
            if (last && last[0] === k) last[1] += d; else out.push([k, d]);
        });
        return out.map(([k, d]) => `<u class="${k}" style="flex:${d.toFixed(3)}"></u>`).join('');
    }
    function facts(o) {
        const f = [`%${nf(o.road_usage_ratio * 100)} mevcut yol`];
        f.push(o.structure_km >= .05 ? `${nf(o.structure_km, 1)} km tünel/köprü` : 'yeni tünel ve köprü yok');
        return f.join(', ');
    }
    window.renderSummary = function (r) {
        const R = r.route, opts = r.strategy?.options || [];
        const active = { mode: r.strategy_mode, label: r.mode_label, bar: strip(r.elevation_profile), ...R };
        const all = [active, ...(r.alternatives || []).map(a => ({ ...a, bar: `<u class="ex" style="flex:${a.road_usage_ratio}"></u><u style="flex:${Math.max(0, 1 - a.road_usage_ratio - a.structure_km / a.distance_km)}"></u><u class="tn" style="flex:${a.structure_km / a.distance_km}"></u>` }))];
        const order = opts.map(o => o.mode);
        all.sort((a, b) => order.indexOf(a.mode) - order.indexOf(b.mode));
        const best = r.strategy?.recommended_mode;
        const cards = all.map(o => `<button class="op${o === active ? ' on' : ''}" data-mode="${esc(o.mode)}" ${o === active ? 'aria-pressed="true"' : ''}>
            <span class="op-h">${esc(o.label || 'Güzergâh')}<i></i>${o.mode === best ? '<span class="op-tag">Önerilen</span>' : ''}</span>
            <span class="op-n"><b>${nf(o.cost_million_tl)}<small>M₺</small></b><span>${nf(o.distance_km, 1)} km</span><span>en çok %${nf(o.max_slope_pct, 1)} eğim</span></span>
            <span class="op-bar">${o.bar}</span><span class="op-f" style="display:block">${facts(o)}</span></button>`).join('');
        const q = r.quality_gate || {}, H = r.horizontal_alignment, months = r.construction?.total_months;
        const tun = r.structures.filter(s => s.type === 'tunnel' && !s.existing).reduce((a, s) => a + s.length_m, 0);
        const kpi = [[`${nf(R.on_road_km, 1)} km`, 'mevcut yol'], [`${nf(R.off_road_km, 1)} km`, 'yeni yol'], [tun ? `${nf(tun)} m` : 'Yok', 'yeni tünel'],
            [`${r.design_speed} km/sa`, 'tasarım hızı'], [`${R.risk_score}/100`, 'risk'], months ? [`${nf(months)} ay`, 'inşaat'] : [H.min_radius ? `${nf(H.min_radius)} m` : '—', 'en dar kurp']];
        const warn = [...(q.blockers || []).map(x => ['crit', x]), ...(q.majors || []).map(x => ['', x]), ...(H.feasibility?.warnings || []).filter(x => x.code === 'HC-EXIST').map(x => ['', x]),
            ...(r.vertical_alignment.feasibility?.warnings || []).filter(x => x.code === 'VC-TUNNEL').map(x => ['', x])];
        const seen = new Set();
        const list = warn.filter(([, w]) => !seen.has(w.title) && seen.add(w.title)).slice(0, 4);
        $('res-summary').innerHTML = `<div class="rs-title"><h2>${all.length > 1 ? 'Güzergâh seçenekleri' : esc(r.mode_label || 'Güzergâh')}</h2><span>${esc(r.road_class_label || '')}</span></div>${cards}
            <div class="rs-kpi">${kpi.map(([v, l]) => `<div><b>${v}</b><span>${l}</span></div>`).join('')}</div>
            ${list.length ? `<ul class="rs-warn">${list.map(([c, w]) => `<li class="${c}"><span class="material-icons-round">${c ? 'error' : 'warning'}</span>${esc(w.title)}</li>`).join('')}</ul>` : ''}`;
        $('res-summary').querySelectorAll('.op:not(.on)').forEach(b => b.addEventListener('click', () => choose(b.dataset.mode)));
        $('results').classList.remove('hidden');
        $('map-legend').classList.remove('hidden');
    };
    let busy = false;
    async function choose(mode) {
        if (busy) return;
        busy = true;
        const b = document.querySelector(`.op[data-mode="${mode}"]`);
        b?.setAttribute('aria-busy', 'true');
        try {
            const r = await eel.select_alternative(mode)();
            if (r.status !== 'success') toast(r.error || 'Seçenek açılamadı', 'err', 6000);
            else renderResult(r, { fly: false });
        } catch (e) { console.error(e); toast('Bağlantı hatası', 'err'); }
        b?.removeAttribute('aria-busy');
        busy = false;
    }
    window.chooseAlternative = choose;
    $('clear-btn').addEventListener('click', () => {
        $('results').classList.add('hidden'); $('map-legend').classList.add('hidden'); $('res-summary').innerHTML = ''; hint();
    });

    // Panel veya boykesit boyutu değişince harita yeniden ölçülür
    new ResizeObserver(() => map.invalidateSize({ animate: false })).observe($('map'));

    // ── Tema tercihi saklanır ──
    const saved = localStorage.getItem('geopath_theme');
    if (saved && !document.body.classList.contains(saved)) $('settings-theme-btn').click();
    $('settings-theme-btn').addEventListener('click', () => localStorage.setItem('geopath_theme',
        document.body.classList.contains('dark-theme') ? 'dark-theme' : 'light-theme'));
    hint();
})();
