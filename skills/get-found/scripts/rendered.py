#!/usr/bin/env python3
"""What the pages become once their scripts have run, seen with the Chrome, Edge or Chromium on this computer.

Used by audit.py. It opens each page the way Google renders one: a phone screen, then the same page on a very tall screen, without a
click, a scroll or a stored cookie. The browser keeps its own name and adds this audit's. It reports as a warning only what the page
itself contradicts (canonical, noindex, address), after a second look; what it saw on the way is a hint.
"""
from __future__ import annotations

import json
import queue
import re
import socket
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import quote

import painted
from _common import USER_AGENT, fetch, normalize_url, path_of, same_site, site_key, split_url, words
from checks import FAILED, NOT_FOUND
from seen import ASKS_AGE
from speed import Tab, find_browser, hands_off, start_browser, stop_browser

TROUBLE = (RuntimeError, OSError, TimeoutError, KeyError, StopIteration, ValueError, IndexError, socket.timeout)
WIDTH, HEIGHT = 412, 823
# counters of visits that would show this audit in the owner's figures
NOT_LOADED = ["*google-analytics.com/*", "*/g/collect*", "*facebook.com/tr*", "*doubleclick.net/*", "*hotjar.com/*", "*clarity.ms/*", "*matomo.php*", "*plausible.io/api*"]
WATCH = """(() => { if (window.__gf) return; const m = window.__gf = {cls: 0, by: '', px: 0, task: 0, at: 0};
const on = (type, fn) => { try { new PerformanceObserver(l => l.getEntries().forEach(fn)).observe({type, buffered: true}) } catch (e) {} };
on('longtask', e => { if (e.duration > m.task) { m.task = e.duration; m.at = e.startTime } });
on('layout-shift', e => { if (e.hadRecentInput) return; m.cls += e.value;
  for (const s of e.sources || []) { const d = s.currentRect.top - s.previousRect.top; if (d > m.px && s.previousRect.height > 0) { m.px = d; const n = s.node && (s.node.tagName ? s.node : s.node.parentElement); m.by = n ? (n.innerText || n.tagName).slice(0, 60) : '' } } }); })()"""
READ = """(() => { const q = s => [...document.querySelectorAll(s)], one = e => (e.innerText || '').replace(/\\s+/g, ' ').trim();
const shown = e => { const s = getComputedStyle(e), r = e.getBoundingClientRect(); return s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > 0.05 && r.width > 0 && r.height > 0 };
let cover = null; const W = document.documentElement.clientWidth, H = window.innerHeight, seen = new Map();
for (const x of [.15, .5, .85]) for (const y of [.15, .4, .6, .85]) { let e = document.elementFromPoint(W * x, H * y), top = null;
  for (; e && e !== document.body && e !== document.documentElement; e = e.parentElement) if (['fixed', 'absolute'].includes(getComputedStyle(e).position) || e.tagName === 'DIALOG') top = e;
  if (top) seen.set(top, (seen.get(top) || 0) + 1) }
for (const [e, n] of seen) if (n >= 10 && shown(e) && !e.querySelector('h1, main, article') && one(e).split(' ').length >= 4 && (getComputedStyle(e).position === 'fixed' || e.tagName === 'DIALOG' || +getComputedStyle(e).zIndex > 1)) cover = one(e).slice(0, 300);
const ads = q('ins.adsbygoogle, iframe[src*="doubleclick"], iframe[src*="googlesyndication"], aside, div, section').filter(e => (/^(INS|IFRAME)$/.test(e.tagName) || /(^|[\\s_-])(ad|ads|advert\\w*|sponsor\\w*|werbung|anzeige|publicit\\w*|publicidad)($|[\\s_-])/i.test(e.className + ' ' + e.id) || /^(advertisement|sponsored|anzeige|werbung|publicité|publicidad|advertentie|reklama)\\b/i.test(one(e).slice(0, 20))) && shown(e) && one(e).split(' ').length < 60)
  .map(e => { const r = e.getBoundingClientRect(); return Math.max(0, Math.min(r.bottom, H) - Math.max(r.top, 0)) * Math.min(r.width, W) / (W * H) });
const x0 = scrollX, y0 = scrollY; scrollTo(400, y0); const sideways = scrollX; scrollTo(x0, y0);
let wide = null; if (Math.max(innerWidth, W + sideways) > SCREEN + 20) for (const e of q('body *')) { const r = e.getBoundingClientRect(); if (r.width > SCREEN + 20 && shown(e) && !(e.parentElement && e.parentElement.getBoundingClientRect().width > SCREEN + 20 && e.parentElement !== document.body)) { wide = e.tagName.toLowerCase() + (e.className && typeof e.className === 'string' ? '.' + e.className.trim().split(/\\s+/)[0] : '') + ' ' + Math.round(r.width); break } }
return JSON.stringify({href: location.href, title: document.title, lang: document.documentElement.lang,
 canonical: q('link[rel~=canonical i]').map(e => e.href), robots: q('meta[name=robots i], meta[name=googlebot i]').map(e => e.content).join(','),
 viewport: q('meta[name=viewport i]').map(e => e.content).join(';'), h1: q('h1').filter(shown).map(one).slice(0, 5),
 text: (document.body ? document.body.innerText : '').slice(0, 60000), whole: q('body *').filter(e => !['SCRIPT', 'STYLE', 'TEMPLATE', 'NOSCRIPT'].includes(e.tagName)).slice(0, 20000).map(e => [...e.childNodes].filter(n => n.nodeType === 3).map(n => n.data).join(' ')).join(' ').replace(/\\s+/g, ' ').slice(0, 150000),
 empty: q('img').filter(e => !e.getAttribute('src') && !e.currentSrc && !(e.closest('picture, video, template'))).map(e => Object.values(e.dataset).find(v => /\\.(png|jpe?g|webp|avif|gif|svg)/i.test(v)) || e.alt || e.className || '?').slice(0, 30), images: document.images.length,
 cover, ads: Math.max(0, ...ads), sideways: Math.round(Math.max(innerWidth, W + sideways)), wide, ...window.__gf}) })()""".replace("SCREEN", str(WIDTH))


class Browser:
    """One headless browser with a throw-away profile, and a few tabs in it."""

    def __init__(self, path: str):
        self.profile = tempfile.mkdtemp(prefix="get-found-look-")
        self.proc = start_browser(path, self.profile, "--disable-background-timer-throttling", "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows")
        file, stop = Path(self.profile) / "DevToolsActivePort", time.monotonic() + 15
        while not (file.exists() and file.read_text().strip()):
            if time.monotonic() > stop or self.proc.poll() is not None:
                self.close()
                raise RuntimeError("the browser did not start")
            time.sleep(0.1)
        self.port = file.read_text().split()[0]
        first = json.loads(fetch(f"http://127.0.0.1:{self.port}/json/list").body)
        self.main = Tab(next(x for x in first if x["type"] == "page")["webSocketDebuggerUrl"])
        hands_off(self.main)
        self.name = self.main.call("Browser.getVersion")["userAgent"] + " " + re.sub(r"^.*?(get-found-audit[^;]*);\s*(\+[^)]*).*$", r"\1 (\2)", USER_AGENT)

    def tab(self) -> Tab:
        target = self.main.call("Target.createTarget", url="about:blank", newWindow=True)["targetId"]  # a tab behind another one would run no animations
        t = Tab(f"ws://127.0.0.1:{self.port}/devtools/page/{target}")
        t.target, t.name, t.speaks = target, self.name, ""
        for domain in ("Page", "Network", "Runtime", "Log"):
            t.call(domain + ".enable")
        t.call("Network.setBlockedURLs", urls=NOT_LOADED)
        t.call("Emulation.setUserAgentOverride", userAgent=self.name)
        t.call("Emulation.setTouchEmulationEnabled", enabled=True)
        t.call("Emulation.setFocusEmulationEnabled", enabled=True)
        t.call("Page.addScriptToEvaluateOnNewDocument", source=WATCH + ";" + painted.BEFORE + ";window.alert=window.print=()=>{};window.confirm=()=>false;window.prompt=()=>null;")
        return t

    def close(self) -> None:
        stop_browser(self.proc, self.profile)


def look(t: Tab, url: str, settle: float = 2.2, wide: bool = False, language: str = "") -> dict:
    """The page after its scripts have run, first on a phone, then on a very tall phone (Google's way to see what lies below)."""
    t.events.clear()
    t.call("Network.clearBrowserCookies")
    t.call("Storage.clearDataForOrigin", origin="{0.scheme}://{0.netloc}".format(split_url(url)), storageTypes="local_storage,session_storage,indexeddb,service_workers")
    if language or t.speaks:
        t.call("Emulation.setUserAgentOverride", userAgent=t.name, acceptLanguage=language or "en-US,en")
        t.speaks = language
    t.call("Emulation.setDeviceMetricsOverride", width=1280 if wide else WIDTH, height=HEIGHT, deviceScaleFactor=1, mobile=not wide)
    if (nav := t.call("Page.navigate", url=url, transitionType="link")).get("errorText"):
        raise RuntimeError(nav["errorText"])
    loaded = t.wait("Page.loadEventFired", 9)
    t.wait("never", settle)
    t.call("Runtime.evaluate", expression="1")  # waits for a script that is still at work
    t.wait("never", 0.15)
    read = lambda: json.loads(t.call("Runtime.evaluate", expression=READ, returnByValue=True)["result"]["value"])  # noqa: E731
    out = read()
    out["paint"] = json.loads(t.call("Runtime.evaluate", expression=painted.READ, returnByValue=True)["result"].get("value") or "{}") if not wide else {}
    t.call("Emulation.setDeviceMetricsOverride", width=WIDTH, height=9000, deviceScaleFactor=1, mobile=True)
    t.wait("never", 1.0)
    below = read()
    out["empty"], out["text"] = below["empty"], below["text"] if len(below["text"]) > len(out["text"]) else out["text"]
    out["loose"] = json.loads(t.call("Runtime.evaluate", expression=painted.LOOSE, returnByValue=True)["result"].get("value") or "[]") if not wide else []
    out["files"], out["idle"] = painted.files_of(t.events), painted.unused_preloads(t.events)
    first = next((e["params"]["response"]["status"] for e in t.events if e.get("method") == "Network.responseReceived" and e["params"].get("type") == "Document"), None)
    out["status"], out["loaded"] = first, loaded
    out["stopped"] = [(d.get("url") or "", (d.get("exception") or {}).get("description") or d.get("text") or "") for e in t.events if e.get("method") == "Runtime.exceptionThrown" and (d := e["params"].get("exceptionDetails"))]
    return out


def visit(urls: list[str], seconds: float, tabs: int = 6) -> tuple[dict, Browser] | None:
    """{url: what the page became}, as far as the time goes. None when there is no browser."""
    path = find_browser()
    if not path or seconds < 8:
        return None
    b, todo, got, stop = Browser(path), queue.Queue(), {}, time.monotonic() + seconds
    for u in urls:
        todo.put(u)

    def work():
        t = None
        while time.monotonic() < stop - 4:
            try:
                u = todo.get_nowait()
            except queue.Empty:
                break
            try:
                t = t or mine.pop()
                got[u] = look(t, u)
            except TROUBLE:
                t = None
                try:
                    with lock:
                        mine.append(b.tab())
                except TROUBLE:
                    break
    lock, mine = threading.Lock(), [b.tab() for _ in range(max(1, min(tabs, len(urls))))]
    team = [threading.Thread(target=work, daemon=True) for _ in mine]
    for x in team:
        x.start()
    for x in team:
        x.join(max(0.1, stop + 12 - time.monotonic()))
    return got, b


# ---------------------------------------------------------------- what it means

_ASKS_LEAVE = re.compile(r"\b(?:cookies?|consent|privacy|datenschutz|einwillig\w*|confidentialit\w*|privacidad|zustimm\w*|rgpd|gdpr|dsgvo|18 years|legal (?:drinking )?age|over 18|how old|choose your (?:country|region|language|location)|select your (?:country|region|language|location))\b", re.I)


def may_cover(text: str) -> bool:
    """Boxes the law asks for, and the choice of a country, may lie over a page."""
    return bool(_ASKS_LEAVE.search(text) or ASKS_AGE.search(text))


def plain(url: str) -> str:
    """The address without what campaigns, languages and trackers hang on it."""
    p = split_url(url)
    return site_key(p.netloc) + "|" + (re.sub(r"/index\.\w+$", "/", p.path).rstrip("/") or "/").lower()


def closed(robots: str) -> bool:
    """noindex or none as a rule of its own: the 'none' of max-image-preview:none is about pictures."""
    return bool(re.search(r"\b(?:noindex|none)\b", re.sub(r"max-[\w-]+\s*:\s*[\w-]+", "", robots, flags=re.I), re.I))


def without_language(url: str) -> str:
    """The address without its language folder: /de/preise and /preise are versions of one page, if they are named alike."""
    host, path = plain(url).split("|", 1)
    return host + re.sub(r"^/[a-z]{2}(?:[-_][a-z]{2,4})?(?=/|$)", "", path).rstrip("/")


def differs(url: str, page: dict, d: dict, names: set) -> list[tuple]:
    """(item, severity, code, message) for what the scripts have made of this page. Warnings are looked at twice by site_checks."""
    raw, out = page.get("_read") or {}, []
    if d["status"] != 200 or page.get("forwards_to"):  # a page that only forwards is reported as one
        return out
    if same_site(d["href"], url) and plain(d["href"]) != plain(url) and without_language(d["href"]) == without_language(url):
        return [("crawlability", "warn", "language-redirect", f"A script sends a browser that is set to English on from here to {path_of(d['href'])[:80]}, without asking. Google's crawler comes with such a browser too, so it may never keep this version. Google advises against it: leave people where they are and offer a link to the other language")]
    if plain(d["href"]) != plain(url) or not same_site(d["href"], url):
        return [("crawlability", "warn", "script-redirect", f"A script sends every visitor on to {path_of(d['href'])[:80] if same_site(d['href'], url) else d['href'][:80]}. If the page has moved, use a 301 on the server; if not, take the script out: Google follows it and doesn't keep this page")]
    was, now = page.get("canonical") or "", next((normalize_url(x) for x in d["canonical"] if normalize_url(x)), "")
    if was and now and was.rstrip("/") != now.rstrip("/"):
        out.append(("crawlability", "warn", "canonical-by-script", f"The HTML names {path_of(was)} as canonical, and a script changes that to {path_of(now) if same_site(now, url) else now}. Google sees both and picks one itself: write the right one into the HTML and leave it alone"))
    if closed(raw.get("robots", "")) and not closed(d["robots"]) and page.get("noindex") and not page.get("_header_noindex"):
        out.append(("crawlability", "warn", "noindex-by-script", "The HTML says noindex, and a script takes that away later. Google may stop at the noindex and never run the script: send the right robots tag from the start"))
    if closed(d["robots"]) and not page.get("noindex"):
        out.append(("crawlability", "warn", "noindex-by-script", "A script adds a noindex to the page after it has loaded. Google obeys it when it runs the script, and the page drops out of the results. Remove it if the page should be found"))
    a, b = (" ".join(words(x)) for x in (raw.get("title", ""), d["title"]))
    if a and a != b and not re.sub(r"\W|\d", "", d["title"].replace(raw.get("title", ""), "")) == "":
        poor = not b or b in names or len(b.split()) <= 2 and set(b.split()) < set(a.split())
        out.append(("titles", "warn" if poor else "info", "title-by-script", f"The HTML says '{raw['title'][:60]}', and a script changes the title to '{d['title'][:60]}'" + (", which no longer says what the page is about" if poor else ". Google may take either: send the right one from the start")))
    if re.search(r"user-scalable\s*=\s*(?:no|0)|maximum-scale\s*=\s*1(?:\.0+)?\b", d["viewport"], re.I) and not page.get("_fixed_zoom"):
        out.append(("page-experience", "info", "viewport-no-zoom", "A script changes the viewport tag so that visitors can't enlarge the page. Take maximum-scale and user-scalable out"))
    if len(d["empty"]) >= 2 or d["empty"] and d["images"] <= 3:
        out.append(("preview-images", "info", "images-no-src", f"{len(d['empty'])} of {d['images']} images still have no address after the page has loaded and all of it is on the screen, e.g. '{d['empty'][0][:60]}'. A script fills them in only after a scroll or a click, and Google does neither: use src with loading=\"lazy\""))
    if d.get("cover") and not may_cover(d["cover"]):
        out.append(("page-experience", "info", "full-screen-popup", f"Within three seconds something lies over the whole phone screen: '{d['cover'][:80]}'. Google asks for small banners instead (legal notices are fine)"))
    if d.get("ads", 0) >= 0.5:
        out.append(("page-experience", "info", "ads-fill-screen", f"An advertisement takes up {100 * d['ads']:.0f}% of the first phone screen, so what people came for begins below it. Google advises against such ads at the top of a page: move it down, or make it smaller"))
    if d.get("cls", 0) > 0.1 and d.get("px", 0) >= 60:
        out.append(("page-experience", "info", "banner-pushes-text", f"After loading, the page jumps down by {d['px']:.0f} pixels" + (f" (at '{d['by'][:50]}')" if d.get("by") else "") + f": layout shift {d['cls']:.2f}, where Google wants under 0.1. Keep room free for what comes late, or lay it over the page"))
    if d.get("sideways", 0) > WIDTH + 20 and d.get("wide") and re.search("width", d["viewport"], re.I):
        out.append(("page-experience", "info", "wider-than-phone", f"On a phone {WIDTH} pixels wide the page is {d['sideways']} pixels wide, so it moves sideways; the widest part is <{d['wide'].split()[0]}> with {d['wide'].split()[-1]} pixels. Let its width follow the screen, or give it a box of its own that scrolls"))
    if d.get("task", 0) >= 900:
        out.append(("page-experience", "info", "long-task", f"A script keeps the browser busy for {d['task'] / 1000:.1f} seconds in one go: until it is done, no tap gets an answer, and phones are slower than this computer. Google wants an answer within 0.2 seconds: cut the work into pieces, or do it in a worker"))
    own = [(f, why.split("\n")[0]) for f, why in d.get("stopped", []) if (not f or same_site(f, url)) and re.match(r"(?:Uncaught )?(?:Type|Reference|Syntax|Range)Error", why)]
    if own:
        where = f" in {path_of(own[0][0])[:60]}" if own[0][0] and plain(own[0][0]) != plain(url) else ""
        out.append(("crawlability", "info", "script-error", f"A script of this page{where} stops with an error: '{own[0][1][:120]}'. Whatever it was to put on the page after that is missing, for visitors and for Google. Open the page and look what is not there"))
    # ---------- text
    had = words(" ".join(x for x in raw.get("lines", [])))
    seen_now, there = words(d["text"]), set(words(d["whole"]))
    main = page.get("_main_words") or []
    gone = [w for w in main if w not in there]
    if len(main) >= 60 and len(gone) >= 0.3 * len(main) and len(gone) >= 40 and len(there) > 20:
        out.append(("crawlability", "info", "text-removed-by-script", f"On a phone screen, scripts take about {100 * len(gone) // len(main)}% of the page's text away again, e.g. '{' '.join(gone[:12])}…'. Google reads the page as a phone sees it: keep the text there for everyone"))
    old = set(had)
    new = [w for w in seen_now if w not in old]
    if len(new) >= 60 and len(new) >= 0.4 * len(seen_now):
        out.append(("ai-readable", "info", "text-only-by-script", f"About {len(new)} words of this page come from scripts and are not in its HTML, e.g. '{' '.join(new[:12])}…'. Google reads them after rendering; most AI crawlers run no scripts and never see them"))
    return out


def added_lines(raw: dict, text: str) -> list[str]:
    """What a reader of the page sees and the HTML doesn't have, for the reading step."""
    old = " ".join(words(re.sub(r"\]\([^)\s]*(?: rel=[^)]*)?\)", " ", " ".join(raw.get("lines", [])))))  # without the addresses behind the links
    out = [" ".join(x.split()) for x in text.split("\n")]
    return [x[:400] for x in dict.fromkeys(out) if len(words(x)) >= 2 and " ".join(words(x)) not in old][:40]


def longer(b: Browser, root: str, got: dict, pages: dict, issues) -> None:
    """Two things that one short visit doesn't show: a popup that waits, and links to a heading further down."""
    say = lambda t, js: t.call("Runtime.evaluate", expression=js, returnByValue=True)["result"].get("value")  # noqa: E731
    fine = lambda d: d["status"] == 200 and not d.get("cover")  # noqa: E731
    first = [u for u, d in got.items() if u.rstrip("/") == root.rstrip("/") and fine(d)]
    first += [u for u, d in got.items() if u not in first and fine(d) and len(words(d["text"])) >= 80][:2]
    jump = next(((u, d["paint"]["far"]) for u, d in got.items() if fine(d) and (d.get("paint") or {}).get("far") and plain(d["href"]) == plain(u)), None)

    def stay(u):
        t = b.tab()
        t.events.clear()
        t.call("Emulation.setDeviceMetricsOverride", width=WIDTH, height=HEIGHT, deviceScaleFactor=1, mobile=True)
        t.call("Page.navigate", url=u, transitionType="link")
        t.wait("Page.loadEventFired", 8)
        t.wait("never", 3)
        say(t, "scrollTo(0, document.body.scrollHeight * 0.6)")
        t.wait("never", 5)
        say(t, "for (const k of ['mouseout', 'mouseleave']) document.dispatchEvent(new MouseEvent(k, {clientY: -5, bubbles: true, relatedTarget: null})), document.documentElement.dispatchEvent(new MouseEvent(k, {clientY: -5, bubbles: true, relatedTarget: null}))")
        t.wait("never", 6)
        d = json.loads(say(t, READ))
        if d.get("cover") and not may_cover(d["cover"]):
            late.append((u, d["cover"]))

    def leap(u, name):
        t = b.tab()
        t.events.clear()
        t.call("Emulation.setDeviceMetricsOverride", width=WIDTH, height=HEIGHT, deviceScaleFactor=1, mobile=True)
        t.call("Page.navigate", url=u.split("#")[0] + "#" + quote(name), transitionType="link")
        t.wait("Page.loadEventFired", 8)
        t.wait("never", 2.5)
        where = json.loads(say(t, "JSON.stringify([location.hash, scrollY, (document.getElementById(" + json.dumps(name) + ") || document.body).getBoundingClientRect().top])"))
        if (not where[0] or where[1] < 50) and where[2] > HEIGHT:
            missed.append((u, name, where))

    def careful(f, *a):
        try:
            f(*a)
        except TROUBLE:
            pass
    late, missed = [], []
    team = [threading.Thread(target=careful, args=(stay, u), daemon=True) for u in first[:3]] + ([threading.Thread(target=careful, args=(leap, *jump), daemon=True)] if jump else [])
    for x in team:
        x.start()
    for x in team:
        x.join(22)
    known = {i.get("url") for i in issues.items if i["code"] == "full-screen-popup"}
    if late and late[0][0] not in known:
        issues.add("page-experience", "info", "full-screen-popup", f"Some seconds after the page has opened, or once people scroll, something lies over the whole phone screen: '{late[0][1][:80]}'. Google asks for small banners instead, also later in the visit (legal notices are fine)", late[0][0])
    if missed:
        u, name, where = missed[0]
        issues.add("crawlability", "info", "jump-links-broken", f"An address that leads to a heading ({path_of(u)}#{name[:40]}) ends at the top of the page: a script " + ("takes the part after # away" if not where[0] else "scrolls back up") + ". Google links straight to such passages in its results: leave the address and the position alone", u)


def site_checks(root: str, pages: dict, names: set, seconds: float, issues) -> dict:
    """Open the crawled pages in a real browser and report what their scripts change."""
    urls = [u for u, p in pages.items() if p.get("status") == 200 and p.get("_read") and not p.get("redirect_target") and not p.get("refused")]
    urls.sort(key=lambda u: (u.rstrip("/") != root.rstrip("/"), not pages[u].get("_runs_scripts"), len(split_url(u).path)))
    began = time.monotonic()
    try:
        res = visit(urls, seconds - 8)
    except TROUBLE as e:
        return {"opened": 0, "why": f"the browser did not work ({type(e).__name__})"}
    if res is None:
        return {"opened": 0, "why": "no Chrome, Edge or Chromium found on this computer" if not find_browser() else "no time left"}
    got, b = res
    try:
        # a site that shows its bot protection, or one and the same page everywhere, says nothing about its pages
        strange = [u for u, d in got.items() if d["status"] != 200 or len(words(d["text"])) < 5]
        if len(got) >= 3 and len(strange) > 0.5 * len(got):
            return {"opened": 0, "why": "the site did not let the browser in"}
        sizes: dict = {}
        for d in got.values():
            for f, x in d["files"].items():
                sizes[f] = max(sizes.get(f, 0), x["size"])  # a file that was already in the cache counts nothing
        paint = lambda u, d: painted.page_rows(u, pages[u], d, sizes, _ASKS_LEAVE, NOT_FOUND, FAILED) if plain(d["href"]) == plain(u) else []  # noqa: E731
        found = {u: differs(u, pages[u], d, names) + paint(u, d) for u, d in got.items()}
        reported = {(i["code"], i.get("url") or "") for i in issues.items}
        t, kinds = None, {}
        for u, rows in found.items():
            for item, sev, code, msg in rows:
                if (code, u) in reported:
                    continue
                kinds.setdefault(code, []).append((u, item, sev, msg))
        for code, rows in kinds.items():
            if len(rows) > 3 and len({m for *_, m in rows}) < len(rows) and len(rows) > 0.5 * len(got):  # the template does it: say it once
                rows[:] = [(rows[0][0], rows[0][1], rows[0][2], rows[0][3] + f" (the same on {len(rows) - 1} more pages)")]
            if len(rows) > 3 and rows[0][2] == "info":
                rows[:] = painted.gather(rows, len(got))
            for n, (u, item, sev, msg) in enumerate(rows):
                if (sev == "warn" or code in ("long-task", "banner-pushes-text", "script-error", "largest-late", "busy-at-load")) and n < 6:  # is it so every time?
                    if time.monotonic() - began > seconds - 5:
                        if sev == "warn":
                            sev = "info"
                    else:
                        try:
                            t = t or b.tab()
                            second = look(t, u)
                            again = {c: (i, s, m) for i, s, c, m in differs(u, pages[u], second, names) + paint(u, second)}
                        except TROUBLE:
                            t, again = None, {}
                        if code not in again:
                            continue
                        msg = msg if "pages)" in msg else again[code][2]
                        if code == "script-redirect" and time.monotonic() - began < seconds - 5:
                            try:
                                if plain(look(t, u, 1.5, wide=True)["href"]) == plain(u):
                                    msg = msg.replace("sends every visitor on", "sends everyone with a small screen on, and Google's crawler has one,")
                            except TROUBLE:
                                t = None
                issues.add(item, sev, code, msg, u)
        for item, sev, code, msg, u in painted.site_rows(root, got, sizes, set().union(*((pages[u].get("_checks") or {}).get("pictures_named") or () for u in got))):
            if not (code == "image-broken" and any(i["code"] == code and i.get("url") == u for i in issues.items)):
                issues.add(item, sev, code, msg, u)
        if seconds - (time.monotonic() - began) > 24:
            longer(b, root, got, pages, issues)
        for u, d in got.items():
            if d["status"] == 200 and plain(d["href"]) == plain(u):
                pages[u]["_read"]["after_scripts"] = added_lines(pages[u]["_read"], d["text"])
                pages[u]["_rendered_canonical"] = next((normalize_url(x) for x in d["canonical"] if normalize_url(x)), "")
        by_language: dict = {}  # a script that reads the browser's language and moves people: on which versions does it really?
        for i in issues.items:
            if i["code"] == "language-redirect" and i["severity"] == "warn" and i["message"].startswith("A script sends visitors") and i.get("url") in got and not pages[i["url"]].get("_spares_bots"):
                by_language.setdefault((pages[i["url"]]["_read"].get("lang") or "en")[:2].lower(), []).append(i)
        for own, rows in list(by_language.items())[:3]:
            u = rows[0]["url"]
            others = [x for x in dict.fromkeys(v.split(" ")[0][:2].lower() for v in pages[u]["_read"].get("languages") or []) if x not in (own, "x-")]
            others = others[:3] or [x for x in ("en", "de", "fr") if x != own]
            if time.monotonic() - began > seconds - 6:
                break
            try:
                t = t or b.tab()
                stays = plain(look(t, u, 1.5, language=",".join(others))["href"]) == plain(u)
            except TROUBLE:
                t = None
                continue
            if stays:
                for i in rows:
                    i.update(severity="info", message=f"A script on this page reads the browser's language and can send people to another version, but a browser set to '{others[0]}' was not sent on from here. Fine if it only does so after a choice")
        shown = {(normalize_url(x) or x).rstrip("/") for u, d in got.items() for x in (d.get("paint") or {}).get("links", []) if plain(x) != plain(u)}
        lone = [u for u in issues.notes.get("orphans", []) if u.rstrip("/") not in shown]
        for i in [i for i in issues.items if i["code"] == "orphan-page"]:  # a script may write the links, and Google follows those too
            if not lone:
                issues.items.remove(i)
            elif len(lone) < len(issues.notes["orphans"]):
                i["message"] = f"{len(lone)} page{'s have' if len(lone) > 1 else ' has'} no link from any other page, not even after scripts have run: {', '.join(path_of(u) for u in lone[:8])}. Link them from a related page: Google finds and weighs pages through links"
        for i in issues.items:  # what the HTML made likely, and the browser shows otherwise
            d = got.get(i.get("url") or "")
            if not d or i["severity"] == "info" or d["status"] != 200 or plain(d["href"]) != plain(i["url"]):
                continue
            if i["code"] == "images-no-src" and not d["empty"]:
                i.update(severity="info", message=i["message"].rstrip(".") + ". (In a browser a script fills them in, so Google mostly sees them after rendering; with src it needs no luck)")
            elif i["code"] == "client-rendered" and len(words(d["text"])) < len(words(" ".join(pages[i["url"]]["_read"]["lines"]))) + 25:
                i.update(message=f"The page is all but empty, in its HTML and in a browser too: either its script fails or nobody gave it content. Mend it, or take it out of the site until it says something. ({i['message'].split(' — ')[0]})")
            elif i["code"] == "wider-than-phone" and d.get("sideways", 0) <= WIDTH + 20:
                i.update(severity="info", message=i["message"].rstrip(".") + ". (In a browser the page kept its width on a phone when this audit looked, so check it by hand)")
        for i in issues.items:  # a canonical that a script writes is one for Google
            if i["code"] == "no-canonical" and pages.get(i.get("url"), {}).get("_rendered_canonical"):
                i.update(severity="info", message=f"The HTML has no canonical; a script writes one ({path_of(pages[i['url']]['_rendered_canonical'])}). Google reads it after rendering: safer in the HTML")
        return {"opened": len(got), "of": len(urls)}
    finally:
        b.close()
