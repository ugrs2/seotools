---
description: Google Search Console OAuth bağlantısını kurar ve doğrular
---
Kullanıcıya GSC bağlantısında adım adım yardım et. README'deki "GSC bağlantısı" bölümünü izle.

1. `python -m seotools durum` çalıştır; eksik olanı belirle (OAuth istemcisi mi, refresh token mı).
2. OAuth istemcisi yoksa Google Cloud adımlarını (API'yi etkinleştir, onay ekranı, Desktop app istemcisi) anlat.
   Onay ekranı "Testing" durumunda kalırsa token'ın 7 günde düşeceğini mutlaka söyle.
3. Giriş:
   - Kullanıcı kendi bilgisayarındaysa: `python -m seotools gsc-giris --istemci <client_secret.json>`.
   - Uzak sunucudaysa: `gsc-giris --baslat` çıktısındaki adresi kullanıcı **kendi tarayıcısında** açar; onaydan sonra
     açılmayan `http://127.0.0.1:8765/?...code=...` adresini kopyalar, `gsc-giris --bitir '<adres>'` çalıştırılır.
     Bu adresteki kod tek kullanımlıktır ve birkaç dakikada geçersiz olur.
4. `python -m seotools gsc-mulkler` ile erişilen mülkleri listele, `config/siteler.yaml`'daki `gsc_mulk` değerleriyle eşleştir.
5. Token, client secret gibi değerleri asla sohbete yazdırma. Geçici bir bulut ortamındaysak kalıcılık için
   ortam değişkenlerini (GSC_CLIENT_ID, GSC_CLIENT_SECRET, GSC_REFRESH_TOKEN) ortam ayarlarına kullanıcının
   kendisinin eklemesi gerektiğini söyle.
