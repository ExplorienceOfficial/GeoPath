/* ═══════════════════════════════════════════════════════════════
   GeoPath PRO — Profesyonel Kurumsal PDF Raporu
   KGM Karayolları Genel Müdürlüğü Raporlama Standardı
   ═══════════════════════════════════════════════════════════════ */

async function exportPDF() {
    const r = window._lastAnalysisResult;
    if (!r || r.status !== 'success') {
        toast('❌ Önce bir analiz yapın!', 'err');
        return;
    }

    if (typeof window.jspdf === 'undefined') {
        toast('📄 PDF motoru yükleniyor...', 'inf');
        await loadScript('https://cdnjs.cloudflare.com/ajax/libs/jspdf/2.5.1/jspdf.umd.min.js');
        await loadScript('https://cdnjs.cloudflare.com/ajax/libs/jspdf-autotable/3.8.2/jspdf.plugin.autotable.min.js');
    }

    toast('📄 Kurumsal PDF raporu oluşturuluyor...', 'inf');

    try {
        const { jsPDF } = window.jspdf;
        const doc = new jsPDF({ orientation: 'portrait', unit: 'mm', format: 'a4' });
        const PW = 210, PH = 297;
        const ML = 18, MR = 18, MT = 18;
        const CW = PW - ML - MR;
        let y = MT;

        // ══════════════════════════════════════
        // YARDIMCI FONKSİYONLAR
        // ══════════════════════════════════════
        const checkPage = (needed = 20) => {
            if (y + needed > PH - 18) {
                addFooter(doc);
                doc.addPage();
                y = MT;
                addPageHeader(doc, y);
                y += 14;
            }
        };

        const sectionTitle = (text, iconChar = '■') => {
            checkPage(18);
            doc.setFillColor(0, 71, 140);
            doc.rect(ML, y, CW, 8.5, 'F');
            doc.setFontSize(9.5);
            doc.setFont('helvetica', 'bold');
            doc.setTextColor(255, 255, 255);
            doc.text(`${iconChar}  ${text}`, ML + 3, y + 5.8);
            y += 13;
            doc.setTextColor(30, 30, 30);
        };

        const infoRow = (label, value, altRow = false) => {
            checkPage(7);
            if (altRow) { doc.setFillColor(245, 248, 252); doc.rect(ML, y, CW, 6.5, 'F'); }
            doc.setFontSize(8.5);
            doc.setFont('helvetica', 'bold');
            doc.setTextColor(80, 80, 80);
            doc.text(label, ML + 2, y + 4.4);
            doc.setFont('helvetica', 'normal');
            doc.setTextColor(20, 20, 20);
            doc.text(String(value ?? '—'), ML + 55, y + 4.4);
            y += 6.5;
        };

        const kpiBox = (items) => {
            checkPage(28);
            const boxW = CW / items.length - 2;
            items.forEach((item, i) => {
                const bx = ML + i * (boxW + 2.7);
                doc.setFillColor(0, 71, 140);
                doc.roundedRect(bx, y, boxW, 22, 2, 2, 'F');
                doc.setFontSize(14); doc.setFont('helvetica', 'bold'); doc.setTextColor(255, 255, 255);
                doc.text(item.value, bx + boxW / 2, y + 12, { align: 'center' });
                doc.setFontSize(7); doc.setFont('helvetica', 'normal'); doc.setTextColor(180, 210, 255);
                doc.text(item.label, bx + boxW / 2, y + 18.5, { align: 'center' });
            });
            y += 27;
        };

        const divider = () => {
            doc.setDrawColor(210, 220, 235);
            doc.setLineWidth(0.3);
            doc.line(ML, y, ML + CW, y);
            y += 4;
        };

        // ══════════════════════════════════════
        // KAPAK SAYFASI — KGM Kurumsal Tasarım
        // ══════════════════════════════════════
        // Üst koyu şerit
        doc.setFillColor(0, 48, 100);
        doc.rect(0, 0, PW, 52, 'F');

        // KGM logosunu andıran kırmızı aksan çizgisi
        doc.setFillColor(196, 30, 58);
        doc.rect(0, 52, PW, 3, 'F');

        // Başlık
        doc.setFontSize(11);
        doc.setFont('helvetica', 'normal');
        doc.setTextColor(180, 210, 255);
        doc.text('KARAYOLLARIGen.Müd. ▪ Proje Değerlendirme Sistemi', PW / 2, 16, { align: 'center' });

        doc.setFontSize(22);
        doc.setFont('helvetica', 'bold');
        doc.setTextColor(255, 255, 255);
        doc.text('GeoPath PRO', PW / 2, 30, { align: 'center' });

        doc.setFontSize(11);
        doc.setFont('helvetica', 'normal');
        doc.setTextColor(160, 200, 255);
        doc.text('GÜZERGAH OPTİMİZASYON VE FİZİBİLİTE RAPORU', PW / 2, 40, { align: 'center' });

        // Nesne bilgi bloğu
        const now = new Date();
        const dateStr = now.toLocaleDateString('tr-TR', { year: 'numeric', month: 'long', day: 'numeric' });
        const timeStr = now.toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit' });

        doc.setFillColor(245, 248, 252);
        doc.roundedRect(ML, 65, CW, 60, 3, 3, 'F');
        doc.setDrawColor(0, 71, 140);
        doc.setLineWidth(0.8);
        doc.roundedRect(ML, 65, CW, 60, 3, 3, 'S');

        // Kırmızı sol şerit
        doc.setFillColor(196, 30, 58);
        doc.rect(ML, 65, 3, 60, 'F');

        const rt = r.route;
        const rpt = r.risk_report;
        const cd = r.cost_data;

        const coverRows = [
            ['Rapor No', `GP-${now.getFullYear()}-${String(now.getMonth()+1).padStart(2,'0')}${String(now.getDate()).padStart(2,'0')}-${String(now.getHours()).padStart(2,'0')}${String(now.getMinutes()).padStart(2,'0')}`],
            ['Tarih / Saat', `${dateStr} — ${timeStr}`],
            ['Güzergah Mesafesi', rt ? `${rt.distance_km?.toFixed(1)} km` : '—'],
            ['Tahmini Maliyet', cd ? `${cd.grand_total} Milyon ₺` : '—'],
            ['Genel Risk Skoru', rpt ? `${rpt.overall_risk}/100` : '—'],
            ['Fizibilite Notu', rpt ? `${rpt.grade} — ${rpt.grade_label}` : '—'],
            ['Analiz Profili', (document.getElementById('profile-select')?.value || 'balanced').toUpperCase()],
            ['Mevsimsel Koşul', (document.getElementById('season-select')?.value || 'auto').toUpperCase()],
        ];

        let cy = 72;
        coverRows.forEach(([lbl, val]) => {
            doc.setFontSize(8.5); doc.setFont('helvetica', 'bold'); doc.setTextColor(0, 48, 100);
            doc.text(lbl, ML + 7, cy);
            doc.setFont('helvetica', 'normal'); doc.setTextColor(40, 40, 40);
            doc.text(String(val), ML + 58, cy);
            cy += 6.8;
        });

        // Yasal uyarı alt bandı
        doc.setFillColor(240, 242, 247);
        doc.rect(0, PH - 30, PW, 30, 'F');
        doc.setFillColor(196, 30, 58);
        doc.rect(0, PH - 31, PW, 1, 'F');
        doc.setFontSize(7); doc.setFont('helvetica', 'italic'); doc.setTextColor(100, 100, 120);
        doc.text('Bu rapor GeoPath PRO Yazılımı tarafından otomatik üretilmiştir. Kesin proje kararları için lisanslı inşaat mühendislerinin onayı gereklidir.', PW / 2, PH - 18, { align: 'center', maxWidth: CW });
        doc.setFontSize(8); doc.setFont('helvetica', 'bold'); doc.setTextColor(0, 48, 100);
        doc.text('© Explorience Co. — GeoPath PRO v3.0 KGM Dijital İkiz', PW / 2, PH - 9, { align: 'center' });

        // ══════════════════════════════════════
        // SAYFA 2+: RAPORLAMA
        // ══════════════════════════════════════
        doc.addPage();
        y = MT;
        addPageHeader(doc, y);
        y += 16;

        // ── 1. GÜZERGAH ÖZETİ ──
        sectionTitle('1. GÜZERGAH ÖZETİ VE ANA KPI\'LAR', '▶');

        if (rt) {
            kpiBox([
                { value: `${rt.distance_km?.toFixed(1)} km`, label: 'Toplam Mesafe' },
                { value: `%${rt.max_slope_pct}`, label: 'Maks Eğim' },
                { value: `${rt.total_ascent_m ?? '—'} m`, label: 'Toplam Tırmanma' },
                { value: `${rt.risk_score}/100`, label: 'Risk Skoru' },
            ]);
        }

        if (rt) {
            infoRow('Başlangıç Koordinatı', window._lastStart ? `${window._lastStart.lat?.toFixed(5)}, ${window._lastStart.lng?.toFixed(5)}` : '—', false);
            infoRow('Bitiş Koordinatı', window._lastEnd ? `${window._lastEnd.lat?.toFixed(5)}, ${window._lastEnd.lng?.toFixed(5)}` : '—', true);
            infoRow('Min Yükseklik', rt.elevation_min_m ? `${rt.elevation_min_m} m` : '—', false);
            infoRow('Maks Yükseklik', rt.elevation_max_m ? `${rt.elevation_max_m} m` : '—', true);
            infoRow('Toplam İniş', rt.total_descent_m ? `${rt.total_descent_m} m` : '—', false);
            infoRow('Tahmini Maliyet/km', cd ? `${cd.per_km} Milyon ₺/km` : '—', true);
        }

        divider();

        // ── 2. RİSK ANALİZİ ──
        sectionTitle('2. RİSK ANALİZİ', '▶');

        if (rpt) {
            // Grade
            checkPage(16);
            const gradeColors = { A: [46, 160, 67], B: [106, 168, 79], C: [252, 190, 7], D: [230, 113, 0], E: [204, 49, 49], F: [122, 12, 12] };
            const gc = gradeColors[rpt.grade] || [100, 100, 100];
            doc.setFillColor(...gc);
            doc.roundedRect(ML, y, 22, 16, 2, 2, 'F');
            doc.setFontSize(16); doc.setFont('helvetica', 'bold'); doc.setTextColor(255, 255, 255);
            doc.text(rpt.grade, ML + 11, y + 11.5, { align: 'center' });
            doc.setFontSize(10); doc.setFont('helvetica', 'bold'); doc.setTextColor(30, 30, 30);
            doc.text(`Fizibilite: ${rpt.grade_label}`, ML + 27, y + 7);
            doc.setFontSize(8.5); doc.setFont('helvetica', 'normal'); doc.setTextColor(80, 80, 80);
            doc.text(`Genel Risk Skoru: ${rpt.overall_risk}/100`, ML + 27, y + 13.5);
            y += 20;

            if (rpt.categories?.length) {
                const tableBody = rpt.categories.map(c => [c.name, c.desc, `${c.score}/100`, c.level]);
                doc.autoTable({
                    startY: y,
                    head: [['Risk Kategorisi', 'Açıklama', 'Skor', 'Seviye']],
                    body: tableBody,
                    margin: { left: ML, right: MR },
                    styles: { fontSize: 8, cellPadding: 2.5, textColor: [30, 30, 30] },
                    headStyles: { fillColor: [0, 71, 140], textColor: 255, fontStyle: 'bold', fontSize: 8.5 },
                    alternateRowStyles: { fillColor: [245, 248, 252] },
                    columnStyles: {
                        0: { fontStyle: 'bold', cellWidth: 35 },
                        1: { cellWidth: 85 },
                        2: { cellWidth: 20, halign: 'center' },
                        3: { cellWidth: 22, halign: 'center' }
                    },
                    didDrawCell: (data) => {
                        if (data.section === 'body' && data.column.index === 3) {
                            const lvl = data.cell.text[0];
                            const clr = lvl === 'Düşük' ? [34, 197, 94] : lvl === 'Orta' ? [251, 146, 60] : [239, 68, 68];
                            data.doc.setFillColor(...clr);
                            data.doc.roundedRect(data.cell.x + 1, data.cell.y + 1, data.cell.width - 2, data.cell.height - 2, 2, 2, 'F');
                            data.doc.setTextColor(255, 255, 255);
                            data.doc.setFontSize(7.5);
                            data.doc.text(lvl, data.cell.x + (data.cell.width / 2), data.cell.y + (data.cell.height / 2) + 0.5, { align: 'center' });
                        }
                    }
                });
                y = doc.lastAutoTable.finalY + 8;
            }

            if (rpt.summary) {
                checkPage(20);
                doc.setFillColor(235, 242, 252);
                doc.roundedRect(ML, y, CW, 14, 2, 2, 'F');
                doc.setDrawColor(0, 71, 140); doc.setLineWidth(0.4);
                doc.roundedRect(ML, y, CW, 14, 2, 2, 'S');
                doc.setFontSize(7.5); doc.setFont('helvetica', 'italic'); doc.setTextColor(0, 48, 100);
                const lines = doc.splitTextToSize(rpt.summary, CW - 8);
                doc.text(lines, ML + 4, y + 5.5);
                y += 18;
            }
        }

        divider();

        // ── 3. MALİYET TABLOSU ──
        sectionTitle('3. YAPI MALİYET ANALİZİ (KGM Birim Fiyatları)', '▶');

        if (cd) {
            checkPage(14);
            doc.setFillColor(0, 48, 100);
            doc.roundedRect(ML, y, CW, 12, 2, 2, 'F');
            doc.setFontSize(14); doc.setFont('helvetica', 'bold'); doc.setTextColor(255, 255, 255);
            doc.text(`${cd.grand_total} Milyon ₺`, PW / 2, y + 8.5, { align: 'center' });
            y += 16;
            doc.setFontSize(8); doc.setFont('helvetica', 'normal'); doc.setTextColor(80, 80, 80);
            doc.text(`Toplam yapım maliyeti — ${cd.distance_km} km güzergah — Ortalama ${cd.per_km} M₺/km`, ML, y);
            y += 8;

            if (cd.items?.length) {
                const costRows = cd.items.map(i => [i.name, `${i.unit} M₺/km`, `${i.total} M₺`]);
                doc.autoTable({
                    startY: y,
                    head: [['Yapım Kalemi', 'Birim Fiyat', 'Toplam Maliyet']],
                    body: costRows,
                    foot: [['GENEL TOPLAM', '', `${cd.grand_total} M₺`]],
                    margin: { left: ML, right: MR },
                    styles: { fontSize: 8.5, cellPadding: 2.8, textColor: [30, 30, 30] },
                    headStyles: { fillColor: [0, 71, 140], textColor: 255, fontStyle: 'bold' },
                    footStyles: { fillColor: [196, 30, 58], textColor: 255, fontStyle: 'bold' },
                    alternateRowStyles: { fillColor: [245, 248, 252] },
                    columnStyles: {
                        0: { cellWidth: 110 },
                        1: { cellWidth: 35, halign: 'right' },
                        2: { cellWidth: 30, halign: 'right', fontStyle: 'bold' }
                    }
                });
                y = doc.lastAutoTable.finalY + 8;
            }
        }

        divider();

        // ── 4. TEKNİK VERİLER ──
        sectionTitle('4. TEKNİK MÜHENDİSLİK VERİLERİ', '▶');

        if (r.tech_data) {
            const t = r.tech_data;
            infoRow('Min. Yükseklik', `${t.elevation?.min} m`, false);
            infoRow('Maks. Yükseklik', `${t.elevation?.max} m`, true);
            infoRow('Ortalama Yükseklik', `${t.elevation?.avg} m`, false);
            infoRow('Yükseklik Farkı', `${t.elevation?.range} m`, true);
            infoRow('Arazi Zorluk Skoru', `${t.terrain_score}/100`, false);

            if (t.slope_classes) {
                y += 4;
                const slopeRows = [
                    ['Düz (<%15)', `${t.slope_classes.flat}%`],
                    ['Hafif (%15-35)', `${t.slope_classes.gentle}%`],
                    ['Orta (%35-60)', `${t.slope_classes.moderate}%`],
                    ['Dik (%60-80)', `${t.slope_classes.steep}%`],
                    ['Çok Dik (>%80)', `${t.slope_classes.extreme}%`],
                ];
                doc.autoTable({
                    startY: y,
                    head: [['Eğim Sınıfı', 'Güzergah Yüzdesi']],
                    body: slopeRows,
                    margin: { left: ML, right: MR },
                    styles: { fontSize: 8.5, cellPadding: 2.5 },
                    headStyles: { fillColor: [0, 71, 140], textColor: 255, fontStyle: 'bold' },
                    alternateRowStyles: { fillColor: [245, 248, 252] },
                    columnStyles: { 0: { cellWidth: 100 }, 1: { halign: 'center' } },
                    tableWidth: CW,
                });
                y = doc.lastAutoTable.finalY + 8;
            }
        }

        // ── 5. VERİ KAYNAKLARI ──
        if (r.data_sources && Object.keys(r.data_sources).length) {
            divider();
            sectionTitle('5. VERİ KAYNAKLARI VE KALİTE DURUMU', '▶');
            const nameMap = { elevation: 'Yükseklik (NASA SRTM)', slope: 'Eğim Verisi', hydrology: 'Hidroloji (OSM)', settlement: 'Yerleşim (OSM)', vegetation: 'Vejetasyon (OSM)', landcover: 'Arazi Örtüsü (CORINE)', seismic: 'Sismik Risk (USGS)', seismic_usgs: 'USGS Deprem', seismic_afad: 'AFAD Deprem', soil: 'Zemin Sağlamlığı', fire: 'Yangın Tespiti (NASA FIRMS)' };
            const srcRows = Object.entries(r.data_sources).map(([k, v]) => {
                const isSynth = v.includes('Sentetik'), isDis = v.includes('Devre');
                return [nameMap[k] || k, v, isSynth ? 'Sentetik' : isDis ? 'Devre Dışı' : 'Gerçek CBS'];
            });
            doc.autoTable({
                startY: y,
                head: [['Veri Katmanı', 'Kaynak Açıklaması', 'Durum']],
                body: srcRows,
                margin: { left: ML, right: MR },
                styles: { fontSize: 8 },
                headStyles: { fillColor: [0, 71, 140], textColor: 255, fontStyle: 'bold' },
                alternateRowStyles: { fillColor: [245, 248, 252] },
                columnStyles: { 0: { cellWidth: 50, fontStyle: 'bold' }, 1: { cellWidth: 95 }, 2: { cellWidth: 30, halign: 'center' } },
                tableWidth: CW,
                didDrawCell: (data) => {
                    if (data.section === 'body' && data.column.index === 2) {
                        const txt = data.cell.text[0];
                        const clr = txt === 'Gerçek CBS' ? [34, 197, 94] : txt === 'Sentetik' ? [251, 146, 60] : [239, 68, 68];
                        data.doc.setTextColor(...clr);
                        data.doc.setFontSize(7.5);
                        data.doc.text(txt, data.cell.x + data.cell.width / 2, data.cell.y + data.cell.height / 2 + 0.5, { align: 'center' });
                    }
                }
            });
            y = doc.lastAutoTable.finalY + 8;
        }

        // ── KRİTİK NOKTALAR ──
        if (r.critical_points?.length) {
            divider();
            sectionTitle('6. KRİTİK NOKTALAR VE UYARILAR', '▶');
            const cpRows = r.critical_points.map(cp => [cp.km ? `Km ${cp.km}` : '—', cp.title || cp.msg, cp.level || '—']);
            doc.autoTable({
                startY: y,
                head: [['Konum', 'Uyarı / Mesaj', 'Seviye']],
                body: cpRows,
                margin: { left: ML, right: MR },
                styles: { fontSize: 8 },
                headStyles: { fillColor: [196, 30, 58], textColor: 255, fontStyle: 'bold' },
                alternateRowStyles: { fillColor: [254, 245, 245] },
                columnStyles: { 0: { cellWidth: 20 }, 1: { cellWidth: 130 }, 2: { cellWidth: 25, halign: 'center' } },
                tableWidth: CW,
            });
            y = doc.lastAutoTable.finalY + 8;
        }

        // ── TÜM SAYFALARA FOOTER ──
        const totalPages = doc.getNumberOfPages();
        for (let i = 1; i <= totalPages; i++) {
            doc.setPage(i);
            addFooter(doc, i, totalPages);
        }

        // ── KAYDET ──
        const fname = `KGM_GeoPath_Rapor_${now.toISOString().slice(0, 10)}.pdf`;
        doc.save(fname);
        toast('✅ Profesyonel PDF raporu oluşturuldu!', 'ok');

    } catch (err) {
        console.error('PDF Export hatası:', err);
        toast(`PDF hatası: ${err.message}`, 'err');
    }
}

// ── SAYFA BAŞLIĞI ──
function addPageHeader(doc, y) {
    doc.setFillColor(0, 48, 100);
    doc.rect(0, 0, 210, 10, 'F');
    doc.setFillColor(196, 30, 58);
    doc.rect(0, 10, 210, 1.5, 'F');
    doc.setFontSize(7.5); doc.setFont('helvetica', 'bold'); doc.setTextColor(255, 255, 255);
    doc.text('GeoPath PRO — Güzergah Optimizasyon ve Fizibilite Raporu', 18, 7);
    doc.setFont('helvetica', 'normal');
    doc.text(`Tarih: ${new Date().toLocaleDateString('tr-TR')}`, 160, 7);
}

// ── SAYFA FOOTER ──
function addFooter(doc, pageNum, totalPages) {
    const PH = 297, PW = 210;
    doc.setFillColor(240, 242, 247);
    doc.rect(0, PH - 10, PW, 10, 'F');
    doc.setFillColor(0, 71, 140);
    doc.rect(0, PH - 10, PW, 0.7, 'F');
    doc.setFontSize(7); doc.setFont('helvetica', 'normal'); doc.setTextColor(80, 80, 100);
    doc.text('© Explorience Co. — GeoPath PRO v3.0', 18, PH - 4);
    if (pageNum && totalPages) {
        doc.text(`Sayfa ${pageNum} / ${totalPages}`, PW / 2, PH - 4, { align: 'center' });
    }
    doc.text('Bu rapor otomatik olarak üretilmiştir.', PW - 18, PH - 4, { align: 'right' });
}

function loadScript(src) {
    return new Promise((resolve, reject) => {
        if (document.querySelector(`script[src="${src}"]`)) { resolve(); return; }
        const s = document.createElement('script');
        s.src = src;
        s.onload = resolve;
        s.onerror = reject;
        document.head.appendChild(s);
    });
}
