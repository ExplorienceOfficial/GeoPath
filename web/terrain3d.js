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
    const sun = new THREE.DirectionalLight(0xffeedd, 1.8);
    sun.position.set(60, 120, 40);
    sun.castShadow = true;
    _scene.add(sun);
    _scene.add(new THREE.DirectionalLight(0x88bbff, 0.5).translateX(-50).translateY(80));
    _scene.add(new THREE.AmbientLight(0x445566, 0.6));
    _scene.add(new THREE.HemisphereLight(0x88ccff, 0x335522, 0.3));

    // ── ARAZİ OLUŞTUR ──
    const grid = data.elevation_grid;
    const rows = grid.length;
    const cols = grid[0].length;

    // Downsample
    const step = Math.max(1, Math.ceil(Math.max(rows, cols) / 100));
    const nR = Math.floor(rows / step);
    const nC = Math.floor(cols / step);

    // Min/Max
    let mn = 1e9, mx = -1e9;
    for (let r = 0; r < rows; r++) {
        for (let c = 0; c < cols; c++) {
            if (grid[r][c] < mn) mn = grid[r][c];
            if (grid[r][c] > mx) mx = grid[r][c];
        }
    }
    const rng = (mx - mn) || 1;
    const Z = 25; // yükseklik abartma

    // ── BufferGeometry elle ──
    const verts = [];
    const colors = [];
    const indices = [];

    for (let ir = 0; ir < nR; ir++) {
        for (let ic = 0; ic < nC; ic++) {
            const sr = Math.min(ir * step, rows - 1);
            const sc = Math.min(ic * step, cols - 1);
            const e = grid[sr][sc];
            const t = (e - mn) / rng;

            const x = ic - nC / 2;
            const y = t * Z;
            const z = ir - nR / 2;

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
            const px = (p.x / step) - nC / 2;
            const pz = (p.y / step) - nR / 2;
            const pe = ((p.z - 5) - mn) / rng;
            const py = pe * Z + 0.6;
            pts.push(new THREE.Vector3(px, py, pz));
        }
        // Son nokta
        const last = data.path_3d[data.path_3d.length - 1];
        pts.push(new THREE.Vector3(
            (last.x / step) - nC / 2,
            (((last.z - 5) - mn) / rng) * Z + 0.6,
            (last.y / step) - nR / 2
        ));

        if (pts.length >= 2) {
            const curve = new THREE.CatmullRomCurve3(pts);

            // Boru
            const tubeGeo = new THREE.TubeGeometry(curve, pts.length * 3, 0.4, 8, false);
            const tubeMat = new THREE.MeshStandardMaterial({
                color: 0xff3333, emissive: 0xff1100, emissiveIntensity: 0.5,
                roughness: 0.3, metalness: 0.1,
            });
            _scene.add(new THREE.Mesh(tubeGeo, tubeMat));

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
    const dist = Math.max(nC, nR) * 0.65;
    _camera.position.set(dist, Z * 1.2, dist);
    if (_controls) {
        _controls.target.set(0, Z * 0.2, 0);
        _controls.update();
    } else {
        _camera.lookAt(0, Z * 0.2, 0);
    }

    // ── BİLGİ PANELİ ──
    const info = document.getElementById('info-3d');
    if (info) {
        const r = data.route || {};
        info.innerHTML = `
            <div class="info-3d-row"><span>📏 Mesafe</span><strong>${r.distance_km || '—'} km</strong></div>
            <div class="info-3d-row"><span>⛰️ Min</span><strong>${Math.round(mn)} m</strong></div>
            <div class="info-3d-row"><span>🏔️ Maks</span><strong>${Math.round(mx)} m</strong></div>
            <div class="info-3d-row"><span>📐 Eğim</span><strong>%${r.max_slope_pct || '—'}</strong></div>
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
    window.addEventListener('resize', () => {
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

    // Rota noktalarından curve oluştur
    const grid = data.elevation_grid;
    const rows = grid.length, cols = grid[0].length;
    const step = Math.max(1, Math.ceil(Math.max(rows, cols) / 100));
    const nR = Math.floor(rows / step), nC = Math.floor(cols / step);
    let mn = 1e9, mx = -1e9;
    for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) { if (grid[r][c] < mn) mn = grid[r][c]; if (grid[r][c] > mx) mx = grid[r][c]; }
    const rng = (mx - mn) || 1;
    const Z = 25;

    const flyPts = [];
    const sk = Math.max(1, Math.floor(data.path_3d.length / 200));
    for (let i = 0; i < data.path_3d.length; i += sk) {
        const p = data.path_3d[i];
        const px = (p.x / step) - nC / 2;
        const pz = (p.y / step) - nR / 2;
        const pe = ((p.z - 5) - mn) / rng;
        const py = pe * Z + 8; // Rota üzerinden 8 birim yukarıda uçuş
        flyPts.push(new THREE.Vector3(px, py, pz));
    }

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
