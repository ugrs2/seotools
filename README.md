# seotools

Kendi haber sitelerimiz (ASP.NET Core, özel CMS) için **crawl × Google Search Console** SEO denetim aracı.
Claude Code ile birlikte kullanılmak üzere tasarlandı: araç veriyi toplar ve kuralları çalıştırır, Claude da
raporu okuyup sorunları kanıtla açıklar ve .NET tarafında düzeltme önerir.

- **Crawl:** [FreeCrawl SEO Tool](https://github.com/kemalai/FreeCrawl-SEO-Tool) (MIT) CLI'ı, 200+ teknik kontrol
- **GSC:** Search Analytics (web, Discover, Google News), Sitemaps API, URL Inspection API (OAuth, salt okunur)
- **Haber kuralları:** NewsArticle şeması, tarih tutarlılığı, `max-image-preview:large`, ≥1200px görsel,
  Google News sitemap (48 saat, ≤1000 URL, zorunlu alanlar)
- **Çapraz kurallar:** trafik alan 404'ler, noindex'li ama gösterim alan sayfalar, Google'ın seçtiği canonical
  farkı, yetim sayfalar, düşük CTR, 8-20. sıra fırsatları, yamyamlık, trafik düşüşü...

## Kurulum

Gereksinimler: Node.js 22.15+, Python 3.11+, git.

```bash
git clone https://github.com/ugrs2/seotools && cd seotools
bash scripts/kurulum.sh
```

Betik FreeCrawl'ı test edilmiş sürümde `vendor/` altına indirir, CLI ve MCP sunucusunu derler (Electron
indirilmez), `.venv` oluşturur ve `config/siteler.yaml` dosyasını örnekten kopyalar.

`config/siteler.yaml` içine sitelerinizi ekleyin; özellikle `sayfa_turleri` regex'leri haber/kategori/etiket
sayfalarını doğru ayırmak için önemli (bkz. `config/siteler.example.yaml`).

```bash
.venv/bin/python -m seotools durum
```

## GSC bağlantısı

Bir kez yapılır.

1. [Google Cloud Console](https://console.cloud.google.com/)'da bir proje açın.
2. **APIs & Services → Library → Google Search Console API → Enable**.
3. **Google Auth Platform → Audience (OAuth onay ekranı)**:
   - GSC mülkleri şirketin Google Workspace hesabındaysa **Internal** seçin (en sorunsuzu).
   - Değilse **External** seçip uygulamayı **In production** durumuna alın. "Testing" durumunda kalırsa refresh
     token **7 günde** geçersiz olur. Doğrulanmamış uygulama uyarısı çıkar, kendi hesabınız için "Devam" diyebilirsiniz.
4. **Clients → Create client → Desktop app** → JSON dosyasını indirin.
5. Girişi yapın:
   - **Tarayıcısı olan makinede:**
     ```bash
     .venv/bin/python -m seotools gsc-giris --istemci ~/Downloads/client_secret_XXXX.json
     ```
     Tarayıcı açılır, onaylarsınız, token `~/.config/seotools/gsc_token.json` dosyasına (izin 600) kaydedilir.
   - **Uzak sunucuda (tarayıcı yok):**
     ```bash
     .venv/bin/python -m seotools gsc-giris --istemci client_secret.json --baslat
     ```
     Verilen adresi kendi tarayıcınızda açıp onaylayın. Tarayıcı açılmayan bir `http://127.0.0.1:8765/?...code=...`
     adresine gider; o adresi kopyalayıp şunu çalıştırın:
     ```bash
     .venv/bin/python -m seotools gsc-giris --bitir '<adres>'
     ```
6. Kontrol:
   ```bash
   .venv/bin/python -m seotools gsc-mulkler
   ```

### Kalıcı kimlik bilgisi (geçici ortamlar için)

Claude Code'un bulut oturumları gibi her seferinde sıfırdan başlayan ortamlarda dosyadaki token kaybolur.
Bu durumda değerleri ortamın ayarlarına **ortam değişkeni** olarak ekleyin (kod veya sohbete yazmayın):

| Değişken | Kaynak |
|---|---|
| `GSC_CLIENT_ID` | client_secret JSON → `installed.client_id` |
| `GSC_CLIENT_SECRET` | client_secret JSON → `installed.client_secret` |
| `GSC_REFRESH_TOKEN` | `~/.config/seotools/gsc_token.json` → `refresh_token` |

Ortam değişkenleri tanımlıysa dosyalara bakılmaz.

## Kullanım

Claude Code içinde:

| Komut | Ne yapar |
|---|---|
| `/denetim <site>` | Tam denetimi çalıştırır, yönetici özeti ve öncelikli bulguları çıkarır |
| `/sorun <kural veya url>` | Bir bulguyu derinlemesine inceler: ortak örüntü, kök neden, .NET düzeltmesi, doğrulama |
| `/firsatlar <site>` | Düşük CTR / 8-20. sıra sayfalar için başlık ve açıklama önerileri |
| `/karsilastir <site>` | Son iki denetimi karşılaştırır (çözülen / yeni sorunlar) |
| `/gsc-baglan` | GSC bağlantısını adım adım kurar |

Komut satırından:

```bash
.venv/bin/python -m seotools denetim ornekhaber              # tam denetim
.venv/bin/python -m seotools denetim ornekhaber --gsc-yok    # sadece crawl + haber kuralları
.venv/bin/python -m seotools analiz ornekhaber               # son veriyle sadece raporu yeniden üret
```

### Çıktılar

```
data/<site>/<tarih_saat>/          # ham veri (git'e girmez)
  crawl.seoproject                 # FreeCrawl SQLite projesi (masaüstü uygulamasıyla da açılabilir)
  gsc_liste.seoproject             # crawl'ın bulamadığı GSC URL'lerinin liste crawl'ı
  export/fc_issues.json, heads.jsonl
  gsc/*.json, haber_sitemap.json
raporlar/<site>/<tarih_saat>/
  ozet.md                          # özet + öncelikli bulgular + önceki rapora göre değişim
  sorunlar.json                    # tüm bulgular (Claude bunu okur)
  detay/<kural>.md                 # her kural için neden/öneri/örnekler
raporlar/<site>/SON.md             # en son rapora bağlantı
```

## Nasıl çalışır

1. **Crawl:** FreeCrawl CLI siteyi spider modunda tarar (robots.txt'ye uyar, `rps`/`eszamanli` ile sınırlı,
   429/503'te yavaşlar). Crawl sonrası kontroller (soft-404 testi, görsel ölçümü vb.) toplam sürenin önemli bir
   kısmını alabilir.
2. **Dışa aktarma:** `tools/freecrawl_export.mjs` FreeCrawl'ın kontrol kataloğunu Türkçe etiketleriyle ve her
   sayfanın meta/JSON-LD verisini çıkarır.
3. **GSC:** Son 28 gün ve önceki 28 gün (3 gün gecikmeli), sayfa+sorgu kırılımı, Discover / Google News /
   Haberler sekmesi, gönderilmiş sitemap'ler.
4. **Liste crawl:** GSC'de gösterim alan ama crawl'da çıkmayan URL'ler ve haber sitemap URL'leri ayrıca çekilir;
   böylece "yetim sayfa" ve "trafik alan 404" tespit edilir.
5. **URL Inspection:** Kota en çok bilgi verecek URL'lere harcanır (en çok tıklananlar, gösterimsiz haberler,
   canonical şüphelileri, yetimler). Sonuçlar 7 gün önbellekte tutulur. Varsayılan çalıştırma başına 300 sorgu
   (Google sınırı mülk başına günlük 2000).
6. **Kurallar ve rapor:** Her bulgu grubu önem, trafik etkisi ve URL sayısına göre puanlanıp sıralanır.

## Geliştirme

```bash
.venv/bin/python -m unittest discover -s tests -t .
```

Yeni kural: `seotools/rules_meta.py` → tanım, `seotools/analyze.py` → kural fonksiyonu, `tests/` → test.
