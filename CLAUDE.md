# seotools — Claude için çalışma talimatı

Bu repo, ekibin kendi **ASP.NET Core ile yazılmış haber sitelerini** denetlemek için kullanılır.
WordPress yok; düzeltme önerileri .NET (Razor view/layout, middleware, controller, sitemap endpoint'leri) üzerinden verilmeli.
Kullanıcıyla **Türkçe** konuş.

## Mimari

```
FreeCrawl CLI (vendor/, Node)  →  data/<site>/<çalıştırma>/crawl.seoproject   (SQLite)
tools/freecrawl_export.mjs     →  export/fc_issues.json, export/heads.jsonl     (FreeCrawl kontrolleri, meta + JSON-LD)
seotools/gsc.py (OAuth)        →  gsc/*.json                                    (Search Analytics, Sitemaps, URL Inspection)
seotools/sitemaps.py           →  haber_sitemap.json                            (Google News sitemap doğrulaması)
seotools/analyze.py            →  kurallar (crawl × GSC × haber)
seotools/report.py             →  raporlar/<site>/<çalıştırma>/ozet.md, sorunlar.json, detay/<kural>.md
```

Kural metinleri (neden önemli / nasıl düzeltilir) `seotools/rules_meta.py` içinde. Yeni kural eklerken
hem `RULES`'a tanım hem `analyze.py`'ye fonksiyon ekle, `tests/test_kurallar.py`'ye test yaz.

## Komutlar

- `python -m seotools durum`: kurulum + kimlik bilgisi kontrolü
- `python -m seotools denetim <site>`: tam denetim. Büyük sitelerde uzun sürer, arka planda çalıştır ve logu izle.
- `python -m seotools analiz <site> [--calisma <ad>]`: veriyi yeniden çekmeden kuralları çalıştırır ve raporu üretir
- `python -m seotools gsc-mulkler`: GSC mülkleri
- `python -m seotools arayuz [--port 8710]`: site yapılandırma arayüzü (`seotools/arayuz.py` + `arayuz.html`).
  Kullanıcı siteleri buradan ekler; uzun süre çalışır, kullanıcının kendi terminalinde başlatılmalı.
- Testler: `python -m unittest discover -s tests -t .`

Ana kurulum **Windows sunucuda** (`C:\Projects\seotools`). Claude Code'un Bash aracı Windows'ta **Git Bash**'tir:
komutlarda düz eğik çizgi kullan (ters eğik çizgiyi bash siler). Python yorumlayıcısı Windows'ta
`.venv/Scripts/python.exe`, Linux/macOS'ta `.venv/bin/python` (aşağıda kısaca `python` yazıldı).
Kurulum: `powershell -ExecutionPolicy Bypass -File scripts/kurulum.ps1` (Linux: `bash scripts/kurulum.sh`).
`gsc-giris` tarayıcı onayını 10 dakikaya kadar bekler; kullanıcıdan kendi PowerShell penceresinde çalıştırmasını iste.
Durum, açık işler ve sıradaki adımlar için `docs/DEVAM.md` dosyasına bak.

## Sorunları detaylandırırken

1. **Önce rapor:** `raporlar/<site>/SON.md` → `ozet.md` → ilgili `detay/<kural>.md`. Tam veri `sorunlar.json` içinde.
   Her bulgu grubunda `kural`, `onem`, `etki` (adet/url/tıklama/gösterim), `neden`, `oneri`, `ornekler[]`
   (url, sayfa_turu, gsc metrikleri, kanit) var.
2. **Kanıtı doğrula.** Sayıları uydurma; GSC rakamlarını rapordaki dönemle birlikte ver (`gsc/meta.json`).
   Doğrulanmış bilgiyle tahmini ayır ("crawl verisine göre…", "olası neden…").
3. **Ham veriye in.** `crawl.seoproject` bir SQLite dosyası:
   - `urls`: status_code, indexability(_reason), title, meta_description, h1, canonical_resolved, meta_robots,
     x_robots_tag, inlinks, depth, word_count, og_image_width, schema_types, redirect_target...
   - `links` (from_url_id → to_url, anchor, link_position), `sitemap_urls`, `headers`
   - Bir URL'ye link veren sayfalar:
     `SELECT u.url, l.anchor, l.link_position FROM links l JOIN urls u ON u.id=l.from_url_id WHERE l.to_url=?`
   - Sayfa HTML'i zstd ile sıkıştırılmış; meta/JSON-LD için `export/heads.jsonl` kullan, tam HTML için
     FreeCrawl MCP `get_url_source` aracını veya canlı sayfayı (`curl -sL`) kullan.
4. **FreeCrawl MCP** (`.mcp.json`, kurulumdan sonra): önce `set_project` ile ilgili `crawl.seoproject` yolunu ver;
   sonra `get_url_detail`, `get_url_inlinks`, `get_url_headers`, `get_url_source`, `query_urls` kullanılabilir.
5. **Canlı kontrol:** Düzeltildi mi sorusu için `curl -sIL <url>` (durum/yönlendirme/X-Robots-Tag) ve
   `curl -sL <url> | grep -iE 'robots|canonical|ld\+json'` yeterli. Crawl tarihi ile bugün arasında değişmiş olabilir.
6. **Çözüm önerisi:** Somut ol: hangi view/layout/middleware, örnek C# kodu, beklenen çıktı HTML'i.
   Önceliği trafik etkisine göre ver (tıklama > gösterim > URL sayısı). Kullanıcı site kodunu paylaşırsa doğrudan patch öner.
7. **Başlık/açıklama önerilerinde** (dusuk_ctr, yakin_firsat): haber dilini koru, title ≤ 60 karakter, ana sorgu başa yakın,
   tıklama tuzağı yok; mevcut başlığı ve en çok gösterim alan sorguları kanıttan al.

## Haber sitesi bağlamı

- Sayfa türleri `config/siteler.yaml` → `sayfa_turleri` regex'leriyle belirlenir; eşleşme yoksa NewsArticle şeması
  veya og:type=article olan sayfa "makale" sayılır. Sınıflandırma yanlışsa önce regex'leri düzelt.
- Haberlerin trafiği doğal olarak birkaç günde düşer; `trafik_dususu` kuralı bu yüzden haberleri yalnızca teknik sorun
  varsa raporlar. Kalıcı sayfalara (anasayfa, kategori, etiket, yazar) odaklan.
- Aynı konuda birden çok haberin aynı sorguda görünmesi normaldir; yamyamlık asıl olarak etiket/kategori sayfası ile
  haberler arasında sorundur.
- Discover için: `max-image-preview:large`, ≥1200px görsel, doğru tarih. Top Stories için: NewsArticle, tarih tutarlılığı,
  haber sitemap'i (son 48 saat, ≤1000 URL).

## Güvenlik ve nezaket

- `data/`, `vendor/`, token dosyaları repoya girmez (`.gitignore`). Token/secret değerlerini sohbete veya koda yazma.
- GSC erişimi salt okunurdur (`webmasters.readonly`).
- Crawl kendi sunucularımıza yük bindirir: `rps`/`eszamanli` değerlerini kullanıcı onayı olmadan artırma.
- URL Inspection kotası mülk başına günlük 2000; `inceleme_limit` ve önbellek bunu korur.
