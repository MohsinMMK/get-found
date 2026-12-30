"""Head, robots rules, addresses and leftovers: small checks for audit.py that rest on one plain sentence in Google's docs (standard library only).

Sources are listed per code in checks.SOURCES.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from _common import fetch, has_rule, PageParser, split_url, normalize_url, parse_date, path_of, same_site, today

# Google's robots meta page, plus the ones Bing documents; anything else is ignored without a warning
ROBOTS_RULES = {"all", "index", "follow", "noindex", "nofollow", "none", "nosnippet", "indexifembedded", "max-snippet", "max-image-preview", "max-video-preview", "notranslate",
                "noimageindex", "unavailable_after", "noarchive", "nocache", "noodp", "noydir", "noai", "noimageai", "nositelinkssearchbox", "notranslate"}
LEFTOVER = re.compile(r"\{\{[^{}]{0,80}\}\}|\{%[^%]{0,80}%\}|<%[^%]{0,80}%>|\$\{\w+\}|\[object Object\]|\blorem ipsum\b|^\W*(?:undefined|null|(?-i:NaN))\b|\b(?:undefined|(?-i:NaN))\W*$|%%\w+%%|(?-i:\bTODO\b)(?!\s*(?:lists?|apps?|リスト|列表|清单)\b)|\[(?:city|keyword|brand|title|name)\]", re.I)
RAW_CODE = re.compile(r"&(?:amp;)?(?:amp|quot|nbsp|apos|[lr]squo|[lr]dquo|[nm]dash|hellip|pound|euro|[aeiou]acute|#0?\d{2,5}|#x[0-9a-f]{2,4});", re.I)
GARBLED = re.compile(r"Ã[\u0080-\u00bf©¨¼¶¤±³¡]|â€[™œ“”\u009d˜¦]|Â[£©®°·]|\ufffd")
SESSION = re.compile(r"(?:[?&;](?:phpsessid|jsessionid|sessionid|session_id|sid|aspsessionid\w*)=)\w{8,}", re.I)
_CLIENT = r"(?:window\.|document\.|self\.|top\.)?location(?:\.href)?\s*=(?!=)|location\.(?:replace|assign)\s*\("


def robots_rules(value: str) -> list[str]:
    """Rules in a robots meta value that no search engine documents (a date in unavailable_after may hold commas and colons)."""
    value = re.sub(r"unavailable_after\s*:.*", "unavailable_after", value, flags=re.I | re.S)
    names = [x.split(":")[0].strip().lower() for x in value.split(",")]
    return [n for n in names if n and n not in ROBOTS_RULES]


def gone_after(value: str):
    m = re.search(r"unavailable_after\s*:\s*([^<]+)", value, re.I)
    if not m:
        return None
    raw = m.group(1).strip()
    d = parse_date(raw.split(",")[0].strip())
    if not d:
        import email.utils
        try:
            d = email.utils.parsedate_to_datetime(re.sub(r"-(\w{3})-", r" \1 ", raw))
        except (TypeError, ValueError, IndexError):
            return None
    return d.date()


def forwards_to(p: PageParser, url: str, n_words: int, header: str = "") -> str:
    """Where a page without content of its own sends everybody: a refresh, or a script beside a link for those without scripts."""
    if n_words >= 40 or p.headings and n_words >= 15:
        return ""
    for content in [m.get("content", "") for m in p.metas if m.get("http-equiv", "").lower() == "refresh"] + [header, p.noscript_refresh]:
        m = re.match(r"\s*(\d+)\s*[;,]\s*url\s*=\s*['\"]?([^'\"]+)", content or "", re.I)
        if m and int(m.group(1)) <= 10:
            to = normalize_url(m.group(2).strip(), url)
            return to if to and to.split("#")[0].rstrip("/") != url.split("#")[0].rstrip("/") else ""
    ways = {to for a in p.anchors if (to := normalize_url(a, url)) and to.rstrip("/") != url.rstrip("/")}
    if len(ways) == 1 and not p.root_containers and any(re.search(_CLIENT, s) for s in p.inline_scripts):
        return ways.pop()
    return ""


_PRIVATE = re.compile(r"/(?:account|cart|basket|checkout|login|log-in|signin|my-|orders?|admin|profile|customers?|members?)\b", re.I)


def head_and_styles(url: str, p, html: str, headers: dict, sheets: list[str], iss) -> None:
    """Small things in the answer's header, the head and the site's own stylesheets."""
    adult = next((v.strip() for k in ("rating",) for v in p.meta_all(k) if re.fullmatch(r"\s*(?:adult|mature|restricted|RTA-5042-1996-1400-1577-RTA)\s*", v, re.I)), "")
    if adult:
        iss.add("crawlability", "info", "marked-adult", f"The page carries <meta name=\"rating\" content=\"{adult}\">: Google then treats it as sexually explicit, and SafeSearch leaves it out for most people. Remove the tag, unless the page really is", url)
    if re.search(r"\bno-store\b", headers.get("cache-control", ""), re.I) and not headers.get("set-cookie") and not re.search(r"type\s*=\s*[\"']?password", html, re.I) and not _PRIVATE.search(split_url(url).path):
        iss.add("page-experience", "info", "no-store", "The page is sent with Cache-Control: no-store, which is meant for private data: the browser may have to load it anew when people press Back. For a page that is the same for everybody, no-cache or a short max-age does the job", url)
    css = [re.sub(r"/\*.*?\*/", "", s, flags=re.S) for s in sheets]
    more = [m for s in css for m in re.findall(r"@import\s+(?:url\(\s*)?['\"]?([^'\")\s;]+)", s[:20_000]) if not re.search(r"\bprint\b", m)]
    if more:
        iss.add("page-experience", "info", "styles-one-by-one", f"A stylesheet loads the next one with @import ({more[0][:70]}): the browser learns of it only when the first has arrived, and shows nothing until then. Put a <link> for each into the head, or join them into one file", url)
    whole = " ".join(css + re.findall(r"<style\b[^>]*>(.*?)</style", html, re.I | re.S))[:1_000_000]
    here = {n for v in re.findall(r"\s(?:class|id)\s*=\s*[\"']([^\"']+)", html[:1_000_000], re.I) for n in v.split()} if "keyframes" in whole else set()
    moving = {m.group(1): m.group(2) for m in re.finditer(r"@(?:-webkit-)?keyframes\s+([\w-]+)\s*\{((?:[^{}]*\{[^{}]*\})*)", whole)}
    rules = []  # (selector, declarations) of every rule with an animation; in one pass, since stylesheets reach a megabyte
    if moving:
        bits = re.split(r"[{}]", whole)
        rules = [(bits[i - 1][-300:], b) for i, b in enumerate(bits) if i and "animation" in b]
    for name, steps in moving.items():
        kinds = sorted({k for k in re.findall(r"(?:^|[;{\s])(top|left|right|bottom|width|height|margin(?:-\w+)?|padding(?:-\w+)?|font-size)\s*:", steps)})
        used = bool(kinds) and any("infinite" in b and re.search(rf"animation(?:-name)?\s*:[^;]*(?<![\w-]){re.escape(name)}(?![\w-])", b) and any(x in here for x in re.findall(r"[.#]([\w-]+)", sel)) for sel, b in rules)
        if kinds and used:
            iss.add("page-experience", "info", "animation-moves-layout", f"The endless animation '{name}' changes {' and '.join(kinds[:3])}: the browser works out the whole layout again for every picture of it, which makes slow phones stutter. Move and scale with transform instead", url)
            break


def client_redirect(scripts: list[str], url: str) -> tuple[str, bool] | None:
    """(where, only for some visitors) when a script sends people to another site as soon as the page loads."""
    host = (split_url(url).hostname or "").removeprefix("www.")
    for s in scripts:
        for m in re.finditer(rf"(?:{_CLIENT})\s*['\"](https?://[^'\"]+)", s):
            before = s[:m.start()]
            to = (split_url(m.group(1)).hostname or "").removeprefix("www.")
            if re.match(r"['\"]\s*\+", s[m.end():m.end() + 5]):
                continue  # the address is put together while the page runs: nobody can say where it leads
            if not to or to == host or to.endswith("." + host) or host.endswith("." + to):
                continue
            picks = re.search(r"\bif\b[^;{}]*(?:document\.referrer|navigator\.userAgent)(?:(?!function|=>).)*$", before[-400:], re.S)
            if picks:
                return m.group(1), True
            if not re.search(r"function|=>|addEventListener|onclick|\bif\b", before):
                return m.group(1), False
    return None


def page_checks(url: str, p: PageParser, title: str, desc: str, h1s: list, text: str, robots_meta: str, noindex: bool, root: str, iss, refresh: str = "") -> None:
    path = path_of(url)
    # ---------- robots rules
    odd = robots_rules(robots_meta)
    if odd:
        iss.add("crawlability", "warn", "robots-rule-unknown", f"The robots rules say '{odd[0][:40]}', which no search engine documents, so it does nothing. Check the spelling (noindex, nofollow, nosnippet, max-image-preview:large)", url)
    if has_rule(robots_meta, "nofollow") and not noindex:
        iss.add("crawlability", "warn", "nofollow-page", "The robots rules say nofollow: Google won't follow any link on this page, also not to your own pages. Remove it, and mark single links instead", url)
    end = gone_after(robots_meta)
    if end and end < today():
        iss.add("crawlability", "warn", "unavailable-after-past", f"unavailable_after was {end}: Google no longer shows this page. Remove the rule if the page should be found", url)
    whole = [t for t, a in p.nosnippet_on if t in ("body", "main", "article")]
    if whole:
        iss.add("ai-readable", "warn", "nosnippet-main", f"data-nosnippet stands on <{whole[0]}>: it is meant for span, div and section. Don't put it around the main text", url)
    n_main = sum(len(x.split()) for x in p.main_parts)
    if not whole and n_main >= 80 and p.quiet_words > 0.6 * n_main:
        iss.add("ai-readable", "warn" if n_main - p.quiet_words < 80 else "info", "nosnippet-main", f"{p.quiet_words} of the {n_main} words of this page stand inside data-nosnippet: Google may not quote them, in snippets or in AI answers. "
                "Fine for examples and small print. If the page's own text is among them, look for a <div data-nosnippet> that is closed too late or never", url)
    # ---------- canonical
    if p.canonical_in_body and not any("__next_f" in s for s in p.inline_scripts) and not any("/_next/" in (r or "") for r in p.resources):  # Next.js sends metadata late, into <body>; its docs say Googlebot reads it there
        iss.add("crawlability", "warn", "canonical-in-body", "rel=canonical stands in <body>: Google accepts it only in <head>", url)
    if any("#" in l.get("href", "") for l in p.link_rel("canonical")):
        iss.add("crawlability", "warn", "canonical-fragment", "The canonical address has a # part: Google doesn't support that. Use the address without it", url)
    # ---------- redirects that aren't redirects
    for m in p.metas + ([{"http-equiv": "refresh", "content": refresh}] if refresh else []):
        r = re.match(r"\s*(\d+)\s*[;,]\s*url\s*=\s*['\"]?([^'\"]+)", m.get("content", ""), re.I) if m.get("http-equiv", "").lower() == "refresh" else None
        to = normalize_url(r.group(2).strip(), url) if r else None
        if to and to.split("#")[0].rstrip("/") != url.split("#")[0].rstrip("/"):
            iss.add("crawlability", "warn", "meta-refresh-redirect", f"The page sends visitors on to {to[:90]} with a refresh {'header' if m.get('content') == refresh and refresh else 'meta tag'}. Use a 301 on the server; Google advises the refresh only when that's impossible", url)
    sent = client_redirect(p.inline_scripts, url)
    if sent and sent[1]:
        iss.add("crawlability", "error", "sneaky-redirect", f"A script sends some visitors (chosen by where they come from or what device they use) to {sent[0][:80]}. Google's spam policies call this a sneaky redirect, and it is a typical sign of a hacked site. Find out who added it", url)
    elif sent:
        iss.add("crawlability", "warn", "script-redirect", f"A script sends every visitor to {sent[0][:80]}. Use a 301 on the server: Google reads script redirects late or not at all", url)
    # ---------- title and leftovers of a template
    if p.titles > 1:
        iss.add("titles", "warn" if len({t.strip() for t in p.title_texts if t.strip()}) > 1 else "info", "title-multiple", f"The page has {p.titles} <title> elements: keep one, so Google doesn't have to pick", url)
    bare = title.strip()
    if re.match(r"^[|–—·:»-]\s*\S", bare) or re.search(r"\S\s+[|–—·:»-]$", bare):
        iss.add("titles", "warn", "title-half-empty", f"Half of the title is missing: '{title[:70]}'. The template found no page name", url)
    for where, s in (("title", title), ("description", desc), *(("h1", h) for h in h1s[:2])):
        m = LEFTOVER.search(s)
        if m and not (m.group(0).lower() == "lorem ipsum" and "lorem" in url.lower()):  # a page about it, e.g. a generator
            iss.add("titles", "warn", "template-leftover", f"The {where} still holds a piece of the template: '{s[:80]}'", url)
            break
    if GARBLED.search(title + " " + desc) or len(GARBLED.findall(text)) >= 3:
        shown = GARBLED.search(title + " " + desc + " " + text)
        s = title + " " + desc + " " + text
        iss.add("ai-readable", "warn", "text-garbled", f"Characters are broken: '{s[max(0, shown.start() - 25):shown.end() + 15].strip()}'. The file is saved in one encoding and served as another; serve UTF-8 with <meta charset=\"utf-8\">", url)
    raw = RAW_CODE.search(title + " " + desc) or None if re.search(r"<(?:code|pre|kbd|samp)\b", p.html, re.I) else RAW_CODE.search(title + " " + desc + " " + text)
    if raw:  # the reader has turned codes into characters once already: what is left was written as text
        s = raw.string
        iss.add("ai-readable", "info", "text-garbled", f"Visitors see a piece of code instead of a character: '{s[max(0, raw.start() - 35):raw.end() + 20].strip()}'. The text was escaped twice: write the character itself, or escape it once", url)
    # ---------- phone screen
    view = p.meta("viewport")
    if view and "device-width" not in view.lower() and not (re.search(r"initial-scale\s*=\s*1(?:\.0*)?(?![\d.])", view, re.I) and not re.search(r"(?<![\w-])width\s*=", view, re.I)):  # scale 1 alone means the width of the phone too
        iss.add("page-experience", "warn", "viewport-fixed", f"The viewport is '{view[:60]}': without width=device-width phones show the desktop page, tiny", url)
    elif view and re.search(r"user-scalable\s*=\s*(?:no|0)\b|maximum-scale\s*=\s*(?:1(?:\.0*)?|0?\.\d+)\s*(?:[,;]|$)", view, re.I):
        iss.add("page-experience", "info", "viewport-no-zoom", f"The viewport forbids zooming ('{view[:80]}'): people who see badly can't enlarge the text. Take user-scalable and maximum-scale out", url)
    # ---------- images and links Google can't see
    if len(p.lazy_images) >= 1 and len(p.lazy_images) >= 0.5 * max(p.images, 1):
        iss.add("crawlability", "warn", "images-no-src", f"{len(p.lazy_images)} of {p.images} images have no src or srcset, only e.g. data-src='{p.lazy_images[0][:60]}': Google finds images by their src. Use src with loading=\"lazy\"", url)
    # "Logos of A, B, C, D and E" is a sentence about a picture; a keyword list has no "and"
    stuffed = next((a for a in p.alts if len(x := [y.strip() for y in re.split(r"[,;|]", a) if y.strip()]) >= 5 and all(len(y.split()) <= 4 for y in x)
                    and not re.search(r"(^|\s)(and|or|&|und|oder|et|ou|y|o|e|en|of|och|og)\s", x[-1], re.I)), None)
    if stuffed:
        # keywords circle around one word (bike shop, cheap bike, bike repair); five different things can simply be in the picture
        said = Counter(w for y in re.split(r"[,;|]", stuffed) for w in {w.rstrip("s") for w in re.findall(r"\w{3,}", y.lower())})
        again = said.most_common(1)[0][1] >= 2 and not re.search(r"\d{3}", stuffed)  # maker, years, place, number: a caption
        iss.add("ai-readable", "warn" if again else "info", "alt-keywords", f"An image's alt text is a list{' of keywords' if again else ''}: '{stuffed[:80]}'. "
                + ("Google counts that as keyword stuffing; say what the picture shows" if again else "Fine if the picture shows exactly these; if they are search words, say what the picture shows instead"), url)
    named = [a for a in p.alts if re.fullmatch(r"(?:(?:IMG|DSC[NF]?|PXL|DCIM|MVIMG|GOPR|Screenshot|WhatsApp Image)[\s_-]?[\d_-]{3,}.*|[\w%() -]+\.(?:jpe?g|png|webp|gif|avif|heic|svg))", a.strip(), re.I)]
    if named:
        iss.add("ai-readable", "warn" if len(named) >= 2 else "info", "alt-file-name", f"{len(named)} of the page's alt texts {'are file names' if len(named) > 1 else 'is a file name'}, e.g. '{named[0].strip()[:60]}': say what the picture shows, or leave the alt empty if it is only decoration", url)
    routes = sorted({h for h in p.anchors if re.match(r"(?:https?://[^#]*|/?[^#]*)#!?/\w", h) and same_site(normalize_url(h.split("#")[0] or "/", url) or url, root)})
    if len(routes) >= 2:
        iss.add("crawlability", "warn", "links-hash-routes", f"{len(routes)} links differ only after the # (e.g. {routes[0][:60]}): Google sees them all as one page. Give each view its own address (History API)", url)
    session = next((h for h in p.anchors if SESSION.search(h) and same_site(normalize_url(h, url) or "", root)), None)
    if session:
        iss.add("crawlability", "warn", "links-session-id", f"Links carry a session ID ({session[:80]}): every visit makes new addresses for the same page. Keep the session in a cookie", url)
    if path != "/" and re.search(r"^(loading|please wait|laden|chargement|cargando)\b[ .…]*$", " ".join(p.main_parts).strip(), re.I):
        iss.add("ai-readable", "error", "only-loading", "The page's HTML says only 'Loading…': the content comes by script. AI crawlers don't run scripts, and Google may see it late or not at all", url)


def robots_file(text: str, robots, iss) -> None:
    lines = [l.split("#")[0].strip() for l in text.splitlines()]
    no = [l for l in lines if re.match(r"noindex\s*:", l, re.I)]
    if no:
        iss.add("crawlability", "warn", "robots-txt-noindex", f"robots.txt has '{no[0][:60]}': Google doesn't support noindex there, so those pages can still appear. Use a robots meta tag or X-Robots-Tag, and don't block the page")
    for agents, rules in robots.groups:
        both = [v for k, v in rules if k == "disallow" and v and ("allow", v) in rules]
        if both:
            iss.add("crawlability", "warn", "robots-allow-cancels", f"robots.txt has both 'Disallow: {both[0][:60]}' and 'Allow: {both[0][:60]}' for {agents[0]}: of two equally long rules Google follows the Allow, so nothing there is closed. Keep the one you mean")
            break
    rel = [s for s in robots.sitemaps if not re.match(r"https?://", s, re.I)]
    if rel:
        iss.add("sitemap", "warn", "robots-sitemap-relative", f"robots.txt names the sitemap as '{rel[0][:60]}': it must be a full address, https:// included")


def site_checks(root: str, pages: dict, html_pages: dict, robots, issues) -> None:
    """Checks that need the other pages or robots.txt."""
    dead, asked = defaultdict(list), {}
    for u, p in html_pages.items():
        for code, target in ((p.get("_checks") or {}).get("alternates") or {}).items():
            t = target and (pages.get(target) or pages.get(target.rstrip("/")) or pages.get(target.rstrip("/") + "/"))
            status = (t.get("status") or 0) if t else asked.get(target)
            if target and status is None and len(asked) < 8:  # a version the crawl didn't reach
                status = asked[target] = fetch(target, max_bytes=2000, timeout=10).status or 0
            if status in (404, 410):
                dead[target].append((u, code))
    for target, on in list(dead.items())[:10]:
        issues.add("crawlability", "warn", "hreflang-broken", f"{path_of(on[0][0])} names {path_of(target) if split_url(target).netloc == split_url(on[0][0]).netloc else target} as its {on[0][1]} version, but that address answers {pages.get(target, {}).get('status') or asked.get(target) or 404}" + (f" (also on {len(on) - 1} other pages)" if len(on) > 1 else ""), on[0][0])
    if robots is None:
        return
    shut = defaultdict(list)
    for u, p in html_pages.items():
        for img in (p.get("_checks") or {}).get("image_urls", []):
            if same_site(img, root) and not robots.image_allowed(img)[0]:
                shut[u].append(img)
    if shut:
        u, imgs = max(shut.items(), key=lambda x: len(x[1]))
        issues.add("crawlability", "warn", "images-blocked", f"robots.txt stops Google from loading images on {len(shut)} pages, e.g. {path_of(imgs[0])}: they can't appear in Google Images or beside your results. Unblock them, unless that's intended", u)
