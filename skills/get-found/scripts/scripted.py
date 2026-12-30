"""What a page's own scripts do once it has loaded, for audit.py: read from their text, nothing is run (standard library only).

Reads the inline scripts and the first eight script files of the site itself. Big bundles hold code for every case, so
most checks read only small files (SMALL), and ask in which place the line stands: after a click, or behind a condition,
it counts for nothing. Sources are listed per code in checks.SOURCES. Read on 2026-12-30.
"""
from __future__ import annotations

import base64
import binascii
import re
import urllib.parse

import basics
from _common import asset, normalize_url, path_of, same_site, words

SMALL = 60_000
CLICK = re.compile(r"""(?:addEventListener|\.on|\.bind|\.one)\(\s*['"](?:click|submit|change|pointer\w+|touch\w+|key\w+|input|mouse\w+|focus)\b|\.on(?:click|submit|change|key\w+|touch\w+|mouse\w+|input)\s*=|\.(?:click|submit|change)\(\s*(?:function|\(|\w+\s*=>)|onClick\b""")
STARTS = re.compile(r"""(?:addEventListener|\.on)\(\s*['"](?:load|DOMContentLoaded|pageshow|readystatechange)\b|\.onload\s*=|\.ready\(|\$\(\s*function|setTimeout\(|requestAnimationFrame\(|\(\s*function\s*\(|\(\s*\(\s*\)\s*=>|\.then\(|onload\s*=\s*function""")
WRITES = re.compile(r"innerHTML|insertAdjacentHTML|appendChild|\.append\(|\.prepend\(|replaceChildren|textContent\s*=|innerText\s*=|\.html\(")
FETCHES = re.compile(r"\bfetch\s*\(|XMLHttpRequest|\baxios\b|\$\.(?:get|post|ajax|getJSON)\b|\.load\(\s*['\"]/")
_LOCATION = r"(?:window\.|document\.|self\.|top\.)?location(?:\.href)?\s*=(?!=)|location\.(?:replace|assign)\s*\("
_NOT_TEXT = re.compile(r"cart|basket|account|wishlist|track|log(?:in|out|s)?\b|csrf|session|analytics|stat|metric|beacon|token|consent|cookie|vote|like|search|suggest", re.I)


# what a script may well keep in the browser's memory without any harm to what Google reads
_OWN_MEMORY = re.compile(r"theme|dark|contrast|cart|basket|recent|viewed|visited|cookie|consent|gdpr|user|account|lang|locale|name|count|token|auth|login|session|mode|seen|shown|dismiss|clos|hid|banner|pop-?up|modal|notice|announce|sort|filter|layout|font|text-?size|zoom|scroll|draft|form|wish|favou?rite|liked?|bookmark|saved|histor|"
                         r"currenc|region|country|\bid\b|variant|experiment|debug|cache|version|volume|player|progress|score|search|query|email|utm|refer|queue|sidebar|menu|nav|collaps|expand|tab\b", re.I)


class Place:
    """Where in a script a line stands: what opens the blocks around it."""

    def __init__(self, js: str, at: int):
        self.heads, depth, i, low = [], 0, at, max(0, at - 6000)
        while i > low:
            i -= 1
            if js[i] == "}":
                depth += 1
            elif js[i] == "{":
                if depth:
                    depth -= 1
                else:
                    self.heads.append(js[max(0, i - 160):i])
        start = max(js.rfind(c, low, at) for c in ";{}\n")
        self.line = js[start + 1:at]
        names = [m.group(1) for h in self.heads if (m := re.search(r"(?:function\s+([\w$]+)\s*\([^()]*\)\s*$)", h))] + [m.group(1) for h in self.heads if (m := re.search(r"([\w$]+)\s*[:=]\s*(?:async\s*)?(?:function\s*\w*\s*\([^()]*\)|\([^()]*\)\s*=>|\w+\s*=>)\s*$", h))]
        tails = [h[max(h.rfind(";"), h.rfind("}")) + 1:] for h in self.heads] + [self.line]
        called = "|".join(re.escape(n) for n in names)
        alone = called and re.search(rf"(?:^|[;}}\n])\s*(?:{called})\(\s*\)\s*(?:;|\n|$)", js)  # also runs by itself
        self.click = any(CLICK.search(t) for t in tails) or bool(called and not alone and re.search(rf"(?:['\"](?:click|submit|change|input|key\w+)['\"]\s*,\s*|\.on(?:click|submit|change)\s*=\s*|onclick=\\?['\"])(?:{called})\b", js))
        self.cond = " ".join(t[m.start():] for t in tails if (m := re.search(r"\bif\s*\(|\belse\b|\bcatch\b|\bcase\b|\?[^:;]*$|&&\s*$", t)))
        self.named = [n for n in names if n]
        self.free = all(STARTS.search(t) or not re.search(r"function|=>", t) for t in tails) or bool(called and re.search(rf"(?:^|[;}}\n]|\bload['\"]\s*,|DOMContentLoaded['\"]\s*,|setTimeout\(|onload\s*=)\s*(?:{called})\b\s*(?:\(\s*\)|[,);\n])", js))


def literals(js: str) -> str:
    """The pieces of text in an expression, put together: "https://" + location.host + "/a" gives https:///a."""
    return "".join(m.group(2) for m in re.finditer(r"(['\"`])((?:(?!\1)[^\\\n]|\\.)*)\1", js))


def decoded(js: str) -> list[str]:
    """Texts that a script keeps in disguise: \\x68\\x74…, character codes, base64, %-codes."""
    out = [re.sub(r"\\x([0-9a-f]{2})", lambda m: chr(int(m.group(1), 16)), m.group(0), flags=re.I) for m in re.finditer(r"(?:\\x[0-9a-f]{2}){8,}[^'\"]*", js, re.I)]
    out += ["".join(chr(int(n)) for n in re.findall(r"\d+", m.group(1)) if int(n) < 0x110000) for m in re.finditer(r"fromCharCode\(([\d\s,]{20,})\)", js)]
    for m in re.finditer(r"atob\(\s*['\"]([\w+/=]{16,})['\"]", js):
        try:
            out.append(base64.b64decode(m.group(1) + "=" * (-len(m.group(1)) % 4)).decode("utf-8", "replace"))
        except (ValueError, binascii.Error):
            pass
    out += [urllib.parse.unquote(m.group(1)) for m in re.finditer(r"unescape\(\s*['\"]((?:%[0-9a-f]{2}|[^'\"%]){10,})['\"]", js, re.I) if m.group(1).count("%") >= 3]
    return out


def disguised(js: str, root: str) -> tuple[str, str] | None:
    """(severity, what) for a script whose text is hidden from whoever reads it."""
    if len(js) > 300_000:
        return None
    for text in decoded(js):
        m = re.search(r"(?:https?:)?//([\w.-]+\.\w{2,})", text)
        if m and not same_site("https://" + m.group(1), root) and not re.search(r"google|gstatic|facebook|cloudflare|jquery|bootstrap|w3\.org|adobe|microsoft|apple", m.group(1)):
            return "warn", f"holds the hidden address {m.group(1)}"
    if re.search(r"eval\(\s*function\(p,a,c,k,e,", js):
        return ("warn" if len(js) < 20_000 else "info"), "is packed with eval(function(p,a,c,k,e,d)…), so nobody can read what it does"
    if re.search(r"(?:eval|new Function)\s*\(\s*(?:window\.)?(?:atob|unescape|String\.fromCharCode)\s*\(", js):
        return "warn", "decodes its real code and runs it with eval"
    return None


def one_script(js: str, u: str, page: dict, root: str, robots, small: bool) -> list[tuple[str, str, str, str]]:
    """(checklist item, severity, code, message) for one script of page u."""
    out, seen = [], page.get("_seen") or {}
    canon = page.get("canonical") or ""

    def say(item, severity, code, message):
        out.append((item, severity, code, message))

    def places(pattern, flags=0):
        for m in list(re.finditer(pattern, js, flags))[:6]:
            yield m, Place(js, m.start())

    odd = disguised(js, root)
    if odd:
        say("crawlability", odd[0], "script-obfuscated", f"A script {odd[1]}. Hacked sites often carry such code: find out who added it, and remove it if nobody did")
    if not small:
        return out
    from checks import takes_over_back
    if takes_over_back([js]) and not re.search(r"Object\.defineProperty\(exports|__webpack|createBrowserHistory|VueRouter", js):
        say("crawlability", "warn", "back-button-hijack", "A script changes what the Back button does (pushState with a popstate handler that sends people elsewhere). Google's spam policies name this: remove the script, also when an ad or marketing tool added it")
    # ---------- what search engines are told
    if canon:
        for m, at in places(r"rel\s*=\s*\\?['\"]?canonical|\.rel\s*=\s*['\"]canonical|['\"]rel['\"]\s*,\s*['\"]canonical"):
            # querySelector("link[rel=canonical]").href = …, or a name given to that element: el.href = …
            direct = re.match(r"[^)]{0,20}\)\s*\.(?:href\s*=(?!=)|setAttribute\(\s*['\"]href['\"]\s*,)\s*([^;]{1,200})", js[m.end():m.end() + 260])
            name = re.search(r"([\w$]+)\s*=\s*(?:document\.)?(?:querySelector|\$)\([^)]*$", js[max(0, m.start() - 80):m.start()]) or re.search(r"([\w$]+)\.?(?:setAttribute\(\s*)?$", js[max(0, m.start() - 60):m.start()])
            sets = direct or name and re.search(rf"\b{re.escape(name.group(1))}\.(?:href\s*=(?!=)|setAttribute\(\s*['\"]href['\"]\s*,)\s*([^;]{{1,200}})", js[max(0, m.start() - 300):m.end() + 500])
            built = sets and re.search(r"[A-Za-z_$]", re.sub(r"(['\"`])(?:(?!\1)[^\\\n]|\\.)*\1|\b(?:window|document|self)\.|\blocation\.(?:origin|host|hostname|protocol)\b", "", sets.group(1).split(")")[0]))
            if built and not at.click and not re.search(r"location\.(?:href|pathname)|baseURI|canonical|\.href\b|\burl\b", sets.group(1), re.I):
                say("crawlability", "info", "canonical-by-script", f"The HTML names {path_of(canon)} as canonical, and a script writes an address of its own making there once the page has loaded. Google asks for one and the same address in both: look at what it writes on this page, or leave the canonical alone in scripts")
                break
            to = literals(sets.group(1)) if sets else ""
            to = re.sub(r"^https?:///", "/", to)
            target = normalize_url(to, u) if re.match(r"https?://[^/]|/", to) else None
            if target and path_of(target).rstrip("/") != path_of(canon).rstrip("/") and not at.click:
                say("crawlability", "warn", "canonical-by-script", f"The HTML names {path_of(canon)} as canonical, and a script names {path_of(target)}: Google asks for one and the same address in both. Set it on the server, and leave it alone in scripts")
                break
    if not page.get("noindex"):
        for m, at in places(r"createElement\(\s*['\"]meta['\"]\s*\)|meta\[name=\\?['\"]?(?:robots|googlebot)|<meta[^>]{0,40}robots"):
            near = js[m.start():m.end() + 300]
            if re.search(r"robots|googlebot", near) and re.search(r"content[^;]{0,20}['\"= ][^;]{0,20}noindex", near) and not at.click and not at.cond and not re.search(r"\bif\s*\(|404|\.catch\(|not.?found", js[max(0, m.start() - 200):m.start()], re.I):
                say("crawlability", "warn", "noindex-by-script", "A script adds a noindex to the page after it has loaded. Google obeys it when it runs the script, and the page drops out of the results. Remove it if the page should be found")
                break
    # ---------- sending people away
    sent = basics.client_redirect([js], u)
    if sent and sent[1]:
        say("crawlability", "error", "sneaky-redirect", f"A script sends some visitors (chosen by where they come from or what device they use) to {sent[0][:80]}. Google's spam policies call this a sneaky redirect, and it is a typical sign of a hacked site. Find out who added it")
    elif sent:
        say("crawlability", "warn", "script-redirect", f"A script sends every visitor to {sent[0][:80]}. Use a 301 on the server: Google reads script redirects late or not at all")
    else:
        for m, at in places(rf"(?:{_LOCATION})\s*['\"`]([^'\"`#$]+)['\"`]"):
            to = normalize_url(m.group(1), u)
            if to and same_site(to, root) and to.rstrip("/") != u.split("#")[0].rstrip("/") and not at.click and not at.cond and at.free and not re.match(r"\s*\+", js[m.end():m.end() + 4]) and not re.search(r"\bif\s*\(|\?\s*$|&&", at.line):
                say("crawlability", "warn", "script-redirect", f"A script sends every visitor on to {path_of(to)[:80]} as soon as the page has loaded. Use a 301 on the server: Google reads script redirects late or not at all")
                break
    # ---------- content that waits for something Google doesn't do
    if any(WRITES.search(js[m.end():m.end() + 900]) or re.search(r"\.hidden\s*=\s*(?:false|!1)|display\s*=", js[m.end():m.end() + 900]) for m, at in places(r"getUserMedia\s*\(") if not at.click):
        say("crawlability", "info", "content-needs-camera", "The page asks for the camera or microphone as soon as it loads, and shows more only then. Googlebot always refuses: put what should be found in the HTML, and ask after a click")
    for m, at in places(r"(?:addEventListener|\.on)\(\s*['\"]scroll['\"]|\.onscroll\s*=|\.scroll\(\s*function|new\s+IntersectionObserver\s*\("):
        got = FETCHES.search(js[m.end():m.end() + 700])
        if got and re.search(r"append|insertAdjacent|innerHTML\s*\+=", js[m.end() + got.end():m.end() + got.end() + 600]) and not any(re.search(r"[?&](?:page|paged|pg|p)=\d+|/page/\d+", l) for l in page.get("links", [])):
            say("crawlability", "info", "list-scroll-only", "More entries load only when the visitor scrolls, and the page has no links to page 2, 3 …: Google doesn't scroll. Give each part an address of its own (?page=2) and link it")
            break
    if any(re.search(r"location\.(?:pathname|search|href)", js[max(0, m.start() - 900):m.end() + 200]) and FETCHES.search(js[max(0, m.start() - 900):m.start()]) for m in re.finditer(r"(?:innerHTML|textContent|innerText|insertAdjacentHTML)[^;]{0,60}['\"`][^'\"`]{0,60}(?:not found|no longer (?:exists?|available)|doesn['’]t exist|does not exist|nicht gefunden|introuvable|no encontrad)", js, re.I)) and not re.search(r"noindex|location\.(?:replace|assign|href\s*=)", js):
        say("crawlability", "info", "soft-404-by-script", "When something is missing, a script writes 'not found' into a page that still answers 200: Google may keep such addresses. Let the script add a noindex, or send people to an address that answers 404")
    for m, at in places(r"\b(?:local|session)Storage\s*(?:\.getItem\(\s*['\"`]([^'\"`]+)|\[\s*['\"`]([^'\"`]+)['\"`]\s*\](?!\s*=(?!=))|\.(?!getItem|setItem|removeItem|clear|length|key\b)([A-Za-z_$][\w$]*)(?!\s*(?:=(?!=)|\())(?![\w$]))"):
        key, near = next(g for g in m.groups() if g), js[max(0, m.start() - 200):m.end() + 900]
        if not at.click and not _OWN_MEMORY.search(key) and WRITES.search(js[m.start() - 80 if m.start() > 80 else 0:m.end() + 900]) and not FETCHES.search(near) and not re.search(r"\.value\s*=\s*(?:\w+\s*;|(?:local|session))|confirm\(|\bconsent\b|\btoast\b|createElement\(\s*['\"](?:script|style|link|iframe)|\.async\b", near):
            say("crawlability", "info", "content-from-storage", f"The page writes in something that depends on the browser's memory ('{key[:30]}'), where only an earlier page has put it. Google starts every page with an empty memory, so it sees what a first visitor sees: put the text in the HTML")
            break
    for m, at in places(r"\b(?:document|d)\.cookie\b(?!\s*=(?!=))"):
        near, after = js[max(0, m.start() - 160):m.end() + 120], js[m.end():m.end() + 1200]
        key = next((k for k in re.findall(r"[\s;^)'\"/(]([A-Za-z][\w-]{1,30})=", near) if not re.search(r"path|expires|max-age|domain|samesite|secure", k, re.I)), "")
        said = [t for _, t in re.findall(r"(['\"`])((?:(?!\1)[^\\\n]|\\.){25,})\1", after) if len(re.findall(r"[^\W\d_]{2,}", re.sub(r"<[^>]*>", " ", t))) >= 5]
        if key and said and not at.click and not _OWN_MEMORY.search(key) and WRITES.search(after) and not FETCHES.search(near + after) and not re.search(r"cookies|consent|gdpr|privacy", after, re.I):
            say("crawlability", "info", "content-from-storage", f"The page writes in a text that depends on the cookie '{key}', which only an earlier page has set. Google keeps no cookies between two pages, so it sees what a first visitor sees: put the text in the HTML")
            break
    for m, at in places(r"\.open\(\s*['\"](?:GET|POST|HEAD)['\"]\s*,\s*([^;]{1,160}?),\s*(?:false|!1)\s*[,)]|\basync\s*:\s*(?:false|!1)\b", re.I):
        if not at.click and at.free and not re.search(r"beforeunload|pagehide|unload", " ".join(at.heads)) and (m.group(1) or FETCHES.search(js[max(0, m.start() - 300):m.start()])):
            say("page-experience", "info", "script-holds-up-page", f"A script asks the server for something and makes the whole browser wait for the answer (a synchronous request{' to ' + literals(m.group(1))[:60] if m.group(1) and literals(m.group(1)) else ''}): until it comes, visitors see and can do nothing. Use fetch(), which waits in the background")
            break
    # ---------- other things for other visitors
    for m, at in places(rf"navigator\.(?:languages?|userLanguage|browserLanguage)\b"):
        near = js[m.end():m.end() + 1000]
        sent = re.search(_LOCATION, near)
        if sent and not at.click and at.free and not re.search(r"\bconfirm\(|\.hidden\s*=|showModal|" + CLICK.pattern, near[:sent.start()]):
            before = js[max(0, m.start() - 900):m.start()]
            page["_spares_bots"] = bool(re.search(r"userAgent", before) and re.search(r"bot|crawl|headless", before, re.I))
            spares = page["_spares_bots"]
            say("crawlability", "info" if spares else "warn", "language-redirect", "A script sends visitors to another language version because of their browser's language, without asking. Google advises against it, because people then don't get the version they came for" + (" (the script leaves crawlers alone, so search engines do see it)" if spares else ", and a crawler may never see it") + ". Leave people where they are and show a link to the other language")
            break
    for m, at in places(r"(?:googlebot|bingbot|['\"]bot['\"]|google['\"]\s*,\s*['\"]bing|baiduspider|yandexbot|duckduckbot)", re.I):
        near = js[max(0, m.start() - 200):m.end() + 1200]
        put = WRITES.search(js[m.end():m.end() + 1200])
        if put and re.search(r"userAgent", near) and not at.click and re.search(r"['\"`][^'\"`]*<(?:p|div|ul|a|h[1-6]|span)\b", js[m.end() + put.start():m.end() + put.start() + 300]) and not re.search(r"createElement\(\s*['\"](?:script|iframe)", near):
            say("crawlability", "warn", "bot-sees-different", "A script looks for the names of search engines' crawlers and writes something into the page only for them. Showing search engines what visitors don't get is cloaking, which Google's spam policies forbid. Take it out; if you didn't put it there, look for a break-in")
            break
    # ---------- loops that wait for the clock, or count to a hundred million
    for m, at in places(r"\bwhile\s*\(([^;{]{0,80}(?:performance\.now\(\)|Date\.now\(\)|new Date\b)[^;{]{0,80}|[^;{]{0,40}[<>]=?[^;{]{0,20})\)|\bfor\s*\([^;]{0,60};\s*\w+\s*<=?\s*(\d{8,}|\d+e(?:[89]|1\d)|[\w$.]{2,30})\s*;"):
        cond = m.group(1) or m.group(2)
        named = "".join(f" {x.group(1)}" for n in re.findall(r"[A-Za-z_$][\w$]*", cond) if len(n) > 1 and n not in ("performance", "now", "Date", "new", "length", "getTime") for x in re.finditer(rf"\b{re.escape(n)}\s*=\s*([^;,\n]{{1,60}})", js))
        clock = re.search(r"performance\.now|Date\.now|new Date", cond + (named if m.group(1) else ""))
        nums = [float(x) for x in re.findall(r"(?<![\w.])\d+(?:e\d+)?(?![\w.])", (cond + named).replace("_", ""))]
        wait = max([x for x in nums if 200 <= x <= 60_000], default=0) if clock and m.group(1) else 0
        if clock and m.group(1) and not re.search(r"performance\.now|Date\.now|new Date", cond) or not wait and (m.group(1) or not any(x >= 3e7 for x in nums)) or re.search(r"\bawait\b|\byield\b", js[m.end():m.end() + 300]):
            continue
        how = f"for {wait / 1000:g} seconds" if wait else f"by counting to {max(nums):,.0f}"
        say("page-experience", "info" if at.click or at.cond else "warn", "long-task", f"A script keeps the browser busy {how} in one go" + (" after a click" if at.click else "") + ": until it is done, no tap and no scroll gets an answer. Google measures that as INP, and wants under 200 ms. Take the loop out, cut the work into pieces with setTimeout, or move it to a worker")
        break
    if re.search(r"new\s+WebSocket\s*\(", js) and (m := re.search(r"onmessage\s*=|['\"]message['\"]\s*,", js)) and WRITES.search(js[m.end():m.end() + 500]) and not FETCHES.search(js) and not re.search(r"chat|support|notif|presence|typing", js, re.I):
        say("crawlability", "info", "content-by-websocket", "The page writes in what arrives over a WebSocket. Google doesn't open such connections: send the text by plain HTTP or in the HTML as well")
    if not seen.get("player") and not (page.get("_checks") or {}).get("use", {}).get("videos"):
        for m, at in places(r"<iframe|<video|createElement\(\s*['\"](?:iframe|video)['\"]"):
            if at.click and re.search(r"youtu|vimeo|wistia|player|\.mp4|\.webm|<video|['\"]video['\"]", js[m.start():m.end() + 200]):
                say("structured-data", "info", "video-after-click", "The video is put into the page only after a click on a picture, and nothing else names it: Google can't find it. Add VideoObject markup, or place the <video> or <iframe> in the HTML")
                break
    custom = seen.get("custom") or {}
    for m in re.finditer(r"customElements\.define\(\s*['\"]([\w-]+)['\"]", js):
        if custom.get(m.group(1), 0) >= 8 and "attachShadow" in js[m.end():m.end() + 1500] and not re.search(r"<slot|createElement\(\s*['\"]slot", js[m.end():m.end() + 3000]):
            say("ai-readable", "warn", "component-hides-text", f"The component <{m.group(1)}> shows only what its script writes: the {custom[m.group(1)]} words inside it in the HTML never appear, because its template has no <slot>. Add one")
    # ---------- boxes and banners
    pop = r"newsletter|subscribe|sign up|join (?:our|us)|mailing list|\d+\s?% off|discount|offer|voucher|coupon|\bapp\b|<input"
    for m, at in places(r"position\s*[:=]\s*['\"]?fixed"):
        near = js[max(0, m.start() - 300):m.end() + 600]
        whole = re.search(r"inset\s*[:=]\s*['\"]?0|100v[wh].{0,120}100v[wh]|width\s*[:=]\s*['\"]?100%.{0,160}height\s*[:=]\s*['\"]?100%|(?=.{0,200}top\s*:\s*0)(?=.{0,200}left\s*:\s*0)(?=.{0,200}right\s*:\s*0)(?=.{0,200}bottom\s*:\s*0)", near, re.S)
        if whole and re.search(r"appendChild|insertAdjacent|innerHTML|\.append\(|\.prepend\(", near) and re.search(pop, near, re.I) and not re.search(r"cookie|consent|gdpr|age", near, re.I) and not at.click:
            say("page-experience", "warn", "full-screen-popup", "A script lays a box over the whole screen soon after the page has loaded, without a click. Google asks for small banners instead (legal notices such as cookies and age checks are fine)")
            break
    for m, at in places(r"\.showModal\s*\(\s*\)"):
        boxes = seen.get("dialogs") or {}
        what = next((t for i, t in boxes.items() if i and i in js[max(0, m.start() - 300):m.end()]), next(iter(boxes.values()), "") if len(boxes) == 1 else "")
        if not at.click and at.free and re.search(pop + r"|\bemail\b", what, re.I) and not re.search(r"cookie|consent|gdpr|\bage\b", what, re.I):
            say("page-experience", "warn", "full-screen-popup", f"A <dialog> opens by itself when the page has loaded and blocks everything behind it: '{what[:60]}'. Google asks for small banners instead (legal notices such as cookies and age checks are fine)")
            break
    for m, at in places(r"insertAdjacentHTML\(\s*['\"]afterbegin['\"]\s*,([^;]{5,300})|(?:document\.body|\bbody|\bmain|header)\.prepend\(([^;]{1,300})|document\.body\.insertBefore\(([^;]{1,200}?)firstChild"):
        put = js[max(0, m.start() - 500):m.end() + 200]
        if at.free and not at.click and STARTS.search(" ".join(at.heads)) and re.search(r"(?:body|main|header)['\")\]]*\.(?:insertAdjacentHTML|prepend|insertBefore)", js[max(0, m.start() - 60):m.end()]) and not re.search(r"position\s*[:=]\s*['\"]?(?:fixed|absolute|sticky)|display\s*[:=]\s*['\"]?none|<svg|<style|<script|noscript|iframe|sr-only|aria-live|hidden", put):
            say("page-experience", "info", "banner-pushes-text", "A script puts something above the text after the page has loaded, so everything jumps down while people start reading. Place it in the HTML, or keep room for it with min-height")
            break
    for m, at in places(r"Notification\.requestPermission\s*\(|pushManager\.subscribe\s*\("):
        if at.free and not at.click and not re.search(r"permission\s*={2,3}\s*['\"]granted", at.cond):
            say("page-experience", "info", "permission-at-load", "The page asks for permission to send notifications as soon as it has loaded, before the visitor has done anything. Most people refuse, and browsers then block the question for good. Ask after a tap on a button that says what they will get")
            break
    if re.search(r"addEventListener\(\s*['\"]unload['\"]|\bonunload\s*=", js) and "Sizzle" not in js and "jQuery" not in js[:400]:
        say("page-experience", "info", "unload-handler", "A script waits for the unload event: browsers then can't keep the page ready for the Back button, and Chrome is switching the event off. Use pagehide instead")
    # ---------- the title
    for m, at in places(r"document\.title\s*=\s*(['\"`])((?:(?!\1)[^\\]){8,120})\1"):
        have = page.get("title") or ""
        if not at.click and not at.cond and at.free and m.group(2).strip() != have.strip():
            poor = len(have) < 15 or re.match(r"(?:loading|untitled|home|app|react app|vite)", have, re.I)
            say("titles", "warn" if poor else "info", "title-by-script", f"The HTML says '{have[:50]}', and a script changes the title to '{m.group(2)[:60]}': other search engines, AI crawlers and link previews see only the first. Put the real title in the HTML")
            break
    # ---------- boxes that act as links
    boxes = seen.get("cards") or []
    if boxes and any(re.search(rf"{_LOCATION}|window\.open\(|navigate\(|router\.push\(", js[m.end():m.end() + 400]) and re.search(r"dataset|getAttribute\(\s*['\"]data-|\.data\(", js[m.end():m.end() + 400]) for m in CLICK.finditer(js)):
        say("crawlability", "warn", "links-not-crawlable", f"{len(boxes)} boxes open a page only by a script that waits for a click (e.g. '{boxes[0][1][:40]}'): Google follows <a href=\"…\"> only. Put a real link into each")
    # ---------- data that robots.txt keeps from Google
    if robots is not None:
        for m in re.finditer(r"(?:\bfetch|axios\.get|axios|\$\.(?:get|getJSON|ajax))\s*\(\s*(?:\{\s*url\s*:\s*)?['\"`]([^'\"`$]+)|\.open\(\s*['\"]GET['\"]\s*,\s*['\"`]([^'\"`$]+)", js):
            src = normalize_url(m.group(1) or m.group(2), u)
            if src and same_site(src, root) and not robots.allowed("Googlebot", src)[0] and not _NOT_TEXT.search(path_of(src)) and WRITES.search(js[m.end():m.end() + 700]) and not Place(js, m.start()).click:
                say("crawlability", "warn", "content-blocked", f"A script fills the page from {path_of(src)[:80]}, and robots.txt keeps Google out of it: Google sees the page without that part. Allow the address, or put the content in the HTML")
                break
    return out


def asks_for_place(js: str) -> str:
    """'' or what waits in this script until the visitor has given a location, without a click first: 'fetch' or 'text'."""
    for m in re.finditer(r"geolocation\s*\.\s*(?:getCurrentPosition|watchPosition)\s*\(", js):
        if Place(js, m.start()).click:
            continue
        body = js[m.end():m.end() + 1500]
        for _ in range(3):  # a handler with a name, and the function that it calls
            got = FETCHES.search(body)
            if got and WRITES.search(body[got.end():got.end() + 1500]):
                return "fetch"
            said = re.search(r"(?:innerHTML|textContent|innerText|insertAdjacentHTML)[^;]{0,40}?(['\"`])((?:(?!\1)[^\\]){30,})\1", body)
            if said and len(words(re.sub(r"<[^>]+>", " ", said.group(2)))) >= 8 and not re.search(r"allow|permission|denied|please share", said.group(2), re.I):
                return "text"
            name = next((n for n in re.findall(r"(?:^\s*|[\s;{(,>])([A-Za-z_$][\w$]*)\s*(?=[,)(])", body[:400]) if n not in ("function", "if", "return", "catch", "console", "fetch", "then", "for", "while", "p", "pos", "position", "e", "err") and re.search(rf"function\s+{re.escape(n)}\s*\(|\b{re.escape(n)}\s*=\s*(?:async\s*)?(?:function|\(|\w+\s*=>)", js)), None)
            at = re.search(rf"function\s+{re.escape(name)}\s*\(|\b{re.escape(name)}\s*=\s*(?:async\s*)?(?:function|\(|\w+\s*=>)", js) if name else None
            if not at:
                break
            body = js[at.end():at.end() + 1500]
    return ""


def site_checks(root: str, html_pages: dict, robots, issues) -> None:
    told: dict = {}
    for u, p in html_pages.items():
        if p.get("forwards_to"):
            continue
        files = [s for s in ((p.get("_checks") or {}).get("scripts") or [])[:8] if same_site(s, root) and (robots is None or robots.allowed("Googlebot", s)[0])]
        for src, js in [("", x) for x in (p.get("_behind") or {}).get("js", [])] + [(s, asset(s)) for s in files]:
            if not js or src and ("sneaky" in told.get(src, ())):
                continue
            for item, severity, code, message in one_script(js, u, p, root, robots, len(js) < SMALL):
                if src and code in told.setdefault(src, set()):
                    continue
                told.setdefault(src, set()).add(code) if src else None
                shared = sum(src in ((q.get("_checks") or {}).get("scripts") or []) for q in html_pages.values()) if src else 1
                issues.add(item, severity, code, message + (f" (in {path_of(src)}" + (f", loaded on {shared} pages)" if shared > 1 else ")") if src else ""), u)
    linked = {l.rstrip("/") for p in html_pages.values() for l in p.get("links", [])}
    only: dict = {}
    for u, p in html_pages.items():
        for t in (p.get("_seen") or {}).get("choices", []):
            if t.rstrip("/") not in linked:
                only.setdefault(t, u)
    if len(only) >= 2:
        t, u = next(iter(only.items()))
        issues.add("crawlability", "warn", "links-only-in-select", f"{len(only)} pages can be reached only through a select box, e.g. {path_of(t)}: Google doesn't choose from lists. Add plain links to them", u)

