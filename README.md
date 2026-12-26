# 🛣️ GeoPath PRO — Karayolu Güzergâh Ön Tasarım Aracı

Haritada iki nokta seçin; GeoPath gerçek arazi verisini indirir, en uygun koridoru bulur ve **yatay + düşey
geometrisi kurulmuş, metrajı ve maliyeti çıkarılmış** bir yol ön tasarımı üretir.

> Ön fizibilite aracıdır. Birim fiyatlar ve zemin katmanı varsayım/tahmindir; kesin proje, keşif veya jeoteknik
> etüt yerine geçmez.

## Ne yapar?

| Adım | Yöntem | Kod |
|---|---|---|
| Veri | Yükseklik (~30 m), OpenStreetMap, USGS/AFAD, NASA FIRMS, Open-Meteo — paralel, önbellekli | `engine/real_data/` |
| Koridor | Yol kotunu da arayan 3B A* + gerçek yol ağı; mevcut yola bağlanır, izler, ayrılır | `engine/pathfinder.py`, `engine/roadnet.py` |
| Seçenekler | Mevcut yol ağırlıklı, karma ve yeni güzergâh; tek tıkla geçiş | `engine/strategy_selector.py` |
| Yatay tasarım | Klotoid–daire–klotoid kurplar, asgari yarıçap, dever, görüş mesafesi | `engine/alignment.py` |
| Düşey tasarım | Doğrusal programlama ile kırmızı kot; eğim ve K değeri kısıt olarak | `engine/profile.py` |
| Sanat yapıları | Akarsu kesişiminden köprü/menfez, kot farkından viyadük/tünel | `engine/structures.py` |
| Maliyet | Metraj × birim fiyat (`engine/unit_prices.py`) | `engine/costing.py` |
| Kavşaklar | Trafik ve hıza göre dönel/köprülü tip, görüş mesafesi, tünel ve kavşak aralığı denetimi | `engine/junctions.py` |
| Karşılaştırma | Mevcut yolu iyileştirme / yeni yol, çok kriterli analiz | `engine/strategy_selector.py` |

Ayrıca: rota sürükleyerek düzenleme ve yeniden hesap, ısı haritaları, 3B model, YDMA, AASHTO 93 üstyapı, şerit ve
hizmet seviyesi, ÇED ön değerlendirme, heyelan/çığ, trafik güvenliği, PDF rapor.

**Dışa aktarma:** `.geopath`, KMZ, DXF (UTM metre, plan + boykesit), SVG, LandXML 1.2, istasyon raporu, metraj tablosu (Excel/CSV), PDF.
**İçe aktarma:** GeoJSON / KML / KMZ (sit alanı ve askeri bölge geçilemez olur, fay sismik riski artırır).

## Kurulum

Python 3.11+ ve Chrome veya Edge gerekir. Windows'ta **`GeoPath.bat`** dosyasına çift tıklayın: ilk açılışta
kurulumu yapar, sonra uygulamayı başlatır. Elle kurulum:

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

İlk açılışta demo hesaplar oluşturulur (`user` / `user123`). Parola değiştirmek için: `python -m engine.auth user`

## Kullanım

1. Haritaya tıklayarak veya arama kutusundan başlangıç ve bitişi seçin; isterseniz durak ekleyin.
2. Dişli menüsünden öncelik, yol sınıfı ve mevsimi ayarlayın.
3. **Analiz Et** → hızlı (otomatik) veya detaylı (KGM parametreleri) mod. 20 km'lik hat tipik olarak 10–15 sn sürer.
4. **Rotayı Düzenle** ile noktaları sürükleyin; tasarım ve maliyet yeniden hesaplanır.

## Birim fiyatlar ve veri anahtarı

**Ayarlar → Birim Fiyatlar** ekranındaki 25 kalem varsayımdır; güncel KGM listesiyle değiştirin. Değişiklik hem güzergâh
seçimini hem maliyeti etkiler, `data/settings.json` içinde saklanır ve git'e girmez. Yangın katmanı için ücretsiz
NASA FIRMS anahtarı da aynı ekrana girilir; anahtar yoksa katman "Alınamadı" görünür.

## Sabit kurallar

- Yeni tünelde boyuna eğim %5'i geçmez; %3'ün üstü ek maliyet sayılır (AB 2004/54/EC).
- Yol eğimi hiçbir koşulda %8'i geçmez (`MAX_GRADE_CAP`). Uç kota bu eğimle ulaşılamıyorsa sonuç ihlal olarak bildirilir.
- Mevcut yolu kullanan seçenek, kullandığı oranda ek puan alır (`BROWNFIELD_BONUS`).
- Alınamayan veri rastgele sayıyla doldurulmaz; Veri Kaynakları panelinde "Alınamadı" görünür.

## Algoritma

Motorun çalışması, düzeltilen hatalar, ölçümler ve bilinen sınırlar: [docs/ALGORITMA.md](docs/ALGORITMA.md)

## Web sürümü (Vercel)

Masaüstü sürümüyle aynı motor ve arayüz Vercel'de de çalışır: `web/` statik sunulur, `api/index.py` analizi
Python işlevi olarak yürütür, `web/cloud/eel.js` arayüzün çağrılarını HTTP'ye taşır.

```
vercel deploy --prod
```

- Projeler sunucuda saklanmaz; `.geopath` dosyası indirilir ve "Dosyadan aç" ile yüklenir. Birim fiyatlar tarayıcıda tutulur.
- Yangın verisi için Vercel ortam değişkeni: `NASA_FIRMS_KEY`.
- **Giriş ekranı güvenlik katmanı değildir:** hesaplar demo hesaplarıdır ve `/api/call` giriş denetlemez.

## Geliştirme

```bash
pip install -r requirements-dev.txt
python -m pytest tests -q
```

Testler internet gerektirmez ve her push'ta GitHub Actions'ta çalışır. Motor arayüzsüz de çağrılabilir: `from engine.pipeline import analyze`.
Ortam değişkenleri: `NASA_FIRMS_KEY`, `GEOPATH_PORT`, `GEOPATH_HEADLESS=1` (tarayıcı açmadan sunucu).

Harita verisi © OpenStreetMap katkıcıları (ODbL).

*Geliştirme: Explorience Co.*
