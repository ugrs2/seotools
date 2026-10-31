"""Crawl + GSC + URL Inspection + haber sitemap verisini birleştirip kural setini çalıştırır."""
from __future__ import annotations

import math
import re
import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .config import Site
from .news import load_heads
from .rules_meta import FC_SEVERITY, RULES, SEVERITY_ORDER
from .util import norm_url, parse_dt, read_json

URL_COLS = [
    "url", "content_kind", "status_code", "indexability", "indexability_reason", "title", "title_length",
    "meta_description", "meta_description_length", "h1", "word_count", "canonical", "canonical_resolved",
    "meta_robots", "x_robots_tag", "depth", "inlinks", "redirect_target", "redirect_final_url", "is_external",
    "og_image", "og_image_width", "schema_types", "response_time_ms", "crawled_at",
]
EXPECTED_CTR = {1: 0.28, 2: 0.15, 3: 0.10, 4: 0.07, 5: 0.05, 6: 0.04, 7: 0.032, 8: 0.026, 9: 0.022, 10: 0.019}
DEFAULT_PAGE_TYPES = [("anasayfa", r"^/$")]


def compile_page_types(page_types: dict[str, str]) -> list[tuple[str, re.Pattern]]:
    return [(k, re.compile(v)) for k, v in page_types.items()] + [(k, re.compile(v)) for k, v in DEFAULT_PAGE_TYPES]


def match_page_type(types: list[tuple[str, re.Pattern]], url: str) -> str | None:
    """URL yolu (+ sorgu) üzerinde ilk eşleşen sayfa türü. Arayüzdeki önizleme de bunu kullanır."""
    p = urlsplit(url)
    path = p.path + (f"?{p.query}" if p.query else "")
    return next((name for name, rx in types if rx.search(path)), None)


# --- Veri yükleme --------------------------------------------------------------

def _ro_connect(db: Path) -> sqlite3.Connection:
    # Path.as_uri() Windows'ta file:///C:/... üretir; düz f"file:{db}" ters eğik çizgilerle bozulur.
    p = db.resolve()
    if p.drive.startswith("\\\\"):  # UNC (\\sunucu\paylasim): SQLite URI'si authority kabul etmez
        con = sqlite3.connect(str(p))
        con.execute("PRAGMA query_only = ON")
        return con
    return sqlite3.connect(f"{p.as_uri()}?mode=ro", uri=True)


def load_crawl_rows(db: Path) -> dict[str, dict]:
    if not db.exists():
        return {}
    con = _ro_connect(db)
    con.row_factory = sqlite3.Row
    have = {r[1] for r in con.execute("PRAGMA table_info(urls)")}
    cols = [c for c in URL_COLS if c in have]
    rows = {}
    for r in con.execute(f"SELECT {', '.join(cols)} FROM urls WHERE is_external = 0"):
        d = dict(r)
        rows[norm_url(d["url"])] = d
    con.close()
    return rows


def load_sitemap_urls(db: Path) -> set[str]:
    if not db.exists():
        return set()
    con = _ro_connect(db)
    try:
        return {norm_url(r[0]) for r in con.execute("SELECT url FROM sitemap_urls")}
    except sqlite3.Error:
        return set()
    finally:
        con.close()


def _by_url(rows: list[dict] | None, key: str = "page") -> dict[str, dict]:
    return {norm_url(r[key]): r for r in rows or []}


@dataclass
class Context:
    site: Site
    run_dir: Path
    pages: dict[str, dict] = field(default_factory=dict)        # spider crawl
    extra_pages: dict[str, dict] = field(default_factory=dict)  # liste crawl (GSC / haber sitemap URL'leri)
    heads: dict[str, dict] = field(default_factory=dict)
    sitemap_urls: set[str] = field(default_factory=set)
    fc_issues: list[dict] = field(default_factory=list)
    crawl_summary: dict = field(default_factory=dict)
    gsc_meta: dict | None = None
    gsc_cur: dict[str, dict] = field(default_factory=dict)
    gsc_prev: dict[str, dict] = field(default_factory=dict)
    gsc_pq: list[dict] = field(default_factory=list)
    gsc_discover: dict[str, dict] = field(default_factory=dict)
    gsc_gnews: dict[str, dict] = field(default_factory=dict)
    gsc_sitemaps: list[dict] = field(default_factory=list)
    inspection: dict[str, dict] = field(default_factory=dict)
    news_sm: dict | None = None
    _types: list[tuple[str, re.Pattern]] = field(default_factory=list)

    @property
    def has_gsc(self) -> bool:
        return self.gsc_meta is not None

    def page(self, url: str) -> dict | None:
        return self.pages.get(url) or self.extra_pages.get(url)

    def page_type(self, url: str) -> str:
        if not self._types:
            self._types = compile_page_types(self.site.page_types)
        name = match_page_type(self._types, url)
        if name:
            return name
        h = self.heads.get(url)
        if h and (h.get("article") or h.get("og_type") == "article"):
            return "makale"
        return "diger"

    def metrics(self, url: str) -> dict:
        c = self.gsc_cur.get(url) or {}
        p = self.gsc_prev.get(url) or {}
        return {"tiklama": c.get("clicks", 0), "gosterim": c.get("impressions", 0),
                "ctr": round(c.get("ctr", 0.0), 4), "pozisyon": round(c.get("position", 0.0), 1),
                "onceki_tiklama": p.get("clicks", 0), "onceki_gosterim": p.get("impressions", 0)}


def load_context(site: Site, run_dir: Path) -> Context:
    ctx = Context(site=site, run_dir=run_dir)
    ctx.pages = load_crawl_rows(run_dir / "crawl.seoproject")
    for name in ("gsc_liste", "haber_liste"):
        ctx.extra_pages.update({k: v for k, v in load_crawl_rows(run_dir / f"{name}.seoproject").items()
                                if k not in ctx.pages})
    ctx.heads = load_heads(run_dir / "export" / "heads.jsonl")
    ctx.sitemap_urls = load_sitemap_urls(run_dir / "crawl.seoproject")
    ctx.fc_issues = read_json(run_dir / "export" / "fc_issues.json", []) or []
    ctx.crawl_summary = read_json(run_dir / "crawl_ozet.json", {}) or {}
    g = run_dir / "gsc"
    ctx.gsc_meta = read_json(g / "meta.json")
    if ctx.gsc_meta:
        ctx.gsc_cur = _by_url(read_json(g / "sayfalar_simdi.json"))
        ctx.gsc_prev = _by_url(read_json(g / "sayfalar_onceki.json"))
        ctx.gsc_pq = read_json(g / "sayfa_sorgu.json", []) or []
        ctx.gsc_discover = _by_url(read_json(g / "sayfalar_discover.json"))
        ctx.gsc_gnews = _by_url(read_json(g / "sayfalar_google_news.json"))
        ctx.gsc_sitemaps = read_json(g / "sitemaps.json", []) or []
    ctx.inspection = {norm_url(k): v for k, v in (read_json(g / "inceleme.json", {}) or {}).items()}
    ctx.news_sm = read_json(run_dir / "haber_sitemap.json")
    return ctx


# --- Bulgu toplama ---------------------------------------------------------------

class Findings:
    def __init__(self, ctx: Context):
        self.ctx = ctx
        self.groups: dict[str, dict] = {}

    def _group(self, rule: str, meta: dict | None = None) -> dict:
        if rule not in self.groups:
            m = meta or RULES[rule]
            self.groups[rule] = {"kural": rule, **m, "ornekler": []}
        return self.groups[rule]

    def add(self, rule: str, url: str | None = None, kanit: dict | None = None, meta: dict | None = None,
            with_metrics: bool = True) -> None:
        inst: dict[str, Any] = {"url": url, "kanit": kanit or {}}
        if url:
            inst["sayfa_turu"] = self.ctx.page_type(norm_url(url))
            if with_metrics and self.ctx.has_gsc:
                inst["gsc"] = self.ctx.metrics(norm_url(url))
        self._group(rule, meta)["ornekler"].append(inst)

    def finalize(self) -> list[dict]:
        out = []
        for g in self.groups.values():
            ex = g["ornekler"]
            ex.sort(key=lambda i: (-(i.get("gsc") or {}).get("tiklama", 0), -(i.get("gsc") or {}).get("gosterim", 0)))
            clicks = sum((i.get("gsc") or {}).get("tiklama", 0) for i in ex)
            impr = sum((i.get("gsc") or {}).get("gosterim", 0) for i in ex)
            urls = sum(1 for i in ex if i["url"])
            g["etki"] = {"adet": len(ex), "url_sayisi": urls, "tiklama": clicks, "gosterim": impr}
            g["oncelik_puani"] = round(
                SEVERITY_ORDER[g["onem"]] * 10 + math.log10(1 + clicks) * 3 + math.log10(1 + impr)
                + math.log10(1 + len(ex)), 2)
            out.append(g)
        out.sort(key=lambda g: -g["oncelik_puani"])
        return out


# --- Kurallar ---------------------------------------------------------------------

def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def _is_indexable(row: dict | None) -> bool:
    return bool(row) and row.get("status_code") == 200 and row.get("indexability") == "indexable"


def _page_brief(row: dict | None) -> dict:
    if not row:
        return {"crawl": "bulunamadı"}
    keep = ("status_code", "indexability", "indexability_reason", "title", "canonical_resolved", "redirect_target",
            "meta_robots", "inlinks", "depth", "word_count")
    return {k: row.get(k) for k in keep if row.get(k) not in (None, "")}


def rules_crawl_gsc(ctx: Context, f: Findings) -> None:
    if not ctx.has_gsc:
        return
    site_host = _host(ctx.site.url)
    for url, g in ctx.gsc_cur.items():
        row = ctx.page(url)
        imp, clk = g.get("impressions", 0), g.get("clicks", 0)
        if _host(url) != site_host:
            if imp >= 10:
                f.add("farkli_host_gosterim", url, {"host": _host(url), "crawl": _page_brief(row)})
            continue
        if row is None:
            continue
        st = row.get("status_code") or 0
        if (st >= 400 or st == 0) and (clk > 0 or imp >= 10):
            f.add("hata_veren_trafikli_sayfa", url, _page_brief(row))
        elif 300 <= st < 400 and imp >= 10:
            f.add("yonlenen_trafikli_sayfa", url, _page_brief(row))
        elif st == 200 and "noindex" in str(row.get("indexability", "")) and imp > 0:
            f.add("noindex_gosterim_alan", url, _page_brief(row))
        elif st == 200 and row.get("canonical_resolved") and norm_url(row["canonical_resolved"]) != url and imp >= 50:
            f.add("canonical_disari_gosterim", url, _page_brief(row))
        if url not in ctx.pages and url in ctx.extra_pages and _is_indexable(row) and imp > 0:
            kanit = _page_brief(row)
            if ctx.crawl_summary.get("summary", {}).get("total", 0) >= ctx.crawl_summary.get("max_url", 10**12):
                kanit["not"] = "Crawl max URL sınırına ulaştı; sayfa sınır nedeniyle bulunamamış olabilir."
            f.add("gsc_sayfasi_crawlda_yok", url, kanit)


def _queries_by_page(ctx: Context) -> dict[str, list[dict]]:
    by_page: dict[str, list[dict]] = defaultdict(list)
    for r in ctx.gsc_pq:
        by_page[norm_url(r["page"])].append(r)
    for v in by_page.values():
        v.sort(key=lambda r: -r["impressions"])
    return by_page


def rules_performance(ctx: Context, f: Findings) -> None:
    if not ctx.has_gsc:
        return
    t = ctx.site.t
    qbp = _queries_by_page(ctx)
    top_q = lambda u, n=5: [{"sorgu": q["query"], "gosterim": q["impressions"], "tiklama": q["clicks"],
                             "pozisyon": round(q["position"], 1)} for q in qbp.get(u, [])[:n]]

    for url, g in ctx.gsc_cur.items():
        pos, imp, ctr = g.get("position", 99), g.get("impressions", 0), g.get("ctr", 0)
        row = ctx.page(url)
        if imp >= t("min_gosterim_ctr") and 1 <= pos <= 10.5:
            exp = EXPECTED_CTR[max(1, min(10, round(pos)))]
            if ctr < exp * t("ctr_oran_esigi"):
                f.add("dusuk_ctr", url, {"beklenen_ctr": exp, "gercek_ctr": round(ctr, 4),
                                         "title": (row or {}).get("title"), "meta": (row or {}).get("meta_description"),
                                         "en_cok_sorgular": top_q(url)})

    # Yakın fırsatlar: sayfa bazında 8-20. sıradaki sorgular
    for url, qs in qbp.items():
        near = [q for q in qs if 8 <= q["position"] <= 20 and q["impressions"] >= t("yakin_firsat_min_gosterim")]
        if near:
            f.add("yakin_firsat", url, {"title": (ctx.page(url) or {}).get("title"),
                                        "sorgular": [{"sorgu": q["query"], "gosterim": q["impressions"],
                                                      "pozisyon": round(q["position"], 1)} for q in near[:10]]})

    # Yamyamlık
    by_query: dict[str, list[dict]] = defaultdict(list)
    for r in ctx.gsc_pq:
        by_query[r["query"]].append(r)
    for q, rows in by_query.items():
        total = sum(r["impressions"] for r in rows)
        if total < t("yamyamlik_min_gosterim") or len(rows) < 2:
            continue
        rows = sorted(rows, key=lambda r: -r["impressions"])
        contenders = [r for r in rows if r["impressions"] / total >= t("yamyamlik_min_pay") and r["position"] <= 20]
        if len(contenders) < 2:
            continue
        types = {ctx.page_type(norm_url(r["page"])) for r in contenders}
        meta = dict(RULES["yamyamlik"])
        if types == {"makale"}:
            continue  # aynı konudaki birden çok haber doğaldır
        f.add("yamyamlik", None, {"sorgu": q, "toplam_gosterim": total, "urller": [
            {"url": r["page"], "tur": ctx.page_type(norm_url(r["page"])), "gosterim": r["impressions"],
             "tiklama": r["clicks"], "pozisyon": round(r["position"], 1)} for r in contenders]}, meta=meta)

    # Trafik düşüşü
    for url, p in ctx.gsc_prev.items():
        prev = p.get("clicks", 0)
        if prev < t("dusus_min_tiklama"):
            continue
        cur = (ctx.gsc_cur.get(url) or {}).get("clicks", 0)
        if cur > prev * (1 - t("dusus_orani")):
            continue
        row = ctx.page(url)
        ptype = ctx.page_type(url)
        technical = row is not None and not _is_indexable(row)
        if ptype == "makale" and not technical:
            continue
        f.add("trafik_dususu", url, {"onceki_tiklama": prev, "simdi_tiklama": cur,
                                     "degisim": f"%{round((cur - prev) / prev * 100)}", **_page_brief(row)})

    # Gösterim almayan haberler / ince etiket sayfaları
    now = datetime.now(timezone.utc)
    for url, row in ctx.pages.items():
        if not _is_indexable(row) or url in ctx.gsc_cur:
            continue
        ptype = ctx.page_type(url)
        if ptype == "makale":
            art = (ctx.heads.get(url) or {}).get("article") or {}
            dt = parse_dt(art.get("datePublished"))
            if dt is not None:
                dt = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
                if now - dt < timedelta(days=7):
                    continue
            f.add("gosterimsiz_makale", url, {"yayin": art.get("datePublished"), "inlinks": row.get("inlinks"),
                                              "kelime": row.get("word_count")}, with_metrics=False)
        elif ptype == "etiket" and (row.get("word_count") or 0) < 150:
            f.add("ince_etiket_sayfasi", url, {"kelime": row.get("word_count"), "inlinks": row.get("inlinks")},
                  with_metrics=False)


def rules_inspection(ctx: Context, f: Findings) -> None:
    for url, res in ctx.inspection.items():
        idx = res.get("indexStatusResult") or {}
        row = ctx.page(url)
        gcan, ucan = idx.get("googleCanonical"), idx.get("userCanonical")
        base = {"kapsam": idx.get("coverageState"), "son_tarama": idx.get("lastCrawlTime"),
                "taranan_olarak": idx.get("crawledAs")}
        if gcan and ucan and norm_url(gcan) != norm_url(ucan):
            f.add("google_canonical_farkli", url, {**base, "google_canonical": gcan, "sizin_canonical": ucan})
        if _is_indexable(row) and idx.get("verdict") not in (None, "PASS"):
            f.add("indekslenmemis_sayfa", url, {**base, "karar": idx.get("verdict"),
                                                "indeksleme": idx.get("indexingState"),
                                                "sayfa_cekme": idx.get("pageFetchState")})
        if _is_indexable(row) and idx.get("robotsTxtState") == "DISALLOWED":
            f.add("robots_engelli_indekslenebilir", url, base)
        rr = res.get("richResultsResult") or {}
        if rr.get("verdict") == "FAIL":
            items = []
            for d in rr.get("detectedItems", []):
                for it in d.get("items", []):
                    for iss in it.get("issues", []):
                        items.append({"tur": d.get("richResultType"), "sorun": iss.get("issueMessage"),
                                      "seviye": iss.get("severity")})
            f.add("zengin_sonuc_hatasi", url, {"sorunlar": items[:10]})


def rules_news(ctx: Context, f: Findings) -> None:
    now = datetime.now(timezone.utc)
    min_w = int(ctx.site.t("og_gorsel_min_genislik"))
    for url, row in ctx.pages.items():
        if not _is_indexable(row) or ctx.page_type(url) != "makale":
            continue
        h = ctx.heads.get(url) or {}
        art = h.get("article")
        if not art:
            f.add("makale_schema_yok", url, {"bulunan_schema": h.get("ld_types"),
                                             "json_ld_hata": h.get("ld_parse_errors")})
        else:
            missing = [k for k in ("headline", "datePublished", "dateModified", "author_name") if not art.get(k)]
            if not (art.get("image") or {}).get("url"):
                missing.append("image")
            if missing:
                f.add("makale_schema_eksik_alan", url, {"eksik": missing, "tur": art.get("type")})
            if art.get("author_name") and not art.get("author_url"):
                f.add("yazar_url_yok", url, {"yazar": art.get("author_name")}, with_metrics=False)
            problems = []
            dp, dm = parse_dt(art.get("datePublished")), parse_dt(art.get("dateModified"))
            if art.get("datePublished") and dp is None:
                problems.append("datePublished ayrıştırılamadı")
            if dp is not None and dp.tzinfo is None:
                problems.append("datePublished saat dilimi içermiyor")
            if dp is not None and dp.tzinfo and dp > now + timedelta(hours=1):
                problems.append("datePublished gelecekte")
            if dp and dm and dp.tzinfo and dm.tzinfo and dm < dp:
                problems.append("dateModified, datePublished'dan önce")
            mp = parse_dt(h.get("published_meta"))
            if dp and mp and dp.tzinfo and mp.tzinfo and abs((dp - mp).total_seconds()) > 3600:
                problems.append("JSON-LD ile article:published_time farklı")
            if problems:
                f.add("makale_tarih_sorunu", url, {"sorunlar": problems, "datePublished": art.get("datePublished"),
                                                   "dateModified": art.get("dateModified"),
                                                   "meta_published": h.get("published_meta")})
        if h and not h.get("max_image_preview_large"):
            f.add("max_image_preview_yok", url, {"robots": h.get("robots") or "(yok)"})
        ow = row.get("og_image_width")
        if not row.get("og_image"):
            f.add("buyuk_gorsel_yok", url, {"og_image": None})
        elif ow and ow < min_w:
            f.add("buyuk_gorsel_yok", url, {"og_image": row.get("og_image"), "genislik": ow})


def rules_sitemaps(ctx: Context, f: Findings) -> None:
    sm = ctx.news_sm
    if sm is not None:
        if not sm.get("haber_sitemaplari"):
            f.add("haber_sitemap_yok", None, {"kontrol_edilen": sm.get("kontrol_edilen")})
        news_urls: set[str] = set()
        for v in sm.get("dogrulama", []):
            news_urls |= {norm_url(u) for u in v.get("urls", [])}
            if v.get("hata"):
                f.add("haber_sitemap_erisilemiyor", None, {"sitemap": v["url"], "hata": v["hata"]})
                continue
            if v["eski"]:
                f.add("haber_sitemap_eski_icerik", None, {"sitemap": v["url"], "eski_url_sayisi": len(v["eski"]),
                                                          "toplam": v["url_sayisi"], "ornekler": v["eski"][:10]})
            if v["url_sayisi"] > 1000:
                f.add("haber_sitemap_fazla_url", None, {"sitemap": v["url"], "url_sayisi": v["url_sayisi"]})
            if v["alan_eksik"] or v["tarih_hatali"] or v["gelecek_tarih"]:
                f.add("haber_sitemap_alan_eksik", None, {
                    "sitemap": v["url"], "alan_eksik": len(v["alan_eksik"]), "tarih_hatali": len(v["tarih_hatali"]),
                    "gelecek_tarih": len(v["gelecek_tarih"]),
                    "ornekler": (v["alan_eksik"] + v["tarih_hatali"] + v["gelecek_tarih"])[:10]})
        for u in news_urls:
            row = ctx.page(u)
            if row is None:
                continue
            can = row.get("canonical_resolved")
            if not _is_indexable(row) or (can and norm_url(can) != u):
                f.add("haber_sitemap_sorunlu_url", u, _page_brief(row))
        if sm.get("haber_sitemaplari"):
            now = datetime.now(timezone.utc)
            for url, row in ctx.pages.items():
                if url in news_urls or not _is_indexable(row) or ctx.page_type(url) != "makale":
                    continue
                dp = parse_dt(((ctx.heads.get(url) or {}).get("article") or {}).get("datePublished"))
                if dp and dp.tzinfo and timedelta(0) <= now - dp <= timedelta(hours=48):
                    f.add("haber_sitemap_eksik_makale", url, {"yayin": dp.isoformat()}, with_metrics=False)
        if ctx.has_gsc and sm.get("haber_sitemaplari"):
            submitted = {norm_url(s.get("path", "")) for s in ctx.gsc_sitemaps}
            for u in sm["haber_sitemaplari"]:
                if norm_url(u) not in submitted:
                    f.add("haber_sitemap_gsc_eklenmemis", None, {"sitemap": u})
    for s in ctx.gsc_sitemaps:
        errs, warns = int(s.get("errors", 0) or 0), int(s.get("warnings", 0) or 0)
        last = parse_dt(s.get("lastDownloaded"))
        stale = last is not None and last.tzinfo and datetime.now(timezone.utc) - last > timedelta(days=7)
        if errs or warns or s.get("isPending") or stale:
            f.add("gsc_sitemap_sorunu", None, {"sitemap": s.get("path"), "hata": errs, "uyari": warns,
                                               "beklemede": s.get("isPending"), "son_indirme": s.get("lastDownloaded"),
                                               "icerik": s.get("contents")})


def rules_freecrawl(ctx: Context, f: Findings) -> None:
    """FreeCrawl'ın kendi kontrollerini GSC etkisiyle zenginleştirerek aktarır."""
    for iss in ctx.fc_issues:
        rule = "fc:" + iss["category"].removeprefix("issues:")
        label = f"{iss.get('group_tr') or iss['group']} › {iss.get('label_tr') or iss['label']}"
        meta = {"baslik": label, "kategori": "teknik", "onem": FC_SEVERITY.get(iss["severity"], "dusuk"),
                "neden": f"FreeCrawl kontrolü: {iss['group']} › {iss['label']}.",
                "oneri": "Ayrıntı için /sorun komutu ile örnek URL'leri inceleyin.",
                "kaynak": "freecrawl", "freecrawl_kategori": iss["category"]}
        for u in iss["urls"]:
            f.add(rule, u, {}, meta=meta)


ALL_RULES = [rules_crawl_gsc, rules_performance, rules_inspection, rules_news, rules_sitemaps, rules_freecrawl]


def run(ctx: Context) -> list[dict]:
    f = Findings(ctx)
    for fn in ALL_RULES:
        fn(ctx, f)
    return f.finalize()


def pick_inspection_urls(ctx: Context, limit: int) -> list[str]:
    """URL Inspection kotasını en çok bilgi verecek URL'lere harcar."""
    picked: list[str] = []
    seen: set[str] = set()

    def push(urls):
        for u in urls:
            if u not in seen and len(picked) < limit:
                seen.add(u)
                picked.append(ctx.page(u)["url"] if ctx.page(u) else u)

    top = sorted(ctx.gsc_cur.items(), key=lambda kv: -kv[1].get("clicks", 0))
    push([u for u, _ in top[:30] if _is_indexable(ctx.page(u))])
    # crawl'a göre indekslenebilir ama gösterimsiz sayfalar (önce haberler)
    zero = [u for u, r in ctx.pages.items() if _is_indexable(r) and u not in ctx.gsc_cur]
    zero.sort(key=lambda u: (ctx.page_type(u) != "makale", -(ctx.pages[u].get("inlinks") or 0)))
    push(zero[: max(limit // 2, 50)])
    # canonical'ı dışarı veren ama gösterim alanlar
    push([u for u, r in ctx.pages.items() if r.get("canonical_resolved") and norm_url(r["canonical_resolved"]) != u
          and u in ctx.gsc_cur])
    # crawl'da bulunmayan GSC URL'leri
    push([u for u in ctx.extra_pages if _is_indexable(ctx.extra_pages[u])])
    push([u for u, _ in top[30:]])
    return picked
