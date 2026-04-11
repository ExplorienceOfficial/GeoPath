# GeoPath PRO — Sistem Dokümantasyonu (0'dan 100'e)

> **Versiyon:** 3.0 PRO (KGM Dijital İkiz Sürümü)
> **Geliştirici:** Explorience Co.  
> **Tarih:** Nisan 2026  
> **Amaç:** Türkiye'de karayolu güzergah optimizasyonu ve Karayolları Genel Müdürlüğü (KGM) kurumsal dijital ikiz yönetimi için gerçek CBS verilerine dayalı Q-Learning destekli mühendislik analiz aracı.

---

## 1. Genel Mimari

```mermaid
graph TD
    A[Kullanıcı Arayüzü<br/>HTML/CSS/JS + Leaflet + Three.js] -->|Eel WebSocket| B[Python Backend<br/>main.py]
    B --> C[Veri Toplama <br/>collector.py]
    C --> D1[NASA SRTM & OSM]
    C --> D2[USGS & AFAD Sismik]
    B --> E[KGM Kurumsal Standartları<br/>kgm_standards.py vb.]
    B --> F[A* & Q-Learning<br/>pathfinder.py]
    F --> G[Explainable AI<br/>explainer.py]
    G --> H[Sonuç Panelleri<br/>KGM / Risk / Teknik]
```

---

## 2. Dosya Yapısı

```
geopath/
├── main.py                      # Ana uygulama — Eel sunucu, orkestratör
│
├── engine/                      # Analiz ve Mühendislik Motoru
│   ├── pathfinder.py            # A* ve Q-Learning yol bulma (elevation-aware)
│   ├── analyzer.py              # Rota analizi (gerçek veri tabanlı risk)
│   ├── explainer.py             # XAI: Kullanıcıya karar nedenlerini açıklar
│   ├── kgm_standards.py         # KGM 2022 Karayolu Tasarım El Kitabı Motoru
│   ├── uys.py                   # Üstyapı Yönetim Sistemi (PCI, IRI, HDM-4)
│   ├── lcca.py                  # Yaşam Döngüsü Maliyet Analizi (NBD, Bütçe)
│   ├── asset_manager.py         # Sanat Yapıları (Köprü/Tünel sağlığı)
│   ├── safety_ops.py            # Trafik Güvenliği ve Kış Operasyonları
│   ├── construction.py          # İnşaat takvimi hesabı
│   ├── eia.py                   # ÇED Skoru
│   └── real_data/               # CBS API Entegrasyonları
│       ├── collector.py         # Ana toplayıcı
│       ├── elevation.py, osm.py, seismic.py, afad.py...
│
└── web/                         # Modern Frontend
    ├── index.html               # Floating UI tabanlı Ana UI
    ├── style.css                # Glassmorphism, Dark/Light Theme CSS
    ├── app.js                   # UI Interaksiyonları & Eel köprüsü
    ├── i18n.js                  # Çoklu dil (TR/EN) desteği
    ├── kgm-dashboard.js         # KGM Panellerinin Render Mimarisi
    ├── analysis.js              # Teknik paneller
    └── terrain3d.js             # Three.js 3D gösterim
```

---

## 3. KGM Dijital İkiz Ekosistemi

Versiyon 3.0 ile entegre edilen Karayolları Genel Müdürlüğü mühendislik altyapısı:

### 3.1 Tasarım Standartları (`kgm_standards.py`)
- Otoyol, Devlet Yolu (Sınıf 1/2) ve İl Yolu tiplerine göre otomatik kontrol.
- Boyuna eğim (%4-9), kurp yarıçapı, devers hesapları, görüş mesafesi kontrolü.
- Her aşamada `[GEO-0xx]` ihlal, uyarı ve geçme raporları.

### 3.2 Üstyapı Yönetim Sistemi (`uys.py`)
- **PCI** (Pavement Condition Index - ASTM D6433) puanlaması.
- **IRI** (Uluslararası Pürüzlülük İndeksi) bazlı konfor sınıflandırması.
- HDM-4 modeliyle 5 yıllık bozulma projeksiyonu.
- AASHTO 93 metoduna göre esnek üstyapı (BSK) katman kalınlığı optimizasyonu.

### 3.3 YDMA / Yaşam Döngü Maliyet Analizi (`lcca.py`)
- 20 yıllık Net Bugünkü Değer (NBD) hesapları.
- Kullanıcı maliyetleri: Yakıt, lastik, amortisman, seyahat süresi (TİG hesabı).
- OVP (Orta Vadeli Program) KGM Milyar TL Bütçesine oranla "Proje Harcama Etkisi".
- Standart bakım vs. "Erken Müdahale" senaryo simülasyonu.

### 3.4 Sanat Yapıları (`asset_manager.py`)
- Yapısal Sağlık İndeksi (SHI) hesaplaması.
- TBDY-2018 Köprü Deprem Yönetmeliği'ne uygun spektral ivme (AFAD verisinden aktarım) riskleri.
- Rutin, Detaylı ve Özel muayene periyodunun belirlenmesi.

### 3.5 Trafik Güvenliği ve Kış (`safety_ops.py`)
- Keskin viraj, dik iniş ve heyelan riskini birleştiren "Kaza Kara Noktası (KKNO)" makine tespiti.
- Arazi eğimi ve rakıma göre "Çığ Bölgeleri" haritalaması.
- Bölge kar haritasına göre km başına sezonluk tuz (ton) ve solüsyon planlaması.

---

## 4. XAI (Açıklanabilir Yapay Zeka)

`explainer.py` üzerinden çalışan **Açıklanabilir AI Katmanı**, yapay zekanın "neden o rotayı seçtiğini" son kullanıcıya insan dilinde anlatır:

- **Eğim Kararları:** *"Bölgedeki %15'lik zirveyi aşmak yerine kuzeybatıdaki %4 eğimli vadi geçişi %30 maliyet avantajı için tercih edildi."*
- **Sismik Kararlar:** *"USGS verisine göre fay hattına 800m mesafeden kaçınılarak rota doğuya kaydırıldı."*
- **Maliyet vs. Hız:** Farklı profil parametrelerinin (Dengeli, Güvenli, Kısa) A* Heuristic uzayındaki yansımaları raporlanır.

---

## 5. Rota Optimizasyon Motoru (`pathfinder.py`)

A* algoritması ile **Q-Learning** (Reinforcement Learning) altyapısının birleşimi:
- Çoklu durak sıralama (TSP optimizasyonu).
- Rota üzerinde manuel değişiklik yapabilme (Drag and Drop Editing).
- 4 farklı profil: ⚖️ Dengeli, 💰 Ekonomik, 🛡️ Güvenli, 📏 Kısa.

---

## 6. Veri Kaynakları & Harita

- **İzole Sınırlar (Maskesiz Bound):** Leaflet harita sınırları `maxBounds` ile sadece Türkiye ve KKTC coğrafyasının görünmesi / manipüle edilebilmesine izin verecek şekilde konfigüre edilmiştir. Dış alanlar gösterilmez.
- **Live NASA FIRMS:** Yangın durumları otomatik çekilir.
- **USGS & AFAD:** Hem küresel hem yerel sismik veri birleşimi (`element-wise maximum`).
- **OSM:** Açık kaynak taşkın, hidroloji ve yerleşim haritalaması.

> [!CAUTION]
> Ticari kullanımlarda OpenStreetMap (ODbL) verisine atribüsyon/atıf verilmesi yasal bir zorunluluktur. KGM fiyatları her yıl çıkan pdf'lere göre (`analyzer.py`) güncellenmelidir.

---

## 7. Frontend UI / UX 

Tamamen modern standartlarla yenilenmiş CSS/JS altyapısı:
- **Floating Toolbar & Sidebar:** Modern "Glassmorphism" arka planlarıyla cihazdan bağımsız esnek yüzeyler. Menü öğeleri üzerine gelindiğinde akıcı şekilde genişleyen Sidebar.
- **Karanlık / Aydınlık Tema:** Dinamik geçiş ve uyumlu Dropdown CSS hileleriyle (Browser native select yerine SVG maskeleme) her formata uygun modernlik.
- **i18n Tam Destek:** İngilizce/Türkçe arası dinamik canlı geçiş.
- **Three.js Modal Temsili:** Tüm CBS ve arazi katmanları `terrain3d.js` ile web tarayıcısı üzerinden native izlenebilir.

---
> **© 2026 Explorience Co.** — KGM Dijital İkiz Sürümü Sistem Dokümantasyonu
