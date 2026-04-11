/* ═══════════════════════════════════════════════════════════════════
   GeoPath PRO — PDF Dışa Aktarma (Export)
   html2canvas ile panel screenshot → jsPDF ile PDF oluşturma
   ═══════════════════════════════════════════════════════════════════ */

async function exportPDF() {
    if (typeof html2canvas === 'undefined' || typeof jspdf === 'undefined') {
        toast('PDF kütüphaneleri yükleniyor...', 'inf');
        await loadScript('https://cdnjs.cloudflare.com/ajax/libs/html2canvas/1.4.1/html2canvas.min.js');
        await loadScript('https://cdnjs.cloudflare.com/ajax/libs/jspdf/2.5.1/jspdf.umd.min.js');
    }

    toast('📄 PDF oluşturuluyor...', 'inf');

    try {
        const { jsPDF } = window.jspdf;
        const pdf = new jsPDF('p', 'mm', 'a4');
        const pageW = 210, pageH = 297;
        const margin = 15;
        let yPos = margin;

        // ── Kapak ──
        pdf.setFillColor(15, 23, 42);
        pdf.rect(0, 0, pageW, 60, 'F');
        pdf.setFillColor(14, 165, 233);
        pdf.rect(0, 58, pageW, 3, 'F');

        pdf.setTextColor(255, 255, 255);
        pdf.setFontSize(24);
        pdf.text('GeoPath PRO', margin, 28);
        pdf.setFontSize(11);
        pdf.text('Yol İnşaat Güzergah Optimizasyon Raporu', margin, 38);
        pdf.setFontSize(9);
        const now = new Date().toLocaleString('tr-TR');
        pdf.text(`Tarih: ${now}`, margin, 50);

        yPos = 70;
        pdf.setTextColor(30, 30, 30);

        // ── Panel'leri yakala ──
        const panels = [
            { id: 'report-body', title: 'Risk Analizi' },
            { id: 'tech-body', title: 'Teknik Veriler' },
            { id: 'cost-body', title: 'Maliyet Raporu' },
            { id: 'xai-body', title: 'Açıklanabilir AI' },
            { id: 'construction-body', title: 'İnşaat Süresi' },
            { id: 'eia-body', title: 'ÇED Raporu' },
        ];

        for (const panel of panels) {
            const el = document.getElementById(panel.id);
            if (!el || el.querySelector('.fp-empty')) continue;

            try {
                const canvas = await html2canvas(el, {
                    backgroundColor: '#1c1c20',
                    scale: 2,
                    useCORS: true,
                    logging: false,
                });

                const imgData = canvas.toDataURL('image/jpeg', 0.85);
                const imgW = pageW - margin * 2;
                const imgH = (canvas.height / canvas.width) * imgW;

                if (yPos + imgH + 15 > pageH) {
                    pdf.addPage();
                    yPos = margin;
                }

                // Bölüm başlığı
                pdf.setFontSize(13);
                pdf.setTextColor(14, 165, 233);
                pdf.text(panel.title, margin, yPos);
                yPos += 6;
                pdf.setDrawColor(14, 165, 233);
                pdf.line(margin, yPos, pageW - margin, yPos);
                yPos += 4;

                const maxImgH = Math.min(imgH, pageH - yPos - margin);
                pdf.addImage(imgData, 'JPEG', margin, yPos, imgW, maxImgH);
                yPos += maxImgH + 10;
            } catch (e) {
                console.warn(`PDF panel capture hatası (${panel.id}):`, e);
            }
        }

        // ── Footer ──
        const totalPages = pdf.getNumberOfPages();
        for (let i = 1; i <= totalPages; i++) {
            pdf.setPage(i);
            pdf.setFontSize(8);
            pdf.setTextColor(150, 150, 150);
            pdf.text(`GeoPath PRO — Sayfa ${i}/${totalPages}`, margin, pageH - 8);
            pdf.text('Bu rapor otomatik olarak üretilmiştir.', pageW - 80, pageH - 8);
        }

        pdf.save(`GeoPath_Rapor_${new Date().toISOString().slice(0,10)}.pdf`);
        toast('✅ PDF başarıyla oluşturuldu!', 'ok');
    } catch (err) {
        console.error('PDF Export hatası:', err);
        toast('PDF oluşturma hatası', 'err');
    }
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
