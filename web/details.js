/* GeoPath PRO — Kapsamlı Yol Detayları (bütün tasarım sonuçları tek ekranda) */
(function () {
    const modal = document.getElementById('modal-route-details');
    const box = document.getElementById('route-details-content');
    const nf = (v, d = 0) => v == null ? '—' : Number(v).toLocaleString('tr-TR', { maximumFractionDigits: d });
    const kv = rows => '<table>' + rows.map(([a, b]) => `<tr><td>${esc(a)}</td><td class="n"><b>${esc(b)}</b></td></tr>`).join('') + '</table>';
    const card = (t, h, wide) => `<section class="rd-card${wide ? ' wide' : ''}"><h4>${t}</h4>${h}</section>`;
    const grid = (head, rows) => rows.length
        ? `<table><tr>${head.map((h, i) => `<th class="${i ? 'n' : ''}">${h}</th>`).join('')}</tr>`
            + rows.map(r => '<tr>' + r.map((c, i) => `<td class="${i ? 'n' : ''}">${esc(c)}</td>`).join('') + '</tr>').join('') + '</table>'
        : '<p>Yok</p>';

    function render(r) {
        const R = r.route, H = r.horizontal_alignment, V = r.vertical_alignment, C = r.cost_data, S = r.strategy?.comparison;
        const q = r.quality_gate;
        let h = '';
        h += card('Tasarım özeti', kv([
            ['Yol sınıfı', r.road_class_label || r.road_class], ['Tasarım hızı', `${r.design_speed} km/sa`],
            ['Şerit', R.lanes?.[0]], ['Uzunluk', `${nf(R.distance_km, 2)} km`],
            ['Mevcut yol / yeni yol', `${nf(R.on_road_km, 1)} / ${nf(R.off_road_km, 1)} km`],
            ['Yolun en büyük eğimi', `%${R.max_slope_pct} (sınır %${r.slope_limit})`],
            ['Arazinin en dik eğimi', `%${R.terrain_max_slope_pct}`],
            ['Yatay / düşey kurp', `${H.curve_count} / ${V.vpi_count}`], ['En küçük yarıçap', `${nf(H.min_radius)} m`],
            ['Yarma / dolgu', `${nf(V.cut_fill.total_cut_m3)} / ${nf(V.cut_fill.total_fill_m3)} m³`]]));
        if (r.assumptions?.length) h += card('Varsayımlar', '<ul>' + r.assumptions.map(a => `<li>${esc(a)}</li>`).join('') + '</ul>');
        h += card(`Kalite kapısı: ${q.verdict_display.label} (${q.score}/100)`, `<p>${esc(q.summary)}</p>`
            + [...q.blockers, ...q.majors, ...q.minors].map(b => `<p><b>${esc(b.title)}</b><br><small>${esc(b.note || b.action || '')}</small></p>`).join(''));
        if (S && r.alternative) h += card('Strateji karşılaştırması', grid(['Ölçüt', 'Mevcut yol', 'Yeni yol'], [
            ['Ekonomik', S.brownfield_criteria.economic, S.greenfield_criteria.economic],
            ['Güvenlik', S.brownfield_criteria.safety, S.greenfield_criteria.safety],
            ['Çevre', S.brownfield_criteria.environmental, S.greenfield_criteria.environmental],
            ['Sosyal', S.brownfield_criteria.social, S.greenfield_criteria.social],
            ['Mühendislik', S.brownfield_criteria.engineering, S.greenfield_criteria.engineering],
            ['ÇKA puanı', S.brownfield_score, S.greenfield_score], ['Mevcut yol önceliği', `+${S.brownfield_bonus}`, '—'],
            ['20 yıllık toplam maliyet (M₺)', nf(S.brownfield_npv), nf(S.greenfield_npv)]]));
        h += card('Sanat yapıları', grid(['Yapı', 'KM', 'Boy (m)', 'M₺'],
            r.structures.map(s => [s.title, s.km, nf(s.length_m), s.existing ? 'mevcut' : nf(s.cost_million_tl, 1)])));
        if (r.junctions?.length) h += card('Kavşak ön önerileri', grid(['Kesişen yol', 'KM', 'Açı', 'Önerilen tip', 'Görüş (m)', 'M₺', 'Not'],
            r.junctions.map(j => [j.road, j.km, `${j.angle_deg}°`, j.type, nf(j.sight_distance_m), nf(j.cost_million_tl, 1), j.notes.join(' ') || '—'])), true);
        h += card('Trafik', kv([['YOGT', nf(r.traffic_demand.aadt)], ['Tasarım saatlik hacmi', nf(r.traffic_demand.dhv)],
            ['Hizmet seviyesi', r.traffic_demand.los?.los], ['Kullanıcı maliyeti (20 yıl)', `${nf(r.lcca.user_cost_npv_million_tl)} M₺`]]));
        h += card('Maliyet dökümü', grid(['Kalem', 'M₺', 'Dayanak'], C.items.map(i => [i.name, nf(i.total, 1), i.info]))
            + `<p><b>Toplam: ${nf(C.grand_total, 1)} M₺</b> (${nf(C.per_km, 1)} M₺/km)</p>`, true);
        h += card('Yatay kurplar', grid(['İstasyon', 'Sapma (°)', 'R (m)', 'Klotoid (m)', 'Dever (%)', 'Genişletme (m)', 'Güvenli hız'],
            H.curves.map(c => [c.station_km, `${c.delta_deg} ${c.delta_dir === 'R' ? 'sağ' : 'sol'}`, nf(c.R), c.Ls, c.e, c.widening_m, c.safe_speed_kmh])), true);
        h += card('Düşey kurplar', grid(['İstasyon', 'Kot (m)', 'Tip', 'Giriş (%)', 'Çıkış (%)', 'Boy (m)', 'K', 'K asgari'],
            V.vertical_curves.map(c => [c.station_km, c.elevation_m, c.type === 'crest' ? 'Tepe' : 'Dere', c.grade_in_pct, c.grade_out_pct, nf(c.L_m), c.K_used, c.K_required])), true);
        box.innerHTML = `<div class="rd-wrap">${h}</div>`;
    }
    document.getElementById('btn-route-details')?.addEventListener('click', () => {
        const r = window._lastAnalysisResult;
        if (!r) { toast('Önce bir güzergâh analizi yapın', 'err'); return; }
        render(r);
        modal.classList.remove('hidden');
    });
    document.getElementById('close-route-details-btn')?.addEventListener('click', () => modal.classList.add('hidden'));
    document.addEventListener('keydown', e => { if (e.key === 'Escape') modal.classList.add('hidden'); });
})();
