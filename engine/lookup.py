"""
GeoPath — Konum Arama ve Analiz Öncesi Tarama
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Masaüstü (main.py) ve web (api/index.py) girişlerinin ortak uç noktaları.
"""
import re
import urllib.parse

from engine.net import get_json
from engine.real_data import osm

_COORD = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*[,; ]\s*(-?\d+(?:\.\d+)?)\s*$")


def search_address(query):
    """Adres veya "enlem, boylam" araması (Photon / OpenStreetMap)."""
    query = (query or "").strip()
    if len(query) < 2:
        return []
    m = _COORD.match(query)
    if m:
        lat, lng = float(m.group(1)), float(m.group(2))
        if abs(lat) <= 90 and abs(lng) <= 180:
            return [{"display": f"{lat}, {lng}", "lat": lat, "lng": lng}]
        return []
    try:
        data = get_json("https://photon.komoot.io/api/?" + urllib.parse.urlencode(
            {"q": query, "limit": 7, "bbox": "25.0,34.5,45.5,42.8"}), timeout=6, retries=1)
    except Exception as e:
        print(f"[Geocode] {e}")
        return []
    out = []
    for f in data.get("features", []):
        p = f.get("properties", {})
        parts = []
        for k in ("name", "district", "city", "state"):
            if p.get(k) and p[k] not in parts:
                parts.append(p[k])
        c = f["geometry"]["coordinates"]
        out.append({"display": ", ".join(parts) or "Adsız konum", "lat": float(c[1]), "lng": float(c[0])})
    return out


def _first_answer(urls, body):
    for i, url in enumerate(urls):
        try:
            return get_json(url, data=body, timeout=6, retries=0)
        except Exception:
            if i == len(urls) - 1:
                raise


def get_ai_strategy_questions(start, end):
    """Koridorda gerçekten dağ veya yerleşim varsa stratejik tercih sorar."""
    try:
        n = 40
        pts = [(start["lat"] + (end["lat"] - start["lat"]) * i / (n - 1),
                start["lng"] + (end["lng"] - start["lng"]) * i / (n - 1)) for i in range(n)]
        q = ("latitude=" + ",".join(f"{a:.5f}" for a, _ in pts)
             + "&longitude=" + ",".join(f"{b:.5f}" for _, b in pts))
        elev = get_json(f"https://api.open-meteo.com/v1/elevation?{q}", timeout=6, retries=1)["elevation"]
    except Exception as e:
        print(f"[Ön tarama] yükseklik alınamadı: {e}")
        elev = []
    questions = []
    if elev:
        ridge = max(elev) - max(elev[0], elev[-1])     # uçlardan daha yüksek bir sırt var mı?
        if ridge > 150:
            questions.append({
                "id": "tunnel_strategy", "icon": "landscape",
                "title": f"Yol üzerinde {ridge:.0f} m yüksekliğinde sırt var",
                "text": f"Kuş uçuşu hatta en yüksek nokta {max(elev):.0f} m. Tünelle kısa bir geçiş mi, "
                        "yüzeyden dolaşan daha ucuz bir hat mı tercih edersiniz?",
                "options": [{"value": "tunnel", "label": "Tünel öncelikli (kısa)", "icon": "subway"},
                            {"value": "surface", "label": "Yüzey öncelikli (ucuz)", "icon": "trending_up"}]})
    try:
        lat = sorted((start["lat"], end["lat"]))
        lng = sorted((start["lng"], end["lng"]))
        bb = f"{lat[0] - .01},{lng[0] - .01},{lat[1] + .01},{lng[1] + .01}"
        body = urllib.parse.urlencode({"data": f'[out:json][timeout:8];node["place"~"^(city|town|village)$"]({bb});out tags 40;'}).encode()
        towns = _first_answer(osm.OVERPASS_URLS[:2], body)["elements"]
        names = [t["tags"]["name"] for t in towns if t.get("tags", {}).get("name")]
    except Exception as e:
        print(f"[Ön tarama] yerleşim alınamadı: {e}")
        names = []
    if names:
        listed = ", ".join(names[:4]) + (f" ve {len(names) - 4} yer daha" if len(names) > 4 else "")
        questions.append({
            "id": "bypass_strategy", "icon": "location_city", "title": f"Koridorda {len(names)} yerleşim var",
            "text": f"{listed}. Güzergâh bu yerleşimlerin dışından mı dolaşsın?",
            "options": [{"value": "bypass", "label": "Çevre yolu (dışarıdan)", "icon": "alt_route"},
                        {"value": "cut_through", "label": "Merkezden geç (kısa)", "icon": "straight"}]})
    return {"has_questions": bool(questions), "questions": questions}
