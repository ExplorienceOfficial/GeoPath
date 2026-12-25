/**
 * GeoPath PRO — Eğim Profili (Boykesit) Grafiği
 * ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 * Canvas tabanlı interaktif yükseklik profili.
 * Gerçek DEM verisinden çizilir.
 */

(function () {
    'use strict';

    const panel = document.getElementById('elev-profile');
    const canvas = document.getElementById('ep-canvas');
    const tooltip = document.getElementById('ep-tooltip');
    const crosshair = document.getElementById('ep-crosshair');
    const statsEl = document.getElementById('ep-stats');
    const closeBtn = document.getElementById('ep-close');
    const fillBtn = document.getElementById('ep-toggle-fill');
    const gradeBtn = document.getElementById('ep-toggle-grade');
    const wrap = canvas?.parentElement;

    if (!canvas || !panel) return;

    let ctx = canvas.getContext('2d');
    let profileData = []; // [{km, elev, grade, lat, lng}]
    let showFill = true;
    let showGrade = false;
    let earthworksData = null;
    let epMarker = null; // Backend'den gelen toprak işleri hacim verileri

    // ── PUBLIC API ──
    window.showElevationProfile = function (data, earthworks) {
        if (!data || !data.length || data.length < 2) return;
        profileData = data;
        earthworksData = earthworks || null;
        panel.classList.remove('hidden');
        document.body.classList.add('profile-open');
        renderStats();
        requestAnimationFrame(draw);
    };

    window.hideElevationProfile = function () {
        panel.classList.add('hidden');
        document.body.classList.remove('profile-open');
        profileData = [];
        earthworksData = null;
        if (epMarker && window.map) { window.map.removeLayer(epMarker); epMarker = null; }
    };

    // ── CLOSE ──
    closeBtn?.addEventListener('click', () => window.hideElevationProfile());

    // ── TOGGLE BUTTONS ──
    fillBtn?.addEventListener('click', () => {
        showFill = !showFill;
        fillBtn.classList.toggle('active', showFill);
        draw();
    });
    gradeBtn?.addEventListener('click', () => {
        showGrade = !showGrade;
        gradeBtn.classList.toggle('active', showGrade);
        draw();
    });

    // ── STATS ──
    function renderStats() {
        if (!statsEl || !profileData.length) return;
        const elevs = profileData.map(p => p.elev);
        const minE = Math.min(...elevs);
        const maxE = Math.max(...elevs);
        const totalKm = profileData[profileData.length - 1].km;
        const maxGrade = Math.max(...profileData.map(p => Math.abs(p.grade)));

        let earthworksHtml = '';
        
        if (earthworksData) {
            // Gerçek m³ cinsinden hesaplanan toprak işleri verisi varsa onu kullan
            const cut = earthworksData.total_cut_m3.toLocaleString('tr-TR');
            const geomFill = earthworksData.total_fill_geometric_m3.toLocaleString('tr-TR');
            const subFill = earthworksData.total_fill_subgrade_m3.toLocaleString('tr-TR');
            const totalFillReq = earthworksData.total_fill_required_m3.toLocaleString('tr-TR');
            const sf = earthworksData.shrinkage_factor * 100;
            
            earthworksHtml = `
                <span class="ep-stat-badge" style="background:rgba(239,68,68,0.1); color:#ef4444;" title="Toplam Yarma Hacmi (Geometrik)">
                    <span class="material-icons-round">south_west</span>
                    Yarma ${cut} m³
                </span>
                <span class="ep-stat-badge" style="background:rgba(16,185,129,0.1); color:#10b981;" title="Geometrik Dolgu: ${geomFill} m³ | Altyapı/Platform Dolgusu: ${subFill} m³ | Sıkışma Faktörü: %${sf}">
                    <span class="material-icons-round">north_east</span>
                    Gerekli Dolgu ${totalFillReq} m³
                </span>
            `;
        } else {
            // Eski yüzeysel (sadece çizgi farkı) hesaplama (Geriye dönük uyumluluk)
            let totalCut = 0, totalFill = 0;
            for (let i = 1; i < profileData.length; i++) {
                if (profileData[i].road_elev !== undefined) {
                    const diff = profileData[i].elev - profileData[i].road_elev;
                    if (diff > 0.5) totalCut += diff;
                    else if (diff < -0.5) totalFill += Math.abs(diff);
                }
            }
            earthworksHtml = `
                <span class="ep-stat-badge" style="background:rgba(239,68,68,0.1); color:#ef4444;" title="Tahmini Toplam Yarma (Dikey Fark)">
                    <span class="material-icons-round">south_west</span>
                    Yarma ${totalCut.toFixed(0)}m
                </span>
                <span class="ep-stat-badge" style="background:rgba(16,185,129,0.1); color:#10b981;" title="Tahmini Toplam Dolgu (Dikey Fark)">
                    <span class="material-icons-round">north_east</span>
                    Dolgu ${totalFill.toFixed(0)}m
                </span>
            `;
        }

        statsEl.innerHTML = `
            <span class="ep-stat-badge ep-blue" title="Güzergah Uzunluğu">
                <span class="material-icons-round">straighten</span>
                ${totalKm.toFixed(1)} km
            </span>
            <span class="ep-stat-badge ep-green" title="Min/Max Zemin Kotu">
                <span class="material-icons-round">terrain</span>
                ${minE.toFixed(0)}m — ${maxE.toFixed(0)}m
            </span>
            <span class="ep-stat-badge ${maxGrade > 12 ? 'ep-red' : maxGrade > 6 ? '' : 'ep-green'}" title="Maksimum Eğim">
                <span class="material-icons-round">speed</span>
                Maks %${maxGrade.toFixed(1)}
            </span>
            ${earthworksHtml}
        `;
    }

    // ── DRAW ──
    function draw() {
        if (!profileData.length) return;

        const dpr = window.devicePixelRatio || 1;
        const rect = wrap.getBoundingClientRect();
        canvas.width = rect.width * dpr;
        canvas.height = rect.height * dpr;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

        const W = rect.width;
        const H = rect.height;

        const padL = 52, padR = 16, padT = 16, padB = 32;
        const plotW = W - padL - padR;
        const plotH = H - padT - padB;

        const kmMin = profileData[0].km;
        const kmMax = profileData[profileData.length - 1].km;
        const elevs = profileData.map(p => p.elev);
        const eMin = Math.min(...elevs);
        const eMax = Math.max(...elevs);
        const ePad = Math.max((eMax - eMin) * 0.1, 5);
        const eBot = eMin - ePad;
        const eTop = eMax + ePad;

        function xOf(km) { return padL + (km - kmMin) / (kmMax - kmMin) * plotW; }
        function yOf(e)  { return padT + (1 - (e - eBot) / (eTop - eBot)) * plotH; }

        // Detect theme
        const isDark = document.body.classList.contains('dark-theme');
        const gridColor = isDark ? 'rgba(255,255,255,0.06)' : 'rgba(0,0,0,0.06)';
        const textColor = isDark ? 'rgba(255,255,255,0.45)' : 'rgba(0,0,0,0.45)';
        const lineColor = isDark ? '#38bdf8' : '#0284c7';
        const fillTop = isDark ? 'rgba(56,189,248,0.25)' : 'rgba(2,132,199,0.18)';
        const fillBot = isDark ? 'rgba(56,189,248,0.02)' : 'rgba(2,132,199,0.02)';
        const gradeLineColor = isDark ? 'rgba(251,191,36,0.7)' : 'rgba(217,119,6,0.6)';
        const gradeDangerColor = 'rgba(239,68,68,0.6)';

        ctx.clearRect(0, 0, W, H);

        // ── GRID ──
        ctx.strokeStyle = gridColor;
        ctx.lineWidth = 0.5;
        ctx.setLineDash([4, 4]);

        // Horizontal grid lines + Y labels (elevation)
        const eSteps = niceSteps(eBot, eTop, 5);
        ctx.font = '10px Inter, system-ui, sans-serif';
        ctx.textAlign = 'right';
        ctx.fillStyle = textColor;
        for (const e of eSteps) {
            const y = yOf(e);
            if (y < padT || y > padT + plotH) continue;
            ctx.beginPath();
            ctx.moveTo(padL, y);
            ctx.lineTo(padL + plotW, y);
            ctx.stroke();
            ctx.fillText(`${Math.round(e)}m`, padL - 6, y + 3);
        }

        // Vertical grid lines + X labels (km)
        ctx.textAlign = 'center';
        const xSteps = niceSteps(kmMin, kmMax, 8);
        for (const km of xSteps) {
            const x = xOf(km);
            if (x < padL || x > padL + plotW) continue;
            ctx.beginPath();
            ctx.moveTo(x, padT);
            ctx.lineTo(x, padT + plotH);
            ctx.stroke();
            ctx.fillText(`${km.toFixed(1)} km`, x, H - padB + 16);
        }

        ctx.setLineDash([]);

        // ── ELEVATION FILL ──
        if (showFill) {
            const grad = ctx.createLinearGradient(0, padT, 0, padT + plotH);
            grad.addColorStop(0, fillTop);
            grad.addColorStop(1, fillBot);

            ctx.beginPath();
            ctx.moveTo(xOf(profileData[0].km), padT + plotH);
            for (const p of profileData) {
                ctx.lineTo(xOf(p.km), yOf(p.elev));
            }
            ctx.lineTo(xOf(profileData[profileData.length - 1].km), padT + plotH);
            ctx.closePath();
            ctx.fillStyle = grad;
            ctx.fill();
        }

        // ── ELEVATION LINE (TERRAIN) ──
        ctx.beginPath();
        ctx.moveTo(xOf(profileData[0].km), yOf(profileData[0].elev));
        for (let i = 1; i < profileData.length; i++) {
            ctx.lineTo(xOf(profileData[i].km), yOf(profileData[i].elev));
        }
        ctx.strokeStyle = isDark ? 'rgba(255,255,255,0.4)' : 'rgba(0,0,0,0.3)'; // Terrain line is greyish
        ctx.lineWidth = 1.5;
        ctx.lineJoin = 'round';
        ctx.stroke();

        // ── ROAD ELEVATION LINE (PROJECT) ──
        if (profileData[0].road_elev !== undefined) {
            ctx.beginPath();
            ctx.moveTo(xOf(profileData[0].km), yOf(profileData[0].road_elev));
            for (let i = 1; i < profileData.length; i++) {
                ctx.lineTo(xOf(profileData[i].km), yOf(profileData[i].road_elev));
            }
            ctx.strokeStyle = isDark ? '#ef4444' : '#dc2626'; // Road line is red
            ctx.lineWidth = 2.5;
            ctx.lineJoin = 'round';
            ctx.stroke();
        }

        // ── GRADE LINE (optional) ──
        if (showGrade && profileData.length > 1) {
            const grades = profileData.map(p => Math.abs(p.grade));
            const gMax = Math.max(...grades, 1);

            ctx.beginPath();
            for (let i = 0; i < profileData.length; i++) {
                const x = xOf(profileData[i].km);
                const gNorm = Math.abs(profileData[i].grade) / gMax;
                const y = padT + plotH - gNorm * plotH;
                if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
            }
            ctx.strokeStyle = gradeLineColor;
            ctx.lineWidth = 1.5;
            ctx.setLineDash([3, 3]);
            ctx.stroke();
            ctx.setLineDash([]);

            // Grade danger zones (> 8%)
            for (let i = 0; i < profileData.length - 1; i++) {
                if (Math.abs(profileData[i].grade) > 8) {
                    const x1 = xOf(profileData[i].km);
                    const x2 = xOf(profileData[Math.min(i + 1, profileData.length - 1)].km);
                    ctx.fillStyle = gradeDangerColor;
                    ctx.globalAlpha = 0.15;
                    ctx.fillRect(x1, padT, x2 - x1, plotH);
                    ctx.globalAlpha = 1;
                }
            }
        }

        // ── START / END MARKERS ──
        const startX = xOf(profileData[0].km);
        const startY = yOf(profileData[0].elev);
        const endX = xOf(profileData[profileData.length - 1].km);
        const endY = yOf(profileData[profileData.length - 1].elev);

        drawDot(ctx, startX, startY, 5, '#10b981');
        drawDot(ctx, endX, endY, 5, '#ef4444');

        // Store layout for interactivity
        canvas._layout = { padL, padR, padT, padB, plotW, plotH, kmMin, kmMax, eBot, eTop, xOf, yOf };
    }

    function drawDot(ctx, x, y, r, color) {
        ctx.beginPath();
        ctx.arc(x, y, r, 0, Math.PI * 2);
        ctx.fillStyle = color;
        ctx.fill();
        ctx.strokeStyle = '#fff';
        ctx.lineWidth = 1.5;
        ctx.stroke();
    }

    function niceSteps(min, max, approxCount) {
        const range = max - min;
        if (range <= 0) return [min];
        const rough = range / approxCount;
        const mag = Math.pow(10, Math.floor(Math.log10(rough)));
        let step;
        if (rough / mag < 1.5) step = mag;
        else if (rough / mag < 3.5) step = mag * 2;
        else if (rough / mag < 7.5) step = mag * 5;
        else step = mag * 10;
        const steps = [];
        let v = Math.ceil(min / step) * step;
        while (v <= max) { steps.push(v); v += step; }
        return steps;
    }

    // ── INTERACTION: Tooltip + Crosshair + Map marker ──
    wrap?.addEventListener('mousemove', (e) => {
        if (!profileData.length || !canvas._layout) return;

        const rect = wrap.getBoundingClientRect();
        const mx = e.clientX - rect.left;
        const my = e.clientY - rect.top;
        const { padL, plotW, plotH, padT, kmMin, kmMax, xOf, yOf } = canvas._layout;

        if (mx < padL || mx > padL + plotW) {
            tooltip.style.display = 'none';
            crosshair.style.display = 'none';
            return;
        }

        const kmHover = kmMin + (mx - padL) / plotW * (kmMax - kmMin);

        // Find nearest data point
        let closest = profileData[0], closestDist = Infinity;
        for (const p of profileData) {
            const d = Math.abs(p.km - kmHover);
            if (d < closestDist) { closestDist = d; closest = p; }
        }

        // Crosshair
        crosshair.style.display = 'block';
        crosshair.style.left = xOf(closest.km) + 'px';

        // Tooltip
        const gradeAbs = Math.abs(closest.grade);
        let gradeClass = 'flat', gradeLabel = 'Düz';
        if (gradeAbs > 8) { gradeClass = 'steep'; gradeLabel = 'Dik'; }
        else if (gradeAbs > 3) { gradeClass = 'moderate'; gradeLabel = 'Orta'; }

        let cfText = "";
        if (closest.road_elev !== undefined) {
            const diff = closest.elev - closest.road_elev;
            if (diff > 0.5) cfText = `<div style="color:#ef4444;">Yarma: <b>${diff.toFixed(1)} m</b></div>`;
            else if (diff < -0.5) cfText = `<div style="color:#10b981;">Dolgu: <b>${Math.abs(diff).toFixed(1)} m</b></div>`;
            else cfText = `<div style="color:#a8a29e;">Tesviye (~0 m)</div>`;
        }

        tooltip.innerHTML = `
            <div><b>KM ${closest.km.toFixed(2)}</b></div>
            <div>Arazi Kotu: <b>${closest.elev.toFixed(1)} m</b></div>
            ${closest.road_elev !== undefined ? `<div>Proje Kotu: <b style="color:#ef4444;">${closest.road_elev.toFixed(1)} m</b></div>` : ''}
            ${cfText}
            <div style="margin-top:4px; border-top:1px solid rgba(255,255,255,0.1); padding-top:4px;">Yol Eğimi: <span class="ep-tt-grade ${gradeClass}">%${closest.grade.toFixed(1)} (${gradeLabel})</span></div>
        `;
        tooltip.style.display = 'block';

        // Position tooltip to avoid overflow
        const ttW = tooltip.offsetWidth;
        const ttH = tooltip.offsetHeight;
        let ttLeft = xOf(closest.km) + 12;
        let ttTop = yOf(closest.elev) - ttH - 10;

        if (ttLeft + ttW > rect.width - 8) ttLeft = xOf(closest.km) - ttW - 12;
        if (ttTop < 4) ttTop = yOf(closest.elev) + 12;

        tooltip.style.left = ttLeft + 'px';
        tooltip.style.top = ttTop + 'px';

        // Show marker on map
        if (window.map && window.L && closest.lat && closest.lng) {
            const pos = [closest.lat, closest.lng];
            if (!epMarker) {
                epMarker = L.circleMarker(pos, {
                    radius: 6, color: '#0ea5e9', fillColor: '#0ea5e9',
                    fillOpacity: 1, weight: 2, className: 'ep-map-dot'
                }).addTo(window.map);
            } else {
                epMarker.setLatLng(pos);
            }
        }
    });

    wrap?.addEventListener('mouseleave', () => {
        tooltip.style.display = 'none';
        crosshair.style.display = 'none';
        if (epMarker && window.map) { window.map.removeLayer(epMarker); epMarker = null; }
    });

    // Click on chart → fly to that point on map
    wrap?.addEventListener('click', (e) => {
        if (!profileData.length || !canvas._layout) return;

        const rect = wrap.getBoundingClientRect();
        const mx = e.clientX - rect.left;
        const { padL, plotW, kmMin, kmMax } = canvas._layout;

        if (mx < padL || mx > padL + plotW) return;

        const kmHover = kmMin + (mx - padL) / plotW * (kmMax - kmMin);
        let closest = profileData[0], closestDist = Infinity;
        for (const p of profileData) {
            const d = Math.abs(p.km - kmHover);
            if (d < closestDist) { closestDist = d; closest = p; }
        }
        if (closest.lat && closest.lng && window.map) {
            window.map.flyTo([closest.lat, closest.lng], 15, { duration: 0.6 });
        }
    });

    // ── RESIZE ──
    window.addEventListener('resize', () => {
        if (!panel.classList.contains('hidden')) requestAnimationFrame(draw);
    });

})();
