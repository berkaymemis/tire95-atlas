# Opsiyonel Gerçek Veri Kancaları (`data/opsiyonel/`)

Tire95+ bilimsel dürüstlük ilkesi gereği **hiçbir zaman sentetik/uydurma veri üretmez**.
Kent95 İzmir örneğinde bulunan ancak mevcut çalışma klasörümüzde yer almayan ek verileri ileride temin ettiğinizde aşağıdaki dosya adlarıyla bu klasöre bırakıp `etl/build_data.py` betiğini yeniden çalıştırmanız yeterlidir:

1. **`rayic_bedel.csv`**
   - Sütunlar: `mahalle_adi,rayic_tl_m2,yil`
   - Varsa mahalle GeoJSON çıktısına otomatik olarak `rayic_tl_m2` alanı olarak eklenir ve Demografi sekmesinde Kent95'in *Yaş ve Rayiç Bedel* eşleştirmesini etkinleştirir.
2. **`ek_donatilar.geojson`** (veya `ek_donatilar.csv` — `ad,kategori,alt_tur,sahiplik,lat,lon`)
   - Örneğin özel kreşler (`0-5 yaş`), gündüz bakımevleri, yaşlı yaşam merkezleri veya belediye sosyal tesisleri eklendiğinde ilgili donatı katmanına ve canlı yürüme ağına otomatik dahil edilir.
3. **`belediye_yardimlar.csv`**
   - Sütunlar: `mahalle_adi,yardim_turu,hane_sayisi,yil`
   - Varsa mahalle karnesinde sosyal destek göstergesi olarak görünür.
