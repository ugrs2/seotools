"""Rapor üretimi: ozet.md, sorunlar.json ve kural bazında detay dosyaları."""
from __future__ import annotations

import json
from pathlib import Path

from .analyze import Context
from .config import REPORT_DIR
from .util import fmt_int, now_utc, read_json, write_json

ONEM_ETIKET = {"kritik": "🔴 Kritik", "yuksek": "🟠 Yüksek", "orta": "🟡 Orta", "dusuk": "⚪ Düşük"}
JSON_INSTANCE_CAP = 5000


def _safe(rule: str) -> str:
    return rule.replace(":", "_").replace("/", "_")


def _previous_run(site_dir: Path, current: str) -> Path | None:
    runs = sorted(p for p in site_dir.iterdir() if p.is_dir() and p.name < current) if site_dir.exists() else []
    for p in reversed(runs):
        if (p / "sorunlar.json").exists():
            return p
    return None


def _keys(groups: list[dict]) -> dict[str, set[str]]:
    out = {}
    for g in groups:
        out[g["kural"]] = {i.get("url") or json.dumps(i.get("kanit"), sort_keys=True, ensure_ascii=False)
                           for i in g["ornekler"]}
    return out


def diff(prev_groups: list[dict], groups: list[dict]) -> dict:
    a, b = _keys(prev_groups), _keys(groups)
    rows = []
    for rule in sorted(set(a) | set(b)):
        new = len(b.get(rule, set()) - a.get(rule, set()))
        solved = len(a.get(rule, set()) - b.get(rule, set()))
        if new or solved:
            rows.append({"kural": rule, "yeni": new, "cozulen": solved, "simdi": len(b.get(rule, set()))})
    return {"kurallar": rows}


def _gsc_totals(rows: dict[str, dict]) -> tuple[float, float]:
    return sum(r.get("clicks", 0) for r in rows.values()), sum(r.get("impressions", 0) for r in rows.values())


def _md_table(headers: list[str], rows: list[list]) -> str:
    def cell(v):
        return str(v if v is not None else "-").replace("|", "\\|").replace("\n", " ")
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(cell(c) for c in r) + " |" for r in rows]
    return "\n".join(lines)


def _kanit_str(k: dict, limit: int = 700) -> str:
    s = json.dumps(k, ensure_ascii=False)
    return s if len(s) <= limit else s[:limit] + "…"


def write(ctx: Context, groups: list[dict], run_info: dict) -> Path:
    site_dir = REPORT_DIR / ctx.site.key
    run_id = ctx.run_dir.name
    out = site_dir / run_id
    (out / "detay").mkdir(parents=True, exist_ok=True)

    prev = _previous_run(site_dir, run_id)
    changes = diff(read_json(prev / "sorunlar.json", {}).get("bulgular", []), groups) if prev else None

    capped = []
    for g in groups:
        g2 = dict(g)
        g2["ornek_toplam"] = len(g["ornekler"])
        g2["ornekler"] = g["ornekler"][:JSON_INSTANCE_CAP]
        capped.append(g2)
    write_json(out / "sorunlar.json", {
        "site": ctx.site.key, "url": ctx.site.url, "calistirma": run_id, "olusturuldu": now_utc().isoformat(),
        "veri_dizini": str(ctx.run_dir), "calisma_bilgisi": run_info, "degisim": changes, "bulgular": capped,
    })

    limit = int(ctx.site.t("rapor_ornek_limit"))
    for g in groups:
        _write_detail(out / "detay" / f"{_safe(g['kural'])}.md", g, limit)

    (out / "ozet.md").write_text(_summary_md(ctx, groups, run_info, changes, prev), encoding="utf-8")
    latest = site_dir / "SON.md"
    latest.write_text(f"Son rapor: [{run_id}]({run_id}/ozet.md)\n", encoding="utf-8")
    return out


def _write_detail(path: Path, g: dict, limit: int) -> None:
    lines = [f"# {g['baslik']}", "",
             f"- **Kural:** `{g['kural']}`  ·  **Önem:** {ONEM_ETIKET[g['onem']]}  ·  **Kategori:** {g['kategori']}",
             f"- **Etkilenen:** {fmt_int(g['etki']['adet'])} kayıt ({fmt_int(g['etki']['url_sayisi'])} URL) · {fmt_int(g['etki']['tiklama'])} tıklama · "
             f"{fmt_int(g['etki']['gosterim'])} gösterim (son dönem)", "",
             "## Neden önemli", g["neden"], "", "## Nasıl düzeltilir", g["oneri"], "",
             f"## Örnekler ({min(limit, len(g['ornekler']))} / {len(g['ornekler'])})", ""]
    rows = []
    for i in g["ornekler"][:limit]:
        m = i.get("gsc") or {}
        rows.append([i.get("url") or "(site geneli)", i.get("sayfa_turu", "-"), fmt_int(m.get("tiklama")),
                     fmt_int(m.get("gosterim")), m.get("pozisyon") or "-", _kanit_str(i.get("kanit") or {})])
    lines.append(_md_table(["URL", "Tür", "Tıklama", "Gösterim", "Poz.", "Kanıt"], rows))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _summary_md(ctx: Context, groups: list[dict], info: dict, changes: dict | None, prev: Path | None) -> str:
    s = ctx.crawl_summary.get("summary", {})
    L = [f"# SEO Denetimi — {ctx.site.key}", "",
         f"- **Site:** {ctx.site.url}", f"- **Çalıştırma:** {ctx.run_dir.name}",
         f"- **Veri dizini:** `{ctx.run_dir}`", ""]

    L += ["## Crawl", ""]
    if s:
        L.append(f"- Toplam URL: **{fmt_int(s.get('total'))}** (sınır: {fmt_int(ctx.crawl_summary.get('max_url'))})")
        L.append(f"- Durum kodları: {', '.join(f'{k}: {fmt_int(v)}' for k, v in sorted(s.get('byStatus', {}).items()))}")
        L.append(f"- İndekslenebilirlik: {', '.join(f'{k}: {fmt_int(v)}' for k, v in s.get('byIndexability', {}).items())}")
        L.append(f"- Ortalama yanıt süresi: {s.get('avgResponseTimeMs')} ms")
        if s.get("total", 0) >= ctx.crawl_summary.get("max_url", 10**12):
            L.append("- ⚠️ Crawl max URL sınırına ulaştı; site tamamen taranmamış olabilir.")
        site_info = ctx.crawl_summary.get("site") or {}
        if site_info.get("botBlocked"):
            L.append(f"- ⚠️ Bot koruması tespit edildi: {site_info['botBlocked']}")
    types: dict[str, int] = {}
    for u in ctx.pages:
        if ctx.pages[u].get("content_kind") == "html":
            t = ctx.page_type(u)
            types[t] = types.get(t, 0) + 1
    if types:
        L.append(f"- Sayfa türleri (HTML): {', '.join(f'{k}: {fmt_int(v)}' for k, v in sorted(types.items(), key=lambda kv: -kv[1]))}")
    L.append("")

    L += ["## Search Console", ""]
    if ctx.has_gsc:
        m = ctx.gsc_meta
        c_clk, c_imp = _gsc_totals(ctx.gsc_cur)
        p_clk, p_imp = _gsc_totals(ctx.gsc_prev)
        ch = lambda a, b: f" ({'+' if a >= b else ''}{round((a - b) / b * 100)}%)" if b else ""
        L.append(f"- Mülk: `{m['mulk']}` · Dönem: {m['simdi'][0]} → {m['simdi'][1]} (önceki: {m['onceki'][0]} → {m['onceki'][1]})")
        L.append(f"- Web arama (sayfa toplamı): **{fmt_int(c_clk)}** tıklama{ch(c_clk, p_clk)}, **{fmt_int(c_imp)}** gösterim{ch(c_imp, p_imp)}")
        d_clk, d_imp = _gsc_totals(ctx.gsc_discover)
        n_clk, n_imp = _gsc_totals(ctx.gsc_gnews)
        L.append(f"- Discover: {fmt_int(d_clk)} tıklama, {fmt_int(d_imp)} gösterim · Google News: {fmt_int(n_clk)} tıklama, {fmt_int(n_imp)} gösterim")
        ins = info.get("inceleme") or {}
        L.append(f"- URL Inspection: {fmt_int(len(ctx.inspection))} URL sonucu"
                 + (f" (bu çalıştırmada {ins.get('sorgulanan', 0)} sorgu, {ins.get('onbellekten', 0)} önbellekten)" if ins else ""))
        for e in ins.get("hatalar", [])[:3]:
            L.append(f"  - ⚠️ {e}")
        for w in m.get("uyarilar", []):
            L.append(f"- ⚠️ {w}")
    else:
        L.append("- GSC verisi yok (bağlantı kurulmamış veya `--gsc-yok` ile atlandı). GSC'ye dayalı kurallar çalışmadı.")
    L.append("")

    if changes:
        L += [f"## Önceki rapora göre değişim ({prev.name})", ""]
        rows = sorted(changes["kurallar"], key=lambda r: -(r["yeni"] + r["cozulen"]))[:25]
        L.append(_md_table(["Kural", "Yeni", "Çözülen", "Şimdi"], [[f"`{r['kural']}`", r["yeni"], r["cozulen"], r["simdi"]] for r in rows]) if rows else "Değişiklik yok.")
        L.append("")

    own = [g for g in groups if g.get("kaynak") != "freecrawl"]
    fc = [g for g in groups if g.get("kaynak") == "freecrawl"]
    L += ["## Öncelikli bulgular (crawl × GSC × haber kuralları)", ""]
    L.append(_md_table(["#", "Önem", "Bulgu", "Adet", "Tıklama", "Gösterim", "Detay"], [
        [i + 1, ONEM_ETIKET[g["onem"]], g["baslik"], fmt_int(g["etki"]["adet"]), fmt_int(g["etki"]["tiklama"]),
         fmt_int(g["etki"]["gosterim"]), f"[{g['kural']}](detay/{_safe(g['kural'])}.md)"]
        for i, g in enumerate(own)]) if own else "Bulgu yok.")
    L += ["", "## Teknik kontroller (FreeCrawl)", ""]
    L.append(_md_table(["Önem", "Kontrol", "URL", "Tıklama (etkilenen)", "Detay"], [
        [ONEM_ETIKET[g["onem"]], g["baslik"], fmt_int(g["etki"]["url_sayisi"]), fmt_int(g["etki"]["tiklama"]),
         f"[detay](detay/{_safe(g['kural'])}.md)"] for g in fc[:60]]) if fc else "Bulgu yok.")
    if len(fc) > 60:
        L.append(f"\n… ve {len(fc) - 60} kontrol daha (sorunlar.json).")
    L.append("")
    return "\n".join(L)
