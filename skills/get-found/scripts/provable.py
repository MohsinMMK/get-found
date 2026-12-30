"""Faults that a page or two answers of the server prove by themselves, for audit.py (standard library only).

Nothing here goes by the wording of a page. Every code names its source in checks.SOURCES.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from collections import defaultdict

from _common import fetch, has_rule, normalize_url, parse_date, parse_html, path_of, robots_header, same_site, split_url, words

_AS = {"audio", "document", "embed", "fetch", "font", "image", "object", "script", "style", "track", "video", "worker"}
_JSON_SCRIPT = re.compile(r"<script\b([^>]*)>(.*?)</script", re.I | re.S)
_ASIDE = re.compile(r"[?&](?:page|paged|pg|p|offset|from|to|start|end|date|day|week|month|year|monat|jahr|tag|mois|mes|seite|pagina|lang|language|locale|hl|q|query|s|search|id|product|item|article|post|v|cat|category|tag|replytocom|share|amp|print|format|output|utm_\w+|ref|return\w*|redirect\w*|next|token)=", re.I)
_SERVICE = re.compile(r"log-?in|sign-?in|sign-?up|account|cart|basket|checkout|kasse|warenkorb|panier|admin|session|auth|order|search|print|download|unsubscribe|wishlist|cdn-cgi", re.I)


def schema_in_wrong_script(html: str, known: set) -> tuple[str, str] | None:
    """(the script's type, the schema.org type) of markup that stands in a script no search engine reads as markup."""
    for m in _JSON_SCRIPT.finditer(html):
        kind = re.search(r"\btype\s*=\s*[\"']?([^\"'\s>]*)", m.group(1), re.I)
        kind = kind.group(1).lower() if kind else ""
        if "schema.org" not in m.group(2)[:4000] or kind.split(";")[0] == "application/ld+json" or kind and "json" not in kind and kind != "text/plain":
            continue
        try:
            data = json.loads(m.group(2))
        except ValueError:
            continue
        for node in data if isinstance(data, list) else [data]:
            if isinstance(node, dict) and "schema.org" in str(node.get("@context")):
                inner = [node] + [x for x in node.get("@graph") or [] if isinstance(x, dict)]
                types = [str(t[0] if isinstance(t, list) and t else t) for x in inner if (t := x.get("@type"))]
                if types and not set(types) <= known:
                    return kind or "none", next(t for t in types if t not in known)
    return None


def page_facts(url: str, html: str, p, page, types: list, noindex: bool, th: dict, iss) -> dict:
    """page: the element tree of seen.py. Returns what site_checks needs."""
    # ---------- markup in the wrong kind of script
    wrong = None if noindex or any("ld+json" in s for s in p.inline_scripts) else schema_in_wrong_script(html, set(types))
    if wrong:
        iss.add("structured-data", "warn", "jsonld-wrong-script", f"The {wrong[1]} markup stands in a script " + (f"of type '{wrong[0]}'" if wrong[0] != "none" else "without a type")
                + ", so search engines don't read it as structured data. Write <script type=\"application/ld+json\">", url)
    # ---------- files fetched ahead without saying what they are
    bare = [l for l in p.links if "preload" in l.get("rel", "").lower().split() and l.get("href") and l.get("as", "").strip().lower() not in _AS]
    if bare:
        said = bare[0].get("as", "").strip()
        iss.add("page-experience", "warn", "preload-without-as", f"<link rel=\"preload\" href=\"{bare[0]['href'][:80]}\"> " + (f"has as=\"{said[:20]}\", which no browser knows" if said else "has no 'as' attribute")
                + ": the browser can't tell what the file is, gives it a low priority and may load it twice. Add as=\"image\", \"font\", \"style\" or \"script\"", url)
    if not page.els:
        return {}
    # ---------- pictures whose address stands only in srcset
    lone = [e for e in page.els if e.tag == "img" and e.a.get("srcset", "").strip() and "{{" not in e.a["srcset"] and not e.a.get("src", "").strip() and not any(u.tag in ("noscript", "template") for u in e.ups())]
    if lone:
        first = lone[0].a["srcset"].split(",")[0].split()[0] if lone[0].a["srcset"].split() else ""
        held = all(e.a["srcset"].strip().startswith("data:") for e in lone)  # a placeholder until a script has run
        iss.add("crawlability", "info" if held else "warn", "image-only-srcset", f"{len(lone)} pictures have no src, and only a script gives them their address. Google asks for a src in every <img>: put the address there and let loading=\"lazy\" do the waiting" if held else f"{len(lone)} pictures have a srcset but no src (e.g. {first[:80]}). Google asks for a src in every <img>, because not every crawler and browser reads srcset", url)
    # ---------- very many elements
    n = sum(1 for e in page.els if any(u.tag == "body" for u in e.ups())) if len(page.els) > th["dom_elements_max"] else 0
    if n > th["dom_elements_max"]:
        big = max((e for e in page.els if len(e.kids) > 60), key=lambda e: len(e.kids), default=None)
        where = f". The largest group: {sum(not isinstance(k, str) for k in big.kids)} elements directly inside <{big.tag}{'.' + min(big.names) if big.names else ''}>" if big is not None else ""
        iss.add("page-experience", "info", "dom-large", f"The page has {n:,} HTML elements; Lighthouse fails a page above {th['dom_elements_max']:,}. It takes longer to draw and answers taps later{where}. Split long lists over pages, or drop wrappers nobody needs", url)
    return {"frames": sorted({f for s in p.iframes if s and (f := normalize_url(s, url)) and same_site(f, url)})[:5]}


def alike(a: str, b: str) -> float:
    """How much of the words of two texts is shared, 0 to 1."""
    x, y = set(words(a)), set(words(b))
    return len(x & y) / len(x | y) if x and y else 0.0


def optional_parameters(root: str, html_pages: dict, robots, issues, most: int = 8) -> None:
    """/lamp?colour=red names itself as canonical although it is /lamp with one word changed."""
    todo = {}
    for u, p in html_pages.items():
        for l in p.get("links", []):
            bare = l.split("?")[0]
            if "?" in l and l.count("&") == 0 and same_site(l, root) and not _ASIDE.search(l) and bare not in todo and (bare in html_pages or bare.rstrip("/") in html_pages) and (robots is None or robots.allowed("Googlebot", l)[0]):
                todo[bare] = l
    wrong, sure = [], False  # sure: the very same text; a few other words may be a variant with a name of its own
    for bare, l in list(todo.items())[:most]:
        plain = html_pages.get(bare) or html_pages.get(bare.rstrip("/"))
        r = fetch(l, timeout=12, retries=0)
        if not r.ok or r.redirects or plain.get("noindex") or "html" not in r.headers.get("content-type", "").lower():
            continue
        q = parse_html(r.text())
        named = next((normalize_url(x.get("href", ""), l) for x in q.link_rel("canonical")), None)
        rules = ", ".join(q.meta_all("robots") + q.meta_all("googlebot") + [robots_header(r.headers.get("x-robots-tag", ""))]).lower()
        if named and named.rstrip("/") == l.rstrip("/") and not has_rule(rules, "noindex", "none") and (same := alike(" ".join(q.main_parts), " ".join(plain.get("_text_parts") or []))) >= 0.85:
            wrong.append((l, bare))
            sure = sure or same >= 0.98
    if wrong:
        issues.add("crawlability", "warn" if sure else "info", "canonical-own-parameter", f"{', '.join(path_of(l) for l, _ in wrong[:3])} names itself as canonical, although it shows nearly the same text as {path_of(wrong[0][1])}. Google then has several copies to choose from: "
                   "let every address with an optional parameter name the address without it", wrong[0][0])


def own_robots_groups(robots, issues) -> None:
    """A crawler with a group of its own reads only that group."""
    if robots is None:
        return
    general = [v for agents, rules in robots.groups if "*" in agents for k, v in rules if k == "disallow" and v]
    if not general or any(re.fullmatch(r"/\*?", v) for v in general):
        return  # everybody is shut out except those named: meant that way
    for name in ("Googlebot", "Bingbot"):
        own = [r for agents, rules in robots.groups if name.lower() in agents and "*" not in agents for r in rules]
        if not robots.has_specific_group(name) or any("*" in agents and name.lower() in agents for agents, _ in robots.groups):
            continue
        said = {v for _, v in own}
        lost = [v for v in dict.fromkeys(general) if v not in said and not any(k == "disallow" and v2 and v.startswith(v2) for k, v2 in own)]
        if lost and not (len(own) >= 5 and len(lost) < 0.5 * len(general)):
            issues.add("crawlability", "info", "robots-own-group", f"robots.txt has a group for {name}, and {name} reads only that one. So these rules for everybody don't hold for it: Disallow {', '.join(lost[:5])}{' …' if len(lost) > 5 else ''}. "
                       f"If {name} should keep out of there too, copy the rules into its group; if not, leave it as it is")


def redirects_into_closed(pages: dict, robots, issues) -> None:
    """A link that Google may follow, to an address it may not read."""
    if robots is None:
        return
    shut = []
    for u, p in pages.items():
        to = p.get("redirect_target")
        if to and p.get("linked_from") and same_site(to, u) and robots.allowed("Googlebot", u)[0] and not robots.allowed("Googlebot", to)[0] and not _SERVICE.search(split_url(to).path) and not _SERVICE.search(split_url(u).path):
            shut.append((u, to))
    if shut:
        u, to = shut[0]
        issues.add("crawlability", "info", "redirect-into-closed", f"{len(shut)} linked addresses redirect to a place that robots.txt closes, e.g. {path_of(u)} → {path_of(to)}: Google follows the link and has to stop there. Unblock the target if customers should find it, or link to a page that is open", u)


def dates_of_this_minute(sitemap_urls: dict, issues) -> None:
    """A sitemap that gives the time of the visit as the last change of every page."""
    now = dt.datetime.now(dt.timezone.utc)
    given = [(u, d) for u, v in sitemap_urls.items() if v and re.search(r"T\d\d:\d\d", v) and (d := parse_date(v))]
    fresh = [u for u, d in given if -120 <= (now - (d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc))).total_seconds() <= 900]
    if len(fresh) >= 3 and len(fresh) >= 0.8 * len([v for v in sitemap_urls.values() if v]):
        issues.add("sitemap", "warn", "sitemap-lastmod-now", f"{len(fresh)} of {len(sitemap_urls)} <lastmod> dates in the sitemap are the minute in which it was asked for: the server writes the time of the visit, not of the last change. "
                   "Google stops trusting such dates. Give each page the day its content last changed, or leave <lastmod> out")


def frames_without_leave(html_pages: dict, pages: dict, issues, most: int = 5) -> None:
    """Text in a frame counts for the page around it only if the frame's own page allows that."""
    where = defaultdict(list)
    for u, p in html_pages.items():
        for f in (p.get("_proof") or {}).get("frames", []):
            if not p.get("noindex"):
                where[f].append(u)
    for f, on in list(where.items())[:most]:
        r = fetch(f, timeout=12, retries=0)
        if not r.ok or "html" not in r.headers.get("content-type", "").lower():
            continue
        q = parse_html(r.text())
        rules = ", ".join(q.meta_all("robots") + q.meta_all("googlebot") + [robots_header(r.headers.get("x-robots-tag", ""))]).lower()
        n = len(words(" ".join(q.main_parts)))
        if has_rule(rules, "noindex", "none") and not has_rule(rules, "indexifembedded") and n >= 40:
            issues.add("crawlability", "info", "frame-noindex", f"{path_of(on[0])} shows {path_of(f)} in a frame ({n} words), and that page is noindex: Google leaves its text out of {path_of(on[0])} too. "
                       "If it should count there, add indexifembedded next to noindex, or put the text in the page itself", on[0])


def site_checks(root: str, pages: dict, html_pages: dict, robots, sitemap_urls: dict, issues) -> None:
    own_robots_groups(robots, issues)
    redirects_into_closed(pages, robots, issues)
    dates_of_this_minute(sitemap_urls, issues)
    frames_without_leave(html_pages, pages, issues)
    optional_parameters(root, html_pages, robots, issues)
