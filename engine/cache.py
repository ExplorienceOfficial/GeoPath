"""
GeoPath Engine — Disk Önbelleği
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Aynı bölge için dış servislerden tekrar tekrar veri çekilmesini engeller.
Sıkıştırılmış JSON; süresi dolan kayıt yalnızca servis çöktüğünde kullanılır.
"""
import gzip
import hashlib
import json
import os
import shutil
import time

CACHE_DIR = os.environ.get("GEOPATH_CACHE_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), ".cache")
DEFAULT_TTL = 86400  # 24 saat (saniye)


def _path(prefix, bounds, extra=""):
    raw = (f"{prefix}_{bounds[0][0]:.4f}_{bounds[0][1]:.4f}_"
           f"{bounds[1][0]:.4f}_{bounds[1][1]:.4f}_{extra}")
    return os.path.join(CACHE_DIR, f"{prefix}_{hashlib.md5(raw.encode()).hexdigest()}.json.gz")


def get_cache(prefix, bounds, extra="", ttl=DEFAULT_TTL):
    """Önbellekten oku. Kayıt yoksa, bozuksa veya süresi dolmuşsa None."""
    path = _path(prefix, bounds, extra)
    try:
        if ttl is not None and time.time() - os.path.getmtime(path) > ttl:
            return None
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, EOFError, ValueError):
        return None


def set_cache(prefix, bounds, payload, extra=""):
    path = _path(prefix, bounds, extra)
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=4) as f:
            json.dump(payload, f, ensure_ascii=False)
        os.replace(tmp, path)
    except OSError as e:
        print(f"[Cache] Yazma hatası: {e}")


def _files():
    for root, _, names in os.walk(CACHE_DIR):
        for n in names:
            yield os.path.join(root, n)


def clear_cache():
    count = sum(1 for _ in _files())
    shutil.rmtree(CACHE_DIR, ignore_errors=True)
    print(f"[Cache] {count} dosya temizlendi")
    return count


def cache_stats():
    files = list(_files())
    return {"files": len(files), "size_kb": round(sum(map(os.path.getsize, files)) / 1024, 1)}
