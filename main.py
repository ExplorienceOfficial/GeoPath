"""
GeoPath PRO — Masaüstü Uygulaması (Eel)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Arayüz ile analiz motoru (engine/) arasındaki ince katman: Eel uç noktaları, dosya
diyalogları ve proje kaydı. Hesaplamaların tamamı engine.pipeline içindedir.
"""
import datetime
import json
import os
import queue
import re
import shutil
import sys
import time
import traceback
import webbrowser

import eel

from engine import auth, costing, custom_layers, exporters, lookup, pipeline, settings, unit_prices
from engine.export_landxml import generate_landxml, generate_station_report
from engine.real_data.collector import DataUnavailable

ROOT = os.path.dirname(os.path.abspath(__file__))
PROJECTS_DIR = os.path.join(ROOT, "projects")
EXPORTS_DIR = os.path.join(ROOT, "exports")
CUSTOM_LAYERS = {}        # dosya yolu → GeoJSON
_state = {"result": None, "busy": False}

for stream in (sys.stdout, sys.stderr):      # Windows konsolunda Türkçe/emoji çıktısı
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")

os.chdir(ROOT)
for name in ("bg.png", "icon.png", "icon.ico", "destekEkip.png"):
    src, dst = os.path.join("assets", name), os.path.join("web", name)
    if os.path.exists(src) and not os.path.exists(dst):
        shutil.copy(src, dst)
eel.init("web")
try:
    unit_prices.apply(settings.load().get("unit_prices"))
except ValueError as e:                      # elle bozulmuş ayar dosyası açılışı engellemesin
    print(f"[Ayarlar] Birim fiyatlar yok sayıldı: {e}")


# ── Uzun işler ───────────────────────────────────────────────────────────

def _send_progress(msg, pct):
    try:
        eel.updateAnalysisProgress(msg, pct)
    except Exception:
        pass            # pencere kapanmış olabilir


def _in_worker(fn, *args, **kw):
    """
    Hesabı ayrı işletim sistemi iş parçacığında yürütür. Eel tek iş parçacıklı bir olay
    döngüsü kullanır; analiz orada çalışırsa WebSocket zaman aşımına uğrar ve ilerleme
    mesajları iletilemez. İlerleme, kuyruk üzerinden olay döngüsünde gönderilir.
    """
    import gevent
    q = queue.SimpleQueue()

    def job():
        try:
            return fn(*args, progress=lambda m, p=None: q.put((m, p)), **kw), None
        except Exception as e:
            return None, e

    def drain():
        while True:
            try:
                _send_progress(*q.get_nowait())
            except queue.Empty:
                return
    task = gevent.get_hub().threadpool.spawn(job)
    while not task.ready():
        drain()
        gevent.sleep(0.1)
    drain()
    res, err = task.get()
    if err:
        raise err
    return res


def _run(fn, *args, **kw):
    """Hataları kullanıcıya gösterilecek biçime çevirir; aynı anda tek analiz çalışır."""
    if _state["busy"]:
        return {"status": "error", "error": "Devam eden bir analiz var; bitmesini bekleyin."}
    _state["busy"] = True
    try:
        res = _in_worker(fn, *args, **kw)
        _state["result"] = res
        return res
    except (pipeline.AnalysisError, DataUnavailable) as e:
        return {"status": "error", "error": str(e)}
    except Exception as e:
        traceback.print_exc()
        return {"status": "error", "error": f"Beklenmeyen hata: {e}"}
    finally:
        _state["busy"] = False


@eel.expose
def run_analysis(start, end, waypoints=None, season="auto", profile="balanced", road_class="auto",
                 lanes=None, slope_limit=None, ai_preferences=None, detailed_params=None):
    """Tam analiz. Parametreler için bkz. engine.pipeline.analyze"""
    return _run(pipeline.analyze, start, end, waypoints, season or "auto", profile, road_class, lanes,
                slope_limit, ai_preferences, detailed_params, custom=list(CUSTOM_LAYERS.values()))


@eel.expose
def reevaluate_route(coords):
    """Elle düzenlenen hattı yeniden tasarlar ve bütün raporları günceller."""
    return _run(pipeline.reevaluate, coords)


@eel.expose
def select_alternative(mode):
    """Son analizde hesaplanan başka bir seçeneği asıl güzergâh yapar."""
    return _run(pipeline.select_alternative, mode)


@eel.expose
def recalculate_cost(lanes):
    """Son güzergâhın maliyetini farklı şerit sayısı için yaklaşık olarak hesaplar."""
    r = _state["result"]
    if not r:
        return {"status": "error", "error": "Önce bir analiz çalıştırın."}
    return {"status": "success", "cost_data": costing.cost(r["cost_data"]["quantities"], int(lanes))}


# ── Konum arama ve ön tarama ─────────────────────────────────────────────

eel.expose(lookup.search_address)
eel.expose(lookup.get_ai_strategy_questions)


# ── Özel CBS verisi ──────────────────────────────────────────────────────

def _dialog(kind, **kw):
    import tkinter as tk
    from tkinter import filedialog
    root = tk.Tk()
    try:
        root.withdraw()
        root.wm_attributes("-topmost", True)
        return getattr(filedialog, kind)(parent=root, **kw) or None
    finally:
        root.destroy()


@eel.expose
def upload_custom_data():
    """GeoJSON/KML/KMZ seçtirir, doğrular ve sonraki analizlere ekler."""
    path = _dialog("askopenfilename", title="Özel CBS Verisi Yükle",
                   filetypes=[("CBS verisi", "*.geojson *.json *.kml *.kmz"), ("Tüm dosyalar", "*.*")])
    return add_custom_layer(path) if path else {"status": "cancelled"}


def add_custom_layer(path):
    try:
        fc = custom_layers.load_file(path)
    except (ValueError, OSError, KeyError) as e:
        return {"status": "error", "error": str(e)}
    CUSTOM_LAYERS[path] = fc
    return {"status": "success", "file": os.path.basename(path), "geojson": fc,
            "summary": custom_layers.summarize(fc), "all_files": [os.path.basename(p) for p in CUSTOM_LAYERS]}


@eel.expose
def clear_custom_data():
    CUSTOM_LAYERS.clear()
    return {"status": "ok"}


# ── Proje kaydet / aç ────────────────────────────────────────────────────

@eel.expose
def ask_save_path(default_name, extension, description):
    """Windows 'Farklı Kaydet' penceresi. İptalde None."""
    names = {".geopath": "GeoPath Projesi", ".kmz": "Google Earth KMZ", ".dxf": "AutoCAD DXF",
             ".svg": "SVG Çizim", ".xml": "LandXML 1.2", ".txt": "Metin Raporu", ".csv": "Metraj Tablosu",
             ".zip": "ZIP Arşivi"}
    os.makedirs(PROJECTS_DIR, exist_ok=True)
    desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    start = PROJECTS_DIR if extension == ".geopath" or not os.path.isdir(desktop) else desktop
    return _dialog("asksaveasfilename", title=f"Kaydet — {description}", initialdir=start,
                   initialfile=default_name + extension, defaultextension=extension,
                   filetypes=[(names.get(extension, extension), "*" + extension), ("Tüm dosyalar", "*.*")])


def _recent():
    try:
        with open(os.path.join(PROJECTS_DIR, "recent.json"), encoding="utf-8") as f:
            return [p for p in json.load(f) if isinstance(p, str)]
    except (OSError, ValueError):
        return []


def _remember(path):
    os.makedirs(PROJECTS_DIR, exist_ok=True)
    items = [path] + [p for p in _recent() if p != path]
    with open(os.path.join(PROJECTS_DIR, "recent.json"), "w", encoding="utf-8") as f:
        json.dump(items[:50], f, ensure_ascii=False)


@eel.expose
def save_project(data, save_path):
    """Girdileri ve tam analiz sonucunu .geopath dosyasına yazar."""
    if not save_path:
        return {"status": "cancelled"}
    try:
        if not save_path.lower().endswith(".geopath"):
            save_path += ".geopath"
        save_path = os.path.abspath(save_path)
        os.makedirs(os.path.dirname(save_path), exist_ok=True)
        tmp = save_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, save_path)
        _remember(save_path)
        return {"status": "ok", "path": save_path}
    except OSError as e:
        return {"status": "error", "error": str(e)}


def _project_files():
    seen = {}
    local = [os.path.join(PROJECTS_DIR, f) for f in os.listdir(PROJECTS_DIR)] if os.path.isdir(PROJECTS_DIR) else []
    for p in _recent() + local:
        if p.lower().endswith(".geopath") and os.path.isfile(p):
            seen[os.path.abspath(p)] = os.path.getmtime(p)
    return seen


@eel.expose
def list_projects():
    """projects/ klasöründeki ve son kaydedilen/açılan projeler, yeniden eskiye."""
    files = sorted(_project_files().items(), key=lambda kv: -kv[1])
    return [{"name": os.path.splitext(os.path.basename(p))[0], "path": p,
             "size_kb": round(os.path.getsize(p) / 1024, 1),
             "modified": datetime.datetime.fromtimestamp(t).strftime("%d.%m.%Y %H:%M")} for p, t in files]


@eel.expose
def load_project(path=None):
    """Listedeki bir projeyi, yol verilmezse dosya penceresinden seçileni açar."""
    if path is None:
        path = _dialog("askopenfilename", title="Proje Aç", filetypes=[("GeoPath Projesi", "*.geopath")])
        if not path:
            return {"status": "cancelled"}
    elif os.path.abspath(path) not in _project_files():
        return {"status": "error", "error": "Proje dosyası bulunamadı."}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or "start" not in data:
            raise ValueError("Geçerli bir GeoPath projesi değil.")
        res = data.get("result") or {}
        _state["result"] = res if res.get("status") == "success" else None
        _remember(os.path.abspath(path))
        return {"status": "ok", "data": data, "name": os.path.splitext(os.path.basename(path))[0]}
    except (OSError, ValueError) as e:
        return {"status": "error", "error": str(e)}


# ── Dışa aktarma ─────────────────────────────────────────────────────────

def _export(fn, data, path):
    if not path:
        return {"status": "cancelled"}
    try:
        out = fn(data, path)
        return {"status": "ok", "path": out, "filename": os.path.basename(out)}
    except ImportError:
        return {"status": "error", "error": "ezdxf yüklü değil: pip install -r requirements.txt"}
    except Exception as e:
        traceback.print_exc()
        return {"status": "error", "error": str(e)}


@eel.expose
def export_kmz(data, save_path):
    return _export(exporters.export_kmz, data, save_path)


@eel.expose
def export_dwg(data, save_path):
    """AutoCAD DXF (UTM metre koordinatlı plan + boykesit)."""
    return _export(exporters.export_dxf, data, save_path)


@eel.expose
def export_svg(data, save_path):
    return _export(exporters.export_svg, data, save_path)


@eel.expose
def export_all(project, save_path):
    """Bütün biçimler tek ZIP dosyasında."""
    return _export(exporters.export_all, project, save_path)


@eel.expose
def export_boq(save_path=None):
    """Metraj ve keşif özeti (Excel'de açılan CSV)."""
    r = _state["result"]
    if not r:
        return {"status": "error", "error": "Önce bir analiz çalıştırın."}
    return _export(exporters.export_boq, r, save_path)


def _export_text(builder, ext, prefix, save_path):
    r = _state["result"]
    if not r:
        return {"status": "error", "error": "Önce bir analiz çalıştırın."}
    try:
        text = builder(r["route"], r["horizontal_alignment"], r["vertical_alignment"], r["quality_gate"],
                       r["road_class"])
        path = save_path or os.path.join(EXPORTS_DIR, f"{prefix}_{datetime.datetime.now():%Y%m%d_%H%M%S}{ext}")
        if not path.lower().endswith(ext):
            path += ext
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return {"status": "ok", "path": path, "filename": os.path.basename(path)}
    except Exception as e:
        traceback.print_exc()
        return {"status": "error", "error": str(e)}


@eel.expose
def export_landxml_file(save_path=None):
    """LandXML 1.2 — Civil 3D / NetCAD'e yatay ve düşey eksen aktarımı."""
    return _export_text(generate_landxml, ".xml", "GeoPath_LandXML", save_path)


@eel.expose
def export_station_report(save_path=None):
    """İstasyon bazlı mühendislik raporu (metin)."""
    return _export_text(generate_station_report, ".txt", "GeoPath_IstasyonRaporu", save_path)


@eel.expose
def get_settings():
    """Birim fiyat tablosu; FIRMS anahtarının kendisi değil, yalnız varlığı bildirilir."""
    return {"prices": unit_prices.table(), "has_firms_key": bool(settings.firms_key())}


@eel.expose
def save_settings(prices, firms_key=None):
    """Fiyatları kaydeder; sonraki analizde geçerlidir. firms_key boşsa mevcut anahtar korunur."""
    if _state["busy"]:
        return {"status": "error", "error": "Analiz sürerken birim fiyat değiştirilemez."}
    try:
        clean = unit_prices.apply(prices)
        values = {"unit_prices": clean or None}
        if firms_key and firms_key.strip():
            if not re.fullmatch(r"[0-9a-fA-F]{32}", firms_key.strip()):
                raise ValueError("NASA FIRMS anahtarı 32 karakterlik bir koddur.")
            values["nasa_firms_key"] = firms_key.strip()
        settings.update(**values)
    except (ValueError, OSError) as e:
        return {"status": "error", "error": str(e)}
    return {"status": "ok", "changed": len(clean), **get_settings()}


@eel.expose
def clear_data_cache():
    from engine.cache import cache_stats, clear_cache
    before = cache_stats()
    return {"status": "ok", "cleared": clear_cache(), "was": before}


@eel.expose
def authenticate(username, password):
    return auth.authenticate(username, password)


# ── Başlatma ─────────────────────────────────────────────────────────────

def _free_port(preferred=8000):
    import socket
    for port in (preferred, 0):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue


def main():
    port = int(os.environ.get("GEOPATH_PORT") or _free_port())
    page = f"index.html?v={int(time.time())}"
    opts = {"size": (1440, 900), "position": (50, 50), "host": "127.0.0.1", "port": port}
    if os.environ.get("GEOPATH_HEADLESS"):         # test/geliştirme: tarayıcı açma, pencere kapanınca çıkma
        print(f"http://127.0.0.1:{port}/{page}", flush=True)
        eel.start(page, mode=None, close_callback=lambda *_: None, **opts)
        return
    try:
        eel.start(page, **opts)
    except (SystemExit, KeyboardInterrupt):
        pass
    except OSError:                                # Chrome/Edge uygulama modu yok
        webbrowser.open(f"http://127.0.0.1:{port}/{page}")
        eel.start(page, mode=None, **opts)


if __name__ == "__main__":
    main()
