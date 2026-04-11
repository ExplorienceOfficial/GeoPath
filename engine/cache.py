"""
GeoPath Engine — Önbellekleme Sistemi (Cache)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Aynı bölge için tekrar veri çekmeyi engeller.
Disk tabanlı JSON cache, yapılandırılabilir TTL.
"""

import json, os, time, hashlib

CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".cache")
DEFAULT_TTL = 86400  # 24 saat (saniye)


def _ensure_dir():
    os.makedirs(CACHE_DIR, exist_ok=True)


def _cache_key(prefix, bounds, extra=""):
    """Bölge koordinatlarından benzersiz cache anahtarı üretir."""
    raw = f"{prefix}_{bounds[0][0]:.4f}_{bounds[0][1]:.4f}_{bounds[1][0]:.4f}_{bounds[1][1]:.4f}_{extra}"
    return hashlib.md5(raw.encode()).hexdigest()


def get_cache(prefix, bounds, extra="", ttl=DEFAULT_TTL):
    """Cache'den veri oku. Süresi dolmuşsa None döner."""
    _ensure_dir()
    key = _cache_key(prefix, bounds, extra)
    path = os.path.join(CACHE_DIR, f"{key}.json")

    if not os.path.exists(path):
        return None

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        if time.time() - data.get("_ts", 0) > ttl:
            os.remove(path)
            return None

        return data.get("payload")
    except Exception:
        return None


def set_cache(prefix, bounds, payload, extra=""):
    """Veriyi cache'e yaz."""
    _ensure_dir()
    key = _cache_key(prefix, bounds, extra)
    path = os.path.join(CACHE_DIR, f"{key}.json")

    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"_ts": time.time(), "payload": payload}, f, ensure_ascii=False)
    except Exception as e:
        print(f"[Cache] Yazma hatası: {e}")


def clear_cache():
    """Tüm cache'i temizle."""
    _ensure_dir()
    count = 0
    for fn in os.listdir(CACHE_DIR):
        if fn.endswith(".json"):
            os.remove(os.path.join(CACHE_DIR, fn))
            count += 1
    print(f"[Cache] {count} dosya temizlendi")
    return count


def cache_stats():
    """Cache istatistikleri."""
    _ensure_dir()
    files = [f for f in os.listdir(CACHE_DIR) if f.endswith(".json")]
    total_size = sum(os.path.getsize(os.path.join(CACHE_DIR, f)) for f in files)
    return {"files": len(files), "size_kb": round(total_size / 1024, 1)}
