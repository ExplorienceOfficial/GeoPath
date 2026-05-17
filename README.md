# 🛣️ GeoPath PRO - KGM Dijital İkiz Ekosistemi

![Version](https://img.shields.io/badge/version-3.0_PRO-blue)
![Python](https://img.shields.io/badge/Python-3.11+-e3b21c?logo=python)
![Leaflet](https://img.shields.io/badge/Leaflet.js-Interactive_Map-199900)
![ThreeJS](https://img.shields.io/badge/Three.js-3D_Terrain-black)
![License](https://img.shields.io/badge/License-MIT-green)

**GeoPath PRO**, Türkiye karayolu ağının planlanması, analizi ve mühendislik değerlendirme süreçleri için geliştirilmiş, gerçek CBS (Coğrafi Bilgi Sistemleri) verilerine dayanan, **Q-Learning** destekli akıllı bir güzergah optimizasyon ve Karar Destek aracıdır.

Sistem, **Karayolları Genel Müdürlüğü (KGM)** mühendislik standartlarını, yapısal ömür senaryolarını (LCCA) ve açıklanabilir yapay zekayı (XAI) tek bir platformda birleştirir.

## ✨ Öne Çıkan Özellikler

- **🧠 Q-Learning & A* Pathfinding:** Arazi yüksekliği ve engellere (eğim, göl, şehir, deprem hattı) duyarlı akıllı rotalama.
- **🚥 KGM Tasarım Standartları Kontrolü:** KGM 2022 Karayolu Tasarım El Kitabı'na uygunluk kontrolü (Eğim, Kurp, Dever, Boyuna Profil ihlal ve uyarıları).
- **🛤️ Üstyapı Yönetim Sistemi (ÜYS):** PCI, IRI/FWD modellemeleri ve HDM-4 altyapısı ile AASHTO 93 esnek üstyapı kalınlık optimizasyonu.
- **💰 LCCA (Yaşam Döngü Maliyeti):** 20 yıllık yakıt, bakım, amortisman (Kullanıcı Maliyeti) ve OVP Bütçe Projeksiyonu simülatörü.
- **🏔️ 3D Arazi Gösterimi (Three.js):** NASA SRTM verisinden elde edilen topografyayı güzergah ile birlikte tarayıcıda 3 boyutlu interaktif izleme.
- **📡 Açıklanabilir AI (XAI):** "Neden bu rota seçildi?" sorusuna insan dilinde topografik, hidrolojik ve sismik gerekçelerle cevap üreten rapor paneli.
- **🚨 Gerçek Zamanlı Risk Katmanları:** 
  - **NASA FIRMS** (Canlı uydu yangın tespiti)
  - **USGS & AFAD** (Küresel ve Türkiye Yerel Deprem Birleşik Veritabanı)
  - **OpenStreetMap & CORINE** (Hidroloji, taşkın alanları, yerleşik düzen)

## 🏗️ Mimari ve Teknolojiler

| Bileşen                    | Teknoloji                           |
|----------------------------|-------------------------------------|
| **Backend / Analiz Engine**| Python (Eel, NumPy, SciPy)          |
| **Kullanıcı Arayüzü (UI)** | HTML5, Vanilla JS, Glassmorphism CSS|
| **Haritacılık (2D & 3D)**  | Leaflet.js, CartoDB/Voyager, Three.js  |
| **Veri Kaynakları**        | Overpass API (OSM), Elevation-API, AFAD, USGS |

## 🚀 Kurulum

1. Repoyu bilgisayarınıza klonlayın:
   ```bash
   git clone [https://github.com/kagankarki/GeoPath.git](https://github.com/ExplorienceOfficial/GeoPath.git)
   cd GeoPath
   ```

2. Python kütüphanelerini kurun (Virtual Environment önerilir):
   ```bash
   pip install -r requirements.txt
   ```

3. Uygulamayı başlatın:
   ```bash
   python main.py
   ```

## 📖 Nasıl Kullanılır?

1. Harita üzerinde **Türkiye sınırları** içerisinde herhangi bir Başlangıç (yeşil) ve Bitiş (kırmızı) noktası seçin. Toolbar üzerindeki akıllı arama çubuğu üzerinden de adres girebilirsiniz.
2. Dilerseniz araya "Durak Ekle" ile birden çok nokta koyun.
3. **Mevsimsel Şartları** (Kış: zemin sertleşir maliyet artar, İlkbahar: taşkın riski artar) ve **Profil Stratejisini** (Dengeli, Ekonomik, En Güvenli, En Kısa) ayarlayın.
4. **Analiz Et** butonuna bastığınızda, sistem NASA'dan topografyayı ve bölgedeki tüm güncel jeolojik/jeofizik verileri çekip A* algoritmasını çalıştırır.
5. Sol menü üzerinden *Risk Analizi*, *KGM Standartları*, *Maliyet Analizi* veya *Veri Kaynakları* gibi detaylı KGM raporlarına erişebilir, **3D Modeline** geçerek rotayı üç boyutlu arazisinde görebilirsiniz.

---
*Geliştirme: Explorience Co.*
