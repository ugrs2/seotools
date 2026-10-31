---
description: Bir sitenin son iki denetimini karşılaştırır (yeni / çözülen sorunlar, trafik değişimi)
argument-hint: <site-adi> [eski-calisma] [yeni-calisma]
---
`$ARGUMENTS` için iki raporu karşılaştır (varsayılan: `raporlar/<site>/` altındaki son iki çalıştırma).

1. Her iki `sorunlar.json`'u oku; `degisim` alanı yeni raporda hazır gelir, yoksa kural bazında örnek URL'leri karşılaştır.
2. Çözülen sorunları (düzeltme işe yaramış), yeni çıkanları (regresyon) ve büyüyenleri ayrı listele.
3. Yeni çıkan kritik/yüksek sorunlar için olası tetikleyiciyi tahmin et (deploy, şablon değişikliği) ve örnek URL ver.
4. GSC toplamlarındaki değişimi (`ozet.md`) sorunlarla ilişkilendir; ilişki kanıtlanmıyorsa bunu belirt.
