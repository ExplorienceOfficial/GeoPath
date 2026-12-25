# GeoPath algoritması

Bu belge motorun nasıl karar verdiğini, incelemede bulunan hataları ve bilinen sınırları anlatır.
Sonuçlar ön fizibilite düzeyindedir; kesin proje yerine geçmez.

## 1. Akış

| Adım | Ne yapar | Dosya |
|---|---|---|
| Veri | Yükseklik (~30 m), OpenStreetMap, deprem, yangın, hava | `engine/real_data/` |
| Yol ağı | OSM yollarını ortak düğümlerinden bağlı graf yapar | `engine/roadnet.py` |
| Kaba arama | Konum ve yol kotunu birlikte arar (3B A*) | `pathfinder._astar3` |
| İnce arama | Kaba koridorun çevresinde kesin hattı bulur | `pathfinder._astar` |
| Yatay tasarım | Klotoid, daire, klotoid kurplar | `engine/alignment.py` |
| Düşey tasarım | Kırmızı kot: dinamik programlama, sonra doğrusal programlama | `engine/profile.py` |
| Yapılar, metraj | Köprü, viyadük, tünel, m³, M₺ | `structures.py`, `costing.py` |
| Karar | Üç seçeneği beş ölçütle puanlar | `strategy_selector.py` |

### Kaba arama
Durum: `(satır, sütun, yol kotu, açık yol / tünel)` ve yol ağının düğümleri. Her adımın bedeli M₺:

```
bedel = [ (yapım + arsa + risk + bakım) + toprak işi(kot farkı) veya tünel + taşıt gideri(eğim) ] × uzunluk
        + dönüş + kavşak + tünel ağzı
```

Araziden bir yol düğümüne girilebilir, ağ boyunca ilerlenir, istenen düğümden yeni bağlantı yolu açılarak
çıkılır. Yola giriş ve çıkış yarım kavşak bedelidir. Yolu kullanmanın bedeli yenileme ve sınıfına göre
genişletmedir: devlet yolunda yeni işin %12'si, toprak yolda %70'i.

### Seçenekler
| Seçenek | Fark |
|---|---|
| Mevcut yol ağırlıklı | Yeni yapım 2,5 kat pahalı sayılır, bağlantı bedeli yarıya iner |
| Karma | Gerçek fiyatlarla en ucuz birleşim |
| Yeni | Mevcut yollar kullanılmaz |

Karar puanı = beş ölçüt (ekonomi %40, güvenlik %20, çevre %15, sosyal %15, mühendislik %10)
+ 35 × mevcut yol oranı − ihlal başına 15.

### Boyuna eğim kuralları
| Kural | Değer | Dayanak |
|---|---|---|
| Açık yol, mutlak üst sınır | %8, yol sınıfı daha düşükse o | Proje kuralı |
| Yeni tünel, üst sınır | %5 | AB 2004/54/EC Ek I 2.2.2; KGM tünel güvenliği sunumu |
| Yeni tünelde ek maliyet eşiği | %3 | AB 2004/54/EC Ek I 2.2.3: risk analizi ve ek önlem |
| %3 üstü açık yol | Taşıt gideri artar | Model bağıntısı: 1 + 8 × (eğim − 0,03) |
| Açık yarma / dolgu | En çok 30 m / 18 m, ötesi tünel / viyadük | Proje kabulü |
| Düşey kurp | K değeri görüş mesafesinden | `profile.required_k` |

Kaynaklar: [2004/54/EC Ek I](https://legislation.gov.uk/eudr/2004/54/annexes/adopted),
[KGM, Karayolu Tünellerinde Güvenlik](https://www.kgm.gov.tr/SiteCollectionDocuments/KGMdocuments/Otoyollar/YeraltiYapiIsltGuvSemineri/7Ekim/KarayoluTunellerindeGuvenlik.pdf).
KGM'nin bağlayıcı bir tünel eğimi maddesine ulaşılamadı; proje aşamasında güncel şartnameden doğrulanmalıdır.

## 2. Bulunan ve düzeltilen hatalar

| # | Hata | Etkisi | Düzeltme |
|---|---|---|---|
| 1 | Tünele ayrı eğim sınırı yoktu | Hat tepenin içinde %8 ile çıkıp iniyordu | %5 sınır, %3 üstü ek bedel |
| 2 | Düşey tasarım yalnız yerel iyileştirme yapıyordu | Kırmızı kot boş yere araziye doğru tırmanıyordu | Bütün kotları tarayan dinamik programlama |
| 3 | Arama tüneli yalnız dik hücrede ücretlendiriyordu | Plato altındaki kilometreler bedava görünüyordu | Yol kotu aramaya eklendi |
| 4 | Yollar ızgara lekesi olarak tutuluyordu | Bağlantısız yollar arasında sıçrama; plan tasarımda kayboluyordu | Gerçek yol ağı |
| 5 | Mevcut yolun virajları yeni yol standardına zorlanıyordu | Hat yoldan kopup yeni inşaata dönüyordu | Yolun kendi geometrisi korunur, yerel hız yazılır |
| 6 | Köy içi ve toprak yollar haritadan istenmiyordu | Bağlantı seçenekleri eksikti | Sorguya eklendi (1.600 km²'ye kadar) |
| 7 | Ortak taşıt gideri karara tam katılıyordu | İki kat pahalı yol "neredeyse eşit" görünüyordu | Yalnız fazladan gider karşılaştırılır |
| 8 | Yaşam döngüsü ortalama eğimi kullanıyordu | Uzun %8 rampalar hesapta kayboluyordu | Nokta nokta hesap |
| 9 | Çapraz adım, köşeden değen engellerin arasından geçiyordu | Yasak bölge ve dere sızdırıyordu | İki yan hücre de denetlenir |
| 10 | Adım bedeli yalnız varış hücresinden alınıyordu | A→B ile B→A farklı sonuç veriyordu | İki hücrenin ortalaması |
| 11 | 17–30 m yarma aramada tünel, metrajda yarma fiyatlıydı | Raporlanan maliyet planlanandan yüksekti | Tek fiyat kuralı |
| 12 | Peş peşe virajlar ayrı kara nokta sayılıyordu | Mevcut yol güvenlikte 0 alabiliyordu | 300 m içi tek kesim |

## 3. Ölçülen sonuç

Aynı uç noktalar, gerçek veri, 26 Aralık 2026. "Önce" sütunu eski motorun önerdiği seçenektir.

| Rota | Önce: maliyet, mevcut yol, tünel eğimi | Şimdi: maliyet, mevcut yol, tünel eğimi | Boy (önce → şimdi) |
|---|---|---|---|
| Bazlambaç → Büyük Kışla | 1.742 M₺, %12, %8 | 667 M₺, %76, yeni tünel yok | 23,3 → 32,9 km |
| Gölbaşı | 575 M₺, %63, %8 | 422 M₺, %79, yeni tünel yok | 21,0 → 22,8 km |
| Bolu | 1.616 M₺, %34, tünel yok | 1.015 M₺, %82, tünel yok | 32,4 → 34,5 km |
| Kaz Dağları | 2.674 M₺, %3, %8 | 2.900 M₺, %0, %3 | 28,8 → 22,9 km |
| Zigana | 3.014 M₺, %24, %8 | 4.048 M₺, %7, %5 | 28,6 → 22,1 km |

Son iki rotada maliyet arttı. Eski sonuçlar %8 eğimli tünellerle hesaplanmıştı ve uzun dik rampaların taşıt gideri
hesaba girmiyordu; yani ucuz görünmelerinin bir kısmı hatadandı.

## 4. Bilinen sınırlar

- **Birim fiyatlar varsayımdır.** Ayarlar → Birim fiyatlar'dan güncellenmelidir.
- **Yükseklik ~30 m çözünürlüklüdür.** Dik yamaçta mevcut yolun kotu 10 m kadar sapabilir; bu yüzden yoldan 12 m'ye
  kadar ayrılan kırmızı kot hâlâ "mevcut yol" sayılır.
- **Zemin sınıfı tahmindir.** Tünel ve yarma maliyeti sondajla değişir.
- **Kaba arama ayrıktır.** Hücre ~100–250 m, kot adımı birkaç metredir; bulunan hat matematiksel en iyi olmayabilir.
- **Çok sarp arazide** "mevcut yol ağırlıklı" seçenek, uygun eğimli yol yoksa az mevcut yol içerebilir. Kartta gerçek oran yazar.
- **Trafik** girilmediğinde yol sınıfının tipik değeri kullanılır.
