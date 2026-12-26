"""
GeoPath — Yerel Ayarlar (data/settings.json)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Kullanıcının birim fiyatları ve NASA FIRMS anahtarı bu bilgisayarda tutulur; dosya git'e girmez.
"""
import json
import os

DATA_DIR = (os.environ.get("GEOPATH_DATA_DIR")
            or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data"))
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")


def load():
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def update(**values):
    """Verilen alanları yazar, diğerlerine dokunmaz. None değeri alanı siler."""
    data = load()
    for k, v in values.items():
        if v is None:
            data.pop(k, None)
        else:
            data[k] = v
    os.makedirs(os.path.dirname(SETTINGS_FILE), exist_ok=True)
    tmp = SETTINGS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, SETTINGS_FILE)


def firms_key():
    return os.environ.get("NASA_FIRMS_KEY") or load().get("nasa_firms_key") or ""
