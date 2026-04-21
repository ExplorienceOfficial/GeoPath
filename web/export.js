/* ═══════════════════════════════════════════════════════════════
   GeoPath PRO — Profesyonel Kurumsal PDF Raporu
   KGM Karayolları Genel Müdürlüğü Raporlama Standardı (TR Destek)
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

    toast('📄 Türkçe Fontlar Yükleniyor...', 'inf');
    
    try {
        const { jsPDF } = window.jspdf;
        const doc = new jsPDF({ orientation: 'portrait', unit: 'mm', format: 'a4' });
        
        await loadCustomFonts(doc);

        toast('📄 Kurumsal PDF raporu oluşturuluyor...', 'inf');
        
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
            doc.setFillColor(34, 45, 50); // Dark Slate Gray, very official
            doc.rect(ML, y, CW, 8.5, 'F');
            doc.setFontSize(10);
            doc.setFont('Roboto', 'bold');
            doc.setTextColor(255, 255, 255);
            doc.text(`${iconChar}  ${text}`, ML + 3, y + 5.8);
            y += 13;
            doc.setTextColor(30, 30, 30);
        };

        const infoRow = (label, value, altRow = false) => {
            checkPage(7);
            if (altRow) { doc.setFillColor(245, 247, 250); doc.rect(ML, y, CW, 6.5, 'F'); }
            doc.setFontSize(9);
            doc.setFont('Roboto', 'bold');
            doc.setTextColor(60, 60, 60);
            doc.text(label, ML + 2, y + 4.4);
            doc.setFont('Roboto', 'normal');
            doc.setTextColor(20, 20, 20);
            doc.text(String(value ?? '—'), ML + 55, y + 4.4);
            y += 6.5;
        };

        const kpiBox = (items) => {
            checkPage(28);
            const boxW = CW / items.length - 2;
            items.forEach((item, i) => {
                const bx = ML + i * (boxW + 2.7);
                doc.setDrawColor(200, 205, 210);
                doc.setFillColor(250, 252, 255);
                doc.roundedRect(bx, y, boxW, 22, 1.5, 1.5, 'FD'); // Filled and Stroked
                doc.setFontSize(13); doc.setFont('Roboto', 'bold'); doc.setTextColor(34, 45, 50);
                doc.text(item.value, bx + boxW / 2, y + 12, { align: 'center' });
                doc.setFontSize(7.5); doc.setFont('Roboto', 'normal'); doc.setTextColor(100, 110, 120);
                doc.text(item.label, bx + boxW / 2, y + 18.5, { align: 'center' });
            });
            y += 27;
        };

        const divider = () => {
            doc.setDrawColor(220, 225, 230);
            doc.setLineWidth(0.3);
            doc.line(ML, y, ML + CW, y);
            y += 4;
        };

        // ══════════════════════════════════════
        // KAPAK SAYFASI — KGM Kurumsal Tasarım
        // ══════════════════════════════════════
        // Üst koyu şerit
        doc.setFillColor(34, 45, 50);
        doc.rect(0, 0, PW, 55, 'F');

        // Kırmızı KGM Aksanı
        doc.setFillColor(211, 47, 47);
        doc.rect(0, 55, PW, 2.5, 'F');

        // Başlık
        doc.setFontSize(10);
        doc.setFont('Roboto', 'normal');
        doc.setTextColor(200, 210, 220);
        doc.text('T.C. ULAŞTIRMA VE ALTYAPI BAKANLIĞI', PW / 2, 16, { align: 'center' });
        doc.setFontSize(11);
        doc.setFont('Roboto', 'bold');
        doc.text('KARAYOLLARI GENEL MÜDÜRLÜĞÜ', PW / 2, 22, { align: 'center' });

        doc.setFontSize(24);
        doc.setFont('Roboto', 'bold');
        doc.setTextColor(255, 255, 255);
        doc.text('GeoPath PRO', PW / 2, 38, { align: 'center' });

        doc.setFontSize(11);
        doc.setFont('Roboto', 'normal');
        doc.setTextColor(180, 200, 220);
        doc.text('GÜZERGAH ÖN FİZİBİLİTE VE TASARIM RAPORU', PW / 2, 47, { align: 'center' });

        // Nesne bilgi bloğu
        const now = new Date();
        const dateStr = now.toLocaleDateString('tr-TR', { year: 'numeric', month: 'long', day: 'numeric' });
        const timeStr = now.toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit' });

        doc.setFillColor(248, 250, 252);
        doc.roundedRect(ML, 70, CW, 65, 2, 2, 'F');
        doc.setDrawColor(180, 190, 200);
        doc.setLineWidth(0.5);
        doc.roundedRect(ML, 70, CW, 65, 2, 2, 'S');

        // Sol ince çizgi
        doc.setFillColor(34, 45, 50);
        doc.rect(ML, 70, 2.5, 65, 'F');

        const rt = r.route;
        const rpt = r.risk_report;
        const cd = r.cost_data;
        const eia = r.eia; // Environmental assessment
        const userStr = getSessionUser();

        const coverRows = [
            ['Rapor Belge No', `GP-${now.getFullYear()}-${String(now.getMonth()+1).padStart(2,'0')}${String(now.getDate()).padStart(2,'0')}-${String(now.getHours()).padStart(2,'0')}${String(now.getMinutes()).padStart(2,'0')}`],
            ['Hazırlayan', userStr],
            ['Tarih / Saat', `${dateStr} — ${timeStr}`],
            ['Güzergah Toplam Mesafesi', rt ? `${rt.distance_km?.toFixed(3)} km` : '—'],
            ['Toplam Tahmini Maliyet', cd ? `${cd.grand_total} Milyon ₺` : '—'],
            ['ÇED Tespiti', eia && eia.needed ? 'ÇED Gerekli' : 'ÇED Gerekli Değildir'],
            ['Genel Fizibilite Notu', rpt ? `${rpt.grade} Sınıfı (${rpt.grade_label})` : '—'],
            ['Yol Sınıfı', document.getElementById('road-class-select')?.options[document.getElementById('road-class-select')?.selectedIndex]?.text || 'Devlet Yolu (Bölünmüş)'],
        ];

        let cy = 77;
        coverRows.forEach(([lbl, val]) => {
            doc.setFontSize(9); doc.setFont('Roboto', 'bold'); doc.setTextColor(34, 45, 50);
            doc.text(lbl, ML + 7, cy);
            doc.setFont('Roboto', 'normal'); doc.setTextColor(50, 50, 50);
            doc.text(String(val), ML + 60, cy);
            cy += 7.2;
        });

        // Yasal uyarı alt bandı
        doc.setFillColor(242, 245, 248);
        doc.rect(0, PH - 32, PW, 32, 'F');
        doc.setFillColor(211, 47, 47);
        doc.rect(0, PH - 33, PW, 1, 'F');
        doc.setFontSize(7.5); doc.setFont('Roboto', 'normal'); doc.setTextColor(80, 90, 100);
        doc.text('BU BELGE GEOPATH PRO SİSTEMİ TARAFINDAN OTOMATİK OLARAK ÜRETİLMİŞTİR VE BİLGİLENDİRME AMAÇLIDIR.', PW / 2, PH - 22, { align: 'center', maxWidth: CW });
        doc.text('KESİN PROJE ONAYI LİSANSLI MÜHENDİSLİK HİZMETİ VE SAHA ETÜDÜ GEREKTİRİR.', PW / 2, PH - 17, { align: 'center', maxWidth: CW });
        doc.setFontSize(8); doc.setFont('Roboto', 'bold'); doc.setTextColor(34, 45, 50);
        doc.text('© Explorience Co. — KGM Dijital İkiz Ekosistemi', PW / 2, PH - 8, { align: 'center' });

        // ══════════════════════════════════════
        // SAYFA 2: PROJE ÖZETİ VE FİZİBİLİTE
        // ══════════════════════════════════════
        doc.addPage();
        y = MT;
        addPageHeader(doc, y);
        y += 18;

        sectionTitle('1. PROJE ÖZETİ VE ANA BİLEŞENLER', '1');

        if (rt) {
            kpiBox([
                { value: `${rt.distance_km?.toFixed(2)} km`, label: 'Proje Uzunluğu' },
                { value: `${rt.total_cost_usd?.toFixed(1) || '?'} M$`, label: 'Bütçe (USD)' },
                { value: `%${rt.max_slope_pct}`, label: 'Max Yüzey Eğimi' },
                { value: `${rt.total_ascent_m ?? '—'} m`, label: 'Toplam Tırmanma' },
            ]);
        }

        if (rt) {
            infoRow('Başlangıç Koordinatı', window._lastStart ? `${window._lastStart.lat?.toFixed(5)}, ${window._lastStart.lng?.toFixed(5)}` : '—', false);
            infoRow('Bitiş Koordinatı', window._lastEnd ? `${window._lastEnd.lat?.toFixed(5)}, ${window._lastEnd.lng?.toFixed(5)}` : '—', true);
            infoRow('Maksimum Kot', rt.elevation_max_m ? `${rt.elevation_max_m} m` : '—', false);
            infoRow('Minimum Kot', rt.elevation_min_m ? `${rt.elevation_min_m} m` : '—', true);
            infoRow('Geçilen Rakım Farkı', rt.elevation_max_m !== undefined ? `${rt.elevation_max_m - rt.elevation_min_m} m` : '—', false);
            infoRow('Kuş Uçuşu Mesafe', rt.distance_km ? `${(rt.distance_km * 0.85).toFixed(1)} km (Tahmini)` : '—', true);
        }

        divider();

        // ── 2. RİSK VE FİZİBİLİTE RAPORU ──
        sectionTitle('2. RİSK VE FİZİBİLİTE DEĞERLENDİRMESİ', '2');

        if (rpt) {
            checkPage(18);
            const gradeColors = { A: [46, 160, 67], B: [106, 168, 79], C: [252, 190, 7], D: [230, 113, 0], E: [204, 49, 49], F: [122, 12, 12] };
            const gc = gradeColors[rpt.grade] || [100, 100, 100];
            
            // Not Kartı
            doc.setFillColor(248, 250, 252);
            doc.roundedRect(ML, y, CW, 18, 2, 2, 'F');
            doc.setDrawColor(220, 225, 230);
            doc.roundedRect(ML, y, CW, 18, 2, 2, 'S');

            doc.setFillColor(...gc);
            doc.roundedRect(ML + 3, y + 3, 12, 12, 1.5, 1.5, 'F');
            doc.setFontSize(14); doc.setFont('Roboto', 'bold'); doc.setTextColor(255, 255, 255);
            doc.text(rpt.grade, ML + 9, y + 11, { align: 'center' });
            
            doc.setFontSize(11); doc.setFont('Roboto', 'bold'); doc.setTextColor(34, 45, 50);
            doc.text(`Proje Yapılabilirlik Notu: ${rpt.grade_label}`, ML + 20, y + 8);
            doc.setFontSize(9); doc.setFont('Roboto', 'normal'); doc.setTextColor(100, 110, 120);
            doc.text(`Ağırlıklı Risk Skoru: ${rpt.overall_risk}/100`, ML + 20, y + 13.5);
            y += 24;

            if (rpt.categories?.length) {
                const tableBody = rpt.categories.map(c => [c.name, c.desc, `%${c.score}`, c.level]);
                doc.autoTable({
                    startY: y,
                    head: [['Analiz Kriteri', 'Teknik Açıklama', 'Etki', 'Durum']],
                    body: tableBody,
                    margin: { left: ML, right: MR },
                    styles: { font: 'Roboto', fontSize: 8.5, cellPadding: 3, textColor: [50, 50, 50] },
                    headStyles: { font: 'Roboto', fillColor: [50, 60, 65], textColor: 255, fontStyle: 'bold', fontSize: 9 },
                    alternateRowStyles: { fillColor: [248, 250, 252] },
                    columnStyles: {
                        0: { fontStyle: 'bold', cellWidth: 35 },
                        1: { cellWidth: 80 },
                        2: { cellWidth: 25, halign: 'center' },
                        3: { cellWidth: 25, halign: 'center' }
                    },
                    didDrawCell: (data) => {
                        if (data.section === 'body' && data.column.index === 3) {
                            const lvl = data.cell.text[0];
                            const clr = lvl === 'Düşük' ? [46, 160, 67] : lvl === 'Orta' ? [230, 113, 0] : [204, 49, 49];
                            data.doc.setFillColor(...clr);
                            data.doc.roundedRect(data.cell.x + 2, data.cell.y + 1.5, data.cell.width - 4, data.cell.height - 3, 1, 1, 'F');
                            data.doc.setTextColor(255, 255, 255);
                            data.doc.setFontSize(8);
                            data.doc.text(lvl, data.cell.x + (data.cell.width / 2), data.cell.y + (data.cell.height / 2) + 1, { align: 'center' });
                        }
                    }
                });
                y = doc.lastAutoTable.finalY + 8;
            }

            if (rpt.summary) {
                checkPage(25);
                doc.setFillColor(242, 246, 252);
                doc.roundedRect(ML, y, CW, 16, 2, 2, 'F');
                doc.setDrawColor(200, 215, 235); doc.setLineWidth(0.4);
                doc.roundedRect(ML, y, CW, 16, 2, 2, 'S');
                doc.setFontSize(8); doc.setFont('Roboto', 'bold'); doc.setTextColor(34, 45, 50);
                doc.text("Yönetici Özeti:", ML + 4, y + 6);
                doc.setFont('Roboto', 'normal'); doc.setTextColor(50, 60, 70);
                const lines = doc.splitTextToSize(rpt.summary, CW - 8);
                doc.text(lines, ML + 4, y + 11);
                y += 22;
            }
        }

        // ══════════════════════════════════════
        // SAYFA 3: GEOMETRİK TASARIM (Eğer varsa)
        // ══════════════════════════════════════
        if (r.horizontal_alignment || r.vertical_alignment) {
            addFooter(doc);
            doc.addPage();
            y = MT;
            addPageHeader(doc, y);
            y += 18;

            sectionTitle('3. GEOMETRİK TASARIM STANDARTLARI', '3');
            
            if (r.horizontal_alignment) {
                const h = r.horizontal_alignment;
                infoRow('Yatay Geometri Eleman Sayısı', h.element_count ? `${h.element_count} Adet (Tanjant+Kurp+Klotoid)` : '—', false);
                infoRow('Toplam Yatay Kurp Sayısı', h.curve_count !== undefined ? `${h.curve_count} Adet` : '—', true);
                infoRow('Minimum Kurp Yarıçapı', h.min_radius ? `${h.min_radius} m` : '—', false);
                infoRow('Maksimum Defleksiyon Açısı', h.max_deflection ? `${h.max_deflection}°` : '—', true);
                const complianceStr = h.feasibility?.compliant ? 'Tümü Standartlara Uygun' : `${h.feasibility?.violations?.length} İhlal Tespit Edildi`;
                infoRow('KGM Yatay Standart Uygunluğu', complianceStr, false);
                y += 5;
            }

            if (r.vertical_alignment) {
                const v = r.vertical_alignment;
                infoRow('Düşey Aliyman (VPI) Sayısı', v.vpi_count !== undefined ? `${v.vpi_count} Adet` : '—', true);
                infoRow('Maksimum Boyuna Eğim', v.max_grade_pct ? `%${v.max_grade_pct.toFixed(2)}` : '—', false);
                infoRow('Tepe (Crest) Kurp Sayısı', v.crest_count !== undefined ? `${v.crest_count} Adet` : '—', true);
                infoRow('Vadi (Sag) Kurp Sayısı', v.sag_count !== undefined ? `${v.sag_count} Adet` : '—', false);
                const complianceStrV = v.feasibility?.compliant ? 'Tümü Standartlara Uygun' : `${v.feasibility?.violations?.length} İhlal Tespit Edildi`;
                infoRow('KGM Düşey Standart Uygunluğu', complianceStrV, true);
                y += 5;
            }
        }

        // ══════════════════════════════════════
        // MALİYET VE MİKTARLAR
        // ══════════════════════════════════════
        if (cd) {
            checkPage(60);
            sectionTitle('4. YATIRIM VE YAPIM MALİYETİ', '4');

            doc.setFillColor(34, 45, 50);
            doc.roundedRect(ML, y, CW, 12, 1.5, 1.5, 'F');
            doc.setFontSize(14); doc.setFont('Roboto', 'bold'); doc.setTextColor(255, 255, 255);
            doc.text(`TOPLAM YATIRIM: ${cd.grand_total} Milyon ₺`, PW / 2, y + 8, { align: 'center' });
            y += 16;
            
            doc.setFontSize(8.5); doc.setFont('Roboto', 'normal'); doc.setTextColor(50, 60, 70);
            doc.text(`Yaklaşık birim kilometre maliyeti: ${cd.per_km} M₺/km`, ML, y);
            y += 6;

            if (cd.items?.length) {
                const costRows = cd.items.map(i => [i.name, i.desc || '', `${i.unit} M₺/km`, `${i.total} M₺`]);
                doc.autoTable({
                    startY: y,
                    head: [['Harcama Kalemi', 'Açıklama', 'Ort. Birim Fiyat', 'Genel Toplam']],
                    body: costRows,
                    foot: [['TOPLAM YATIRIM BEDELİ', '', '', `${cd.grand_total} M₺`]],
                    margin: { left: ML, right: MR },
                    styles: { font: 'Roboto', fontSize: 8.5, cellPadding: 3, textColor: [30, 30, 30] },
                    headStyles: { font: 'Roboto', fillColor: [50, 60, 65], textColor: 255, fontStyle: 'bold' },
                    footStyles: { font: 'Roboto', fillColor: [34, 45, 50], textColor: 255, fontStyle: 'bold' },
                    alternateRowStyles: { fillColor: [248, 250, 252] },
                    columnStyles: {
                        0: { cellWidth: 50, fontStyle: 'bold' },
                        1: { cellWidth: 50 },
                        2: { cellWidth: 35, halign: 'right' },
                        3: { cellWidth: 35, halign: 'right', fontStyle: 'bold' }
                    }
                });
                y = doc.lastAutoTable.finalY + 8;
            }
        }

        // ══════════════════════════════════════
        // VERİ VE CBS KAYNAKLARI
        // ══════════════════════════════════════
        if (r.data_sources && Object.keys(r.data_sources).length) {
            checkPage(40);
            sectionTitle('5. MEKANSAL VERİ ALT YAPISI', '5');
            
            const nameMap = { elevation: 'Sayısal Yükseklik Modeli (DEM)', slope: 'Eğim Sınıflandırması', hydrology: 'Hidrolojik Şebeke', settlement: 'Meskun Mahaller', vegetation: 'Bitki Örtüsü', landcover: 'Arazi Örtüsü ve Kullanımı', seismic: 'Bölgesel Sismik Aktivite', soil: 'Zemin ve Jeoloji Sınıfı', fire: 'Termal Anomaliler (Yangın)' };
            
            const srcRows = Object.entries(r.data_sources).map(([k, v]) => {
                const isSynth = v.includes('Sentetik'), isDis = v.includes('Devre');
                let cat = isSynth ? 'Sentetik Model' : isDis ? 'Yoksayıldı' : 'Kurumsal CBS Servisi';
                return [nameMap[k] || k, v, cat];
            });

            doc.autoTable({
                startY: y,
                head: [['Coğrafi Katman (Layer)', 'Veri Meta-Bilgisi', 'Servis Sağlayıcı Durumu']],
                body: srcRows,
                margin: { left: ML, right: MR },
                styles: { font: 'Roboto', fontSize: 8, cellPadding: 2.5 },
                headStyles: { font: 'Roboto', fillColor: [200, 210, 220], textColor: [34, 45, 50], fontStyle: 'bold' },
                alternateRowStyles: { fillColor: [250, 252, 254] },
                columnStyles: { 0: { cellWidth: 55, fontStyle: 'bold' }, 1: { cellWidth: 80 }, 2: { cellWidth: 35, halign: 'center' } },
                didDrawCell: (data) => {
                    if (data.section === 'body' && data.column.index === 2) {
                        const txt = data.cell.text[0];
                        const clr = txt === 'Kurumsal CBS Servisi' ? [46, 160, 67] : txt === 'Sentetik Model' ? [230, 113, 0] : [204, 49, 49];
                        data.doc.setTextColor(...clr);
                        data.doc.setFontSize(8);
                        data.doc.text(txt, data.cell.x + data.cell.width / 2, data.cell.y + data.cell.height / 2 + 1, { align: 'center' });
                    }
                }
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
        const fname = `KGM_Fizibilite_Raporu_${now.toISOString().slice(0, 10)}.pdf`;
        doc.save(fname);
        toast('✅ Profesyonel PDF raporu oluşturuldu!', 'ok');

    } catch (err) {
        console.error('PDF Export hatası:', err);
        toast(`PDF hatası: ${err.message}`, 'err');
    }
}

// ── FONT YÜKLEME ARACI (Türkçe Karakter için) ──
async function loadCustomFonts(doc) {
    try {
        const loadFont = async (url, vfsName, fontName, fontStyle) => {
            const res = await fetch(url);
            const blob = await res.blob();
            const b64 = await new Promise(r => {
                const reader = new FileReader();
                reader.onload = () => r(reader.result.split(',')[1]);
                reader.readAsDataURL(blob);
            });
            doc.addFileToVFS(vfsName, b64);
            doc.addFont(vfsName, fontName, fontStyle);
        };

        // Roboto Regular ve Bold (Latin Extended destekli - Türkçe için tam uyumludur)
        await loadFont('https://cdnjs.cloudflare.com/ajax/libs/pdfmake/0.2.7/fonts/Roboto/Roboto-Regular.ttf', 'Roboto-Regular.ttf', 'Roboto', 'normal');
        await loadFont('https://cdnjs.cloudflare.com/ajax/libs/pdfmake/0.2.7/fonts/Roboto/Roboto-Medium.ttf', 'Roboto-Medium.ttf', 'Roboto', 'bold');
        
        // Fontu aktif yap
        doc.setFont('Roboto');
    } catch(e) {
        console.warn("Font yüklenirken hata oluştu. İngilizce karakterlere düşülüyor.", e);
    }
}

// ── KULLANICI BİLGİSİNİ AL ──
function getSessionUser() {
    try {
        const u = JSON.parse(sessionStorage.getItem('geopath_user') || '{}');
        if (u.display_name && u.role) return `${u.display_name} (${u.role.toUpperCase()})`;
        if (u.username) return String(u.username).toUpperCase();
    } catch(e) { }
    return 'GEOPATH OTOMASYON SİSTEMİ';
}

// ── SAYFA BAŞLIĞI ──
function addPageHeader(doc, y) {
    doc.setFillColor(248, 250, 252);
    doc.rect(0, 0, 210, 15, 'F');
    doc.setFillColor(211, 47, 47);
    doc.rect(0, 15, 210, 1, 'F');
    doc.setFontSize(8); doc.setFont('Roboto', 'bold'); doc.setTextColor(34, 45, 50);
    doc.text('KGM DİJİTAL İKİZ VE GÜZERGAH OPTİMİZASYONU', 18, 10);
    doc.setFont('Roboto', 'normal'); doc.setTextColor(100, 110, 120);
    doc.text(`Çıktı Tarihi: ${new Date().toLocaleDateString('tr-TR')} ${new Date().toLocaleTimeString('tr-TR')}`, 192, 10, { align: 'right' });
}

// ── SAYFA FOOTER ──
function addFooter(doc, pageNum, totalPages) {
    const PH = 297, PW = 210;
    doc.setFillColor(248, 250, 252);
    doc.rect(0, PH - 12, PW, 12, 'F');
    doc.setFillColor(200, 210, 220);
    doc.rect(0, PH - 12, PW, 0.5, 'F');
    doc.setFontSize(8); doc.setFont('Roboto', 'normal'); doc.setTextColor(100, 110, 120);
    doc.text('Bu rapor sistem tarafından üretilmiş teknik bir özet belgedir. Resmi evrak yerine geçmez.', 18, PH - 5.5);
    if (pageNum && totalPages) {
        doc.setFont('Roboto', 'bold');
        doc.text(`${pageNum} / ${totalPages}`, PW - 18, PH - 5.5, { align: 'right' });
    }
}

// ── SCRIPT YÜKLEYİCİ ──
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
