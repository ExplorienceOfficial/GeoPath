/* ═══════════════════════════════════════════════════════════════
   GeoPath PRO — PDF Fizibilite Raporu (A4 yatay)
   Harita ve boykesit ekran görüntüsü değildir: analiz sonucundan
   yeniden çizilir, bu yüzden pencere boyutundan etkilenmez.
   ═══════════════════════════════════════════════════════════════ */
(function () {
    const CDN = 'https://cdnjs.cloudflare.com/ajax/libs/';
    const FONT = 'Roboto';
    const FONTS = [['Roboto-Regular.ttf', 'normal'], ['Roboto-Medium.ttf', 'bold']];
    const COL = { text: [15, 23, 42], muted: [100, 116, 139], line: [226, 232, 240], soft: [248, 250, 252], old: [37, 99, 180],
        fresh: [234, 88, 12], tunnel: [126, 34, 206], bridge: [13, 148, 136], ground: [120, 113, 108], bad: [220, 38, 38], warn: [217, 119, 6] };
    const PW = 297, PH = 210, M = 14, W = PW - 2 * M, TOP = 30;
    const nf = (v, d = 0) => v == null || !isFinite(v) ? '—' : Number(v).toLocaleString('tr-TR', { minimumFractionDigits: d, maximumFractionDigits: d });
    const sta = m => `${Math.floor(m / 1000)}+${String(Math.floor(m % 1000)).padStart(3, '0')}`;
    // Rapor fontunda emoji ve ok simgeleri yok
    const clean = s => String(s ?? '').replace(/→/g, '-').replace(/[\p{Extended_Pictographic}\u{FE0F}✓✗]/gu, '').replace(/\s+/g, ' ').trim();
    const css = c => `rgb(${c.join(',')})`;
    let fontData = null, running = false;

    function script(src) {
        return new Promise((ok, no) => {
            const s = Object.assign(document.createElement('script'), { src, onload: ok });
            s.onerror = () => { s.remove(); no(new Error('PDF bileşeni indirilemedi. İnternet bağlantısını kontrol edin.')); };
            document.head.appendChild(s);
        });
    }
    async function load() {
        if (!window.jspdf) await script(CDN + 'jspdf/2.5.1/jspdf.umd.min.js');
        if (!window.jspdf.jsPDF.API.autoTable) await script(CDN + 'jspdf-autotable/3.8.2/jspdf.plugin.autotable.min.js');
        fontData ||= await Promise.all(FONTS.map(async ([file]) => {
            const r = await fetch(`${CDN}pdfmake/0.2.7/fonts/Roboto/${file}`);
            if (!r.ok) throw new Error('Rapor yazı tipi indirilemedi.');
            const bytes = new Uint8Array(await r.arrayBuffer());
            let s = '';
            for (let i = 0; i < bytes.length; i += 8192) s += String.fromCharCode(...bytes.subarray(i, i + 8192));
            return btoa(s);
        }));
    }

    // Eksenin mevcut/yeni parçaları: [başlangıç, bitiş, mevcut_mu]
    function runs(r) {
        const n = r.route.coords.length, out = [];
        let at = 0;
        for (const [a, b] of r.road_spans || []) {
            if (a > at) out.push([at, a, false]);
            out.push([a, b, true]);
            at = b;
        }
        if (at < n - 1) out.push([at, n - 1, false]);
        return out;
    }

    // Harita karolarını kendi tuvalimize çizer. Karo gelmezse rota yine de çizilir.
    async function mapImage(r, w, h) {
        const cv = Object.assign(document.createElement('canvas'), { width: w, height: h }), g = cv.getContext('2d');
        const all = [r.route.coords, ...(r.alternatives || []).map(a => a.coords)].flat();
        const px = (p, z) => {
            const n = 256 * 2 ** z, s = Math.sin(p[0] * Math.PI / 180);
            return [(p[1] + 180) / 360 * n, (0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) * n];
        };
        const box = z => {
            let a = [Infinity, Infinity], b = [-Infinity, -Infinity];
            for (const p of all) { const q = px(p, z); a = [Math.min(a[0], q[0]), Math.min(a[1], q[1])]; b = [Math.max(b[0], q[0]), Math.max(b[1], q[1])]; }
            return [a, b];
        };
        let z = 16;
        while (z > 5) { const [a, b] = box(z); if (b[0] - a[0] < w * 0.86 && b[1] - a[1] < h * 0.86) break; z--; }
        const [a, b] = box(z), ox = (a[0] + b[0] - w) / 2, oy = (a[1] + b[1] - h) / 2;
        g.fillStyle = '#eef2f5'; g.fillRect(0, 0, w, h);
        const jobs = [];
        for (let x = Math.floor(ox / 256); x * 256 < ox + w; x++) for (let y = Math.floor(oy / 256); y * 256 < oy + h; y++) {
            jobs.push(new Promise(done => {
                const im = new Image(), t = setTimeout(done, 8000);
                im.crossOrigin = 'anonymous';
                im.onload = () => { clearTimeout(t); g.drawImage(im, Math.round(x * 256 - ox), Math.round(y * 256 - oy)); done(); };
                im.onerror = () => { clearTimeout(t); done(); };
                im.src = `https://tile.openstreetmap.org/${z}/${x}/${y}.png`;
            }));
        }
        await Promise.all(jobs);
        g.fillStyle = 'rgba(255,255,255,.28)'; g.fillRect(0, 0, w, h);
        const path = (pts, color, width, dash = []) => {
            g.beginPath();
            pts.forEach((p, i) => { const q = px(p, z); g[i ? 'lineTo' : 'moveTo'](q[0] - ox, q[1] - oy); });
            Object.assign(g, { strokeStyle: color, lineWidth: width, lineJoin: 'round', lineCap: 'round' });
            g.setLineDash(dash); g.stroke(); g.setLineDash([]);
        };
        (r.alternatives || []).forEach(o => path(o.coords, '#64748b', 4, [10, 9]));
        const c = r.route.coords;
        path(c, '#fff', 13);
        runs(r).forEach(([i, j, old]) => path(c.slice(i, j + 1), css(old ? COL.old : COL.fresh), 8));
        [[c[0], '#15803d', 'A'], [c[c.length - 1], '#b91c1c', 'B']].forEach(([p, color, t]) => {
            const q = px(p, z), x = q[0] - ox, y = q[1] - oy;
            g.beginPath(); g.arc(x, y, 17, 0, 7); g.fillStyle = color; g.fill(); g.strokeStyle = '#fff'; g.lineWidth = 4; g.stroke();
            Object.assign(g, { fillStyle: '#fff', font: 'bold 19px sans-serif', textAlign: 'center', textBaseline: 'middle' }); g.fillText(t, x, y + 1);
        });
        return cv.toDataURL('image/jpeg', 0.88);
    }

    function build(r, map, mapSize) {
        const doc = new window.jspdf.jsPDF({ orientation: 'landscape', unit: 'mm', format: 'a4', compress: true });
        FONTS.forEach(([file, style], i) => { doc.addFileToVFS(file, fontData[i]); doc.addFont(file, FONT, style); });
        const R = r.route, C = r.cost_data, H = r.horizontal_alignment, V = r.vertical_alignment, Q = r.quality_gate || {}, K = r.risk_report || {};
        const put = (t, x, y, size = 9, color = COL.text, bold = false, opt = {}) => {
            doc.setFont(FONT, bold ? 'bold' : 'normal'); doc.setFontSize(size); doc.setTextColor(...color); doc.text(t, x, y, opt);
        };
        const title = (t, first) => { if (!first) doc.addPage(); put(t, M, TOP - 4, 16, COL.text, true); };
        const table = (o) => {
            doc.autoTable({ theme: 'plain', margin: { left: M, right: M, top: TOP, bottom: 18 }, rowPageBreak: 'avoid', ...o,
                styles: { font: FONT, fontSize: 8.5, cellPadding: { top: 1.7, bottom: 1.7, left: 2, right: 2 }, textColor: COL.text, lineColor: COL.line, lineWidth: { bottom: 0.2 }, ...o.styles },
                headStyles: { font: FONT, fontStyle: 'bold', fontSize: 8, textColor: COL.muted, fillColor: COL.soft },
                footStyles: { font: FONT, fontStyle: 'bold', textColor: COL.text, fillColor: COL.soft } });
            return doc.lastAutoTable.finalY;
        };
        const right = (...cols) => Object.fromEntries(cols.map(c => [c, { halign: 'right' }]));
        // autoTable başlığı sütun hizasını almaz
        const heads = (names, ...r) => [names.map((content, i) => ({ content, styles: { halign: r.includes(i) ? 'right' : 'left' } }))];
        const legend = (x, y, items) => items.forEach(([c, t]) => {
            doc.setFillColor(...c); doc.rect(x, y - 1.6, 6, 1.6, 'F'); put(t, x + 7.5, y, 8, COL.muted); x += 13 + doc.getTextWidth(t);
        });

        // ── 1. Özet ──
        title('Güzergâh fizibilite özeti', true);
        const left = 74;
        const facts = [['Tahmini maliyet', `${nf(C.grand_total)} M₺`], ['Uzunluk', `${nf(R.distance_km, 2)} km`],
            ['Mevcut yol / yeni yol', `${nf(R.on_road_km, 1)} / ${nf(R.off_road_km, 1)} km`], ['En büyük eğim', `%${nf(R.max_slope_pct, 1)}`],
            ['Risk', `${nf(K.overall_risk)}/100 · ${K.grade || ''} ${clean(K.grade_label)}`],
            ['İnşaat süresi', r.construction ? `${nf(r.construction.adjusted_months ?? r.construction.total_months)} ay` : '—']];
        facts.forEach(([l, v], i) => {
            const y = TOP + 6 + i * 19.5;
            put(l, M, y, 8.5, COL.muted); put(v, M, y + 7, i < 2 ? 17 : 12.5, COL.text, true);
            doc.setDrawColor(...COL.line); doc.setLineWidth(0.2); doc.line(M, y + 11, M + left - 6, y + 11);
        });
        put(doc.splitTextToSize(`${clean(r.mode_label)} · ${clean(r.road_class_label)} · ${nf(r.design_speed)} km/sa · ${R.lanes?.[0] ?? '—'} şerit`, left - 6), M, TOP + 124, 8.5, COL.muted);
        const mw = W - left, mh = mw * mapSize[1] / mapSize[0];
        doc.addImage(map, 'JPEG', M + left, TOP, mw, mh);
        put('Harita: © OpenStreetMap katkıcıları (ODbL)', PW - M - 1.5, TOP + mh - 1.5, 6.5, COL.text, false, { align: 'right' });
        legend(M + left, TOP + mh + 6, [[COL.old, 'Mevcut yol'], [COL.fresh, 'Yeni yol'], [COL.muted, 'Diğer seçenekler']]);

        // ── 2. Seçenekler ve maliyet ──
        title('Seçenekler ve maliyet');
        const best = r.strategy?.recommended_mode;
        const own = { mode: r.strategy_mode, label: r.mode_label, cost_million_tl: C.grand_total, distance_km: R.distance_km, max_slope_pct: R.max_slope_pct, on_road_km: R.on_road_km };
        const opts = [own, ...(r.alternatives || [])];
        let y = table({ startY: TOP, head: heads(['Seçenek', 'Maliyet (M₺)', 'Uzunluk (km)', 'En büyük eğim', 'Durum'], 1, 2, 3),
            body: opts.map((o, i) => [clean(o.label), nf(o.cost_million_tl), nf(o.distance_km, 1), `%${nf(o.max_slope_pct, 1)}`,
                [i ? '' : 'Bu rapor', o.mode === best ? 'Önerilen' : ''].filter(Boolean).join(' · ')]), columnStyles: right(1, 2, 3) });
        y = table({ startY: y + 7, head: heads(['Maliyet kalemi', 'Dayanak', 'Tutar (M₺)', 'Pay'], 2, 3),
            body: C.items.map(i => [clean(i.name), clean(i.info), nf(i.total, 1), `%${nf(i.total / C.grand_total * 100, 1)}`]),
            foot: [['Toplam', '', { content: nf(C.grand_total, 1), styles: { halign: 'right' } }, '']], showFoot: 'lastPage',
            columnStyles: { 0: { cellWidth: 68, fontStyle: 'bold' }, 2: { halign: 'right', cellWidth: 26 }, 3: { halign: 'right', cellWidth: 18 } } });

        // ── 3. Boykesit ──
        title('Boykesit ve sanat yapıları');
        const P = r.elevation_profile || [];
        if (P.length > 1) {
            const x0 = M + 14, w = W - 14, y0 = TOP + 4, h = 74, L = P[P.length - 1].km;
            const z = P.flatMap(p => [p.elev, p.road_elev ?? p.elev]);
            const span = Math.max(20, z.reduce((a, b) => Math.max(a, b)) - z.reduce((a, b) => Math.min(a, b)));
            const step = [5, 10, 20, 50, 100, 200, 500].find(s => span / s <= 7) || 1000;
            const lo = Math.floor(z.reduce((a, b) => Math.min(a, b)) / step) * step, hi = Math.ceil(z.reduce((a, b) => Math.max(a, b)) / step) * step;
            const X = km => x0 + km / L * w, Y = v => y0 + h - (v - lo) / (hi - lo) * h;
            doc.setLineWidth(0.15); doc.setDrawColor(...COL.line);
            for (let v = lo; v <= hi; v += step) { doc.line(x0, Y(v), x0 + w, Y(v)); put(`${nf(v)} m`, x0 - 1.5, Y(v) + 1, 7, COL.muted, false, { align: 'right' }); }
            const ks = [0.5, 1, 2, 5, 10, 20, 50].find(s => L / s <= 14) || 100;
            for (let k = 0; k <= L; k += ks) { doc.line(X(k), y0, X(k), y0 + h); put(`${nf(k, ks < 1 ? 1 : 0)} km`, X(k), y0 + h + 4, 7, COL.muted, false, { align: 'center' }); }
            const draw = (get, color, width) => {
                doc.setLineWidth(width);
                for (let i = 1; i < P.length; i++) { doc.setDrawColor(...color(P[i])); doc.line(X(P[i - 1].km), Y(get(P[i - 1])), X(P[i].km), Y(get(P[i]))); }
            };
            draw(p => p.elev, () => COL.ground, 0.25);
            draw(p => p.road_elev ?? p.elev, p => p.existing ? COL.old : COL.fresh, 0.6);
            (r.structures || []).filter(s => s.start_km != null).forEach(s => {
                doc.setFillColor(...(s.type === 'tunnel' ? COL.tunnel : COL.bridge)); doc.rect(X(s.start_km), y0 + h - 1.6, Math.max(0.5, X(s.end_km) - X(s.start_km)), 1.6, 'F');
            });
            legend(x0, y0 + h + 10, [[COL.ground, 'Arazi'], [COL.old, 'Mevcut yol kotu'], [COL.fresh, 'Yeni yol kotu'], [COL.tunnel, 'Tünel'], [COL.bridge, 'Köprü']]);
            y = y0 + h + 15;
        } else y = TOP;
        const S = r.structures || [];
        table({ startY: y, head: heads(['Sanat yapısı', 'Km', 'Boy (m)', 'Tutar (M₺)', 'Durum'], 2, 3),
            body: S.length ? S.map(s => [clean(s.title), s.start_m != null ? sta(s.start_m) : nf(s.km, 2), nf(s.length_m), s.existing ? '—' : nf(s.cost_million_tl, 1), s.existing ? 'Mevcut' : 'Yeni'])
                : [['Bu güzergâhta tünel veya köprü yok.', '', '', '', '']], columnStyles: right(2, 3) });

        // ── 4. Mühendislik ──
        title('Geometri ve denetimler');
        const cf = V.cut_fill || {};
        y = table({ startY: TOP, body: [
            ['Yatay kurp sayısı', nf(H.curve_count), 'En küçük kurp (yeni / mevcut yol)', `${nf(H.min_radius || null)} / ${nf(R.existing_min_radius || null)} m`],
            ['Düşey kurp (tepe / vadi)', `${nf(V.crest_count)} / ${nf(V.sag_count)}`, 'Eğim sınırı', `%${nf(V.grade_limit_pct, 1)}`],
            ['Yarma', `${nf(cf.total_cut_m3)} m³`, 'Dolgu', `${nf(cf.total_fill_m3)} m³`],
            ['Toplam tırmanma / iniş', `${nf(R.total_ascent_m)} / ${nf(R.total_descent_m)} m`, 'Güvenlik puanı', `${nf(R.safety_score)}/100`]],
            columnStyles: { 0: { textColor: COL.muted }, 1: { fontStyle: 'bold' }, 2: { textColor: COL.muted }, 3: { fontStyle: 'bold' } } });
        const found = [], seen = new Set();
        const add = (level, list) => (list || []).forEach(x => {
            const t = clean(x.title || x), d = clean([x.note || x.detail, x.action].filter(Boolean).join(' '));
            if (t && !seen.has(t)) { seen.add(t); found.push([level, t, d]); }
        });
        add('Kritik', Q.blockers); add('Kritik', H.feasibility?.violations); add('Kritik', V.feasibility?.violations);
        add('Önemli', Q.majors); add('Uyarı', H.feasibility?.warnings); add('Uyarı', V.feasibility?.warnings);
        table({ startY: y + 7, head: heads(['Düzey', 'Bulgu', 'Açıklama']),
            body: found.length ? found.slice(0, 25) : [['', 'Denetimlerde sorun bulunmadı.', '']],
            columnStyles: { 0: { cellWidth: 20, fontStyle: 'bold' }, 1: { cellWidth: 92 } },
            didParseCell: d => { if (d.section === 'body' && d.column.index === 0) d.cell.styles.textColor = d.cell.raw === 'Kritik' ? COL.bad : d.cell.raw === 'Önemli' ? COL.warn : COL.muted; } });
        if (found.length > 25) put(`${found.length - 25} bulgu daha var; tam liste uygulamadadır.`, M, doc.lastAutoTable.finalY + 5, 8, COL.muted);

        // ── 5. Risk ve veri ──
        title('Riskler, veri kaynakları ve varsayımlar');
        y = table({ startY: TOP, head: heads(['Risk', 'Puan', 'Düzey', 'Açıklama'], 1),
            body: (K.categories || []).map(c => [clean(c.name), nf(c.score), clean(c.level), clean(c.desc)]), columnStyles: { 0: { cellWidth: 52, fontStyle: 'bold' }, 1: { halign: 'right', cellWidth: 16 }, 2: { cellWidth: 22 } } });
        const names = { elevation: 'Yükseklik', slope: 'Arazi eğimi', hydrology: 'Su', settlement: 'Yerleşim', vegetation: 'Bitki örtüsü', landcover: 'Arazi örtüsü', seismic: 'Deprem tehlikesi',
            seismic_usgs: 'USGS deprem kataloğu', seismic_afad: 'AFAD deprem kataloğu', soil: 'Zemin', fire: 'Yangın', road_network: 'Yol ağı' };
        y = table({ startY: y + 7, head: heads(['Veri', 'Kaynak']), body: Object.entries(r.data_sources || {}).map(([k, v]) => [names[k] || k, clean(v)]),
            columnStyles: { 0: { cellWidth: 52, fontStyle: 'bold' } } });
        const notes = [...(r.assumptions || []), 'Birim fiyatlar ve zemin katmanı varsayım veya tahmindir.'];
        table({ startY: y + 7, pageBreak: 'avoid', head: heads(['Varsayımlar']), body: notes.map(n => [clean(n)]) });

        const n = doc.getNumberOfPages(), date = clean(r.timestamp) || new Date().toLocaleDateString('tr-TR');
        for (let i = 1; i <= n; i++) {
            doc.setPage(i);
            put('GeoPath PRO', M, 13, 10, COL.text, true); put(date, PW - M, 13, 8.5, COL.muted, false, { align: 'right' });
            doc.setDrawColor(...COL.line); doc.setLineWidth(0.3); doc.line(M, 16.5, PW - M, 16.5); doc.line(M, PH - 13, PW - M, PH - 13);
            put('Ön fizibilite raporudur; kesin proje yerine geçmez.', M, PH - 8, 8, COL.muted); put(`${i} / ${n}`, PW - M, PH - 8, 8, COL.muted, false, { align: 'right' });
        }
        doc.setProperties({ title: 'GeoPath fizibilite raporu', creator: 'GeoPath PRO' });
        return doc;
    }

    window.buildReportPDF = async r => { await load(); const size = [1500, 1000]; return build(r, await mapImage(r, ...size), size); };
    window.exportPDF = async function () {
        const r = window._lastAnalysisResult;
        if (r?.status !== 'success') { toast('Önce bir analiz yapın.', 'err'); return; }
        if (running) return;
        running = true;
        toast('PDF raporu hazırlanıyor...', 'inf');
        try {
            const doc = await window.buildReportPDF(r), name = `GeoPath_Rapor_${new Date().toISOString().slice(0, 10)}.pdf`;
            doc.save(name);
            toast(`✅ Kaydedildi: ${name}`, 'ok', 6000);
        } catch (e) {
            console.error('[PDF]', e);
            toast(`PDF oluşturulamadı: ${e.message}`, 'err', 7000);
        } finally { running = false; }
    };
})();
