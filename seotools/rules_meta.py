"""Kural tanımları: başlık, kategori, önem, neden önemli, nasıl düzeltilir.

Metinler Claude'un ve ekibin raporu okurken bağlamı anlaması için yazıldı.
Düzeltme önerileri ASP.NET Core ile yazılmış özel haber sitelerine göre verilmiştir.
"""

SEVERITY_ORDER = {"kritik": 4, "yuksek": 3, "orta": 2, "dusuk": 1}

RULES: dict[str, dict[str, str]] = {
    # --- Crawl × GSC ---------------------------------------------------------
    "hata_veren_trafikli_sayfa": {
        "baslik": "Hata veren (4xx/5xx) ama Google'da trafik alan sayfalar",
        "kategori": "indeksleme", "onem": "kritik",
        "neden": "Google bu URL'leri hâlâ gösteriyor ve tıklama geliyor, ancak sayfa hata dönüyor. "
                 "Kullanıcı kaybı anında yaşanır, bir süre sonra URL dizinden düşer ve sıralama kaybolur.",
        "oneri": "Sayfa taşındıysa 301 ile en yakın güncel içeriğe yönlendirin (ASP.NET Core'da "
                 "`app.UseRewriter(new RewriteOptions().AddRedirect(...))` veya eski slug → yeni ID eşlemesi yapan bir "
                 "middleware). Silinen haber gerçekten kalktıysa 410 dönün. 5xx ise uygulama loglarını kontrol edin.",
    },
    "yonlenen_trafikli_sayfa": {
        "baslik": "Yönlendirilen ama Google'da hâlâ gösterilen URL'ler",
        "kategori": "indeksleme", "onem": "orta",
        "neden": "Google eski URL'yi göstermeye devam ediyor; yönlendirme yeni olabilir ya da hedef sayfa "
                 "canonical/iç link sinyalleriyle desteklenmiyor olabilir.",
        "oneri": "Yönlendirmenin 301 (kalıcı) olduğunu, zincir olmadığını ve iç linklerin doğrudan yeni URL'yi "
                 "gösterdiğini doğrulayın. Sitemap'te eski URL kalmamalı.",
    },
    "noindex_gosterim_alan": {
        "baslik": "noindex olduğu halde gösterim alan sayfalar",
        "kategori": "indeksleme", "onem": "yuksek",
        "neden": "Sayfa yakın zamanda noindex yapılmış ya da yanlışlıkla noindex basılıyor. Trafik alan bir "
                 "sayfanın noindex olması genelde istenmeyen bir durumdur.",
        "oneri": "Layout/partial'da `<meta name=\"robots\">` değerini hangi koşulda `noindex` yaptığınızı kontrol edin "
                 "(ör. ViewData[\"Robots\"], sayfalama, önizleme modu). X-Robots-Tag başlığını ekleyen middleware "
                 "var mı bakın.",
    },
    "canonical_disari_gosterim": {
        "baslik": "Canonical'ı başka URL'yi gösterdiği halde gösterim alan sayfalar",
        "kategori": "indeksleme", "onem": "orta",
        "neden": "Google, belirttiğiniz canonical yerine bu URL'yi gösteriyor; yani canonical sinyalinizi "
                 "görmezden geliyor. Tipik nedenler: iç linklerin canonical olmayan sürümü göstermesi, içerik farkı, "
                 "sitemap'te yanlış URL.",
        "oneri": "İç linkleri, sitemap'i ve hreflang/AMP bağlantılarını canonical URL ile hizalayın. Query string "
                 "varyantları (utm, page, sort) için canonical'ın tutarlı üretildiğini kontrol edin.",
    },
    "gsc_sayfasi_crawlda_yok": {
        "baslik": "GSC'de gösterim alan ama site içi linklerle ulaşılamayan sayfalar (yetim)",
        "kategori": "indeksleme", "onem": "orta",
        "neden": "Google bu URL'leri biliyor ve gösteriyor, ancak crawl site içi linklerle bu sayfalara "
                 "ulaşamadı. Yetim sayfalar zamanla taranma sıklığı ve sıralama kaybeder.",
        "oneri": "Sayfa hâlâ değerliyse kategori/etiket/ilgili haber modüllerinden link verin. Değersizse 301 veya "
                 "410 ile kapatın. Not: crawl max URL sınırına takıldıysa bu liste eksik/yanıltıcı olabilir.",
    },
    "farkli_host_gosterim": {
        "baslik": "Ana host dışındaki varyantlar (http, www/non-www, m., amp.) gösterim alıyor",
        "kategori": "indeksleme", "onem": "orta",
        "neden": "Aynı içeriğin farklı host varyantları dizinde; sinyaller bölünür ve yanlış sürüm gösterilebilir.",
        "oneri": "Tüm varyantları tek host'a 301 ile yönlendirin (`UseHttpsRedirection` + host yönlendirme "
                 "middleware'i), canonical'ları mutlak ve doğru host ile üretin.",
    },
    "dusuk_ctr": {
        "baslik": "İlk 10'da ama tıklama oranı beklenenin çok altında",
        "kategori": "performans", "onem": "orta",
        "neden": "Sayfa iyi sıralanıyor ama arama sonucunda tıklanmıyor. Genellikle başlık/açıklama sorgu niyetiyle "
                 "örtüşmüyor, kırpılıyor ya da zengin sonuç kaybı var.",
        "oneri": "Kanıttaki en çok gösterim alan sorgulara göre <title> ve meta description'ı yeniden yazın. "
                 "Haber başlığı (H1) ile SEO başlığını ayrı alanlar olarak CMS'te yönetmeyi düşünün.",
    },
    "yakin_firsat": {
        "baslik": "8-20. sıradaki yüksek gösterimli sorgular (yakın fırsatlar)",
        "kategori": "performans", "onem": "dusuk",
        "neden": "Bu sorgularda sayfa ikinci sayfanın başında; küçük iyileştirmelerle ilk sayfaya çıkabilir.",
        "oneri": "Sorguyu başlıkta/ara başlıkta ele alın, içeriği güncelleyin, ilgili haberlerden bu sayfaya "
                 "sorguyla uyumlu anchor text ile iç link verin.",
    },
    "yamyamlik": {
        "baslik": "Aynı sorguda birden fazla URL yarışıyor (cannibalization)",
        "kategori": "performans", "onem": "orta",
        "neden": "Google aynı sorgu için sayfalarınız arasında karar veremiyor; sıralama dalgalanır ve CTR bölünür. "
                 "Haber sitelerinde aynı konuda birden çok haber normaldir; asıl sorun etiket/kategori/konu "
                 "sayfalarının haberlerle yarışmasıdır.",
        "oneri": "Kalıcı (evergreen) sorgular için tek bir hedef sayfa belirleyin (konu/etiket sayfası), diğer "
                 "haberlerden oraya link verin. Gerekirse eski/zayıf sürümü birleştirip 301 yapın.",
    },
    "trafik_dususu": {
        "baslik": "Önceki döneme göre tıklaması sert düşen sayfalar",
        "kategori": "performans", "onem": "yuksek",
        "neden": "Kategori, anasayfa, etiket gibi kalıcı sayfalarda ya da teknik sorunu olan haberlerde ani düşüş "
                 "bir hata, algoritma etkisi veya rakip baskısına işaret eder. (Haberlerin doğal yaşlanması hariç tutulur.)",
        "oneri": "Kanıttaki teknik alanlara (durum kodu, indekslenebilirlik, canonical, başlık) bakın; değişiklik "
                 "yoksa sorgu bazında hangi sorguların kaybedildiğini inceleyin.",
    },
    "gosterimsiz_makale": {
        "baslik": "İndekslenebilir ama hiç gösterim almayan haberler",
        "kategori": "indeksleme", "onem": "dusuk",
        "neden": "Yayınlanalı en az 7 gün olmuş, teknik olarak indekslenebilir haberler hiç görünmüyor. Çok "
                 "sayıdaysa indeksleme/kalite sorunu vardır (URL Inspection sonuçlarına bakın).",
        "oneri": "Örneklerden birkaçını URL Inspection ile kontrol edin; 'Taranmış, dizine eklenmemiş' çoksa "
                 "ince/tekrar içerik, ajans haberi kopyaları ve iç link eksikliği incelenmeli.",
    },
    "ince_etiket_sayfasi": {
        "baslik": "İnce içerikli ve gösterim almayan etiket sayfaları",
        "kategori": "icerik", "onem": "dusuk",
        "neden": "Çok az içerikli etiket sayfaları tarama bütçesini harcar ve site kalitesini düşürür.",
        "oneri": "Az haberi olan etiketlerde (ör. <5 haber) `noindex,follow` basın veya etiketleri birleştirin; "
                 "bu sayfaları sitemap'ten çıkarın.",
    },
    # --- URL Inspection --------------------------------------------------------
    "google_canonical_farkli": {
        "baslik": "Google'ın seçtiği canonical sizinkinden farklı",
        "kategori": "indeksleme", "onem": "yuksek",
        "neden": "Google, sayfanız için başka bir URL'yi asıl sürüm seçmiş. Bu sayfa kendi başına sıralanmaz; "
                 "tekrar içerik veya tutarsız sinyal var demektir.",
        "oneri": "Google'ın seçtiği URL ile içeriği karşılaştırın. Ajans haberi/kopya içerikse özgünleştirin; "
                 "URL varyantıysa iç link ve sitemap'i düzeltin.",
    },
    "indekslenmemis_sayfa": {
        "baslik": "Crawl'a göre indekslenebilir ama Google dizininde olmayan sayfalar",
        "kategori": "indeksleme", "onem": "yuksek",
        "neden": "URL Inspection bu sayfaların dizinde olmadığını söylüyor (kapsam durumu kanıtta).",
        "oneri": "'Keşfedildi - şu anda dizine eklenmemiş': tarama bütçesi / iç link eksikliği. "
                 "'Tarandı - şu anda dizine eklenmemiş': kalite/tekrar içerik. Duruma göre önceliklendirin.",
    },
    "robots_engelli_indekslenebilir": {
        "baslik": "Google robots.txt ile engellendiğini söylüyor",
        "kategori": "indeksleme", "onem": "yuksek",
        "neden": "Sayfa indekslenebilir görünse de Googlebot robots.txt nedeniyle tarayamıyor.",
        "oneri": "robots.txt Disallow kurallarını kontrol edin (ör. /*?* gibi geniş kurallar).",
    },
    "zengin_sonuc_hatasi": {
        "baslik": "Zengin sonuç (structured data) hatası olan sayfalar",
        "kategori": "haber", "onem": "orta",
        "neden": "Google yapılandırılmış veride hata buldu; Top Stories/makale zengin sonuçlarından düşebilir.",
        "oneri": "Kanıttaki öğe türü ve hata mesajına göre JSON-LD üretimini düzeltin.",
    },
    # --- Haber (HTML) ---------------------------------------------------------
    "makale_schema_yok": {
        "baslik": "Haber sayfalarında NewsArticle/Article yapılandırılmış verisi yok",
        "kategori": "haber", "onem": "yuksek",
        "neden": "NewsArticle verisi Google'ın başlık, tarih, yazar ve görseli doğru anlamasını sağlar; "
                 "Top Stories ve Discover görünürlüğü için önemlidir.",
        "oneri": "Haber detay view'ında `<script type=\"application/ld+json\">` ile NewsArticle üretin "
                 "(headline, image[1200px+], datePublished, dateModified, author{name,url}, publisher). "
                 "`System.Text.Json` ile model serialize etmek elle string birleştirmekten güvenlidir.",
    },
    "makale_schema_eksik_alan": {
        "baslik": "NewsArticle verisinde önerilen alanlar eksik",
        "kategori": "haber", "onem": "orta",
        "neden": "Eksik alanlar (görsel, tarih, yazar) zengin sonuç uygunluğunu ve E-E-A-T sinyallerini zayıflatır.",
        "oneri": "Kanıttaki eksik alanları JSON-LD modeline ekleyin.",
    },
    "makale_tarih_sorunu": {
        "baslik": "Haber tarihlerinde tutarsızlık",
        "kategori": "haber", "onem": "orta",
        "neden": "Saat dilimi olmayan, gelecekte görünen ya da meta ile JSON-LD arasında farklı tarihler Google'ın "
                 "yayın zamanını yanlış anlamasına ve Top Stories'te tazelik kaybına yol açar.",
        "oneri": "Tarihleri her yerde ISO 8601 + saat dilimi ile basın: `dt.ToString(\"yyyy-MM-ddTHH:mm:sszzz\")` "
                 "(DateTimeOffset kullanın, sunucu saat dilimine güvenmeyin). dateModified ≥ datePublished olmalı.",
    },
    "max_image_preview_yok": {
        "baslik": "Haberlerde `max-image-preview:large` yok",
        "kategori": "haber", "onem": "orta",
        "neden": "Discover'da büyük görsel kartları için Google bu izni ister; yoksa küçük görsel gösterilir ve "
                 "Discover tıklaması ciddi düşer.",
        "oneri": "Layout'taki robots meta etiketine `max-image-preview:large` ekleyin: "
                 "`<meta name=\"robots\" content=\"index, follow, max-image-preview:large\">`.",
    },
    "buyuk_gorsel_yok": {
        "baslik": "Haber görseli 1200px'ten dar veya og:image yok",
        "kategori": "haber", "onem": "orta",
        "neden": "Discover ve Top Stories en az 1200px genişlikte görsel önerir; küçük görsel görünürlüğü düşürür.",
        "oneri": "og:image ve JSON-LD image için en az 1200px genişlikte (tercihen 16:9) sürüm üretin; görsel "
                 "servisinizde bu boyut için ayrı bir preset tanımlayın.",
    },
    "yazar_url_yok": {
        "baslik": "Haber yazarı için profil URL'si yok",
        "kategori": "haber", "onem": "dusuk",
        "neden": "Yazar sayfası ve author.url, Google'ın yazarı tanımlamasına yardım eder (E-E-A-T).",
        "oneri": "Her muhabir için /yazar/{slug} sayfası oluşturup JSON-LD author.url ile bağlayın.",
    },
    # --- Sitemap ---------------------------------------------------------------
    "haber_sitemap_yok": {
        "baslik": "Google News sitemap bulunamadı",
        "kategori": "sitemap", "onem": "yuksek",
        "neden": "Haber sitemap'i yeni haberlerin hızlı keşfi için Google'ın önerdiği yöntemdir.",
        "oneri": "Son 48 saatin haberlerini içeren, news: namespace'li bir sitemap endpoint'i yazın "
                 "(ör. /sitemap-news.xml, 5-10 dk cache) ve robots.txt + GSC'ye ekleyin.",
    },
    "haber_sitemap_erisilemiyor": {
        "baslik": "Haber sitemap'ine erişilemiyor / ayrıştırılamıyor",
        "kategori": "sitemap", "onem": "kritik",
        "neden": "Google haber sitemap'ini okuyamazsa yeni haberlerin keşfi gecikir.",
        "oneri": "HTTP durumunu ve XML geçerliliğini kontrol edin (özel karakter kaçışı, BOM, boş yanıt).",
    },
    "haber_sitemap_eski_icerik": {
        "baslik": "Haber sitemap'inde 48 saatten eski haberler var",
        "kategori": "sitemap", "onem": "orta",
        "neden": "Google News sitemap'i yalnızca son iki günün haberlerini içermelidir.",
        "oneri": "Sitemap sorgusunu `PublishDate >= DateTimeOffset.UtcNow.AddHours(-48)` ile sınırlayın.",
    },
    "haber_sitemap_fazla_url": {
        "baslik": "Haber sitemap'inde 1000'den fazla URL var",
        "kategori": "sitemap", "onem": "yuksek",
        "neden": "Google News sitemap başına en fazla 1000 URL kabul eder.",
        "oneri": "48 saat filtresini uygulayın; gerekirse birden çok news sitemap'e bölüp index ile sunun.",
    },
    "haber_sitemap_alan_eksik": {
        "baslik": "Haber sitemap girdilerinde zorunlu alan eksik / tarih hatalı",
        "kategori": "sitemap", "onem": "orta",
        "neden": "news:publication (name, language), news:title ve news:publication_date zorunludur.",
        "oneri": "Eksik alanları ekleyin; tarihleri saat dilimli ISO 8601 basın.",
    },
    "haber_sitemap_sorunlu_url": {
        "baslik": "Haber sitemap'inde hata veren / noindex / canonical'ı başka yeri gösteren URL'ler",
        "kategori": "sitemap", "onem": "yuksek",
        "neden": "Sitemap'te yalnızca 200 dönen, indekslenebilir ve kendine canonical veren URL'ler olmalı.",
        "oneri": "Sitemap üretimini yayın durumu ve canonical URL ile filtreleyin.",
    },
    "haber_sitemap_eksik_makale": {
        "baslik": "Son 48 saatte yayınlanmış ama haber sitemap'inde olmayan haberler",
        "kategori": "sitemap", "onem": "orta",
        "neden": "Yeni haberlerin sitemap'te olmaması keşfi geciktirir.",
        "oneri": "Sitemap sorgusunun tüm yayın kategorilerini/tiplerini (video, galeri) kapsadığını kontrol edin.",
    },
    "gsc_sitemap_sorunu": {
        "baslik": "Search Console sitemap raporunda hata/uyarı veya güncel olmayan okuma",
        "kategori": "sitemap", "onem": "orta",
        "neden": "Google sitemap'i işlerken hata buldu ya da uzun süredir indirmedi.",
        "oneri": "GSC → Site haritaları ekranında ayrıntılara bakın; kanıttaki sayılarla başlayın.",
    },
    "haber_sitemap_gsc_eklenmemis": {
        "baslik": "Haber sitemap'i Search Console'a gönderilmemiş",
        "kategori": "sitemap", "onem": "orta",
        "neden": "Gönderilmiş sitemap'lerin işlenme durumu ve hataları GSC'de izlenebilir.",
        "oneri": "GSC → Site haritaları → haber sitemap URL'sini ekleyin.",
    },
}

FC_SEVERITY = {"critical": "yuksek", "warning": "orta", "info": "dusuk"}
