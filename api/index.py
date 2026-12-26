"""
GeoPath — Web Girişi (Vercel Python işlevi)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Masaüstündeki Eel uç noktalarının HTTP karşılığı; hesap aynı engine.pipeline ile yapılır.

  POST /api/call   {"fn": ad, "args": [...]}   (gövde gzip olabilir)
  Yanıt: satır satır JSON   {"p": [mesaj, yüzde]} · {"r": sonuç} · {"alt": diğer seçenek}

Sunucu kalıcı durum tutmaz: istemci analizin girdisini her istekte gönderir. Aynı örnekteki son
analizler yalnızca hız için bellekte kalır; bulunamazsa analiz girdiden yeniden kurulur.
"""
import base64
import hashlib
import json
import os
import queue
import sys
import tempfile
import threading
import traceback
import zlib
from collections import OrderedDict

_TMP = os.path.join(tempfile.gettempdir(), "geopath")     # Vercel'de yazılabilen tek yer
os.environ.setdefault("GEOPATH_CACHE_DIR", os.path.join(_TMP, "cache"))
os.environ.setdefault("GEOPATH_DATA_DIR", os.path.join(_TMP, "data"))
os.environ.setdefault("NUMBA_CACHE_DIR", os.path.join(_TMP, "numba"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for _stream in (sys.stdout, sys.stderr):      # günlükteki Türkçe/simge çıktısı analizi durdurmasın
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

from engine import auth, custom_layers, exporters, lookup, pipeline, settings, unit_prices  # noqa: E402
from engine.export_landxml import generate_landxml, generate_station_report  # noqa: E402
from engine.real_data import osm  # noqa: E402
from engine.real_data.collector import DataUnavailable  # noqa: E402

osm.HEDGE_S = 4               # bazı harita sunucuları barındırma adreslerine yanıt vermiyor

MAX_BODY = 4_500_000          # Vercel istek sınırı
MAX_JSON = 60_000_000         # açılmış gövde
KEEP = 2                      # bellekte tutulan analiz sayısı
_sessions = OrderedDict()
_lock = threading.Lock()      # birim fiyatlar motor genelinde olduğundan analizler sırayla yürür


# ── Analiz ───────────────────────────────────────────────────────────────

def _session(req, progress):
    """İstekteki analizin bellekteki hâli; yoksa yeniden hesaplar. Döner: (oturum, yeni sonuç | None)"""
    unit_prices.apply(req.get("prices"))
    key = hashlib.sha256(json.dumps(req, sort_keys=True).encode()).hexdigest()
    if key in _sessions:
        _sessions.move_to_end(key)
        return _sessions[key], None
    while len(_sessions) >= KEEP:
        _sessions.popitem(last=False)
    last = {}
    res = pipeline.analyze(*req["args"], custom=req.get("custom") or (), progress=progress, last=last)
    _sessions[key] = last
    return last, res


def _analyze(emit, req):
    progress = lambda m, p=None: emit({"p": [m, p]})
    last, res = _session(req, progress)
    if res is None:
        res = pipeline.select_alternative(last["strategy"]["recommended_mode"], progress, last)
    emit({"r": res})
    # Diğer seçenekler peşinden gönderilir; böylece geçiş sunucuya bağlı kalmaz.
    for mode in last["evs"]:
        if mode != res["strategy_mode"]:
            emit({"alt": pipeline.select_alternative(mode, None, last)})


def _select(emit, req, mode):
    progress = lambda m, p=None: emit({"p": [m, p]})
    last, _ = _session(req, progress)
    emit({"r": pipeline.select_alternative(mode, progress, last)})


def _reevaluate(emit, req, mode, coords):
    progress = lambda m, p=None: emit({"p": [m, p]})
    last, _ = _session(req, progress)
    base = last["evs"].get(mode) or next(iter(last["evs"].values()))
    # Düzenleme oturumdaki asıl seçeneği değiştirmesin
    emit({"r": pipeline.reevaluate(coords, progress, {**last, "al": base["al"]})})


HEAVY = {"analyze": _analyze, "select": _select, "reevaluate": _reevaluate}


# ── Kısa işler ───────────────────────────────────────────────────────────

def _text(builder):
    def write(r, path):
        with open(path, "w", encoding="utf-8") as f:
            f.write(builder(r["route"], r["horizontal_alignment"], r["vertical_alignment"], r["quality_gate"],
                            r["road_class"]))
        return path
    return write


EXPORTS = {"kmz": (exporters.export_kmz, ".kmz"), "dxf": (exporters.export_dxf, ".dxf"),
           "svg": (exporters.export_svg, ".svg"), "boq": (exporters.export_boq, ".csv"),
           "landxml": (_text(generate_landxml), ".xml"), "report": (_text(generate_station_report), ".txt")}


def _export(kind, data):
    fn, ext = EXPORTS[kind]
    with tempfile.TemporaryDirectory() as d:
        with open(fn(data, os.path.join(d, "cikti" + ext)), "rb") as f:
            return {"status": "ok", "b64": base64.b64encode(f.read()).decode()}


def _parse_layer(name, b64):
    """Yüklenen CBS dosyasını okur; dosya saklanmaz, istemci sonraki analizde geri gönderir."""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "katman" + os.path.splitext(name)[1].lower())
        with open(path, "wb") as f:
            f.write(base64.b64decode(b64))
        fc = custom_layers.load_file(path)
    return {"status": "success", "file": name, "geojson": fc, "summary": custom_layers.summarize(fc)}


def _prices(overrides=None):
    """Kullanıcının fiyatlarını denetler ve tabloyu döndürür; fiyatlar tarayıcıda saklanır."""
    with _lock:
        clean = unit_prices.apply(overrides)
        return {"status": "ok", "changed": len(clean), "clean": clean, "prices": unit_prices.table(),
                "has_firms_key": bool(settings.firms_key())}


LIGHT = {"warm": lambda: "ok", "authenticate": auth.authenticate, "search_address": lookup.search_address,
         "get_ai_strategy_questions": lookup.get_ai_strategy_questions, "export": _export,
         "parse_layer": _parse_layer, "prices": _prices}


# ── WSGI ─────────────────────────────────────────────────────────────────

def _guard(fn, *args):
    try:
        return fn(*args)
    except (pipeline.AnalysisError, DataUnavailable, ValueError) as e:
        return {"status": "error", "error": str(e)}
    except Exception:
        traceback.print_exc()
        return {"status": "error", "error": "Beklenmeyen bir hata oluştu."}


def _run_heavy(fn, args):
    """Hesap ayrı iş parçacığında yürür; ilerleme satırları beklenmeden gönderilir."""
    q = queue.SimpleQueue()

    def job():
        with _lock:
            err = _guard(fn, q.put, *args)
        if err:
            q.put({"r": err})
        q.put(None)
    threading.Thread(target=job, daemon=True).start()
    while True:
        try:
            item = q.get(timeout=5)
        except queue.Empty:
            item = {}                     # bağlantı boşta kalmasın
        if item is None:
            return
        yield item


def _body(env):
    n = int(env.get("CONTENT_LENGTH") or 0)
    if not 0 < n <= MAX_BODY:
        raise ValueError("İstek boş veya çok büyük.")
    raw = env["wsgi.input"].read(n)
    if raw[:2] == b"\x1f\x8b":
        z = zlib.decompressobj(31)
        raw = z.decompress(raw, MAX_JSON)
        if z.unconsumed_tail:
            raise ValueError("İstek çok büyük.")
    msg = json.loads(raw)
    if not isinstance(msg, dict) or not isinstance(msg.get("args", []), list):
        raise ValueError("Geçersiz istek.")
    return msg.get("fn"), msg.get("args", [])


def _gzip(items):
    z = zlib.compressobj(6, zlib.DEFLATED, 31)
    for it in items:
        yield z.compress((json.dumps(it, ensure_ascii=False) + "\n").encode()) + z.flush(zlib.Z_SYNC_FLUSH)
    yield z.flush()


def app(env, start_response):
    def plain(code, msg):
        start_response(code, [("Content-Type", "application/json; charset=utf-8")])
        return [json.dumps({"error": msg}, ensure_ascii=False).encode()]
    if env["REQUEST_METHOD"] != "POST":
        return plain("405 Method Not Allowed", "Yalnızca POST")
    try:
        fn, args = _body(env)
    except (ValueError, OSError, zlib.error) as e:
        return plain("400 Bad Request", str(e))
    if fn in HEAVY:
        items = _run_heavy(HEAVY[fn], args)
    elif fn in LIGHT:
        items = iter([{"r": _guard(LIGHT[fn], *args)}])
    else:
        return plain("404 Not Found", "Bilinmeyen işlem")
    start_response("200 OK", [("Content-Type", "application/x-ndjson; charset=utf-8"), ("Content-Encoding", "gzip"),
                              ("Cache-Control", "no-store"), ("X-Accel-Buffering", "no")])
    return _gzip(items)
