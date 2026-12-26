/* GeoPath — tarayıcı sürümünün köprüsü.
   Masaüstünde /eel.js'i Eel üretir; Vercel'de bu dosya aynı adla sunulur ve çağrıları /api/call'a taşır.
   Dosya pencereleri yerine tarayıcının yükleme/indirme özelliği, sunucu diski yerine localStorage kullanılır. */
(function () {
    const handlers = {}, sessions = new WeakMap(), layers = [];
    const PRICES = 'geopath_prices';
    const stored = () => { try { return JSON.parse(localStorage.getItem(PRICES)) || null; } catch { return null; } };

    async function gzip(text) {
        if (!window.CompressionStream || text.length < 20000) return text;
        return new Response(new Blob([text]).stream().pipeThrough(new CompressionStream('gzip'))).blob();
    }

    // Yanıt satır satır gelir. {r} gelince söz yerine getirilir; kalan satırlar (diğer seçenekler) okunmaya devam eder.
    function call(fn, args = [], onAlt) {
        return new Promise(async (resolve, reject) => {
            try {
                const res = await fetch('/api/call', { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: await gzip(JSON.stringify({ fn, args })) });
                if (!res.ok) throw new Error(`Sunucu hatası (${res.status})`);
                const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
                let buf = '', done = false;
                for (;;) {
                    const chunk = await reader.read();
                    buf += chunk.value || '';
                    const lines = buf.split('\n');
                    buf = lines.pop();
                    for (const line of lines) {
                        const m = JSON.parse(line);
                        if (m.p) handlers.updateAnalysisProgress?.(m.p[0], m.p[1]);
                        else if (m.alt) onAlt?.(m.alt);
                        else if ('r' in m) { done = true; resolve(m.r); }
                    }
                    if (chunk.done) break;
                }
                if (!done) throw new Error('Yanıt yarım kaldı');
            } catch (e) { reject(e); }
        });
    }

    function register(result, session) {
        if (result?.status !== 'success') return result;
        sessions.set(result, session);
        if (result.strategy_mode !== 'manual') session.alts[result.strategy_mode] = result;
        return result;
    }

    // Ekrandaki sonucun analiz girdisi; dosyadan açılan projede pencere durumundan kurulur.
    function current() {
        const s = sessions.get(window._lastAnalysisResult);
        if (s) return s;
        const [season, profile, roadClass, detailed] = window._lastRequest || [];
        return { alts: {}, req: request([window._lastStart, window._lastEnd, window._lastWaypoints || [], season || 'auto',
            profile || 'balanced', roadClass || 'auto', detailed?.lanes?.length ? detailed.lanes : null, null, null, detailed || null]) };
    }
    const request = args => ({ args, prices: stored(), custom: layers.map(l => l.geojson) });

    function pick(accept) {
        return new Promise(resolve => {
            const i = Object.assign(document.createElement('input'), { type: 'file', accept });
            i.addEventListener('change', () => resolve(i.files[0] || null));
            i.addEventListener('cancel', () => resolve(null));
            i.click();
        });
    }
    function download(blob, name) {
        const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(blob), download: name });
        a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 60000);
        return { status: 'ok', path: name, filename: name };
    }
    const toB64 = blob => new Promise((ok, no) => {
        const r = new FileReader();
        r.onload = () => ok(r.result.split(',')[1]); r.onerror = () => no(r.error); r.readAsDataURL(blob);
    });
    async function exportFile(kind, data, name) {
        if (!name) return { status: 'cancelled' };
        const r = await call('export', [kind, data]);
        if (r.status !== 'ok') return r;
        return download(new Blob([Uint8Array.from(atob(r.b64), c => c.charCodeAt(0))]), name);
    }
    // Büyük ızgara katmanları metin çıktılarına gerekmez
    const report = () => {
        const { route, horizontal_alignment, vertical_alignment, quality_gate, road_class, road_class_label, timestamp, cost_data, structures } = window._lastAnalysisResult;
        return { route, horizontal_alignment, vertical_alignment, quality_gate, road_class, road_class_label, timestamp, cost_data, structures };
    };

    const api = {
        authenticate: (u, p) => call('authenticate', [u, p]),
        search_address: q => call('search_address', [q]),
        get_ai_strategy_questions: (a, b) => call('get_ai_strategy_questions', [a, b]),
        async run_analysis(...args) {
            const session = { req: request(args), alts: {} };
            return register(await call('analyze', [session.req], alt => register(alt, session)), session);
        },
        async select_alternative(mode) {
            const s = current();
            return s.alts[mode] || register(await call('select', [s.req, mode]), s);
        },
        async reevaluate_route(coords) {
            const s = current(), shown = window._lastAnalysisResult.strategy_mode;
            if (shown !== 'manual') s.base = shown;
            return register(await call('reevaluate', [s.req, s.base || shown, coords]), s);
        },
        get_settings: () => call('prices', [stored()]),
        async save_settings(prices, firms) {
            if (firms?.trim()) return { status: 'error', error: 'Web sürümünde NASA FIRMS anahtarı sunucu ayarından tanımlanır.' };
            const r = await call('prices', [prices]);
            if (r.status === 'ok') localStorage.setItem(PRICES, JSON.stringify(r.clean));
            return r;
        },
        async upload_custom_data() {
            const f = await pick('.geojson,.json,.kml,.kmz');
            if (!f) return { status: 'cancelled' };
            if (f.size > 3e6) return { status: 'error', error: 'Web sürümünde dosya en çok 3 MB olabilir.' };
            const r = await call('parse_layer', [f.name, await toB64(f)]);
            if (r.status !== 'success') return r;
            layers.push(r);
            return { ...r, all_files: layers.map(l => l.file) };
        },
        clear_custom_data: async () => { layers.length = 0; return { status: 'ok' }; },
        ask_save_path: async (name, ext) => name + ext,       // konumu tarayıcı belirler
        save_project: async (data, name) => name ? download(new Blob([JSON.stringify(data)], { type: 'application/json' }), name) : { status: 'cancelled' },
        list_projects: async () => [],
        async load_project() {
            const f = await pick('.geopath');
            if (!f) return { status: 'cancelled' };
            try {
                const data = JSON.parse(await f.text());
                if (!data?.start) throw 0;
                return { status: 'ok', data, name: f.name.replace(/\.geopath$/i, '') };
            } catch { return { status: 'error', error: 'Geçerli bir GeoPath projesi değil.' }; }
        },
        export_kmz: (d, p) => exportFile('kmz', d, p),
        export_dwg: (d, p) => exportFile('dxf', d, p),
        export_svg: (d, p) => exportFile('svg', d, p),
        export_all: (project, p) => exportFile('zip', project, p),
        export_boq: p => exportFile('boq', report(), p),
        export_landxml_file: p => exportFile('landxml', report(), p),
        export_station_report: p => exportFile('report', report(), p),
    };

    // Eel çağrı biçimi: eel.ad(argümanlar)() → Promise
    window.eel = { expose: (f, name) => { handlers[name || f.name] = f; } };
    for (const [name, fn] of Object.entries(api)) window.eel[name] = (...args) => () => fn(...args);

    call('warm').catch(() => { });       // işlev ilk analizden önce uyansın
})();
