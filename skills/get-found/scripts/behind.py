"""What a page's scripts, styles and comments do to it, for audit.py: read from their source, nothing is run (standard library only).

Every code names its source in checks.SOURCES. Each rule was read on 2026-12-30.
"""
from __future__ import annotations

import concurrent.futures as cf
import re

import scripted
from spam import JUNK
from _common import PageParser, asset, fetch, normalize_url, path_of, same_site, split_url, time_left, words

HASH_PAGE = re.compile(r"^#!?(?:page|p|seite|pagina|pg|paged)(?:=|/|-)?\d+$|^#(?:video|clip|film|v)=[\w-]+$", re.I)  # routes such as #/products are found in basics.py


def page_checks(url: str, p: PageParser, iss) -> dict:
    """What one page's HTML shows. Returns what site_checks needs to look at its scripts."""
    about = " ".join([p.title or "", *(t for _, t in p.headings)])
    # someone who writes "I get calls that sell seo services, I report them" is no spammer
    linked = [a["text"] for a in p.anchor_info if a["comment"]]
    spam = [t for t in p.comment_parts if JUNK.search(t) and (any(t in x or x.strip() and x.strip() in t for x in linked) or re.search(r"https?://|www\.|\b\w+\.(?:com|net|xyz|top|online|shop)\b", t) or not re.search(r"\b(?:I|we|me|my|ich|je|yo|report|spam|scam|calls?|mails?)\b", t))]
    if len(spam) >= 2 and not JUNK.search(about):
        iss.add("crawlability", "warn", "comment-spam", f"Spam stands in the visitors' comments: '{spam[0][:80]}' and {len(spam) - 1} more. Google's spam policies name this, and it can cost the whole site its place: delete these comments and approve new ones before they show", url)
    if p.too_wide and re.search(r"width\s*=\s*device-width", p.meta("viewport") or "", re.I):
        tag, wide = p.too_wide[0]
        iss.add("page-experience", "warn", "wider-than-phone", f"A <{tag}> is fixed at {wide} pixels, so on a phone the whole page moves sideways. Put it in a box with overflow-x: auto, or let its width follow the screen (max-width: 100%)", url)
    paged = [h for h in p.anchors if HASH_PAGE.match(h.strip()) and h.strip()[1:] not in p.ids]
    tabs = sorted({h for h in p.anchors if re.fullmatch(r"#[A-Za-z][\w-]*", h) and h[1:] not in p.ids and not re.search(r"top|main|content|footer|header|nav|menu|skip|search|cart|basket|login|account|modal|popup|cookie|consent|filter|close|open|toggle|results", h, re.I)})
    return {"hash": sorted(set(paged)), "js": [s for s in p.inline_scripts if len(s) < 200_000][:40], "tabs": tabs, "head": sorted({normalize_url(s, url) for s in p.head_scripts} - {None}),
            "styles": sorted({normalize_url(l["href"], url) for l in p.links if "stylesheet" in l.get("rel", "").lower() and "alternate" not in l.get("rel", "").lower() and l.get("href") and "disabled" not in l and "print" not in l.get("media", "")} - {None})}


def site_checks(root: str, html_pages: dict, robots, issues) -> None:
    """Follows the site's own script files."""
    scripts = {u: [s for s in ((p.get("_checks") or {}).get("scripts") or [])[:8] if same_site(s, root) and (robots is None or robots.allowed("Googlebot", s)[0])] for u, p in html_pages.items()}
    paged = []
    for u, p in html_pages.items():
        f = p.get("_behind") or {}
        code = f.get("js", []) + [asset(s, scripted.SMALL) for s in scripts[u]]
        reads = [js for js in code if re.search(r"hashchange|location\.hash|\.hash\b", js)]
        brings = any(re.search(r"\.hash\b", js) and scripted.FETCHES.search(js) and scripted.WRITES.search(js) for js in reads)
        if f.get("hash") and any(scripted.FETCHES.search(js) or re.search(r"\.src\s*=", js) or scripted.WRITES.search(js) for js in reads):
            paged.append((u, f["hash"]))
        elif brings and len(f.get("tabs", [])) >= 2:
            paged.append((u, f["tabs"]))
        if p.get("noindex"):
            continue
        # the text people are after may be missing from the HTML; a page that has its list anyway only adds a map or a distance
        waits = next((w for w in map(scripted.asks_for_place, code) if w), "")
        if waits:
            says = " ".join([p.get("title") or "", path_of(u), *(p.get("_text_parts") or [])[:12]])
            bare = waits == "text" or (p.get("_seen") or {}).get("empty_list")
            finder = re.search(r"\b(?:near (?:you|me)|find (?:a|your|our)|store finder|(?:our|all) (?:shops|stores|branches|locations)|filial|standorte|tiendas|magasins|negozi)\b", says, re.I)
            issues.add("crawlability", "warn" if bare or finder else "info", "content-needs-location", "A script brings in content only after the visitor has shared a location. Googlebot always refuses that request, so it never sees this part" + (": put the full list in the HTML, and use the location only to sort it" if bare or finder else ". Fine for a distance or the weather; if it is a list people search for, put it in the HTML"), u)
    scripted.site_checks(root, html_pages, robots, issues)
    if paged:
        u, marks = paged[0]
        issues.add("crawlability", "warn", "content-behind-hash", f"{len(paged)} pages change their content by an address after #, e.g. {marks[0]} on {path_of(u)}: to Google that is all one address, so what comes after the first part can't be found. Use real addresses such as ?page=2", u)
    slow_scripts(html_pages, issues)
    uncompressed(html_pages, issues)


def slow_scripts(html_pages: dict, issues) -> None:
    """Scripts without async or defer, and stylesheets, hold up the whole page. A slow one is asked for again, alone, so that a busy line or a slow moment doesn't count."""
    on, kind = {}, {}
    for u, p in html_pages.items():
        f = p.get("_behind") or {}
        for what, found in (("script", f.get("head", [])), ("style", f.get("styles", []))):
            for s in found:
                on.setdefault(s, []).append(u)
                kind[s] = what
    ask = sorted(on, key=lambda s: -len(on[s]))[:32]

    def seconds(s):
        r = fetch(s, timeout=8, retries=0, max_bytes=3_000_000)
        return (r.elapsed_ms / 1000 if r.ok or not r.status else 0), len(r.body) if r.ok else 0

    with cf.ThreadPoolExecutor(max_workers=6) as pool:
        first = dict(zip(ask, pool.map(seconds, ask)))
    for s in sorted((s for s in ask if first[s][0] >= 1.5), key=lambda s: -first[s][0])[:4]:
        took = min(first[s][0], seconds(s)[0], seconds(s)[0])
        if took >= 2:
            us = on[s]
            where = "stands above the text without async or defer" if kind[s] == "script" else "is a stylesheet that the page waits for"
            issues.add("page-experience", "warn", "script-holds-up-page" if kind[s] == "script" else "style-holds-up-page", f"{path_of(s) if same_site(s, us[0]) else s[:90]} {where} and takes {took:.1f} seconds to arrive: until then visitors see an empty page"
                       + (f" (on {len(us)} pages)" if len(us) > 1 else "") + (". Add defer, or load it at the end" if kind[s] == "script" else ". Serve it faster, or write the few rules for the first screen into the page and load the rest later"), us[0])
    heavy: dict = {}
    for u, p in html_pages.items():
        got = [s for s in (p.get("_behind") or {}).get("head", []) if first.get(s, (0, 0))[1] > 0]
        if sum(first[s][1] for s in got) > 300_000:
            heavy[u] = got
    if heavy:
        u, got = next(iter(heavy.items()))
        big = max(got, key=lambda s: first[s][1])
        issues.add("page-experience", "info", "script-heavy-head", f"{sum(first[s][1] for s in got) // 1024} KB of scripts load above the text without async or defer (the largest: {path_of(big)}): phones must read all of it before they show anything" + (f" (on {len(heavy)} pages)" if len(heavy) > 1 else "") + ". Add defer", u)
    many = {u: n for u, p in html_pages.items() if (n := len((p.get("_behind") or {}).get("styles", []))) > 10}
    if many:
        u = max(many, key=many.get)
        issues.add("page-experience", "info", "many-stylesheets", f"{many[u]} stylesheets must arrive before the page shows anything (on {len(many)} page{'s' * (len(many) > 1)}): join them, or load what the first screen doesn't need later", u)


def uncompressed(html_pages: dict, issues) -> None:
    """Pages sent without gzip or brotli. A server on this computer is a preview and says nothing about the real one."""
    big = sorted((u for u, p in html_pages.items() if p.get("html_bytes", 0) > 60_000 and not re.search(r"^(?:localhost|127\.|\[?::1)|\.(?:localhost|test)$", split_url(u).hostname or "")), key=lambda u: -html_pages[u]["html_bytes"])
    for u in big[:1]:
        r = fetch(u, headers={"Accept-Encoding": "gzip, br, zstd"}, timeout=10, retries=0, max_bytes=2000)
        if r.ok and r.headers and not r.headers.get("content-encoding") and "chunked-gzip" not in r.headers.get("transfer-encoding", ""):
            issues.add("page-experience", "warn", "not-compressed", f"The server sends its pages uncompressed (this one: {html_pages[u]['html_bytes'] // 1024} KB): with gzip or brotli they would be about a quarter of that and arrive sooner. Turn it on in the server or CDN", u)
            return
    # pages compressed, but a big script or stylesheet not: this is seen on a preview server too, because the server can do it
    files = {}
    for u, p in html_pages.items():
        for f in ((p.get("_checks") or {}).get("scripts") or []) + ((p.get("_behind") or {}).get("styles") or []):
            if same_site(f, u):
                files.setdefault(f, u)
    if not files:
        return
    ask = lambda u, most: fetch(u, headers={"Accept-Encoding": "gzip, br, zstd"}, timeout=10, retries=0, max_bytes=most)  # noqa: E731
    first = ask(next(iter(html_pages)), 2000)
    if not (first.ok and (first.headers or {}).get("content-encoding")):
        return
    whole = []
    with cf.ThreadPoolExecutor(max_workers=5) as pool:
        for f, r in zip(files, pool.map(lambda f: ask(f, 2_000_000) if time_left() > 30 else None, list(files)[:30])):
            if r and r.ok and r.headers and not r.headers.get("content-encoding") and len(r.body) > 60_000 and re.search("javascript|css|json|svg|text", r.headers.get("content-type", "")):
                whole.append((len(r.body), f))
    if whole:
        size, f = max(whole)
        issues.add("page-experience", "warn", "not-compressed", f"{path_of(f)} arrives uncompressed ({size // 1024} KB), although the server compresses its pages" + (f"; so do {len(whole) - 1} more files" if len(whole) > 1 else "") + ". With gzip or brotli it would be a fraction of that: turn it on for this kind of file too", files[f])
