"""Questions to the server that a crawl along links doesn't ask, used by audit.py: the same page under another address, addresses that
don't exist, targets of hreflang and canonical, the robots.txt of other hosts.

Read only, a few requests for each question, all at the same time where one doesn't need the other.
"""
from __future__ import annotations

import concurrent.futures as cf
import re
import uuid
from collections import Counter, defaultdict

from _common import bot_wall, family, fetch, has_rule, header_links, join_url, normalize_url, parse_html, path_of, plain_port, robots_header, same_site, site_key, split_url, time_left, words
from onpage import ACTION, TEST_HOST, TRACKED, own_base
from robots import Robots

MOVED = (301, 302, 303, 307, 308)
WITH_NAME = re.compile(r"/[^/?]+$")
# hosts whose robots.txt says nothing about what a site shows
COUNTERS = re.compile(r"google-analytics|googletagmanager|doubleclick|googlesyndication|googleadservices|facebook\.|hotjar|clarity\.ms|cookiebot|onetrust|cookielaw|usercentrics|intercom|hubspot|hs-scripts|hsforms|recaptcha|gstatic|segment\.|sentry|newrelic|nr-data|"
                      r"optimizely|tiktok|pinterest|linkedin|twitter|bing\.com|matomo|plausible|klaviyo|mailchimp|zendesk|crisp\.chat|tawk\.to|drift|livechat|trustpilot|fonts\.googleapis|adservice|criteo|taboola|outbrain|yandex|stripe|paypal|klarna|datadog|cloudflareinsights", re.I)


def way(url: str, limit: int = 6, **more) -> dict:
    """{hops: [(status, from, to)], status, url, page} for an address, one redirect at a time."""
    hops, at = [], url
    for _ in range(limit):
        r = fetch(at, follow_redirects=False, retries=0, timeout=10, max_bytes=1_500_000, **more)
        to = r.headers.get("location", "") if r.status in MOVED else ""
        if not to:
            return {"hops": hops, "status": r.status, "url": at, "r": r, "error": r.error}
        nxt = plain_port(join_url(at, to))
        hops.append((r.status, at, nxt))
        at = nxt
    return {"hops": hops, "status": 0, "url": at, "r": r, "error": "too many redirects"}


def head_of(w: dict) -> dict | None:
    """What the page at the end of a way says about itself; None if it is no page."""
    r = w["r"]
    if r.status != 200 or "html" not in r.headers.get("content-type", "").lower():
        return None
    p = parse_html(r.text())
    if bot_wall(r.text(), p):
        return None
    rules = ",".join(p.meta_all("robots") + p.meta_all("googlebot") + [robots_header(r.headers.get("x-robots-tag", ""))]).lower()
    links = [l for l in p.links if l.get("hreflang")] + [l for l in header_links(r.headers.get("link", "")) if l.get("hreflang")]
    return {"title": (p.title or "").strip(), "noindex": has_rule(rules, "noindex", "none"), "canonical": normalize_url(next((l.get("href", "") for l in p.link_rel("canonical") if l.get("href")), ""), w["url"]) or "" if p.link_rel("canonical") else "",
            "languages": {(normalize_url(l.get("href", ""), w["url"]) or "").rstrip("/") for l in links}, "links": p.anchors, "words": words(p.visible_text()), "main": words(" ".join(p.main_parts))}


def bare(u: str) -> str:
    return (u or "").split("#")[0].rstrip("/")


def site_checks(root: str, pages: dict, html_pages: dict, robots, sitemap_urls: dict, soft_root: bool, issues) -> None:
    if time_left() < 25:
        return
    p = split_url(root)
    local = (p.hostname or "") in ("localhost", "127.0.0.1", "::1") or (p.hostname or "").endswith((".localhost", ".test"))
    live = {u: q for u, q in html_pages.items() if not q.get("forwards_to")}
    inner = sorted((u for u in live if split_url(u).path not in ("", "/") and "?" not in u), key=lambda u: (split_url(u).path.count("/"), u))
    folders: dict = {}
    for u in inner:
        folders.setdefault(split_url(u).path.strip("/").split("/")[0], u)
    sample = (list(folders.values()) + [u for u in inner if u not in folders.values()])[:4]
    todo = [(invented, (root, live, inner, soft_root, issues)), (language_targets, (root, pages, live, robots, issues)), (twin_addresses, (root, live, sample, issues)), (other_robots, (root, live, robots, issues)),
            (links_out, (root, live, issues)), (parameters, (root, live, sample, robots, issues)), (past_last_page, (root, live, robots, issues)), (site_search, (root, live, robots, issues)), (canonical_targets, (root, live, pages, issues)), (media_files, (root, live, robots, issues)),
            (changing_files, (root, live, issues))]
    if p.scheme == "https" and not local:
        todo += [(both_schemes, (root, sample, issues)), (robots_twice, (root, robots, issues))]
    from_links(root, pages, live, robots, sitemap_urls, issues)
    with cf.ThreadPoolExecutor(max_workers=6) as pool:
        jobs = [(f.__name__, pool.submit(f, *a)) for f, a in todo]
        for name, j in jobs:
            try:
                j.result(timeout=max(5, min(60, time_left())))
            except Exception as e:  # noqa: BLE001  one question that fails must not cost the others
                issues.add("crawlability", "info", "check-not-done", f"This audit could not finish one of its questions to the server ({name.replace('_', ' ')}: {type(e).__name__}). That says nothing about your site")


# ------------------------------------------------------------ answers that needed no question

def from_links(root, pages, live, robots, sitemap_urls, issues) -> None:
    acts, tracked, sizes = {}, {}, Counter()
    for u, p in live.items():
        for l in p.get("links", []):
            if ACTION.search(l) and same_site(l, root) and (robots is None or robots.allowed("Googlebot", l)[0]):
                acts.setdefault(l, u)
            if TRACKED.search(l) and same_site(l, root):
                tracked.setdefault(l, u)
    if acts:
        l, u = next(iter(acts.items()))
        issues.add("crawlability", "info", "links-do-something", f"{len(acts)} link{'s' if len(acts) > 1 else ''} do{'' if len(acts) > 1 else 'es'} something instead of leading to a page, e.g. {path_of(l)[:70]}, and crawlers may follow {'them' if len(acts) > 1 else 'it'}: wasted visits, and carts filled by robots. Use a <button> in a form, or close the address in robots.txt", u)
    if tracked:
        l, u = next(iter(tracked.items()))
        issues.add("crawlability", "info", "links-tracking", f"{len(tracked)} of the site's own links carry words for counting visits ({path_of(l)[:80]}). That makes a second address for the same page, and in your statistics the visit starts anew. Link the plain address; count clicks with an event", u)
    into = defaultdict(list)
    for u, p in pages.items():
        t = p.get("redirect_target")
        if t and same_site(t, root) and split_url(t).path not in ("", "/") and bare(t) != bare(u) and split_url(u).path.lower().rstrip("/") != split_url(t).path.lower().rstrip("/"):
            into[bare(t)].append(u)
    for t, us in into.items():
        last = lambda x: set(words(split_url(x).path.rsplit("/", 1)[-1].replace("-", " ")))  # noqa: E731
        if len(us) >= 4 and not any(last(u) & last(t) for u in us):
            issues.add("crawlability", "info", "redirects-to-one-page", f"{len(us)} old addresses ({', '.join(path_of(u) for u in us[:3])} …) all redirect to {path_of(t)}. Where that page doesn't replace the old one, Google treats the redirect as a page not found: send each to its real successor, or answer 404", us[0])
            break
    inner = [u for u in live if split_url(u).path not in ("", "/")]
    mute = [u for u in inner if not re.search(r"[^\W\d_]{3,}", re.sub(r"\.\w{2,5}$", "", split_url(u).path.rstrip("/").rsplit("/", 1)[-1])) or re.search(r"/(?=[0-9a-f-]*\d)[0-9a-f]{8,}(?:-[0-9a-f-]+)?/?$", split_url(u).path)]
    if len(inner) >= 5 and len(mute) >= 0.4 * len(inner) or len(mute) >= 5:
        issues.add("crawlability", "info", "address-says-nothing", f"{len(mute)} addresses are numbers or codes only, e.g. {path_of(mute[0])}. Google asks for words people understand, such as /oak-table: they show in the results. Keep the old addresses with a 301 if you change them", mute[0])
    clumsy = [u for u in inner if "_" in split_url(u).path and re.search(r"[a-z]_[a-z]", split_url(u).path, re.I)]
    if len(clumsy) >= 2:
        issues.add("crawlability", "info", "address-underscores", f"{len(clumsy)} addresses join their words with an underscore, e.g. {path_of(clumsy[0])}. Google recommends hyphens (-), which it reads as gaps between words. Use them for new pages; for old ones only if they are moved anyway", clumsy[0])
    orders = defaultdict(set)
    for p in live.values():
        for l in p.get("links", []):
            parts = [x for x in split_url(l).path.split("/") if x]
            if same_site(l, root) and "?" not in l and 3 <= len(parts) <= 6 and len(set(parts)) == len(parts):
                orders[tuple(sorted(parts))].add("/" + "/".join(parts))
    turned = next((sorted(v) for v in orders.values() if len(v) >= 2), None)
    if turned:
        issues.add("crawlability", "info", "address-order-twins", f"The same choice has two addresses with the folders in another order: {turned[0]} and {turned[1]}. Google sees two pages: keep one order for filters, and redirect the other")


# ------------------------------------------------------------ addresses that don't exist

def invented(root, live, inner, soft_root, issues) -> None:
    """Does every folder answer 404 to an address nobody made?"""
    if soft_root:
        return
    by = defaultdict(list)
    for u in inner:
        path = split_url(u).path
        by[path.rstrip("/").rsplit("/", 1)[0] or "/"].append(u)
    chosen = sorted((f for f in by if f != "/"), key=lambda f: -len(by[f]))[:5] + [split_url(u).path.rstrip("/") for u in inner if split_url(u).path.count("/") <= 2 and not re.search(r"\.\w{2,5}$", u)][:3]
    said = set()
    for f in list(dict.fromkeys(chosen))[:7]:
        like = split_url(by[f][0]).path if by.get(f) else ""
        end = (m.group(0) if (m := re.search(r"\.\w{2,5}$", like)) else "") or ("/" if like.endswith("/") else "")
        u = join_url(root, f"{f}/not-there-{uuid.uuid4().hex[:8]}{end}")
        w = way(u)
        h = head_of(w)
        if not h or h["noindex"] or not same_site(w["url"], root):
            continue
        at = bare(w["url"])
        kind = "home" if split_url(at).path in ("", "/") else "sent" if at != bare(u) else "stays"
        if kind == "sent" and split_url(at).path.startswith(f + "/") and at in {bare(x) for x in live}:
            continue  # the number in the address found the right page: that is how it should be
        if kind in said:
            continue
        said.add(kind)
        copy = next((x for x in by.get(f, []) if h["title"] and (live.get(x) or {}).get("title", "").strip() == h["title"]), None)
        if kind == "stays" and copy:  # the number in the address decides, the words behind it are never looked at
            if not h["canonical"] or bare(h["canonical"]) == bare(u):
                issues.add("crawlability", "warn", "address-any-words", f"Below {f}/ any last word shows the same page: {path_of(u)} was made up by this audit, answers 200 with '{h['title'][:50]}' and names no other address as canonical. Every misspelt link becomes one more copy for Google: redirect to the right address, or name it as canonical", copy)
        elif kind == "stays":
            issues.add("crawlability", "warn", "soft-404", f"Below {f}/ an address nobody made answers 200 instead of 404 ({path_of(u)}" + (f", titled '{h['title'][:50]}'" if h["title"] else "") + "). Every typing error and old link becomes a page for Google: let this template answer 404 when there is no entry", join_url(root, by[f][0]) if by.get(f) else None)
        else:
            issues.add("crawlability", "warn", "soft-404", f"Below {f}/ an address nobody made is sent on to {path_of(at)} with a {w['hops'][0][0]} instead of answering 404. Google treats that as a soft 404, and people wonder where their page is: answer 404, with a link to the list", join_url(root, by[f][0]) if by.get(f) else None)


def past_last_page(root, live, robots, issues) -> None:
    done = 0
    for u, p in live.items():
        for l in p.get("links", []):
            m = re.search(r"([?&](?:page|paged|pg|seite|pagina|p)=)(\d+)$|(/page/)(\d+)(/?)$", l, re.I)
            if not m or not same_site(l, root) or robots is not None and not robots.allowed("Googlebot", l)[0]:
                continue
            far = l[:m.start()] + (m.group(1) + "9999" if m.group(1) else m.group(3) + "9999" + m.group(5))
            w = way(far)
            h = head_of(w)
            if h and not h["noindex"] and bare(w["url"]) == bare(far):
                issues.add("crawlability", "info", "list-never-ends", f"The list goes on for ever: {path_of(far)} answers 200, though there is no such page. Answer 404 after the last page, so that Google doesn't keep empty lists", u)
                return
            done += 1
            if done >= 2:
                return
            break


# ------------------------------------------------------------ one page, several addresses

def both_schemes(root, sample, issues) -> None:
    """http:// and the other host name, tried on inner pages. The homepage has its own check."""
    p = split_url(root)
    alt = p.netloc[4:] if p.netloc.startswith("www.") else "www." + p.netloc
    known = " ".join(i["message"] for i in issues.items if i["code"] in ("http-not-redirected", "www-duplicate", "redirect-wrong-target", "certificate-invalid", "redirect-no-answer"))
    for start in ("http://" + p.netloc, "https://" + alt):
        if start in known or ("https://" + alt == start and "Both " in known):
            continue
        for u in sample[:3]:
            from_ = start + path_of(u)
            w = way(from_)
            if w["error"] or w["status"] in (401, 403, 405, 406, 429) or w["status"] >= 500:
                break
            if w["status"] == 200 and not w["hops"]:
                h = head_of(w)
                if h and bare(h["canonical"]) == bare(u) and start.startswith("https://"):
                    break  # not moved, but it says which address counts
                issues.add("crawlability", "warn", "http-not-redirected" if start.startswith("http://") else "www-duplicate", f"The homepage moves visitors to {p.scheme}://{p.netloc}, but {from_} answers 200 and stays there: the site is there twice. Redirect every address with a 301, not only the homepage", u)
                break
            if w["status"] == 200 and bare(w["url"]) != bare(u) and split_url(w["url"]).path in ("", "/"):
                issues.add("crawlability", "warn", "redirect-wrong-target", f"{from_} is sent to the homepage instead of to the same page at {u}: old links lose their target, and Google counts that as a page not found. Keep the path in the redirect", u)
                break
            if w["status"] == 404 and not w["hops"]:
                issues.add("crawlability", "warn", "redirect-wrong-target", f"{from_} answers 404, while {u} exists: links to that address lead nowhere. Redirect it with a 301 to the same path", u)
                break


def robots_twice(root, robots, issues) -> None:
    p = split_url(root)
    r = fetch(f"http://{p.netloc}/robots.txt", follow_redirects=False, retries=0, timeout=8)
    if r.status == 200 and "html" not in r.headers.get("content-type", "").lower() and robots is not None and robots.allowed("Googlebot", "/")[0] and not Robots(r.text()).allowed("Googlebot", "/")[0]:
        issues.add("crawlability", "warn", "robots-differ-by-address", f"http://{p.netloc}/robots.txt closes the whole site, while the https:// one is open: Google can't follow the redirects from your old http addresses. Redirect the http file too")


def twin_addresses(root, live, sample, issues) -> None:
    """The same page with and without a slash, as index file, in capitals, with a parameter."""
    twins, through, lower = [], None, None
    tries = []
    for u in sample[:4]:
        path = split_url(u).path
        if not re.search(r"\.\w{2,5}$", path):
            tries.append((u, u[:-1] if path.endswith("/") else u + "/", "slash"))
            if path.endswith("/"):
                tries.append((u, u + "index.html", "index"))
        if re.search(r"[a-z]", path) and len(tries) < 9:
            tries.append((u, join_url(root, path.upper() if path.count("/") == 1 else path[:1] + path[1:].capitalize()), "capitals"))
    home = next((u for u in live if split_url(u).path in ("", "/")), None)
    if home:
        tries += [(home, join_url(root, "/index.html"), "index"), (home, join_url(root, "/index.php"), "index")]
    for u, other, kind in tries[:14]:
        if any(k == kind for k, *_ in twins) and kind != "slash" or other in live:
            continue
        w = way(other)
        for status, a, b in w["hops"]:
            if a.startswith("https://") and b.startswith("http://") and not through:
                through = (a, b, u)
        h = head_of(w)
        if not h or w["hops"] or h["noindex"] or h["title"] != (live[u].get("title") or "").strip() or len(set(h["words"]) ^ set(words(" ".join(live[u].get("_text_parts") or [])))) > 0.4 * len(set(h["words"])) + 12:
            continue
        if h["canonical"] and h["canonical"] == (live[u].get("canonical") or ""):
            continue  # both name the same address already
        if bare(h["canonical"]) != bare(u) or kind == "slash" and h["canonical"] and h["canonical"].endswith("/") != u.endswith("/") and h["canonical"] == other and (live[u].get("canonical") or "") != other:
            twins.append((kind, u, other, h["canonical"]))
        elif kind == "slash" and h["canonical"] == other and (live[u].get("canonical") or "") == u and u != other:
            twins.append((kind, u, other, h["canonical"]))
    if through:
        issues.add("crawlability", "warn", "redirect-through-http", f"{through[0]} redirects to {through[1]}, without encryption, before it comes back to https. Browsers may warn, and each visit takes an extra step: let the server write https:// into its redirects (often a proxy setting)", through[2])
    for kind in dict.fromkeys(k for k, *_ in twins):
        rows = [t for t in twins if t[0] == kind]
        _, u, other, c = rows[0]
        name = f"names {'itself' if bare(c) == bare(other) and c else beside(c, u)} as canonical" if c else "names no canonical"
        what = {"slash": "with and without a slash at the end", "index": "under the name of its file", "capitals": "in capital letters"}[kind]
        issues.add("crawlability", "warn" if kind != "capitals" and c and bare(c) != bare(u) or kind == "slash" and c else "info", "address-twins", f"The same page answers {what}: {path_of(u)} and {path_of(other)} both say 200, and the second {name}. Google sees two pages and has to choose: redirect one to the other with a 301, or name one canonical on both", u)


def beside(url: str, page: str) -> str:
    return path_of(url) if split_url(url).netloc == split_url(page).netloc else url


def parameters(root, live, sample, robots, issues) -> None:
    home = [u for u in live if split_url(u).path in ("", "/")]
    if any(i["code"] == "canonical-own-parameter" for i in issues.items):
        return
    for u in (sample[:2] + home)[:3]:
        c = live[u].get("canonical") or ""
        if not c:
            continue
        w = way(u + ("&" if "?" in u else "?") + "utm_source=newsletter")
        h = head_of(w)
        if h and "utm_source" in h["canonical"]:
            issues.add("crawlability", "warn", "canonical-own-parameter", f"With a parameter behind it (…?utm_source=newsletter), {path_of(u)} names that long address as its canonical: every campaign and every share makes one more page for Google. Write the plain address into the canonical", u)
            return
    sorts = {}
    for u, p in live.items():
        for l in p.get("links", []):
            if same_site(l, root) and re.search(r"[?&](?:sort\w*|order\w*|dir|view|limit|per_?page|sortby|orderby|display|filter\w*)=|\?[^?]+=[^&]+&[^&]+=", l, re.I) and not ACTION.search(l) and not TRACKED.search(l) and (robots is None or robots.allowed("Googlebot", l)[0]):
                sorts.setdefault(split_url(l).path, (l, u))
    for l, u in list(sorts.values())[:3]:
        h = head_of(way(l))
        if h and not h["noindex"] and (not h["canonical"] or bare(h["canonical"]) == bare(l)):
            issues.add("crawlability", "info", "sorted-lists-open", f"Sorted or filtered copies of a list are open to Google: {path_of(l)[:80]} answers 200 and names {'itself as' if h['canonical'] else 'no'} canonical. Name the plain list as canonical, or keep such addresses out with robots.txt", u)
            return


def site_search(root, live, robots, issues) -> None:
    form = next((f for p in live.values() if (f := (p.get("_onpage") or {}).get("search"))), None)
    if not form:
        return
    term = next((w for p in live.values() for w in words(p.get("title") or "") if len(w) >= 4), "about")
    u = form[0].split("?")[0] + f"?{form[1]}={term}"
    if robots is not None and not robots.allowed("Googlebot", u)[0]:
        return
    w = way(u)
    h = head_of(w)
    if h and not h["noindex"] and same_site(w["url"], root) and form[1] + "=" in w["url"] and (not h["canonical"] or bare(h["canonical"]) == bare(w["url"])):
        issues.add("crawlability", "info", "search-pages-open", f"The site's own search results may be shown in Google ({path_of(u)[:70]} has no noindex, and robots.txt allows it). Google asks to keep them out: anybody can link to a search for anything, and Google would find your site full of near-empty lists. Give them a noindex")


# ------------------------------------------------------------ targets of hreflang and canonical

def language_targets(root, pages, live, robots, issues) -> None:
    get = lambda u: pages.get(u) or pages.get(u.rstrip("/")) or pages.get(u.rstrip("/") + "/")  # noqa: E731
    named, told = defaultdict(list), set()
    for u, p in live.items():
        if p.get("canonical") and bare(p["canonical"]) != bare(u) and not p.get("noindex"):
            alts = {c: t for c, t in ((p.get("_checks") or {}).get("alternates") or {}).items() if t and c != "x-default"}
            other = next((c for c, t in alts.items() if bare(t) == bare(p["canonical"])), None)
            own = (p.get("lang") or next((c for c, t in alts.items() if bare(t) == bare(u)), ""))[:2].lower()
            if other and own and other[:2].lower() != own:
                issues.add("crawlability", "warn", "canonical-other-language", f"{path_of(u)} is the '{own}' version, but names the '{other}' version {beside(p['canonical'], u)} as its canonical: this asks Google to drop the '{own}' page. Each language names itself as canonical; hreflang joins them", u)
                told.add(bare(u))
            continue
        for code, t in ((p.get("_checks") or {}).get("alternates") or {}).items():
            if t and bare(t) != bare(u):
                named[t].append((u, code))
    asked, found = 0, defaultdict(list)
    for t, on in named.items():
        u, code = on[0]
        q = get(t) if same_site(t, root) else None
        back = None
        if q:
            if bare(t) in told or q.get("status") in (404, 410) or q.get("fetch_failed") or q.get("refused") or q.get("rate_limited"):
                continue
            why = f"redirects to {beside(q['redirect_target'], u)}" if q.get("redirect_target") and bare(q["redirect_target"]) != bare(t) else "carries a noindex" if q.get("noindex") else f"answers {q['status']}" if (q.get("status") or 0) >= 500 else \
                f"names {beside(q['canonical'], u)} as its canonical" if q.get("canonical") and bare(q["canonical"]) != bare(t) else ""
        else:
            if same_site(t, root) and robots is not None and not robots.allowed("Googlebot", t)[0]:
                found["is closed to Google in robots.txt"].append((t, u, code))
                continue
            if asked >= 10 or time_left() < 20:
                continue
            asked += 1
            w = way(t)
            if w["error"] or w["status"] in (401, 403, 404, 405, 406, 410, 429):
                continue
            h = head_of(w)
            lasting = w["hops"] and all(s in (301, 308) for s, *_ in w["hops"])
            why = f"redirects to {beside(w['url'], u)}" if lasting and bare(w["url"]) != bare(t) else f"answers {w['status']}" if w["status"] >= 500 else "carries a noindex" if h and h["noindex"] else \
                f"names {beside(h['canonical'], u)} as its canonical" if h and not w["hops"] and h["canonical"] and bare(h["canonical"]) != bare(t) and bare(re.sub('^http:', 'https:', h["canonical"])) != bare(t) else ""
            back = h and not w["hops"] and not why and bare(u) not in {bare(x) for x in h["languages"]} and not same_site(t, root)
        if why:
            found[why].append((t, u, code))
        elif back and not any(i["code"] == "hreflang-no-return" and t in i["message"] for i in issues.items):
            issues.add("crawlability", "warn", "hreflang-no-return", f"{path_of(u)} names {t} as its {code} version, but that page doesn't name it back, so Google ignores the pair", u)
    for why, rows in list(found.items())[:6]:
        t, u, code = rows[0]
        issues.add("crawlability", "warn", "hreflang-bad-target", f"{path_of(u)} names {beside(t, u)} as its {code} version, but that address {why}. Google uses only the final address of a page that may be shown: name that one" + (f" (the same on {len(rows) - 1} more)" if len(rows) > 1 else ""), u)


def canonical_targets(root, live, pages, issues) -> None:
    """Canonicals that name another site, or a page of this site that the crawl didn't see."""
    get = lambda u: pages.get(u) or pages.get(u.rstrip("/")) or pages.get(u.rstrip("/") + "/")  # noqa: E731
    seen = defaultdict(list)
    for u, p in live.items():
        c = p.get("canonical")
        if c and not p.get("noindex") and bare(c) != bare(u) and not (same_site(c, root) and get(c)):
            seen[c].append(u)
        elif c and get(c) and get(c) is not p and bare(c) != bare(u):
            q = get(c)
            if q.get("status") == 200 and not q.get("noindex") and q.get("canonical") and bare(q["canonical"]) not in (bare(c), ""):
                issues.add("crawlability", "warn", "canonical-chain", f"{path_of(u)} names {path_of(c)} as canonical, and that page names {beside(q['canonical'], u)}: Google has to guess. Name the last address on all of them", u)
    for c, us in list(seen.items())[:6]:
        w = way(c)
        h = head_of(w)
        u = us[0]
        if same_site(c, root):
            if h and not w["hops"] and h["noindex"]:
                issues.add("crawlability", "error", "canonical-bad-target", f"Canonical of {path_of(u)} points to {beside(c, u)}, which carries a noindex: Google is asked to show a page that says it doesn't want to be shown. Name the page itself, or take the noindex away there", u)
            elif h and not w["hops"] and h["canonical"] and bare(h["canonical"]) not in (bare(c), bare(u)):
                issues.add("crawlability", "warn", "canonical-chain", f"{path_of(u)} names {path_of(c)} as canonical, and that page names {beside(h['canonical'], u)}: Google has to guess. Name the last address on both", u)
            continue
        if TEST_HOST.search(split_url(c).netloc.lower()) and any(i["code"] == "links-test-host" and i["url"] == u for p in live.values() for i in p.get("issues", [])):
            continue
        gone = bool(w["error"] and re.search(r"nodename|not known|getaddrinfo|refused|No address", w["error"])) or w["status"] in (404, 410)
        if w["hops"] and same_site(w["url"], root):
            issues.add("crawlability", "warn", "canonical-old-address", f"{len(us)} page{'s' if len(us) > 1 else ''} still name{'' if len(us) > 1 else 's'} the old address {c[:80]} as canonical, which redirects back here. After a move, write the new address into the canonical", u)
        elif gone:
            issues.add("crawlability", "error", "canonical-bad-target", f"Canonical of {path_of(u)} names another site, {c[:80]}, which " + (f"answers {w['status']}" if w["status"] else "doesn't exist") + ": this asks Google to show a page that isn't there instead of yours. Name the page itself", u)
        elif h and live[u].get("_main_words") and len(set(h["main"]) & set(live[u]["_main_words"])) < 0.4 * len(set(live[u]["_main_words"])):
            issues.add("crawlability", "warn", "canonical-other-site", f"Canonical of {path_of(u)} names a page of another site with other content ({c[:80]}): this asks Google to drop your page in its favour. If you didn't write that, look for a leftover of a theme or a break-in", u)


# ------------------------------------------------------------ other hosts

def other_robots(root, live, robots, issues) -> None:
    """The robots.txt of the hosts that scripts, styles and pictures come from, and of the site's own subdomains."""
    files, base = defaultdict(lambda: defaultdict(list)), own_base(split_url(root).netloc.lower())
    links = Counter()
    where = {}
    for u, p in live.items():
        c = p.get("_checks") or {}
        for kind, urls in (("file", (p.get("_onpage") or {}).get("files") or c.get("resources", [])), ("picture", c.get("image_urls", []))):
            for f in urls:
                host = split_url(f).netloc.lower()
                if f.startswith("http") and not same_site(f, root) and not COUNTERS.search(host):
                    files[host][kind].append((f, u))
        for h in (p.get("_onpage") or {}).get("outside", []):
            host = split_url(h).netloc.lower()
            if base and host.endswith("." + base) and site_key(host) != site_key(split_url(root).netloc):
                links[host] += 1
                where.setdefault(host, u)
    for host, kinds in sorted(files.items(), key=lambda x: -sum(len(v) for v in x[1].values()))[:7]:
        any_file = next(iter(kinds.values()))[0][0]
        r = fetch(f"{split_url(any_file).scheme}://{host}/robots.txt", retries=0, timeout=8, max_bytes=500_000)
        if r.status in (429,) or r.status >= 500:
            issues.add("crawlability", "info", "resources-blocked", f"{host} serves parts of your pages, and its robots.txt answers {r.status}: Google may then load nothing from there. Let it answer 200, or 404 if there is none", next(iter(kinds.values()))[0][1])
            continue
        if not r.ok or "html" in r.headers.get("content-type", "").lower():
            continue
        rules = Robots(r.text())
        shut = [(f, u) for f, u in kinds.get("file", []) if not rules.allowed("Googlebot", f)[0]]
        if shut:
            f, u = shut[0]
            few = (live[u].get("word_count") or 0) < 100
            issues.add("crawlability", "warn" if few or f.split("?")[0].endswith(".css") else "info", "resources-blocked", f"The robots.txt of {host} keeps Google from loading {path_of(f)[:70]}, which {path_of(u)} needs" + (": the page has little text without it, so Google may see it as empty" if few else "")
                       + ". Allow it there, or serve the file from your own address if it changes what the page shows", u)
        shut = [(f, u) for f, u in kinds.get("picture", []) if not rules.image_allowed(f)[0]]
        if shut:
            f, u = shut[0]
            issues.add("crawlability", "warn" if len({x for x, _ in shut}) >= 3 or own_base(host) == base and base or len(shut) == len(kinds["picture"]) else "info", "images-blocked", f"The robots.txt of {host} keeps Google from loading {len({x for x, _ in shut})} of your pictures, e.g. {f[:90]}: they can't appear in Google Images or beside your results. Allow them there", u)
    for host in [h for h, _ in links.most_common(4)]:
        r = fetch(f"https://{host}/robots.txt", retries=0, timeout=8, max_bytes=500_000)
        if r.status == 429:  # often a check that lets known crawlers through
            issues.add("crawlability", "info", "subdomain-closed", f"Your pages link to {host}, whose robots.txt was refused to this audit (429). If Google gets that answer too, it crawls nothing there: look at the robots.txt report of {host} in Search Console", where[host])
        elif r.status >= 500:
            issues.add("crawlability", "warn", "subdomain-closed", f"Your pages link to {host}, whose robots.txt answers {r.status}: Google then crawls nothing there. Repair it, or let it answer 404", where[host])
        elif r.ok and "html" not in r.headers.get("content-type", "").lower() and not Robots(r.text()).allowed("Googlebot", "/")[0] and re.match(r"(?:blog|shop|store|www|news|magazin\w*|help|support|docs)\.", host):
            issues.add("crawlability", "info", "subdomain-closed", f"Your pages link to {host}, whose robots.txt closes the whole of it to Google. Fine if nobody should find it by searching; otherwise a leftover from its construction: open it", where[host])


def links_out(root, live, issues) -> None:
    """Links and buttons that still name the address the site had before."""
    hosts = defaultdict(lambda: ["", set()])
    name = re.sub(r"\W", "", (own_base(split_url(root).netloc) or split_url(root).netloc).split(".")[0])
    for u, p in live.items():
        for h in (p.get("_onpage") or {}).get("outside", []):
            host = split_url(h).netloc.lower()
            if not re.search(r"(?:^|\.)(?:facebook|instagram|twitter|x|youtube|linkedin|pinterest|tiktok|google|apple|whatsapp|wa|t|amazon|wikipedia|github|vimeo|spotify|trustpilot|tripadvisor|goo|bit|paypal|cloudflare|shopify|wordpress)\.\w+$|\.gov|\.edu", host):
                hosts[host][0] = hosts[host][0] or h
                hosts[host][1].add(u)
    likely = sorted(hosts.items(), key=lambda x: (name[:6] not in x[0].replace("-", ""), -len(x[1][1])))[:6]
    for host, (h, on) in likely:
        if len(on) < 2 and len(live) > 3 and name[:6] not in host.replace("-", ""):
            continue
        w = way(h, method="GET")
        if w["hops"] and same_site(w["url"], root) and w["status"] == 200:
            u = sorted(on)[0]
            if family(split_url(h).hostname or "") == family(split_url(root).hostname or ""):
                issues.add("crawlability", "info", "links-old-address", f"{len(on)} page{'s' if len(on) > 1 else ''} link to {h[:80]}, which only leads back to {path_of(w['url'])} here. Link that page straight away: each redirect costs time", u)
                return
            issues.add("crawlability", "warn", "links-old-address", f"{len(on)} page{'s' if len(on) > 1 else ''} link to {h[:80]}, the site's old address, which redirects back here. After a move, link the new address straight away: each redirect costs time, and the old name won't be yours for ever", u)


# ------------------------------------------------------------ files

def media_files(root, live, robots, issues) -> None:
    """Films named in the HTML, linked papers and pictures: are they there, open to Google and sent as what they are?"""
    films, papers, pics = {}, {}, {}
    for u, p in live.items():
        for f in (p.get("_onpage") or {}).get("media", []):
            films.setdefault(f, u)
        for f in (p.get("_reach") or {}).get("files", []):
            if f and same_site(f, root):
                papers.setdefault(f, u)
        for f in ((p.get("_checks") or {}).get("image_urls") or [])[:4]:
            if same_site(f, root):
                pics.setdefault(f, u)
    seen = {"broken": False, "type": False, "noindex": []}
    for f, u in list(films.items())[:10]:
        if robots is not None and same_site(f, root) and not robots.allowed("Googlebot", f)[0]:
            issues.add("crawlability", "warn", "video-file-blocked", f"robots.txt keeps Google from {path_of(f)[:80]}, which a video on this page needs: Google can't show the video without its file and its picture. Allow it", u)
            break
        r = fetch(f, method="HEAD", retries=0, timeout=8)
        if r.status in (404, 410) and fetch(f, retries=0, timeout=8, range_bytes=1000, max_bytes=2000).status in (404, 410):
            issues.add("crawlability", "warn", "video-file-broken", f"A <video> on this page names {f[:90]}, which isn't there ({r.status}): the player stays empty. Correct the address", u)
            break
    good = {"pdf": r"pdf", "docx?": r"word|officedocument|octet", "xlsx?": r"excel|sheet|octet", "jpe?g": r"image/", "png": r"image/", "webp": r"image/", "gif": r"image/", "avif": r"image/", "csv": r"csv|text/plain|excel|octet"}
    todo = list(papers.items())[:8] + list(pics.items())[:12]
    with cf.ThreadPoolExecutor(max_workers=6) as pool:
        for (f, u), r in zip(todo, pool.map(lambda x: fetch(x[0], method="HEAD", retries=0, timeout=8), todo)):
            if r.status != 200:
                continue
            ctype, want = r.headers.get("content-type", "").lower(), next((v for k, v in good.items() if re.search(rf"\.{k}$", split_url(f).path, re.I)), None)
            if want and ctype and not re.search(want, ctype) and not seen["type"]:
                seen["type"] = True
                page = "html" in ctype
                issues.add("crawlability", "warn", "file-wrong-type", f"{path_of(f)[:80]} arrives as '{ctype[:40]}'" + (": a web page comes instead of the file, probably the site's 'not found' page with status 200. Put the file back, or answer 404" if page else ", which is not what it is: browsers and Google may not read it. Send the right Content-Type"), u)
            if f in pics and has_rule(robots_header(r.headers.get("x-robots-tag", "")).lower(), "noindex", "none"):
                seen["noindex"].append((f, u))
    if seen["noindex"]:
        f, u = seen["noindex"][0]
        issues.add("crawlability", "warn", "image-noindex", f"{len(seen['noindex'])} of the pictures this audit asked for are sent with X-Robots-Tag: noindex, e.g. {path_of(f)[:80]}: Google keeps them out of Google Images and may not show them beside your results. Often a rule for a whole folder: remove it", u)


def changing_files(root, live, issues) -> None:
    home = next((u for u in live if split_url(u).path in ("", "/")), None)
    was = [f for f in ((live.get(home) or {}).get("_onpage") or {}).get("files", []) if same_site(f, root)] if home else []
    if not was:
        return
    r = fetch(home, retries=0, timeout=10)
    if not r.ok:
        return
    q = parse_html(r.text())
    now = {normalize_url(x, home) for x in q.script_files + q.resources if x}
    lost = [f for f in was if f not in now and any(n and n.split("?")[0] == f.split("?")[0] for n in now)]
    if lost:
        issues.add("crawlability", "info", "file-address-changes", f"{len(lost)} scripts or stylesheets have a new address at every visit (e.g. {path_of(lost[0])[:70]}): browsers and Google can never use the copy they already have. Change that number only when the file changes", home)
