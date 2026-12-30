#!/usr/bin/env python3
"""get-found audit: crawl a site and check every get-found checklist item that can be verified
from the outside. Standard library only.

Usage:
  python3 audit.py https://example.com
  python3 audit.py http://localhost:3000 --max-pages 50          # local dev / preview build
  python3 audit.py https://example.com --state .get-found          # writes report into state dir
  python3 audit.py https://example.com --urls /pricing /blog/new-post   # only these pages

Outputs <state>/reports/audit-<timestamp>.json and .md and prints a short summary. Without
--state nothing is written to the project: the report goes to <tmp>/get-found/ (read-only check). Feed the JSON to `state.py ingest` to update the ledger.
Exit code: 0 = no errors, 1 = errors found, 2 = could not run.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import re
import sys
import tempfile
import time
import traceback
import urllib.parse
import uuid
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (VERSION, die, dns_txt, fetch, find_state_dir, image_size, jsonld_types,  # noqa: E402
                     load_reference, join_url, split_url, normalize_url, now_iso, parse_date, parse_html, path_of, same_site,
                     save_json, sha, repeated_title_words, words)
from _common import OUT_OF_TIME, asset, bot_wall, has_rule, header_links, plain_port, robots_header, set_time_limit, site_key, stylesheets_of, time_left  # noqa: E402
import asbuilt  # noqa: E402
import asked  # noqa: E402
import basics  # noqa: E402
import behind  # noqa: E402
import checks  # noqa: E402
import entity  # noqa: E402
import finer  # noqa: E402
import markup_more  # noqa: E402
import onpage  # noqa: E402
import provable  # noqa: E402
import reading  # noqa: E402
import rendered  # noqa: E402
import reach  # noqa: E402
import seen  # noqa: E402
import site_more  # noqa: E402
import sitemap_more  # noqa: E402
import spam  # noqa: E402
import visitors  # noqa: E402
from robots import Robots, bot_matrix, verdict  # noqa: E402
from speed import leave_none_running  # noqa: E402

import xml.etree.ElementTree as ET  # noqa: E402

HUNG_UP = re.compile(r"RemoteDisconnected|ConnectionReset|IncompleteRead|BadStatusLine|closed connection|reset by peer", re.I)
SILENT = re.compile(r"^(?:TimeoutError|timeout): |handshake operation timed out")  # it took the connection and then sent nothing; "<urlopen error timed out>" is a server nobody reached
SKIP_EXT = re.compile(r"\.(png|jpe?g|gif|webp|avif|svg|ico|pdf|zip|gz|mp4|mp3|webm|woff2?|ttf|css|js|json|xml|txt|rss|atom)$", re.I)


# --------------------------------------------------------------------------- issues

class Issues:
    def __init__(self):
        self.items = []
        self.notes = {}  # facts from the sitemaps for later checks

    def add(self, item: str, severity: str, code: str, message: str, url: str | None = None):
        self.items.append({"item": item, "severity": severity, "code": code, "message": message, "url": url})


# --------------------------------------------------------------------------- sitemap

def guarded(issues: Issues, what: str, step, *args, default=None):
    """One step of the audit. If it stumbles, the report says so and the other steps go on."""
    try:
        return step(*args)
    except Exception as e:  # noqa: BLE001 - a fault in one check must not cost the whole report
        at = traceback.extract_tb(e.__traceback__)[-1]
        issues.notes["stumbled"] = True
        issues.add("crawlability", "warn", "check-not-done", f"This audit stumbled over its own check of {what} ({type(e).__name__} in {Path(at.filename).name}:{at.lineno}), so that was not checked. That is a fault of the audit, not of your site")
        return default


TOO_SLOW: dict[str, tuple] = {}  # check: (seconds, page) of those left out for the rest of this run


def step(what: str, check, url: str, *args):
    """One group of checks on one page. One that needs very long there would eat the time of all other pages: it is left out from then on."""
    if what in TOO_SLOW:
        return {}
    began = time.thread_time()
    try:
        return check(url, *args)
    finally:
        if (took := time.thread_time() - began) > 8:
            TOO_SLOW.setdefault(what, (took, url))


def read_sitemaps(urls: list, issues: Issues, th: dict) -> tuple[dict, list]:
    """Read sitemaps and sitemap indexes, several at a time. Returns ({url: lastmod_or_None}, [files not read]).
    Big sites have hundreds of files: stop at sitemap_max_files or sitemap_max_seconds and say what was left out."""
    out: dict[str, str | None] = {}
    seen: set = set()
    level, left = list(dict.fromkeys(urls)), []
    stop, good = time.monotonic() + th["sitemap_max_seconds"], 0
    for depth in range(3):
        level = [u for u in dict.fromkeys(level) if u not in seen]
        nxt: list = []
        with cf.ThreadPoolExecutor(max_workers=8) as pool:
            while level:
                room = th["sitemap_max_files"] - good  # files that can't be read don't use up the limit, within reason
                if room <= 0 or len(seen) >= 3 * th["sitemap_max_files"] or time.monotonic() > stop or len(out) > th["sitemap_max_total_urls"]:
                    left += level
                    break
                batch, level = level[:min(8, room)], level[min(8, room):]
                seen.update(batch)
                for name, (entries, children) in zip(batch, pool.map(lambda u: guarded(issues, f"the sitemap {u}", parse_sitemap, u, issues, th, default=({}, [])), batch)):
                    if children and depth and not any(i["code"] == "sitemap-lists-sitemaps" and i["url"] == name for i in issues.items):
                        issues.add("sitemap", "warn", "sitemap-index-nested", f"{name} is a sitemap index listed inside another index: Google doesn't allow that. List the sitemaps themselves", name)
                    out.update(entries)
                    nxt += children
                    good += bool(entries or children)
        level = nxt
    return out, left + level


def parse_sitemap(url: str, issues: Issues, th: dict) -> tuple[dict, list]:
    """Fetch one sitemap file. Returns ({url: lastmod_or_None}, [sitemaps an index points to])."""
    out: dict[str, str | None] = {}
    children: list = []
    r = fetch(url, max_bytes=th["sitemap_max_bytes"] + 1)
    if r.status in (401, 403, 429):
        issues.add("sitemap", "warn", "sitemap-not-checked", f"Sitemap {url} was refused to this audit (HTTP {r.status}), so it was not checked. Look in Search Console → Sitemaps whether Google can read it", url)
        return out, children
    if "timed out" in (r.error or "").lower():
        issues.add("sitemap", "warn", "sitemap-not-checked", f"Sitemap {url} didn't answer in time, twice, so it was not checked. If Search Console → Sitemaps shows a fetch error too, make it faster or split it", url)
        return out, children
    if r.error or not r.ok:
        issues.add("sitemap", "error", "sitemap-unreachable", f"Sitemap {url} returned {r.status or r.error}", url)
        return out, children
    if len(r.body) > th["sitemap_max_bytes"]:
        issues.add("sitemap", "error", "sitemap-too-large", f"Sitemap {url} is over the limit of {th['sitemap_max_bytes'] // 1048576} MB uncompressed: split it. Its addresses were not read", url)
        return out, children
    lines = r.text().lstrip("\ufeff").split() if (split_url(url).path.lower().endswith(".txt") or "text/plain" in r.headers.get("content-type", "")) and not r.body.lstrip(b"\xef\xbb\xbf \r\n\t").startswith(b"<") else []
    if lines:  # a plain list of addresses is a sitemap too
        full = [x for x in lines if re.match(r"https?://[^/]", x, re.I)]
        sitemap_more.plain_file(url, r.body, issues)
        if len(full) > th["sitemap_max_urls"]:
            issues.add("sitemap", "error", "sitemap-too-many-urls", f"{url} has {len(full)} lines (limit {th['sitemap_max_urls']}): split it and list the parts in a sitemap index", url)
        if len(full) < len(lines):
            issues.add("sitemap", "warn", "sitemap-loc-not-full", f"{len(lines) - len(full)} lines in {url} hold no full address (e.g. '{next(x for x in lines if x not in full)[:60]}'): a text sitemap has one https://… address per line and nothing else", url)
        return dict.fromkeys(full), children
    if re.match(rb"(?:\xef\xbb\xbf)?\s*(?:<!--.*?-->\s*)*<(?:!doctype html|html)\b", r.body[:4000], re.I | re.S):
        issues.add("sitemap", "error", "sitemap-invalid-xml", f"Sitemap {url} answers with a web page, not with a sitemap. Put the real address into robots.txt, or make one", url)
        return out, children
    try:
        root = ET.fromstring(r.body)
    except ET.ParseError as e:
        issues.add("sitemap", "error", "sitemap-invalid-xml", f"Sitemap {url} is not valid XML: {e}", url)
        return out, children
    tag = root.tag.split("}")[-1].lower()
    sitemap_more.plain_file(url, r.body, issues)
    def find_all(node, name):
        return [c for c in node.iter() if c.tag.split("}")[-1].lower() == name]
    if tag == "sitemapindex":
        short = []
        for sm in find_all(root, "sitemap"):
            loc = next((c.text.strip() for c in sm if c.tag.split("}")[-1] == "loc" and c.text), None)
            if loc:
                if not re.match(r"https?://[^/]", loc, re.I):
                    short.append(loc)
                children.append(normalize_url(loc, url) or loc)
        guarded(issues, f"the sitemap index {url}", sitemap_more.index, url, find_all(root, "sitemap"), th, issues)
        issues.notes.setdefault("as_built", {})[url] = ["sitemap index: " + ", ".join(children[:20])]
        if short:
            issues.add("sitemap", "warn", "sitemap-loc-not-full", f"{url} names {len(short)} sitemaps without the full address (e.g. '{short[0][:60]}'): engines skip them. Write https://…", url)
    elif tag == "urlset":
        entries = find_all(root, "url")
        finer.sitemap_extras(url, entries, issues)
        guarded(issues, f"the finer sitemap rules for {url}", sitemap_more.entries, url, root, entries, th, issues)
        issues.notes.setdefault("as_built", {})[url] = asbuilt.sitemap_lines(entries)
        if len(entries) > th["sitemap_max_urls"]:
            issues.add("sitemap", "error", "sitemap-too-many-urls", f"{url} has {len(entries)} URLs (limit {th['sitemap_max_urls']}) — split with a sitemap index", url)
        bad_lastmod, not_full, nested = 0, [], []
        for e in entries:
            loc = lastmod = None
            for c in e:
                n = c.tag.split("}")[-1]
                if n == "loc" and c.text:
                    loc = c.text.strip()
                elif n == "lastmod" and c.text:
                    lastmod = c.text.strip()
            if not loc:
                continue
            if not re.match(r"https?://[^/]", loc, re.I) or re.match(r"https?://[^/?#]*\.[a-z]{2,}(?:null|undefined|none|nan)(?=[/?#]|$)", loc, re.I):
                not_full.append(loc)
                continue
            if lastmod and (not parse_date(lastmod) or re.search(r"T[\d:.]+$", lastmod)):
                bad_lastmod += 1
            if re.search(r"sitemap[^?#]*\.xml(\.gz)?$", split_url(loc).path, re.I):
                nested.append(loc)
                continue
            out[loc] = lastmod
        if nested:
            children += nested
            issues.add("sitemap", "warn", "sitemap-lists-sitemaps", f"{url} names {len(nested)} other sitemaps as if they were pages (e.g. {nested[0]}), inside <urlset><url>. Engines take what stands there for pages. List sitemaps in a <sitemapindex>, each in its own <sitemap>", url)
        if not_full:
            issues.add("sitemap", "warn", "sitemap-loc-not-full", f"{len(not_full)} lines in {url} hold no full address (e.g. '{not_full[0][:60]}'): engines skip them. Write https://…, or fix what fills in the sitemap", url)
        if bad_lastmod:
            issues.add("sitemap", "warn", "sitemap-bad-lastmod", f"{bad_lastmod} <lastmod> values in {url} are not W3C datetime: write the date alone (2026-05-14), or date and time with a time zone (2026-05-14T09:15:00+00:00)", url)
    elif tag in ("rss", "feed"):
        for link in find_all(root, "link"):
            href = link.get("href") or (link.text or "").strip()
            if href.startswith("http"):
                out[href] = None
    else:
        issues.add("sitemap", "error", "sitemap-unknown-format", f"{url}: root element <{tag}> is not urlset/sitemapindex/rss/feed", url)
    return out, children


# --------------------------------------------------------------------------- page checks

def check_og_image(img_url: str, th: dict) -> dict:
    r = fetch(img_url, range_bytes=65536, max_bytes=65536, timeout=15)
    if r.status >= 400 and r.status not in (401, 403, 404, 410, 429):  # some picture servers stumble over a request for a part, or once in a while
        time.sleep(1)
        r = fetch(img_url, max_bytes=65536, timeout=15)
    info = {"url": img_url, "status": r.status, "error": r.error}
    if r.error or r.status not in (200, 206):
        return info
    info["content_type"] = r.headers.get("content-type", "")
    total = None
    cr = r.headers.get("content-range", "")
    if "/" in cr:
        try:
            total = int(cr.rsplit("/", 1)[1])
        except ValueError:
            total = None
    if total is None and r.headers.get("content-length") and r.status == 200:
        total = int(r.headers["content-length"])
    info["bytes"] = total
    w, h, fmt = image_size(r.body)
    info.update({"width": w, "height": h, "format": fmt})
    return info


def audit_page(url: str, root: str, th: dict, og_cache: dict) -> dict:
    r = fetch(url)
    page = {"url": url, "status": r.status, "error": r.error, "final_url": r.final_url or url,
            "redirects": [c for c, _ in r.redirects], "elapsed_ms": r.elapsed_ms, "issues": [], "links": []}
    iss = Issues()
    if r.status >= 500 and not r.error:  # a hiccup, or does it stay?
        first, waits = r.status, (1.5, 4)
        for w in waits:
            time.sleep(w)
            again = fetch(url)
            if not again.error and again.status < 500:
                r = again
                page.update(status=r.status, final_url=r.final_url or url, redirects=[c for c, _ in r.redirects], elapsed_ms=r.elapsed_ms)
                if r.status < 400:
                    iss.add("crawlability", "info", "answers-fail-at-times", f"The server answered HTTP {first} at first and normally a moment later. Once is a hiccup; if the server's log shows more of them, look for the cause, since Google slows down on a site that keeps failing", url)
                break
    if r.error:
        # fetch() already retried once; a lone network/DNS failure says little about the page itself
        iss.add("crawlability", "warn", "fetch-failed", f"Could not fetch after {r.attempts} attempts (network/DNS): {r.error}", url)
        page["fetch_failed"] = True
        page["issues"] = iss.items
        return page
    if r.redirects:
        page["redirect_target"] = r.final_url
        if same_site(r.final_url, root) and r.final_url.rstrip("/") != url.rstrip("/"):
            page["issues"] = iss.items  # the target is queued and audited as its own page
            return page
    ctype = r.headers.get("content-type", "")
    page["content_type"] = ctype
    if r.status == 429:
        page["rate_limited"] = True
        iss.add("crawlability", "warn", "rate-limited", "HTTP 429 even after a pause: the server is limiting requests, so this page was not checked. "
                "Run again with --workers 1. If it stays, look at the CDN's bot rules: Google treats 429 as a server error and crawls less", url)
        page["issues"] = iss.items
        return page
    if r.status in (401, 403, 405, 406):  # a page that says "method not allowed" to a plain GET: a firewall
        page["refused"] = True
    if not r.ok:
        private = r.status == 401 and re.search(r"(?:^|[/_-])(?:customers?|clients?|members?|my|account|intern(?:al)?|intranet|portal|admin|staff|trade|dealers?|partners?|login|private|secure|kunden\w*|mitglieder|haendler|clientes?|espace-\w+)(?:$|[/_.-])", split_url(url).path, re.I)
        if private:
            iss.add("crawlability", "info", "http-401", "HTTP 401: this address asks for a password, as a private area should. Nothing to do, unless the page is meant for everybody", url)
            page["issues"] = iss.items
            return page
        why = (": this audit was refused, so the page was not checked. A login or firewall does this; it may still let Google in "
               "(check with URL Inspection in Search Console)") if page.get("refused") else ""
        iss.add("crawlability", "error" if r.status >= 500 else "warn", f"http-{r.status}", f"HTTP {r.status}{why}", url)
        page["issues"] = iss.items
        return page
    if "html" not in ctype.lower():
        if re.match(rb"\s*(?:<!doctype html|<html\b)", r.body[:300], re.I) and re.match(r"\s*(?:text/plain|application/octet-stream|$)", ctype, re.I):
            iss.add("crawlability", "error", "page-sent-as-file", f"This is a web page, but the server calls it '{ctype or 'nothing at all'}': browsers show its code or offer it for download, and Google can't read it as a page. Send Content-Type: text/html", url)
        page["issues"] = iss.items
        page["non_html"] = True
        return page

    html = r.text()
    p = parse_html(html, stylesheets_of(html, page["final_url"]))
    if p.stumbled:
        raise p.stumbled
    wall = bot_wall(html, p)
    if wall:
        page["refused"] = page["non_html"] = True
        iss.add("crawlability", "warn", "bot-wall", f"The site's bot protection answered instead of the page ('{wall[:60]}'), so it was not checked. It may let Google in: "
                "look with URL Inspection in Search Console, and make sure search and AI crawlers are allowed at the firewall", url)
        page["issues"] = iss.items
        return page
    whole = r"<(?:!doctype|html|head|body|title|meta)\b"
    if not re.search(whole, html, re.I):  # a cut or empty answer happens: look twice before calling it anything
        again = fetch(url)
        if again.status == 200 and re.search(whole, again.text(), re.I):
            r, html = again, again.text()
            p = parse_html(html, stylesheets_of(html, page["final_url"]))
    if not re.search(whole, html, re.I):
        page["non_html"] = page["fragment"] = True
        if not html.strip():
            iss.add("crawlability", "error" if url == root else "warn", "empty-answer", "The page answers 200 but sends nothing, twice. Visitors and Google see an empty page", url)
        page["issues"] = iss.items
        return page
    size = len(r.body)
    page["html_bytes"] = size
    if size > th["html_max_bytes"]:
        iss.add("crawlability", "warn", "html-too-large", f"HTML is {size // 1024} KB — Googlebot only reads the first {th['html_max_bytes'] // 1048576} MB", url)
    head_end = r.body.lower().find(b"</head>")
    if head_end > th["html_head_max_bytes"]:
        iss.add("preview-images", "warn", "head-too-deep", f"</head> ends at byte {head_end // 1024} KB — WhatsApp only reads the first {th['html_head_max_bytes'] // 1024} KB for link previews (move big inline scripts/styles out of <head>)", url)
    base = r.final_url or url
    # ---------- robots / indexability
    # every <meta name=robots|googlebot|bingbot>, kept per name (a page may carry several of each)
    robots_by_name = {n: ", ".join(p.meta_all(n)).lower() for n in ("robots", "googlebot", "bingbot") if p.meta_all(n)}
    robots_meta = ",".join(filter(None, [robots_by_name.get("robots", ""), robots_by_name.get("googlebot", "")]))
    x_robots = robots_header(r.headers.get("x-robots-tag", ""))
    x_bing = robots_header(r.headers.get("x-robots-tag", ""), "bingbot")
    noindex = has_rule(robots_meta + "," + x_robots, "noindex", "none")
    page["noindex"], page["_header_noindex"] = noindex, has_rule(x_robots, "noindex", "none")
    page["robots_meta"] = robots_by_name
    page["x_robots_tag"] = x_robots
    page["nosnippet"] = has_rule(robots_meta + "," + x_robots, "nosnippet")
    if page["nosnippet"]:
        iss.add("ai-readable", "warn", "nosnippet", "nosnippet set — page cannot be quoted in snippets or Google AI features", url)
    directives = robots_meta + "," + x_robots + "," + x_bing + "," + robots_by_name.get("bingbot", "")
    if has_rule(directives, "noarchive"):
        iss.add("ai-readable", "warn", "noarchive", "noarchive set — Bing excludes the page's content from Copilot answers", url)
    elif "nocache" in directives:
        iss.add("ai-readable", "info", "nocache", "nocache set — Bing/Copilot may only show URL, title and snippet", url)
    m = re.search(r"max-snippet:\s*(-?\d+)", robots_meta + "," + x_robots)
    if m and m.group(1) == "0":
        iss.add("ai-readable", "warn", "max-snippet-0", "max-snippet:0 blocks snippets and AI feature excerpts", url)
    if re.search(r"max-image-preview:\s*(none|standard)", robots_meta + "," + x_robots):
        iss.add("preview-images", "info", "image-preview-limited", "max-image-preview is not 'large' — large image previews (e.g. Discover) are limited", url)

    # ---------- canonical
    sent = header_links(r.headers.get("link", ""))
    p.links += [l for l in sent if "alternate" in l.get("rel", "").lower().split() and l.get("hreflang")]
    canon = p.link_rel("canonical")
    counts = [l for l in canon if not any(l.get(k) for k in ("hreflang", "lang", "media", "type"))]  # Google ignores a canonical with one of these
    canonical = normalize_url(counts[0].get("href", ""), base) if counts else None
    by_header = next((normalize_url(l["href"], base) for l in sent if "canonical" in l.get("rel", "").lower().split()), None)
    if by_header and canonical and by_header.rstrip("/") != canonical.rstrip("/"):
        iss.add("crawlability", "warn", "canonical-disagree", f"The HTTP header names {by_header} as canonical, the HTML names {canonical}: Google can't tell which one you mean. Keep one of the two", url)
    canonical = canonical or by_header
    page["canonical"] = canonical
    page["item_types"] = sorted(p.item_types)
    if len(canon) > 1:
        iss.add("crawlability", "warn", "multiple-canonicals", f"{len(canon)} canonical tags", url)
    if not canonical and not noindex:
        iss.add("crawlability", "warn", "no-canonical", "No rel=canonical", url)
    elif canonical and canonical.rstrip("/") != (base.split("#")[0]).rstrip("/") and not noindex:
        iss.add("crawlability", "info", "canonical-elsewhere", f"Canonical points elsewhere: {canonical}", url)

    # ---------- title / description
    title = " ".join((p.title or "").split())
    desc = " ".join((p.meta("description") or "").split())
    page["title"], page["title_len"] = title, len(title)
    page["description"], page["description_len"] = desc, len(desc)
    if not title:
        iss.add("titles", "error", "title-missing", "Missing <title>", url)
    else:
        brand = {re.sub(r"\W", "", x.lower()) for x in (site_key(split_url(root).hostname or "").split(".")[0], p.meta("og:site_name") or "")} - {""}
        is_home = entity.is_home_path(url)
        said = re.sub(r"^(?:home(?:page)?|welcome|start(?:seite)?|accueil|inicio|início|hem|etusivu|hjem|forside)\s*[|–—:-]\s*|\s*[|–—:-]\s*(?:home(?:page)?|welcome|start(?:seite)?|accueil|inicio|início|hem|etusivu|hjem|forside)$", "", title.strip(), flags=re.I)
        own_name = is_home and re.sub(r"\W", "", said.lower()) in brand
        if own_name and len(words(title)) > 3:
            pass  # "The Elixir programming language" is the name and says what it is
        elif own_name and not re.match(r"\W", title.strip()):  # "– Name" has lost its first half: title-half-empty says so
            iss.add("titles", "warn", "title-brand-only", f"The homepage title is only the name, '{title}': add what you do or for whom (Google: descriptive and concise)", url)
        elif len(title) < th["title_min"] and title.lower() not in th["generic_titles"]:
            iss.add("titles", "info", "title-short", f"Title is {len(title)} chars: '{title}'. Fine if it names the page's subject; add detail if it doesn't", url)
        if len(title) > th["title_max"]:
            iss.add("titles", "info", "title-long", f"Title is {len(title)} chars. Google has no limit but cuts it to fit the screen (often after about {th['title_max']}): keep the important words first", url)
        if title.lower() in th["generic_titles"] and not own_name:
            iss.add("titles", "error", "title-generic", f"Generic placeholder title '{title}'", url)
        head, _, tail = title.rpartition(" | ") if " | " in title else re.sub(r" [–—-] (?=[^–—-]*$)", " | ", title).rpartition(" | ")
        first = head.strip().lower()
        if first and not is_home and first in {*th["generic_titles"], *th["empty_title_words"]} and first not in {x.strip().lower() for _, x in p.headings}:
            iss.add("titles", "warn", "title-generic", f"The title '{title[:70]}' says only '{head.strip()}' next to the site's name: write what this page is about" + (f", e.g. '{h[:60]}'" if (h := next((x.strip() for lvl, x in p.headings if lvl == 1 and x.strip()), "")) else ""), url)
        parts = [x for x in re.split(r",\s*|\s+(?:and|&|und|et|y|e|en)\s+", head or title) if x.strip()]
        # "Bike hire, bike repair and bike sales in Leeds" names three services; "Bike hire, bike hire Leeds, bike hire York" repeats one
        services = len(parts) >= 3 and all(2 <= len(words(x)) <= 5 for x in parts) and len({words(x)[1] for x in parts}) == len(parts)
        repeats = [] if services and not re.search(r"\b(?:best|cheap|near me)\b", title, re.I) else repeated_title_words(head if head and re.sub(r"\W", "", tail.lower()) in brand else title, 3)
        if repeats:
            iss.add("titles", "warn", "title-stuffed", f"Title repeats {', '.join(w.strip(chr(39) + '’') for w in repeats)} three times or more: '{title}'", url)
        halves = [" ".join(words(x)) for x in re.split(r"\s+[|–—·:»-]\s+", title)]
        if not repeats and any(a and a == b for a, b in zip(halves, halves[1:])):
            iss.add("titles", "warn", "title-stuffed", f"The title says the same twice: '{title}'" + (". On the homepage, add what you do or for whom" if is_home else ". Say it once, and use the room for what this page is about"), url)
    if not desc:
        iss.add("titles", "warn", "description-missing", "Missing meta description", url)
    elif len(desc) < th["description_min"] or len(desc) > th["description_max"]:
        iss.add("titles", "info", "description-length", f"Meta description has {len(desc)} characters. Google sets no limit, but " + ("cuts it to fit the screen: put what matters first" if len(desc) > th["description_max"] else "a longer one can say what the visitor finds here"), url)
    h1s = [t for lvl, t in p.headings if lvl == 1]
    page["h1"] = h1s
    if not h1s:
        iss.add("ai-readable", "info" if SIGN_IN.search(split_url(url).path) else "warn", "h1-missing", "No <h1> in server HTML", url)
    elif len(h1s) > 1:
        iss.add("ai-readable", "info", "h1-multiple", f"{len(h1s)} <h1> elements", url)
    page["lang"] = p.lang
    if not p.lang:
        iss.add("crawlability", "info", "lang-missing", "<html lang> not set", url)
    if not p.meta("viewport"):
        iss.add("crawlability", "warn", "viewport-missing", "No meta viewport (mobile-friendliness)", url)

    # ---------- open graph / twitter
    og = {k: p.meta(f"og:{k}") for k in ("title", "description", "image", "url", "type", "site_name", "image:alt")}
    tw = {k: p.meta(f"twitter:{k}") for k in ("card", "title", "description", "image")}
    page["og"], page["twitter"] = og, tw
    if not og["title"]:
        iss.add("preview-images", "warn", "og-title-missing", "Missing og:title", url)
    if not og["description"]:
        iss.add("preview-images", "info", "og-description-missing", "Missing og:description", url)
    img = og["image"] or tw["image"]
    if not img:
        iss.add("preview-images", "error", "og-image-missing", "No og:image — shared links will have no preview image", url)
    else:
        img_abs = normalize_url(img, base)
        if not img.lower().startswith("http"):
            iss.add("preview-images", "warn", "og-image-relative", "og:image should be an absolute https URL", url)
        if img_abs:
            if img_abs not in og_cache:
                og_cache[img_abs] = check_og_image(img_abs, th)
            info = og_cache[img_abs]
            page["og_image"] = info
            if not info.get("status") and "timed out" in str(info.get("error")):
                iss.add("preview-images", "info", "og-image-slow", f"The og:image didn't arrive in time just now ({path_of(img_abs)}), so it was not checked. If it is slow for others too, apps show the link without a picture", url)
            elif info.get("error") or info.get("status") not in (200, 206):
                refused = info.get("status") in (401, 403, 429)
                iss.add("preview-images", "error" if info.get("status") and not refused else "info" if refused else "warn", "og-image-refused" if refused else "og-image-broken",
                        f"The og:image was refused to this audit (HTTP {info['status']}). Paste the page into a chat to see whether the picture shows" if refused else f"og:image not reachable ({info.get('status') or info.get('error')})", url)
            elif not info.get("format") and info.get("content_type", "").lower().startswith("text/html"):
                iss.add("preview-images", "error", "og-image-broken", "The og:image address answers with a web page, not a picture: the file is probably missing and the site hides that with status 200", url)
            else:
                w, h = info.get("width"), info.get("height")
                if w and h:
                    if w < th["og_min_width"] or h < th["og_min_height"]:
                        tiny = w < th["og_large_card_min_width"] or h < th["og_large_card_min_height"]
                        iss.add("preview-images", "warn" if tiny else "info", "og-image-small", f"og:image is {w}x{h} (recommend ≥{th['og_min_width']}x{th['og_min_height']}"
                                f"{'; below ' + str(th['og_large_card_min_width']) + 'x' + str(th['og_large_card_min_height']) + ' Facebook shows only a small square' if tiny else ''})", url)
                    ratio = w / h if h else 0
                    if not (th["og_ratio_min"] <= ratio <= th["og_ratio_max"]):
                        iss.add("preview-images", "info", "og-image-ratio", f"og:image aspect {ratio:.2f}:1 (≈1.91:1 recommended)", url)
                if info.get("bytes") and info["bytes"] > th["og_max_bytes"]:
                    iss.add("preview-images", "warn", "og-image-heavy", f"og:image is {info['bytes']//1024} KB (some apps, e.g. WhatsApp, drop large images; aim < {th['og_max_bytes']//1024} KB)", url)
                fmt = (info.get("format") or "").lower()
                if fmt in ("webp", "avif") or any(t in (info.get("content_type") or "").lower() for t in ("image/webp", "image/avif")):
                    iss.add("preview-images", "info", "og-image-webp", f"og:image is {fmt.upper() or 'WebP/AVIF'} — some preview crawlers (older Facebook/LinkedIn/Slack/iMessage paths) only render JPEG/PNG; serve a JPEG/PNG for og:image", url)
    og_url = normalize_url(og["url"], base) if og["url"] else None
    if og_url and re.search(r"\.[a-z]{2,}(?:null|undefined|nan)$", split_url(og_url).hostname or ""):
        iss.add("preview-images", "warn", "og-url-broken", f"og:url holds an address that doesn't exist ({og_url[:100]}): the program that writes it had no path to put in. Apps may show or count that address for the page", url)
    elif og_url and split_url(base).path not in ("", "/"):
        if split_url(og_url).path in ("", "/") and canonical and split_url(canonical).path in ("", "/"):
            pass  # the homepage under a second address (/home): both tags say so
        elif split_url(og_url).path in ("", "/"):
            iss.add("preview-images", "warn", "og-url-homepage", f"og:url points at the homepage ({og_url}) — shares of this page will show/attribute the homepage", url)
        elif og_url.rstrip("/") != (canonical or base.split("#")[0]).rstrip("/"):
            iss.add("preview-images", "info", "og-url-mismatch", f"og:url {og_url} differs from the canonical {canonical or base}", url)
    missing_og = [f"og:{k}" for k in ("url", "type", "site_name") if not og[k]]
    if img and not (p.meta("og:image:width") and p.meta("og:image:height")):
        missing_og.append("og:image:width/height")
    if missing_og:
        iss.add("preview-images", "info", "og-incomplete", f"Missing {', '.join(missing_og)} (first share may render without image/brand)", url)
    if img and not og["image:alt"]:
        iss.add("preview-images", "info", "og-image-alt-missing", ("og:image:alt is empty" if p.meta("og:image:alt") is not None else "No og:image:alt") + " (OG spec asks for it when og:image is set)", url)
    if not tw["card"]:
        iss.add("preview-images", "info", "twitter-card-missing", "No twitter:card (X falls back to OG, but summary_large_image is recommended)", url)

    # ---------- structured data
    objs, errs = p.jsonld()
    types = jsonld_types(objs)
    page["jsonld_types"] = types
    for e in errs:
        iss.add("structured-data", "error", "jsonld-invalid", f"Invalid JSON-LD: {e}", url)
    retired = sorted(set(types) & set(th.get("retired_rich_result_types", [])))
    if retired:
        iss.add("structured-data", "info", "retired-rich-result", f"{', '.join(retired)} markup no longer produces Google rich results (harmless; keep only if the content genuinely is that)", url)
    dp = dm = None
    for o in objs:
        dp = dp or o.get("datePublished")
        dm = dm or o.get("dateModified")
    dp = dp or p.meta("article:published_time")
    dm = dm or p.meta("article:modified_time")
    page["date_published"], page["date_modified"] = dp, dm
    article_like = any(t in types for t in ("Article", "BlogPosting", "NewsArticle", "TechArticle"))
    if article_like and not dp:
        iss.add("structured-data", "info", "article-no-date", "Article markup without datePublished: Google recommends it, together with a date readers can see", url)
    if article_like and not any(o.get("author") for o in objs):
        iss.add("structured-data", "info", "article-no-author", "Article markup without author: Google recommends naming who wrote it, with a url to a page about them", url)
    org = next((o for o in objs if any(t in str(o.get("@type")) for t in ("Organization", "LocalBusiness", "Corporation", "Store", "Clinic"))), None)
    if org and org.get("logo"):
        lg = org["logo"]
        page["org_logo"] = lg.get("url") if isinstance(lg, dict) else (lg if isinstance(lg, str) else None)
    page["_countries"] = [c for o in objs if re.search(r"Organization|Business|Store|Corporation", str(o.get("@type"))) for a in (o["address"] if isinstance(o.get("address"), list) else [o.get("address")]) if isinstance(a, dict) and (c := markup_more.country_of(a.get("addressCountry")))]
    page["same_as"] = sorted({s for o in objs for s in (o.get("sameAs") if isinstance(o.get("sameAs"), list) else [o.get("sameAs")])
                              if isinstance(s, str) and s})

    # ---------- AI readability (server HTML content)
    text = p.visible_text()
    n_words = len(text.split())
    page["word_count"] = n_words
    page["content_hash"] = sha(title + "|" + desc + "|" + text)
    # without an app shell, a short page that has a heading is just a short page
    likely_csr = n_words < th["csr_min_words"] and not (n_words >= 15 and any(t.strip() for _, t in p.headings)) and (bool(p.root_containers) or p.has_noscript_warning or (p.scripts >= 3 and not p.headings))
    page["likely_client_rendered"] = likely_csr
    if likely_csr:
        iss.add("ai-readable", "info" if SIGN_IN.search(split_url(url).path) else "error", "client-rendered",
                f"Only {n_words} words in server HTML{' (app shell #' + p.root_containers[0] + ')' if p.root_containers else ''} — AI crawlers that don't run JavaScript see an empty page. "
                + ("Fine for a page behind a login" if SIGN_IN.search(split_url(url).path) else "Use SSR/SSG/prerendering."), url)
    elif n_words < th["thin_words"] and not noindex:
        iss.add("ai-readable", "info", "thin-content", f"Only {n_words} words of text in HTML", url)
    page["_text_parts"] = p.main_parts
    page["_spam"] = step("spam signs", spam.page_checks, base, p, root, iss)
    page["_checks"] = step("links and headings", checks.page_checks, base, p, root, title, desc, h1s, objs, text, iss, x_robots, r.headers.get("refresh", ""))
    page["_behind"] = step("scripts", behind.page_checks, base, p, iss)
    page["_reach"] = step("addresses", reach.page_facts, base, p, title, h1s, text, robots_meta + "," + x_robots, noindex, iss)
    sheets, whole = seen.sheets_for(html, base, asset)
    step("stylesheets", basics.head_and_styles, base, p, html, r.headers, sheets, iss)
    tree = seen.Page(html, sheets, whole)
    page["_proof"] = step("images and sizes", provable.page_facts, base, html, p, tree, types, noindex, th, iss)
    page["_read"] = reading.facts(base, p, tree, objs, html, title, desc, robots_meta + "," + x_robots, canonical or "", root) if r.ok else None
    if page["_read"]:
        page["_read"]["code"] = asbuilt.page_lines(html, r.headers, objs, r.status)
    page["_main_words"], page["_runs_scripts"] = words(" ".join(p.main_parts)), bool(p.scripts or p.inline_scripts)
    page["_fixed_zoom"] = any(i["code"] == "viewport-no-zoom" for i in iss.items)
    page["_onpage"] = step("rules of the documentation", onpage.page_checks, base, p, tree, html, r.headers, sheets, types, text, title, desc, h1s, robots_meta + "," + x_robots, noindex, root, iss)
    page["_frame"] = step("scripts, headings and boxes", site_more.page_facts, base, p, tree, html, noindex, iss)
    page["_seen"] = step("what visitors see", seen.page_checks, base, tree, root, "\n".join(p.inline_scripts)[:300_000], iss)
    page["_finer"] = step("finer rules", finer.page_rules, base, p, {**r.headers, "_bing": x_bing}, robots_meta + "," + x_robots, noindex, title, text, objs, root, iss)
    once = set()
    iss.items = [i for i in iss.items if (i["code"], i["message"]) not in once and not once.add((i["code"], i["message"]))]
    page["shop"] = any(re.search(r"^(https?://[^/]+)?/(?:[\w-]{2,5}/)?(cart|basket|bag|checkout|products?/|warenkorb|kasse|panier|carrito|cesta|carrello|winkelwagen|kurv|varukorg|koszyk)\b", h) for h in p.anchors)
    page["images"], page["images_no_alt"] = p.images, p.images_no_alt
    if p.images_no_alt:
        iss.add("ai-readable", "info", "img-alt-missing", f"{p.images_no_alt}/{p.images} <img> without alt", url)

    # ---------- links
    internal = []
    for href in p.anchors:
        if href.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        u = normalize_url(href, base)
        if u and same_site(u, root) and not split_url(u).path.startswith("/cdn-cgi/"):  # Cloudflare's own addresses, for its script only
            internal.append(u)
    page["links"] = sorted(set(internal))
    page["internal_links"] = len(page["links"])
    page["_entity"] = entity.page_facts(url, p, objs, text, title)  # also on noindex pages; checked in summarize()
    if noindex:
        # Not shown in search, so search-presentation checks don't apply. Link previews still do (noindex
        # pages get shared too), so keep preview-images findings, downgraded to info.
        kept = []
        for i in iss.items:
            if i["item"] == "crawlability" and i["code"] not in ("no-canonical", "viewport-missing", "lang-missing"):
                kept.append(i)
            elif i["item"] == "preview-images" and i["code"] not in ("image-preview-limited",):
                kept.append({**i, "severity": "info", "message": i["message"] + " (noindex page — matters only for link previews)"})
        iss.items = kept
    ahead = basics.forwards_to(p, url, n_words, r.headers.get("refresh", ""))
    if ahead:  # a sign on an empty door: only the way it sends people is worth a word, everything else is said about the page behind it
        page["forwards_to"] = ahead
        iss.items = [i for i in iss.items if i["item"] in ("crawlability", "sitemap") and i["code"] not in ("no-canonical", "viewport-missing", "lang-missing")]
        if not any(i["code"] in ("meta-refresh-redirect", "script-redirect", "sneaky-redirect") for i in iss.items) and not noindex:
            iss.add("crawlability", "warn" if entity.is_home_path(url) else "info", "page-only-forwards", f"{path_of(url)} has no content of its own: a script sends visitors on to {reach.beside(ahead, url)}. Google follows that late, and link previews and AI crawlers "
                    "that run no scripts stop at the empty page. Let the server redirect if it can. If it can't, give this page a title, a description and a preview picture of its own, and keep the plain link", url)
    page["issues"] = iss.items
    icons = p.link_rel("icon") + p.link_rel("shortcut") + p.link_rel("apple-touch-icon")
    page["favicon"] = bool(icons)
    page["icon_urls"] = [u for i in icons if i.get("href") and not i["href"].startswith("data:") and (u := normalize_url(i["href"], base))]
    page["favicon_svg_only"] = bool(icons) and all(i.get("href", "").lower().split("?")[0].endswith(".svg") or "svg" in i.get("type", "") for i in icons)
    page["verification_meta"] = {k: bool(p.meta(k)) for k in ("google-site-verification", "msvalidate.01", "yandex-verification")}
    return page


# --------------------------------------------------------------------------- site checks

def site_checks(root: str, th: dict, state_dir: Path | None, config: dict, iss: Issues, probe_bots: bool = False, home_read: bool = True) -> dict:
    out = {}
    # robots.txt
    rr = fetch(join_url(root, "/robots.txt"))
    robots_info = {"status": rr.status, "error": rr.error, "bytes": len(rr.body)}
    text = rr.text() if rr.ok else ""
    if rr.error:
        iss.add("crawlability", "error", "robots-unreachable", f"robots.txt fetch failed: {rr.error}")
    elif rr.status in (401, 403):
        iss.add("crawlability", "warn", "robots-not-checked", f"robots.txt answers this audit with HTTP {rr.status}, so the robots rules were not checked. Open the file in a browser. If Google gets the same answer, it crawls as if there were no robots.txt")
        text = ""
    elif rr.status == 429 or rr.status >= 500:
        iss.add("crawlability", "error", "robots-5xx", f"robots.txt returns {rr.status} — Google stops crawling the site for the first 12 hours, "
                "then falls back to its last cached copy (429 counts as a server error)")
    elif rr.status >= 400:
        iss.add("crawlability", "info", "robots-missing", "No robots.txt (crawlers allow everything; add one to declare your sitemap and AI-bot policy)")
    elif "html" in rr.headers.get("content-type", "").lower() and bot_wall(text, parse_html(text)):
        iss.add("crawlability", "warn", "robots-not-checked", "The site's bot protection answered instead of robots.txt, so the robots rules were not checked. Open the file in a browser, and make sure crawlers get it")
        text = ""
    elif "html" in rr.headers.get("content-type", "").lower():
        away = rr.final_url and split_url(rr.final_url).path != "/robots.txt"
        iss.add("crawlability", "warn", "robots-html", f"robots.txt sends crawlers on to {path_of(rr.final_url)}, a web page, so they get no rules at all: serve a text file, or answer 404" if away
                else "robots.txt is served as HTML (probably an SPA fallback page)")
        text = ""
    if len(rr.body) > th["robots_max_bytes"]:
        iss.add("crawlability", "warn", "robots-too-big", f"robots.txt larger than {th['robots_max_bytes']} bytes; content past the limit is ignored")
    robots = Robots(text)
    if text.strip():
        guarded(iss, "the lines of robots.txt", site_more.robots_lines, robots, rr.body, iss)
    robots_info["sitemaps"] = [normalize_url(s, join_url(root, "/robots.txt")) or s for s in robots.sitemaps]  # a short address is a finding of its own
    if rr.error or rr.status == 429 or rr.status >= 500:
        # RFC 9309 §2.3.1.4: unreachable / 5xx means "assume complete disallow" — the bot matrix must say so.
        robots = Robots("User-agent: *\nDisallow: /")
        robots_info["assumed"] = "disallow-all (robots.txt unreachable, 429 or 5xx)"
    robots_info["content_signal"] = [l.strip() for l in text.splitlines() if l.strip().lower().startswith("content-signal")]
    for line in robots_info["content_signal"]:
        prefs = dict(kv.strip().lower().split("=", 1) for kv in line.split(":", 1)[1].split(",") if "=" in kv)
        for key in ("search", "ai-input"):
            if prefs.get(key) == "no":
                iss.add("ai-bots-allowed", "warn", f"content-signal-{key}-no",
                        f"robots.txt Content-Signal says {key}=no — tells AI/search systems not to use the site for {'search results' if key == 'search' else 'AI answers (grounding)'}. Intended?")
    if robots_info["status"] == 200 and robots.allowed("Googlebot", "/")[0] is False:
        iss.add("crawlability", "error", "robots-blocks-all", "robots.txt blocks Googlebot from / — site cannot be indexed")
    if rr.ok and not robots.sitemaps and "challenge" not in rr.headers.get("cf-mitigated", ""):  # a bot wall may send its own robots.txt
        iss.add("sitemap", "warn", "robots-no-sitemap", "robots.txt has no 'Sitemap:' line")
    basics.robots_file(text, Robots(text), iss)
    iss.notes.setdefault("as_built", {})[join_url(root, "/robots.txt")] = [f"answer {rr.status}"] + [l.rstrip()[:200] for l in text.splitlines() if l.strip()][:120]
    if text:
        finer.robots_lines(rr.body, Robots(text), iss)
    if len(rr.redirects) > 5:
        iss.add("crawlability", "warn", "robots-redirects", f"robots.txt answers only after {len(rr.redirects)} redirects: Google gives up after five and acts as if there were no robots.txt")
    out["robots"] = robots_info

    # AI + search bot matrix
    reg = load_reference("ai-bots.json", state_dir)
    sample_paths = ["/"] + [p for p in (config.get("sample_paths") or []) if p != "/"][:4]
    rows = bot_matrix(robots, reg.get("bots", []), sample_paths)
    out["bots"] = rows
    policy = (config.get("ai_training_policy") or "").lower()
    for r in rows:
        if r["category"] != "training" or robots_info.get("assumed"):
            continue
        if policy == "allow" and not r["all_allowed"]:
            iss.add("ai-bots-allowed", "warn", "training-policy-mismatch", f"{r['token']} is blocked but the recorded AI-training policy is 'allow' — update robots.txt or the policy")
        elif policy == "block" and r["all_allowed"] and r["token"] != "__usage_ai-training":
            iss.add("ai-bots-allowed", "warn", "training-policy-mismatch", f"{r['token']} is allowed but the recorded AI-training policy is 'block'")
    for i in ([] if robots_info.get("assumed") else verdict(rows)):  # robots.txt can't be read: one finding says so, not one for every bot
        item = "preview-images" if i["code"] == "preview-bot-blocked" else ("ai-bots-allowed" if i["token"] not in ("Googlebot", "Bingbot") else "crawlability")
        iss.add(item, i["severity"], i["code"], i["message"])

    # edge/WAF hint: does the homepage answer differently for AI search bot user-agents?
    probes = {}
    base_status = fetch(root).status if probe_bots else None
    for token, ua in ((reg.get("probe_user_agents") or {}).items() if probe_bots else []):
        s = fetch(root, user_agent=ua, timeout=15).status
        probes[token] = s
        if base_status == 200 and s in (401, 403, 429, 503):
            iss.add("ai-bots-allowed", "warn", "edge-block-suspected",
                    f"Homepage returns {s} for {token}'s user-agent but 200 for a browser — a CDN/WAF bot rule (e.g. Cloudflare AI-crawler blocking) may block it even though robots.txt allows it. Verify in your CDN dashboard (spoofed-UA probes can be false positives).")
    if probe_bots:
        out["ua_probes"] = {"baseline": base_status, **probes}

    # llms.txt (optional, informational)
    lr = fetch(join_url(root, "/llms.txt"))
    llms = {"status": lr.status}
    if lr.ok and "html" not in lr.headers.get("content-type", "").lower():
        first = next((l for l in lr.text().splitlines() if l.strip()), "")
        llms["h1"] = first.startswith("# ")
        if not llms["h1"]:
            iss.add("ai-readable", "info", "llms-format", "llms.txt should start with '# <Site name>' (llmstxt.org format)")
    else:
        iss.add("ai-readable", "info", "llms-missing", "No /llms.txt (optional; low cost, not used by Google — see references/ai-visibility.md)")
    out["llms_txt"] = llms

    # IndexNow key file
    key = (config.get("indexnow") or {}).get("key")
    if key:
        loc = (config.get("indexnow") or {}).get("key_location") or join_url(root, f"/{key}.txt")
        kr = fetch(loc)
        ok = kr.ok and kr.text().strip() == key
        out["indexnow_key"] = {"location": loc, "ok": ok, "status": kr.status}
        if not ok:
            iss.add("indexnow", "error", "indexnow-key-format", f"The IndexNow key '{key[:20]}…' must be 8 to 128 letters, digits or hyphens") if not re.fullmatch(r"[A-Za-z0-9-]{8,128}", key) else None
            iss.add("indexnow", "error", "indexnow-key-missing", f"IndexNow key file {loc} not found or content mismatch")

    # soft 404
    probe = join_url(root, f"/get-found-404-probe-{uuid.uuid4().hex[:8]}")
    sr = fetch(probe)
    out["soft404"] = {"status": sr.status}
    probe_page = parse_html(sr.text()) if sr.status == 200 else None
    if probe_page and same_site(sr.final_url or probe, root) and not bot_wall(sr.text(), probe_page):  # some brands send visitors to another country's site
        away = sr.final_url and split_url(sr.final_url).path != split_url(probe).path
        iss.add("crawlability", "warn", "soft-404", f"An address that doesn't exist is sent on to {path_of(sr.final_url)} and answers 200 there, so the site never says 404: Google treats that as a soft 404. Answer 404 with a helpful page" if away
                else "Unknown URLs return 200 instead of 404 (soft 404s waste crawl budget and confuse indexing)")

    # https + host consistency: follow each variant's full redirect chain to the canonical root
    p = split_url(root)
    local = p.hostname in ("localhost", "127.0.0.1", "::1") or (p.hostname or "").endswith((".localhost", ".test"))
    if p.scheme == "https" and not local and home_read:  # a firewall in front of the homepage hides where it leads
        alt = p.netloc[4:] if p.netloc.startswith("www.") else "www." + p.netloc
        chains = {}
        own = redirect_chain(root)["final"] or ""
        for start in (f"http://{p.netloc}/", f"http://{alt}/", f"https://{alt}/"):
            chains[start] = redirect_chain(start)
            judge_chain(start, chains[start], root, iss, own if split_url(own).netloc == p.netloc else "")
        out["http_redirect"] = chains

    # Search Console verification by DNS TXT (meta-tag verification is read from the homepage HTML)
    if not local and p.hostname:
        host = p.hostname
        names = [host] + ([host[4:]] if host.startswith("www.") else [])
        tokens = None
        for name in names:
            txt = dns_txt(name)
            if txt is None:
                continue
            tokens = (tokens or []) + [t for t in txt if t.startswith("google-site-verification=")]
        out["dns_verification"] = {"checked": names, "google": bool(tokens), "lookup_failed": tokens is None}
    return out, robots


def judge_chain(start: str, c: dict, root: str, iss: Issues, home_ends: str = "") -> None:
    """Does http://, http://www or https://www lead to the one homepage address, for good and in one step?"""
    # from the bare homepage to a country or language folder is a choice made for this visitor, so it has to be temporary
    choice = next((i for i, h in enumerate(c["hops"]) if split_url(h["url"]).path in ("", "/")
                   and split_url(h["location"]).path not in ("", "/") and entity.HOME_PATH.match(split_url(h["location"]).path) and same_site(h["location"], h["url"])), None)
    hops = c["hops"] if choice is None else c["hops"][:choice]
    final = c["final"] if choice is None else c["hops"][choice]["url"]
    if choice is not None and split_url(c["final"] or "").netloc == split_url(root).netloc:
        final = root  # the folder comes first and the right host after it: longer than needed, but it gets there
    there = next((i for i, h in enumerate(hops) if i and h["url"].rstrip("/") == root.rstrip("/")), None)
    if there is not None:  # what the homepage itself does with visitors comes after the way to it
        hops, final = hops[:there], root
    if "CERTIFICATE_VERIFY_FAILED" in (c.get("error") or ""):
        bad = split_url(c["final"] or start).netloc
        why = "has expired" if "expired" in c["error"] else "is not made out to this address" if "ostname mismatch" in c["error"] or "not valid for" in c["error"] else "can't be verified"
        iss.add("crawlability", "warn", "certificate-invalid", f"The certificate of https://{bad} {why}: browsers show a warning page to everyone who comes in through {start}. Renew it for this address too")
        return
    if c.get("error") and not hops:
        return  # e.g. no DNS for the www/apex variant — nothing to redirect
    if c.get("error") and c["error"] != "too many redirects":
        iss.add("crawlability", "warn", "redirect-no-answer", f"{start} redirects to {c['final']}, which didn't answer this audit ({c['error'][:80]}). Open it in a browser: visitors may be stuck there")
        return
    if choice == 0 and c["hops"][0]["location"].startswith("https://"):
        return
    if (c.get("status") in (401, 403, 405, 406, 429) or c.get("wall")) and not hops:
        return  # refused to this audit: says nothing about the redirect
    if final and home_ends and final.rstrip("/") == home_ends.rstrip("/"):
        final = root  # the homepage itself is at /en/index.html or the like, and this gets there
    if c.get("status") in (401, 403, 429) and not any(h["location"].startswith("https://") for h in hops):
        return
    if start.startswith("http://") and not any(h["location"].startswith("https://") for h in hops):
        iss.add("crawlability", "warn", "http-not-redirected", f"{start} answers {c.get('status') or c.get('error')} and never moves to https — add a permanent redirect (301/308)")
    elif not hops and c.get("status") == 200:
        iss.add("crawlability", "warn", "www-duplicate", f"Both {split_url(root).netloc} and {split_url(start).netloc} serve 200 — redirect one to the other")
    elif hops:
        temp = [h for h in hops if h["status"] in (302, 303, 307)]
        if temp:
            iss.add("crawlability", "warn", "redirect-temporary", f"From {start}: {temp[0]['url']} redirects to {temp[0]['location']} with {temp[0]['status']} (temporary) — use 301/308 so engines consolidate on {root}")
        if final and final.rstrip("/") != root.rstrip("/"):
            iss.add("crawlability", "warn", "redirect-wrong-target", f"{start} ends at {final}, not the canonical {root}")
        elif len(hops) > 1:
            iss.add("crawlability", "info", "redirect-chain", f"{start} takes {len(hops)} hops to reach {root} ({' → '.join(str(h['status']) for h in hops)}); one hop is better")


def redirect_chain(url: str, limit: int = 6) -> dict:
    """Follow redirects by hand so each hop's status and Location are visible."""
    hops = []
    cur = url
    for _ in range(limit):
        r = fetch(cur, follow_redirects=False, retries=0, timeout=12)
        if "timed out" in (r.error or ""):
            r = fetch(cur, follow_redirects=False, retries=0, timeout=20)
        if r.error:
            return {"hops": hops, "final": cur if hops else None, "error": r.error}
        loc = r.headers.get("location", "")
        if r.status in (301, 302, 303, 307, 308) and loc:
            nxt = plain_port(join_url(cur, loc))
            hops.append({"url": cur, "status": r.status, "location": nxt})
            cur = nxt
            continue
        page = parse_html(r.text()) if r.status == 200 else None
        return {"hops": hops, "final": cur, "status": r.status, **({"wall": True} if page and bot_wall(r.text(), page) else {})}
    return {"hops": hops, "final": cur, "error": "too many redirects"}


# --------------------------------------------------------------------------- crawl

LISTING = re.compile(r"^/?$|/(blogs?|news|journal|stories|articles|magazine|insights|resources|events|category|categories|tags?|topics?|archive|page/\d+)/?$|/(category|tag|topic)/[^/]+/?$", re.I)
NOT_FOR_SEARCH = re.compile(r"/(?:log-?in|sign-?in|(?:my-?)?account|cart|basket|bag|checkout|wishlist|thank-?you)(?:[/.]|$)", re.I)  # nobody wants these in a sitemap
SIGN_IN = re.compile(r"/(log-?in|sign-?in|sign-?up|register|registration|(?:my-?)?account|cart|basket|checkout|wishlist|password|auth|dashboard)(?:[/.]|$)", re.I)


def one_page(url: str, root: str, th: dict, og_cache: dict) -> dict:
    """audit_page, but a page this tool can't digest costs that page only, and says so."""
    try:
        return audit_page(url, root, th, og_cache)
    except Exception as e:  # a fault of this tool, not of the site: name it, so it can be reported
        at = traceback.extract_tb(e.__traceback__)[-1]
        iss = Issues()
        iss.add("crawlability", "warn", "page-not-checked", f"This audit stumbled over the page, so it was not checked ({type(e).__name__} in {Path(at.filename).name}:{at.lineno}). That is a fault of the audit, not of your site", url)
        return {"url": url, "status": 0, "error": "not checked", "fetch_failed": True, "final_url": url, "redirects": [], "elapsed_ms": 0, "links": [], "issues": iss.items}


def crawl(root: str, seeds: list[str], max_pages: int, workers: int, th: dict, only: bool,
          robots: Robots | None = None, exempt: set | None = None, keep: float = 0) -> tuple[dict, bool, dict]:
    """BFS over same-site links. Honours robots.txt for Googlebot (falls back to '*'): disallowed
    URLs are not fetched, only recorded with their referrers. `exempt` URLs (explicit --urls, the
    root) are fetched anyway. With only=True links are not followed, but redirect targets are.
    Stops when fewer than `keep` seconds are left, so that the checks across pages still get their turn."""
    pages: dict[str, dict] = {}
    referrers: dict[str, list] = defaultdict(list)
    disallowed: dict[str, str] = {}
    og_cache: dict = {}
    exempt = exempt or set()

    def blocked(u: str) -> bool:
        if robots is None or u in exempt:
            return False
        ok, rule = robots.allowed("Googlebot", u)
        if not ok:
            disallowed[u] = rule
        return not ok

    def used() -> int:  # a feed, a PDF or a sitemap among the addresses is not one of the pages asked for
        other = sum(1 for p in pages.values() if p.get("non_html"))
        return len(pages) - min(other, max_pages)

    slow, tries, refusals = False, Counter(), 0
    queue = [u for u in list(dict.fromkeys(seeds))[:20000] if not blocked(u)]  # far more than any run crawls; checking robots.txt for more is slow
    queued = set(seeds)
    with cf.ThreadPoolExecutor(max_workers=workers) as pool:
        while queue and refusals < 6 and used() < max_pages and (time_left() > keep or not pages):  # the homepage at least
            batch = []
            while queue and len(batch) + used() < max_pages and len(batch) < (1 if slow else workers * 2):
                batch.append(queue.pop(0))
            if slow:
                time.sleep(1.5)
            for res in pool.map(lambda u: one_page(u, root, th, og_cache), batch):
                if res.get("rate_limited"):  # too fast for this server: go on one page at a time, and ask for this one again
                    refusals += slow
                    slow = True
                    tries[res["url"]] += 1
                    if tries[res["url"]] < 2 and refusals < 3 and time_left() > keep:
                        queue.insert(0, res["url"])
                        continue
                elif slow:
                    refusals = 0
                pages[res["url"]] = res
                target = res.get("redirect_target") or res.get("forwards_to")
                if res["url"] == root and target in queue:
                    queue.insert(0, queue.pop(queue.index(target)))
                if target and same_site(target, root) and target not in queued:
                    queued.add(target)
                    if not blocked(target):
                        queue.insert(0 if res["url"] == root else len(queue), target)  # where the homepage leads comes first
                if only:
                    continue
                for link in res.get("links", []):
                    if len(referrers[link]) < 3:
                        referrers[link].append(res["url"])
                    if link not in queued and not SKIP_EXT.search(split_url(link).path) and "?" not in link:
                        queued.add(link)
                        if not blocked(link):
                            queue.append(link)
    for url, p in pages.items():
        if referrers.get(url):
            p["linked_from"] = referrers[url]
            if p.get("status") and p["status"] >= 400:
                for i in p.get("issues", []):
                    if i["code"].startswith("http-"):
                        i["message"] += f" — linked from {', '.join(path_of(r) for r in referrers[url])}"
    skipped = {u: {"rule": rule, "linked_from": referrers.get(u, [])} for u, rule in disallowed.items()}
    return pages, bool(queue), skipped


def intentional_noindex(config: dict) -> list[tuple[str, str]]:
    """config.intentional_noindex: ["/shop/", {"path": "/products/", "reason": "pre-launch"}] — path prefixes."""
    out = []
    for e in config.get("intentional_noindex") or []:
        if isinstance(e, str) and e:
            out.append((e, ""))
        elif isinstance(e, dict) and e.get("path"):
            out.append((e["path"], e.get("reason", "")))
    return out


def other_logos(home: dict | None, html_pages: dict, issues, th: dict) -> None:
    """A page whose markup names another logo than the homepage does."""
    known = {normalize_url(home["org_logo"], home["url"])} if home and home.get("org_logo") else set()
    for u, p in html_pages.items():
        at = normalize_url(p["org_logo"], u) if p.get("org_logo") and not p.get("noindex") else None
        if not at or at in known or at.startswith("data:") or len(known) > 6:
            continue
        known.add(at)
        info = check_og_image(at, th)
        if info.get("status") in (404, 410):
            issues.add("structured-data", "warn", "logo-unreachable", f"The markup of {path_of(u)} names the logo {path_of(at)}, which answers {info['status']}", u)
        elif info.get("width") and info.get("height") and min(info["width"], info["height"]) < 112:
            issues.add("structured-data", "warn", "logo-too-small", f"The markup of {path_of(u)} names a logo of {info['width']}x{info['height']} pixels ({path_of(at)}): Google needs at least 112x112", u)


def homepage_checks(home: dict, root: str, robots, site: dict, issues: Issues, th: dict) -> None:
    """Brand markup, icon, logo and profile links of the homepage."""
    nodes = (home.get("_entity") or {}).get("nodes", [])  # also what stands inside another entry, such as WebPage.about
    types = set(home.get("jsonld_types", [])) | {t for n in nodes if n.get("name") or n.get("url") for t in entity.types_of(n)}  # a bare @id describes nothing
    business = any(entity.is_business(n) for n in nodes)
    if not business and not types & {"Person", "Corporation", "NGO"} and not any(t.endswith(("Business", "Organization")) for t in types):
        micro = [t for t in home.get("item_types") or [] if t in ("Organization", "Corporation", "LocalBusiness", "Person") or t.endswith("Business")]
        if micro:
            issues.add("structured-data", "info", "org-microdata", f"The homepage describes the {micro[0]} in microdata. Google reads that too; JSON-LD is easier to complete with logo and sameAs")
        else:
            bare = {t for n in nodes for t in entity.types_of(n)} & {"Organization", "LocalBusiness", "Person", "Corporation"}
            issues.add("structured-data", "warn", "org-missing", f"The homepage's JSON-LD mentions {'an' if (kind := sorted(bare)[0])[0] == 'O' else 'a'} {kind} but says nothing about it: give it name, url, logo and sameAs" if bare
                       else "Homepage has no Organization/LocalBusiness/Person JSON-LD (brand entity, logo, sameAs)")
    if "WebSite" not in types:
        issues.add("structured-data", "info", "website-missing", "Homepage has no WebSite JSON-LD (helps Google show your site name)")
    if not home.get("same_as") and not any(n.get("sameAs") for n in nodes):
        issues.add("social-profiles", "warn", "sameas-missing", "No sameAs links to your social/directory profiles in homepage JSON-LD")
    if not home.get("favicon"):
        issues.add("titles", "warn", "favicon-missing", "No <link rel=icon> on homepage (favicon shows next to your result)")
    elif home.get("favicon_svg_only"):
        ico = fetch(join_url(root, "/favicon.ico"), method="HEAD", timeout=8, retries=0)
        there = ico.status == 200 and "html" not in ico.headers.get("content-type", "").lower()
        issues.add("titles", "info" if there else "warn", "favicon-svg-only", "Only an SVG favicon is linked, and Google Search lists PNG/ICO/GIF/JPEG etc. but not SVG; " + ("/favicon.ico exists: link it too with <link rel=\"icon\">" if there else "add a PNG (≥48x48) or .ico"))
    else:
        icons = [check_og_image(u, th) for u in dict.fromkeys(home.get("icon_urls", [])[:4]) if not u.lower().split("?")[0].endswith(".svg")]
        shut = [i["url"] for i in icons if robots is not None and same_site(i["url"], root) and not robots.image_allowed(i["url"])[0]]
        shapes = {(i.get("format") or "").lower() for i in icons if i.get("status") in (200, 206)}
        if icons and len(shut) == len(icons):
            issues.add("titles", "warn", "favicon-blocked", f"robots.txt keeps Google from loading the favicon ({path_of(shut[0])}): your results show a grey globe instead. Allow it")
        elif shapes and shapes <= {"webp", "avif"}:
            issues.add("titles", "warn", "favicon-format", f"The favicon is only a {'/'.join(sorted(shapes)).upper()} file: Google's list of favicon formats is about ICO, PNG, GIF, JPEG and the like. Add a PNG of 48x48 or more, or an .ico")
        sizes = [(i["width"], i["height"]) for i in icons if i.get("width") and i.get("height")]
        if icons and all(i.get("status") in (404, 410) for i in icons):
            issues.add("titles", "warn", "favicon-broken", f"The favicon file is missing (404): {icons[0].get('url') or home['icon_urls'][0]}")
        elif sizes and not any(abs(w - h) <= 0.03 * max(w, h) for w, h in sizes):
            issues.add("titles", "warn", "favicon-not-square", f"The favicon is {sizes[0][0]}x{sizes[0][1]}: Google needs a square one (at least 8x8, better over 48x48)")
        elif sizes and len(sizes) == len(icons) and max(w for w, _ in sizes) < 48 and not any(u.lower().split("?")[0].endswith(".svg") for u in home.get("icon_urls", [])):
            w = max(w for w, _ in sizes)
            issues.add("titles", "warn" if w < 8 else "info", "favicon-small", f"The largest favicon is {w}x{w}: Google {'needs at least 8x8' if w < 8 else 'accepts it'}, but advises more than 48x48 so that it looks sharp")
    logo = home.get("org_logo")
    if logo:
        info = check_og_image(normalize_url(logo, home["url"]) or logo, th)
        if robots is not None and same_site(info["url"], root) and not robots.image_allowed(info["url"])[0]:
            issues.add("structured-data", "warn", "logo-blocked", f"robots.txt keeps Google from loading the logo named in the markup ({path_of(info['url'])}): allow it")
        w, h = info.get("width"), info.get("height")
        if info.get("status") not in (200, 206) and "timed out" not in str(info.get("error")):
            issues.add("structured-data", "warn", "logo-unreachable", f"Organization logo {logo} not reachable ({info.get('status') or info.get('error')})")
        elif w and h and min(w, h) < 112:
            issues.add("structured-data", "warn", "logo-too-small", f"Organization logo is {w}x{h}; Google needs at least 112x112")
    same_as = [s for n in (home.get("_entity") or {}).get("nodes", []) for s in entity.strings(n.get("sameAs"))]
    with cf.ThreadPoolExecutor(max_workers=6) as pool:
        answers = dict(zip(same_as[:20], pool.map(lambda u: fetch(u, max_bytes=20000, timeout=10, retries=0).status if u.startswith("http") else 0, same_as[:20])))
    entity.check_brand_markup(home["_entity"], home["url"], answers, issues) if home.get("_entity") else None
    site["home_same_as"] = home.get("same_as", [])
    site["verification_meta"] = home.get("verification_meta", {})


def summarize(pages: dict, site: dict, issues: Issues, sitemap_urls: dict, th: dict, config: dict | None = None,
              disallowed: dict | None = None, robots: Robots | None = None, complete: bool = False, probe: bool = False, root: str = "") -> None:
    """Cross-page checks: duplicates, sitemap coverage, noindex patterns, robots-skipped URLs."""
    config = config or {}
    html_pages = {u: p for u, p in pages.items() if p.get("status") == 200 and not p.get("non_html") and not p.get("redirect_target")}
    indexable = {u: p for u, p in html_pages.items() if not p.get("noindex") and not p.get("forwards_to")}
    for field, item in (("title", "titles"), ("description", "titles")):
        groups, taken = defaultdict(list), set()
        for u, p in indexable.items():
            one = finer.paged_of(p.get("canonical") or u)  # two addresses with one canonical are one page; page 2, 3 … of a list may share its title
            if p.get(field) and (p[field].lower(), one) not in taken:
                taken.add((p[field].lower(), one))
                groups[p[field].lower()].append(u)
        for val, urls in groups.items():
            versions = lambda u: {(x or "").rstrip("/") for x in ((indexable[u].get("_checks") or {}).get("alternates") or {}).values()} - {u.rstrip("/")}  # noqa: E731
            urls = [u for n, u in enumerate(urls) if not any(v.rstrip("/") in versions(u) for v in urls[:n])]  # a name can be the same in two languages
            if len(urls) > 1:
                issues.add(item, "warn", f"duplicate-{field}", f"{len(urls)} pages share the same {field}: '{val[:70]}' ({', '.join(path_of(x) for x in urls[:5])})")
    noindexed = [u for u, p in html_pages.items() if p.get("noindex")]
    if noindexed:
        groups = Counter("/" + (split_url(u).path.strip("/").split("/")[0]) for u in noindexed)
        top = ", ".join(f"{g} ({n})" for g, n in groups.most_common(6))
        issues.add("crawlability", "info", "noindex-summary",
                   f"{len(noindexed)} of {len(html_pages)} reachable HTML pages are noindex: {top}. Fine for account/cart/legal pages; make sure products, categories and content you want found are not in this list.")
        sell = [u for u in noindexed if re.search(r"/(products?|shop|collections?|categor(y|ies)|store|pricing|services?)(/|$)", split_url(u).path)]
        acked = intentional_noindex(config)
        known = [u for u in sell if any(split_url(u).path.startswith(pfx) for pfx, _ in acked)]
        unknown = [u for u in sell if u not in known]
        if len(unknown) >= 3:
            issues.add("crawlability", "warn", "commercial-pages-noindex",
                       f"{len(unknown)} product/shop/category pages are noindex (e.g. {', '.join(path_of(u) for u in unknown[:3])}) — they can't appear in Google, Bing or AI shopping answers. Intended (pre-launch) or a leftover gate? "
                       "If intended, record it in .get-found/config.json: \"intentional_noindex\": [{\"path\": \"/products/\", \"reason\": \"pre-launch\"}]")
        if known:
            why = "; ".join(f"{pfx}{' (' + r + ')' if r else ''}" for pfx, r in acked)
            issues.add("crawlability", "info", "commercial-pages-noindex-intended",
                       f"{len(known)} product/shop/category pages are noindex as recorded in config.intentional_noindex: {why}")
    if sitemap_urls:
        sm = set((normalize_url(u) or u).rstrip("/") for u in sitemap_urls)
        for u, p in indexable.items():
            canon = (p.get("canonical") or u).rstrip("/")
            if u.rstrip("/") not in sm and canon == u.rstrip("/") and not site.get("sitemap", {}).get("unread"):
                if u.startswith("https://") and "http://" + u[8:].rstrip("/") in sm:
                    continue  # it is there, with http://: finer.py names that once for the whole file
                if NOT_FOR_SEARCH.search(split_url(u).path):
                    continue
                issues.add("sitemap", "warn", "missing-from-sitemap", f"Indexable page not in sitemap: {path_of(u)}", u)
        for u, p in pages.items():
            if u.rstrip("/") in sm:
                if u.startswith("http://") and (p.get("redirect_target") or "").rstrip("/") == "https://" + u[7:].rstrip("/"):
                    continue
                if p.get("noindex"):
                    issues.add("sitemap", "error", "sitemap-noindex", f"Sitemap lists a noindex page: {path_of(u)}", u)
                elif p.get("rate_limited") or p.get("refused"):
                    continue
                elif p.get("status") and p.get("status") != 200:
                    issues.add("sitemap", "error", "sitemap-non-200", f"Sitemap lists a URL returning {p['status']}: {path_of(u)}", u)
                    if not p.get("linked_from"):  # one fault, one line
                        issues.items[:] = [i for i in issues.items if not (i["code"] == f"http-{p['status']}" and i["url"] == u)]
                elif p.get("fragment"):
                    issues.add("sitemap", "warn", "sitemap-not-a-page", f"Sitemap lists {path_of(u)}, which answers with a piece of HTML instead of a page. Take it out of the sitemap", u)
                elif p.get("redirect_target"):
                    issues.add("sitemap", "warn", "sitemap-redirect", f"Sitemap lists a redirecting URL: {path_of(u)}", u)
                elif p.get("canonical") and p["canonical"].rstrip("/") != u.rstrip("/"):
                    issues.add("sitemap", "warn", "sitemap-non-canonical", f"Sitemap lists a non-canonical URL: {path_of(u)} (its canonical is {reach.beside(p['canonical'], u)})", u)
        by_norm = {(normalize_url(u) or u).rstrip("/"): v for u, v in sitemap_urls.items()}
        for u, p in indexable.items():
            lm, dm = by_norm.get(u.rstrip("/")), p.get("date_modified")
            if LISTING.search(split_url(u).path):
                continue  # a list changes with every new entry, whatever its own markup says
            if (lm and isinstance(dm, str) and parse_date(lm) and parse_date(dm) and lm[:10] != dm[:10]
                    and abs((parse_date(lm).date() - parse_date(dm).date()).days) > 1):  # one day apart is a time zone
                issues.add("sitemap", "info", "lastmod-datemodified-mismatch",
                           f"The sitemap says {path_of(u)} last changed on {lm[:10]}, the page's own markup says {dm[:10]}. Give both the day of the last real change: Google uses <lastmod> only where it proves right", u)
        lastmods = [v for v in sitemap_urls.values() if v]
        if len(sitemap_urls) > 5 and len(set(lastmods)) == 1:
            issues.add("sitemap", "warn", "sitemap-uniform-lastmod", "Every <lastmod> is identical — looks like build time, not real modification dates; search engines ignore untrustworthy lastmod")
        if not lastmods and sitemap_urls:
            issues.add("sitemap", "info", "sitemap-no-lastmod", "Sitemap has no <lastmod>; add accurate dates so engines re-crawl changed pages")
    pieces = [u for u, p in pages.items() if p.get("fragment") and p.get("linked_from") and not any(i["code"] in ("sitemap-not-a-page", "empty-answer") and i["url"] == u for i in issues.items)]
    if pieces:
        issues.add("crawlability", "info", "linked-not-a-page", f"{len(pieces)} linked addresses answer with a piece of HTML instead of a page: {', '.join(path_of(u) for u in pieces[:5])}. Fine for parts that a script loads; link people to whole pages")
    if disallowed:
        planned = [pfx for pfx, _ in intentional_noindex(config)]
        listed = set((normalize_url(x) or x).rstrip("/") for x in sitemap_urls)
        in_sm = [u for u in disallowed if (normalize_url(u) or u).rstrip("/") in listed]
        if in_sm:
            issues.add("sitemap", "warn", "sitemap-disallowed",
                       f"{len(in_sm)} sitemap URLs are disallowed by robots.txt (e.g. {', '.join(path_of(u) for u in in_sm[:3])}) — list only crawlable pages, or unblock them")
        linked = [u for u, d in disallowed.items() if d["linked_from"] and u not in in_sm and not any(split_url(u).path.startswith(p) for p in planned)]
        plain = [u for u in linked if "?" not in u and not checks.UTILITY.search(split_url(u).path)]
        front = {u for u in plain if any(split_url(x).path in ("", "/") for x in disallowed[u]["linked_from"]) and checks.SELLS.search(split_url(u).path)}
        if front:  # only here is it safe to say that customers should find the page
            issues.add("crawlability", "warn", "blocked-linked-page", f"The homepage links to {', '.join(sorted({path_of(u) for u in front})[:8])}, but robots.txt keeps Google from reading "
                       + ("it" if len(front) == 1 else "them") + ". Unblock what customers should find. Blocked on purpose? Record it in intentional_noindex in config.json")
        rest = list(dict.fromkeys(path_of(u) for u in sorted(linked, key=lambda u: u not in plain) if u not in front))
        if rest:
            issues.add("crawlability", "info", "robots-disallowed-linked",
                       f"{len(rest)} linked addresses are closed to Google by robots.txt and were not crawled: {', '.join(rest[:8])}. Fine for a cart, an account or internal tools; if a customer should find one of them, unblock it. "
                       "Google can't read a noindex on them either: to take a page out of the results, allow it and use noindex. --ignore-robots audits them anyway")
    home = next((p for u, p in html_pages.items() if split_url(u).path in ("", "/")), None)
    if home and home.get("forwards_to"):
        home = html_pages.get(home["forwards_to"]) or html_pages.get(home["forwards_to"].rstrip("/"))
    if home:
        guarded(issues, "the homepage's brand markup and icon", homepage_checks, home, root, robots, site, issues, th)
    listed = {(normalize_url(k) or k).rstrip("/"): v for k, v in issues.notes.get("alternates", {}).items()}
    for u, p in html_pages.items():
        if p.get("_checks") and u.rstrip("/") in listed:
            p["_checks"]["also_alternates"] = {**(p["_checks"].get("also_alternates") or {}), **{f"sitemap {n}": normalize_url(h, u) for n, (_, h) in enumerate(listed[u.rstrip("/")])}}
    guarded(issues, "links, languages and redirects across the site", checks.site_checks, root, pages, html_pages, robots, sitemap_urls, complete, config, issues, th, probe, disallowed)
    guarded(issues, "scripts and styles", behind.site_checks, root, html_pages, robots, issues)
    for i in issues.items:
        if i["code"] == "links-only-in-select" and not complete:  # a page that wasn't read may link to them
            i.update(severity="info", message=i["message"].replace(" can be reached only through a select box", " are linked only in a select box on the pages read so far") + ", unless other pages link to them")
    guarded(issues, "parameters, frames and sitemap dates", provable.site_checks, root, pages, html_pages, robots, sitemap_urls, issues)
    guarded(issues, "addresses that lead nowhere", reach.site_checks, root, pages, html_pages, robots, sitemap_urls, disallowed or {}, probe, issues)
    guarded(issues, "the same pages for other visitors", visitors.site_checks, root, html_pages, robots, issues, probe)
    guarded(issues, "logos on the other pages", other_logos, home, html_pages, issues, th)
    guarded(issues, "links and titles across the site", finer.site_rules, root, pages, html_pages, robots, sitemap_urls, issues)
    if listed:
        issues.notes["listed"] = list(sitemap_urls)
        guarded(issues, "the languages in the sitemap", finer.sitemap_languages, root, issues.notes["alternates"], html_pages, issues)
    guarded(issues, "near-copies", spam.site_checks, indexable, th, issues)
    guarded(issues, "rules of the documentation across the site", onpage.site_checks, root, html_pages, sitemap_urls, set(issues.notes.get("video_pages", {})), complete, issues)
    guarded(issues, "the sitemap beside the pages", sitemap_more.site_checks, root, html_pages, sitemap_urls, robots.sitemaps if robots else [], issues)
    guarded(issues, "the server and the page for missing addresses", site_more.site_checks, root, html_pages, robots, issues, th)
    guarded(issues, "further questions to the server", asked.site_checks, root, pages, html_pages, robots, sitemap_urls, any(i["code"] == "soft-404" and split_url(i.get("url") or root).path in ("", "/") for i in issues.items), issues)
    guarded(issues, "pages that don't belong here", spam.odd_pages, html_pages, issues)
    guarded(issues, "the business data", entity.check, {u: p for u, p in html_pages.items() if not p.get("forwards_to")}, site, issues, config, [pfx for pfx, _ in intentional_noindex(config)])


ITEM_ORDER = ["search-console", "bing-webmaster", "indexnow", "sitemap", "crawlability", "titles", "preview-images", "page-experience",
              "structured-data", "ai-readable", "ai-bots-allowed", "directories", "social-profiles", "keywords", "blog",
              "measurement", "rules-fresh"]
AUDITABLE = {"indexnow", "sitemap", "crawlability", "titles", "preview-images", "structured-data", "ai-readable", "ai-bots-allowed", "social-profiles"}


def rollup(all_issues: list, config: dict, nothing_read: bool = False) -> dict:
    items = {}
    for item in ITEM_ORDER:
        if item not in AUDITABLE and not (item == "page-experience" and any(i["item"] == item for i in all_issues)):
            continue  # page-experience: the audit can find faults, but only a speed test can pass it
        if item == "indexnow" and not (config.get("indexnow") or {}).get("key"):
            continue
        its = [i for i in all_issues if i["item"] == item]
        sev = Counter(i["severity"] for i in its)
        status = "fail" if sev["error"] else "warn" if sev["warn"] else "not checked" if nothing_read else "pass"
        items[item] = {"status": status, "errors": sev["error"], "warnings": sev["warn"], "info": sev["info"]}
    return items


def render_md(report: dict) -> str:
    L = [f"# get-found audit — {report['site']}", "", f"Generated {report['generated']} · {report['summary']['pages_crawled']} pages crawled · "
         f"{report['summary']['sitemap_urls']} sitemap URLs", "", "| Item | Status | Errors | Warnings |", "|---|---|---|---|"]
    for k, v in report["items"].items():
        L.append(f"| {k} | {v['status'].upper()} | {v['errors']} | {v['warnings']} |")
    if read := report.get("reading"):
        L += ["", f"Read by the assistant: {len(read['pages'])} pages, {read['findings']} findings (marked 'read')."]
    else:
        L += ["", "The pages' text has not been read yet: some faults need a reader (`reading.py show <this report>.json`)."]
    look = report["site_checks"].get("browser") or {}
    L += [f"Opened in a real browser: {look['opened']} of {look['of']} pages." if look.get("opened") else f"Not opened in a real browser ({look.get('why', 'older report')}): what scripts change was only read from their code."]
    L += ["", "## Issues", ""]
    order = {"error": 0, "warn": 1, "info": 2}
    grouped = defaultdict(list)
    for i in report["issues"]:
        grouped[(i["item"], i["severity"], i["code"])].append(i)
    for (item, sev, code), lst in sorted(grouped.items(), key=lambda kv: (order[kv[0][1]], kv[0][0])):
        L.append(f"- **[{sev}] {item} / {code}** ×{len(lst)}{' (read)' if any(i.get('by') for i in lst) else ''} — {lst[0]['message']}")
        if any(i.get("by") for i in lst):  # each has a reason of its own
            L += [f"  - {path_of(i['url'])}: {i['message']}" for i in lst[1:]]
            L.append(f"  - page of the first: {path_of(lst[0]['url'])}")
            continue
        if len({i["message"] for i in lst}) > 1 and all(i.get("url") for i in lst):  # they don't all say the same
            L += [f"  - {path_of(i['url'])}: {i['message'][:300]}" for i in lst[1:9]]
            L.append(f"  - page of the first: {path_of(lst[0]['url'])}" + (f"; {len(lst) - 9} more in the .json" if len(lst) > 9 else ""))
            continue
        urls = [path_of(i["url"]) for i in lst if i.get("url")]
        if urls:
            L.append(f"  - {'page' if len(urls) == 1 else 'pages'}: {', '.join(urls[:12])}{' …' if len(urls) > 12 else ''}")
    L += ["", "## AI & search bot access", "", "| Bot | Vendor | Category | Access |", "|---|---|---|---|"]
    for r in report["site_checks"].get("bots", []):
        acc = "allowed" if r["all_allowed"] else ("BLOCKED" if r["all_blocked"] else "partial")
        L.append(f"| {r['token']} | {r['vendor']} | {r['category']} | {acc} |")
    ent, loc = report["site_checks"].get("entity"), report["site_checks"].get("local")
    if ent and loc:
        why = f"{loc['source']}: {', '.join(loc['signals'])}" if loc["signals"] else loc["source"]
        L += ["", "## Business facts on the site", "", f"- Local business: {'yes' if loc['is_local'] else 'no'} ({why})"]
        for key, title in (("names", "Names"), ("phones", "Phones"), ("addresses", "Addresses"), ("same_as", "Declared in sameAs"),
                           ("maps_links", "Maps links"), ("profile_links", "Profile links")):
            if ent[key]:
                L.append(f"- {title}: {' · '.join(ent[key])}")
        L += ["", "Compare these with what search engines show for the brand (references/directories.md, Brand and entity probe)."]
    return "\n".join(L) + "\n"


def main():
    leave_none_running()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("site", nargs="?", help="site origin (default: site_url from .get-found/config.json)")
    ap.add_argument("--state", help="project state dir, e.g. .get-found (reads config, writes reports/)")
    ap.add_argument("--max-pages", type=int, default=150)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--max-seconds", type=int, default=None, help="end with a partial report after about this long (default: audit_max_seconds in thresholds.json; 0 = no limit)")
    ap.add_argument("--sitemap", action="append", help="sitemap URL(s); default from robots.txt or /sitemap.xml")
    ap.add_argument("--urls", nargs="*", help="audit only these URLs/paths (no crawling)")
    ap.add_argument("--out", help="output path prefix (default <state>/reports/audit-<ts>)")
    ap.add_argument("--probe-bots", action="store_true", help="also request the homepage with AI-bot user-agents to spot CDN/WAF blocks (hints only)")
    ap.add_argument("--no-browser", action="store_true", help="don't open the pages in the Chrome, Edge or Chromium on this computer to see what their scripts change")
    ap.add_argument("--ignore-robots", action="store_true", help="also crawl URLs robots.txt disallows for Googlebot")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    state_dir = find_state_dir(args.state) if args.state else None
    config = {}
    if state_dir:
        from _common import load_json
        config = load_json(state_dir / "config.json", default={}) or {}
    site = args.site or config.get("site_url")
    if not site:
        die("no site URL given and no site_url in config")
    root = normalize_url(site)
    if not root:
        die(f"invalid URL: {site}")
    root = urllib.parse.urlunsplit(split_url(root)._replace(path="/", query=""))
    th = load_reference("thresholds.json", state_dir)

    t0 = time.time()
    budget = th["audit_max_seconds"] if args.max_seconds is None else args.max_seconds
    set_time_limit(budget)
    iss = Issues()
    home = fetch(root)
    if home.error and not HUNG_UP.search(home.error) and not SILENT.search(home.error):
        die(f"cannot reach {root}: {home.error}")
    elsewhere = ""
    if home.error:
        set_time_limit(5)  # it hangs up on this audit or keeps silent: no use in asking for the rest again and again
    if home.status in (401, 403, 405, 406, 429) and split_url(root).hostname not in ("localhost", "127.0.0.1", "::1"):
        p = split_url(root)  # some firewalls refuse example.com to every tool but let it read www.example.com, where the site lives
        other = fetch(urllib.parse.urlunsplit(p._replace(netloc=p.netloc[4:] if p.netloc.startswith("www.") else "www." + p.netloc)), retries=0)
        home = other if other.ok and not bot_wall(other.text(), parse_html(other.text())) else home
    if home.final_url and home.final_url != root and same_site(home.final_url, root):
        root = urllib.parse.urlunsplit(split_url(home.final_url)._replace(path="/", query=""))
    elif home.ok and home.redirects and not same_site(home.final_url, root) and all(c in (301, 308) for c, _ in home.redirects):  # moved for good
        old, root = root, normalize_url(urllib.parse.urlunsplit(split_url(home.final_url)._replace(path="/", query="")))
        iss.add("crawlability", "info", "site-moved", f"{old} has moved for good to {root}, so this audit looks at {root}. Is that your address now? Put it into site_url in .get-found/config.json")

    elif home.redirects and not same_site(home.final_url or root, root):  # a choice made for this visitor, mostly by country
        elsewhere = normalize_url(home.final_url) or home.final_url
        set_time_limit(5)
    elif home.ok and not home.redirects:  # both hosts answer, and the homepage names the other one as the right one
        named = next((normalize_url(x.get("href", "").strip(), root) for x in parse_html(home.text()).links if x.get("rel", "").lower() == "canonical" and x.get("href")), None) or root
        if split_url(named).netloc != split_url(root).netloc and same_site(named, root):
            there = fetch(named)
            if there.ok and split_url(there.final_url).netloc == split_url(named).netloc:
                root, home = urllib.parse.urlunsplit(split_url(named)._replace(path="/", query="")), there

    site_info, robots = guarded(iss, "robots.txt, redirects and error pages", site_checks, root, th, state_dir, config, iss, args.probe_bots, home.ok, default=({"robots": {"assumed": True}}, Robots("")))
    sitemap_list = args.sitemap or config.get("sitemaps") or site_info["robots"].get("sitemaps") or [join_url(root, "/sitemap.xml")]
    declared = bool(args.sitemap or config.get("sitemaps") or site_info["robots"].get("sitemaps"))
    sitemap_urls, unread = read_sitemaps(sitemap_list, iss, th)
    if not declared and not sitemap_urls and not unread:
        for name in ("/sitemap_index.xml", "/sitemap-index.xml", "/wp-sitemap.xml"):
            there = fetch(join_url(root, name), timeout=12, retries=0, max_bytes=200_000)
            if there.status == 200 and re.search(rb"<(?:\w+:)?(?:sitemapindex|urlset)\b", there.body):
                iss.items[:] = [i for i in iss.items if i["code"] not in ("sitemap-unreachable", "robots-no-sitemap") and "answers with a web page" not in i["message"]]
                iss.add("sitemap", "warn", "robots-no-sitemap", f"The sitemap is at {name}, but robots.txt doesn't name it and /sitemap.xml doesn't exist, so search engines you haven't told won't find it: add 'Sitemap: {join_url(root, name)}' to robots.txt")
                sitemap_list, declared = [join_url(root, name)], True
                sitemap_urls, unread = read_sitemaps(sitemap_list, iss, th)
                break
    if not declared:  # /sitemap.xml was only a guess: "missing" below says it
        iss.items[:] = [i for i in iss.items if i["code"] != "sitemap-unreachable" and "answers with a web page" not in i["message"]]
    if unread:
        iss.add("sitemap", "info", "sitemap-partly-read", f"Read part of the sitemaps only ({len(unread)} files left, e.g. {unread[0]}): "
                "pages were not checked for being missing from the sitemap. Pass --sitemap <file> to check one of them")
    refused = [i for i in iss.items if i["code"] == "sitemap-not-checked"]
    if len(refused) > 2:
        iss.items[:] = [i for i in iss.items if i["code"] != "sitemap-not-checked"] + [{**refused[0], "message": f"{refused[0]['message']} (the same for {len(refused) - 1} more sitemap files)"}]
    broken = [i for i in iss.items if i["code"] == "sitemap-unreachable"]
    if len(broken) > 2:
        iss.items[:] = [i for i in iss.items if i["code"] != "sitemap-unreachable"]
        iss.add("sitemap", "error", "sitemap-unreachable", f"{len(broken)} sitemap files can't be read, e.g. {broken[0]['message'].removeprefix('Sitemap ')}" + (". The addresses have &amp; where a plain & belongs: robots.txt is not XML" if all("&amp;" in (i["url"] or "") for i in broken) else ""), broken[0]["url"])
    if not sitemap_urls and not unread and not any(i["code"] in ("sitemap-not-checked", "sitemap-invalid-xml", "sitemap-too-large", "sitemap-unknown-format") for i in iss.items):
        iss.add("sitemap", "warn", "sitemap-missing", f"No sitemap found (tried {', '.join(sitemap_list)}). Google can find a small, well-linked site without one; a larger or new site is found faster with it, and Bing uses its dates")
    site_info["sitemap"] = {"files": sitemap_list, "url_count": len(sitemap_urls), "unread": unread}
    off_host = [u for u in sitemap_urls if not same_site(u, root)]
    # the other host can agree in its own robots.txt: a Sitemap line there that names this file
    agreed = set()
    for host in list(dict.fromkeys(split_url(u).netloc for u in off_host))[:3]:
        there = fetch(f"https://{host}/robots.txt", timeout=10, retries=0, max_bytes=200_000)
        if there.ok and {normalize_url(s) for s in Robots(there.text()).sitemaps} & {normalize_url(s) for s in list(sitemap_list) + unread}:
            agreed.add(host)
    off_host = [u for u in off_host if split_url(u).netloc not in agreed]
    name = site_key(split_url(root).hostname or "").split(".")[0]
    abroad = [u for u in off_host if name in site_key(split_url(u).hostname or "").split(".") and not (split_url(u).hostname or "").endswith("." + site_key(split_url(root).hostname or ""))]
    if abroad:  # brand.ae beside brand.com
        iss.add("sitemap", "info", "sitemap-other-country", f"{len(abroad)} sitemap URLs are on another domain of the same name (e.g. {abroad[0]}). Google accepts this only if both are verified in Search Console, or the other domain's robots.txt names this sitemap (it doesn't)")
        off_host = [u for u in off_host if u not in set(abroad)]
    domain = site_key(split_url(root).netloc)
    siblings = [u for u in off_host if (split_url(u).netloc.lower()).endswith("." + domain)]
    off_host = [u for u in off_host if u not in siblings] if len(siblings) < 1000 else []
    if siblings:
        iss.add("sitemap", "info", "sitemap-subdomain", f"{len(siblings)} sitemap URLs are on a subdomain (e.g. {siblings[0]}). Google accepts this only if both hosts are verified in Search Console or the subdomain's robots.txt names this sitemap (it doesn't); otherwise give each host its own sitemap")
    if off_host:
        leak = next((u for u in off_host if re.search(r"^(localhost|127\.|10\.|192\.168\.)|(^|[.-])(staging|stage|dev|test|preview|local)([.-]|$)|\.(vercel|netlify|pages|herokuapp|myshopify)\.", split_url(u).hostname or "")), None)
        iss.add("sitemap", "warn", "sitemap-other-host", f"{len(off_host)} sitemap URLs are on another host (e.g. {leak or off_host[0]})" + (": a test address that got into the live sitemap?" if leak else ". Google accepts that only if both hosts are verified in Search Console, or the other host's robots.txt names this sitemap (it doesn't). If the site moved, list the new addresses in the new site's own sitemap"))

    if args.urls:
        seeds = [normalize_url(u, root) for u in args.urls]
        seeds = [s for s in seeds if s]
        only = True
    else:
        known = []
        if state_dir:
            from _common import load_json
            inv = (load_json(state_dir / "pages.json", default={}) or {}).get("pages", {})
            known = [u for u, rec in inv.items() if not rec.get("removed") and same_site(u, root)]
        seeds = [root] + [u for u in sitemap_urls if same_site(u, root)] + known  # known: re-check pages we tracked before
        seeds = list(dict.fromkeys(filter(None, (normalize_url(u) for u in seeds))))
        only = False
    exempt = set(seeds) if only else {root}
    max_pages = args.max_pages if not args.urls else len(seeds) * 2  # room for each URL's redirect target
    pages, truncated, disallowed = crawl(root, seeds, max_pages, args.workers, th, only,
                                         None if args.ignore_robots or site_info["robots"].get("assumed") else robots, exempt, 0.4 * budget)
    rushed = truncated and len(pages) < max_pages
    for p in pages.values():
        iss.items.extend(p.get("issues", []))
    for what, (took, u) in TOO_SLOW.items():
        iss.notes["stumbled"] = True
        iss.add("crawlability", "info", "check-not-done", f"The check of {what} took {took:.0f} seconds on {path_of(u)}, so it was left out on the other pages: their result is not complete. That is a fault of this audit, not of the site")
    guarded(iss, "the pages taken together", summarize, pages, site_info, iss, {u: v for u, v in sitemap_urls.items()} if not args.urls else {}, th, config, disallowed,
              None if site_info["robots"].get("assumed") else robots, not truncated and not args.urls, args.probe_bots, root)
    if args.no_browser or home.error or not home.ok:
        site_info["browser"] = {"opened": 0, "why": "switched off with --no-browser" if args.no_browser else "the site did not answer"}
    else:
        own = {" ".join(words(x)) for x in [pages.get(root, {}).get("title") or "", *(site_info.get("entity") or {}).get("names", [])] if x}
        site_info["browser"] = guarded(iss, "the pages in a real browser", rendered.site_checks, root, pages, own, min(th["browser_max_seconds"], time_left() - 4), iss, default={"opened": 0, "why": "this step failed"})
    if any(i["code"] == "profiles-undeclared" for i in iss.items):  # it already names the profiles to add
        iss.items[:] = [i for i in iss.items if i["code"] != "sameas-missing"]
    limited = [i for i in iss.items if i["code"] == "rate-limited"]
    if len(limited) > 2:
        iss.items[:] = [i for i in iss.items if i["code"] != "rate-limited"]
        iss.add("crawlability", "warn", "rate-limited", f"{len(limited)} pages (e.g. {path_of(limited[0]['url'])}) answered this audit with HTTP 429, too many requests, also when asked one at a time, so they were not checked. "
                "Search and AI crawlers may meet the same limit: Google treats 429 as a server error and crawls less. Look at the bot rules of the CDN or shop system, and run the audit again later", limited[0]["url"])
    small = [u for u, p in pages.items() if p.get("status") == 200 and not p.get("non_html") and not p.get("redirect_target")]
    if not truncated and not args.urls and len(small) < 10:  # Google: a small site whose pages all link to each other needs none
        for i in iss.items:
            if i["code"] in ("sitemap-missing", "robots-no-sitemap"):
                i["severity"] = "info"
    if any(i["code"] == "sitemap-missing" for i in iss.items):  # nothing to name in robots.txt yet: one fault, one line
        iss.items[:] = [i for i in iss.items if i["code"] != "robots-no-sitemap"]
    if time_left() <= 0:  # what this audit had no time for says nothing about the site
        iss.items[:] = [i for i in iss.items if OUT_OF_TIME not in i["message"]]
        rushed = truncated = True
    unread_site = not any(p.get("status") == 200 and not p.get("non_html") and not p.get("redirect_target") for p in pages.values())
    if unread_site and (home.error or home.status in (401, 403, 405, 406, 429) or any(p.get("refused") for p in pages.values())):
        how = f"took the connection twice and then sent nothing ({home.error})" if home.error and SILENT.search(home.error) else f"hung up on it ({home.error})" if home.error else "showed its bot protection instead" if home.ok else f"answered with {home.status}"
        # anything else found now would be about the firewall, not the site
        iss.items[:] = [] if home.error else [i for i in iss.items if i["code"] in ("robots-not-checked", "sitemap-not-checked", "bot-wall", "rate-limited") or i["code"].startswith("http-4")]
        iss.add("crawlability", "warn", "audit-refused", f"This audit could not read a single page: the site {how}. That says nothing about how it looks to visitors or to Google. Firewalls do this to tools they don't know. "
                "Open the site in a browser; if it opens there, let the user agent 'get-found-audit' through for the audit, or audit a local copy of the site", root)
    if elsewhere:
        unread_site = truncated = True
        iss.items[:] = []
        iss.add("crawlability", "warn", "audit-sent-elsewhere", f"{root} sends this audit on to {elsewhere}, another site, with a temporary redirect ({' → '.join(str(c) for c, _ in home.redirects)}). Shops do this by the visitor's country. "
                "So nothing on it was checked: run the audit from a computer in the right country, or on the address it leads to. If every visitor lands there, Google does too, and a move for good needs a 301", root)
    if rushed and not home.error and not elsewhere:
        iss.add("crawlability", "info", "audit-cut-short", f"The site {'limits how fast it may be read' if limited else 'answers slowly'}, so this audit stopped after {time.time() - t0:.0f} seconds with {len(pages)} pages read. The report is partial: run it again with --max-seconds 600 for the rest")

    shut = next((i for i in iss.items if i["code"] == "closed-for-now" and i.get("url") and split_url(i["url"]).path in ("", "/") and "503" in i["message"]), None)
    if shut and sum(1 for p in pages.values() if p.get("status") == 200) <= 2:
        shut["message"] += ". Everything else this audit saw belongs to the notice, not to your site, so it is left out: run the audit again when the site is back"
        iss.items = [shut]
        iss.notes["stumbled"] = True
    report = {
        "tool": "get-found-audit", "version": VERSION, "site": root, "requested_site": site, "generated": now_iso(),
        "partial": bool(args.urls) or unread_site or "stumbled" in iss.notes or any(i["code"] == "audit-cut-short" for i in iss.items),
        "truncated": truncated,
        "summary": {"pages_crawled": len(pages), "sitemap_urls": len(sitemap_urls), "seconds": round(time.time() - t0, 1),
                    "errors": sum(1 for i in iss.items if i["severity"] == "error"),
                    "warnings": sum(1 for i in iss.items if i["severity"] == "warn")},
        "items": rollup(iss.items, config, unread_site),
        "site_checks": site_info,
        "sitemap_lastmod": sitemap_urls,
        "robots_disallowed": disallowed,
        "issues": iss.items,
        "pages": [{k: v for k, v in p.items() if k not in ("links", "issues") and not k.startswith("_")} for p in pages.values()],
    }
    ts = time.strftime("%Y%m%d-%H%M%S")
    prefix = Path(args.out) if args.out else ((state_dir / "reports" / f"audit-{ts}") if state_dir
                                               else Path(tempfile.gettempdir()) / "get-found" / f"audit-{ts}")
    save_json(prefix.with_suffix(".json"), report)
    prefix.with_suffix(".md").write_text(render_md(report), encoding="utf-8")
    texts = prefix.with_suffix(".texts")
    save_json(texts, {"site": root, "generated": report["generated"], "files": iss.notes.get("as_built", {}), "pages": {u: p["_read"] for u, p in pages.items() if p.get("_read") and not p.get("redirect_target")}})
    if not args.quiet:
        s = report["summary"]
        print(f"get-found audit: {root} — {s['pages_crawled']} pages, {s['sitemap_urls']} sitemap URLs, {s['errors']} errors, {s['warnings']} warnings ({s['seconds']}s)")
        for k, v in report["items"].items():
            print(f"  {v['status'].upper():<5} {k:<16} {v['errors']} errors, {v['warnings']} warnings")
        if truncated:
            print(f"  note: stopped at {'--max-seconds ' + str(budget) if rushed else '--max-pages ' + str(args.max_pages)} with pages still queued; raise it for a full inventory "
                  "(ingest treats this as partial: site-wide items only get worse, never better; uncrawled pages are not marked removed)")
        print(f"report: {prefix.with_suffix('.json')}  |  {prefix.with_suffix('.md')}")
        print(f"next: read the pages, which no script can judge: reading.py show {prefix.with_suffix('.json')}")
    sys.exit(1 if report["summary"]["errors"] else 0)


if __name__ == "__main__":
    main()
