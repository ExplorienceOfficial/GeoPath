/* ═══════════════════════════════════════════════════════════════════════
   GeoPath PRO — Road Renderer Module
   Gerçekçi asfalt görünümü, zoom-adaptif yol genişliği,
   Köprü / Tünel / Kavşak özel görselleri
   ═══════════════════════════════════════════════════════════════════════ */

const GeoRoadRenderer = (() => {

    // ── RENK PALETİ ──
    const COLORS = {
        // Asfalt
        asphalt:        '#1a1a1a',   // Gerçek siyah asfalt
        asphaltEdge:    '#111111',   // Kenar bordür (daha koyu)
        shoulder:       '#3a3a3a',   // Banket (biraz açık gri)
        shadow:         '#000000',   // Dış gölge

        // Yol çizgileri
        whiteLine:      '#e8e8e8',   // Beyaz şerit çizgisi
        yellowLine:     '#f5c542',   // Sarı orta çizgi (refüj)
        edgeLine:       '#d4d4d4',   // Kenar çizgisi (kesintisiz beyaz)

        // Köprü
        bridgeDeck:     '#b0b8c4',   // Köprü tabliyesi (beton gri)
        bridgeRail:     '#2d3748',   // Korkuluk (koyu çelik)
        bridgePost:     '#4a5568',   // Korkuluk dikmeleri
        bridgeShadow:   '#1a202c',   // Köprü alt gölge

        // Tünel
        tunnelBody:     '#1e1e2e',   // Tünel gövdesi (koyu mor-siyah)
        tunnelPortal:   '#f97316',   // Portal çerçevesi (turuncu)
        tunnelLining:   '#374151',   // Tünel kaplaması

        // Kavşak
        junctionRing:   '#f8fafc',   // Kavşak dış halka (beyaz bordür)
        junctionIsland: '#22c55e',   // Kavşak ada (yeşil)
        junctionInner:  '#16a34a',   // İç yeşil alan
        junctionOuter:  '#475569',   // Dış gri halka
    };

    // ── ZOOM SEVİYESİ DETAY KATEGORİLERİ ──
    const DETAIL_LEVELS = {
        MINIMAL:  0,  // zoom ≤ 10 → sadece tek çizgi
        LOW:      1,  // zoom 11-12 → asfalt + kenar
        MEDIUM:   2,  // zoom 13-14 → asfalt + kenar + şerit çizgileri
        HIGH:     3,  // zoom 15-16 → tam detay
        ULTRA:    4,  // zoom ≥ 17 → maksimum detay
    };

    function _getDetailLevel(zoom) {
        if (zoom <= 10) return DETAIL_LEVELS.MINIMAL;
        if (zoom <= 12) return DETAIL_LEVELS.LOW;
        if (zoom <= 14) return DETAIL_LEVELS.MEDIUM;
        if (zoom <= 16) return DETAIL_LEVELS.HIGH;
        return DETAIL_LEVELS.ULTRA;
    }

    // ── METRE → PİKSEL DÖNÜŞÜMÜ ──
    function metersToPixels(meters, map) {
        const zoom = map.getZoom();
        const lat = map.getCenter().lat;
        const metersPerPixel = 156543.03392 * Math.cos(lat * Math.PI / 180) / Math.pow(2, zoom);
        return Math.max(1, meters / metersPerPixel);
    }

    // ── POLYLINE YARDIMCISI ──
    function _addLine(coords, layerGroup, opts) {
        const line = L.polyline(coords, {
            color:     opts.color     || COLORS.asphalt,
            weight:    opts.weight    || 4,
            opacity:   opts.opacity   || 1,
            dashArray: opts.dashArray || null,
            lineCap:   opts.lineCap   || 'round',
            lineJoin:  opts.lineJoin  || 'round',
            className: opts.className || '',
        }).addTo(layerGroup);

        // Zoom-adaptif güncelleme için metadata sakla
        line._geoRoad = {
            baseMeters:  opts.baseMeters  || 0,
            minWeight:   opts.minWeight   || 1,
            category:    opts.category    || 'road',
            minDetail:   opts.minDetail   ?? DETAIL_LEVELS.MINIMAL,
        };

        return line;
    }

    // ═══════════════════════════════════════════
    // 1. GERÇEKÇİ ASFALT YOL ÇİZİMİ
    // ═══════════════════════════════════════════
    function drawAsphaltRoad(coords, layerGroup, lanes, roadClass) {
        if (!coords || coords.length < 2) return;

        lanes = parseInt(lanes, 10);
        if (isNaN(lanes) || lanes < 1) lanes = 2; // Default fallback

        const laneWidth   = 3.5;   // metre (KGM standart)
        const shoulderW   = _getShoulderWidth(roadClass);
        const edgeLineW   = 0.15;  // metre
        const laneLineW   = 0.12;  // metre

        const asphaltW = lanes * laneWidth;           // Toplam asfalt genişliği
        const platformW = asphaltW + shoulderW * 2;   // Platform (banket dahil)

        // Görsel büyütme çarpanı (haritada çok küçük kalmasın)
        const vis = 3.0;

        // ── Katman 1: Dış Gölge ──
        _addLine(coords, layerGroup, {
            color: COLORS.shadow, opacity: 0.25,
            baseMeters: (platformW + 4) * vis, minWeight: 7,
            category: 'shadow', minDetail: DETAIL_LEVELS.MINIMAL,
        });

        // ── Katman 2: Banket (Shoulder) ──
        _addLine(coords, layerGroup, {
            color: COLORS.shoulder, opacity: 0.9,
            baseMeters: platformW * vis, minWeight: 6,
            category: 'shoulder', minDetail: DETAIL_LEVELS.LOW,
        });

        // ── Katman 3: Ana Asfalt Zemin ──
        _addLine(coords, layerGroup, {
            color: COLORS.asphalt, opacity: 1,
            baseMeters: asphaltW * vis, minWeight: 5,
            category: 'asphalt', minDetail: DETAIL_LEVELS.MINIMAL,
        });

        // ── Katman 4: Kenar Çizgileri (Kesintisiz Beyaz) ──
        _addLine(coords, layerGroup, {
            color: COLORS.edgeLine, opacity: 0.85,
            baseMeters: (asphaltW + edgeLineW * 2) * vis, minWeight: 4,
            dashArray: null, // Kesintisiz
            category: 'edgeLine', minDetail: DETAIL_LEVELS.MEDIUM,
        });

        // ── Katman 4b: İç asfalt (kenar çizgisinin üzerine asfalt döşe) ──
        _addLine(coords, layerGroup, {
            color: COLORS.asphalt, opacity: 1,
            baseMeters: (asphaltW - edgeLineW * 4) * vis, minWeight: 3,
            category: 'asphaltInner', minDetail: DETAIL_LEVELS.MEDIUM,
        });

        // ── Katman 5: Şerit Ayırıcı Çizgiler (Kesikli Beyaz) ──
        if (lanes > 1) {
            _addLine(coords, layerGroup, {
                color: COLORS.whiteLine, opacity: 0.75,
                dashArray: '12, 18',
                baseMeters: asphaltW * 0.6 * vis, minWeight: 2,
                category: 'laneLine', minDetail: DETAIL_LEVELS.MEDIUM,
            });
        }

        // ── Katman 6: Orta Ayırıcı ──
        const isDivided = _isDividedRoad(roadClass, lanes);
        if (isDivided) {
            // Bölünmüş yol: Çift sarı çizgi
            // Dış sarı
            _addLine(coords, layerGroup, {
                color: COLORS.yellowLine, opacity: 0.9,
                baseMeters: 3.0 * vis, minWeight: 2,
                category: 'medianOuter', minDetail: DETAIL_LEVELS.MEDIUM,
            });
            // İç siyah (boşluk)
            _addLine(coords, layerGroup, {
                color: COLORS.asphalt, opacity: 1,
                baseMeters: 1.8 * vis, minWeight: 1,
                category: 'medianGap', minDetail: DETAIL_LEVELS.HIGH,
            });
            // İç sarı
            _addLine(coords, layerGroup, {
                color: COLORS.yellowLine, opacity: 0.9,
                baseMeters: 1.0 * vis, minWeight: 1,
                category: 'medianInner', minDetail: DETAIL_LEVELS.HIGH,
            });
        } else if (lanes >= 2) {
            // Bölünmemiş: Kesikli beyaz orta çizgi
            _addLine(coords, layerGroup, {
                color: COLORS.whiteLine, opacity: 0.6,
                dashArray: '10, 20',
                baseMeters: laneLineW * 30 * vis, minWeight: 1,
                category: 'centerLine', minDetail: DETAIL_LEVELS.MEDIUM,
            });
        }
    }

    // ═══════════════════════════════════════════
    // 2. KÖPRÜ GÖRSELİ
    // ═══════════════════════════════════════════
    function drawBridge(structureCoords, layerGroup, cpData) {
        if (!structureCoords || structureCoords.length < 2) return;
        const vis = 3.0;

        // ── Köprü alt gölge (yere düşen geniş gölge) ──
        _addLine(structureCoords, layerGroup, {
            color: COLORS.bridgeShadow, opacity: 0.35,
            baseMeters: 30 * vis, minWeight: 14,
            lineCap: 'butt', lineJoin: 'round',
            category: 'bridgeShadow', minDetail: DETAIL_LEVELS.LOW,
        });

        // ── Köprü tabliyesi (beton zemin) ──
        _addLine(structureCoords, layerGroup, {
            color: COLORS.bridgeDeck, opacity: 1,
            baseMeters: 22 * vis, minWeight: 11,
            lineCap: 'butt', lineJoin: 'round',
            category: 'bridgeDeck', minDetail: DETAIL_LEVELS.MINIMAL,
        });

        // ── Köprü asfalt kaplama ──
        _addLine(structureCoords, layerGroup, {
            color: COLORS.asphalt, opacity: 1,
            baseMeters: 16 * vis, minWeight: 8,
            lineCap: 'butt', lineJoin: 'round',
            category: 'bridgeAsphalt', minDetail: DETAIL_LEVELS.MINIMAL,
        });

        // ── Şerit çizgileri (köprü üzerinde de devam eder) ──
        _addLine(structureCoords, layerGroup, {
            color: COLORS.whiteLine, opacity: 0.7,
            dashArray: '10, 16',
            baseMeters: 10 * vis, minWeight: 3,
            lineCap: 'butt',
            category: 'bridgeLane', minDetail: DETAIL_LEVELS.MEDIUM,
        });

        // ── Sol korkuluk (koyu çelik çizgi) ──
        _addLine(structureCoords, layerGroup, {
            color: COLORS.bridgeRail, opacity: 0.95,
            baseMeters: 23 * vis, minWeight: 12,
            lineCap: 'butt', lineJoin: 'round',
            category: 'bridgeRailOuter', minDetail: DETAIL_LEVELS.LOW,
        });

        // ── Korkuluk iç boşluğu (tabliyeye geri dön) ──
        _addLine(structureCoords, layerGroup, {
            color: COLORS.bridgeDeck, opacity: 1,
            baseMeters: 21 * vis, minWeight: 10,
            lineCap: 'butt', lineJoin: 'round',
            category: 'bridgeRailInner', minDetail: DETAIL_LEVELS.LOW,
        });

        // ── Korkuluk dikmeleri (ızgara efekti) ──
        _addLine(structureCoords, layerGroup, {
            color: COLORS.bridgePost, opacity: 0.5,
            dashArray: '2, 10',
            baseMeters: 23 * vis, minWeight: 12,
            lineCap: 'butt',
            category: 'bridgePosts', minDetail: DETAIL_LEVELS.HIGH,
        });

        // ── Köprü başlangıç ve bitiş portalları ──
        const startLL = structureCoords[0];
        const endLL   = structureCoords[structureCoords.length - 1];

        _addBridgePortalMarker(startLL, layerGroup, cpData, 'start');
        _addBridgePortalMarker(endLL, layerGroup, cpData, 'end');
    }

    function _addBridgePortalMarker(latlng, layerGroup, cpData, position) {
        const html = `
<div class="geo-structure-marker geo-bridge-marker">
    <div class="gsm-icon-ring" style="background: linear-gradient(135deg, #3b82f6, #1e40af);">
        <span class="material-icons-round" style="font-size:16px; color:#fff;">
            ${position === 'start' ? 'login' : 'logout'}
        </span>
    </div>
</div>`;

        const icon = L.divIcon({
            html: html,
            className: 'geo-structure-icon-wrapper',
            iconSize: [32, 32],
            iconAnchor: [16, 16],
        });

        const km = cpData?.km || '?';
        const title = cpData?.title || 'Köprü';
        const desc = cpData?.description || '';

        const popupHtml = `
<div class="geo-structure-popup geo-bridge-popup">
    <div class="gsp-header">
        <span class="material-icons-round" style="color:#3b82f6; font-size:22px;">domain</span>
        <div>
            <div class="gsp-title">${title}</div>
            <div class="gsp-km">KM ${km}</div>
        </div>
    </div>
    <div class="gsp-body">${desc}</div>
    <div class="gsp-specs">
        <span><span class="material-icons-round" style="font-size:14px;">straighten</span> Yapı: Viyadük / Köprü</span>
        <span><span class="material-icons-round" style="font-size:14px;">engineering</span> Poz 21.xxx</span>
    </div>
</div>`;

        L.marker(latlng, { icon })
            .addTo(layerGroup)
            .bindPopup(popupHtml, { className: 'geo-structure-popup-wrapper', autoPan: false, offset: [0, -8] });
    }

    // ═══════════════════════════════════════════
    // 3. TÜNEL GÖRSELİ
    // ═══════════════════════════════════════════
    function drawTunnel(structureCoords, layerGroup, cpData) {
        if (!structureCoords || structureCoords.length < 2) return;
        const vis = 3.0;

        // ── Tünel dış kaplaması (kaya/beton) ──
        _addLine(structureCoords, layerGroup, {
            color: COLORS.tunnelLining, opacity: 0.7,
            baseMeters: 22 * vis, minWeight: 10,
            lineCap: 'butt', lineJoin: 'round',
            category: 'tunnelLining', minDetail: DETAIL_LEVELS.LOW,
        });

        // ── Tünel iç boşluğu (koyu) ──
        _addLine(structureCoords, layerGroup, {
            color: COLORS.tunnelBody, opacity: 0.85,
            baseMeters: 16 * vis, minWeight: 7,
            lineCap: 'butt', lineJoin: 'round',
            category: 'tunnelBody', minDetail: DETAIL_LEVELS.MINIMAL,
        });

        // ── Tünel aydınlatma çizgileri (turuncu ince kesikli) ──
        _addLine(structureCoords, layerGroup, {
            color: COLORS.tunnelPortal, opacity: 0.5,
            dashArray: '4, 14',
            baseMeters: 18 * vis, minWeight: 8,
            lineCap: 'butt',
            category: 'tunnelLights', minDetail: DETAIL_LEVELS.MEDIUM,
        });

        // ── Tünel iç şerit çizgileri ──
        _addLine(structureCoords, layerGroup, {
            color: COLORS.whiteLine, opacity: 0.5,
            dashArray: '8, 20',
            baseMeters: 8 * vis, minWeight: 2,
            lineCap: 'butt',
            category: 'tunnelLane', minDetail: DETAIL_LEVELS.MEDIUM,
        });

        // ── Portal markerları ──
        const startLL = structureCoords[0];
        const endLL   = structureCoords[structureCoords.length - 1];
        _addTunnelPortalMarker(startLL, layerGroup, cpData, 'entry');
        _addTunnelPortalMarker(endLL, layerGroup, cpData, 'exit');
    }

    function _addTunnelPortalMarker(latlng, layerGroup, cpData, position) {
        const labelText = position === 'entry' ? 'GİRİŞ' : 'ÇIKIŞ';
        const html = `
<div class="geo-structure-marker geo-tunnel-marker">
    <div class="gsm-icon-ring" style="background: linear-gradient(135deg, #f97316, #c2410c);">
        <span class="material-icons-round" style="font-size:14px; color:#fff;">
            ${position === 'entry' ? 'tunnel' : 'tunnel'}
        </span>
    </div>
    <div class="gsm-label">${labelText}</div>
</div>`;

        const icon = L.divIcon({
            html: html,
            className: 'geo-structure-icon-wrapper',
            iconSize: [48, 40],
            iconAnchor: [24, 20],
        });

        const km = cpData?.km || '?';
        const title = cpData?.title || 'Tünel';
        const desc = cpData?.description || '';

        const popupHtml = `
<div class="geo-structure-popup geo-tunnel-popup">
    <div class="gsp-header">
        <span class="material-icons-round" style="color:#f97316; font-size:22px;">tunnel</span>
        <div>
            <div class="gsp-title">${title}</div>
            <div class="gsp-km">KM ${km}</div>
        </div>
    </div>
    <div class="gsp-body">${desc}</div>
    <div class="gsp-specs">
        <span><span class="material-icons-round" style="font-size:14px;">straighten</span> Yapı: Tünel / Yarma</span>
        <span><span class="material-icons-round" style="font-size:14px;">engineering</span> Poz 17.xxx</span>
    </div>
</div>`;

        L.marker(latlng, { icon })
            .addTo(layerGroup)
            .bindPopup(popupHtml, { className: 'geo-structure-popup-wrapper', autoPan: false, offset: [0, -8] });
    }

    // ═══════════════════════════════════════════
    // 4. KAVŞAK GÖRSELİ (DÖNER KAVŞAK)
    // ═══════════════════════════════════════════
    function drawJunction(latlng, layerGroup, cpData) {
        if (!latlng) return;
        const lat = latlng[0] || latlng.lat;
        const lng = latlng[1] || latlng.lng;

        // ── Dış asfalt halka ──
        L.circleMarker([lat, lng], {
            radius: 9,
            color: COLORS.asphaltEdge,
            weight: 3,
            fillColor: COLORS.asphalt,
            fillOpacity: 1,
            opacity: 1,
        }).addTo(layerGroup);

        // ── Beyaz bordür çizgisi ──
        L.circleMarker([lat, lng], {
            radius: 9,
            color: COLORS.junctionRing,
            weight: 1,
            fill: false,
            opacity: 0.9,
            dashArray: '2, 3',
        }).addTo(layerGroup);

        // ── İç ada (yeşil) ──
        L.circleMarker([lat, lng], {
            radius: 4,
            color: COLORS.junctionRing,
            weight: 1,
            fillColor: COLORS.junctionIsland,
            fillOpacity: 0.9,
            opacity: 1,
        }).addTo(layerGroup);

        // ── İç ada merkez ──
        L.circleMarker([lat, lng], {
            radius: 2,
            color: COLORS.junctionInner,
            weight: 0,
            fillColor: COLORS.junctionInner,
            fillOpacity: 0.8,
        }).addTo(layerGroup);

        // ── Kavşak marker ikonu ──
        const html = `
<div class="geo-structure-marker geo-junction-marker">
    <div class="gsm-icon-ring" style="background: linear-gradient(135deg, #22c55e, #15803d);">
        <span class="material-icons-round" style="font-size:14px; color:#fff;">swap_calls</span>
    </div>
</div>`;

        const icon = L.divIcon({
            html: html,
            className: 'geo-structure-icon-wrapper',
            iconSize: [32, 32],
            iconAnchor: [16, 36],
        });

        const km = cpData?.km || '?';
        const title = cpData?.title || 'Kavşak';
        const desc = cpData?.description || '';

        const popupHtml = `
<div class="geo-structure-popup geo-junction-popup">
    <div class="gsp-header">
        <span class="material-icons-round" style="color:#22c55e; font-size:22px;">swap_calls</span>
        <div>
            <div class="gsp-title">${title}</div>
            <div class="gsp-km">KM ${km}</div>
        </div>
    </div>
    <div class="gsp-body">${desc}</div>
    <div class="gsp-specs">
        <span><span class="material-icons-round" style="font-size:14px;">roundabout_right</span> Yapı: Kavşak / Üst Geçit</span>
    </div>
</div>`;

        L.marker([lat, lng], { icon })
            .addTo(layerGroup)
            .bindPopup(popupHtml, { className: 'geo-structure-popup-wrapper', autoPan: false, offset: [0, -8] });
    }

    // ═══════════════════════════════════════════
    // ═══════════════════════════════════════════
    // 5. ZOOM-ADAPTİF GENİŞLİK GÜNCELLEMESİ
    // ═══════════════════════════════════════════
    function updateZoom(map, layerGroup) {
        if (!map || !layerGroup) return;
        const zoom = map.getZoom();
        const detailLevel = _getDetailLevel(zoom);
        const lat = map.getCenter().lat;
        const metersPerPixel = 156543.03392 * Math.cos(lat * Math.PI / 180) / Math.pow(2, zoom);

        const processLayer = (layer) => {
            if (layer._geoRoad) {
                const geo = layer._geoRoad;
                // Detay seviyesine göre görünürlük
                if (geo.minDetail > detailLevel) {
                    layer.setStyle({ opacity: 0 });
                    return;
                }

                // Zoom'a göre genişlik hesapla
                if (geo.baseMeters > 0) {
                    const pw = Math.max(
                        geo.minWeight,
                        geo.baseMeters / metersPerPixel
                    );
                    // Opaklığı geri getir
                    const origOpacity = layer.options._origOpacity ?? layer.options.opacity;
                    if (!layer.options._origOpacity) layer.options._origOpacity = layer.options.opacity;
                    layer.setStyle({ weight: pw, opacity: origOpacity });
                }
            } else if (layer.options && layer.options.baseMeters) {
                // Eski format uyumluluğu
                const pw = Math.max(layer.options.minWeight || 1, layer.options.baseMeters / metersPerPixel);
                layer.setStyle({ weight: pw });
            }
        };

        layerGroup.eachLayer(layer => {
            if (layer.options && layer.options.className === 'animated-route') return;
            
            // Eğer layer bir group ise içindekileri işle
            if (layer instanceof L.FeatureGroup || layer instanceof L.LayerGroup) {
                layer.eachLayer(subLayer => processLayer(subLayer));
            } else {
                // Direkt polylinelar
                processLayer(layer);
            }
        });
    }

    // ── Zoom listener'ı haritaya bağla ──
    function attachZoomListener(map, getRouteLayer) {
        if (window._geoRoadZoomAttached) return;
        map.on('zoomend', () => {
            const rl = typeof getRouteLayer === 'function' ? getRouteLayer() : getRouteLayer;
            updateZoom(map, rl);
        });
        window._geoRoadZoomAttached = true;
    }

    // ═══════════════════════════════════════════
    // YARDIMCI FONKSİYONLAR
    // ═══════════════════════════════════════════
    function _getShoulderWidth(roadClass) {
        const rc = (roadClass || '').toLowerCase();
        if (rc.includes('otoyol'))  return 3.0;
        if (rc.includes('devlet'))  return 2.0;
        if (rc.includes('il'))     return 1.0;
        return 1.5;
    }

    function _isDividedRoad(roadClass, lanes) {
        const rc = (roadClass || '').toLowerCase();
        if (rc.includes('otoyol')) return true;
        if (rc.includes('devlet_yolu_1') || rc.includes('devlet yolu (1')) return true;
        if (lanes >= 4) return true;
        return false;
    }

    // ═══════════════════════════════════════════
    // YAPILARI YOL ÜZERİNDE ÇİZ (ENTEGRASYON)
    // ═══════════════════════════════════════════
    function renderStructuresOnRoad(criticalPoints, globalSmoothed, routeLayer, getClosestSmoothedIdx) {
        if (!criticalPoints || !globalSmoothed || !routeLayer) return;

        criticalPoints.forEach(cp => {
            if (!cp.lat || !cp.lng) return;
            if (cp.type !== 'bridge' && cp.type !== 'tunnel' && cp.type !== 'junction') return;

            const cpIdx = getClosestSmoothedIdx([cp.lat, cp.lng]);
            if (cpIdx === -1) return;

            if (cp.type === 'junction') {
                drawJunction([cp.lat, cp.lng], routeLayer, cp);
                return;
            }

            // Yapı koordinatlarını gerçek metre bazında hesapla (Tam merkeze ortalayarak)
            const targetLength = cp.type === 'tunnel' ? 300 : 150; // Tünel 300m, köprü 150m
            
            let s = cpIdx;
            let e = cpIdx;
            let distBack = 0;
            let distFwd = 0;
            
            while (s > 0 && distBack < targetLength / 2) {
                const p1 = L.latLng(globalSmoothed[s]);
                const p2 = L.latLng(globalSmoothed[s-1]);
                distBack += p1.distanceTo(p2);
                s--;
            }
            
            while (e < globalSmoothed.length - 1 && distFwd < targetLength / 2) {
                const p1 = L.latLng(globalSmoothed[e]);
                const p2 = L.latLng(globalSmoothed[e+1]);
                distFwd += p1.distanceTo(p2);
                e++;
            }

            const structureCoords = globalSmoothed.slice(s, e + 1);

            if (structureCoords.length < 2) return;

            if (cp.type === 'bridge') {
                drawBridge(structureCoords, routeLayer, cp);
            } else if (cp.type === 'tunnel') {
                drawTunnel(structureCoords, routeLayer, cp);
            }
        });
    }

    // ── PUBLIC API ──
    return {
        COLORS,
        DETAIL_LEVELS,
        drawAsphaltRoad,
        drawBridge,
        drawTunnel,
        drawJunction,
        updateZoom,
        attachZoomListener,
        metersToPixels,
        renderStructuresOnRoad,
    };

})();
