"""Google News sitemap keşfi ve doğrulaması.

Genel sitemap kontrolleri (sitemap'teki 404/noindex URL'ler, sitemap dışı sayfalar)
FreeCrawl tarafından yapılır; burada haber sitemap'ine özgü kurallara bakılır.
"""
from __future__ import annotations

import gzip
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from urllib.parse import urljoin

import requests

from .config import Site
from .util import parse_dt

NS = {
    "sm": "http://www.sitemaps.org/schemas/sitemap/0.9",
    "news": "http://www.google.com/schemas/sitemap-news/0.9",
}
UA = "Mozilla/5.0 (compatible; seotools/1.0; +https://github.com/ugrs2/seotools)"
NEWS_HINT = re.compile(r"news|haber|gundem|son-?dakika|google-?news", re.I)


def _get(url: str) -> tuple[int, bytes, str]:
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=60)
    except requests.RequestException as exc:
        return 0, b"", str(exc)
    body = r.content
    if url.endswith(".gz") or body[:2] == b"\x1f\x8b":
        try:
            body = gzip.decompress(body)
        except OSError:
            pass
    return r.status_code, body, ""


def _robots_sitemaps(base: str) -> list[str]:
    status, body, _ = _get(urljoin(base, "/robots.txt"))
    if status != 200:
        return []
    return [line.split(":", 1)[1].strip() for line in body.decode("utf-8", "replace").splitlines()
            if line.lower().startswith("sitemap:")]


def discover(site: Site) -> dict:
    """Haber sitemap'lerini bulur: config → robots.txt → sitemap index içindeki adaylar."""
    found: list[str] = list(site.news_sitemaps)
    checked: list[str] = []
    candidates = _robots_sitemaps(site.url) or [urljoin(site.url, "/sitemap.xml")]
    for sm in candidates:
        status, body, _ = _get(sm)
        checked.append(sm)
        if status != 200 or not body:
            continue
        if b"sitemap-news" in body and b"<urlset" in body:
            found.append(sm)
            continue
        if b"<sitemapindex" in body:
            try:
                root = ET.fromstring(body)
            except ET.ParseError:
                continue
            children = [e.findtext("sm:loc", default="", namespaces=NS).strip() for e in root.findall("sm:sitemap", NS)]
            for child in [c for c in children if NEWS_HINT.search(c)][:5]:
                st, cb, _ = _get(child)
                checked.append(child)
                if st == 200 and b"sitemap-news" in cb:
                    found.append(child)
    seen: set[str] = set()
    uniq = [x for x in found if not (x in seen or seen.add(x))]
    return {"haber_sitemaplari": uniq, "kontrol_edilen": checked}


def validate_news_sitemap(url: str, max_hours: int) -> dict:
    status, body, err = _get(url)
    res: dict = {"url": url, "http": status, "hata": err or None, "url_sayisi": 0,
                 "eski": [], "alan_eksik": [], "tarih_hatali": [], "gelecek_tarih": [], "urls": []}
    if status != 200:
        res["hata"] = res["hata"] or f"HTTP {status}"
        return res
    try:
        root = ET.fromstring(body)
    except ET.ParseError as exc:
        res["hata"] = f"XML ayrıştırılamadı: {exc}"
        return res
    now = datetime.now(timezone.utc)
    names, langs = set(), set()
    for u in root.findall("sm:url", NS):
        loc = (u.findtext("sm:loc", default="", namespaces=NS) or "").strip()
        res["url_sayisi"] += 1
        res["urls"].append(loc)
        news = u.find("news:news", NS)
        if news is None:
            res["alan_eksik"].append({"url": loc, "eksik": ["news:news"]})
            continue
        missing = []
        pub = news.find("news:publication", NS)
        name = pub.findtext("news:name", default="", namespaces=NS).strip() if pub is not None else ""
        lang = pub.findtext("news:language", default="", namespaces=NS).strip() if pub is not None else ""
        title = (news.findtext("news:title", default="", namespaces=NS) or "").strip()
        pdate = (news.findtext("news:publication_date", default="", namespaces=NS) or "").strip()
        for field, val in (("news:publication/name", name), ("news:publication/language", lang),
                           ("news:title", title), ("news:publication_date", pdate)):
            if not val:
                missing.append(field)
        if missing:
            res["alan_eksik"].append({"url": loc, "eksik": missing})
        names.add(name)
        langs.add(lang)
        dt = parse_dt(pdate)
        if pdate and dt is None:
            res["tarih_hatali"].append({"url": loc, "tarih": pdate})
        elif dt is not None:
            if dt.tzinfo is None:
                res["tarih_hatali"].append({"url": loc, "tarih": pdate, "not": "saat dilimi yok"})
                dt = dt.replace(tzinfo=timezone.utc)
            age_h = (now - dt).total_seconds() / 3600
            if age_h > max_hours:
                res["eski"].append({"url": loc, "tarih": pdate, "saat": round(age_h)})
            elif age_h < -1:
                res["gelecek_tarih"].append({"url": loc, "tarih": pdate})
    res["yayin_adlari"] = sorted(n for n in names if n)
    res["diller"] = sorted(l for l in langs if l)
    return res


def check(site: Site) -> dict:
    d = discover(site)
    d["dogrulama"] = [validate_news_sitemap(u, int(site.t("haber_sitemap_max_saat"))) for u in d["haber_sitemaplari"]]
    return d
