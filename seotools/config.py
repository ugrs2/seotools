"""Yapılandırma: config/siteler.yaml ve dizin yolları."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("SEOTOOLS_DATA", ROOT / "data"))
REPORT_DIR = Path(os.environ.get("SEOTOOLS_RAPOR", ROOT / "raporlar"))
FREECRAWL_DIR = Path(os.environ.get("SEOTOOLS_FREECRAWL", ROOT / "vendor" / "FreeCrawl-SEO-Tool"))
CONFIG_FILE = Path(os.environ.get("SEOTOOLS_CONFIG", ROOT / "config" / "siteler.yaml"))
USER_CONFIG_DIR = Path(os.environ.get("SEOTOOLS_HOME", Path.home() / ".config" / "seotools"))

# Kural eşikleri. siteler.yaml içindeki `esikler:` (genel) veya site altındaki
# `esikler:` ile ezilebilir.
DEFAULT_THRESHOLDS: dict[str, Any] = {
    "gsc_gun": 28,                      # karşılaştırma penceresi (gün)
    "gsc_gecikme_gun": 3,               # GSC verisinin gecikmesi; bitiş = bugün - bu
    "min_gosterim_ctr": 500,            # düşük CTR kuralı için min. gösterim
    "ctr_oran_esigi": 0.5,              # beklenen CTR'ın bu oranının altı = düşük
    "yakin_firsat_min_gosterim": 200,   # 8-20. pozisyon sorgular için min. gösterim
    "yamyamlik_min_gosterim": 300,
    "yamyamlik_min_pay": 0.2,           # ikinci URL'nin gösterim payı
    "dusus_min_tiklama": 100,           # trafik düşüşü için önceki dönem min. tıklama
    "dusus_orani": 0.5,                 # %50+ düşüş
    "inceleme_limit": 300,              # çalıştırma başına URL Inspection sorgusu (günlük kota 2000)
    "inceleme_onbellek_gun": 7,         # aynı URL'yi bu kadar gün yeniden inceleme
    "gsc_liste_crawl_limit": 3000,      # crawl'da olmayan GSC URL'lerinden kaç tanesi kontrol edilsin
    "haber_sitemap_max_saat": 48,       # Google News sitemap'te makale yaşı sınırı
    "og_gorsel_min_genislik": 1200,     # Discover için önerilen min. genişlik
    "rapor_ornek_limit": 200,           # detay dosyasında gösterilecek örnek sayısı
}


@dataclass
class Site:
    key: str
    url: str
    gsc_property: str | None = None
    crawl: dict[str, Any] = field(default_factory=dict)
    page_types: dict[str, str] = field(default_factory=dict)
    news_sitemaps: list[str] = field(default_factory=list)
    thresholds: dict[str, Any] = field(default_factory=dict)

    def t(self, name: str) -> Any:
        return self.thresholds.get(name, DEFAULT_THRESHOLDS[name])


def load_sites(path: Path | None = None) -> dict[str, Site]:
    path = path or CONFIG_FILE
    if not path.exists():
        raise SystemExit(
            f"Yapılandırma bulunamadı: {path}\n"
            "config/siteler.example.yaml dosyasını config/siteler.yaml olarak kopyalayıp düzenleyin."
        )
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    global_t = raw.get("esikler") or {}
    sites: dict[str, Site] = {}
    for key, s in (raw.get("siteler") or {}).items():
        news = s.get("haber_sitemap") or []
        if isinstance(news, str):
            news = [news]
        sites[key] = Site(
            key=key,
            url=s["url"],
            gsc_property=s.get("gsc_mulk"),
            crawl=s.get("crawl") or {},
            page_types=s.get("sayfa_turleri") or {},
            news_sitemaps=news,
            thresholds={**global_t, **(s.get("esikler") or {})},
        )
    return sites


def get_site(name: str) -> Site:
    sites = load_sites()
    if name not in sites:
        raise SystemExit(f"'{name}' sitesi siteler.yaml içinde yok. Mevcut: {', '.join(sites) or '-'}")
    return sites[name]
