"""FreeCrawl CLI ile crawl ve dışa aktarma."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .config import FREECRAWL_DIR, ROOT, Site

CLI = FREECRAWL_DIR / "apps" / "cli" / "dist" / "index.js"
EXPORTER = ROOT / "tools" / "freecrawl_export.mjs"


KURULUM = ("powershell -ExecutionPolicy Bypass -File scripts\\kurulum.ps1" if os.name == "nt"
           else "bash scripts/kurulum.sh")


def _check() -> None:
    if not shutil.which("node"):
        raise SystemExit(f"Node.js bulunamadı (22.19+ gerekli). Kurulum: `{KURULUM}`. Node yeni kurulduysa "
                         "terminali / Claude Code'u yeniden açın.")
    if not CLI.exists():
        raise SystemExit(f"FreeCrawl CLI derlenmemiş: {CLI}\nÖnce `{KURULUM}` çalıştırın.")


def _env() -> dict[str, str]:
    env = dict(os.environ)
    env.setdefault("NODE_NO_WARNINGS", "1")
    # Kurumsal proxy / özel CA varsa Node'un da görmesi için
    for var in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE"):
        if os.environ.get(var) and "NODE_EXTRA_CA_CERTS" not in env:
            env["NODE_EXTRA_CA_CERTS"] = os.environ[var]
    return env


def _common_args(site: Site, db: Path) -> list[str]:
    c = site.crawl
    args = ["--db", str(db), "--json"]
    if c.get("derinlik") is not None:
        args += ["--depth", str(c["derinlik"])]
    if c.get("eszamanli") is not None:
        args += ["--concurrency", str(c["eszamanli"])]
    if c.get("rps") is not None:
        args += ["--rps", str(c["rps"])]
    if c.get("user_agent"):
        args += ["--user-agent", c["user_agent"]]
    if c.get("adaptif_hiz", True):
        args.append("--adaptive-speed")
    if c.get("robots_yoksay"):
        args.append("--no-robots")
    for h in c.get("basliklar", []) or []:
        args += ["--header", h]
    if c.get("freecrawl_config"):
        args += ["--config", str((ROOT / c["freecrawl_config"]).resolve())]
    return args


def _run(cmd: list[str], log: Path) -> dict:
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("w", encoding="utf-8") as err:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=err, text=True, encoding="utf-8", errors="replace",
                              env=_env())
    # CLI 4xx/5xx bulunduğunda da sıfırdan farklı çıkış kodu verir (CI için);
    # bu bizim için hata değil, JSON özetine bakıyoruz.
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        tail = log.read_text(encoding="utf-8")[-2000:]
        raise SystemExit(f"FreeCrawl beklenmeyen çıktı verdi (kod {proc.returncode}). Log: {log}\n{tail}")


def crawl_site(site: Site, run_dir: Path) -> dict:
    """Spider modunda siteyi tarar → run_dir/crawl.seoproject."""
    _check()
    db = run_dir / "crawl.seoproject"
    c = site.crawl
    cmd = ["node", str(CLI), site.url, *_common_args(site, db)]
    cmd += ["--max", str(c.get("max_url", 20000))]
    for rx in c.get("dahil", []) or []:
        cmd += ["--include", rx]
    for rx in c.get("haric", []) or []:
        cmd += ["--exclude", rx]
    summary = _run(cmd, run_dir / "logs" / "crawl.log")
    summary["max_url"] = c.get("max_url", 20000)
    return summary


def crawl_list(site: Site, urls: list[str], run_dir: Path, name: str) -> dict | None:
    """Liste modunda verilen URL'leri (link takibi olmadan) çeker."""
    if not urls:
        return None
    _check()
    lst = run_dir / f"{name}.txt"
    lst.write_text("\n".join(urls) + "\n", encoding="utf-8")
    db = run_dir / f"{name}.seoproject"
    cmd = ["node", str(CLI), "--list", str(lst), *_common_args(site, db), "--max", str(len(urls) + 10)]
    return _run(cmd, run_dir / "logs" / f"{name}.log")


def export(db: Path, out_dir: Path) -> dict:
    """tools/freecrawl_export.mjs ile sorun listesi + head verisini çıkarır."""
    _check()
    out_dir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["node", str(EXPORTER), str(FREECRAWL_DIR), str(db), str(out_dir)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", env=_env(),
    )
    if proc.returncode != 0:
        raise SystemExit(f"Dışa aktarma başarısız: {proc.stderr[-2000:]}")
    if proc.stderr.strip():
        print(proc.stderr.strip()[-2000:], file=sys.stderr)
    return json.loads(proc.stdout.strip().splitlines()[-1])
