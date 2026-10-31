# Devam notu (oturum devri)

Bu dosya, aracın ilk sürümünü yazan oturumdan sunucudaki yeni Claude Code oturumuna devir içindir.
Bir adımı tamamladığında bu dosyayı güncelle.

## Hedef

Kendi haber sitelerimiz (ASP.NET Core, özel CMS, WordPress yok) için crawl + Google Search Console verisini
birleştirip sorunları **kanıtla ve trafik etkisiyle** çıkaran, Claude Code içinden yorumlanan bir SEO denetim aracı.
Kurulum yeri: Windows sunucu, `C:\Projects\seotools`, Claude Code bu klasörde çalışır.

## Kararlar

| Konu | Karar | Neden |
|---|---|---|
| Crawler | FreeCrawl SEO Tool CLI (MIT), sabit commit `87f591c3` | 200+ kontrol, SQLite çıktı, MCP sunucusu, Windows desteği |
| crawl4ai | Kullanılmıyor | SEO kontrolü yok; siteler sunucu tarafında render ediliyor, JS render gerekmiyor |
| SEO Machine | Kullanılmıyor | İçerik üretim aracı; sadece "CLAUDE.md + slash komut" yapısı örnek alındı |
| GSC kimlik doğrulama | OAuth "Desktop app" + PKCE, `webmasters.readonly` | Kullanıcı kendi Google hesabıyla giriş yapmak istedi (service account değil) |
| Dil | Kod tanımlayıcıları İngilizce/Türkçe karışık, kullanıcıya dönük metinler Türkçe | Ekip Türkçe çalışıyor |

## Durum

**Tamam ve test edildi (Linux'ta):**
- FreeCrawl CLI ile crawl → `crawl.seoproject`; `tools/freecrawl_export.mjs` ile kontrol kataloğu (Türkçe etiketli) ve meta/JSON-LD
- Kurallar: crawl × GSC, URL Inspection, haber (NewsArticle/Discover), Google News sitemap, FreeCrawl kontrolleri
- Raporlar: `ozet.md`, `sorunlar.json`, `detay/*.md`, önceki çalıştırmaya göre değişim
- FreeCrawl MCP sunucusu (`.mcp.json`) stdio üzerinden yanıt veriyor
- 9 birim testi (`python -m unittest discover -s tests -t .`)
- GSC kuralları sentetik GSC verisiyle uçtan uca denendi

**Henüz denenmedi:**
1. **Windows'ta hiçbir şey çalıştırılmadı.** `scripts/kurulum.ps1` sözdizimi bile çalıştırılarak doğrulanmadı
   (PowerShell ortamda yoktu). Bağımsız bir Windows uyumluluk incelemesi yapıldı ve bulguları uygulandı: 5.1'de native
   stderr'in betiği durdurması, `npm ci`, PATH yenileme, Node 22.19 alt sınırı, sqlite URI/UNC, UTF-8 konsol,
   OAuth port hatası, Git Bash için düz eğik çizgi. Yine de sahada test edilmeli.
2. **Gerçek GSC API çağrıları** (kimlik bilgisi yoktu): `searchAnalytics.query` (`type`: web/discover/googleNews/news),
   `sitemaps.list`, `urlInspection.index.inspect`.
3. **Gerçek bir haber sitesi**: NewsArticle ayrıştırma ve haber sitemap kuralları yalnızca örnek veriyle test edildi.
4. **Süre/ölçek**: Test sitesinde 60 URL'lik crawl 19 sn, FreeCrawl'ın crawl sonrası adımları ~2,5 dk sürdü.
   20k+ URL'de süre ve bellek ölçülmeli.

## Sıradaki adımlar

(Claude Code'un Bash aracı Git Bash'tir; aşağıdaki komutlar düz eğik çizgiyle yazıldı.)

1. Kurulum: `powershell -ExecutionPolicy Bypass -File scripts/kurulum.ps1` → `.venv/Scripts/python.exe -m seotools durum`.
   Hata olursa düzelt, bu dosyaya not et. Node/Python/Git kurulumdan sonra görünmüyorsa kullanıcıdan Claude Code'u
   yeniden başlatmasını iste (PATH).
2. Testler: `.venv/Scripts/python.exe -m unittest discover -s tests -t .` (Windows'ta da geçmeli).
3. `config/siteler.yaml`: kullanıcıdan her site için ana URL, GSC mülk adı ve URL kalıplarını al
   (haber detay, kategori, etiket, yazar, galeri, video). `sayfa_turleri` regex'lerini gerçek URL örnekleriyle doğrula.
4. İlk crawl, GSC'siz ve küçük: `crawl.max_url: 2000` ile `denetim <site> --gsc-yok`. `ozet.md`'deki
   "Sayfa türleri" dağılımına bak; "diger" çok yüksekse regex'leri düzelt. Haber sayfalarında NewsArticle
   doğru okunuyor mu `export/heads.jsonl` üzerinden kontrol et.
5. GSC: README → "GSC bağlantısı" ve `/gsc-baglan`. `gsc-giris` uzun süre bekler; kullanıcı kendi PowerShell
   penceresinde çalıştırmalı. Varsayılan tarayıcı Edge/Chrome olmalı (IE11 Google girişini engeller).
   Ardından `gsc-mulkler` ile mülk adlarını `siteler.yaml` ile eşleştir.
6. Tam denetim ve sonuçların kullanıcıyla birlikte değerlendirilmesi. Gereksiz gürültü üreten kuralların eşiklerini
   (`esikler`) ayarla. Kural yanlış pozitif veriyorsa testle birlikte düzelt.
7. Haftalık zamanlanmış denetim (README → Görev Zamanlayıcı).

## Bilinen riskler / dikkat

- Node alt sınırı 22.19: FreeCrawl'ın kilitli undici 8 sürümü bunu istiyor; TR etiketleri için de 22.18+ gerekiyor.
- `kurulum.ps1` tüm native komutları `Native` yardımcısıyla çalıştırır (Windows PowerShell 5.1'de yönlendirilmiş
  stderr satırları 'Stop' altında betiği sonlandırmasın diye). Yeni native komut eklerken bunu kullan.
- FreeCrawl CLI, `--json` modunda 4xx/5xx bulunca sıfır olmayan çıkış kodu verir; `freecrawl.py` bunu hata saymaz, JSON'a bakar.
- FreeCrawl gövdeleri zstd + sözlükle sıkıştırır; HTML'e Python'dan değil `freecrawl_export.mjs` / MCP `get_url_source` ile erişilir.
- `indexability` değerleri: `indexable` veya `non-indexable:<neden>` (noindex, canonical, redirect, client-error, server-error, robots-blocked, no-response).
- URL Inspection kotası mülk başına günlük 2000; varsayılan çalıştırma başına 300 + 7 gün önbellek.
- OAuth onay ekranı "Testing" durumundaysa refresh token 7 günde geçersiz olur.
- Kendi sunucularımızı tarıyoruz: `rps`/`eszamanli` değerlerini artırmadan önce kullanıcıya sor; WAF/CDN bot koruması
  crawl'ı engelliyorsa `crawl.basliklar` ile whitelist başlığı eklenebilir.
