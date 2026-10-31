"""Birim testleri: python -m unittest discover -s tests"""
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from seotools import analyze
from seotools.config import Site
from seotools.news import parse_head
from seotools.util import norm_url


def _head(url, robots="index, follow", ld=None, published_meta=None):
    metas = [f'<meta name="robots" content="{robots}">', '<meta property="og:type" content="article">']
    if published_meta:
        metas.append(f'<meta property="article:published_time" content="{published_meta}">')
    return {"url": url, "metas": metas, "links": [], "jsonld": ld or [], "times": []}


def _row(url, **kw):
    base = {"url": url, "content_kind": "html", "status_code": 200, "indexability": "indexable",
            "og_image": "https://x/img.jpg", "og_image_width": 1600, "inlinks": 5, "word_count": 400}
    base.update(kw)
    return base


SITE = Site(key="t", url="https://haber.test/", page_types={"makale": r"-\d{5,}$"})


def _ctx(rows, heads=None, **kw):
    ctx = analyze.Context(site=SITE, run_dir=Path("/tmp"))
    ctx.pages = {norm_url(r["url"]): r for r in rows}
    ctx.heads = {norm_url(h["url"]): parse_head(h) for h in (heads or [])}
    for k, v in kw.items():
        setattr(ctx, k, v)
    return ctx


def _rules(groups):
    return {g["kural"]: g for g in groups}


class HaberKurallari(unittest.TestCase):
    def test_newsarticle_ayristirma_graph(self):
        ld = ['{"@context":"https://schema.org","@graph":[{"@type":"WebPage"},{"@type":"NewsArticle",'
              '"headline":"Başlık","datePublished":"2026-10-30T10:00:00+03:00","author":{"@type":"Person","name":"Ayşe"},'
              '"image":{"@type":"ImageObject","url":"https://x/a.jpg","width":1200}}]}']
        h = parse_head(_head("https://haber.test/a-12345", ld=ld, robots="index, max-image-preview:large"))
        self.assertEqual(h["article"]["headline"], "Başlık")
        self.assertEqual(h["article"]["author_name"], "Ayşe")
        self.assertIsNone(h["article"]["author_url"])
        self.assertTrue(h["max_image_preview_large"])

    def test_bozuk_json_ld_sayilir(self):
        h = parse_head(_head("https://haber.test/a-12345", ld=['{"@type": "NewsArticle", ']))
        self.assertEqual(h["ld_parse_errors"], 1)
        self.assertIsNone(h["article"])

    def test_haber_kurallari(self):
        u1, u2 = "https://haber.test/olay-12345", "https://haber.test/olay-67890"
        ld_ok = ['{"@type":"NewsArticle","headline":"H","datePublished":"2026-10-30T10:00:00",'
                 '"dateModified":"2026-10-29T10:00:00+03:00","author":{"name":"A"},"image":"https://x/i.jpg"}']
        ctx = _ctx([_row(u1, og_image_width=800), _row(u2)],
                   [_head(u1, ld=ld_ok), _head(u2, robots="index, max-image-preview:large")])
        r = _rules(analyze.run(ctx))
        self.assertIn("makale_schema_yok", r)                 # u2'de şema yok
        self.assertIn("max_image_preview_yok", r)             # u1'de yok
        self.assertIn("buyuk_gorsel_yok", r)                  # u1 800px
        self.assertIn("yazar_url_yok", r)
        tarih = r["makale_tarih_sorunu"]["ornekler"][0]["kanit"]["sorunlar"]
        self.assertIn("datePublished saat dilimi içermiyor", tarih)

    def test_haber_sitemap(self):
        u = "https://haber.test/olay-12345"
        old = (datetime.now(timezone.utc) - timedelta(hours=72)).isoformat()
        sm = {"haber_sitemaplari": ["https://haber.test/sitemap-news.xml"], "dogrulama": [{
            "url": "https://haber.test/sitemap-news.xml", "http": 200, "hata": None, "url_sayisi": 1200,
            "eski": [{"url": u, "tarih": old, "saat": 72}], "alan_eksik": [], "tarih_hatali": [], "gelecek_tarih": [],
            "urls": [u]}]}
        ctx = _ctx([_row(u, status_code=404, indexability="non-indexable:client-error")], news_sm=sm)
        r = _rules(analyze.run(ctx))
        for k in ("haber_sitemap_eski_icerik", "haber_sitemap_fazla_url", "haber_sitemap_sorunlu_url"):
            self.assertIn(k, r)


class GscKurallari(unittest.TestCase):
    def setUp(self):
        self.meta = {"mulk": "sc-domain:haber.test", "simdi": ["a", "b"], "onceki": ["c", "d"], "uyarilar": []}

    def test_hata_veren_ve_noindex(self):
        a, b = "https://haber.test/eski-11111", "https://haber.test/kategori/spor"
        ctx = _ctx([_row(a, status_code=404, indexability="non-indexable:client-error"),
                    _row(b, indexability="non-indexable:noindex")],
                   gsc_meta=self.meta,
                   gsc_cur={a: {"clicks": 5, "impressions": 100, "ctr": .05, "position": 4},
                            b: {"clicks": 0, "impressions": 40, "ctr": 0, "position": 30}})
        r = _rules(analyze.run(ctx))
        self.assertEqual(r["hata_veren_trafikli_sayfa"]["ornekler"][0]["url"], a)
        self.assertIn("noindex_gosterim_alan", r)

    def test_makale_dogal_dususu_raporlanmaz(self):
        a, k = "https://haber.test/olay-12345", "https://haber.test/kategori/spor"
        ctx = _ctx([_row(a), _row(k)], gsc_meta=self.meta,
                   gsc_cur={a: {"clicks": 10, "impressions": 500, "ctr": .02, "position": 8},
                            k: {"clicks": 10, "impressions": 500, "ctr": .02, "position": 8}},
                   gsc_prev={a: {"clicks": 900}, k: {"clicks": 900}})
        urls = [i["url"] for i in _rules(analyze.run(ctx))["trafik_dususu"]["ornekler"]]
        self.assertEqual(urls, [k])

    def test_yamyamlik_sadece_haberler_arasi_atlanir(self):
        a, b, k = "https://haber.test/x-11111", "https://haber.test/y-22222", "https://haber.test/etiket/x"
        pq = [{"page": a, "query": "q1", "clicks": 1, "impressions": 500, "ctr": 0, "position": 5},
              {"page": b, "query": "q1", "clicks": 1, "impressions": 400, "ctr": 0, "position": 6},
              {"page": a, "query": "q2", "clicks": 1, "impressions": 500, "ctr": 0, "position": 5},
              {"page": k, "query": "q2", "clicks": 1, "impressions": 400, "ctr": 0, "position": 6}]
        ctx = _ctx([_row(a), _row(b), _row(k)], gsc_meta=self.meta, gsc_pq=pq)
        r = _rules(analyze.run(ctx))
        sorgular = [i["kanit"]["sorgu"] for i in r["yamyamlik"]["ornekler"]]
        self.assertEqual(sorgular, ["q2"])



class HaberSitemap(unittest.TestCase):
    def test_dogrulama(self):
        from seotools import sitemaps
        now = datetime.now(timezone.utc)
        fresh = (now - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%S+00:00")
        old = (now - timedelta(hours=80)).strftime("%Y-%m-%dT%H:%M:%S+00:00")
        xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">
 <url><loc>https://haber.test/a-11111</loc><news:news><news:publication><news:name>Haber</news:name>
  <news:language>tr</news:language></news:publication><news:publication_date>{fresh}</news:publication_date>
  <news:title>A</news:title></news:news></url>
 <url><loc>https://haber.test/b-22222</loc><news:news><news:publication><news:name>Haber</news:name>
  <news:language>tr</news:language></news:publication><news:publication_date>{old}</news:publication_date>
  </news:news></url>
 <url><loc>https://haber.test/c-33333</loc><news:news><news:publication><news:name>Haber</news:name>
  <news:language>tr</news:language></news:publication><news:publication_date>2026-10-31T10:00:00</news:publication_date>
  <news:title>C</news:title></news:news></url>
</urlset>""".encode()
        orig = sitemaps._get
        sitemaps._get = lambda url: (200, xml, "")
        try:
            r = sitemaps.validate_news_sitemap("https://haber.test/sitemap-news.xml", 48)
        finally:
            sitemaps._get = orig
        self.assertEqual(r["url_sayisi"], 3)
        self.assertEqual([e["url"] for e in r["eski"]], ["https://haber.test/b-22222"])
        self.assertEqual(r["alan_eksik"][0]["eksik"], ["news:title"])
        self.assertEqual(r["tarih_hatali"][0]["not"], "saat dilimi yok")


class OAuth(unittest.TestCase):
    def test_baslat_bitir_state_kontrolu(self):
        import os, tempfile
        from seotools import gsc_auth
        with tempfile.TemporaryDirectory() as d:
            gsc_auth.PENDING_FILE = Path(d) / "p.json"
            os.environ["GSC_CLIENT_ID"], os.environ["GSC_CLIENT_SECRET"] = "cid", "sec"
            try:
                url = gsc_auth.start_login()
                self.assertIn("code_challenge_method=S256", url)
                self.assertIn("access_type=offline", url)
                with self.assertRaises(SystemExit):
                    gsc_auth.finish_login("http://127.0.0.1:8765/?state=YANLIS&code=x")
            finally:
                del os.environ["GSC_CLIENT_ID"], os.environ["GSC_CLIENT_SECRET"]


if __name__ == "__main__":
    unittest.main()
