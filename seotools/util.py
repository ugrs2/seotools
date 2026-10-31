"""Ortak yardımcılar."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlsplit, urlunsplit


def norm_url(url: str | None) -> str:
    """GSC ve crawl URL'lerini eşleştirmek için normalize eder.

    Şema ve host küçük harfe çevrilir, fragment atılır, varsayılan port silinir.
    Yol ve sorgu dizesi olduğu gibi kalır (büyük/küçük harf farkı ayrı URL demektir).
    """
    if not url:
        return ""
    try:
        p = urlsplit(url.strip())
    except ValueError:
        return url.strip()
    host = (p.hostname or "").lower()
    if p.port and not ((p.scheme == "http" and p.port == 80) or (p.scheme == "https" and p.port == 443)):
        host = f"{host}:{p.port}"
    path = p.path or "/"
    return urlunsplit((p.scheme.lower(), host, path, p.query, ""))


def short_id(*parts: str) -> str:
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:10]


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


def read_jsonl(path: Path) -> Iterable[dict]:
    if not path.exists():
        return
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)


def fmt_int(n: float | int | None) -> str:
    if n is None:
        return "-"
    return f"{int(round(n)):,}".replace(",", ".")


def fmt_pct(x: float | None, digits: int = 1) -> str:
    if x is None:
        return "-"
    return f"%{x * 100:.{digits}f}".replace(".", ",")


def parse_dt(value: str | None) -> datetime | None:
    """ISO 8601 tarihini ayrıştırır. Saat dilimi yoksa naive döner."""
    if not value or not isinstance(value, str):
        return None
    v = value.strip().replace("Z", "+00:00")
    for candidate in (v, v[:19], v[:10]):
        try:
            return datetime.fromisoformat(candidate)
        except ValueError:
            continue
    return None
