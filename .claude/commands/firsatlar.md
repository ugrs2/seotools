---
description: Düşük CTR ve 8-20. sıra sorgulardan başlık/açıklama yeniden yazım önerileri çıkarır
argument-hint: <site-adi> [adet]
---
`$ARGUMENTS` için en son rapordaki `dusuk_ctr` ve `yakin_firsat` bulgularını kullan.

1. `sorunlar.json`'dan bu iki kuralın örneklerini trafik potansiyeline göre sırala (gösterim × beklenen CTR farkı).
2. İlk N sayfa için (varsayılan 15): mevcut title + meta description, en çok gösterim alan sorgular, pozisyon, CTR.
3. Her sayfa için **2 alternatif title** (≤60 karakter, ana sorgu başa yakın, haber dili, clickbait yok) ve
   **1 meta description** (140-155 karakter) öner. Neden bu sorguyu hedeflediğini tek cümleyle açıkla.
4. Kalıcı sayfalar (kategori, etiket, anasayfa) için ayrıca içerik/iç link önerisi ver.
5. Sonucu tablo olarak ver; kullanıcı isterse `raporlar/<site>/<çalıştırma>/firsatlar.md` dosyasına yaz.
