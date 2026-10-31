---
description: Bir site için tam SEO denetimi (crawl + GSC + haber kuralları) çalıştırır ve sonuçları yorumlar
argument-hint: <site-adi> [--gsc-yok | --inceleme-yok | --crawl-yok --calisma <ad>]
---
`$ARGUMENTS` için SEO denetimi yap.

1. `python -m seotools durum` ile kurulumu kontrol et (Windows/Git Bash: `.venv/Scripts/python.exe`). FreeCrawl yoksa
   `powershell -ExecutionPolicy Bypass -File scripts/kurulum.ps1` öner (Linux/macOS: `bash scripts/kurulum.sh`). GSC bağlı değilse kullanıcıya söyle, `--gsc-yok` ile devam etmeyi teklif et.
2. `python -m seotools denetim $ARGUMENTS` komutunu **arka planda** çalıştır (büyük sitelerde uzun sürer), logu izle.
3. Bitince `raporlar/<site>/SON.md` üzerinden `ozet.md`'yi oku.
4. Kullanıcıya Türkçe bir yönetici özeti ver:
   - Crawl ve GSC'den 3-4 temel rakam (dönemi belirt) ve önceki rapora göre değişim
   - **Öncelikli ilk 5-7 bulgu**: her biri için ne olduğu, etkilenen trafik, en çarpıcı 1-2 örnek URL
     (`detay/<kural>.md` dosyasından), olası kök neden ve ASP.NET Core tarafında nereye bakılacağı
   - FreeCrawl teknik kontrollerinden yalnızca trafik alan sayfaları etkileyen önemli olanlar
5. Sonunda hangi bulguyu `/sorun <kural>` ile derinlemesine incelemek istediğini sor.
