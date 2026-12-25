/* ═══════════════════════════════════════════════════════════════
   GeoPath PRO — Editorial Screen-First Dashboard PDF
   Apple/Meta Standards (Landscape, Card-based, Turkish Full Support)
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
        await loadScript('https://cdnjs.cloudflare.com/ajax/libs/html2canvas/1.4.1/html2canvas.min.js');
    }

    toast('📄 Türkçe Fontlar Yükleniyor...', 'inf');
    
    try {
        const { jsPDF } = window.jspdf;
        const doc = new jsPDF({ orientation: 'landscape', unit: 'mm', format: 'a4' });
        
        // ── TÜRKÇE FONT YÜKLEMESİ (Noto Sans — Tam Latin Extended) ──
        await loadTurkishFonts(doc);

        toast('📸 Görseller hazırlanıyor...', 'inf');

        // ── GÖRSELLERİ ÖNCEDEN YAKALA (Sayfa oluşturma sırasında gecikme olmasın) ──
        let mapImgData = null;
        let epImgData = null;
        
        try {
            const mapEl = document.getElementById('map');
            if (mapEl) {
                const canvas = await html2canvas(mapEl, { useCORS: true, logging: false, scale: 2 });
                mapImgData = canvas.toDataURL('image/jpeg', 0.9);
            }
        } catch(e) { console.warn('Harita görüntüsü alınamadı', e); }
        
        try {
            const epCanvas = document.getElementById('ep-canvas');
            if (epCanvas && epCanvas.width > 0) {
                epImgData = epCanvas.toDataURL('image/png');
            }
        } catch(e) { console.warn('Eğim grafiği alınamadı', e); }

        toast('📄 Kurumsal rapor oluşturuluyor...', 'inf');
        
        const PW = 297, PH = 210;
        const ML = 16, MR = 16, MT = 16, MB = 16;
        const CW = PW - ML - MR;
        const FONT = 'NotoSans';

        // Colors
        const C_BG = [248, 250, 252];
        const C_CARD = [255, 255, 255];
        const C_TEXT = [15, 23, 42];
        const C_MUTED = [100, 116, 139];
        const C_ACCENT = [14, 165, 233];
        const C_GREEN = [22, 163, 74];
        const C_RED = [220, 38, 38];
        const C_BORDER = [226, 232, 240];

        // ═══════════════════════════════════════
        // YARDIMCI FONKSİYONLAR
        // ═══════════════════════════════════════
        const drawHeader = (activeSection) => {
            doc.setFillColor(...C_BG);
            doc.rect(0, 0, PW, PH, 'F');
            
            doc.setFont(FONT, 'bold'); doc.setFontSize(10); doc.setTextColor(...C_TEXT);
            doc.text('GEOPATH PRO', ML, MT);
            
            doc.setFont(FONT, 'normal'); doc.setTextColor(...C_MUTED);
            doc.text(`| ${new Date().toLocaleDateString('tr-TR')} Rapor`, ML + 28, MT);

            const nav = ['GENEL', 'MÜHENDİSLİK', 'VERİ & RİSK'];
            let nx = PW - MR;
            for (let i = nav.length - 1; i >= 0; i--) {
                const section = nav[i];
                doc.setFontSize(8);
                doc.setFont(FONT, section === activeSection ? 'bold' : 'normal');
                doc.setTextColor(...(section === activeSection ? C_ACCENT : C_MUTED));
                const tw = doc.getTextWidth(section);
                nx -= tw;
                doc.text(section, nx, MT);
                if (i > 0) { nx -= 6; doc.setFont(FONT, 'normal'); doc.setTextColor(...C_BORDER); doc.text('/', nx, MT); nx -= 3; }
            }
            doc.setDrawColor(...C_BORDER); doc.setLineWidth(0.3);
            doc.line(ML, MT + 4, PW - MR, MT + 4);
        };

        const drawFooter = (pageNum) => {
            doc.setDrawColor(...C_BORDER); doc.setLineWidth(0.3);
            doc.line(ML, PH - MB - 4, PW - MR, PH - MB - 4);
            doc.setFont(FONT, 'bold'); doc.setFontSize(8); doc.setTextColor(...C_MUTED);
            doc.text('ÖN FİZİBİLİTE — KESİN PROJE YERİNE GEÇMEZ', ML, PH - MB + 2);
            doc.text(`SAYFA ${pageNum}`, PW - MR, PH - MB + 2, { align: 'right' });
        };

        const drawCard = (x, y, w, h) => {
            doc.setFillColor(...C_CARD);
            doc.roundedRect(x, y, w, h, 3, 3, 'F');
            doc.setDrawColor(...C_BORDER); doc.setLineWidth(0.3);
            doc.roundedRect(x, y, w, h, 3, 3, 'S');
        };

        const drawMetricCard = (x, y, w, h, title, value, unit, progressPct = null, isBad = false) => {
            drawCard(x, y, w, h);
            doc.setFont(FONT, 'bold'); doc.setFontSize(7); doc.setTextColor(...C_MUTED);
            doc.text(String(title).toUpperCase(), x + 6, y + 8);
            doc.setFont(FONT, 'bold'); doc.setFontSize(18); doc.setTextColor(...C_TEXT);
            const valStr = String(value);
            doc.text(valStr, x + 6, y + 18);
            const vW = doc.getTextWidth(valStr);
            doc.setFont(FONT, 'normal'); doc.setFontSize(9); doc.setTextColor(...C_MUTED);
            doc.text(String(unit), x + 6 + vW + 1, y + 18);
            if (progressPct !== null) {
                const barY = y + h - 6, barW = w - 12;
                doc.setFillColor(...C_BORDER); doc.rect(x + 6, barY, barW, 1.5, 'F');
                doc.setFillColor(...(isBad ? C_RED : C_GREEN)); doc.rect(x + 6, barY, (progressPct / 100) * barW, 1.5, 'F');
            }
        };

        const rt = r.route;
        const cd = r.cost_data;
        const rpt = r.risk_report;

        // ══════════════════════════════════════════════════
        // SAYFA 1: GENEL BAKIŞ + HARİTA GÖRSELİ
        // ══════════════════════════════════════════════════
        let pageNum = 1;
        drawHeader('GENEL');
        
        doc.setFont(FONT, 'bold'); doc.setFontSize(18); doc.setTextColor(...C_TEXT);
        doc.text('Proje Yönetici Özeti', ML, MT + 16);

        // Sol kolon: Metrik kartları
        const col1W = 75;
        let cY = MT + 24;
        
        if (cd) { drawMetricCard(ML, cY, col1W, 28, 'TOPLAM YATIRIM', cd.grand_total, 'Milyon ₺', 100, false); cY += 32; }
        if (rt) { drawMetricCard(ML, cY, col1W, 28, 'GÜZERGAH MESAFESİ', rt.distance_km?.toFixed(2) || '0', 'km', rt.distance_km ? Math.min(100, (rt.distance_km/100)*100) : 0, false); cY += 32; }
        if (rpt) { drawMetricCard(ML, cY, col1W, 28, 'RİSK SKORU', rpt.overall_risk, '/ 100', rpt.overall_risk, rpt.overall_risk > 60); }

        // Sağ kolon: HARİTA GÖRSELİ
        const col2X = ML + col1W + 8;
        const col2W = CW - col1W - 8;
        const mapCardH = PH - MT - MB - 36;
        drawCard(col2X, MT + 24, col2W, mapCardH);
        doc.setFont(FONT, 'bold'); doc.setFontSize(9); doc.setTextColor(...C_MUTED);
        doc.text('Şekil 1: Coğrafi Güzergah Dağılımı', col2X + 6, MT + 31);

        if (mapImgData) {
            const imgPadding = 4;
            const imgW = col2W - imgPadding * 2;
            const imgH = mapCardH - 16;
            doc.addImage(mapImgData, 'JPEG', col2X + imgPadding, MT + 34, imgW, imgH);
        } else {
            doc.setFont(FONT, 'normal'); doc.setFontSize(10); doc.setTextColor(...C_MUTED);
            doc.text('Harita görüntüsü alınamadı', col2X + col2W/2, MT + 70, { align: 'center' });
        }

        drawFooter(pageNum);

        // ══════════════════════════════════════════════════
        // SAYFA 2: MALİYET TABLOSU + EĞİM PROFİLİ
        // ══════════════════════════════════════════════════
        pageNum++;
        doc.addPage();
        drawHeader('GENEL');

        doc.setFont(FONT, 'bold'); doc.setFontSize(18); doc.setTextColor(...C_TEXT);
        doc.text('Maliyet Yapısı ve Topografik Profil', ML, MT + 16);

        // Sol: Maliyet Tablosu
        const costCardW = (CW - 8) * 0.55;
        drawCard(ML, MT + 24, costCardW, PH - MT - MB - 36);
        doc.setFont(FONT, 'bold'); doc.setFontSize(10); doc.setTextColor(...C_TEXT);
        doc.text('Yatırım Maliyet Dağılımı', ML + 6, MT + 32);

        if (cd && cd.items && cd.items.length) {
            const tableRows = cd.items.map(i => {
                const pct = ((parseFloat(i.total) / parseFloat(cd.grand_total)) * 100).toFixed(1);
                return [i.name, `${i.unit}`, `${i.total}`, `%${pct}`];
            });

            doc.autoTable({
                startY: MT + 38,
                margin: { left: ML + 6, right: PW - ML - costCardW + 6 },
                tableWidth: costCardW - 12,
                head: [['Harcama Kalemi', 'Birim Fiyat', 'Toplam (M₺)', 'Pay']],
                body: tableRows,
                foot: [['TOPLAM', '', `${cd.grand_total} M₺`, '']],
                theme: 'plain',
                styles: { font: FONT, fontSize: 8.5, cellPadding: 3.5, textColor: C_TEXT },
                headStyles: { font: FONT, fontStyle: 'bold', fontSize: 8, textColor: C_MUTED },
                footStyles: { font: FONT, fontStyle: 'bold', fontSize: 9, fillColor: [240, 243, 248], textColor: C_TEXT },
                alternateRowStyles: { fillColor: [250, 251, 252] },
                columnStyles: {
                    0: { fontStyle: 'bold', cellWidth: 'auto' },
                    1: { halign: 'right', cellWidth: 25 },
                    2: { halign: 'right', cellWidth: 28, fontStyle: 'bold' },
                    3: { halign: 'right', cellWidth: 18 }
                },
                didDrawCell: (data) => {
                    if (data.section === 'head' || data.section === 'body') {
                        doc.setDrawColor(240, 243, 248); doc.setLineWidth(0.2);
                        doc.line(data.cell.x, data.cell.y + data.cell.height, data.cell.x + data.cell.width, data.cell.y + data.cell.height);
                    }
                }
            });
        }

        // Sağ: Eğim Profili Görseli
        const epCardX = ML + costCardW + 8;
        const epCardW = CW - costCardW - 8;
        drawCard(epCardX, MT + 24, epCardW, PH - MT - MB - 36);
        doc.setFont(FONT, 'bold'); doc.setFontSize(9); doc.setTextColor(...C_MUTED);
        doc.text('Şekil 2: Topografik Yükseklik Profili', epCardX + 6, MT + 31);

        if (epImgData) {
            const imgW = epCardW - 8;
            const imgH = (PH - MT - MB - 36) - 16;
            doc.addImage(epImgData, 'PNG', epCardX + 4, MT + 36, imgW, imgH);
        } else {
            doc.setFont(FONT, 'normal'); doc.setFontSize(10); doc.setTextColor(...C_MUTED);
            doc.text('Eğim profili mevcut değil', epCardX + epCardW/2, MT + 70, { align: 'center' });
        }

        drawFooter(pageNum);

        // ══════════════════════════════════════════════════
        // SAYFA 3: MÜHENDİSLİK STANDARTLARI
        // ══════════════════════════════════════════════════
        pageNum++;
        doc.addPage();
        drawHeader('MÜHENDİSLİK');
        
        doc.setFont(FONT, 'bold'); doc.setFontSize(18); doc.setTextColor(...C_TEXT);
        doc.text('Mühendislik Standartları ve Uygunluk', ML, MT + 16);

        const ew = (CW - 8) / 2;
        drawCard(ML, MT + 24, ew, 110);
        doc.setFont(FONT, 'bold'); doc.setFontSize(10); doc.setTextColor(...C_TEXT);
        doc.text('Geometrik Doğrulama', ML + 6, MT + 32);

        let ey = MT + 42;
        const eRow = (lbl, val, bad = false) => {
            doc.setFont(FONT, 'bold'); doc.setFontSize(8); doc.setTextColor(...C_MUTED);
            doc.text(lbl, ML + 6, ey);
            doc.setFont(FONT, 'bold'); doc.setFontSize(9); doc.setTextColor(...(bad ? C_RED : C_TEXT));
            doc.text(String(val), ML + ew - 6, ey, { align: 'right' });
            ey += 10;
        };

        if (r.horizontal_alignment) {
            const h = r.horizontal_alignment;
            eRow('Yatay Kurp Sayısı', h.curve_count ?? '-');
            eRow('Minimum Kurp Yarıçapı', `${h.min_radius} m`, h.feasibility?.violations?.length > 0);
            eRow('Maks. Defleksiyon Açısı', `${h.max_deflection}°`, h.max_deflection > 120);
        }
        if (r.vertical_alignment) {
            const v = r.vertical_alignment;
            eRow('Düşey Aliyman (VPI)', v.vpi_count ?? '-');
            eRow('Maksimum Boyuna Eğim', `%${v.max_grade_pct?.toFixed(1)}`, v.max_grade_pct > v.grade_limit_pct + 0.05);
            eRow('Tepe / Vadi Kurpları', `${v.crest_count} / ${v.sag_count}`);
        }
        if (rt) {
            eRow('Arazinin En Dik Eğimi', `%${rt.terrain_max_slope_pct}`);
            eRow('Toplam Tırmanma', `${rt.total_ascent_m ?? '-'} m`);
        }
        
        // Sağ kart: Fizibilite Sorunları
        const rightX = ML + ew + 8;
        drawCard(rightX, MT + 24, ew, 110);
        doc.setFont(FONT, 'bold'); doc.setFontSize(10); doc.setTextColor(...C_TEXT);
        doc.text('Fizibilite Sorunları Logu', rightX + 6, MT + 32);

        let issues = [];
        if (r.horizontal_alignment?.feasibility?.violations) issues = issues.concat(r.horizontal_alignment.feasibility.violations);
        if (r.vertical_alignment?.feasibility?.violations) issues = issues.concat(r.vertical_alignment.feasibility.violations);
        if (r.risk_report?.categories) {
            r.risk_report.categories.forEach(c => {
                if (c.level === 'Yüksek' || c.level === 'Kritik') issues.push(`Risk: ${c.name} — ${c.desc}`);
            });
        }

        if (issues.length === 0) {
            doc.setFont(FONT, 'bold'); doc.setFontSize(9); doc.setTextColor(...C_GREEN);
            doc.text('✓ Tüm mühendislik standartları karşılanmıştır.', rightX + 6, MT + 44);
        } else {
            let ry = MT + 44;
            issues.slice(0, 8).forEach(iss => {
                doc.setFillColor(...C_RED);
                doc.circle(rightX + 8, ry - 1.5, 1.5, 'F');
                doc.setFont(FONT, 'normal'); doc.setFontSize(8.5); doc.setTextColor(...C_TEXT);
                const lns = doc.splitTextToSize(String(iss), ew - 16);
                doc.text(lns, rightX + 12, ry);
                ry += lns.length * 5 + 4;
            });
        }

        // Risk notu (alt kart)
        if (rpt) {
            drawCard(ML, MT + 140, CW, 38);
            const gradeColors = { A: C_GREEN, B: [106, 168, 79], C: [234, 179, 8], D: [230, 113, 0], E: C_RED, F: [122, 12, 12] };
            const gc = gradeColors[rpt.grade] || C_MUTED;
            doc.setFillColor(...gc);
            doc.roundedRect(ML + 6, MT + 146, 14, 14, 2, 2, 'F');
            doc.setFont(FONT, 'bold'); doc.setFontSize(14); doc.setTextColor(255, 255, 255);
            doc.text(rpt.grade, ML + 13, MT + 155, { align: 'center' });

            doc.setFont(FONT, 'bold'); doc.setFontSize(11); doc.setTextColor(...C_TEXT);
            doc.text(`Proje Fizibilite Notu: ${rpt.grade_label}`, ML + 24, MT + 152);
            doc.setFont(FONT, 'normal'); doc.setFontSize(9); doc.setTextColor(...C_MUTED);
            doc.text(`Ağırlıklı Risk Skoru: ${rpt.overall_risk}/100`, ML + 24, MT + 158);

            if (rpt.summary) {
                doc.setFont(FONT, 'normal'); doc.setFontSize(8); doc.setTextColor(...C_TEXT);
                const summaryLines = doc.splitTextToSize(rpt.summary, CW - 60);
                doc.text(summaryLines.slice(0, 2), ML + 24, MT + 166);
            }
        }

        drawFooter(pageNum);

        // ══════════════════════════════════════════════════
        // SAYFA 4: VERİ KAYNAKLARI
        // ══════════════════════════════════════════════════
        pageNum++;
        doc.addPage();
        drawHeader('VERİ & RİSK');

        doc.setFont(FONT, 'bold'); doc.setFontSize(18); doc.setTextColor(...C_TEXT);
        doc.text('Mekansal Veri Kaynakları ve Güvenilirlik', ML, MT + 16);

        drawCard(ML, MT + 24, CW, PH - MT - MB - 36);
        
        if (r.data_sources) {
            const srcMap = { elevation: 'Sayısal Yükseklik Modeli (DEM)', slope: 'Eğim Sınıflandırması', hydrology: 'Hidrolojik Şebeke', settlement: 'Meskun Mahaller', vegetation: 'Bitki Örtüsü', landcover: 'Arazi Örtüsü', seismic: 'Sismik Aktivite', seismic_usgs: 'USGS Deprem', seismic_afad: 'AFAD Deprem', soil: 'Zemin ve Jeoloji', fire: 'Termal Anomaliler (Yangın)', road_network: 'Karayolu Ağı' };
            
            const srcRows = Object.entries(r.data_sources).map(([k, v]) => {
                const isSynth = /tahmin|sabit orta/.test(String(v));
                const isDis = String(v).includes('Alınamadı');
                let cat = isSynth ? 'Tahmin' : isDis ? 'Alınamadı' : 'Kurumsal CBS Servisi';
                return [srcMap[k] || k, v, cat];
            });

            doc.autoTable({
                startY: MT + 30,
                margin: { left: ML + 6, right: PW - MR - 6 },
                tableWidth: CW - 12,
                head: [['Coğrafi Katman', 'Sağlayıcı Detayı', 'Servis Durumu']],
                body: srcRows,
                theme: 'plain',
                styles: { font: FONT, fontSize: 8.5, cellPadding: 4, textColor: C_TEXT },
                headStyles: { font: FONT, fontStyle: 'bold', fontSize: 8, textColor: C_MUTED },
                alternateRowStyles: { fillColor: [250, 251, 252] },
                columnStyles: {
                    0: { fontStyle: 'bold', cellWidth: 55 },
                    1: { cellWidth: 'auto' },
                    2: { cellWidth: 40, halign: 'center', fontStyle: 'bold' }
                },
                didDrawCell: (data) => {
                    if (data.section === 'head' || data.section === 'body') {
                        doc.setDrawColor(240, 243, 248); doc.setLineWidth(0.2);
                        doc.line(data.cell.x, data.cell.y + data.cell.height, data.cell.x + data.cell.width, data.cell.y + data.cell.height);
                    }
                    if (data.section === 'body' && data.column.index === 2) {
                        const txt = data.cell.text.join('');
                        const clr = txt.includes('Kurumsal') ? C_GREEN : txt.includes('Alınamadı') ? C_RED : [230, 113, 0];
                        data.doc.setTextColor(...clr);
                    }
                }
            });
        }

        drawFooter(pageNum);

        // ── KAYDET ──
        const nowStr = new Date().toISOString().slice(0, 10);
        doc.save(`GeoPath_Fizibilite_Raporu_${nowStr}.pdf`);
        toast('✅ Kurumsal PDF raporu başarıyla indirildi!', 'ok');

    } catch (err) {
        console.error('PDF Export hatası:', err);
        toast(`PDF hatası: ${err.message}`, 'err');
    }
}

// ══════════════════════════════════════════════════
// TÜRKÇE FONT YÜKLEYİCİ (Noto Sans — Google Fonts)
// ══════════════════════════════════════════════════
// Noto Sans, Google tarafından sunulan ve ç, ş, ğ, ı, ö, ü, İ, Ş, Ğ, Ç, Ö, Ü
// dahil Latin Extended-A/B gliflerini %100 barındıran açık kaynak bir fonttur.
async function loadTurkishFonts(doc) {
    const loadFont = async (url, vfsName, fontName, fontStyle) => {
        try {
            const res = await fetch(url);
            if (!res.ok) throw new Error(`Font HTTP ${res.status}`);
            const blob = await res.blob();
            const b64 = await new Promise(resolve => {
                const reader = new FileReader();
                reader.onload = () => resolve(reader.result.split(',')[1]);
                reader.readAsDataURL(blob);
            });
            doc.addFileToVFS(vfsName, b64);
            doc.addFont(vfsName, fontName, fontStyle);
            return true;
        } catch(e) {
            console.warn(`Font yüklenemedi: ${vfsName}`, e);
            return false;
        }
    };

    // Noto Sans: Google Fonts'un sunduğu en kapsamlı Latin Extended font ailesi
    const NOTO_BASE = 'https://cdn.jsdelivr.net/gh/google/fonts@main/ofl/notosans';
    
    let ok = await loadFont(`${NOTO_BASE}/NotoSans-Regular.ttf`, 'NotoSans-Regular.ttf', 'NotoSans', 'normal');
    if (!ok) {
        // Fallback: pdfmake Roboto
        ok = await loadFont('https://cdnjs.cloudflare.com/ajax/libs/pdfmake/0.2.7/fonts/Roboto/Roboto-Regular.ttf', 'Roboto-Regular.ttf', 'NotoSans', 'normal');
    }

    let ok2 = await loadFont(`${NOTO_BASE}/NotoSans-Bold.ttf`, 'NotoSans-Bold.ttf', 'NotoSans', 'bold');
    if (!ok2) {
        await loadFont('https://cdnjs.cloudflare.com/ajax/libs/pdfmake/0.2.7/fonts/Roboto/Roboto-Medium.ttf', 'Roboto-Medium.ttf', 'NotoSans', 'bold');
    }
    
    doc.setFont('NotoSans');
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
