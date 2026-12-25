@echo off
rem GeoPath PRO baslatici: ilk acilista kurulumu yapar, sonra uygulamayi acar.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Ilk kurulum yapiliyor, birkac dakika surebilir...
    py -3 -m venv .venv || python -m venv .venv || goto hata
)
if not exist ".venv\geopath-kurulu" (
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto hata
    echo ok> ".venv\geopath-kurulu"
)
".venv\Scripts\python.exe" main.py
if errorlevel 1 goto hata
exit /b 0
:hata
echo.
echo GeoPath baslatilamadi. Python 3.11 veya ustu ve Chrome/Edge kurulu olmali.
pause
exit /b 1
