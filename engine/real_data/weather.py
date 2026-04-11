"""
GeoPath Engine — OpenWeatherMap Hava Durumu Modülü
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Güzergah bölgesindeki anlık ve tahmin hava durumu.
Risk çarpanlarını mevsimsel modüle besler.
"""

import urllib.request, urllib.parse, json, ssl, os

_ssl = ssl.create_default_context()
_ssl.check_hostname = False
_ssl.verify_mode = ssl.CERT_NONE

# Ücretsiz API anahtarı (openweathermap.org'da kayıt ile alınır)
DEFAULT_KEY = os.environ.get("OWM_KEY", "")
OWM_BASE = "https://api.openweathermap.org/data/2.5"


def fetch_weather(lat, lng, api_key=None):
    """
    Bölgenin anlık hava durumunu ve 5 günlük tahminini çeker.

    Returns
    -------
    dict : {current: {...}, forecast: [...], risk_multipliers: {...}}
    """
    key = api_key or DEFAULT_KEY
    result = {
        "current": None,
        "forecast": [],
        "risk_multipliers": {},
        "available": False,
        "summary": ""
    }

    if not key:
        # API key yoksa varsayılan nötr değerler
        result["summary"] = "Hava durumu verisi için API anahtarı gerekli (OWM_KEY)"
        result["risk_multipliers"] = _default_multipliers()
        return result

    try:
        # Anlık hava durumu
        url = f"{OWM_BASE}/weather?lat={lat}&lon={lng}&appid={key}&units=metric&lang=tr"
        req = urllib.request.Request(url, headers={"User-Agent": "GeoPath-PRO/3.0"})
        with urllib.request.urlopen(req, context=_ssl, timeout=10) as resp:
            current = json.loads(resp.read().decode())

        result["current"] = {
            "temp": current.get("main", {}).get("temp", 0),
            "feels_like": current.get("main", {}).get("feels_like", 0),
            "humidity": current.get("main", {}).get("humidity", 0),
            "wind_speed": current.get("wind", {}).get("speed", 0),
            "description": current["weather"][0]["description"] if current.get("weather") else "",
            "icon": current["weather"][0]["icon"] if current.get("weather") else "01d",
            "rain_1h": current.get("rain", {}).get("1h", 0),
            "snow_1h": current.get("snow", {}).get("1h", 0),
        }

        # 5 günlük tahmin
        url5 = f"{OWM_BASE}/forecast?lat={lat}&lon={lng}&appid={key}&units=metric&lang=tr&cnt=8"
        req5 = urllib.request.Request(url5, headers={"User-Agent": "GeoPath-PRO/3.0"})
        with urllib.request.urlopen(req5, context=_ssl, timeout=10) as resp5:
            fc_data = json.loads(resp5.read().decode())

        for item in fc_data.get("list", [])[:8]:
            result["forecast"].append({
                "dt_txt": item.get("dt_txt", ""),
                "temp": item["main"]["temp"],
                "description": item["weather"][0]["description"] if item.get("weather") else "",
                "wind_speed": item.get("wind", {}).get("speed", 0),
                "rain_3h": item.get("rain", {}).get("3h", 0),
                "snow_3h": item.get("snow", {}).get("3h", 0),
            })

        # Risk çarpanlarını hesapla
        result["risk_multipliers"] = _calculate_weather_multipliers(result["current"], result["forecast"])
        result["available"] = True
        result["summary"] = _generate_weather_summary(result["current"])

        print(f"[Weather] ✓ {result['current']['temp']}°C, {result['current']['description']}")

    except Exception as e:
        print(f"[Weather] Hava durumu alınamadı: {e}")
        result["summary"] = "Hava durumu verisi alınamadı"
        result["risk_multipliers"] = _default_multipliers()

    return result


def _calculate_weather_multipliers(current, forecast):
    """Hava durumuna göre risk çarpanları hesaplar."""
    m = {"slope": 1.0, "seismic": 1.0, "soil": 1.0, "hydrology": 1.0, "vegetation": 1.0, "settlement": 1.0}

    if not current:
        return m

    rain = current.get("rain_1h", 0)
    snow = current.get("snow_1h", 0)
    wind = current.get("wind_speed", 0)
    temp = current.get("temp", 15)

    # Yağmur etkisi
    if rain > 5:
        m["slope"] *= 1.3     # Islak yamaç kayma riski
        m["soil"] *= 1.4      # Zemin suya doygun
        m["hydrology"] *= 1.5  # Taşkın riski artar
    elif rain > 1:
        m["slope"] *= 1.1
        m["soil"] *= 1.2
        m["hydrology"] *= 1.3

    # Kar etkisi
    if snow > 2:
        m["slope"] *= 1.4     # Buzlanma
        m["soil"] *= 1.2      # Donmuş zemin

    # Rüzgar etkisi
    if wind > 15:
        m["slope"] *= 1.15    # İş güvenliği riski

    # Don etkisi
    if temp < 0:
        m["soil"] *= 1.3      # Don-çözülme döngüsü
        m["slope"] *= 1.2

    # Tahmin bazlı ek çarpanlar
    total_rain_forecast = sum(f.get("rain_3h", 0) for f in forecast)
    if total_rain_forecast > 20:
        m["hydrology"] *= 1.2
        m["soil"] *= 1.1

    return m


def _default_multipliers():
    return {"slope": 1.0, "seismic": 1.0, "soil": 1.0, "hydrology": 1.0, "vegetation": 1.0, "settlement": 1.0}


def _generate_weather_summary(current):
    if not current:
        return ""
    temp = current.get("temp", 0)
    desc = current.get("description", "")
    wind = current.get("wind_speed", 0)
    rain = current.get("rain_1h", 0)

    parts = [f"{temp:.0f}°C, {desc}"]
    if wind > 10:
        parts.append(f"güçlü rüzgar ({wind:.0f} m/s)")
    if rain > 0:
        parts.append(f"yağış ({rain:.1f} mm/h)")
    return " · ".join(parts)
