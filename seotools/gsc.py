"""Google Search Console API istemcisi (Search Analytics, Sitemaps, URL Inspection)."""
from __future__ import annotations

import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests

from . import gsc_auth
from .config import DATA_DIR, Site
from .util import now_utc, read_json, write_json

API = "https://searchconsole.googleapis.com/webmasters/v3"
INSPECT_API = "https://searchconsole.googleapis.com/v1/urlInspection/index:inspect"


class GscError(RuntimeError):
    pass


def _request(method: str, url: str, **kw) -> dict:
    for attempt in range(6):
        headers = {"Authorization": f"Bearer {gsc_auth.access_token()}"}
        r = requests.request(method, url, headers=headers, timeout=120, **kw)
        if r.status_code in (429, 500, 502, 503, 504):
            time.sleep(min(60, 2 ** attempt * 2))
            continue
        if r.status_code >= 400:
            raise GscError(f"GSC {r.status_code} {url}: {r.text[:500]}")
        return r.json() if r.content else {}
    raise GscError(f"GSC isteği tekrar denemelere rağmen başarısız: {url}")


def list_sites() -> list[dict]:
    return _request("GET", f"{API}/sites").get("siteEntry", [])


def _site_path(prop: str) -> str:
    return quote(prop, safe="")


def search_analytics(prop: str, start: date, end: date, dimensions: list[str], search_type: str = "web",
                     max_rows: int = 100_000, filters: list[dict] | None = None) -> list[dict]:
    rows: list[dict] = []
    start_row = 0
    while start_row < max_rows:
        body: dict[str, Any] = {
            "startDate": start.isoformat(), "endDate": end.isoformat(), "dimensions": dimensions,
            "type": search_type, "rowLimit": min(25_000, max_rows - start_row), "startRow": start_row,
            "dataState": "final",
        }
        if filters:
            body["dimensionFilterGroups"] = [{"filters": filters}]
        data = _request("POST", f"{API}/sites/{_site_path(prop)}/searchAnalytics/query", json=body)
        batch = data.get("rows", [])
        for r in batch:
            rec = {d: v for d, v in zip(dimensions, r.get("keys", []))}
            rec.update(clicks=r.get("clicks", 0), impressions=r.get("impressions", 0),
                       ctr=r.get("ctr", 0.0), position=r.get("position", 0.0))
            rows.append(rec)
        if len(batch) < body["rowLimit"]:
            break
        start_row += len(batch)
    return rows


def sitemaps(prop: str) -> list[dict]:
    return _request("GET", f"{API}/sites/{_site_path(prop)}/sitemaps").get("sitemap", [])


def inspect(prop: str, url: str) -> dict:
    data = _request("POST", INSPECT_API, json={"inspectionUrl": url, "siteUrl": prop, "languageCode": "tr-TR"})
    return data.get("inspectionResult", {})


def windows(site: Site) -> dict[str, tuple[date, date]]:
    days = int(site.t("gsc_gun"))
    end = date.today() - timedelta(days=int(site.t("gsc_gecikme_gun")))
    start = end - timedelta(days=days - 1)
    prev_end = start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=days - 1)
    return {"simdi": (start, end), "onceki": (prev_start, prev_end)}


def fetch_all(site: Site, run_dir: Path) -> dict:
    """Bir denetim için gereken tüm GSC verisini run_dir/gsc/ altına yazar."""
    if not site.gsc_property:
        raise GscError(f"{site.key} için gsc_mulk tanımlı değil (ör. sc-domain:alanadi.com).")
    prop = site.gsc_property
    out = run_dir / "gsc"
    w = windows(site)
    (s, e), (ps, pe) = w["simdi"], w["onceki"]
    meta: dict[str, Any] = {"mulk": prop, "simdi": [s, e], "onceki": [ps, pe], "uyarilar": []}

    write_json(out / "sayfalar_simdi.json", search_analytics(prop, s, e, ["page"]))
    write_json(out / "sayfalar_onceki.json", search_analytics(prop, ps, pe, ["page"]))
    write_json(out / "sayfa_sorgu.json", search_analytics(prop, s, e, ["page", "query"], max_rows=200_000))
    for stype, name in (("discover", "discover"), ("googleNews", "google_news"), ("news", "haberler_sekmesi")):
        try:
            write_json(out / f"sayfalar_{name}.json", search_analytics(prop, s, e, ["page"], search_type=stype))
        except GscError as exc:
            meta["uyarilar"].append(f"{stype} verisi alınamadı: {exc}")
    try:
        write_json(out / "sitemaps.json", sitemaps(prop))
    except GscError as exc:
        meta["uyarilar"].append(f"Sitemap listesi alınamadı: {exc}")
    meta["cekildi"] = now_utc().isoformat()
    write_json(out / "meta.json", meta)
    return meta


def inspect_urls(site: Site, urls: list[str], run_dir: Path) -> dict:
    """URL Inspection API ile indeks durumunu sorgular; sonuçlar site bazında önbelleklenir."""
    cache_path = DATA_DIR / site.key / "inceleme_onbellek.json"
    cache: dict[str, dict] = read_json(cache_path, {}) or {}
    max_age = int(site.t("inceleme_onbellek_gun")) * 86400
    limit = int(site.t("inceleme_limit"))
    now = time.time()
    results: dict[str, dict] = {}
    queried = 0
    errors: list[str] = []
    for url in urls:
        hit = cache.get(url)
        if hit and now - hit.get("_ts", 0) < max_age:
            results[url] = hit
            continue
        if queried >= limit:
            continue
        try:
            res = inspect(site.gsc_property, url)
        except GscError as exc:
            errors.append(f"{url}: {exc}")
            if "429" in str(exc) or "quota" in str(exc).lower():
                break
            continue
        res["_ts"] = now
        cache[url] = res
        results[url] = res
        queried += 1
    write_json(cache_path, cache)
    write_json(run_dir / "gsc" / "inceleme.json", results)
    return {"sorgulanan": queried, "onbellekten": len(results) - queried, "hatalar": errors[:20]}
