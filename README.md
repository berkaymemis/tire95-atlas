# Tire95+ | Kenti Benim Gözümden Gör
### 1/5000 Nazım İmar Planı Etkileşimli Empati, Erişilebilirlik ve Karşılaştırma Atlası

> 🚀 **Canlı Web Uygulaması:** **[https://tire95.bm-geo.com](https://tire95.bm-geo.com)**

[![Python 3.12](https://img.shields.io/badge/Python-3.12-blue.svg)](https://www.python.org/)
[![Leaflet](https://img.shields.io/badge/Leaflet-1.9.4-brightgreen.svg)](https://leafletjs.com/)
[![CRS EPSG:5253](https://img.shields.io/badge/CRS-EPSG%3A5253%20(TUREF)-orange.svg)](https://epsg.io/5253)
[![WHO Standards](https://img.shields.io/badge/Age%20Standard-WHO%20Gerontology-purple.svg)](https://www.who.int/)
[![Zero Synthetic Data](https://img.shields.io/badge/Data%20Integrity-Zero%20Synthetic%20Data-emerald.svg)](#bilimsel-d%C3%BCr%C3%BCstl%C3%BCk-ve-veri-eti%C4%9Fi)

**Tire95+**, Bernard van Leer Vakfı'nın öncülük ettiği **Kent95** (*"Kenti 95 cm boyundaki 3 yaşındaki bir çocuğun gözünden görseydiniz neyi farklı yapardınız?"*) felsefesini, **1/5000 Nazım İmar Planı** ölçeğine ve **çoklu empati personolarına** uyarlayan açık kaynaklı yerel Web CBS ve kentsel analiz atlasıdır.

İzmir'in Tire ilçesi için hazırlanan bu atlas; mevcut fiili kentsel dokuyu, eski (mer'i) 1/5000 imar planını ve **kullanıcının hazırladığı Yeni 1/5000 Revizyon Nazım İmar Planı'nı** 7 farklı kentli deneyimi üzerinden bilimsel olarak kıyaslar.

---

## 🌟 Temel Özellikler

### 1. Üçlü Senaryo Kıyası (Mevcut ↔ Mer'i ↔ Yeni Plan)
Üst çubuktan tek tıkla senaryolar arası dinamik geçiş:
* **1/1000 Mevcut Durum:** 3.415 fiili sokak (kaldırım genişliği, işgal ve kaplama envanteri), 259 mevcut donatı, 17 kritik sağlık tesisi ve AFAD toplanma alanları.
* **Mer'i (Eski) 1/5000 Plan:** 2.559 planlı yol aksı ve 843 eski mer'i donatı alanı.
* **Yeni 1/5000 Planım (`PLAN_ÇİZİMİ.gpkg`):** Kullanıcının tasarladığı **175,4 km kesintisiz plan şebekesi (1.286 aks)**, 365 nitelikli donatı odağı ve MPYY 1.1.7 standartlarında 961 plan yapı adası.
* **Δ Kazanım Modu:** Yeni plan kararlarının kente sağladığı net mekânsal iyileşme farkı.

---

### 2. 7 Farklı Empati / Persona Modu
Kapsayıcı kentsel planlama için her profilin gerçek yürüme hızı, eğim hassasiyeti ve çevresel bariyer eşikleri modellenmiştir:

| Persona | Hız (m/s) | Yokuş Eşiği | Odak Donatılar &amp; Kriterler |
| :--- | :---: | :---: | :--- |
| **Genel Bakış (Kent95+)** | 1,20 m/s | &gt;%10 | Tüm kentliler için dengeli erişilebilirlik ve plan kazanımları |
| **Ya Çocuk Olsaydım? (95 cm)** | 0,90 m/s | &gt;%6 | **DSÖ 0–4 Erken Çocukluk:** Oyun parkı, kreş, kaldırım işgali, NO₂ egzoz maruziyeti |
| **Ya Yaşlı Olsaydım? (75+ WHO)** | 0,75 m/s | &gt;%5 | **DSÖ 75+ İleri Yaşlı (Old-Old):** Sağlık tesisi, dinlenme parkı, yaz yüzey ısısı (LST °C) |
| **Ya Tekerlekli Sandalyede Olsaydım?** | 0,85 m/s | &gt;%6 | **TS 9111 Engelsiz Standart:** Sıfır kot geçişi, ≥1,5 m kaldırım, bozuk kaplama filtresi |
| **Ya Gece Eve Dönen Genç Kadın Olsaydım?** | 1,25 m/s | &gt;%12 | **DSÖ 15–24 Gençlik:** 24 saat aktif zeminler, gece canlılığı (GCPE), Space Syntax (NAIN) |
| **Ya Bisikletle İşe/Okula Gitseydim?** | 3,80 m/s | &gt;%8 | **Mikromobilite:** Düz ova koridorları, yeşil akslar, hava kalitesi |
| **Ya Deprem Anında Tahliye Oluyor Olsaydım?** | 1,10 m/s | &gt;%12 | **Afet Güvenliği:** Diri fay yakınlığı, AFAD toplanma alanları (su/WC/enerji), geniş tahliye koridorları |

---

### 3. Canlı "Buradan Yürü!" (PlanX 4.23.0 Ağ &amp; İzokron Motoru)
Kullanıcı Tire içinde herhangi bir konut adasına veya sokağa tıkladığında:
* Seçili personanın yürüme parametrelerine göre gerçek sokak grafı üzerinde **5 ve 10 dakikalık gerçek yürüme izokron poligonu** çizilir.
* En yakın Park, Eğitim, Sağlık, Sosyal Tesis ve Toplanma Alanına **en kısa rota (Shortest Path)** çıkarılır.
* Rota üzerindeki dik yokuşlar, kaldırımsız sokaklar ve yüksek ısı/NO₂ maruziyetli bariyer segmentleri haritada renk kodlarıyla gösterilir.
* Aynı nokta için Mevcut Durum, Mer'i 1/5000 ve Yeni 1/5000 Plan rotaları tek ekranda anında kıyaslanır.

---

### 4. Zengin Mahalle ve Ada Karneleri
Tire'nin 25 kentsel alt bölgesine veya plan adalarına tıklandığında açılan sağ panel:
* **TÜİK 2025 Demografisi:** Çocuk (0–14) ve yaşlı (64+) nüfus ve oranları.
* **DSÖ / WHO Gerontoloji Dağılımı:** 0–4 Erken Çocukluk, 15–24 Gençlik (Youth), 60–74 Genç Yaşlı (Young-Old) ve 75+ İleri Yaşlı (Old-Old) kırılımları.
* **2025 → 2045 Kohort Projeksiyonu:** 2045 yılında 75+ yaş nüfusun Tire genelinde **tam 1,98 kat (4.167 → 8.252)** artacağını gösteren dinamik uyarı.
* **Kıyas Tablosu:** Yürüme mesafeleri (m), kişi başı yeşil alan (m²), yeterli kaldırım oranı (%) ve gece canlılığı (GCPE) karşılaştırması.
* **Veriye Dayalı Empati Cümlesi:** Mahallenin gerçek verilerinden dinamik üretilen birinci tekil şahıs kentsel deneyim anlatımı.

---

## 🔬 Bilimsel Dürüstlük ve Veri Etiği

Bu atlas geliştirilirken kesin bilimsel şeffaflık ilkeleri benimsenmiştir:
1. **Sıfır Sentetik Veri:** Atlasta tek bir satır dahi yapay/uydurma veri üretilmemiştir. Sadece resmi veriler (TÜİK, Sentinel-5P, Landsat-8/9, 30m DEM, AFAD ve gerçek imar planları) kullanılmıştır.
2. **Metrik Hesaplama:** Tüm mesafe, alan, izokron ve ağ analizleri **`EPSG:5253` (TUREF / TM30 - Metre)** izdüşümünde çalıştırılmış; web haritası gösterimi için yalnızca çıktılar WGS84 (`EPSG:4326`) formatına dönüştürülmüştür.
3. **DSÖ (WHO) Uyumu:** Yaş kırılımları ve kohort bileşenleri Dünya Sağlık Örgütü'nün küresel gerontoloji standartlarına uygun olarak tasarlanmıştır.

---

## 📁 Proje Dizin Yapısı

```text
tire95_atlas/
├── backend/
│   ├── server.py              # Yerel Web CBS & REST API sunucusu (FastAPI/HTTP)
│   └── walk_engine.py         # PlanX 4.23.0 gerçek zamanlı ağ izokron & rota motoru
├── config/
│   └── personas.json          # Merkezi persona tanımları, hızlar, ağırlıklar & DSÖ eşikleri
├── data/
│   ├── kaynak_planlar/        # Gerçek kaynak GPKG dosyaları (Mevcut, Mer'i, Yeni Plan)
│   ├── donatilar_*.geojson    # Senaryo bazlı donatı envanterleri
│   ├── sokaklar_*.geojson     # Senaryo bazlı gerçek sokak ağları
│   ├── mahalleler.geojson     # 25 alt bölge empati skorları ve karneleri
│   ├── plan_adalari.geojson   # 961 plan yapı adası (MPYY 1.1.7)
│   ├── summary.json           # İlçe özeti, kohort serisi ve DSÖ standartları
│   └── networks.pkl           # Önceden düğümlenmiş hızlı PlanX ağ grafı önbelleği
├── etl/
│   └── build_data.py          # EPSG:5253 metrik analiz ve veri üretim boru hattı
├── frontend/
│   ├── index.html             # Temiz, modern Kent95 temalı web harita arayüzü
│   ├── styles.css             # Kent95 kartografik tasarım dili & persona stilleri
│   └── app.js                 # Etkileşimli harita denetleyicisi (Leaflet GL)
├── tests/
│   └── test_atlas.py          # Otomatik veri bütünlüğü ve motor testleri
├── TIRE95_BASLAT.bat          # Tek tıkla yerel sunucuyu başlatan çalıştırma dosyası
└── TIRE95_CANLI_LINK_BASLAT.bat # Tek tıkla güvenli Cloudflare tüneli açan paylaşım dosyası
```

---

## 🚀 Kurulum ve Çalıştırma

### Gereksinimler
* Windows / Linux / macOS
* Python 3.10+ (GeoPandas, Shapely, PyOgrio, SciPy, Rasterio)
* Yerel PLN3113 kütüphanesi (`pln3113_nip.core.planx_engine`)

### 1. Yerel Olarak Başlatma (Localhost)
Klasördeki **`TIRE95_BASLAT.bat`** dosyasına çift tıklayın veya terminalden çalıştırın:
```bash
python backend/server.py --host 127.0.0.1 --port 8795
```
Tarayıcınızda otomatik olarak açılır: **`http://127.0.0.1:8795`**

### 2. Canlı İnternet Paylaşımı (Hoca / Jüri / Telefon İçin)
Klasördeki **`TIRE95_CANLI_LINK_BASLAT.bat`** dosyasına çift tıklayın. Sistem otomatik olarak güvenli bir Cloudflare HTTPS tüneli açar ve ekranda dünyadan erişilebilir canlı bağlantı linkini üretir:
```text
https://xxxx-xxxx-xxxx.trycloudflare.com
```

### 3. Otomatik Testleri Çalıştırma
```bash
pytest tests/test_atlas.py -v
```

---

## 👤 Geliştirici & Lisans
* **Geliştirici:** Berkay Memiş (Şehir ve Bölge Plancısı)
* **Kapsam:** PLN3113 Nazım İmar Planı ve Kentsel Analiz Stüdyosu
* **Lisans:** MIT Lisansı
