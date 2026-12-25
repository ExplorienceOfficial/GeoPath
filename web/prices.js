/* GeoPath PRO — Birim fiyat tablosu ve veri anahtarı */
(function () {
    const modal = document.getElementById('modal-prices'), body = document.getElementById('pr-body');
    const err = document.getElementById('pr-err');
    const show = v => String(v).replace('.', ',');
    // "1.250,50" ve "1250.5" aynı sayıdır
    const parse = s => { s = s.trim(); return s.includes(',') ? s.replace(/\./g, '').replace(',', '.') : s; };

    function render(st) {
        const groups = {};
        st.prices.forEach(p => (groups[p.group] ||= []).push(p));
        body.innerHTML = Object.entries(groups).map(([g, ps]) => `<fieldset><legend>${esc(g)}</legend>` + ps.map(p =>
            `<label><span>${esc(p.name)}</span><input inputmode="decimal" data-key="${esc(p.key)}" data-default="${p.default}"
                value="${show(p.value)}" autocomplete="off"><small>${esc(p.unit)}</small></label>`).join('') + '</fieldset>').join('')
            + `<fieldset><legend>Yangın verisi</legend><label><span>NASA FIRMS anahtarı</span>
                <input id="pr-firms" type="password" autocomplete="off" placeholder="${st.has_firms_key ? 'Kayıtlı' : 'Girilmedi'}">
                <small>ücretsiz</small></label></fieldset>`;
        mark();
    }
    const inputs = () => [...body.querySelectorAll('[data-key]')];
    const mark = () => inputs().forEach(i => i.classList.toggle('changed', +parse(i.value) !== +i.dataset.default));
    const close = () => modal.classList.add('hidden');

    document.getElementById('settings-prices-btn').addEventListener('click', async () => {
        document.getElementById('settings-panel').classList.remove('open');
        document.getElementById('settings-btn').classList.remove('active');
        err.textContent = '';
        render(await eel.get_settings()());
        modal.classList.remove('hidden');
        body.querySelector('input').focus();
    });
    body.addEventListener('input', mark);
    document.getElementById('pr-close').addEventListener('click', close);
    modal.addEventListener('click', e => { if (e.target === modal) close(); });
    document.addEventListener('keydown', e => { if (e.key === 'Escape') close(); });
    document.getElementById('pr-reset').addEventListener('click', () => {
        inputs().forEach(i => { i.value = show(i.dataset.default); });
        mark();
    });
    document.getElementById('pr-form').addEventListener('submit', async e => {
        e.preventDefault();
        const prices = Object.fromEntries(inputs().map(i => [i.dataset.key, parse(i.value)]));
        const r = await eel.save_settings(prices, document.getElementById('pr-firms').value)();
        if (r.status !== 'ok') { err.textContent = r.error; return; }
        close();
        toast(r.changed ? `Kaydedildi: ${r.changed} kalem değişti. Yeni fiyatlar sonraki analizde kullanılır.`
            : 'Kaydedildi: varsayılan fiyatlar kullanılacak.', 'ok', 5000);
    });
})();
