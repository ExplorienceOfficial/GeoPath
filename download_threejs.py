"""Three.js, OrbitControls ve Leaflet'i lokal olarak indir."""
import urllib.request
import ssl
import os

ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE

web_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")

files = {
    "three.min.js": "https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js",
    "OrbitControls.js": "https://cdn.jsdelivr.net/npm/three@0.128.0/examples/js/controls/OrbitControls.js",
    "leaflet.js": "https://unpkg.com/leaflet@1.9.4/dist/leaflet.js",
    "leaflet.css": "https://unpkg.com/leaflet@1.9.4/dist/leaflet.css",
}

for name, url in files.items():
    path = os.path.join(web_dir, name)
    if os.path.exists(path):
        print(f"  ⏭ {name} zaten mevcut, atlanıyor")
        continue
    print(f"  ⬇ İndiriliyor: {name} ...")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "GeoPath/2.0"})
        with urllib.request.urlopen(req, context=ctx, timeout=30) as resp:
            data = resp.read()
        with open(path, "wb") as f:
            f.write(data)
        print(f"  ✓ {name} — {len(data):,} byte")
    except Exception as e:
        print(f"  ✗ {name} hatası: {e}")

print("\n✅ Tamamlandı! Artık uygulamayı çalıştırabilirsiniz.")
