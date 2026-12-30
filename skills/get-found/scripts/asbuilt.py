"""What crawlers get of a site, as it was written: robots.txt, sitemaps, headers, head tags, pictures and the whole markup.

audit.py saves it next to its report, and `reading.py show --code` prints it. A script finds the faults somebody has thought of;
a reader who sees the raw lines finds the others. Nothing is judged here (standard library only).
"""
from __future__ import annotations

import json
import re

ROOM = 9_000  # characters kept for each page
HEADERS = ("content-type", "content-language", "content-encoding", "cache-control", "expires", "last-modified", "etag", "vary", "x-robots-tag", "link", "refresh", "location", "retry-after", "content-disposition")
_IDLE_META = re.compile(r"name=[\"']?(?:theme-color|msapplication|csrf|format-detection|color-scheme|apple-|mobile-web-app|application-name|generator|p:domain|yandex-|facebook-domain|msvalidate|google-site-ver|next-)|property=[\"']?fb:|http-equiv=[\"']?(?:x-ua|origin-trial|x-dns)", re.I)
_LINKS = re.compile(r"rel=[\"']?[^\"'>]*(?:canonical|alternate|amphtml|icon|prev|next|preload|manifest|license|author|shortlink|sitemap|search)", re.I)


def _line(tag: str, most: int = 330) -> str:
    """One tag on one line. Long values such as srcset or a picture written into the page are cut."""
    tag = re.sub(r"\s+", " ", tag)
    tag = re.sub(r"(=[\"'])(data:[^\"']{40})[^\"']*", r"\1\2…", tag)
    tag = re.sub(r"(?<=\s)(srcset|sizes|style|class|integrity|nonce|imagesrcset|d|points)=([\"'])(.{60}).*?\2", r"\1=\2\3…\2", tag)
    return tag if len(tag) <= most else tag[:most - 1] + "…"


def _cut(v, depth: int = 0):
    if isinstance(v, dict):
        return {k: _cut(x, depth + 1) for k, x in v.items() if k != "@context"}
    if isinstance(v, list):
        return [_cut(x, depth + 1) for x in v[:8]] + ([f"… {len(v) - 8} more"] if len(v) > 8 else [])
    return v[:159] + "…" if isinstance(v, str) and len(v) > 160 else v


def page_lines(html: str, headers: dict, objs: list, status: int = 200) -> list[str]:
    """The technical side of one page, one thing per line."""
    out = [f"answer {status}; " + "; ".join(f"{k}: {str(headers[k])[:160]}" for k in HEADERS if headers.get(k))]
    bare = re.sub(r"<!--.*?-->|<(script|style)\b[^>]*>(?!\s*</)(?:.*?)</\1\s*>", lambda m: m.group(0)[:m.group(0).find(">") + 1] if m.group(1) and m.group(1).lower() == "script" else "", html[:1_500_000], flags=re.S | re.I)
    seen = set()
    for m in re.finditer(r"<(html|base|meta|link|img|image|iframe|video|audio|source|embed|object|script|form)\b(?:[^>\"']|\"[^\"]*\"|'[^']*')*>", bare, re.I):
        tag, name = m.group(0), m.group(1).lower()
        if name == "meta" and (_IDLE_META.search(tag) or not re.search(r"content|charset", tag, re.I)) or name == "link" and not _LINKS.search(tag) or name == "script" and not re.search(r"\bsrc\s*=", tag, re.I):
            continue
        line = _line(tag)
        if line not in seen:
            seen.add(line)
            out.append(line)
    order = {"meta": 0, "link": 0, "html": 0, "base": 0}
    first, rest = [out[0]], out[1:]
    kind = lambda x: re.match(r"<(\w+)", x).group(1).lower()  # noqa: E731
    first += [x for x in rest if kind(x) in order]
    count: dict = {}
    for x in (x for x in rest if kind(x) not in order):
        count[kind(x)] = count.get(kind(x), 0) + 1
        if count[kind(x)] <= {"img": 14, "script": 14, "source": 6}.get(kind(x), 5):
            first.append(x)
    first += [f"({n - {'img': 14, 'script': 14, 'source': 6}.get(k, 5)} more <{k}>)" for k, n in count.items() if n > {"img": 14, "script": 14, "source": 6}.get(k, 5)]
    marks = []
    for o in objs:
        for n in o["@graph"] if isinstance(o, dict) and isinstance(o.get("@graph"), list) else [o]:
            if isinstance(n, dict):
                s = json.dumps(_cut(n), ensure_ascii=False)
                marks.append("markup: " + (s if len(s) <= 3000 else s[:2999] + "…"))
    size, kept = 0, []
    for x in marks + first:  # the markup matters most when there is too much
        size += len(x)
        if size > ROOM:
            kept.append("… (more left out)")
            break
        kept.append(x)
    return [x for x in kept if not x.startswith("markup: ")] + [x for x in kept if x.startswith("markup: ")]


def sitemap_lines(entries: list, most: int = 14) -> list[str]:
    """The first entries of a sitemap, and the first few that carry pictures, films, news or languages."""
    def text(e) -> str:
        if not isinstance(e.tag, str):
            return ""
        space, _, name = e.tag.rpartition("}")
        name = next((p + ":" for p in ("image", "video", "news", "xhtml") if p in space), "") + name
        inside = (e.text or "").strip()[:200] + "".join(text(c) for c in e)
        return f"<{name}" + "".join(f' {k.rpartition("}")[2]}="{v[:160]}"' for k, v in e.attrib.items()) + f">{inside}</{name}>"
    rich = [e for e in entries if any(len(c) or c.attrib for c in e)]
    pick = list(dict.fromkeys(entries[:most] + rich[:6]))
    return ["".join(text(c) for c in e)[:600] for e in pick] + ([f"({len(entries) - len(pick)} more entries)"] if len(entries) > len(pick) else [])
