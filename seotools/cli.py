"""Komut satırı: python -m seotools <komut> ...

Komutlar
  denetim <site>            Tam denetim: crawl → GSC → liste crawl → inceleme → haber sitemap → analiz → rapor
  analiz <site> [--calisma] Mevcut bir çalıştırma dizininde sadece analiz + raporu yeniden üretir
  gsc-giris                 Search Console OAuth girişi (bkz. --baslat / --bitir / --istemci)
  gsc-mulkler               Hesabın erişebildiği GSC mülklerini listeler
  durum                     Kurulum ve kimlik bilgisi durumunu gösterir
  arayuz [--port]           Site yapılandırma arayüzü (http://127.0.0.1:8710/)
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

from . import analyze, arayuz, freecrawl, gsc, gsc_auth, report, sitemaps
from .config import DATA_DIR, FREECRAWL_DIR, Site, get_site, load_sites
from .util import norm_url, write_json


def log(msg: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def _latest_run(site: Site) -> str:
    d = DATA_DIR / site.key
    runs = sorted(p.name for p in d.iterdir() if p.is_dir()) if d.exists() else []
    if not runs:
        raise SystemExit(f"{site.key} için çalıştırma yok; önce `denetim` çalıştırın.")
    return runs[-1]


def cmd_denetim(a) -> None:
    site = get_site(a.site)
    run_id = a.calisma or datetime.now().strftime("%Y-%m-%d_%H%M")
    run_dir = DATA_DIR / site.key / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    info: dict = {"adimlar": []}
    use_gsc = not a.gsc_yok and site.gsc_property and gsc_auth.is_configured()
    if not a.gsc_yok and not use_gsc:
        log("⚠️ GSC bağlantısı/mülkü yok; GSC adımları atlanacak (`durum` komutuna bakın).")

    if not a.crawl_yok:
        log(f"Crawl başlıyor: {site.url} (max {site.crawl.get('max_url', 20000)} URL)")
        summary = freecrawl.crawl_site(site, run_dir)
        write_json(run_dir / "crawl_ozet.json", summary)
        log(f"Crawl bitti: {summary['summary']['total']} URL")
        info["adimlar"].append("crawl")
    log("FreeCrawl verisi dışa aktarılıyor")
    info["export"] = freecrawl.export(run_dir / "crawl.seoproject", run_dir / "export")

    ctx = analyze.load_context(site, run_dir)
    if use_gsc and not a.gsc_atla:
        log("GSC verisi çekiliyor")
        meta = gsc.fetch_all(site, run_dir)
        info["adimlar"].append("gsc")
        for w in meta.get("uyarilar", []):
            log(f"⚠️ {w}")
        ctx = analyze.load_context(site, run_dir)

    if not a.sitemap_yok:
        log("Haber sitemap'i kontrol ediliyor")
        sm = sitemaps.check(site)
        write_json(run_dir / "haber_sitemap.json", sm)
        info["adimlar"].append("haber_sitemap")
        ctx = analyze.load_context(site, run_dir)

    # Crawl'ın bulamadığı ama GSC/haber sitemap'te olan URL'leri liste modunda çek
    if not a.crawl_yok:
        host = (site.url.split("/")[2]).lower()
        gsc_only = sorted((u for u in ctx.gsc_cur if u not in ctx.pages and u.split("/")[2].lower() == host),
                          key=lambda u: -ctx.gsc_cur[u].get("impressions", 0))[: int(site.t("gsc_liste_crawl_limit"))]
        news_only = []
        for v in (ctx.news_sm or {}).get("dogrulama", []):
            news_only += [u for u in v.get("urls", []) if norm_url(u) not in ctx.pages]
        for name, urls in (("gsc_liste", gsc_only), ("haber_liste", news_only[:1000])):
            if urls:
                log(f"Liste crawl ({name}): {len(urls)} URL")
                freecrawl.crawl_list(site, urls, run_dir, name)
        ctx = analyze.load_context(site, run_dir)

    if use_gsc and not a.inceleme_yok:
        urls = analyze.pick_inspection_urls(ctx, int(site.t("inceleme_limit")) * 2)
        log(f"URL Inspection: {len(urls)} aday (çalıştırma limiti {site.t('inceleme_limit')}, önbellek {site.t('inceleme_onbellek_gun')} gün)")
        info["inceleme"] = gsc.inspect_urls(site, urls, run_dir)
        ctx = analyze.load_context(site, run_dir)

    _analyze_and_report(ctx, info)


def _analyze_and_report(ctx, info: dict) -> None:
    log("Kurallar çalışıyor")
    groups = analyze.run(ctx)
    out = report.write(ctx, groups, info)
    own = [g for g in groups if g.get("kaynak") != "freecrawl"]
    log(f"Rapor hazır: {out / 'ozet.md'}")
    print(f"\nÖzet: {len(own)} bulgu grubu (crawl×GSC×haber), {len(groups) - len(own)} FreeCrawl kontrolü.")
    for g in own[:10]:
        print(f"  - [{g['onem']}] {g['baslik']} — {g['etki']['adet']} kayıt, {g['etki']['tiklama']} tıklama")


def cmd_analiz(a) -> None:
    site = get_site(a.site)
    run_dir = DATA_DIR / site.key / (a.calisma or _latest_run(site))
    _analyze_and_report(analyze.load_context(site, run_dir), {"adimlar": ["analiz"]})


def cmd_gsc_giris(a) -> None:
    if a.baslat:
        url = gsc_auth.start_login(a.istemci)
        print("1) Bu adresi kendi tarayıcınızda açın ve GSC mülklerine erişimi olan hesapla onaylayın:\n")
        print(url)
        print("\n2) Onaydan sonra tarayıcı açılmayan bir http://127.0.0.1:8765/?state=...&code=... adresine gidecek.")
        print("   Adres çubuğundaki o adresin tamamını kopyalayıp şunu çalıştırın:")
        exe = Path(sys.executable).as_posix()
        print(f'   {exe} -m seotools gsc-giris --bitir "<adres>"')
        return
    if a.bitir:
        path = gsc_auth.finish_login(a.bitir)
    else:
        path = gsc_auth.interactive_login(a.istemci)
    korunma = "izin 600" if os.name != "nt" else "kullanıcı profilinin ACL'si ile korunur"
    print(f"✓ Giriş tamam. Refresh token kaydedildi: {path} ({korunma})")
    print("  Geçici bir ortamdaysanız token'ı ortam değişkeni olarak saklayın: README → 'Kalıcı kimlik bilgisi'.")


def cmd_gsc_mulkler(a) -> None:
    for s in gsc.list_sites():
        print(f"{s['permissionLevel']:<22} {s['siteUrl']}")


def cmd_durum(a) -> None:
    ok = lambda b: "✓" if b else "✗"
    print(f"{ok(shutil.which('node'))} Node.js: {shutil.which('node') or 'yok'}")
    print(f"{ok(freecrawl.CLI.exists())} FreeCrawl CLI: {freecrawl.CLI}")
    try:
        gsc_auth.load_client()
        print("✓ OAuth istemcisi tanımlı")
    except gsc_auth.AuthMissing as e:
        print(f"✗ {e}")
    try:
        gsc_auth.load_refresh_token()
        print("✓ GSC refresh token mevcut")
    except gsc_auth.AuthMissing as e:
        print(f"✗ {e}")
    try:
        for k, s in load_sites().items():
            print(f"  site {k}: {s.url}  gsc={s.gsc_property or '-'}")
    except SystemExit as e:
        print(f"✗ {e}")
    print(f"  FreeCrawl dizini: {FREECRAWL_DIR}\n  Veri dizini: {DATA_DIR}")


def cmd_arayuz(a) -> None:
    arayuz.serve(a.port, open_browser=not a.tarayici_yok)


def main(argv: list[str] | None = None) -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    p = argparse.ArgumentParser(prog="seotools", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("denetim", help="tam denetim")
    d.add_argument("site")
    d.add_argument("--calisma", help="çalıştırma dizini adı (varsayılan: tarih_saat)")
    d.add_argument("--crawl-yok", action="store_true", help="crawl yapma, mevcut çalıştırmadaki crawl'ı kullan")
    d.add_argument("--gsc-yok", action="store_true", help="GSC'yi tamamen atla")
    d.add_argument("--gsc-atla", action="store_true", help="GSC verisini yeniden çekme (mevcut dosyaları kullan)")
    d.add_argument("--inceleme-yok", action="store_true", help="URL Inspection sorgulama")
    d.add_argument("--sitemap-yok", action="store_true", help="haber sitemap kontrolünü atla")
    d.set_defaults(fn=cmd_denetim)

    an = sub.add_parser("analiz", help="mevcut veriyle analiz + rapor")
    an.add_argument("site")
    an.add_argument("--calisma")
    an.set_defaults(fn=cmd_analiz)

    g = sub.add_parser("gsc-giris", help="Search Console girişi")
    g.add_argument("--istemci", help="Google Cloud'dan indirilen OAuth client_secret JSON dosyası")
    g.add_argument("--baslat", action="store_true", help="uzak sunucu: giriş adresini üret")
    g.add_argument("--bitir", metavar="ADRES", help="uzak sunucu: onay sonrası dönülen adresi ver")
    g.set_defaults(fn=cmd_gsc_giris)

    sub.add_parser("gsc-mulkler", help="GSC mülklerini listele").set_defaults(fn=cmd_gsc_mulkler)
    sub.add_parser("durum", help="kurulum durumu").set_defaults(fn=cmd_durum)
    ar = sub.add_parser("arayuz", help="site yapılandırma arayüzü")
    ar.add_argument("--port", type=int, default=8710)
    ar.add_argument("--tarayici-yok", action="store_true", help="tarayıcıyı otomatik açma")
    ar.set_defaults(fn=cmd_arayuz)

    a = p.parse_args(argv)
    try:
        a.fn(a)
    except (gsc_auth.AuthMissing, gsc.GscError) as e:
        sys.exit(f"Hata: {e}")


if __name__ == "__main__":
    main()
