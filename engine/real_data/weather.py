"""
GeoPath Engine — Hava Durumu (Open-Meteo)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Anahtar gerektirmez. Lisans: CC BY 4.0 (open-meteo.com)
"""
from engine.net import get_json

API = "https://api.open-meteo.com/v1/forecast"

# WMO hava kodu → (açıklama, ikon kodu)
WMO = {
    0: ("açık", "01"), 1: ("az bulutlu", "02"), 2: ("parçalı bulutlu", "03"), 3: ("kapalı", "04"),
    45: ("sisli", "50"), 48: ("kırağılı sis", "50"),
    51: ("hafif çisenti", "09"), 53: ("çisenti", "09"), 55: ("yoğun çisenti", "09"),
    56: ("donan çisenti", "13"), 57: ("yoğun donan çisenti", "13"),
    61: ("hafif yağmur", "10"), 63: ("yağmur", "10"), 65: ("kuvvetli yağmur", "10"),
    66: ("donan yağmur", "13"), 67: ("kuvvetli donan yağmur", "13"),
    71: ("hafif kar", "13"), 73: ("kar yağışlı", "13"), 75: ("yoğun kar", "13"), 77: ("kar taneleri", "13"),
    80: ("sağanak", "09"), 81: ("kuvvetli sağanak", "09"), 82: ("şiddetli sağanak", "09"),
    85: ("kar sağanağı", "13"), 86: ("yoğun kar sağanağı", "13"),
    95: ("gök gürültülü fırtına", "11"), 96: ("dolulu fırtına", "11"), 99: ("şiddetli dolulu fırtına", "11"),
}


def fetch_weather(lat, lng):
    result = {"current": None, "forecast": [], "available": False,
              "summary": "Hava durumu alınamadı"}
    try:
        d = get_json(
            f"{API}?latitude={lat:.3f}&longitude={lng:.3f}&timezone=auto&forecast_days=5"
            "&current=temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,"
            "weather_code,rain,snowfall,is_day&wind_speed_unit=ms"
            "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,snowfall_sum",
            timeout=10, retries=1)
        c = d["current"]
        desc, icon = WMO.get(c["weather_code"], ("bilinmiyor", "03"))
        result["current"] = {
            "temp": c["temperature_2m"], "feels_like": c["apparent_temperature"],
            "humidity": c["relative_humidity_2m"], "wind_speed": c["wind_speed_10m"],
            "description": desc, "icon": icon + ("d" if c["is_day"] else "n"),
            "rain_1h": c["rain"], "snow_1h": c["snowfall"]}
        day = d["daily"]
        result["forecast"] = [
            {"date": day["time"][i], "description": WMO.get(day["weather_code"][i], ("", ""))[0],
             "temp_max": day["temperature_2m_max"][i], "temp_min": day["temperature_2m_min"][i],
             "rain_mm": day["precipitation_sum"][i], "snow_cm": day["snowfall_sum"][i]}
            for i in range(len(day["time"]))]
        result["available"] = True
        result["summary"] = f"{c['temperature_2m']:.0f}°C, {desc} · rüzgâr {c['wind_speed_10m']:.0f} m/s"
    except Exception as e:
        print(f"[Weather] {e}")
    return result
