---
description: Rapordaki bir bulguyu veya URL'yi derinlemesine inceler, kök nedeni ve düzeltmeyi çıkarır
argument-hint: <kural-adi | url> [site-adi]
---
`$ARGUMENTS` için derin inceleme yap. Site verilmediyse `config/siteler.yaml`'daki tek siteyi veya en son raporu kullan.

1. En son raporda (`raporlar/<site>/SON.md`) ilgili bulguyu bul: kural adıysa `detay/<kural>.md` ve
   `sorunlar.json` içindeki tüm örnekler; URL ise bu URL'nin geçtiği **tüm** bulgular.
2. Örnekler arasında **ortak örüntü** ara: aynı sayfa türü, aynı URL kalıbı, aynı şablon, aynı tarih aralığı.
   Örüntü varsa sorun büyük ihtimalle tek bir view/layout/middleware'dedir; bunu açıkça söyle.
3. En yüksek trafikli 3-5 örnek için ham veriye in (CLAUDE.md → "Ham veriye in"): crawl alanları, inlink'ler,
   GSC sorguları (`gsc/sayfa_sorgu.json`), URL Inspection sonucu (`gsc/inceleme.json`), varsa JSON-LD (`export/heads.jsonl`).
4. Sorunun hâlâ sürüp sürmediğini canlı sayfada `curl` ile doğrula.
5. Çıktı:
   - **Ne oluyor** (kanıtla, rakamla)
   - **Neden** (doğrulanmış / olası ayrımıyla)
   - **Etki** (tıklama/gösterim, etkilenen URL sayısı)
   - **Düzeltme**: somut ASP.NET Core değişikliği (örnek C#/Razor kodu), beklenen HTML çıktısı
   - **Doğrulama**: düzeltmeden sonra nasıl kontrol edilir (curl, GSC URL Inspection, sonraki denetim)
