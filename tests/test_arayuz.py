"""Arayüzün URL gruplama, önizleme ve siteler.yaml yazma mantığı."""
import tempfile
import unittest
from pathlib import Path

import yaml

from seotools import arayuz

B = "https://www.haber.test"


class Gruplama(unittest.TestCase):
    def _gruplar(self, urls):
        return {g["kalip"]: g for g in arayuz.group_urls(urls)}

    def test_kaliplar_ve_oneriler(self):
        g = self._gruplar([
            f"{B}/", f"{B}/gundem/istanbulda-yagmur-123456", f"{B}/ekonomi/faiz-karari-123457",
            f"{B}/kategori/gundem", f"{B}/kategori/ekonomi", f"{B}/etiket/istanbul",
            f"{B}/yazar/ayse-yilmaz", f"{B}/yazar/ayse-yilmaz/kose-yazisi-123458", f"{B}/galeri/foto-tur-123459",
            f"{B}/iletisim",
        ])
        self.assertEqual(g["/"]["onerilen"], "anasayfa")
        self.assertEqual(g["/kategori/{slug}"]["adet"], 2)
        self.assertEqual(g["/kategori/{slug}"]["onerilen"], "kategori")
        self.assertEqual(g["/etiket/{slug}"]["onerilen"], "etiket")
        self.assertEqual(g["/yazar/{slug}"]["onerilen"], "yazar")
        # Yazarın köşe yazısı yazar sayfası değil, makaledir; galeri detayı galeridir
        self.assertEqual(g["/yazar/{slug}/{slug}-{id}"]["onerilen"], "makale")
        self.assertEqual(g["/galeri/{slug}-{id}"]["onerilen"], "galeri")
        self.assertEqual(g["/gundem/{slug}-{id}"]["onerilen"], "makale")
        self.assertEqual(g["/{kelime}"]["onerilen"], "")

    def test_cok_bolum_birlesir_bilinenler_ayri_kalir(self):
        bolumler = ["gundem", "ekonomi", "spor", "dunya", "saglik", "magazin"]
        urls = [f"{B}/{b}/olay-{100000 + i}" for i, b in enumerate(bolumler)] + [f"{B}/galeri/foto-200000"]
        g = self._gruplar(urls)
        self.assertEqual(g["/{bölüm}/{slug}-{id}"]["adet"], 6)
        self.assertIn("/galeri/{slug}-{id}", g)

    def test_regex_kendi_ornegini_yakalar(self):
        urls = [f"{B}/", f"{B}/haber/olay-123456.html", f"{B}/2026/10/31/olay", f"{B}/kategori/gundem/"]
        for grp in arayuz.group_urls(urls):
            p = arayuz.preview(grp["ornekler"], {"x": grp["regex"]})
            self.assertEqual(set(p["turler"]), {"x"}, grp)


class Onizleme(unittest.TestCase):
    def test_sira_ve_hatali_regex(self):
        urls = [f"{B}/", f"{B}/haber/olay-123456", f"{B}/gundem", f"{B}/iletisim"]
        p = arayuz.preview(urls, {"makale": r"-\d{5,}$", "kategori": r"^/[^/]+/?$", "etiket": "("},
                           {"g": f"{B}/gundem"})
        self.assertEqual(p["turler"]["anasayfa"]["adet"], 1)
        self.assertEqual(p["turler"]["makale"]["adet"], 1)
        self.assertEqual(p["turler"]["kategori"]["adet"], 2)
        self.assertIn("etiket", p["hatalar"])
        self.assertEqual(p["gruplar"], {"g": "kategori"})


class Kaydetme(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "siteler.yaml"
        self.path.write_text(yaml.safe_dump({"esikler": {"min_gosterim_ctr": 500}, "siteler": {
            "a": {"url": "https://a.test/", "crawl": {"max_url": 10, "dahil": ["/haber/"]}, "esikler": {"x": 1}}}}),
            encoding="utf-8")

    def tearDown(self):
        self.dir.cleanup()

    def _form(self, **kw):
        d = {"url": "https://b.test", "gsc_mulk": "sc-domain:b.test",
             "crawl": {"max_url": "2000", "derinlik": "6", "eszamanli": "8", "rps": "2.5", "haric": ["/arama", ""]},
             "sayfa_turleri": {"makale": r"-\d{6}$", "etiket": ""}}
        d.update(kw)
        return d

    def test_yeni_site_ve_korunan_alanlar(self):
        arayuz.save_site("b", self._form(), path=self.path)
        arayuz.save_site("a2", self._form(url="https://a.test/"), old_key="a", path=self.path)
        raw = arayuz.load_raw(self.path)
        self.assertEqual(list(raw["siteler"]), ["a2", "b"])  # yeniden adlandırılan site yerinde kalır
        self.assertEqual(raw["esikler"], {"min_gosterim_ctr": 500})
        a2 = raw["siteler"]["a2"]
        self.assertEqual(a2["crawl"]["dahil"], ["/haber/"])  # arayüzde olmayan alanlar korunur
        self.assertEqual(a2["esikler"], {"x": 1})
        b = raw["siteler"]["b"]
        self.assertEqual(b["url"], "https://b.test/")
        self.assertEqual(b["crawl"]["rps"], 2.5)
        self.assertEqual(b["crawl"]["haric"], ["/arama"])
        self.assertEqual(b["sayfa_turleri"], {"makale": r"-\d{6}$"})
        self.assertTrue(self.path.with_name("siteler.yaml.bak").exists())

    def test_dogrulama(self):
        for key, form, hata in [
            ("B Site", self._form(), "Kısa ad"),
            ("a", self._form(), "zaten var"),
            ("c", self._form(url="www.c.test"), "URL"),
            ("c", self._form(gsc_mulk="c.test"), "GSC"),
            ("c", self._form(sayfa_turleri={"makale": "("}), "regex"),
            ("c", self._form(crawl={"max_url": "0", "derinlik": "1", "eszamanli": "1", "rps": "1"}), "max_url"),
        ]:
            with self.subTest(hata=hata), self.assertRaisesRegex(ValueError, hata):
                arayuz.save_site(key, form, path=self.path)

    def test_sil(self):
        arayuz.delete_site("a", path=self.path)
        self.assertEqual(arayuz.load_raw(self.path)["siteler"], {})


if __name__ == "__main__":
    unittest.main()
