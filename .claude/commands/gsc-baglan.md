---
description: Google Search Console OAuth bağlantısını kurar ve doğrular
---
Kullanıcıya GSC bağlantısında adım adım yardım et. README'deki "GSC bağlantısı" bölümünü izle.

1. `python -m seotools durum` çalıştır; eksik olanı belirle (OAuth istemcisi mi, refresh token mı).
2. OAuth istemcisi yoksa Google Cloud adımlarını (API'yi etkinleştir, onay ekranı, Desktop app istemcisi) anlat.
   Onay ekranı "Testing" durumunda kalırsa token'ın 7 günde düşeceğini mutlaka söyle.
3. Giriş:
   - Sunucunun kendi tarayıcısı (Edge/Chrome) kullanılabiliyorsa: kullanıcıdan **kendi PowerShell penceresinde**
     `.venv\Scripts\python.exe -m seotools gsc-giris --istemci <client_secret.json>` çalıştırmasını iste. Komut onayı
     10 dakikaya kadar bekler; Bash aracının 2 dakikalık zaman aşımına takılmaması için sen çalıştırma.
     IE11 varsayılan tarayıcıysa veya port hatası alınırsa aşağıdaki akışı kullan.
   - Başka bir bilgisayarın tarayıcısıyla: `python -m seotools gsc-giris --istemci <json> --baslat` çıktısındaki adresi
     kullanıcı kendi tarayıcısında açar; onaydan sonra açılmayan `http://127.0.0.1:8765/?...code=...` adresini kopyalar,
     `python -m seotools gsc-giris --bitir "<adres>"` çalıştırılır (çift tırnak; adreste `&` var).
     Bu adresteki kod tek kullanımlıktır ve birkaç dakikada geçersiz olur.
4. `python -m seotools gsc-mulkler` ile erişilen mülkleri listele, `config/siteler.yaml`'daki `gsc_mulk` değerleriyle eşleştir.
5. Token, client secret gibi değerleri asla sohbete yazdırma. Geçici bir bulut ortamındaysak kalıcılık için
   ortam değişkenlerini (GSC_CLIENT_ID, GSC_CLIENT_SECRET, GSC_REFRESH_TOKEN) ortam ayarlarına kullanıcının
   kendisinin eklemesi gerektiğini söyle.
