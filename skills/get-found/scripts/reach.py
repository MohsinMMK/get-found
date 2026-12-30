"""Can Google reach the right pages, and does each say what it is? Checks across pages for audit.py (standard library only).

Canonicals that lead nowhere, rules in robots.txt that fight a noindex or miss their target, endless addresses, notices
that answer 200, files kept out by a header. Sources are listed per code in checks.SOURCES. Read on 2026-12-30.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from _common import PageParser, fetch, has_rule, join_url, normalize_url, parse_html, path_of, robots_header, same_site, split_url, words

NOTICE = re.compile(r"\b(?:down|closed|offline|unavailable) for (?:\w+ )?(?:maintenance|repairs?|an update)\b|\b(?:we(?:'|’| wi)ll|we will) be (?:right )?back\b|\bbe right back\b|\bunder (?:construction|maintenance)\b|\b(?:scheduled|undergoing|performing) maintenance\b|\bcoming soon\b|\bwartungsarbeiten\b|\ben mantenimiento\b|\ben maintenance\b|\bin manutenzione\b", re.I)
_CALENDAR = re.compile(r"(?P<year>20\d\d)[-/](?P<month>\d{1,2})(?!\d)|[?&](?:month|m|monat|mois|mes|date|week|day|start|von|from)=(?P<n>-?\d{1,4}|20\d\d-\d\d(?:-\d\d)?)\b", re.I)
_LOGIN = re.compile(r"log.?in|sign.?in|account|member|password|anmeld|konto|connexion|compte|acceso|cuenta|accedi|admin|portal|intranet|auth", re.I)


def page_facts(url: str, p: PageParser, title: str, h1s: list, text: str, rules: str, noindex: bool, iss) -> dict:
    """Checks on one page, and what the checks across pages need of it."""
    main = " ".join(p.main_parts)
    n = len(words(main))
    # ---------- language versions
    by_code = defaultdict(set)
    for l in p.link_rel("alternate"):
        if l.get("hreflang") and l.get("href") and not l.get("media"):
            by_code[l["hreflang"].strip().lower()].add((normalize_url(l["href"], url) or l["href"]).rstrip("/"))
    double = next(((c, sorted(a)) for c, a in by_code.items() if len(a) > 1), None)
    if double:
        iss.add("crawlability", "warn", "hreflang-twice", f"Two different addresses are given for hreflang '{double[0]}': {path_of(double[1][0])} and {path_of(double[1][1])}. Google can't tell which one is meant: name one address per language", url)
    if p.hreflang_in_body:
        iss.add("crawlability", "warn", "hreflang-in-body", "The hreflang links stand in <body>: Google reads them only in <head>", url)
    # ---------- robots limits given twice
    for name in ("max-snippet", "max-image-preview", "max-video-preview"):
        for who in ("robots", "googlebot"):
            got = {v for r in p.meta_all(who) for v in re.findall(name + r"\s*:\s*([\w-]+)", r.lower())}
            if len(got) > 1:
                iss.add("crawlability", "info", "robots-values-differ", f"The page gives {name} two values ({', '.join(sorted(got))}): Google follows the stricter one. Keep the one you mean", url)
    # ---------- the title says something else than the page
    head = re.split(r"\s[|–—·:-]\s", title)[0] if title else ""
    t = {w.rstrip("s") for w in re.findall(r"[^\W\d_]{4,}", head.lower())} - {"with", "from", "your", "home", "page", "best", "about", "this", "that", "what", "when", "more", "online", "official", "website", "site"}
    if len(t) >= 4 and len(words(main)) >= 30 and re.fullmatch(r"[\x00-\u024f\u2000-\u206f]*", head):
        said = " ".join([main.lower(), " ".join(h1s).lower(), text.lower(), split_url(url).path.lower(), " ".join(p.alts).lower()])
        if not any(w in said or w[:5] in said for w in t):
            iss.add("titles", "warn", "title-other-topic", f"The title '{head[:60]}' shares no word with the page, which is headed '{(h1s or [''])[0][:50]}': Google may write a title of its own. Say in the title what this page is about", url)
    # ---------- a notice, or a login, where a page should be
    short = main if len(words(main)) < 60 else ""
    note = NOTICE.search(short + " " + title) if short else None
    login = bool(re.search(r"<input[^>]+type\s*=\s*[\"']?password", p.html, re.I)) and n < 60
    fields = len(re.findall(r"<input\b(?![^>]*type\s*=\s*[\"']?(?:hidden|submit|button|checkbox|radio|password|search|image))", p.html, re.I))
    asks = re.search(r"\b(?:log ?in|sign ?in|logged in|anmelden|einloggen|se connecter|connexion|iniciar sesión|accedi|inloggen)\b", main + " " + " ".join(h1s), re.I)
    if login and asks and fields <= 3 and not noindex and not _LOGIN.search(split_url(url).path + " " + title):
        iss.add("crawlability", "warn", "login-instead-of-page", f"This address answers 200 but shows only a login form, while its title promises '{title[:50]}': Google puts that in its results. Answer 401 or 403, or redirect to the login page, and keep the text open if people should find it", url)
    # ---------- two languages side by side
    mixed = side_by_side(p.main_parts, p.main_langs, (p.lang or "")[:2].lower())
    if mixed:
        iss.add("ai-readable", "info", "languages-side-by-side", f"The page gives the same text in two languages in turns ({' and '.join(mixed)}): Google asks for one language per page. Make a page for each, joined with hreflang", url)
    # ---------- plain http pictures on an https page
    plain = [m for m in re.findall(r"<(?:img|source)\b[^>]*?\ssrc(?:set)?\s*=\s*[\"']?(http://[^\"'\s>]+)", p.html, re.I)] if url.startswith("https:") else []
    if plain:
        iss.add("page-experience", "info", "images-over-http", f"{len(plain)} pictures are loaded over plain http, e.g. {plain[0][:80]}: browsers ask for the https address instead, and show nothing if there is none. Write https://", url)
    # ---------- languages behind a form
    pick = re.search(r"<form\b[^>]*>(?:(?!</form>).){0,400}<select\b[^>]*name\s*=\s*[\"']?(?:l|lang|language|locale|sprache|langue|idioma)\b.*?</select>", p.html, re.I | re.S)
    if pick and len(re.findall(r"<option\b", pick.group(0), re.I)) >= 2 and not by_code and not any(a["text"].strip().lower() in ("english", "deutsch", "français", "español", "italiano", "nederlands", "português", "en", "de", "fr", "es", "it") for a in p.anchor_info):
        iss.add("crawlability", "info", "languages-only-in-form", "Other languages can be reached only by choosing from a form: Google doesn't send forms, so it never finds them. Link each version, and join them with hreflang", url)
    alone = [normalize_url(m.get("href", ""), url) for m in p.links if "icon" in m.get("rel", "").lower() and m.get("href")]
    dead_button = re.search(r"<button\b[^>]*\bdisabled\b[^>]*>\s*(?:<[^>]+>\s*)*(?:add to (?:basket|cart|bag)|buy now|in den warenkorb|ajouter au panier|añadir)|>\s*(?:sold out|out of stock|notify me when|ausverkauft|épuisé|agotado)\s*</(?:button|a)>", p.html, re.I)
    return {"notice": note.group(0) if note else "", "icons": [i for i in alone if i], "button": re.sub(r"<[^>]+>|\s+", " ", dead_button.group(0)).strip(" >")[:40] if dead_button else "", "words": n, "relative": [h for h in p.anchors if re.match(r"[\w-]+(?:/|$)(?!/)", h) and ":" not in h.split("/")[0]][:40],
            "files": [normalize_url(h, url) for h in p.anchors if re.search(r"\.(?:pdf|docx?|xlsx?|pptx?)(?:[?#]|$)", h, re.I)][:20]}


def side_by_side(parts: list[str], marks: list[str] = (), page_lang: str = "") -> tuple | None:
    """Two languages that take turns, paragraph by paragraph: told by their words, or by the lang attribute of the boxes."""
    from checks import language
    marks = list(marks) if len(marks) == len(parts) else [""] * len(parts)
    long = [(x, m) for x, m in zip(parts, marks) if len(words(x)) >= 5]
    rest = page_lang if any(m for _, m in long) else None
    got = [m or language(words(x), 2) or rest for x, m in long]
    got = [g for g in got if g]
    top = Counter(got).most_common(2)
    if len(got) < 5 or len(top) < 2 or top[1][1] < 3:
        return None
    turns = max(sum(a != b for a, b in zip(got[i:i + 5], got[i + 1:i + 5])) for i in range(len(got) - 4))
    names = {"en": "English", "de": "German", "fr": "French", "es": "Spanish", "it": "Italian", "nl": "Dutch", "pt": "Portuguese", "sv": "Swedish", "pl": "Polish", "da": "Danish", "cy": "Welsh", "ga": "Irish", "gd": "Gaelic", "eu": "Basque", "ca": "Catalan", "no": "Norwegian", "nb": "Norwegian",
             "fi": "Finnish", "cs": "Czech", "tr": "Turkish", "ru": "Russian", "uk": "Ukrainian", "el": "Greek", "ar": "Arabic", "he": "Hebrew", "ja": "Japanese", "zh": "Chinese", "ko": "Korean", "hi": "Hindi", "ro": "Romanian", "hu": "Hungarian"}
    return tuple(names.get(k, f"'{k}'") for k, _ in top) if turns >= 3 else None


def site_checks(root: str, pages: dict, html_pages: dict, robots, sitemap_urls: dict, disallowed: dict, probe: bool, issues) -> None:
    get = lambda u: pages.get(u) or pages.get(u.rstrip("/")) or pages.get(u.rstrip("/") + "/")  # noqa: E731
    canonicals(root, pages, html_pages, robots, get, issues)
    notices(root, html_pages, issues)
    rules_that_miss(root, html_pages, robots, disallowed, issues)
    if probe and robots is not None:  # the owner asked for a closer look: read a few blocked pages once
        for u in [u for u in disallowed if "?" not in u][:6]:
            r = fetch(u, timeout=10, retries=0, max_bytes=300_000)
            if r.ok and "html" in r.headers.get("content-type", "").lower() and has_rule(",".join(parse_html(r.text()).meta_all("robots") + parse_html(r.text()).meta_all("googlebot") + [robots_header(r.headers.get("x-robots-tag", ""))]).lower(), "noindex", "none"):
                issues.add("crawlability", "warn", "noindex-unreadable", f"{path_of(u)} carries a noindex, but robots.txt keeps Google from reading the page, so it never sees that. The address can still appear in results. Allow it in robots.txt, and leave the noindex to do its work", u)
    endless(root, html_pages, robots, get, issues)
    files_kept_out(root, html_pages, issues)
    icon_moves(root, html_pages, issues)
    sold_out(html_pages, issues)
    one_sentence(html_pages, issues)


def beside(url: str, page: str) -> str:
    """The path is enough for an address on the page's own host; www.example.com and example.com have to be told apart."""
    return path_of(url) if split_url(url).netloc == split_url(page).netloc else url


def canonicals(root, pages, html_pages, robots, get, issues) -> None:
    asked: dict = {}
    for u, p in html_pages.items():
        c = p.get("canonical")
        if not c or p.get("noindex") or c.rstrip("/") == u.split("#")[0].rstrip("/"):
            continue
        if robots is not None and same_site(c, root) and not robots.allowed("Googlebot", c)[0]:
            issues.add("crawlability", "error", "canonical-blocked", f"Canonical of {path_of(u)} points to {path_of(c)}, which robots.txt keeps Google out of: Google can't read the page it is meant to show. Allow that address, or name another", u)
            continue
        if get(c) or not same_site(c, root):
            continue
        if c not in asked and len(asked) < 10:
            r = fetch(c, timeout=10, max_bytes=2000)
            asked[c] = (r.status or 0, r.final_url if r.redirects else "")
        status, moved = asked.get(c, (0, ""))
        if status in (404, 410) or status >= 500:
            issues.add("crawlability", "error", "canonical-bad-target", f"Canonical of {path_of(u)} points to {beside(c, u)}, which answers {status}: this asks Google to show a page that isn't there. Point it at the right address", u)
        elif moved and moved.rstrip("/") != c.rstrip("/"):
            issues.add("crawlability", "warn", "canonical-bad-target", f"Canonical of {path_of(u)} points to {beside(c, u)}, which redirects" + (" back to this page" if moved.rstrip("/") == u.rstrip("/") else f" to {beside(moved, u)}") + ": name the last address itself", u)


def notices(root, html_pages, issues) -> None:
    shut = [u for u, p in html_pages.items() if (p.get("_reach") or {}).get("notice")]
    if shut:
        said = html_pages[shut[0]]["_reach"]["notice"]
        whole = len(shut) >= 0.5 * len(html_pages) or any(split_url(u).path in ("", "/") for u in shut)
        issues.add("crawlability", "error" if whole else "warn", "notice-answers-200", f"{len(shut)} pages say only '{said}' and answer 200: Google takes that for the page itself and replaces the old text. While work goes on, answer 503 with a Retry-After header; a page that isn't ready yet needs no address", shut[0])


def rules_that_miss(root, html_pages, robots, disallowed, issues) -> None:
    if robots is None:
        return
    linked = {split_url(l).path + ("?" + split_url(l).query if split_url(l).query else "") for p in html_pages.values() for l in p.get("links", []) if same_site(l, root)}
    rules = [v for k, v in (robots.rules_for("Googlebot") or []) if k == "disallow" and v]

    def wild(v: str) -> bool:
        """'/shop/.*' means a dot after /shop/; '/page.*' is fine as it stands, unless pages are linked that it was meant for and misses."""
        first = v.split(".*")[0]
        return ".*" in v and "*" not in first and len(first) > 1 and (first.endswith("/") or any(l.startswith(first) and robots.allowed("Googlebot", root + l)[0] for l in linked))

    pattern = next((v for v in rules if re.search(r"\\[dw./]|\[(?:\^|\w-\w)[^\]]*\]|\([^)]*\|[^)]*\)|\^/|[\])]\+|\.\+", v) or wild(v)), None)
    if pattern:
        issues.add("crawlability", "warn", "robots-rule-regex", f"robots.txt has 'Disallow: {pattern[:70]}', written as a regular expression: crawlers know only * (anything) and $ (the end), so the line blocks nothing it is meant to. Write one plain line for each path")
    for v in rules:
        if re.search(r"[A-Z]", v) and v != pattern and not any(robots._pattern_matches(v, l) for l in linked):
            hit = next((l for l in sorted(linked) if robots._pattern_matches(v.lower(), l.lower())), None)
            if hit:
                issues.add("crawlability", "warn", "robots-rule-case", f"robots.txt says 'Disallow: {v[:60]}', but the links read {hit[:60]}: upper and lower case count, so the line blocks nothing. Write it as in the address")
                break
    lists = sorted({l for p in html_pages.values() for l in p.get("links", []) if re.search(r"[?&](?:page|paged|pg|p|seite|pagina)=\d+$", l) and same_site(l, root) and not robots.allowed("Googlebot", l)[0]})
    if len(lists) >= 2:
        rule = robots.allowed("Googlebot", lists[0])[1]
        issues.add("crawlability", "warn", "robots-blocks-lists", f"robots.txt ('{str(rule)[:50]}') keeps Google out of the later pages of your lists, e.g. {path_of(lists[0])}: what is linked only there, Google can't find. Allow them (Allow: /*?page=)")


def endless(root, html_pages, robots, get, issues) -> None:
    """Links that make ever new addresses: calendars, and relative links that pile up folders."""
    for u, p in html_pages.items():
        steps = [l for l in p.get("links", []) if _CALENDAR.search(l) and same_site(l, root) and split_url(l).path.rstrip("/") .rsplit("/", 3)[0] == split_url(u).path.rstrip("/").rsplit("/", 3)[0] and (robots is None or robots.allowed("Googlebot", l)[0])]
        if not steps or not re.search(r"calend|kalender|agenda|event|termin|month|what-?s-?on|programm|schedule|diary", u + " ".join(steps), re.I):
            continue
        at, seen, far = steps[-1], {u}, 0
        shape = lambda x: re.sub(r"\d+", "0", x)  # noqa: E731
        while at and at not in seen and far < 14:
            seen.add(at)
            r = fetch(at, timeout=8, retries=0, max_bytes=300_000)
            if r.status != 200 or r.redirects:
                break
            q = parse_html(r.text())
            if has_rule(",".join(q.meta_all("robots")).lower(), "noindex", "nofollow", "none"):
                break
            far += 1
            num = lambda x: [int(n) for n in re.findall(r"\d+", x.split("//", 1)[-1].partition("/")[2])]  # noqa: E731
            later = [l for a in q.anchor_info if "nofollow" not in a["rel"].lower() and (l := normalize_url(a["href"], at)) and shape(l) == shape(at) and num(l) > num(at)] or [l for a in q.anchor_info if "nofollow" not in a["rel"].lower() and (l := normalize_url(a["href"], at)) and same_site(l, root) and split_url(l).path == split_url(at).path and _CALENDAR.search(l) and num(l) > num(at)]
            at = max(later, key=num) if later else None
        if far >= 13:
            issues.add("crawlability", "warn", "endless-calendar", f"The calendar at {path_of(u)} goes on without end: {far} steps ahead ({path_of(sorted(seen, key=len)[-1])}) it still answers and links to the next one. Google can lose itself there: stop after the last event, or put rel=\"nofollow\" on 'next' and close the address in robots.txt", u)
        break
    deep = []
    for u, p in html_pages.items():
        parts = [x for x in split_url(u).path.split("/") if x]
        if any(a == b and not re.fullmatch(r"[a-z]{2}([-_][a-z]{2})?", a, re.I) for a, b in zip(parts, parts[1:])) or any(parts[i:i + 2] == parts[i + 2:i + 4] for i in range(len(parts) - 3)):
            deep.append(u)
    grown = [u for u in deep if any(join_url(u, h) != u and len(split_url(join_url(u, h)).path) > len(split_url(u).path) and split_url(join_url(u, h)).path.count(h.split("/")[0]) >= 2 for h in (html_pages[u].get("_reach") or {}).get("relative", []))]
    if grown or len(deep) >= 3:
        u = (grown or deep)[0]
        h = next((h for h in (html_pages[u].get("_reach") or {}).get("relative", []) if split_url(join_url(u, h)).path.count(h.split("/")[0]) >= 2), "")
        issues.add("crawlability", "warn" if grown else "info", "endless-addresses", f"Addresses repeat their own folders ({path_of(u)[:90]}) and still answer 200" + (f": the link '{h}' has no slash in front, so on every page it is added to the address once more. Write /{h}" if h else ": a relative link adds the folder again on every page. Begin such links with /") + ", and answer 404 to addresses that don't exist", u)


def files_kept_out(root, html_pages, issues) -> None:
    files: dict = {}
    for u, p in html_pages.items():
        for f in (p.get("_reach") or {}).get("files", []):
            if f and same_site(f, root):
                files.setdefault(f, u)
    kept = [f for f in list(files)[:10] if has_rule(robots_header(fetch(f, method="HEAD", timeout=8, retries=0).headers.get("x-robots-tag", "")), "noindex", "none")]
    if kept:
        issues.add("crawlability", "info", "file-noindex", f"{len(kept)} linked files carry a noindex in their X-Robots-Tag header, e.g. {path_of(kept[0])}: Google leaves them out. Fine for forms and price lists meant for few; remove the header if people should find them", files[kept[0]])


def icon_moves(root, html_pages, issues) -> None:
    home = html_pages.get(root) or html_pages.get(root.rstrip("/") + "/") or next((p for u, p in html_pages.items() if split_url(u).path in ("", "/")), None)
    icons = [i for i in ((home or {}).get("_reach") or {}).get("icons", []) if "?" in i and re.search(r"\d{8,}", i)]
    if not icons:
        return
    again = parse_html(fetch(home["url"], timeout=10, retries=0).text())
    now = {normalize_url(l.get("href", ""), home["url"]) for l in again.links if "icon" in l.get("rel", "").lower()}
    if now and icons[0] not in now:
        issues.add("crawlability", "warn", "favicon-changes", f"The favicon has a new address on every visit ({path_of(icons[0])[:60]}): Google asks for one that stays, and may show no icon. Take the changing part off", home["url"])


def sold_out(html_pages, issues) -> None:
    for u, p in html_pages.items():
        button, use = (p.get("_reach") or {}).get("button"), ((p.get("_checks") or {}).get("use") or {})
        if button and use.get("in_stock") and not any(i["code"] == "stock-not-as-shown" for i in p.get("issues", [])):
            issues.add("structured-data", "warn", "stock-not-as-shown", f"The page can't sell the product (its button is switched off or says so: '{button}'), but the markup says InStock: Google shows that beside the result and warns about wrong data. Set OutOfStock", u)


def one_sentence(html_pages, issues) -> None:
    """Many short pages made from one sentence with other names in it."""
    folders = defaultdict(list)
    for u, p in html_pages.items():
        w = words(" ".join(p.get("_text_parts") or []))
        if not p.get("noindex") and 20 <= len(w) <= 220 and split_url(u).path.strip("/").count("/") >= 1:
            folders[split_url(u).path.rstrip("/").rsplit("/", 1)[0]].append((u, w))
    for folder, got in folders.items():
        if len(got) < 6:
            continue
        shared = set.intersection(*(set(w) for _, w in got[:40]))
        rest = [len([x for x in w if x not in shared]) for _, w in got]
        if sum(rest) / len(rest) <= 0.3 * (sum(len(w) for _, w in got) / len(got)) and all(len(set(w) - shared) <= 14 for _, w in got):
            issues.add("crawlability", "warn", "pages-from-one-sentence", f"{len(got)} pages in {folder}/ are the same text with other names or numbers put in (e.g. {', '.join(path_of(u) for u, _ in got[:3])}). Google's spam policies call pages made in bulk without anything of their own scaled content abuse: put it all on one page, or give each what only it can say", got[0][0])
            return


def missing_pictures(url: str, images: list[str], issues, code: str = "sitemap-image", what: str = "pictures") -> None:
    """Pictures that a sitemap names but that aren't there. Asks for a few only."""
    gone = []
    for i in list(dict.fromkeys(images))[:12]:
        r = fetch(i, method="HEAD", timeout=8, retries=0)
        if r.status in (404, 410) and fetch(i, timeout=8, retries=0, max_bytes=2000).status in (404, 410):
            gone.append(i)
    if gone:
        issues.add("sitemap", "warn", code, f"{len(gone)} {what} named in {url} don't exist (e.g. {path_of(gone[0])} answers 404): correct or remove these entries", url)
