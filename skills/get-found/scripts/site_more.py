"""What the server and the site's frame say: no HTTPS at all, slow answers, the page for missing addresses, robots.txt lines nobody reads, sizes of scripts."""
from __future__ import annotations

import re
from email.utils import parsedate_to_datetime

from _common import fetch, join_url, normalize_url, parse_html, path_of, same_site, split_url, time_left, words

HERE = re.compile(r"^(?:localhost|127\.|\[?::1)|\.(?:localhost|test|local)$|^(?:10|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.")
IGNORED = {"crawl-delay": "Google sets its own pace", "nofollow": "put rel=nofollow or a robots tag in the pages", "noarchive": "Google no longer keeps a cached copy", "host": "use redirects and canonicals", "clean-param": "only Yandex reads it", "request-rate": "no large engine reads it", "visit-time": "no large engine reads it"}
SECRET = re.compile(r"backup|\.(?:sql|zip|tar|gz|bak|env|log)\b|secret|hidden|private|confidential|password|passwd|internal|customers?-|export|dump|phpmyadmin|(?:^|/)\.git", re.I)
ASKS_FOR_IT = re.compile(r"(?:forgot|lost|reset|change|recover|user|users|account|login)[\w-]*[/_-]?password|password[/_-]?(?:reset|recovery|forgot|request)|\.(?:js|css)\b", re.I)  # the form for a new password is no secret
EMAIL_IN = re.compile(r"[\w.+-]{2,}(?:@|%40)[\w-]+\.(?!(?:png|jpe?g|gif|webp|avif|svg|js|css|html?|pdf)\b)[a-z]{2,}", re.I)
NOTHING_HERE = re.compile(r"404|not (?:be )?found|no longer|doesn['’]t exist|does not exist|can['’]t find|cannot find|couldn['’]t find|could not find|missing|gone|moved|nicht gefunden|existiert nicht|introuvable|n['’]existe pas|no encontrad|no existe|non trovata|niet gevonden|hittades inte|ikke fundet|não encontrad", re.I)
JUMPS_UP = re.compile(r"(?:onload\s*=|addEventListener\(\s*['\"](?:load|DOMContentLoaded|pageshow)['\"])[^;]{0,120}?(?:window\.)?scrollTo\(\s*(?:0\s*,\s*0|\{\s*top\s*:\s*0)", re.S)
DROPS_HASH = re.compile(r"history\.replaceState\([^)]{0,60}(?:location\.pathname(?!\s*\+)|location\.href\.split\(\s*['\"]#['\"]\s*\)\[0\])")


NUMBERS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()
COUNTED = re.compile(rf"\b(\d{{1,2}}|{'|'.join(NUMBERS[3:])})\b (?:[\w'’-]+ ){{0,3}}?(?:ways|tips|ideas|reasons|things|mistakes|steps|recipes|rules|questions|examples|facts|places|tricks|books|tools|exercises|secrets|signs|myths|lessons|projects|benefits|walks|gifts)\b", re.I)
PRICE_LATER = re.compile(r"(?:\b(?:see|view|show|find out|learn|reveal|get)\b (?:the |our |your |its )?price[^.!?\n]{0,70}?\b(?:basket|cart|bag|checkout|logged? in|signed? in|log in|sign in|register)\b|\bprice\b[^.!?\n]{0,30}\b(?:shown|appears?|visible|displayed)\b[^.!?\n]{0,50}\b(?:basket|cart|bag|checkout|log(?:ged)? in|sign(?:ed)? in|register(?:ed)?)\b)", re.I)
BUY = re.compile(r"\b(?:add to|put in(?:to)?) (?:the |your |my )?(?:basket|cart|bag)\b|\bbuy now\b|\border now\b", re.I)


def tree_text(tree) -> str:
    """The words of the page as they stand, menus and footers included."""
    return "\n".join(e.text() for e in tree.els if e.tag in ("p", "li", "td", "dd", "h1", "h2", "h3", "label", "small") and e.up is not None)[:200_000]


def big_drawing(e) -> bool:
    """A chart or plan inside the page (no icon, no logo) that nobody has named."""
    wide = lambda v: int(m.group(0)) if (m := re.match(r"\d+", str(v or ""))) else 0  # noqa: E731
    if any(k.startswith("aria-") or k == "role" for k in e.a) or re.search(r"icon|logo|arrow|spinner", " ".join(e.names), re.I) or any(c.tag == "title" for c in e.all()):
        return False
    around = list(e.ups())
    if any(u.tag in ("a", "button", "summary", "label", "header", "nav", "footer") or u.a.get("role") == "button" or u.a.get("aria-hidden") == "true" for u in around):
        return False
    box = (e.a.get("viewbox") or e.a.get("viewBox") or "").replace(",", " ").split()
    return wide(e.a.get("width")) >= 300 or not e.a.get("width") and any(u.tag == "figure" for u in around) and len(box) == 4 and wide(box[2]) >= 300


def page_facts(url: str, p, tree, html: str, noindex: bool, iss) -> dict:
    """Small things of one page. Returns facts for the rules over the whole site."""
    els = tree.els
    # ---------- noindex beside a canonical to somewhere else
    canon = next((normalize_url(l.get("href", ""), url) for l in p.link_rel("canonical") if l.get("href")), None)
    if noindex and canon and canon.rstrip("/") != url.rstrip("/"):
        iss.add("crawlability", "info", "noindex-and-canonical", f"The page says noindex and at the same time names {path_of(canon)} as its canonical: one says 'forget me', the other 'count me there'. Google advises against using both: keep the canonical if the two are the same page, the noindex if not", url)
    # ---------- scripts that move the reader
    scripts = "\n".join(p.inline_scripts)[:300_000]
    if m := JUMPS_UP.search(scripts) or DROPS_HASH.search(scripts):
        iss.add("page-experience", "info", "scroll-reset", f"A script {'jumps to the top when the page has loaded' if 'scrollTo' in m.group(0) else 'takes the part after # out of the address when the page loads'}: links straight to a passage, which Google and AI answers use, then end at the top. Leave the position alone when the address has a #", url)
    # ---------- an address with somebody's email in it
    leak = next((h for h in p.anchors if not h.lower().startswith(("mailto:", "javascript:", "#", "tel:")) and EMAIL_IN.search(h.split("//", 1)[-1].partition("/")[2] or h) and same_site(normalize_url(h, url) or "", url) and "//" not in EMAIL_IN.search(h).group(0)), None)
    if leak:
        iss.add("crawlability", "warn", "links-personal-data", f"A link carries an email address ({EMAIL_IN.sub('…@…', leak)[:90]}): addresses end up in logs and search results. Use a number that says nothing about the person", url)
    for f in els:
        if f.tag == "form" and (f.a.get("method") or "").lower() == "get" and not leak and not f.a.get("onsubmit"):
            told = next((i for i in f.all() if i.tag == "input" and i.a.get("type", "").lower() in ("email", "password", "tel") and i.a.get("name")), None)
            if told:
                iss.add("crawlability", "info", "links-personal-data", f"A form with a field for {told.a['type'].lower().replace('tel', 'the phone number')} is sent with method=get: what people type ends up in the address of the next page, in logs and in statistics. Use method=post", url)
                break
    # ---------- nosnippet box without an end
    if (box := re.search(r"<(div|section|span)\b[^>]*\bdata-nosnippet\b[^>]*>", html, re.I)) and box.group(1).lower() == "div":
        rest = re.sub(r"<!--.*?-->|<script\b.*?</script>", "", html[box.start():], flags=re.S | re.I)
        depth = 0
        for t in re.finditer(r"<(/?)div\b[^>]*>", rest, re.I):
            depth += -1 if t.group(1) else 1
            if depth == 0:
                break
        else:
            iss.add("titles", "warn", "nosnippet-open", "A <div data-nosnippet> is never closed: everything after it is kept out of Google's snippets and AI answers. Close it where the part ends that you mean", url)
    # ---------- headings that skip levels in an article
    levels = [int(e.tag[1]) for e in els if re.fullmatch("h[1-6]", e.tag) and e.text().strip() and not any(u.tag in ("footer", "nav", "aside", "header") for u in e.ups())]
    skips = [(a, b) for a, b in zip(levels, levels[1:]) if b > a + 1]
    if len(levels) >= 4 and len(skips) >= 2:
        iss.add("ai-readable", "info", "headings-skip", f"The headings jump from h{skips[0][0]} to h{skips[0][1]} and {len(skips) - 1} more time{'s' if len(skips) > 2 else ''}: go down one level at a time and set the size in the stylesheet. Readers' tools and AI use the levels to see what belongs together", url)
    # ---------- "ten ways", and there are six
    promise = next((e.text() for e in els if e.tag == "h1" and e.text().strip()), "")
    if m := COUNTED.search(promise):
        want = int(m.group(1)) if m.group(1).isdigit() else NUMBERS.index(m.group(1).lower())
        nums = [int(x.group(1)) for e in els if re.fullmatch("h[2-4]", e.tag) and (x := re.match(r"\s*(?:#|no\.?\s?|step |tip |reason )?(\d{1,2})\s*(?:[.):–—-]|\s)\s*\S", e.text(), re.I))]
        got = len(nums) if nums and sorted(nums) == list(range(1, len(nums) + 1)) else 0
        more = any(re.search(r"\bnext\b|\bpage \d|\bpart (?:\d|two|three)|load more|show more|show all", str(a.get("text") or ""), re.I) for a in p.anchor_info if not a["furniture"]) or bool(p.link_rel("next"))
        if got >= 3 and want >= 3 and got != want and not more:
            iss.add("titles", "warn" if got < want else "info", "title-count", f"The heading promises '{m.group(0)[:60]}', the page has {got}: {'readers count, and feel cheated. ' if got < want else ''}Write the number that is there", url)
    # ---------- the price waits in the basket
    body = tree_text(tree)
    if (m := PRICE_LATER.search(body)) and any(BUY.search(e.text() or str(e.a.get("value") or "")) for e in els if e.tag in ("button", "a", "input")):
        near = body[max(0, m.start() - 1500):m.end() + 1500]
        if not re.search(r"\bpric(?:e|es)\b\W{0,4}(?:from |now |only )?(?:[$£€]\s?\d|\d[\d.,]*\s?(?:€|eur|usd|gbp))", near, re.I):
            iss.add("structured-data", "info", "price-hidden", f"The page says '{m.group(0).strip()[:90]}' and gives no price: Google's shopping results take only products whose page shows the price, and people leave to look for it elsewhere. Fine for trade customers with prices of their own", url)
    # ---------- films
    for v in (e for e in els if e.tag == "video"):
        src = v.a.get("src") or ""
        if src.startswith("blob:"):
            iss.add("structured-data", "warn", "video-no-address", "A <video> has a blob: address, which exists only in the visitor's browser: Google can't fetch the film. Name the file in <source src> or in VideoObject.contentUrl", url)
            break
    icons = {f for f in re.findall(r"(font-?awesome|material-?icons|glyphicons?|icomoon|fontello|ionicons|bootstrap-icons|themify)", " ".join(str(l.get("href", "")) for l in p.links), re.I)}
    drawing = any(big_drawing(e) for e in els if e.tag == "svg")
    return {"icons": min(icons, default=""), "mute_drawing": drawing, "can_play": any(e.tag in ("video", "iframe", "embed", "object") for e in els) or bool(re.search(r"youtu\.?be|vimeo|wistia|\.(?:mp4|m3u8|webm|mov)\b|player", html, re.I))}


def robots_lines(robots, body: bytes, iss) -> None:
    found = {}
    for raw in body.decode("utf-8", "replace").lstrip("\ufeff").splitlines():
        key, colon, value = raw.split("#")[0].partition(":")
        key = key.strip().lower()
        if colon and key in IGNORED:
            found.setdefault(key, raw.strip()[:60])
    if found:
        iss.add("crawlability", "info", "robots-line-ignored", "Google passes over " + ", ".join(f"'{v}' ({IGNORED[k]})" for k, v in list(found.items())[:4]) + " in robots.txt. Harmless, but don't rely on it")
    shown = [v for v in dict.fromkeys(m.group(1).strip() for m in re.finditer(rb"(?im)^\s*disallow\s*:\s*([^#\r\n]+)", body)) if SECRET.search(v.decode("utf-8", "replace")) and not ASKS_FOR_IT.search(v.decode("utf-8", "replace"))]
    if shown:
        names = [v.decode("utf-8", "replace")[:50] for v in shown]
        iss.add("crawlability", "info", "robots-names-secrets", f"robots.txt names places that look private ({', '.join(names[:4])}). Anybody can read this file, and it keeps nobody out: protect them with a password, and take the lines out")
    try:
        body.decode("utf-8")
    except UnicodeDecodeError as e:
        if body[:2] not in (b"\xff\xfe", b"\xfe\xff"):
            line = body[:e.start].count(b"\n")
            iss.add("crawlability", "warn", "robots-encoding", f"robots.txt is not saved as UTF-8 (line {line + 1}: '{body.splitlines()[line].decode('latin-1')[:60]}'): Google may skip what it can't read, and then that rule doesn't hold. Save it as UTF-8")


def site_checks(root: str, html_pages: dict, robots, issues, th: dict) -> None:
    live = {u: p for u, p in html_pages.items() if not p.get("forwards_to")}
    host = split_url(root).hostname or ""
    at_home = bool(HERE.search(host))
    if not live:
        return
    first = next(iter(live))
    # ---------- what a template repeats on every page: said once
    frame = {u: p.get("_frame") or {} for u, p in live.items()}
    more = lambda on: f". The same on {len(on) - 1} more page{'s' if len(on) > 2 else ''}" if len(on) > 1 else ""  # noqa: E731
    if on := [u for u, f in frame.items() if f.get("icons")]:
        issues.add("page-experience", "info", "icon-font", f"The small signs come from an icon font ({frame[on[0]]['icons']}): a whole font for a few pictures, and nothing or a box shows until it is there. web.dev advises SVG{more(on)}", on[0])
    if on := [u for u, f in frame.items() if f.get("mute_drawing")]:
        issues.add("ai-readable", "info", "svg-no-title", f"A large drawing in the page (inline SVG) has no <title> and no aria-label: neither Google nor a screen reader learns what it shows. Add <title> as its first child, or aria-hidden=\"true\" if it is only decoration{more(on)}", on[0])
    # ---------- no HTTPS at all
    if first.startswith("http://") and not at_home and not any(i["code"] in ("http-not-redirected", "certificate-invalid") for i in issues.items):
        r = fetch("https://" + split_url(first).netloc.removesuffix(":80") + path_of(first), timeout=10, retries=1, max_bytes=2000)
        if r.ok and (r.final_url or "").startswith("https://"):
            issues.add("crawlability", "error", "http-not-redirected", "The site answers over http:// and doesn't move visitors to https://, which works too: the site is there twice, once unprotected. Redirect every http address with a 301", first)
        else:
            issues.add("crawlability", "error", "no-https", f"The site is served over plain http://, and https:// doesn't work ({r.error or r.status}): browsers call it 'Not secure', and Google prefers HTTPS pages. Get a certificate (free from Let's Encrypt, or switch it on at your host) and redirect every http address with a 301", first)
    # ---------- answers that are neither quick nor slow
    good, poor = th["server_answer_good_ms"], th["server_answer_poor_ms"]
    some = sorted((p.get("elapsed_ms") or 0, u) for u, p in live.items())
    if len(some) >= 3 and some[len(some) // 2][0] > good and not any(i["code"] == "server-slow" for i in issues.items) and time_left() > 40:
        took = sorted((min(fetch(u, timeout=10, retries=0, max_bytes=512).elapsed_ms for _ in range(2)), u) for _, u in some[len(some) // 2:][:3])
        if good < took[0][0] and took[0][0] <= poor:
            issues.add("page-experience", "info", "server-slow", f"The server takes {took[0][0] / 1000:.1f} to {took[-1][0] / 1000:.1f} seconds before it answers ({', '.join(path_of(u) for _, u in took)}; measured three times from this computer): web.dev calls up to {good / 1000:.1f} good. Keep finished pages in a cache on the server or at a CDN", took[-1][1])
    # ---------- the page for addresses that don't exist
    r = fetch(join_url(root, "/get-found-no-such-page"), timeout=10, retries=0, max_bytes=500_000)
    if r.status == 404 and "html" in (r.headers.get("content-type") or "html").lower():
        p = parse_html(r.text())
        text = p.visible_text()
        ways = [h for h in p.anchors if not h.startswith(("#", "javascript:"))]
        if not p.root_containers and not p.scripts:
            if not ways and "<form" not in r.text().lower():
                issues.add("crawlability", "info", "not-found-page-bare", f"The page for missing addresses says only '{' '.join(text.split())[:60]}' and leads nowhere. People who follow an old link are lost: say that the page is gone, and give a link to the homepage, the main pages or a search box")
            elif text and not NOTHING_HERE.search(text + " " + (p.title or "")):
                issues.add("crawlability", "info", "not-found-page-bare", "The page for missing addresses answers 404, but doesn't say in words that the page is missing: people think the site is broken. Say it plainly, and show the way on")
    if r.status in (200, 404, 410) and (r.headers or {}).get("retry-after") is None:
        shut = [u for u, p in html_pages.items() if p.get("status") == 503]
        if shut:
            issues.add("crawlability", "info", "closed-no-retry", f"{path_of(shut[0])} answers 503 without a Retry-After header: say when crawlers should come back", shut[0])
    # ---------- does the server keep its word about what is unchanged?
    for u in list(live)[:1]:
        a = fetch(u, timeout=10, retries=0, max_bytes=600_000)
        tag, day = (a.headers or {}).get("etag"), (a.headers or {}).get("last-modified")
        if day:
            try:
                parsedate_to_datetime(day)
            except (TypeError, ValueError, IndexError):
                issues.add("crawlability", "info", "last-modified-invalid", f"The Last-Modified header is '{day[:40]}', which is no HTTP date: write it like 'Thu, 14 May 2026 10:00:00 GMT', or crawlers can't use it", u)
                day = None
        if (tag or day) and a.ok:
            b = fetch(u, headers={**({"If-None-Match": tag} if tag else {}), **({"If-Modified-Since": day} if day else {})}, timeout=10, retries=0, max_bytes=600_000)
            if b.status == 200 and b.body == a.body and b.body:
                issues.add("crawlability", "info", "no-304", f"{path_of(u)} comes with {'an ETag' if tag else 'a Last-Modified header'}, but the server sends the whole page again when a crawler asks whether it has changed: let it answer 304 and nothing else. That saves time for both sides", u)
    # ---------- files the page needs, over the limit Google reads
    files: dict = {}
    for u, p in live.items():
        for f in ((p.get("_checks") or {}).get("scripts") or []) + ((p.get("_behind") or {}).get("styles") or []):
            files.setdefault(f, []).append(u)
    limit = th["html_max_bytes"]
    for f in sorted(files, key=lambda f: -len(files[f]))[:8]:
        if time_left() < 30 or not same_site(f, root):
            continue
        h = fetch(f, method="HEAD", timeout=8, retries=0)
        size = int(h.headers.get("content-length") or 0) if h.ok and str(h.headers.get("content-length") or "").isdigit() else 0
        if size > limit:
            issues.add("crawlability", "warn", "file-too-large", f"{path_of(f)} has {size / 1048576:.1f} MB: Google reads the first {limit // 1048576} MB of a file and leaves the rest, so what the end of it draws is missing in the results. Split it", files[f][0])
            break
