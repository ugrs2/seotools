"""Haber sitelerine özel sayfa verisi: meta etiketleri ve JSON-LD (NewsArticle) ayrıştırma."""
from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from .util import norm_url, read_jsonl

ARTICLE_TYPES = {"NewsArticle", "Article", "ReportageNewsArticle", "AnalysisNewsArticle", "OpinionNewsArticle",
                 "BackgroundNewsArticle", "ReviewNewsArticle", "BlogPosting", "LiveBlogPosting"}


class _TagAttrs(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.attrs: dict[str, str] = {}

    def handle_starttag(self, tag, attrs):
        self.attrs = {k.lower(): (v or "") for k, v in attrs}

    handle_startendtag = handle_starttag


def tag_attrs(tag_html: str) -> dict[str, str]:
    p = _TagAttrs()
    try:
        p.feed(tag_html)
    except Exception:  # bozuk HTML
        return {}
    return p.attrs


def _types(node: dict) -> set[str]:
    t = node.get("@type")
    if isinstance(t, list):
        return {str(x) for x in t}
    return {str(t)} if t else set()


def _walk(obj: Any):
    if isinstance(obj, list):
        for x in obj:
            yield from _walk(x)
    elif isinstance(obj, dict):
        yield obj
        if "@graph" in obj:
            yield from _walk(obj["@graph"])


def _first(v: Any) -> Any:
    return v[0] if isinstance(v, list) and v else v


def _name(v: Any) -> str | None:
    v = _first(v)
    if isinstance(v, dict):
        return v.get("name")
    return v if isinstance(v, str) else None


def _image(v: Any) -> dict:
    v = _first(v)
    if isinstance(v, str):
        return {"url": v}
    if isinstance(v, dict):
        return {"url": v.get("url") or v.get("contentUrl"), "width": v.get("width"), "height": v.get("height")}
    return {}


def _clean_json(raw: str) -> Any:
    raw = raw.strip()
    raw = re.sub(r"^<!--|-->$", "", raw).strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        # Kaçışsız satır sonu / tab gibi sık görülen hatalar
        try:
            return json.loads(re.sub(r"[\x00-\x1f]", " ", raw))
        except json.JSONDecodeError:
            return None


def parse_head(rec: dict) -> dict:
    metas: dict[str, str] = {}
    for m in rec.get("metas", []):
        a = tag_attrs(m)
        key = (a.get("name") or a.get("property") or a.get("http-equiv") or a.get("itemprop") or "").lower()
        if key and key not in metas:
            metas[key] = a.get("content", "")
    robots = ",".join(filter(None, [metas.get("robots", ""), metas.get("googlebot", "")])).lower()

    ld_types: set[str] = set()
    ld_errors = 0
    article: dict | None = None
    for raw in rec.get("jsonld", []):
        data = _clean_json(raw)
        if data is None:
            ld_errors += 1
            continue
        for node in _walk(data):
            ts = _types(node)
            ld_types |= ts
            if article is None and ts & ARTICLE_TYPES:
                article = node

    art: dict[str, Any] | None = None
    if article is not None:
        author = _first(article.get("author"))
        publisher = _first(article.get("publisher"))
        art = {
            "type": sorted(_types(article) & ARTICLE_TYPES),
            "headline": article.get("headline"),
            "datePublished": article.get("datePublished"),
            "dateModified": article.get("dateModified"),
            "author_name": _name(author),
            "author_url": author.get("url") if isinstance(author, dict) else None,
            "author_type": (sorted(_types(author)) or [None])[0] if isinstance(author, dict) else None,
            "image": _image(article.get("image")),
            "publisher_name": _name(publisher),
            "publisher_logo": _image(publisher.get("logo")).get("url") if isinstance(publisher, dict) else None,
            "mainEntityOfPage": bool(article.get("mainEntityOfPage")),
        }
    amp = None
    for l in rec.get("links", []):
        a = tag_attrs(l)
        if "amphtml" in a.get("rel", "").lower():
            amp = a.get("href")
    return {
        "url": rec["url"],
        "robots": robots,
        "max_image_preview_large": "max-image-preview:large" in robots.replace(" ", ""),
        "og_image": metas.get("og:image"),
        "og_type": metas.get("og:type"),
        "published_meta": metas.get("article:published_time") or metas.get("pubdate") or metas.get("publish-date"),
        "modified_meta": metas.get("article:modified_time") or metas.get("og:updated_time"),
        "news_keywords": metas.get("news_keywords"),
        "ld_types": sorted(ld_types),
        "ld_parse_errors": ld_errors,
        "article": art,
        "amphtml": amp,
        "times": rec.get("times", []),
    }


def load_heads(path: Path) -> dict[str, dict]:
    return {norm_url(r["url"]): parse_head(r) for r in read_jsonl(path)}
