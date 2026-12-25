/**
 * GeoPath PRO — Boykesit paftası
 * Üstte arazi ve kırmızı kot; altta boykesit paftasındaki gibi eğim bandı (some noktaları arasında
 * sabit eğim) ve yatay kurp bandı. Tekerlek yakınlaştırır, sürükleme kaydırır.
 */
(function () {
    'use strict';
    const $ = id => document.getElementById(id);
    const panel = $('elev-profile'), canvas = $('ep-canvas'), tip = $('ep-tooltip'), stats = $('ep-stats');
    if (!canvas || !panel) return;
    const ctx = canvas.getContext('2d'), root = document.documentElement;
    const nf = (v, d = 0) => Number(v).toLocaleString('tr-TR', { minimumFractionDigits: d, maximumFractionDigits: d });
    const PAD = { l: 58, r: 18, t: 14 }, BAND = 24, BAND2 = 20, AXIS = 20;
    let P = [], segs = [], curves = [], view = [0, 1], hover = null, marker = null, drag = null;
    let height = Math.max(190, Math.min(+localStorage.getItem('geopath_profile_h') || 270, innerHeight * .6));

    const setH = h => root.style.setProperty('--prof', h + 'px');
    window.showElevationProfile = function (data) {
        if (!data || data.length < 2) return;
        const r = window.GEO?.data || {};
        P = data; hover = null;
        view = [P[0].km, P[P.length - 1].km];
        segs = gradeSegments(r.vertical_alignment?.vertical_curves);
        curves = r.horizontal_alignment?.curves || [];
        panel.classList.remove('hidden');
        document.body.classList.add('profile-open');
        setH(height);
        renderStats(r);
        requestAnimationFrame(draw);
    };
    window.hideElevationProfile = function () {
        panel.classList.add('hidden');
        document.body.classList.remove('profile-open');
        setH(0);
        clearMarker();
    };
    $('ep-close').addEventListener('click', window.hideElevationProfile);
    $('pf-reset').addEventListener('click', () => { if (P.length) { view = [P[0].km, P[P.length - 1].km]; draw(); } });

    /** Some noktaları (PVI) arasındaki sabit eğimli kesimler. Kısa ve yakın eğimliler birleştirilir. */
    function gradeSegments(vc) {
        const end = P[P.length - 1].km, at = km => interp('road_elev', km);
        const cut = [P[0].km, ...(vc || []).map(c => c.station_m / 1000).filter(k => k > .02 && k < end - .02), end];
        const raw = [];
        for (let i = 1; i < cut.length; i++) {
            const a = cut[i - 1], b = cut[i];
            if (b - a < 1e-4) continue;
            const g = (at(b) - at(a)) / ((b - a) * 10), last = raw[raw.length - 1];
            if (last && (Math.abs(last.g - g) < .3 || b - a < .04)) {
                last.b = b; last.g = (at(b) - at(last.a)) / ((b - last.a) * 10);
            } else raw.push({ a, b, g });
        }
        return raw;
    }
    function index(km) {
        let lo = 0, hi = P.length - 1;
        while (hi - lo > 1) { const m = (lo + hi) >> 1; if (P[m].km <= km) lo = m; else hi = m; }
        return lo;
    }
    function interp(key, km) {
        const i = index(km), a = P[i], b = P[i + 1] || a, t = b.km > a.km ? Math.min(1, Math.max(0, (km - a.km) / (b.km - a.km))) : 0;
        return a[key] + (b[key] - a[key]) * t;
    }
    function runs(test) {
        const out = [];
        P.forEach((p, i) => {
            if (!test(p)) return;
            const last = out[out.length - 1];
            if (last && last[1] === i - 1) last[1] = i; else out.push([i, i]);
        });
        return out;
    }
    function renderStats(r) {
        const V = r.vertical_alignment || {}, cf = V.cut_fill || {};
        const lim = V.grade_limit_pct, s = [];
        s.push(`en büyük eğim <b>%${nf(V.max_grade_pct ?? 0, 1)}</b>${lim ? ` (sınır %${nf(lim, 1)})` : ''}`);
        if (V.tunnel_max_grade_pct) s.push(`tünelde <b>%${nf(V.tunnel_max_grade_pct, 1)}</b> (sınır %${nf(V.tunnel_grade_limit_pct, 1)})`);
        if (cf.total_cut_m3 != null) s.push(`yarma <b>${nf(cf.total_cut_m3)} m³</b>`, `dolgu <b>${nf(cf.total_fill_m3)} m³</b>`);
        if (r.route) s.push(`tırmanma <b>${nf(r.route.total_ascent_m)} m</b>`);
        stats.innerHTML = s.map(x => `<span>${x}</span>`).join('');
    }

    let G = null;   // son çizimin geometrisi
    function draw() {
        if (!P.length || panel.classList.contains('hidden')) return;
        const box = canvas.parentElement.getBoundingClientRect(), dpr = devicePixelRatio || 1;
        const W = box.width, H = box.height;
        if (W < 50 || H < 80) return;
        canvas.width = W * dpr; canvas.height = H * dpr;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        const css = getComputedStyle(document.body), C = k => css.getPropertyValue('--' + k).trim();
        const [k0, k1] = view, pw = W - PAD.l - PAD.r, bottom = H - AXIS - BAND2 - BAND - 6, ph = bottom - PAD.t;
        const X = km => PAD.l + (km - k0) / (k1 - k0) * pw;
        const vis = P.filter(p => p.km >= k0 - .05 && p.km <= k1 + .05);
        let lo = Infinity, hi = -Infinity;
        vis.forEach(p => { lo = Math.min(lo, p.elev, p.road_elev); hi = Math.max(hi, p.elev, p.road_elev); });
        const m = Math.max((hi - lo) * .1, 6); lo -= m; hi += m;
        const Y = e => PAD.t + (hi - e) / (hi - lo) * ph;
        G = { X, Y, k0, k1, pw, bottom, W, H };
        ctx.clearRect(0, 0, W, H);
        ctx.font = '11.5px Inter, system-ui, sans-serif';
        ctx.lineJoin = 'round';

        // Izgara ve eksenler
        ctx.strokeStyle = C('brd'); ctx.fillStyle = C('t3'); ctx.lineWidth = 1; ctx.textAlign = 'right'; ctx.textBaseline = 'middle';
        nice(lo, hi, Math.max(3, ph / 38)).forEach(e => { line(PAD.l, Y(e), W - PAD.r, Y(e), .55); ctx.fillText(nf(e) + ' m', PAD.l - 8, Y(e)); });
        ctx.textAlign = 'center';
        const ks = nice(k0, k1, Math.max(4, pw / 110)), dec = ks.length > 1 && ks[1] - ks[0] < 1 ? (ks[1] - ks[0] < .1 ? 2 : 1) : 0;
        ks.forEach(k => { line(X(k), PAD.t, X(k), bottom, .55); ctx.fillText(nf(k, dec) + ' km', X(k), H - AXIS / 2); });

        ctx.save();
        ctx.beginPath(); ctx.rect(PAD.l, 0, pw, H - AXIS); ctx.clip();
        // Zemin gövdesi
        const path = (key, from = 0, to = P.length - 1) => { for (let i = from; i <= to; i++) ctx[i === from ? 'moveTo' : 'lineTo'](X(P[i].km), Y(P[i][key])); };
        ctx.beginPath(); path('elev'); ctx.lineTo(X(P[P.length - 1].km), bottom); ctx.lineTo(X(P[0].km), bottom); ctx.closePath();
        ctx.fillStyle = C('grd2'); ctx.globalAlpha = .75; ctx.fill(); ctx.globalAlpha = 1;
        // Yarma ve dolgu alanları (yapı içi hariç)
        for (const [cut, col] of [[true, C('red')], [false, C('grn')]]) {
            ctx.fillStyle = col; ctx.globalAlpha = .38;
            runs(p => !p.structure && (cut ? p.elev - p.road_elev > .3 : p.road_elev - p.elev > .3)).forEach(([a, b]) => {
                a = Math.max(0, a - 1); b = Math.min(P.length - 1, b + 1);
                ctx.beginPath(); path('elev', a, b);
                for (let i = b; i >= a; i--) ctx.lineTo(X(P[i].km), Y(P[i].road_elev));
                ctx.closePath(); ctx.fill();
            });
            ctx.globalAlpha = 1;
        }
        ctx.beginPath(); path('elev'); ctx.strokeStyle = C('grd'); ctx.lineWidth = 1.5; ctx.stroke();

        // Köprü ve viyadük ayakları
        ctx.strokeStyle = C('br');
        runs(p => p.structure === 'bridge').forEach(([a, b]) => {
            ctx.lineWidth = 1.5;
            const step = Math.max(9, (X(P[b].km) - X(P[a].km)) / 12);
            for (let x = X(P[a].km) + step / 2; x < X(P[b].km); x += step) {
                const km = k0 + (x - PAD.l) / pw * (k1 - k0), z = interp('road_elev', km), e = interp('elev', km);
                if (z - e > 2) line(x, Y(z), x, Y(e), .9);
            }
        });
        // Kırmızı kot: kesim türüne göre renk
        const kind = p => p.structure === 'tunnel' ? 'tn' : p.structure === 'bridge' ? 'br' : p.existing ? 'ex' : 'nw';
        for (let i = 0; i < P.length - 1;) {
            const k = kind(P[i]); let j = i;
            while (j < P.length - 1 && kind(P[j]) === k) j++;
            ctx.beginPath(); path('road_elev', i, j);
            ctx.lineWidth = k === 'tn' ? 8 : 3; ctx.lineCap = 'butt'; ctx.strokeStyle = C(k); ctx.stroke();
            if (k === 'tn') { ctx.beginPath(); path('road_elev', i, j); ctx.lineWidth = 3; ctx.strokeStyle = C('tb'); ctx.stroke(); }
            i = j;
        }
        // Tünel etiketleri
        ctx.textBaseline = 'alphabetic';
        runs(p => p.structure === 'tunnel').forEach(([a, b]) => {
            const L = Math.round((P[b].km - P[a].km) * 1000), mid = (P[a].km + P[b].km) / 2, w = X(P[b].km) - X(P[a].km);
            if (w > 62) label(`Tünel ${nf(L)} m`, X(mid), Y(interp('road_elev', mid)) - 11, C('tn'), C('tb'));
        });

        // Eğim bandı
        const y1 = bottom + 6, lim = window.GEO?.data?.slope_limit || 8;
        ctx.textBaseline = 'middle';
        segs.forEach(s => {
            const a = Math.max(PAD.l, X(s.a)), b = Math.min(W - PAD.r, X(s.b)), w = b - a, g = Math.abs(s.g);
            if (w <= 0) return;
            ctx.fillStyle = g > lim * .85 ? C('red') : g > 5 ? C('amber') : g > 3 ? C('t3') : C('grd');
            ctx.globalAlpha = .2; ctx.fillRect(a, y1, w, BAND); ctx.globalAlpha = 1;
            ctx.strokeStyle = C('tb'); ctx.lineWidth = 1.5; line(b, y1, b, y1 + BAND);
            ctx.strokeStyle = ctx.fillStyle; ctx.lineWidth = 1.5;
            const h = Math.min(7, g * .9) * Math.sign(s.g);           // yön çizgisi: iniş mi çıkış mı
            if (w > 74) {
                line(a + 6, y1 + BAND / 2 + h, a + 26, y1 + BAND / 2 - h);
                ctx.fillStyle = C('t1'); ctx.textAlign = 'left'; ctx.fillText('%' + nf(g, 1), a + 32, y1 + BAND / 2 + .5);
            } else if (w > 32) { ctx.fillStyle = C('t1'); ctx.textAlign = 'center'; ctx.fillText('%' + nf(g, 1), (a + b) / 2, y1 + BAND / 2 + .5); }
        });
        // Yatay kurp bandı: sağ kurp yukarı, sol kurp aşağı
        const y2 = y1 + BAND + BAND2 / 2;
        ctx.strokeStyle = C('t3'); ctx.lineWidth = 1.5; line(PAD.l, y2, W - PAD.r, y2, .5);
        curves.forEach(c => {
            const a = X(c.start_m / 1000), b = X(c.end_m / 1000), d = (c.delta_dir === 'R' ? -1 : 1) * 6;
            if (b < PAD.l || a > W - PAD.r) return;
            ctx.strokeStyle = c.safe_speed_kmh < (window.GEO?.data?.design_speed || 0) - 9 ? C('amber') : C('t2');
            ctx.beginPath(); ctx.moveTo(a, y2); ctx.lineTo(a + Math.min(3, (b - a) / 3), y2 + d); ctx.lineTo(b - Math.min(3, (b - a) / 3), y2 + d); ctx.lineTo(b, y2); ctx.stroke();
        });
        ctx.restore();
        ctx.fillStyle = C('t3'); ctx.textAlign = 'right'; ctx.fillText('Eğim', PAD.l - 8, y1 + BAND / 2); ctx.fillText('Kurp', PAD.l - 8, y2);

        // İmleç
        if (hover != null && hover >= k0 && hover <= k1) {
            const x = X(hover), z = interp('road_elev', hover);
            ctx.strokeStyle = C('t1'); ctx.lineWidth = 1; line(x, PAD.t, x, y2 + 8, .7);
            ctx.beginPath(); ctx.arc(x, Y(z), 5, 0, 7); ctx.fillStyle = C('tb'); ctx.fill(); ctx.lineWidth = 2.5; ctx.stroke();
        }
    }
    function line(x0, y0, x1, y1, a = 1) { ctx.globalAlpha = a; ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke(); ctx.globalAlpha = 1; }
    function label(t, x, y, col, bg) {
        ctx.font = '600 11.5px Inter, system-ui, sans-serif'; ctx.textAlign = 'center';
        ctx.lineWidth = 4; ctx.strokeStyle = bg; ctx.strokeText(t, x, y); ctx.fillStyle = col; ctx.fillText(t, x, y);
        ctx.font = '11.5px Inter, system-ui, sans-serif';
    }
    function nice(a, b, n) {
        const r = (b - a) / n, m = 10 ** Math.floor(Math.log10(r)), s = [1, 2, 5, 10].find(q => q * m >= r) * m, out = [];
        for (let v = Math.ceil(a / s) * s; v <= b + 1e-9; v += s) out.push(+v.toFixed(6));
        return out;
    }

    // ── Etkileşim ──
    const kmAt = e => G.k0 + (e.clientX - canvas.getBoundingClientRect().left - PAD.l) / G.pw * (G.k1 - G.k0);
    canvas.addEventListener('pointermove', e => {
        if (!G) return;
        if (drag) {
            const full = [P[0].km, P[P.length - 1].km], w = drag.v[1] - drag.v[0];
            let a = drag.v[0] - (e.clientX - drag.x) / G.pw * w;
            a = Math.max(full[0], Math.min(a, full[1] - w));
            drag.moved = drag.moved || Math.abs(e.clientX - drag.x) > 4;
            view = [a, a + w];
        }
        const km = kmAt(e);
        if (km < G.k0 || km > G.k1) return leave();
        hover = km; draw(); showTip(km);
    });
    canvas.addEventListener('pointerdown', e => { if (P.length) { drag = { x: e.clientX, v: [...view], moved: false }; canvas.setPointerCapture(e.pointerId); } });
    canvas.addEventListener('pointerup', e => {
        const click = drag && !drag.moved; drag = null;
        if (click && G) { const km = kmAt(e); if (km >= G.k0 && km <= G.k1) map.flyTo([interp('lat', km), interp('lng', km)], Math.max(map.getZoom(), 15), { duration: .6 }); }
    });
    canvas.addEventListener('wheel', e => {
        if (!G) return;
        e.preventDefault();
        const full = [P[0].km, P[P.length - 1].km], km = Math.min(G.k1, Math.max(G.k0, kmAt(e))), f = e.deltaY > 0 ? 1.25 : .8;
        const w = Math.min(full[1] - full[0], Math.max(.3, (view[1] - view[0]) * f)), t = (km - view[0]) / (view[1] - view[0]);
        const a = Math.max(full[0], Math.min(km - t * w, full[1] - w));
        view = [a, a + w]; draw();
    }, { passive: false });
    canvas.addEventListener('pointerleave', leave);
    function leave() { hover = null; tip.style.display = 'none'; clearMarker(); draw(); }
    function clearMarker() { if (marker) { map.removeLayer(marker); marker = null; } }

    function showTip(km) {
        const p = P[index(km)], e = interp('elev', km), z = interp('road_elev', km), d = z - e;
        const s = segs.find(q => km >= q.a && km <= q.b), c = curves.find(q => km * 1000 >= q.start_m && km * 1000 <= q.end_m);
        const type = p.structure === 'tunnel' ? 'Tünel' : p.structure === 'bridge' ? 'Köprü / viyadük' : p.existing ? 'Mevcut yol' : 'Yeni yol';
        const rows = [['Kesim', type], ['Yol kotu', nf(z, 1) + ' m'], ['Arazi kotu', nf(e, 1) + ' m']];
        rows.push(p.structure === 'tunnel' ? ['Örtü', nf(-d, 0) + ' m'] : Math.abs(d) < .3 ? ['Kot farkı', 'yok'] : [d < 0 ? 'Yarma' : p.structure ? 'Yükseklik' : 'Dolgu', nf(Math.abs(d), 1) + ' m']);
        const g = p.grade;
        rows.push(['Eğim', `${g > .05 ? 'çıkış ' : g < -.05 ? 'iniş ' : ''}%${nf(Math.abs(g), 1)}`]);
        if (s) rows.push(['Bu rampa', nf((s.b - s.a) * 1000) + ' m']);
        if (c) rows.push(['Kurp', `R ${nf(c.R)} m, ${c.safe_speed_kmh} km/sa`]);
        tip.innerHTML = `<b>km ${nf(km, 2)}</b>` + rows.map(([a, b]) => `<div><span>${a}</span>${b}</div>`).join('');
        tip.style.display = 'block';
        const x = G.X(km), w = tip.offsetWidth;
        tip.style.left = (x + w + 24 > G.W ? x - w - 14 : x + 14) + 'px';
        tip.style.top = Math.max(2, Math.min(G.H - tip.offsetHeight - 4, 8)) + 'px';
        const ll = [interp('lat', km), interp('lng', km)];
        if (!marker) marker = L.circleMarker(ll, { radius: 7, color: '#17232b', weight: 3, fillColor: '#f4c20d', fillOpacity: 1, interactive: false }).addTo(map);
        else marker.setLatLng(ll);
    }

    // Yüksekliği sürükleyerek ayarla
    const grip = $('pf-grip');
    grip.addEventListener('pointerdown', e => {
        grip.setPointerCapture(e.pointerId); document.body.classList.add('drag-prof');
        const move = q => { height = Math.round(Math.max(170, Math.min(innerHeight * .7, innerHeight - q.clientY))); setH(height); draw(); };
        grip.addEventListener('pointermove', move);
        grip.addEventListener('pointerup', () => {
            grip.removeEventListener('pointermove', move); document.body.classList.remove('drag-prof');
            localStorage.setItem('geopath_profile_h', height);
        }, { once: true });
    });
    new ResizeObserver(() => requestAnimationFrame(draw)).observe(canvas.parentElement);
    $('settings-theme-btn')?.addEventListener('click', () => setTimeout(draw, 30));
})();
