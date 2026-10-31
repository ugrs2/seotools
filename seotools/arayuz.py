"""Yerel yapılandırma arayüzü: `python -m seotools arayuz` → http://127.0.0.1:8710/

Site ekleme/düzenleme, sitemap ve anasayfadan URL örneklerini toplayıp kalıplara ayırma, sayfa türü
regex'lerini bu örneklerle deneme, `config/siteler.yaml`'a kaydetme ve denetimi başlatma.
Yalnızca 127.0.0.1'i dinler; Host başlığı ve JSON içerik türü kontrol edilir (DNS rebinding / form CSRF).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import webbrowser
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit

import requests
import yaml

from . import config, gsc, gsc_auth
from .analyze import compile_page_types, match_page_type
from .sitemaps import NS, _get, _robots_sitemaps

HTML = Path(__file__).with_name("arayuz.html")
TURLER = ["anasayfa", "makale", "kategori", "etiket", "yazar", "galeri", "video"]
YENI_CRAWL = {"max_url": 2000, "derinlik": 6, "eszamanli": 8, "rps": 5}  # ilk deneme küçük tutulur (DEVAM.md)
MAX_URL = 5000
MAX_SITEMAP = 12
KEY_RX = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_HREF = re.compile(r"""href\s*=\s*["']([^"'#\s]+)""", re.I)
_ASSET = re.compile(r"\.(css|js|png|jpe?g|gif|svg|webp|avif|ico|woff2?|ttf|xml|json|pdf|mp4|mp3|zip)$", re.I)
_SLUG_ID = re.compile(r"^.+-\d{4,}(\.[A-Za-z]{2,5})?$")
# İlk yol parçasından tür tahmini; tanınan bölümler ayrıca birleştirilmez
_IPUCU = [
    ("kategori", r"kategori|kategoriler|category"),
    ("etiket", r"etiket|etiketler|tag|tags|konu"),
    ("yazar", r"yazar|yazarlar|author|authors"),
    ("galeri", r"galeri|foto|foto-?galeri|gallery"),
    ("video", r"video|videolar|video-?galeri|tv"),
    ("makale", r"haber|haberler|news|detay"),
]


# --- URL toplama ve kalıplar ----------------------------------------------------

def _sitemap_locs(body: bytes) -> tuple[str, list[str]]:
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        return "", []
    tag = root.tag.rsplit("}", 1)[-1]
    child = {"sitemapindex": "sm:sitemap", "urlset": "sm:url"}.get(tag)
    if not child:
        return "", []
    return tag, [e.findtext("sm:loc", default="", namespaces=NS).strip() for e in root.findall(child, NS)]


def _pick_children(children: list[str]) -> list[str]:
    """Sitemap index'ten her türden (sayılar atılmış ada göre) birer sitemap; tarihli parçaların hepsi gerekmez."""
    seen: set[str] = set()
    return [c for c in children if not ((k := re.sub(r"\d+", "", urlsplit(c).path)) in seen or seen.add(k))]


def collect_urls(base: str, max_urls: int = MAX_URL) -> dict:
    """Anasayfa linkleri ve sitemap'lerden (robots.txt → index → alt sitemap'ler) aynı host'taki URL'ler."""
    host = (urlsplit(base).hostname or "").lower()
    urls: dict[str, None] = {}
    other_host = 0

    def add(u: str) -> None:
        nonlocal other_host
        p = urlsplit(urljoin(base, u.strip()))
        if p.scheme not in ("http", "https") or _ASSET.search(p.path):
            return
        if (p.hostname or "").lower() != host:
            other_host += 1
        elif len(urls) < max_urls:
            urls.setdefault(p._replace(fragment="").geturl(), None)

    add(base)
    status, body, err = _get(base)
    links = _HREF.findall(body.decode("utf-8", "replace")) if status == 200 else []
    for h in links:
        add(h)
    sources = [{"kaynak": base, "tur": "anasayfa", "http": status, "hata": err or None, "adet": len(links)}]

    queue = _robots_sitemaps(base) or [urljoin(base, "/sitemap.xml")]
    while queue and len(sources) <= MAX_SITEMAP and len(urls) < max_urls:
        sm = queue.pop(0)
        status, body, err = _get(sm)
        kind, locs = _sitemap_locs(body) if status == 200 else ("", [])
        if kind == "sitemapindex":
            queue += _pick_children(locs)
        else:
            for u in locs:
                add(u)
        sources.append({"kaynak": sm, "tur": kind or None, "http": status, "hata": err or None, "adet": len(locs)})
    return {"urls": list(urls), "kaynaklar": sources, "baska_host": other_host}


def _segments(path: str) -> list[tuple[str, str]]:
    """Yol parçalarını (gösterim, regex) çiftlerine çevirir: sayı, slug-id, ilk bölüm adı veya serbest slug."""
    segs = [s for s in path.split("/") if s]
    out = []
    for i, s in enumerate(segs):
        if s.isdigit():
            out.append(("{sayı}", r"\d+"))
        elif m := _SLUG_ID.match(s):
            ext = m.group(1) or ""
            out.append(("{slug}-{id}" + ext, r"[^/]*-\d{4,}" + re.escape(ext)))
        elif len(segs) == 1:
            out.append(("{kelime}", r"[^/]+"))
        elif i == 0:
            out.append((s, re.escape(s)))
        else:
            out.append(("{slug}", r"[^/]+"))
    return out


def _hint(first: str) -> str:
    return next((t for t, rx in _IPUCU if re.fullmatch(rx, first, re.I)), "")


def _suggest(segs: list[tuple[str, str]]) -> str:
    if not segs:
        return "anasayfa"
    first = segs[0][0] if not segs[0][0].startswith("{") and len(segs) > 1 else ""
    hint = _hint(first)
    if segs[-1][0].startswith("{slug}-{id}"):
        return hint if hint in ("galeri", "video") else "makale"
    return hint


def _regex(segs: list[tuple[str, str]]) -> str:
    return "^/" + "/".join(r for _, r in segs) + ("/?$" if segs else "$")


def group_urls(urls: list[str], per_group: int = 5, merge_min: int = 6) -> list[dict]:
    """URL'leri yol şekline göre gruplar. Tanınmayan en az `merge_min` bölüm aynı şekildeyse ({bölüm}/...) birleşir."""
    shapes: dict[tuple, dict] = {}
    for u in urls:
        segs = _segments(urlsplit(u).path or "/")
        g = shapes.setdefault(tuple(segs), {"segs": segs, "adet": 0, "ornekler": []})
        g["adet"] += 1
        if len(g["ornekler"]) < per_group:
            g["ornekler"].append(u)

    by_rest: dict[tuple, list[tuple]] = {}
    for key, g in shapes.items():
        segs = g["segs"]
        if len(segs) > 1 and not segs[0][0].startswith("{") and not _hint(segs[0][0]):
            by_rest.setdefault(key[1:], []).append(key)
    for rest, keys in by_rest.items():
        if len(keys) < merge_min:
            continue
        merged = {"segs": [("{bölüm}", r"[^/]+"), *rest], "adet": 0, "ornekler": []}
        for k in keys:
            g = shapes.pop(k)
            merged["adet"] += g["adet"]
            merged["ornekler"] += g["ornekler"][: max(0, per_group - len(merged["ornekler"]))]
        shapes[tuple(merged["segs"])] = merged

    out = [{"kalip": "/" + "/".join(s for s, _ in g["segs"]), "regex": _regex(g["segs"]), "adet": g["adet"],
            "ornekler": g["ornekler"], "onerilen": _suggest(g["segs"])} for g in shapes.values()]
    return sorted(out, key=lambda g: (-g["adet"], g["kalip"]))


def preview(urls: list[str], page_types: dict[str, str], samples: dict[str, str] | None = None,
            per_type: int = 5) -> dict:
    """Regex'leri denetimdeki sırayla uygular. 'diger' = regex eşleşmedi (denetimde NewsArticle'lı sayfalar makale sayılır)."""
    errors, valid = {}, {}
    for k, v in page_types.items():
        if not v:
            continue
        try:
            re.compile(v)
            valid[k] = v
        except re.error as exc:
            errors[k] = str(exc)
    types = compile_page_types(valid)
    counts: dict[str, dict] = {}
    for u in urls:
        d = counts.setdefault(match_page_type(types, u) or "diger", {"adet": 0, "ornekler": []})
        d["adet"] += 1
        if len(d["ornekler"]) < per_type:
            d["ornekler"].append(u)
    by_sample = {k: match_page_type(types, u) or "diger" for k, u in (samples or {}).items()}
    return {"turler": counts, "hatalar": errors, "toplam": len(urls), "gruplar": by_sample}


# --- siteler.yaml ------------------------------------------------------------------

BASLIK = ("# seotools site yapılandırması. Arayüzle düzenlenebilir: python -m seotools arayuz\n"
          "# Alanların açıklamaları: config/siteler.example.yaml\n\n")


def load_raw(path: Path | None = None) -> dict:
    path = path or config.CONFIG_FILE
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _write(raw: dict, path: Path) -> None:
    if path.exists():
        shutil.copyfile(path, path.with_name(path.name + ".bak"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(BASLIK + yaml.safe_dump(raw, allow_unicode=True, sort_keys=False, width=1000), encoding="utf-8")


def _number(name: str, v, cast=int):
    try:
        n = cast(v)
    except (TypeError, ValueError):
        raise ValueError(f"{name} bir sayı olmalı.") from None
    if n <= 0:
        raise ValueError(f"{name} sıfırdan büyük olmalı.")
    return n


def _clean_site(data: dict, existing: dict | None) -> dict:
    """Arayüzün yönettiği alanları doğrular; arayüzde olmayan alanlar (esikler, crawl.dahil...) korunur."""
    site = dict(existing or {})
    url = (data.get("url") or "").strip()
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ValueError("URL http:// veya https:// ile başlamalı.")
    site["url"] = url if p.path else url + "/"
    prop = (data.get("gsc_mulk") or "").strip()
    if prop and not (prop.startswith("sc-domain:") or prop.startswith(("http://", "https://"))):
        raise ValueError("GSC mülkü 'sc-domain:alanadi' veya 'https://...' biçiminde olmalı.")
    site.pop("gsc_mulk", None)
    if prop:
        site["gsc_mulk"] = prop

    crawl = dict(site.get("crawl") or {})
    c = data.get("crawl") or {}
    crawl["max_url"] = _number("max_url", c.get("max_url"))
    crawl["derinlik"] = _number("derinlik", c.get("derinlik"))
    crawl["eszamanli"] = _number("eşzamanlı", c.get("eszamanli"))
    rps = _number("rps", c.get("rps"), float)
    crawl["rps"] = int(rps) if rps.is_integer() else rps
    for key in ("user_agent", "haric"):
        crawl.pop(key, None)
    if (ua := (c.get("user_agent") or "").strip()):
        crawl["user_agent"] = ua
    haric = [h.strip() for h in c.get("haric") or [] if h.strip()]
    for rx in haric:
        try:
            re.compile(rx)
        except re.error as exc:
            raise ValueError(f"Hariç regex'i geçersiz ({rx}): {exc}") from None
    if haric:
        crawl["haric"] = haric
    site["crawl"] = crawl

    types = {}
    for k, v in (data.get("sayfa_turleri") or {}).items():
        if not (v or "").strip():
            continue
        try:
            re.compile(v)
        except re.error as exc:
            raise ValueError(f"'{k}' regex'i geçersiz: {exc}") from None
        types[k] = v.strip()
    site.pop("sayfa_turleri", None)
    if types:
        site["sayfa_turleri"] = types
    news = (data.get("haber_sitemap") or "").strip()
    site.pop("haber_sitemap", None)
    if news:
        site["haber_sitemap"] = news
    return site


def save_site(key: str, data: dict, old_key: str | None = None, path: Path | None = None) -> dict:
    path = path or config.CONFIG_FILE
    if not KEY_RX.match(key or ""):
        raise ValueError("Kısa ad küçük harf, rakam, '-' veya '_' olmalı (ör. ornekhaber).")
    raw = load_raw(path)
    sites = raw.get("siteler") or {}
    if key != old_key and key in sites:
        raise ValueError(f"'{key}' adında bir site zaten var.")
    site = _clean_site(data, sites.get(old_key) if old_key else None)
    new_sites, placed = {}, False
    for k, v in sites.items():
        if k == old_key:
            new_sites[key], placed = site, True
        else:
            new_sites[k] = v
    if not placed:
        new_sites[key] = site
    raw["siteler"] = new_sites
    _write(raw, path)
    return site


def delete_site(key: str, path: Path | None = None) -> None:
    path = path or config.CONFIG_FILE
    raw = load_raw(path)
    if key not in (raw.get("siteler") or {}):
        raise ValueError(f"'{key}' bulunamadı.")
    del raw["siteler"][key]
    _write(raw, path)


# --- Denetim ------------------------------------------------------------------------

_jobs: dict[str, subprocess.Popen] = {}
_lock = threading.Lock()


def _log_path(key: str) -> Path:
    return config.DATA_DIR / key / "arayuz_denetim.log"


def start_audit(key: str, with_gsc: bool) -> None:
    if key not in (load_raw().get("siteler") or {}):
        raise ValueError("Önce siteyi kaydedin.")
    with _lock:
        job = _jobs.get(key)
        if job and job.poll() is None:
            raise ValueError("Bu site için denetim zaten çalışıyor.")
        log = _log_path(key)
        log.parent.mkdir(parents=True, exist_ok=True)
        cmd = [sys.executable, "-m", "seotools", "denetim", key] + ([] if with_gsc else ["--gsc-yok"])
        with log.open("w", encoding="utf-8") as f:
            _jobs[key] = subprocess.Popen(cmd, cwd=config.ROOT, stdout=f, stderr=subprocess.STDOUT,
                                          env={**os.environ, "PYTHONIOENCODING": "utf-8"})


def audit_status(key: str) -> dict:
    job = _jobs.get(key)
    log = _log_path(key)
    lines = log.read_text(encoding="utf-8", errors="replace").splitlines()[-40:] if log.exists() else []
    return {"calisiyor": bool(job and job.poll() is None), "cikis": job.poll() if job else None, "log": lines}


def latest_report(key: str) -> dict:
    son = config.REPORT_DIR / key / "SON.md"
    m = re.search(r"\(([^)]+ozet\.md)\)", son.read_text(encoding="utf-8")) if son.exists() else None
    if not m:
        return {"rapor": None}
    ozet = son.parent / m.group(1)
    return {"rapor": ozet.read_text(encoding="utf-8"), "yol": str(ozet)} if ozet.exists() else {"rapor": None}


def gsc_properties() -> dict:
    if not gsc_auth.is_configured():
        return {"mulkler": [], "hata": "GSC bağlantısı yok (README → GSC bağlantısı). Mülkü elle yazabilirsiniz."}
    try:
        return {"mulkler": sorted(s["siteUrl"] for s in gsc.list_sites())}
    except (gsc_auth.AuthMissing, gsc.GscError, requests.RequestException) as exc:
        return {"mulkler": [], "hata": str(exc)}


# --- HTTP -----------------------------------------------------------------------------

def _sites_payload() -> dict:
    return {"siteler": load_raw().get("siteler") or {}, "turler": TURLER, "yeni_crawl": YENI_CRAWL,
            "config": str(config.CONFIG_FILE)}


POST_ROUTES = {
    "/api/kesfet": lambda d: collect_urls(d["url"]),
    "/api/grupla": lambda d: {"gruplar": group_urls(d.get("urls") or [])},
    "/api/dene": lambda d: preview(d.get("urls") or [], d.get("sayfa_turleri") or {}, d.get("gruplar")),
    "/api/kaydet": lambda d: {"site": save_site(d.get("anahtar"), d.get("site") or {}, d.get("eski_anahtar"))},
    "/api/sil": lambda d: delete_site(d.get("anahtar")) or {},
    "/api/denetim": lambda d: start_audit(d.get("anahtar"), bool(d.get("gsc"))) or {},
}


class _Handler(BaseHTTPRequestHandler):
    server_version = "seotools-arayuz"

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, data) -> None:
        self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _host_ok(self) -> bool:
        if (self.headers.get("Host") or "").lower() in self.server.allowed_hosts:
            return True
        self._json(403, {"hata": "Bu arayüz yalnızca 127.0.0.1 / localhost üzerinden açılır."})
        return False

    def do_GET(self):  # noqa: N802
        if not self._host_ok():
            return
        u = urlsplit(self.path)
        key = (parse_qs(u.query).get("site") or [""])[0]
        if u.path == "/":
            self._send(200, HTML.read_bytes(), "text/html; charset=utf-8")
        elif u.path == "/api/siteler":
            self._json(200, _sites_payload())
        elif u.path == "/api/gsc-mulkler":
            self._json(200, gsc_properties())
        elif u.path == "/api/is":
            self._json(200, audit_status(key))
        elif u.path == "/api/rapor":
            self._json(200, latest_report(key))
        else:
            self._json(404, {"hata": "bulunamadı"})

    def do_POST(self):  # noqa: N802
        if not self._host_ok():
            return
        fn = POST_ROUTES.get(urlsplit(self.path).path)
        if not fn:
            return self._json(404, {"hata": "bulunamadı"})
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            return self._json(415, {"hata": "JSON bekleniyor"})
        try:
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            self._json(200, fn(data))
        except (ValueError, KeyError) as exc:
            self._json(400, {"hata": str(exc)})
        except Exception as exc:  # yerel araç: hatayı tarayıcıda göster, sunucu çalışmaya devam etsin
            self._json(500, {"hata": f"{type(exc).__name__}: {exc}"})

    def log_message(self, *a):
        pass


class _Server(ThreadingHTTPServer):
    # gsc_auth._CallbackServer ile aynı neden: Windows'ta SO_REUSEADDR kullanımdaki portu sessizce paylaştırır
    allow_reuse_address = os.name != "nt"
    daemon_threads = True


def serve(port: int = 8710, open_browser: bool = True) -> None:
    try:
        srv = _Server(("127.0.0.1", port), _Handler)
    except OSError as exc:
        raise SystemExit(f"127.0.0.1:{port} dinlenemedi ({exc}). Başka bir port deneyin: --port 8711") from None
    srv.allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    url = f"http://127.0.0.1:{port}/"
    print(f"seotools arayüzü: {url}  (durdurmak için Ctrl+C)", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
