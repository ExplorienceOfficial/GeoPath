/**
 * GeoPath PRO — 3D Topografya Görselleştirici
 */

let _scene, _camera, _renderer, _controls, _animId;

function render3DMap() {
    const data = window.GEO.data;
    if (!data || !data.elevation_grid) { show3DError('Veri yok'); return; }
    if (typeof THREE === 'undefined') { show3DError('Three.js yüklenemedi'); return; }

    const container = document.getElementById('plot-3d');
    if (!container) return;

    // Loading göster
    container.innerHTML = '<div style="display:flex;align-items:center;justify-content:center;height:100%;color:#0ea5e9;font-size:14px;flex-direction:column;gap:16px"><div class="spin-3d"></div><span>3D model oluşturuluyor...</span></div>';

    // 300ms bekle, DOM'u hazırla
    setTimeout(() => {
        try {
            _build3D(container, data);
        } catch (err) {
            console.error('[3D]', err);
            show3DError(err.message);
        }
    }, 200);
}

/** Gerçek oranlı sahne: yatay ölçek metreden, düşey ölçek EXAG kat büyütülmüş. */
const EXAG_3D = 2.5;
function _frame3D(data) {
    const g = data.elevation_grid, rows = g.length, cols = g[0].length;
    let mn = Infinity, mx = -Infinity;
    g.forEach(r => r.forEach(v => { if (v < mn) mn = v; if (v > mx) mx = v; }));
    const [[s, w], [n, e]] = data.bounds;
    const H = (n - s) * 111320, W = (e - w) * 111320 * Math.cos((n + s) / 2 * Math.PI / 180);
    const k = 150 / Math.max(H, W);
    return {
        g, rows, cols, mn, mx, rng: (mx - mn) || 1, w: W * k, h: H * k,
        X: c => (c / (cols - 1) - 0.5) * W * k, Z: r => (r / (rows - 1) - 0.5) * H * k,
        Y: v => (v - mn) * k * EXAG_3D
    };
}

function _build3D(container, data) {
    cleanup3D();

    const W = container.clientWidth || window.innerWidth;
    const H = container.clientHeight || (window.innerHeight - 60);

    // Sahne
    _scene = new THREE.Scene();
    _scene.background = new THREE.Color(0x111318);

    // Kamera
    _camera = new THREE.PerspectiveCamera(50, W / H, 1, 5000);

    // Renderer
    _renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });
    _renderer.setSize(W, H);
    _renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    _renderer.shadowMap.enabled = true;
    container.innerHTML = '';
    container.appendChild(_renderer.domElement);

    // Orbit Controls
    if (typeof THREE.OrbitControls !== 'undefined') {
        _controls = new THREE.OrbitControls(_camera, _renderer.domElement);
        _controls.enableDamping = true;
        _controls.dampingFactor = 0.07;
        _controls.maxPolarAngle = Math.PI / 2.1;
        _controls.minDistance = 15;
        _controls.maxDistance = 600;
    }

    // Işıklar
    const sun = new THREE.DirectionalLight(0xfff4e6, 0.85);
    sun.position.set(60, 120, 40);
    sun.castShadow = true;
    _scene.add(sun);
    _scene.add(new THREE.DirectionalLight(0x88bbff, 0.15).translateX(-50).translateY(80));
    _scene.add(new THREE.AmbientLight(0xffffff, 0.35));
    _scene.add(new THREE.HemisphereLight(0x88ccff, 0x335522, 0.15));

    // ── ARAZİ OLUŞTUR ──
    const F = _frame3D(data);
    const { g: grid, rows: nR, cols: nC, mn, mx, rng } = F;

    // ── BufferGeometry elle ──
    const verts = [];
    const colors = [];
    const indices = [];

    for (let ir = 0; ir < nR; ir++) {
        for (let ic = 0; ic < nC; ic++) {
            const e = grid[ir][ic];
            const t = (e - mn) / rng;
            const x = F.X(ic), y = F.Y(e), z = F.Z(ir);

            verts.push(x, y, z);

            // Renk
            const cl = hColor(t);
            colors.push(cl.r, cl.g, cl.b);
        }
    }

    // İndeksler (üçgen ağı)
    for (let ir = 0; ir < nR - 1; ir++) {
        for (let ic = 0; ic < nC - 1; ic++) {
            const a = ir * nC + ic;
            const b = a + 1;
            const c = (ir + 1) * nC + ic;
            const d = c + 1;
            indices.push(a, c, b);
            indices.push(b, c, d);
        }
    }

    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.Float32BufferAttribute(verts, 3));
    geo.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
    geo.setIndex(indices);
    geo.computeVertexNormals();

    const mesh = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({
        vertexColors: true,
        roughness: 0.8,
        metalness: 0.05,
        flatShading: false,
        side: THREE.DoubleSide,
    }));
    mesh.receiveShadow = true;
    mesh.castShadow = true;
    _scene.add(mesh);

    // ── ROTA ──
    if (data.path_3d && data.path_3d.length > 2) {
        const pts = [];
        const sk = Math.max(1, Math.floor(data.path_3d.length / 300));
        for (let i = 0; i < data.path_3d.length; i += sk) {
            const p = data.path_3d[i];
            pts.push(new THREE.Vector3(F.X(p.x), F.Y(p.z) + 0.3, F.Z(p.y)));
        }
        const last = data.path_3d[data.path_3d.length - 1];
        pts.push(new THREE.Vector3(F.X(last.x), F.Y(last.z) + 0.3, F.Z(last.y)));

        if (pts.length >= 2) {
            const curve = new THREE.CatmullRomCurve3(pts);

            // Boru
            const tubeGeo = new THREE.TubeGeometry(curve, pts.length * 3, 0.45, 8, false);
            const tubeMat = new THREE.MeshStandardMaterial({
                color: 0xff3333, emissive: 0xff1100, emissiveIntensity: 0.5,
                roughness: 0.3, metalness: 0.1,
                depthTest: false, transparent: true,      // tünel ve sırt arkası da görünsün
            });
            const tube = new THREE.Mesh(tubeGeo, tubeMat);
            tube.renderOrder = 2;
            _scene.add(tube);

            // Glow
            const glGeo = new THREE.TubeGeometry(curve, pts.length * 3, 1.0, 6, false);
            const glMat = new THREE.MeshBasicMaterial({ color: 0xff4400, transparent: true, opacity: 0.1, side: THREE.BackSide });
            _scene.add(new THREE.Mesh(glGeo, glMat));

            // Pinler
            addPin3D(pts[0], 0x10b981);
            addPin3D(pts[pts.length - 1], 0xef4444);
        }
    }

    // ── KAMERA ──
    const dist = Math.max(F.w, F.h);
    _camera.position.set(dist * 0.35, dist * 0.75, dist * 0.8);
    if (_controls) { _controls.target.set(0, 0, 0); _controls.update(); }
    else _camera.lookAt(0, 0, 0);

    // ── BİLGİ PANELİ ──
    const info = document.getElementById('info-3d');
    if (info) {
        const r = data.route || {};
        info.innerHTML = `
            <div class="info-3d-row"><span>📏 Mesafe</span><strong>${r.distance_km || '—'} km</strong></div>
            <div class="info-3d-row"><span>⛰️ Min</span><strong>${Math.round(mn)} m</strong></div>
            <div class="info-3d-row"><span>🏔️ Maks</span><strong>${Math.round(mx)} m</strong></div>
            <div class="info-3d-row"><span>↕️ Düşey ölçek</span><strong>×${EXAG_3D}</strong></div>
            <div class="info-3d-row"><span>📐 Yol eğimi</span><strong>%${r.max_slope_pct || '—'}</strong></div>
            <div class="info-3d-row"><span>⬆️ Tırmanma</span><strong>${r.total_ascent_m || 0} m</strong></div>
            <div class="info-3d-row"><span>⬇️ İniş</span><strong>${r.total_descent_m || 0} m</strong></div>
        `;
    }

    // ── ANİMASYON ──
    function loop() {
        _animId = requestAnimationFrame(loop);
        if (_controls) _controls.update();
        _renderer.render(_scene, _camera);
    }
    loop();

    // Resize
    window.onresize3d && window.removeEventListener('resize', window.onresize3d);
    window.addEventListener('resize', window.onresize3d = () => {
        if (!_renderer) return;
        const rr = container.getBoundingClientRect();
        _camera.aspect = (rr.width || W) / (rr.height || H);
        _camera.updateProjectionMatrix();
        _renderer.setSize(rr.width || W, rr.height || H);
    });
}

// Pin
function addPin3D(pos, color) {
    const s = new THREE.Mesh(
        new THREE.SphereGeometry(1, 12, 12),
        new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: 0.4 })
    );
    s.position.set(pos.x, pos.y + 2.5, pos.z);
    _scene.add(s);

    const p = new THREE.Mesh(
        new THREE.CylinderGeometry(0.12, 0.12, 2.5, 6),
        new THREE.MeshStandardMaterial({ color: 0x999999 })
    );
    p.position.set(pos.x, pos.y + 1.25, pos.z);
    _scene.add(p);
}

// Hipsometrik renk
function hColor(t) {
    const S = [
        [0.00, 0.20, 0.48, 0.12],
        [0.15, 0.35, 0.60, 0.20],
        [0.30, 0.58, 0.70, 0.25],
        [0.45, 0.75, 0.68, 0.30],
        [0.55, 0.68, 0.52, 0.28],
        [0.70, 0.55, 0.42, 0.32],
        [0.82, 0.60, 0.58, 0.55],
        [0.92, 0.80, 0.78, 0.76],
        [1.00, 0.97, 0.97, 0.99],
    ];
    let lo = S[0], hi = S[S.length - 1];
    for (let i = 0; i < S.length - 1; i++) {
        if (t >= S[i][0] && t <= S[i + 1][0]) { lo = S[i]; hi = S[i + 1]; break; }
    }
    const f = (t - lo[0]) / ((hi[0] - lo[0]) || 1);
    return { r: lo[1] + (hi[1] - lo[1]) * f, g: lo[2] + (hi[2] - lo[2]) * f, b: lo[3] + (hi[3] - lo[3]) * f };
}

function show3DError(msg) {
    const el = document.getElementById('plot-3d');
    if (el) el.innerHTML = '<div style="display:flex;align-items:center;justify-content:center;height:100%;color:#ef4444;font-size:16px;flex-direction:column;gap:12px"><span style="font-size:48px">⚠️</span><span>' + msg + '</span></div>';
}

function cleanup3D() {
    if (_animId) cancelAnimationFrame(_animId);
    stopFlyover();
    if (_renderer) { _renderer.dispose(); _renderer.forceContextLoss(); }
    if (_controls) _controls.dispose();
    const c = document.getElementById('plot-3d');
    if (c && c.querySelector('canvas')) c.innerHTML = '';
    _scene = _camera = _renderer = _controls = null;
    _flyoverActive = false;
}

// ═══════════════════════════════════════════
// 3D FLYOVER — Güzergah boyunca kamera turu
// ═══════════════════════════════════════════
let _flyoverActive = false;
let _flyoverProgress = 0;
let _flyoverSpeed = 0.002;
let _flyoverCurve = null;
let _flyoverPaused = false;

function startFlyover() {
    const data = window.GEO.data;
    if (!data || !data.path_3d || data.path_3d.length < 3) {
        if (typeof toast === 'function') toast('Flyover için rota verisi gerekli', 'err');
        return;
    }
    if (!_scene || !_camera) {
        if (typeof toast === 'function') toast('Önce 3D görünümü açın', 'err');
        return;
    }

    const F = _frame3D(data);
    const sk = Math.max(1, Math.floor(data.path_3d.length / 200));
    const flyPts = data.path_3d.filter((_, i) => i % sk === 0)
        .map(p => new THREE.Vector3(F.X(p.x), F.Y(p.z) + 4, F.Z(p.y)));

    if (flyPts.length < 3) return;
    _flyoverCurve = new THREE.CatmullRomCurve3(flyPts);
    _flyoverProgress = 0;
    _flyoverActive = true;
    _flyoverPaused = false;

    if (_controls) _controls.enabled = false;

    // Flyover kontrol panelini göster
    let panel = document.getElementById('flyover-controls');
    if (!panel) {
        panel = document.createElement('div');
        panel.id = 'flyover-controls';
        panel.style.cssText = 'position:absolute;bottom:20px;left:50%;transform:translateX(-50%);display:flex;gap:8px;align-items:center;background:rgba(0,0,0,.7);backdrop-filter:blur(10px);padding:8px 16px;border-radius:12px;z-index:100;font-size:12px;color:#ddd';
        const modal3d = document.querySelector('.modal-3d-body') || document.getElementById('plot-3d');
        if (modal3d) modal3d.style.position = 'relative';
        (modal3d || document.body).appendChild(panel);
    }
    panel.innerHTML = `
        <button onclick="toggleFlyoverPause()" style="background:none;border:1px solid #555;color:#fff;padding:4px 10px;border-radius:8px;cursor:pointer" id="flyover-pause-btn">⏸ Duraklat</button>
        <button onclick="changeFlyoverSpeed(-0.001)" style="background:none;border:1px solid #555;color:#fff;padding:4px 8px;border-radius:8px;cursor:pointer">🐢</button>
        <span id="flyover-pct" style="min-width:40px;text-align:center">0%</span>
        <button onclick="changeFlyoverSpeed(0.001)" style="background:none;border:1px solid #555;color:#fff;padding:4px 8px;border-radius:8px;cursor:pointer">🐇</button>
        <button onclick="stopFlyover()" style="background:none;border:1px solid #ef4444;color:#ef4444;padding:4px 10px;border-radius:8px;cursor:pointer">✕ Kapat</button>
    `;
    panel.style.display = 'flex';

    flyoverLoop();
}

function flyoverLoop() {
    if (!_flyoverActive || !_flyoverCurve) return;

    if (!_flyoverPaused) {
        _flyoverProgress += _flyoverSpeed;
        if (_flyoverProgress >= 1) {
            stopFlyover();
            return;
        }

        const pos = _flyoverCurve.getPointAt(_flyoverProgress);
        const lookAt = _flyoverCurve.getPointAt(Math.min(_flyoverProgress + 0.02, 0.999));
        _camera.position.copy(pos);
        _camera.lookAt(lookAt);

        const pctEl = document.getElementById('flyover-pct');
        if (pctEl) pctEl.textContent = Math.round(_flyoverProgress * 100) + '%';
    }

    _renderer.render(_scene, _camera);
    requestAnimationFrame(flyoverLoop);
}

function toggleFlyoverPause() {
    _flyoverPaused = !_flyoverPaused;
    const btn = document.getElementById('flyover-pause-btn');
    if (btn) btn.textContent = _flyoverPaused ? '▶ Devam' : '⏸ Duraklat';
    if (!_flyoverPaused) flyoverLoop();
}

function changeFlyoverSpeed(delta) {
    _flyoverSpeed = Math.max(0.0005, Math.min(0.01, _flyoverSpeed + delta));
}

function stopFlyover() {
    _flyoverActive = false;
    _flyoverCurve = null;
    if (_controls) _controls.enabled = true;
    const panel = document.getElementById('flyover-controls');
    if (panel) panel.style.display = 'none';
}
