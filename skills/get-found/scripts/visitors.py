"""The same page, asked for by other visitors: Google's crawler, a phone, someone who comes from Google's results, someone without cookies (standard library only).

Used by audit.py with --probe-bots, and only meant for your own site. A difference counts only when it shows in every
request of one kind and in none of the other, so content that changes by chance is left out. Sources: checks.SOURCES.
"""
from __future__ import annotations

import concurrent.futures as cf
import re

from _common import FAILED, Response, time_left, bot_wall, fetch, has_rule, header_links, normalize_url, parse_html, path_of, robots_header, same_site, site_key, split_url, words

GOOGLEBOT = "Mozilla/5.0 (Linux; Android 6.0.1; Nexus 5X Build/MMB29P) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"
GOOGLE_IMAGES = "Googlebot-Image/1.0"
PHONE = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
BLOCKED = re.compile(r"\b(?:access (?:is |was )?denied|(?:you are|you're|are you) (?:a |not a )?(?:ro)?bot|just a moment|verify (?:that )?you are (?:a )?human|request (?:was |has been )?blocked|unusual traffic)\b", re.I)
_FOR_PHONES = re.compile(r"^https?://(?:www\.)?(?:m|mobile|mobil|touch|wap)\.|^https?://[^/]+(?:/[a-z]{2})?/(?:m|mobile|mobil|touch|wap)(?:[/?]|$)", re.I)
WANTS_COOKIES = re.compile(r"\b(?:enable|allow|accept|switch on|turn on|activate)\b[^.!?]{0,30}\bcookies\b|\bcookies\b[^.!?]{0,30}\b(?:must be|need to be|are) (?:enabled|allowed|switched on|turned on|required|disabled|switched off|turned off)\b", re.I)


def head_facts(p, base: str) -> dict:
    """The types and stars in a page's markup, and the other websites it links to."""
    types, stack = set(), list(p.jsonld()[0])
    while stack:
        n = stack.pop()
        if isinstance(n, dict):
            types |= {str(t).rsplit("/", 1)[-1] for t in (n["@type"] if isinstance(n.get("@type"), list) else [n.get("@type")]) if t} | ({"stars"} if n.get("ratingValue") else set())
            stack += n.values()
        elif isinstance(n, list):
            stack += n
    return {"types": types, "inside": {a for h in p.anchors if (a := normalize_url(h, base)) and same_site(a, base)}, "paywall": bool(re.search(r"isAccessibleForFree[\"'\s]*[:=]?[^,}>]{0,40}?false", p.html[:400_000], re.I)), "out": {split_url(h.strip()).hostname for h in p.anchors if re.match(r"https?://", h.strip(), re.I) and not same_site(h.strip(), base)} - {None},
            "described": {re.sub(r"[?#].*", "", s).rsplit("/", 1)[-1] for s, a in zip(p.image_urls, p.image_alts) if s and a.strip()}, "pictures": {re.sub(r"[?#].*", "", s).rsplit("/", 1)[-1] for s in p.image_urls if s}}


def look(r: Response, url: str) -> dict:
    """What a search engine takes from this answer."""
    if not r.ok or "html" not in r.headers.get("content-type", "").lower():
        return {"status": r.status, "at": r.final_url or url, "html": False}
    html = r.text()
    p = parse_html(html)
    base = r.final_url or url
    rules = ", ".join([v for k in ("robots", "googlebot") for v in p.meta_all(k)] + [robots_header(r.headers.get("x-robots-tag", ""))]).lower()
    canon = next((l.get("href", "") for l in p.link_rel("canonical")), "") or next((l["href"] for l in header_links(r.headers.get("link", "")) if "canonical" in l.get("rel", "").lower()), "")
    return {"status": r.status, "at": base, "html": True, "noindex": has_rule(rules, "noindex", "none"), "title": " ".join((p.title or "").split()), "description": " ".join((p.meta("description") or "").split()),
            "canonical": (normalize_url(canon, base) or "").rstrip("/") if canon else "", "parts": p.main_parts, "wall": bool(bot_wall(html, p)), **head_facts(p, base)}


def ask(u: str, who: str | None = None, **more) -> dict:
    """One visit. Redirects are followed step by step: another website is named, not visited."""
    at = u
    for _ in range(6):
        r = fetch(at, user_agent=who, timeout=15, retries=0, headers=more or None, follow_redirects=False)
        to = normalize_url(r.headers.get("location", ""), at) if 300 <= r.status < 400 else None
        if not to:
            break
        at = to
        if elsewhere(to, u):
            return {"status": 200, "at": to, "html": False}
    return look(r, at)


def count(parts) -> int:
    return len(words(" ".join(parts)))


def only_in(a: list[dict], b: list[dict], key: str) -> list:
    """What every answer of a has under key and none of b."""
    have = [set(x.get(key) or ()) for x in a]
    seen = set().union(*(set(x.get(key) or ()) for x in b)) if b else set()
    return [x for x in dict.fromkeys(a[0].get(key) or ()) if all(x in h for h in have) and x not in seen]


def same(xs: list[dict], key: str):
    """The value all these answers share under key, or None when they differ among themselves."""
    vals = [x.get(key) for x in xs]
    return vals[0] if all(v == vals[0] for v in vals) else None


def elsewhere(at: str, normal: str) -> str:
    """Where a visitor lands when that is another website or the homepage instead of the page; '' when it is the page itself or its phone address."""
    a, b = split_url(at), split_url(normal)
    ka, kb = site_key(a.hostname or ""), site_key(b.hostname or "")
    up = kb.partition(".")[2]
    family = {kb} | ({up} if "." in up and len(up.split(".")[0]) > 3 else set())  # shop.example.com and m.example.com belong together, a.co.uk and b.co.uk don't
    if not any(ka == k or ka.endswith("." + k) for k in family) and not kb.endswith("." + ka):
        return at
    return at if a.path.rstrip("/") in ("", "/m", "/mobile") and b.path.rstrip("/") not in ("", "/m", "/mobile") and (a.query or "") == "" else ""


def differs(x: dict, n: dict) -> bool:
    """Is a second look worth it?"""
    if x["status"] != n["status"] or elsewhere(x["at"], n["at"]) or x["html"] != n["html"]:
        return True
    if not x["html"]:
        return False
    if mute(x, n) or len((n.get("inside") or set()) - (x.get("inside") or set())) >= 3:
        return True
    here, there = set(n["parts"]), set(x["parts"])
    return any(x[k] != n[k] for k in ("noindex", "title", "description", "canonical", "types")) or bool(x["out"] - n["out"]) or count(w for w in x["parts"] if w not in here) >= 15 \
        or count(w for w in n["parts"] if w not in there) >= max(40, 0.3 * count(n["parts"]))


def mute(x: dict, n: dict) -> set:
    """Pictures that both visitors get, described for the normal one only."""
    lost = ((n.get("described") or set()) - (x.get("described") or set())) & (x.get("pictures") or set())
    return lost if len(lost) >= 2 and len(lost) >= 0.5 * len(n["described"]) else set()


def compare(html_pages: dict, issues) -> None:
    """Google's crawler and a phone, page by page."""
    todo = [u for u, p in html_pages.items() if p.get("_text_parts") is not None]
    left = []
    refused: dict = {}
    walls: dict = {}
    found: dict = {}

    def one(u):
        if time_left() < 30:  # the browser and the rest of the audit need some too
            left.append(u)
            return
        p = html_pages[u]
        rows, sick, seen_by = [], [], {}
        first = {"status": 200, "at": p.get("final_url") or u, "html": True, "noindex": bool(p.get("noindex")), "title": p.get("title") or "", "description": p.get("description") or "",
                 "canonical": (p.get("canonical") or "").rstrip("/"), "parts": p["_text_parts"], **((p.get("_checks") or {}).get("view") or {"types": set(), "out": set(), "inside": set()})}
        for who, agent in (("Google's crawler", GOOGLEBOT), ("phones", PHONE)):
            x = ask(u, agent)
            sick.append(x["status"] >= 500)
            seen_by[who] = x
            if not x["status"] or not differs(x, first):
                continue
            xs, ns = [x, ask(u, agent)], [first, ask(u)]
            sick.append(xs[1]["status"] >= 500)
            sick.append(ns[1]["status"] >= 500)
            if not all(z["status"] == 200 and z["html"] for z in ns) or not differs(xs[1], ns[1]):
                continue
            if all(z["status"] >= 500 for z in xs):  # a rule against this visitor, or a server that fails every now and then?
                more = [(agent, ask(u, agent)["status"] >= 500) if a else (None, ask(u)["status"] >= 500) for a in (0, 1, 0, 0, 1)]
                if any(bad != (a is not None) for a, bad in more):
                    sick += [bad for _, bad in more]
                    continue
            rows += [(*row, who) for row in told(u, who, xs, ns, refused, walls)]
        a, b = (seen_by.get(w) or {} for w in ("phones", "Google's crawler"))
        if a.get("status") == 200 and a["at"].rstrip("/") != first["at"].rstrip("/") and not elsewhere(a["at"], first["at"]) and _FOR_PHONES.search(a["at"]) and not _FOR_PHONES.search(first["at"]) \
                and not (p.get("_checks") or {}).get("phone_page"):
            rows.append(("crawlability", "warn", "phone-page-unannounced", f"Phones are sent on to {a['at']}, and this page doesn't say so: Google then has to find out by itself that the two are one page. Add <link rel=\"alternate\" media=\"only screen and (max-width: 640px)\" href=\"{a['at']}\"> here and a canonical to this page there; better still, serve one address that fits every screen", "phones"))
        if any(x[4] == "phones" for x in rows) and all(a.get(k) == b.get(k) for k in ("status", "at", "noindex", "title", "canonical", "parts")):
            rows = [x for x in rows if x[4] == "phones"]  # Googlebot comes as a phone: it gets what every phone gets
        rows = [x[:4] for x in rows]
        if any(sick):  # it answered 200 to the audit and 5xx a moment later
            sick += [fetch(u, timeout=15, retries=0, max_bytes=2000).status >= 500 for _ in range(4)] if sum(sick) < 2 or all(sick) else []
            if 2 <= sum(sick) < len(sick) and u not in refused:
                rows.append(("crawlability", "error", "answers-fail-at-times", f"The page answered {sum(sick)} of {len(sick) + 1} requests with a server error and the others normally. Google slows down and drops pages that keep failing: look in the server's error log"))
        found[u] = rows

    with cf.ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(one, todo))
    if left:
        issues.add("crawlability", "info", "check-not-done", f"{len(left)} of {len(todo)} pages were not compared for phones and Google's crawler, e.g. {path_of(left[0])}: time was up. Run the audit again with --max-seconds 600")
    refused_to_google(refused, walls, len(todo) - len(left), issues)
    grouped: dict = {}
    for u in todo:
        for item, sev, code, msg in found.get(u, []):
            grouped.setdefault((item, sev, code, re.sub(r"'[^']*'|\d+", "", msg)), []).append((u, msg))
    for (item, sev, code, _), hits in grouped.items():
        for u, msg in hits[:12]:
            issues.add(item, sev, code, msg, u)


def told(u: str, who: str, xs: list[dict], ns: list[dict], refused: dict, walls: dict) -> list:
    """The differences that hold for both answers of this visitor against both normal ones."""
    out, google = [], who != "phones"
    add = lambda *row: out.append(row)  # noqa: E731
    away = elsewhere(xs[0]["at"], ns[1]["at"]) if elsewhere(xs[1]["at"], ns[1]["at"]) else ""
    if away:
        other = split_url(away).hostname != split_url(u).hostname
        place = away[:90] if other else f"the homepage ({path_of(away)})" if split_url(away).path in ("", "/") else path_of(away)
        add("crawlability", "error" if other or google else "warn", "sent-elsewhere", (f"Google's crawler is sent to {place} instead of this page, visitors are not: the page can't be indexed, and sending only Google away counts as cloaking" if google else
            f"Phones are sent to {place} instead of this page, computers are not. " + ("A typical sign of a hacked site: find out who added the redirect" if other else "Google reads pages as a phone does, so it never sees this one: send phones to the same page")))
        return out
    status = same(xs, "status")
    if status and (status in (401, 403, 404, 410, 429, 451) or status >= 500):
        if google:
            refused[u] = status
        else:
            add("crawlability", "error", "phone-refused", f"Phones get the answer {status} for this page, computers get the page. Google reads pages as a phone does, so it can't index this one: look for a rule on devices in the server, the CDN or the theme")
        return out
    if not all(x["status"] == 200 and x["html"] for x in xs):
        return out
    if same(xs, "noindex") and not any(n["noindex"] for n in ns):
        add("crawlability", "error", "noindex-for-some", f"{'Only Google' if google else 'Only phones'} get{'s' if google else ''} a noindex on this page (robots meta tag or X-Robots-Tag header), {'visitors' if google else 'computers'} don't: Google "
            + ("takes the page out of its results" if google else "reads the phone version and takes the page out of its results") + ". Look in the theme, the SEO plugin and the CDN rules")
        return out
    before, after = ns[0]["parts"], xs[0]["parts"]
    total, extra = count(before), only_in(xs, ns, "parts")
    gone = only_in(ns, xs, "parts")
    empty = count(gone) >= max(40, 0.3 * total)
    if google and empty and count(after) < 0.5 * total and (any(x["wall"] for x in xs) or BLOCKED.search(" ".join(after)[:600] + " " + xs[0]["title"])):
        walls[u] = " ".join(after)[:70]
        return out
    links = only_in(xs, ns, "out")
    if google and links:
        add("crawlability", "error", "links-only-for-google", f"Google's crawler gets {len(links)} links to other websites that visitors don't see, e.g. {sorted(links)[0]}. That is cloaking, and a typical sign of a hacked site: find out who added them")
    if google and count(extra) >= 25 and not links and ns[0].get("paywall"):
        add("crawlability", "info", "bot-sees-different", f"Google's crawler gets {count(extra)} words that visitors don't, and the markup says that this text is for subscribers (isAccessibleForFree). Google allows that; check that the part named in the markup is the part that visitors can't read")
    elif google and count(extra) >= 25 and not links:
        add("crawlability", "warn", "bot-sees-different", f"Google's crawler gets {count(extra)} words that visitors don't: '{' '.join(extra)[:80]}…'. Showing search engines other content is cloaking. If you didn't set this up, the site may be hacked")
    if empty and count(extra) < 25:
        add("crawlability", "warn", "bot-sees-less" if google else "mobile-less-content", (f"Google's crawler gets about {count(gone)} words less than visitors (of {total}), e.g. '{' '.join(gone)[:80]}…': Google can only rank what it gets. Send it the same page" if google else
            f"Phones get about {count(gone)} words less than computers (of {total}), e.g. '{' '.join(gone)[:80]}…'. Google reads the phone version, so that text doesn't count. Show the same content on both"))
    elif empty and not google:
        add("crawlability", "warn", "mobile-less-content", f"Phones get other text than computers: about {count(gone)} words (of {total}) are missing there, e.g. '{' '.join(gone)[:80]}…'. Google reads the phone version. Show the same content on both")
    ways = lambda x: {split_url(a).path.rstrip("/") for a in x.get("inside") or ()}  # noqa: E731
    lost = sorted(set.intersection(*map(ways, ns)) - set.union(*map(ways, xs))) if not empty else []
    if len(lost) >= 3 and len(lost) >= 0.3 * len(ways(ns[0])):
        add("crawlability", "warn", "mobile-less-content", f"{len(lost)} links that {'visitors' if google else 'computers'} get are missing in the version for {'Google' if google else 'phones'}, e.g. {', '.join(lost[:3])[:90]}. Google reads the phone version and follows the links it finds there: put them into both")
    silent = mute(xs[0], ns[0]) & mute(xs[1], ns[1])
    if silent:
        add("ai-readable", "warn", "mobile-no-alt", f"{len(silent)} pictures have an alt text for {'visitors' if google else 'computers'} and none for {'Google' if google else 'phones'}, e.g. {sorted(silent)[0]}. Google reads the phone version: give it the same alt texts")
    whom = "Google's crawler gets" if google else "Phones get"
    for key, name in (("title", "title"), ("description", "description")):
        a, b = same(xs, key), same(ns, key)
        if a is None or b is None or a == b or not b:
            continue
        if not a or google or not set(words(a)) & set(words(b)):
            add("titles", "warn", "head-differs", f"{whom} {'no ' + name if not a else 'another ' + name + f': {a[:80]!r}'}, {'visitors' if google else 'computers'} get '{b[:80]}'. "
                + ("Showing Google something else is cloaking: send everyone the same" if google else "Google reads the phone version: give it the same title and description"))
    a, b = same(xs, "canonical"), same(ns, "canonical")
    if a is not None and b is not None and a != b and (a or not google) and not (a and b and split_url(a).path == split_url(b).path):
        add("crawlability", "warn", "head-differs", f"{whom} {'the canonical ' + a if a else 'no canonical'}, {'visitors' if google else 'computers'} get {b or 'none'}. Google may then drop this page from its results: send everyone the same canonical")
    a, b = same(xs, "types"), same(ns, "types")
    if a is not None and b is not None and a != b:
        more, less = sorted(a - b), sorted(b - a)
        if google and more:
            add("structured-data", "warn", "head-differs", f"Google's crawler gets {', '.join(more[:4])} in the structured data that visitors' HTML doesn't have. Google wants markup to describe what everyone sees: send the same to all")
        elif less and (len(less) >= 0.5 * len(b)):
            add("structured-data", "warn", "head-differs", f"{whom} the page without the structured data that {'visitors' if google else 'computers'} get ({', '.join(less[:4])}), so Google can't use it for rich results. Put it in every version")
    return out


def refused_to_google(refused: dict, walls: dict, asked: int, issues) -> None:
    """Pages that people get and Googlebot's name doesn't. A guard against fake Googlebots looks just like this from outside, when it covers all pages."""
    shut = {**{u: f"is answered with {s}" for u, s in refused.items()}, **{u: f"gets a notice instead ('{t}')" for u, t in walls.items()}}
    if asked >= 3 and len(shut) >= 0.8 * asked:
        issues.add("crawlability", "info", "googlebot-refused", f"All {len(shut)} pages asked for with Googlebot's name: it {sorted(shut.values())[0]}. That is right if the site checks that the real Googlebot comes from Google's addresses. Make sure with the URL inspection in Search Console")
        return
    for u, how in sorted(shut.items())[:10]:
        issues.add("crawlability", "error", "googlebot-refused", f"Visitors get this page, but a request with Googlebot's name {how}, while other pages let it through: Google can't index it. Look for a rule on bots in the firewall, the CDN or the server settings", u)


def robots_for_google(root: str, robots, issues) -> None:
    """robots.txt must be the same for Google."""
    if robots is None:
        return
    at = f"{split_url(root).scheme}://{split_url(root).netloc}/robots.txt"
    rows = [fetch(at, user_agent=GOOGLEBOT, timeout=12, retries=0) for _ in range(2)]
    again = fetch(at, timeout=12, retries=0)
    if again.ok and all(r.status in (401, 403, 429) or r.status >= 500 for r in rows):
        bad = rows[0].status >= 500 or rows[0].status == 429
        issues.add("crawlability", "error" if bad else "warn", "robots-other-for-google", f"robots.txt answers {rows[0].status} when Google's crawler asks and 200 to everyone else. " + ("Google then stops reading the whole site after a while: let it through" if bad else "Google treats that as a missing file, so none of your rules count: let it through"))
    elif again.ok and all(r.ok for r in rows) and rows[0].text() == rows[1].text() != again.text():
        issues.add("crawlability", "warn", "robots-other-for-google", "Google's crawler gets another robots.txt than everyone else. Serve one file to all: put rules for single crawlers inside it")


def pictures_for_google(html_pages: dict, robots, issues) -> None:
    """Pictures that Google's image crawler doesn't get: one from each folder, and the first of each page."""
    pick: dict = {}
    for u, p in html_pages.items():
        for img in ((p.get("_checks") or {}).get("image_urls") or [])[:3]:
            if same_site(img, u) and (robots is None or robots.image_allowed(img)[0]):
                pick.setdefault(img, u)
    pick = dict(list(pick.items())[:40])

    def shut(img):
        a = fetch(img, method="HEAD", user_agent=GOOGLE_IMAGES, timeout=8, retries=0).status
        return a if a in (401, 403, 404, 410, 429, 451) and fetch(img, method="HEAD", timeout=8, retries=0).ok and fetch(img, user_agent=GOOGLE_IMAGES, timeout=8, retries=0, max_bytes=2000).status == a else 0

    with cf.ThreadPoolExecutor(max_workers=8) as pool:
        bad = [(img, s) for img, s in zip(pick, pool.map(shut, pick)) if s]
    if bad:
        everywhere = len(bad) >= 3 and len(bad) >= 0.8 * len(pick)
        img, status = bad[0]
        issues.add("crawlability", "info" if everywhere else "warn", "images-refused-to-google", f"{len(bad)} of {len(pick)} pictures answer {status} to a request with the name of Google's image crawler, e.g. {path_of(img)}: they can't appear in Google Images. "
                   + ("Fine if the site checks that the real one comes from Google's addresses" if everywhere else "Look for a rule on bots or on hotlinking in the server or the CDN"), pick[img])


def from_google(root: str, html_pages: dict, issues) -> None:
    """Someone who clicks on a Google result: hacked servers send only those people away."""
    folders: dict = {}
    for u in html_pages:
        folders.setdefault(split_url(u).path.strip("/").split("/")[0] if split_url(u).path.count("/") > 1 else split_url(u).path, u)
    todo = list(dict.fromkeys(list(folders.values()) + list(html_pages)))[:25]

    def one(u):
        for agent in (None, PHONE):
            to = elsewhere(ask(u, agent, Referer="https://www.google.com/")["at"], u)
            if to and split_url(to).hostname != split_url(root).hostname and not elsewhere(ask(u, agent)["at"], u):
                return to
        return ""

    with cf.ThreadPoolExecutor(max_workers=6) as pool:
        for u, to in zip(todo, pool.map(one, todo)):
            if to:
                issues.add("crawlability", "error", "sneaky-redirect", f"People who come from Google are sent to {to[:90]}, people who type the address are not. That is how hacked sites hide it from their owners: check the server settings (.htaccess, plugins) and change the passwords", u)


def without_cookies(html_pages: dict, issues) -> None:
    """A page that shows only 'please allow cookies' to someone who has none: Googlebot never sends any."""
    for u, p in html_pages.items():
        parts = p.get("_text_parts") or []
        m = WANTS_COOKIES.search(" ".join(parts)) if count(parts) < 60 else None
        if not m:
            continue
        r = fetch(u, timeout=12, retries=0)
        sent = r.headers.get("set-cookie", "").split(";")[0]
        more = count(ask(u, Cookie=sent).get("parts", [])) if sent and r.ok else 0
        proven = more >= 3 * max(count(parts), 10)
        issues.add("crawlability", "error" if proven else "warn", "cookies-needed", f"Without cookies the page shows only '{m.group(0)[:70]}'" + (f"; with the site's own cookie it has {more} words" if proven else "")
                   + ". Googlebot and AI crawlers keep no cookies, so they see nothing else: show the content to everyone", u)


def phone_addresses(html_pages: dict, issues) -> None:
    """Pages with a phone version at an address of its own (rel=alternate media=…) must point at each other."""
    todo = [(u, m) for u, p in html_pages.items() if (m := (p.get("_checks") or {}).get("phone_page"))][:6]
    for u, m in todo:
        r = fetch(m, user_agent=PHONE, timeout=12, retries=0)
        if r.status in (404, 410) or r.status >= 500 or r.ok and split_url(r.final_url).path.rstrip("/") in ("", "/m") and split_url(u).path not in ("", "/"):
            issues.add("crawlability", "error", "phone-page-broken", f"The page names {m} as its version for phones, but that " + (f"answers {r.status}" if not r.ok else "leads to the homepage") + ". Google reads the phone version: bring it back, or remove the link", u)
        elif r.ok and "html" in r.headers.get("content-type", ""):
            v = look(r, m)
            want = {u.rstrip("/"), (html_pages[u].get("canonical") or u).rstrip("/")}
            if v["canonical"] not in want and not v["noindex"]:
                issues.add("crawlability", "warn", "phone-page-canonical", f"The version for phones ({m}) " + (f"names {v['canonical']} as its canonical" if v["canonical"] else "has no canonical") + f", not {path_of(u)}: Google then sees two separate pages. Give it a canonical to the page for computers", u)
            elif v["noindex"] and not html_pages[u].get("noindex"):
                issues.add("crawlability", "error", "noindex-for-some", f"The version for phones ({m}) has a noindex. Google reads the phone version, so the page can drop out of the results", u)


def skeleton(html: str) -> list[str]:
    """The tags of a page with their classes, without anything that changes from visit to visit."""
    return [re.sub(r"\s+", " ", m.group(1).lower() + " " + (c.group(1) if (c := re.search(r"\bclass\s*=\s*[\"']([^\"']*)", m.group(2), re.I)) else "") + (" open" if re.search(r"\sopen\b", m.group(2)) else ""))
            for m in re.finditer(r"<([a-z][a-z0-9-]*)\b([^>]*)>", html, re.I)]


def other_answers(html_pages: dict, issues) -> None:
    """The same address asked again: in another language, as a phone, and simply once more. For the homepage and up to 29 other pages."""
    from checks import language
    home = next((u for u in html_pages if split_url(u).path in ("", "/")), None)
    todo = list(dict.fromkeys(([home] if home else []) + sorted((u for u, p in html_pages.items() if p.get("_text_parts")), key=lambda u: -count(html_pages[u]["_text_parts"]))))[:30]
    spoken = lambda x: language(words(" ".join(x.get("parts") or [])), 4) or (x.get("lang") or "")[:2].lower()  # noqa: E731

    def one(u):
        out, p = [], html_pages[u]
        r = fetch(u, timeout=12, retries=0)
        if not r.ok or "html" not in r.headers.get("content-type", "").lower():
            return out
        own = {**look(r, u), "lang": parse_html(r.text()).lang}
        for code in [c for c in ("de", "fr", "en") if c != spoken(own)][:2]:
            q = fetch(u, headers={"Accept-Language": f"{code};q=1.0"}, timeout=12, retries=0)
            if q.ok and not elsewhere(q.final_url or u, u) and split_url(q.final_url or u).path.rstrip("/") == split_url(r.final_url or u).path.rstrip("/"):
                got = {**look(q, u), "lang": parse_html(q.text()).lang}
                if got.get("html") and spoken(own) and spoken(got) == code and got["title"] != own["title"]:
                    out.append(("crawlability", "warn", "language-same-address", f"This address answers in another language when the browser asks for it ('{own['title'][:40]}', and '{got['title'][:40]}' for {code}): Google asks without a language and finds only one of them. Give each language an address of its own, joined with hreflang"))
                    break
        pics = lambda x: {i for i in (normalize_url(s, u) for s in parse_html(x.text()).image_urls) if i and re.search(r"[?&][\w-]*=?\d{9,}", i)}  # noqa: E731
        first = pics(r)
        if first:
            second = fetch(u, timeout=12, retries=0)
            bare = lambda s: {re.sub(r"\?.*", "", x) for x in s}  # noqa: E731
            now = pics(second) if second.ok else set()
            moved = [x for x in sorted(first - now) if re.sub(r"\?.*", "", x) in bare(now)]
            if moved:
                out.append(("preview-images", "warn", "image-address-changes", f"{len(moved)} pictures get a new address on every visit, e.g. {path_of(moved[0])[:80]}: Google can't match them with the ones it knows, and browsers load them again each time. Use the date of the file, not the time of the visit"))
        ways = lambda x: {l for l in (normalize_url(h, u) for h in parse_html(x.text()).anchors) if l and same_site(l, u) and re.search(r"[?&][\w-]+=[^&]{6,}", l) and not re.search(r"nonce|token|csrf|logout|return|redirect|cart|add", l, re.I)}  # noqa: E731
        once = ways(r)
        if once:
            twice = fetch(u, timeout=12, retries=0)
            then = ways(twice) if twice.ok else once
            bare = lambda s: {x.split("?")[0] for x in s}  # noqa: E731
            fresh = [x for x in sorted(once - then) if x.split("?")[0] in bare(then - once)]
            if len(fresh) >= 2:
                out.append(("crawlability", "warn", "links-session-id", f"{len(fresh)} links get a new address on every visit, e.g. {path_of(fresh[0])[:80]}: a crawler finds new addresses for the same pages each time and loses its time in them. Link to the plain address, and count visits in another way"))
        a = fetch(u, user_agent=PHONE, timeout=12, retries=0)
        if a.ok and "user-agent" not in a.headers.get("vary", "").lower() and "html" in a.headers.get("content-type", "").lower():
            sent = [(skeleton(z.text()), look(z, u)) for z in (a, r, fetch(u, timeout=12, retries=0))]
            (bones, x), *n = sent
            words_too = count(only_in([x], [y for _, y in n], "parts")) + count(only_in([y for _, y in n], [x], "parts")) >= 3 if x.get("html") and all(y.get("html") for _, y in n) else False
            if x.get("html") and not elsewhere(x["at"], u) and n[0][0] == n[1][0] and n[0][1]["parts"] == n[1][1]["parts"] and (bones != n[0][0] or words_too):
                again = fetch(u, user_agent=PHONE, timeout=12, retries=0), fetch(u, timeout=12, retries=0)
                steady = [(skeleton(z.text()), look(z, u).get("parts")) for z in again] == [(bones, x["parts"]), (n[0][0], n[0][1]["parts"])]
            else:
                steady = False
            if steady:
                out.append(("crawlability", "info", "vary-missing", "Phones and computers get different HTML at this address, but the answer doesn't say so: add 'Vary: User-Agent', so that caches don't hand one version to the other"))
        return out

    with cf.ThreadPoolExecutor(max_workers=6) as pool:
        said = set()
        for u, rows in zip(todo, pool.map(one, todo)):
            for item, sev, code, msg in rows:
                if code not in said:
                    issues.add(item, sev, code, msg, u)
                said.add(code)


def fails_at_times(html_pages: dict, issues) -> None:
    """Another check met a server error on a page that answered 200 to the crawl, and could say nothing about it: ask again."""
    known = {i["url"] for i in getattr(issues, "items", []) if i["code"] in ("answers-fail-at-times", "googlebot-refused", "phone-refused")}
    for u in [u for u in html_pages if FAILED.get(u) and u not in known][:10]:
        if time_left() < 30:
            return
        bad = [fetch(u, timeout=15, retries=0, max_bytes=2000).status >= 500 for _ in range(6)]
        if 1 <= sum(bad) < len(bad):
            issues.add("crawlability", "error", "answers-fail-at-times", f"The page answered {sum(bad) + 1} of {len(bad) + 2} requests with a server error and the others normally. Google slows down and drops pages that keep failing: look for the cause in the server's error log", u)


def site_checks(root: str, html_pages: dict, robots, issues, probe: bool) -> None:
    without_cookies(html_pages, issues)
    phone_addresses(html_pages, issues)
    if not probe:
        return
    with cf.ThreadPoolExecutor(max_workers=5) as pool:
        jobs = [pool.submit(compare, html_pages, issues), pool.submit(robots_for_google, root, robots, issues), pool.submit(pictures_for_google, html_pages, robots, issues), pool.submit(from_google, root, html_pages, issues), pool.submit(other_answers, html_pages, issues)]
        for j in jobs:
            j.result()
    fails_at_times(html_pages, issues)
