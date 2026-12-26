"""
GeoPath — Yerel Kullanıcı Girişi
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Hesaplar data/users.json içinde, tuzlanmış PBKDF2 özetiyle tutulur (düz parola yazılmaz).
Dosya yoksa ilk açılışta demo hesaplarla oluşturulur.

Parola değiştirme / hesap ekleme:
    python -m engine.auth <kullanıcı> [rol] [görünen ad]

Not: GeoPath yerel masaüstü uygulamasıdır; bu giriş ekranı kullanıcı profilini seçer,
ağa açık bir sunucunun güvenlik katmanı değildir.
"""
import hashlib
import hmac
import json
import os
import secrets
import time

DATA_DIR = (os.environ.get("GEOPATH_DATA_DIR")
            or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data"))
USERS_FILE = os.path.join(DATA_DIR, "users.json")
ITERATIONS = 200_000
_DEMO = (("admin", "admin123", "admin", "Sistem Yöneticisi"), ("user", "user123", "engineer", "Mühendis"),
         ("kgm", "kgm2026", "kgm_admin", "KGM Yetkilisi"))
_fails = {}


def _digest(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), ITERATIONS).hex()


def _record(password, role, name):
    salt = secrets.token_hex(16)
    return {"salt": salt, "hash": _digest(password, salt), "role": role, "display_name": name}


def _save(users):
    os.makedirs(os.path.dirname(USERS_FILE), exist_ok=True)
    tmp = USERS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(users, f, ensure_ascii=False, indent=2)
    os.replace(tmp, USERS_FILE)


def load_users():
    if not os.path.exists(USERS_FILE):
        _save({u: _record(p, r, n) for u, p, r, n in _DEMO})
    with open(USERS_FILE, encoding="utf-8") as f:
        return json.load(f)


def set_user(username, password, role="engineer", display_name=None):
    if len(password) < 6:
        raise ValueError("Parola en az 6 karakter olmalı.")
    users = load_users()
    users[username.lower()] = _record(password, role, display_name or username)
    _save(users)


def authenticate(username, password):
    if not username or not password:
        return {"success": False, "error": "Kullanıcı adı ve şifre giriniz."}
    key = username.strip().lower()
    n, until = _fails.get(key, (0, 0))
    if time.time() < until:
        return {"success": False, "error": f"Çok fazla hatalı deneme. {int(until - time.time()) + 1} sn bekleyin."}
    u = load_users().get(key)
    if u and hmac.compare_digest(_digest(password, u["salt"]), u["hash"]):
        _fails.pop(key, None)
        return {"success": True, "username": key, "role": u["role"], "display_name": u["display_name"]}
    n += 1
    _fails[key] = (n, time.time() + 30 if n >= 5 else 0)
    # Hangi alanın yanlış olduğu söylenmez
    return {"success": False, "error": "Kullanıcı adı veya şifre hatalı."}


if __name__ == "__main__":
    import getpass
    import sys
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    set_user(sys.argv[1], getpass.getpass("Yeni parola: "), *sys.argv[2:4])
    print("Kaydedildi:", sys.argv[1])
