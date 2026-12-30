"""What people see of a page: its elements with the rules of its own stylesheets applied, for audit.py (standard library only).

A small reader of CSS, not a browser: it knows tag, class, id, attribute and :not() selectors, nesting, the cascade and
screen widths. A rule it can't read is left out, so every check here asks for more than one sign before it says "warn".
Sources are listed per code in checks.SOURCES. Read on 2026-12-30.
"""
from __future__ import annotations

import functools
import re
from collections import Counter
from html.parser import HTMLParser

from _common import normalize_url, path_of, same_site, split_url, words

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
NO_TEXT = {"script", "style", "noscript", "template", "svg", "math", "head", "title"}
PHONE, DESK = 390, 1280  # the two screens every rule is tried on
_WANTED = re.compile(r"(?:^|[;{\s])(?:position|left|right|top|bottom|inset|text-indent|margin(?:-left|-top)?|font(?:-size)?|color|background(?:-color|-image)?|(?:max-|min-)?(?:height|width)|aspect-ratio|display|visibility|opacity|overflow(?:-[xy])?|"
                     r"z-index|clip(?:-path)?|transform|padding(?:-top|-bottom)?|gap|grid-template-columns|pointer-events|--[\w-]+)\s*:", re.I)
_NAMED = {"white": (255, 255, 255), "black": (0, 0, 0), "red": (255, 0, 0), "snow": (255, 250, 250), "ivory": (255, 255, 240), "ghostwhite": (248, 248, 255), "whitesmoke": (245, 245, 245), "floralwhite": (255, 250, 240)}


class El:
    """One element: tag, attributes, parent and children (elements and pieces of text in order)."""
    __slots__ = ("tag", "a", "up", "kids", "names", "style", "_css", "_all")

    def __init__(self, tag, a, up):
        self.tag, self.a, self.up, self.kids = tag, a, up, []
        self.names = set(a.get("class", "").split())
        self.style, self._css, self._all = a.get("style", ""), {}, None

    def text(self) -> str:
        if self._all is None:
            for e in reversed([x for x in self.all() if x._all is None]):  # the innermost first, without calling itself: some pages nest very deep
                e._all = "" if e.tag in NO_TEXT else " ".join(" ".join(k if isinstance(k, str) else k._all for k in e.kids).split())
        return self._all

    def own_text(self) -> str:
        return " ".join(" ".join(k for k in self.kids if isinstance(k, str)).split())

    def ups(self):
        e = self
        while e is not None:
            yield e
            e = e.up

    def all(self):
        stack = [self]
        while stack:
            e = stack.pop()
            yield e
            stack.extend(k for k in reversed(e.kids) if not isinstance(k, str))


class _Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.top = self.at = El("#top", {}, None)
        self.count = self.over = 0
        self.depth = {id(self.top): 0}

    def handle_starttag(self, tag, attrs):
        if tag in ("p", "div", "ul", "ol", "h1", "h2", "h3", "section", "table") and self.at.tag == "p":
            self.at = self.at.up  # a <p> ends where the next block starts
        elif tag in ("li", "option", "tr", "td", "dt", "dd") and self.at.tag == tag:
            self.at = self.at.up
        e = El(tag, {k.lower(): (v or "") for k, v in attrs}, self.at)
        self.at.kids.append(e)
        self.count += 1
        if tag not in VOID:
            if self.depth[id(self.at)] >= 500:  # browsers stop nesting here too
                self.over += 1
                return
            self.depth[id(e)] = self.depth[id(self.at)] + 1
            self.at = e

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if self.over:
            self.over -= tag not in VOID and any(u.tag == "svg" for u in self.at.ups())
        elif tag not in VOID and self.at.tag == tag and any(u.tag == "svg" for u in self.at.ups()):  # <path/>; in HTML the slash of <div/> means nothing
            self.at = self.at.up

    def handle_endtag(self, tag):
        if self.over:
            self.over -= tag not in VOID
            return
        for e in self.at.ups():
            if e.tag == tag and e.up is not None:
                self.at = e.up
                return

    def handle_data(self, data):
        if self.at.tag != "script" and data.strip():
            self.at.kids.append(data)
        elif self.at.tag == "script":
            self.at.kids.append(data)


def declarations(body: str) -> dict:
    out = {}
    for x in re.split(r";(?![^(]*\))", body):
        k, _, v = x.partition(":")
        if v:
            k, v = k.strip().lower(), v.strip().lower()
            strong = "!important" in v
            v = v.replace("!important", "").strip()
            if k in out and out[k][1] and not strong:
                continue
            out[k] = (v, strong)
    return out


def _simple(s: str):
    """One compound selector as (tag, ids, classes, attributes, [what it must not be]), or None when it can't be read."""
    nots = []
    while m := re.search(r":not\(([^()]*)\)", s):
        inner = [_simple(x.strip()) for x in m.group(1).split(",")]
        if None in inner:
            return None
        nots += inner
        s = s[:m.start()] + s[m.end():]
    s = re.sub(r":(?:root|link|any-link)\b", lambda m: "html" if m.group(0) == ":root" else "", s)
    attrs = re.findall(r"\[\s*([\w-]+)\s*(?:([~|^$*]?=)\s*[\"']?([^\"'\]]*)[\"']?\s*(?:[is]\s*)?)?\]", s)
    s = re.sub(r"\[[^\]]*\]", "", s)
    m = re.fullmatch(r"(\*|[a-zA-Z][\w-]*)?((?:[.#](?:[\w-]|[^\x00-\x7f]|\\.)+)*)", s)
    if not m:
        return None
    parts = re.findall(r"([.#])((?:[\w-]|[^\x00-\x7f]|\\.)+)", m.group(2))
    clean = lambda x: re.sub(r"\\(.)", r"\1", x)  # noqa: E731
    return (m.group(1) or "*").lower(), frozenset(clean(n) for k, n in parts if k == "#"), frozenset(clean(n) for k, n in parts if k == "."), tuple(attrs), tuple(nots)


def _fits(c, e: El) -> bool:
    tag, ids, classes, attrs, nots = c
    if tag != "*" and tag != e.tag or ids and (len(ids) > 1 or e.a.get("id") not in ids) or not classes <= e.names:
        return False
    for name, how, want in attrs:
        have = e.a.get(name.lower())
        if have is None or how and not {"=": have == want, "~=": want in have.split(), "^=": bool(want) and have.startswith(want), "$=": bool(want) and have.endswith(want),
                                        "*=": bool(want) and want in have, "|=": have == want or have.startswith(want + "-")}[how]:
            return False
    return not any(_fits(n, e) for n in nots)


def _screens(query: str, px: int) -> bool | None:
    """Does an @media rule hold on a screen this wide? None when it can't be told."""
    fits = []
    for q in query.lower().split(","):
        if re.search(r"\bprint\b|\bspeech\b", q) and "not" not in q:
            fits.append(False)
            continue
        ok = True
        for side, n, unit in re.findall(r"\(\s*(min|max)-(?:device-)?width\s*:\s*([\d.]+)(px|r?em)\s*\)", q):
            n = float(n) * (1 if unit == "px" else 16)
            ok = ok and (px >= n if side == "min" else px <= n)
        for sign, n, unit in re.findall(r"\(\s*width\s*([<>]=?)\s*([\d.]+)(px|r?em)\s*\)", q):
            n = float(n) * (1 if unit == "px" else 16)
            ok = ok and {"<": px < n, "<=": px <= n, ">": px > n, ">=": px >= n}[sign]
        if ok and re.search(r"prefers-|hover|pointer|orientation|resolution|height|aspect|forced|scripting|display-mode", q):
            return None
        fits.append(ok)
    return any(fits)


@functools.lru_cache(maxsize=64)
def rules_of(css: str, px: int) -> tuple:
    """The rules of a stylesheet that hold on a screen of this width: (selector parts, weight, declarations), in order."""
    out: list = []
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)

    def read(text: str, depth: int = 0) -> None:
        at = 0
        while (brace := text.find("{", at)) >= 0:
            head = text[at:brace].rpartition(";")[2].strip()
            level, end = 1, brace + 1
            while level and (m := _BRACE.search(text, end)):
                level += 1 if m.group(0) == "{" else -1
                end = m.end()
            if level:
                return
            body, at = text[brace + 1:end - 1], end
            if head.startswith("@"):
                kind = head[1:].split("(")[0].split()[0].lower() if head[1:].split() else ""
                if depth < 5 and (kind == "media" and _screens(head[6:], px) or kind == "layer" or kind == "supports" and "not" not in head[:14]):
                    read(body, depth + 1)
                continue
            if "{" in body:  # nested rules: read only what stands outside them
                body = re.sub(r"[^;{}]*\{(?:[^{}]|\{[^{}]*\})*\}", "", body)
            if not _WANTED.search("{" + body):
                continue
            said = declarations(body)
            for s in re.split(r",(?![^(\[]*[)\]])", head):
                s = re.sub(r"\s*([>+~])\s*", r" \1", s.strip())
                parts = s.split()
                if not parts or any(x[0] in "+~" for x in parts):
                    continue
                read_parts = [(x[0] == ">", _simple(x.lstrip(">"))) for x in parts]
                if any(c is None for _, c in read_parts):
                    continue
                weight = (sum(len(c[1]) + sum(len(n[1]) for n in c[4]) for _, c in read_parts), sum(len(c[2]) + len(c[3]) + sum(len(n[2]) + len(n[3]) for n in c[4]) for _, c in read_parts), sum(c[0] != "*" for _, c in read_parts))
                out.append((read_parts, weight, said))

    read(css[:1_500_000])
    return tuple(out)


_BRACE = re.compile(r"[{}]")


def _chain(parts: list, e: El) -> bool:
    """Do the elements around e fit the rest of the selector? parts: [(direct child of the one before, compound)], the last one fits e already."""
    if len(parts) == 1:
        return True
    direct, up = parts[-1][0], e.up
    while up is not None and up.tag != "#top":
        if _fits(parts[-2][1], up) and _chain(parts[:-1], up):
            return True
        if direct:
            return False
        up = up.up
    return False


def color_of(value: str) -> tuple | None:
    """(red, green, blue) of a solid colour, None for anything else."""
    v = value.strip().lower().split()[0] if value.strip() else ""
    v = value.strip().lower() if value.strip().lower().startswith("rgb") else v
    if v in _NAMED:
        return _NAMED[v]
    if m := re.fullmatch(r"#([0-9a-f]{3})(?:f)?", v):
        return tuple(int(c * 2, 16) for c in m.group(1))
    if m := re.fullmatch(r"#([0-9a-f]{6})(?:ff)?", v):
        return tuple(int(m.group(1)[i:i + 2], 16) for i in (0, 2, 4))
    if m := re.fullmatch(r"rgba?\(\s*(\d+)[\s,]+(\d+)[\s,]+(\d+)(?:[\s,/]+(1|1?\.0+|100%))?\s*\)", v):
        return tuple(min(255, int(x)) for x in m.groups()[:3])
    return None


def contrast(a: tuple, b: tuple) -> float:
    """The contrast ratio of two colours as WCAG counts it: 1 (the same) to 21."""
    def light(c):
        x = [v / 255 / 12.92 if v <= 10 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in c]
        return 0.2126 * x[0] + 0.7152 * x[1] + 0.0722 * x[2]
    p, q = sorted((light(a), light(b)))
    return (q + 0.05) / (p + 0.05)


def px_of(value: str) -> float | None:
    m = re.fullmatch(r"(-?\d*\.?\d+)(px|r?em|pt|%|vw|vh|)", (value or "").strip())
    return None if not m else float(m.group(1)) * {"em": 16, "rem": 16, "pt": 1.33, "vw": 13, "vh": 8, "%": 10}.get(m.group(2), 1)


class Page:
    """A page's elements and what its stylesheets say about each. sheets: text of the stylesheet files, all_read: none was left out."""

    def __init__(self, html: str, sheets: list[str], all_read: bool):
        tree = _Tree()
        try:
            tree.feed(html[:2_000_000])
            tree.close()
        except Exception:  # noqa: BLE001  the main reader has said so already
            pass
        self.top, self.all_read = tree.top, all_read
        self.pictures: dict = {}
        self.els = list(tree.top.all())[1:] if tree.count < 30_000 else []
        inside = [e.kids[0] for e in self.els if e.tag == "style" and e.kids and isinstance(e.kids[0], str) and "print" not in e.a.get("media", "")]
        self.index = {}
        for px in (PHONE, DESK):
            by: dict = {}
            n = 0
            for css in list(sheets) + ["\n".join(inside)]:
                for parts, weight, said in rules_of(css, px):
                    n += 1
                    last = parts[-1][1]
                    key = "#" + next(iter(last[1])) if last[1] else "." + min(last[2]) if last[2] else last[0]
                    by.setdefault(key, []).append((weight, n, parts, said))
            self.index[px] = by
        self.vars = {}
        for rules in self.index[DESK].values():
            for _, _, _, said in rules:
                self.vars.update({k: v for k, (v, _) in said.items() if k.startswith("--")})
        self.body = next((e for e in self.els if e.tag == "body"), self.top)

    def css(self, e: El, px: int = DESK) -> dict:
        """What the stylesheets and the style attribute say about this element itself."""
        if px in e._css:
            return e._css[px]
        by, hits = self.index[px], []
        for key in ([("#" + e.a["id"])] if e.a.get("id") else []) + ["." + c for c in e.names] + [e.tag, "*"]:
            for weight, n, parts, said in by.get(key, ()):
                if _fits(parts[-1][1], e) and _chain(parts, e):
                    hits.append((weight, n, said))
        hits.sort(key=lambda h: (h[0], h[1]))
        got: dict = {}
        for said in [h[2] for h in hits] + ([declarations(e.style)] if e.style else []):
            for k, (v, strong) in said.items():
                if strong or not got.get(k, ("", False))[1]:
                    got[k] = (v, strong)
        out = {k: re.sub(r"var\(\s*(--[\w-]+)\s*(?:,\s*([^()]*))?\)", lambda m: self.vars.get(m.group(1), m.group(2) or "?"), v) for k, (v, _) in got.items()}
        e._css[px] = out
        return out

    def gone(self, e: El, px: int = DESK) -> bool:
        """Is this element, or one around it, not shown at all (display none, hidden)?"""
        for u in e.ups():
            d = self.css(u, px) if u.tag != "#top" else {}
            if d.get("display") == "none" or "hidden" in u.a or u.tag in ("template", "noscript") or u.tag == "dialog" and "open" not in u.a or u.tag == "details" and "open" not in u.a:
                return True
        return any(self.css(u, px).get("visibility") in ("hidden", "collapse") for u in e.ups() if u.tag != "#top")

    def has(self, e: El, prop: str, px: int = DESK) -> str:
        """The value an element inherits (color, font-size)."""
        for u in e.ups():
            v = self.css(u, px).get(prop, "") if u.tag != "#top" else ""
            if v and v not in ("inherit", "unset", "initial", "currentcolor"):
                return v
        return ""

    def behind(self, e: El, px: int = DESK) -> tuple | None:
        """The colour behind an element: the first background around it, white when there is none, None when it is a picture or unclear."""
        for u in e.ups():
            if u.tag == "#top":
                break
            d = self.css(u, px)
            v = d.get("background-color") or ""
            whole = d.get("background", "") + " " + d.get("background-image", "")
            if re.search(r"url\(|gradient|\?|var\(", whole + v) or u.a.get("background"):
                return None
            for x in (v, d.get("background", ""), u.a.get("bgcolor", "")):
                if x and x.split()[0] not in ("none", "transparent", "inherit", "initial", "unset", "0") and not re.search(r",\s*0\)|#[0-9a-f]{6}00$", x):
                    return color_of(x)
            if d.get("position") in ("absolute", "fixed") and u.up is not None:  # lies over something else: a picture, perhaps
                if any(k.tag in ("img", "video", "picture", "canvas", "svg", "iframe") for k in u.up.all()):
                    return None
        return (255, 255, 255)


_SMALL_WORDS = set("a an the and or but if of to in on at by for from with as is are was were be been it its this that these those we you your our i my he she they them his her their not no do does did have has had can will would so than then when where which who what how all any more most "
                   "le la les de des du et un une en à au aux pour par sur dans est sont que qui il elle nous vous der die das und ein eine zu von mit auf im ist sind für nicht wir sie es el los las y o por para con del al su sus se lo il di che e per non una uno sono "
                   "den dem des einer eines einem einen werden wurden wird können kann über aus bei zum zur nach durch oder aber sich nur hat haben welche welcher welches sofern "
                   "ce cette ces qui dans avec ou mais plus être ont été leur leurs este esta como más pero han questo questa come più ma sono della delle degli "
                   "de het een van op met voor zijn niet dat die te aan ook je uw ons om bij als och att det som ett på är av för den till inte har du din kan og er et til ikke "
                   "os as um uma do da dos das em no na não com mais i w z na się nie jest że za od dla jak v s je se pro ja on ei että".split())
_READER_ONLY = re.compile(r"sr-?only|visually-?hidden|hidden-?visually|screen-?reader|skip|a11y|assistive|accessib|offscreen-label|aria", re.I)
_KNOWN_FRAMES = re.compile(r"googletagmanager|google\.|gstatic|doubleclick|facebook|youtube|bing\.|hotjar|stripe|paypal|braintree|klarna|adyen|recaptcha|hcaptcha|cloudflare|linkedin|pinterest|tiktok|criteo|cookie|consent|onetrust|adsrvr|snapchat|twitter|\bx\.com|"
                           r"salesforce|hubspot|marketo|pardot|zendesk|intercom|livechat|crisp|drift|shopify|shop\.app|vimeo|wistia|spotify|apple|amazon-adsystem|taboola|outbrain|quantserve|demdex|demandbase|rlcdn|awin|bidswitch|yahoo|yandex|adform|teads|tealium|segment|auth0|okta", re.I)
_POP_WORDS = re.compile(r"newsletter|subscribe|sign up|join (?:our|the|us)|mailing list|\d+\s?% off|discount|special offer|voucher|coupon|download (?:our|the) app|get the app|our app|abonnieren|anmelden|inscri|suscr|iscriv", re.I)
ASKS_AGE = re.compile(r"\b(?:over|under|at least|older than|aged?|turned)\W+(?:the age of )?(?:1[68]|21)\b|\b(?:1[68]|21) (?:years|or (?:over|older))|\b(?:legal|drinking) age\b|\bold enough\b|\byour (?:age|date of birth)\b|\bmindestens 1[68]\b|\büber 1[68]\b|\bvolljährig|\b(?:plus|moins) de 1[68] ans\b|\bmajeur|\bmayor(?:es)? de (?:18|edad)\b|\bmaggiorenn", re.I)
_NOT_POP = re.compile(r"cookie|consent|gdpr|privacy|age-?(?:gate|check|verif)|spinner|loader|preload|backdrop|menu|nav|search|cart|basket|drawer|lightbox|gallery", re.I)


_SELL = set("""buy cheap cheapest sale sales deals discount best price prices online shop store near uk usa affordable offer offers top quality free order
kaufen günstig günstige billig billige angebot angebote preis preise bestellen acheter pas cher prix promo vente meilleur comprar barato barata baratos precio precios oferta ofertas tienda mejor
acquista acquistare economico economici prezzo prezzi offerta offerte migliore vendita kopen goedkoop goedkope prijs prijzen aanbieding webshop köp köpa billigt pris priser erbjudande køb kjøp tilbud""".split())


def stuffed(text: str) -> bool:
    """Reads like a list of search words: nearly no small words, and the same words again and again."""
    w = [x for x in words(text) if not x.isdigit()]
    if len(w) < 8:
        return False
    foreign = sum(c.isalpha() and ord(c) > 0x250 for c in text) > 0.5 * sum(c.isalpha() for c in text)  # small words we don't know: only the repeating can tell
    if foreign:
        return Counter(w).most_common(1)[0][1] >= max(4, 0.25 * len(w))
    small = sum(x in _SMALL_WORDS for x in w) / len(w)
    again = Counter(x.rstrip("s") for x in w if x not in _SMALL_WORDS)
    top = again.most_common(1)[0][1] if again else 0
    two = sum(n for _, n in again.most_common(2))
    sell = sum(x in _SELL for x in w)
    return small < 0.2 and (top >= max(3, 0.15 * len(w)) or top >= 3 and two >= 0.2 * len(w) or sell >= 3 and sell >= 0.12 * len(w) and top >= 2) and len(re.findall(r"[.!?](?:\s|$)", text)) <= len(w) / 12


def once_each(e: El) -> str:
    """The text of a box, each piece once: a running band or a slider holds the same line many times."""
    seen: dict = {}
    for k in [e, *e.all()]:
        t = k.own_text().strip()
        if t:
            seen.setdefault(t.lower(), t)
    return " ".join(seen.values())


def moved_away(d: dict) -> str:
    """Rules that carry a box out of every screen, besides a negative left or top."""
    fixed = d.get("position") in ("absolute", "fixed")
    for k in ("inset", "bottom", "right", "left", "top") if fixed else ():
        for v in d.get(k, "").split():
            n = re.fullmatch(r"(-?[\d.]+)(vh|vw|%|px|r?em)", v)
            if n and (abs(float(n.group(1))) >= 110 if n.group(2) in ("vh", "vw", "%") else k != "left" and abs(px_of(v) or 0) >= 3000 or k == "left" and (px_of(v) or 0) >= 3000):
                return f"moved off the screen ({k}: {v})"
    for k in ("transform", "translate"):
        for v in re.findall(r"-?[\d.]+(?:vh|vw|%|px|r?em)", d.get(k, "")):
            n = float(re.match(r"-?[\d.]+", v).group(0))
            if v.endswith(("vw", "vh")) and abs(n) > 100 or v.endswith("%") and abs(n) >= 300 or v.endswith(("px", "em")) and abs(px_of(v) or 0) >= 1500:
                return f"moved off the screen ({k}: {d[k][:40]})"
        if re.search(r"scale(?:[XY]|3d)?\(\s*0?\.?0*\s*[,)]", d.get(k, "")):
            return f"shrunk to nothing ({d[k][:40]})"
    return "shrunk to nothing (scale: 0)" if re.fullmatch(r"0(?:\.0+)?%?", d.get("scale", "")) else ""


def squeezed(d: dict) -> str:
    """A box so small, or so faint, that nobody reads what is in it."""
    for k in ("height", "max-height", "width", "max-width"):
        n = px_of(d.get(k, "")) if not d.get(k, "").endswith("%") else None
        if n is not None and 0 <= n <= 3 and re.search("hidden|clip", d.get("overflow", "") + d.get("overflow-x", "") + d.get("overflow-y", "")):
            return f"in a box of {d[k]} {k.replace('max-', '')}"
    if re.fullmatch(r"0?\.0\d*|0(?:\.0+)?|[0-5](?:\.\d+)?%", d.get("opacity", "")):
        return f"made transparent (opacity: {d['opacity']})"
    if (n := px_of(d.get("font-size", ""))) is not None and n <= 2:
        return f"in letters of {d['font-size']}"
    return ""


def covered(page: Page, e: El) -> bool:
    """Does a picture lie on top of this text, in the same box?"""
    up = e.up
    if up is None or up.tag in ("body", "#top", "main"):
        return False
    if id(up) not in page.pictures:  # worked out once for all that lies in this box
        page.pictures[id(up)] = [(n, k) for n, k in enumerate(up.kids) if not isinstance(k, str) and (k.tag in ("img", "picture", "video", "canvas")
                                 or any(x.tag in ("img", "video", "canvas") for x in k.all()) and len(words(k.text())) < 3)]
    beside = page.pictures[id(up)]
    mine = next(n for n, k in enumerate(up.kids) if k is e) if beside else 0
    for n, k in beside:
        after = n > mine
        if k is e:
            continue
        a, b = page.css(e), page.css(k)
        stacked = a.get("position") in ("absolute", "fixed") or b.get("position") in ("absolute", "fixed") or a.get("grid-area") and a.get("grid-area") == b.get("grid-area")
        level = lambda d: int(m.group(0)) if (m := re.match(r"-?\d+", d.get("z-index", ""))) and (d.get("position") not in (None, "", "static") or d.get("grid-area")) else 0  # noqa: E731
        if stacked and (level(b) > level(a) or level(b) == level(a) and after and b.get("position") not in (None, "", "static")):
            return True
    return False

def sheets_for(html: str, url: str, read) -> tuple[list[str], bool]:
    """(texts, was every stylesheet of the page read?). read: a function that returns a file's text or ''."""
    tags = [m.group(0) for m in re.finditer(r"<link\b[^>]*>", html[:400_000], re.I) if re.search(r"rel\s*=\s*[\"']?[^\"'>]*stylesheet", m.group(0), re.I) and not re.search(r"media\s*=\s*[\"']?print", m.group(0), re.I)]
    hrefs = [normalize_url(m.group(1).replace("&amp;", "&"), url) for t in tags if (m := re.search(r"href\s*=\s*[\"']?([^\"'\s>]+)", t, re.I))]
    hrefs = list(dict.fromkeys(h for h in hrefs if h))
    texts = [read(h) if same_site(h, url) else "" for h in hrefs[:4]]
    return [t for t in texts if t], len(hrefs) <= 4 and all(texts) and not any("@import" in t for t in texts)


def page_checks(url: str, page: Page, root: str, scripts: str, iss) -> dict:
    """scripts: the text of the page's inline scripts. Returns what the checks across pages need."""
    if not page.els:
        return {}
    hidden_words(url, page, root, iss)
    word_lists(url, page, iss)
    odd_links(url, page, root, iss)
    frames(url, page, root, iss)
    pictures(url, page, iss)
    popups(url, page, iss)
    narrow(url, page, scripts, iss)
    crowded(url, page, iss)
    heading_twice(url, page, iss)
    return {"choices": choices(url, page, root), "cards": cards(page), "marks": marks(page), "player": any(e.tag in ("video", "iframe", "embed", "object") and not any(u.tag == "noscript" for u in e.ups()) for e in page.els),
            "custom": {e.tag: len(words(e.text())) for e in page.els if "-" in e.tag and e.text()}, "dialogs": {e.a.get("id", ""): e.text()[:300] + (" email" if any(k.tag == "input" and k.a.get("type") == "email" for k in e.all()) else "") for e in page.els if e.tag == "dialog"}}


def outer(found: list) -> list:
    """Only the elements that don't stand inside another one of the list."""
    ids = {id(e) for e in found}
    return [e for e in found if not any(id(u) in ids for u in e.ups() if u is not e)]


_OPENS = re.compile(r"menu|nav|drawer|modal|slid|carousel|tab|accordion|toggle|collaps|tooltip|dropdown|panel|toast|expand|answer|faq|filter|facet", re.I)


SOCIAL = re.compile(r"^https?://(?:[\w-]+\.)*(?:facebook|instagram|twitter|x|youtube|linkedin|tiktok|pinterest|threads|bsky|whatsapp|wa|t|snapchat|vimeo|spotify|apple|google)\.(?:com|net|app|me|co)\b", re.I)


def hidden_words(url: str, page: Page, root: str, iss) -> None:
    """Text that stands in the page but that nobody can see, by a rule in a stylesheet or by its colour."""
    found = []
    for e in page.els:
        if e.tag in NO_TEXT or e.tag in ("body", "html", "main", "a", "button", "label", "legend", "caption") or len(e.text()) < 40 or any(_READER_ONLY.search(n) for u in e.ups() for n in u.names) or e.a.get("aria-live") is not None or e.a.get("role") in ("status", "alert", "tooltip"):
            continue
        d = page.css(e)
        far = next((k for k in ("left", "right", "top", "text-indent", "margin-left") if (n := px_of(d.get(k, ""))) is not None and n <= -500), "")
        how = ""
        if far and (d.get("position") in ("absolute", "fixed", "relative") or far in ("text-indent", "margin-left")):
            how = f"moved off the screen ({far}: {d[far]})"
        elif (px_of(d.get("height", "")) == 0 or px_of(d.get("max-height", "")) == 0) and "hidden" in (d.get("overflow", "") + d.get("overflow-y", "")) and not px_of(d.get("padding-bottom", "")) and not px_of(d.get("min-height", "")):
            how = "in a box of height 0"
        elif re.search(r"inset\(\s*(?:50|100)%|circle\(\s*0", d.get("clip-path", "")) or re.match(r"rect\(\s*[01](?:px)?[\s,]+[01](?:px)?[\s,]+[01](?:px)?[\s,]+[01](?:px)?", d.get("clip", "")):
            how = "cut away with clip-path"
        elif re.match(r"-\d", d.get("z-index", "")) and d.get("position") in ("absolute", "fixed", "relative") and e.up is not None and any(k.tag == "img" for k in e.up.all()):
            how = "behind a picture (negative z-index)"
        elif e.own_text() and re.fullmatch(r"0(?:px|em|rem|%|pt)?", page.has(e, "font-size")) and page.css(e).get("font-size") or e.own_text() and re.fullmatch(r"0(?:px|em|rem|%|pt)?", page.has(e, "font-size")):
            how = "in font size 0"
        elif e.own_text() and (fg := color_of(page.has(e, "color"))) and (bg := page.behind(e)) and contrast(fg, bg) < 1.12:
            plain = page.all_read or color_of(declarations(e.style).get("color", ("", 0))[0])
            how = f"in a colour that can't be told from what is behind it ({page.has(e, 'color')})" if plain else ""
        if not how and stuffed(e.text()) and stuffed(once_each(e)):  # these also happen to honest text (panels, things that fade in), so only a list of search words counts
            how = moved_away(d) or squeezed(d) or ("behind a picture" if covered(page, e) else "")
        if how:
            found.append((e, how))
    keep = {id(e): how for e, how in found}
    for e in outer([e for e, _ in found]):
        how = keep[id(e)]
        text = e.own_text() if "font size" in how or "colour" in how else e.text()
        if page.gone(e) or len(words(text)) < 8:
            continue
        inner = [k for k in e.all() if k.tag == "a" and k.a.get("href")]
        away = [k for k in inner if re.match(r"https?:", k.a["href"], re.I) and not same_site(k.a["href"], root)]
        linked = sum(len(words(k.text())) for k in e.all() if k.tag in ("a", "label", "button", "option", "summary") and not any(u.tag in ("a", "label", "button") for u in k.ups() if u is not k))
        if stuffed(text) and not (linked >= 0.5 * len(words(text)) and len(away) < 2 or how == "in a box of height 0" and any(u.tag in ("nav", "details", "dialog", "form") or _OPENS.search(" ".join(u.names) + " " + u.a.get("id", "")) for u in e.ups())):  # a menu or a filter that opens
            iss.add("crawlability", "warn", "hidden-text", f"{len(words(text))} words are hidden from visitors, {how}: '{text[:80]}…'. They read like a list of search words: Google's spam policies name this. Remove them", url)
            return
        if not inner and len(words(text)) >= 15 and not any(u.tag in ("nav", "header", "footer", "aside", "form", "details", "dialog", "table") or _OPENS.search(" ".join(u.names) + " " + u.a.get("id", "")) for u in e.ups()) and "aria-hidden" not in e.a:
            iss.add("crawlability", "info", "text-not-visible", f"{len(words(text))} words seem to be hidden from visitors, {how}: '{text[:80]}…'. Fine if a button or a script brings them into view; if nothing does, Google counts it as hidden text", url)
            return
        away = [k for k in away if not SOCIAL.search(k.a["href"])]
        if len(away) >= 2 and not e.a.get("aria-hidden") and "picture" not in how and not any(u.tag in ("nav", "details", "dialog") or _OPENS.search(" ".join(u.names) + " " + u.a.get("id", "")) or re.search(r"lightbox|caption|overlay|popup|gallery", " ".join(u.names), re.I) for u in e.ups()):
            iss.add("crawlability", "warn", "hidden-links", f"{len(away)} links to other sites are {how}, e.g. {away[0].a['href'][:80]}: remove them. If you didn't add them, the site may be hacked", url)
            return


def inside_word(e: El) -> bool:
    """Is the text of this element part of a longer word around it?"""
    kids = e.up.kids if e.up is not None else []
    i = next((n for n, k in enumerate(kids) if k is e), -1)
    before, after = kids[i - 1] if i > 0 else "", kids[i + 1] if 0 <= i < len(kids) - 1 else ""
    return isinstance(before, str) and before[-2:].isalpha() and len(before) > 1 or isinstance(after, str) and i > 0 and after[:1].isalpha() and isinstance(before, str) and before[-1:].isalpha()


def looks_like_text(page: Page, e: El) -> bool:
    d = page.css(e)
    return d.get("cursor") in ("text", "default", "auto") and "none" in d.get("text-decoration", "") + d.get("text-decoration-line", "") and d.get("color", "") in ("inherit", page.has(e.up, "color") if e.up is not None else "")


_CONSENT = re.compile(r"consent|zustimm|einwillig|consentement|consentimiento|consenso|toestemming|samtyck|\b(?:session|browser|website|webseite|third.party|analytics|tracking|gdpr|dsgvo|expir\w+)\b", re.I)
_PRIZE_PAGE = re.compile(r"/(?:our-)?(?:awards?|prizes|auszeichnungen|recompenses|premios|premi)(?:-and-[a-z-]+)?(?:/|\.html?|$)", re.I)
_PRIZES = re.compile(r"\b(?:awards?(?![- ]winning)|prizes?|winners?|finalists?|shortlisted|auszeichnung(?:en)?|preisträger|récompenses?|premios?|premi)\b", re.I)


def before(e: El, text: str) -> str:
    """What stands just above an element in the same box."""
    around = e.up.text() if e.up is not None else ""
    return around[:max(0, around.find(text[:40]))][-200:]


def word_lists(url: str, page: Page, iss) -> None:
    """A paragraph that is no sentence but a row of search words, for everybody to see."""
    if any(i["code"] in ("hidden-text", "text-not-visible") for i in iss.items):
        return
    for e in page.els:
        text = e.own_text() if e.tag in ("p", "div", "span", "section", "small", "h2", "h3", "h4", "h5", "h6", "li", "td", "dd", "figcaption", "strong", "em") else ""
        if len(text) >= 70 and len(words(text)) >= 12 and stuffed(text) and len(re.findall(r"\d", text)) < 0.1 * len(text) and not any(k.tag in ("a", "button", "input", "option") for k in e.all()) and not page.gone(e):
            if re.search(r"\bcookies?\b", text, re.I) and _CONSENT.search(text) or _PRIZES.search(before(e, text)) or _PRIZE_PAGE.search(split_url(url).path):
                continue  # what a cookie does, or the names of prizes won
            sell = sum(x in _SELL for x in words(text))
            long = re.findall(r"(?<!^)\b[^\W\d_]{3,}", text)
            if not sell and sum(x in _SMALL_WORDS for x in words(text)) >= 4 and sum(x[0].isupper() for x in long) >= 0.4 * len(long):
                continue  # "made possible by the A Fund, the B Fund and the C Foundation": names, not search words
            iss.add("crawlability", "warn" if sell >= 3 and not re.search(r"[.!?:]\s", text) else "info", "search-words-list", f"{len(words(text))} words in a row that make no sentence: '{text[:90]}…'. This reads like a list of search words. Google's spam policies call that keyword stuffing: write what a visitor needs to know, or take it out", url)
            return


_HANDLERS = ("onclick", "@click", "ng-click", "v-on:click")
_GOES = re.compile(r"location|window\.open|navigate|push\(|https?:|['\"`]/[\w-]|['\"`][\w-]+(?:/|\.html?)", re.I)  # a handler that takes people to another address


def stays(handler: str) -> bool:
    """Does it only switch a tab, open a box or a window, or scroll? The names in it say so, not the texts passed along."""
    names = re.sub(r"'[^']*'|\"[^\"]*\"|`[^`]*`", "", handler)
    if re.search(r"location(?!\.(?:reload|hash))|navigate|push\(", names, re.I):
        return False
    return bool(re.search(r"(?<![A-Za-z])tabs?(?![a-z])|Tabs?(?![a-z])|(?i:accordion|scroll|modal|popup|slide|toggle|open|close|show|hide|reload|return false)", names))


def odd_links(url: str, page: Page, root: str, iss) -> None:
    """Links on a single dot, and links that aren't any."""
    dots = [e for e in page.els if e.tag == "a" and re.match(r"https?:", e.a.get("href", ""), re.I) and not same_site(e.a["href"], root) and re.fullmatch(r"[.,\-–·|:;'’_]", e.text() or "x")
            and not e.a.get("aria-label") and not e.a.get("title") and not any(k.tag in ("img", "svg") for k in e.all())]
    bare = lambda h: re.sub(r"^https?://(?:www\.)?|[?#].*$|/$", "", h.strip(), flags=re.I).lower()  # noqa: E731
    named = {bare(e.a["href"]) for e in page.els if e.tag == "a" and e.a.get("href") and len(e.text()) > 1}
    dots = [e for e in dots if bare(e.a["href"]) not in named]  # the full stop after a link, caught in the editor
    if dots:
        iss.add("crawlability", "warn", "hidden-links", f"A link to {dots[0].a['href'][:80]} stands on a single '{dots[0].text()}', where no visitor will notice it. Google's spam policies name exactly this: remove it, or link words that say where it leads", url)
    letter = next((e for e in page.els if e.tag == "a" and re.match(r"https?:", e.a.get("href", ""), re.I) and not same_site(e.a["href"], root) and len(e.text()) <= 3 and e.text().isalnum() and inside_word(e)), None)
    if letter is not None and not dots:
        iss.add("crawlability", "warn", "hidden-links", f"A link to {letter.a['href'][:80]} stands on '{letter.text()}' in the middle of a word, where no visitor will notice it. Google's spam policies name exactly this: remove it. If you didn't add it, the site may be hacked", url)
    plain = next((e for e in page.els if e.tag == "a" and re.match(r"https?:", e.a.get("href", ""), re.I) and not same_site(e.a["href"], root) and e.text() and e is not letter and looks_like_text(page, e)), None)
    if plain is not None:
        iss.add("crawlability", "info", "links-look-like-text", f"The link '{plain.text()[:50]}' to {plain.a['href'][:70]} looks exactly like the text around it, down to the mouse pointer. Google counts links that visitors can't recognise as hidden: show it as a link, or remove it", url)
    dead = [e for e in page.els if e.tag == "a" and "href" not in e.a and e.text() and any(e.a.get(k) for k in ("routerlink", "to", "ng-click", "data-href", "data-url", "onclick", "@click", "v-on:click", "data-link", "data-navigate")) and e.a.get("aria-current") != "page" and e.a.get("role") not in ("button", "tab", "menuitem") and not any(_READER_ONLY.search(n) for n in e.names)
            and not re.fullmatch(r"(?:close|menu|open|back|next|prev(?:ious)?|share|print|x|×|more|show more|show less|top)\W*", e.text(), re.I)]
    leads_to = lambda e: any(e.a.get(k) for k in ("routerlink", "to", "data-href", "data-url", "data-link", "data-navigate")) or bool(_GOES.search(" ".join(e.a.get(k, "") for k in _HANDLERS)))  # noqa: E731
    dead = [e for e in dead if not stays(" ".join(e.a.get(k, "") for k in _HANDLERS))]
    if dead:
        target = next((dead[0].a[k] for k in ("routerlink", "to", "data-href", "data-url", "data-link") if dead[0].a.get(k)), "")
        iss.add("crawlability", "warn" if any(map(leads_to, dead)) else "info", "links-not-crawlable", f"{len(dead)} links have no href, e.g. '{dead[0].text()[:40]}'" + (f" (only {target[:50]} in an attribute of its own)" if target else "") + ": Google follows only <a href=\"…\">. Give each its address there", url)
    rel = next((e for e in page.els if e.tag == "a" and re.search(r"[?&][\w-]+=(?:today|yesterday|tomorrow|(?:last|this|next|current|previous)[-_+]?(?:day|week|weekend|month|year))\b|[?&][\w-]*(?:day|date|week|weekend|month|year|when|period)=(?:this|next|last|current|previous|now)(?=&|#|$)", e.a.get("href", ""), re.I)), None)
    if rel is not None:
        iss.add("crawlability", "info", "links-relative-date", f"A link leads to {rel.a['href'][:70]}: the same address shows something else after some days, so what Google has kept of it is soon wrong. Put the date itself into the address (?date=2027-01-05, ?week=2027-01)", url)
    odd = next((e for e in page.els if e.tag == "a" and re.search(r"\?[^=]*[\[\]:,][^=]*$", e.a.get("href", "")) and same_site(normalize_url(e.a["href"], url) or "", root) and not e.a["href"].startswith(("javascript:", "mailto:"))), None)
    if odd is not None:
        iss.add("crawlability", "info", "links-odd-parameters", f"The address {odd.a['href'][:70]} uses brackets, colons or commas instead of ?name=value&name=value: Google advises the common form, which every crawler reads", url)
    else:
        twice = next((e for e in page.els if e.tag == "a" and doubled(e.a.get("href", "")) and same_site(normalize_url(e.a["href"], url) or "", root)), None)
        if twice is not None:
            iss.add("crawlability", "info", "links-odd-parameters", f"The address {twice.a['href'][:80]} names '{doubled(twice.a['href'])}' twice: Google may keep one of the two values only, so it asks for another page than visitors see. Put both into one (colour=red+blue) or give each its own name", url)


def doubled(href: str) -> str:
    """The parameter that stands twice, with different values, in this address."""
    had: dict = {}
    for part in href.partition("#")[0].partition("?")[2].split("&"):
        k, _, v = part.partition("=")
        if k and v and had.setdefault(k, v) != v and "[" not in k and "%5B" not in k.upper():
            return k
    return ""


def frames(url: str, page: Page, root: str, iss) -> None:
    for e in page.els:
        src = e.a.get("src", "")
        if e.tag != "iframe" or not re.match(r"(?:https?:)?//", src) or same_site(normalize_url(src, url) or "", root) or _KNOWN_FRAMES.search(src) or any(u.tag == "noscript" for u in e.ups()):
            continue
        d = page.css(e)
        tiny = lambda k: re.fullmatch(r"[01](?:px)?", e.a.get(k, "")) or re.fullmatch(r"[01](?:px)?", d.get(k, ""))  # noqa: E731
        far = any((n := px_of(d.get(k, ""))) is not None and n <= -500 for k in ("left", "top", "right", "text-indent"))
        if tiny("width") and tiny("height") or far or d.get("display") == "none" and tiny("width"):
            iss.add("crawlability", "info", "hidden-iframe", f"An invisible frame loads {src[:90]}. Counters and payment services do this too, but so do hacked sites: if you don't know that address, find out who added it and have the site cleaned", url)
            return


def reserved(page: Page, e: El) -> bool:
    """Does the browser know this element's height before it is loaded?"""
    if re.fullmatch(r"\d+(?:px)?", e.a.get("width", "")) and re.fullmatch(r"\d+(?:px)?", e.a.get("height", "")):
        return True
    for i, u in enumerate(x for x in e.ups() if x.tag not in ("#top", "html", "body", "main")):
        if i > 5:
            break
        for px in (PHONE, DESK):
            d = page.css(u, px)
            if d.get("aspect-ratio", "auto") not in ("auto", "") or any((n := px_of(d.get(k, ""))) and n > 0 for k in ("height", "min-height", *(("padding-top", "padding-bottom") if i and "%" in d.get("padding-top", "") + d.get("padding-bottom", "") else ()))) or "calc" in d.get("height", ""):
                return True
            if i == 0 and d.get("position") in ("absolute", "fixed") or i == 0 and re.search(r"%|vh", d.get("height", "")):
                return True
    return False


def pictures(url: str, page: Page, iss) -> None:
    shown = [e for e in page.els if e.tag == "img" and not any(u.tag in ("noscript", "template", "svg") for u in e.ups()) and e.a.get("width") not in ("0", "1") and e.a.get("height") not in ("0", "1")]
    if page.all_read:
        loose = [e for e in shown if e.a.get("src", "x") and not reserved(page, e) and not page.gone(e)]
        if len(loose) >= 2:
            iss.add("page-experience", "info", "images-no-size", f"{len(loose)} pictures have neither width and height nor a size in the stylesheets (e.g. {loose[0].a.get('src', '')[:60]}): the text jumps down when each one arrives. Write width=\"…\" height=\"…\" on every <img>, the size of the file; CSS can still scale it", url)
        free = [e for e in page.els if e.tag == "iframe" and e.a.get("src") and not e.a.get("height") and not reserved(page, e) and not page.gone(e) and not any(u.tag == "noscript" for u in e.ups()) and e.a.get("width") not in ("0", "1")]
        if free:
            iss.add("page-experience", "info", "iframe-no-size", f"The embedded {free[0].a['src'][:70]} has no height, neither on the <iframe> nor in the stylesheets: browsers give it 150 pixels, or the page jumps when it grows. Set a height or an aspect-ratio", url)
        slots = [e for e in page.els if e.tag in ("div", "ins", "aside") and any(re.fullmatch(r"(?:[\w-]*[-_])?(?:ads?|adsbygoogle|advert(?:isement)?)(?:[-_](?:slot|unit|container|box|wrapper|\d+))?", n, re.I) for n in e.names | {e.a.get("id", "")}) and not e.text() and not reserved(page, e) and page.css(e).get("position") not in ("fixed", "absolute")]
        slots = [e for e in slots if not page.gone(e)]
        if slots and any(e.tag == "script" and re.search(r"\bads?\b|adsbygoogle|googlesyndication|doubleclick|googletag", e.a.get("src", "") + " ".join(k for k in e.kids if isinstance(k, str))[:3000], re.I) for e in page.els):
            iss.add("page-experience", "info", "ad-no-height", f"The ad place '{(slots[0].a.get('id') or ' '.join(slots[0].names))[:40]}' has no height of its own: when the ad arrives, the text below jumps. Give it a min-height", url)
    same = Counter()
    files: dict = {}
    for e in shown:
        alt, src = " ".join(e.a.get("alt", "").split()), e.a.get("src", "") or e.a.get("data-src", "")
        if alt and src and not src.startswith("data:"):
            files.setdefault(alt, set()).add(re.sub(r"\?.*|-?\d{2,4}x\d{2,4}", "", src))
    for alt, srcs in files.items():
        same[alt] = len(srcs)
    if same and same.most_common(1)[0][1] >= 5:
        alt, n = same.most_common(1)[0]
        iss.add("ai-readable", "info", "alt-repeated", f"{n} different pictures have the same alt text, '{alt[:60]}': say for each what it shows", url)
    big = next((e for e in shown if e.a.get("src", "").startswith("data:image/") and len(e.a["src"]) > 70_000), None)
    if big is not None:
        iss.add("page-experience", "warn", "image-in-html", f"A picture of {len(big.a['src']) * 3 // 4 // 1024} KB is written into the HTML itself as a data: address: every visitor loads it before the text, and Google Images can't list it. Save it as a file and link it", url)
    inside = next((e for e in page.els if e.tag == "image" and re.search(r"\.(?:jpe?g|png|webp|avif)\b", e.a.get("href", "") or e.a.get("xlink:href", ""), re.I)), None)
    if inside is not None:
        iss.add("ai-readable", "info", "image-in-svg", f"The photo {(inside.a.get('href') or inside.a.get('xlink:href'))[:60]} stands in an <svg> as <image>: Google Images finds pictures in <img src>. Use <img> if it should be found", url)
    first = next((e for e in shown if not any(u.tag in ("header", "nav", "footer", "aside") for u in e.ups()) and (px_of(e.a.get("width", "")) or 0) >= 400), None)
    if first is not None and first.a.get("fetchpriority", "").lower() == "low" and not page.gone(first):
        iss.add("page-experience", "warn", "main-image-low-priority", f"The first large picture ({first.a.get('src', '')[:60]}) carries fetchpriority=\"low\", so browsers load it last, though it is what visitors wait for. Use fetchpriority=\"high\" there", url)
    if not any(e.tag == "link" and "preload" in e.a.get("rel", "") and e.a.get("as") == "image" for e in page.els):
        for e in page.els:
            if e.tag == "img" and not any(u.tag in ("header", "nav") for u in e.ups()) or e.tag == "h2":
                break
            d = page.css(e, PHONE) if e.tag in ("div", "section", "header", "figure") else {}
            m = re.search(r"url\(\s*[\"']?([^\"')]+\.(?:jpe?g|png|webp|avif)[^\"')]*)", d.get("background", "") + d.get("background-image", ""))
            if m and "url(" not in e.style and max(px_of(d.get("height", "")) or 0, px_of(d.get("min-height", "")) or 0) >= 300:
                iss.add("page-experience", "info", "main-image-in-css", f"The big first picture ({m.group(1)[:60]}) is a background from a stylesheet, so browsers find it only after the CSS has loaded. Use an <img>, or <link rel=\"preload\" as=\"image\"> in the head", url)
                break


def popups(url: str, page: Page, iss) -> None:
    """Boxes over the whole window that a stylesheet shows from the start."""
    from _common import covers_screen
    for e in page.els:
        d = page.css(e, PHONE)
        if d.get("position") != "fixed" or not covers_screen(";".join(f"{k}:{v}" for k, v in d.items())) or page.gone(e, PHONE) or _NOT_POP.search(" ".join(n for u in e.ups() for n in (*u.names, u.a.get("id", "")))) or e.a.get("aria-hidden") == "true":
            continue
        if d.get("position") == "fixed" and (page.css(e, DESK).get("position") != "fixed" or page.gone(e, DESK)):
            continue  # only on phones: a menu, more often than a popup
        if any(re.fullmatch(r"0?\.?0+", page.css(u, PHONE).get("opacity", "1")) or "pointer-events" in page.css(u, PHONE) and page.css(u, PHONE)["pointer-events"] == "none" or page.css(u, PHONE).get("transform", "none") != "none" for u in e.ups() if u.tag != "#top"):
            continue
        if any(u.a.get("aria-hidden") == "true" or "inert" in u.a for u in e.ups()):
            continue
        if ASKS_AGE.search(e.text()):
            continue  # the law asks for it
        asks = any(k.tag == "input" and k.a.get("type", "text") in ("email", "text") for k in e.all())
        if _POP_WORDS.search(e.text()) and len(e.text()) < 900 or asks and len(e.text()) < 400:
            iss.add("page-experience", "warn", "full-screen-popup", f"A popup covers the whole screen on load: '{e.text()[:70]}'. Google asks for small banners instead (legal notices such as cookies and age checks are fine)", url)
            return


def narrow(url: str, page: Page, scripts: str, iss) -> None:
    """What a phone makes of the page: too wide, text left out, everything hidden until a script has run."""
    sized = any(e.tag == "meta" and e.a.get("name", "").lower() == "viewport" and "device-width" in e.a.get("content", "") for e in page.els)
    if sized:
        for e in page.els:
            if e.tag not in ("main", "body", "section", "article", "div", "img", "ul", "table", "pre", "video", "iframe"):
                continue
            d = page.css(e, PHONE)
            cols = [float(n) for n in re.findall(r"(?<![\w(.,])(\d+(?:\.\d+)?)px", d.get("grid-template-columns", ""))] if "grid" in d.get("display", "") else []
            many = re.fullmatch(r"repeat\(\s*(\d+)\s*,\s*(\d+)px\s*\)", d.get("grid-template-columns", "")) if "grid" in d.get("display", "") else None
            total = int(many.group(1)) * int(many.group(2)) if many else sum(cols)
            fixed = max((px_of(d[k]) or 0 for k in ("width", "min-width") if re.fullmatch(r"\d+(?:\.\d+)?px", d.get(k, ""))), default=0)
            if e.tag == "img" and not re.search(r"(?:^|;)\s*(?:min-)?width\s*:\s*\d", e.style):
                continue  # a size in the attribute or a rule for all pictures gives way more often than not
            wide = max(fixed, total)
            if wide < 500 or (px_of(d.get("max-width", "")) or 9999) < 500 and not (px_of(d.get("min-width", "")) or 0) >= 500 or re.search(r"%|vw|calc|min\(", d.get("max-width", "")) and fixed and not d.get("min-width"):
                continue
            if any(re.search(r"auto|scroll|hidden|clip", c.get("overflow", "") + c.get("overflow-x", "")) or c.get("position") in ("absolute", "fixed") or "flex" in c.get("display", "") and u is not e for u in e.ups() if u.tag != "#top" for c in [page.css(u, PHONE)]) or page.gone(e, PHONE):
                continue
            iss.add("page-experience", "warn", "wider-than-phone", f"A <{e.tag}> is fixed at {int(wide)} pixels, so on a phone the whole page moves sideways. Put it in a box with overflow-x: auto, or let its width follow the screen (max-width: 100%)", url)
            break
    here = [e for e in page.els if e.tag in ("section", "div", "p", "article", "ul", "table") and len(e.text()) > 150 and page.css(e, PHONE).get("display") == "none" and not page.gone(e, DESK)]
    rest = words(" ".join(e.text() for e in page.els if e.tag in ("p", "li", "table", "div", "section") and not page.gone(e, PHONE) and e.own_text()))
    for e in outer(here):
        w = words(e.text())
        if any(u.tag in ("nav", "header", "footer", "aside") or re.search(r"menu|nav|sidebar|desktop", " ".join(u.names), re.I) for u in e.ups()) or len(w) < 25 or sum(x in set(rest) for x in w) > 0.8 * len(w) \
                or sum(len(words(k.text())) for k in e.all() if k.tag == "a") > 0.6 * len(w):  # a table of contents, a second menu
            continue
        iss.add("ai-readable", "info", "text-hidden-on-phones", f"The stylesheet switches {len(w)} words off on phones: '{e.text()[:70]}…'. Google reads pages as a phone does. Show the same text on both, or behind a tab if room is short", url)
        break
    dim = next((e for e in page.els if e.tag in ("html", "body") and (re.fullmatch(r"0?\.?0+", page.css(e).get("opacity", "1")) or page.css(e).get("visibility") == "hidden")), None)
    if dim is None:
        put = re.search(r"(?:documentElement|document\.body)\.(?:className\s*\+?=\s*|classList\.add\(\s*)['\"]\s*([\w-]+)", scripts)
        rules = [said for k, rs in page.index[DESK].items() if put and k == "." + put.group(1) for _, _, parts, said in rs if len(parts) == 1]
        if any(re.fullmatch(r"0?\.?0+", r.get("opacity", ("1", 0))[0]) or r.get("visibility", ("", 0))[0] == "hidden" for r in rules):
            wait = max([int(n) for n in re.findall(r"setTimeout\([^;]*?,\s*(\d{3,5})\s*\)", scripts, re.S)] or [0])
            iss.add("page-experience", "warn", "page-hidden-until-script", f"The whole page is invisible until a script has run (class '{put.group(1)}')" + (f", for up to {wait / 1000:g} seconds" if wait else "") + ": test tools add this so that nothing flickers, but visitors and Google wait for the first text. Take it out, or limit it to the part being tested", url)
    elif re.search(r"opacity|visibility|classList|className|\.style", scripts):
        iss.add("page-experience", "warn", "page-hidden-until-script", f"The stylesheet hides the whole <{dim.tag}> until a script shows it: without that script, and until it has loaded, the page is blank. Let the text show from the start", url)


def crowded(url: str, page: Page, iss) -> None:
    """Rows of tiny links or buttons that a finger can't tell apart."""
    def letters(e: El) -> float:
        """The font size in px, also from the short form font: 14px/1.4 Arial."""
        for u in e.ups():
            d = page.css(u, PHONE) if u.tag != "#top" else {}
            v = d.get("font-size") or next(iter(re.findall(r"(?<![\w.])[\d.]+(?:px|r?em|pt)", d.get("font", ""))), "")
            if v and v != "inherit":
                return px_of(v) or 16
        return 16

    def sides(d: dict, what: str, e: El) -> tuple[float, float]:
        """(top + bottom, left + right) of a padding or margin, in px."""
        size = letters(e)
        px = lambda v: 0 if v in ("auto", "") else (float(m.group(1)) * size if (m := re.fullmatch(r"([\d.]+)em", v)) else px_of(v) or 0)  # noqa: E731
        v = re.split(r"\s+(?![^(]*\))", d.get(what, "0")) or ["0"]
        top, right, low, left = (v * 4)[:4] if len(v) == 1 else (v * 2)[:4] if len(v) == 2 else (v + [v[1]])[:4]
        return tuple(px(d.get(f"{what}-{a}", b)) + px(d.get(f"{what}-{c}", f)) for a, b, c, f in (("top", top, "bottom", low), ("left", left, "right", right)))

    for box in page.els:
        if box.tag in ("nav", "header", "footer", "p", "head") or any(u.tag in ("footer", "header", "nav") for u in box.ups()):
            continue
        kids = [k for k in box.kids if not isinstance(k, str) and k.tag != "br"]
        kids = [next((x for x in k.kids if not isinstance(x, str) and x.tag in ("a", "button")), k) if k.tag in ("li", "td", "span") else k for k in kids]
        taps = [k for k in kids if k.tag == "button" or k.tag == "a" and k.a.get("href")]
        if len(taps) < 6 or len(taps) < 0.8 * len(kids) or any(x.tag in ("img", "svg", "input") for k in taps for x in k.all()) or not all(k.text() for k in taps):
            continue
        small = []
        for k in taps[:12]:
            d, font = page.css(k, PHONE), letters(k)
            pad, gap = sides(d, "padding", k), sides(d, "margin", k)
            around = page.css(k.up, PHONE) if k.up is not box else {}
            high = max(font * 1.25 + pad[0], px_of(d.get("height", "")) or 0, px_of(d.get("min-height", "")) or 0) + (sides(around, "padding", k.up)[0] if around else 0)
            gap = max(gap[0], gap[1], px_of(page.css(box, PHONE).get("gap", "")) or 0, *(sides(around, "margin", k.up) if around else (0,)))
            small.append((font <= 13 or len(k.text()) <= 8) and high < 24 and gap < 8)
        if all(small) and not page.gone(box, PHONE):
            iss.add("page-experience", "info", "tap-targets-small", f"{len(taps)} links stand close together and are smaller than a fingertip, e.g. '{taps[0].text()[:20]}' and '{taps[1].text()[:20]}': people hit the wrong one on a phone. Google advises about 48 pixels for each with 8 between them; 24 is the least. Give them padding", url)
            return


_PAIRS = re.compile(r"(?:([^\W\d_])\1){6,}", re.I)  # YYoouurr bbuussiinneessss, written without its spaces


def heading_twice(url: str, page: Page, iss) -> None:
    """Effects that roll or split the letters of a heading often leave a second copy of them in the HTML."""
    def pieces(e: El, leave) -> str:
        found, stack = [], [e]
        while stack:
            k = stack.pop()
            if isinstance(k, str):
                found.append(k)
            elif k.tag not in NO_TEXT and not leave(k):
                stack.extend(reversed(k.kids))
        return "".join(found)
    away = lambda k: page.gone(k, PHONE)  # noqa: E731  a copy for wide screens only is no second copy
    for h in [e for e in page.els if e.tag == "h1" and not page.gone(e, PHONE)][:3]:
        shown = pieces(h, away)
        m = next((m for m in _PAIRS.finditer(re.sub(r"[\W_]", "", shown)) if len(set(m.group(0).lower())) >= 4), None)
        if m:
            iss.add("titles", "warn", "h1-doubled", f"The main heading (h1) holds its letters twice in the HTML ('{m.group(0)[:24]}…'), probably for an effect that rolls or swaps them. Google can take a page's title from its h1, and this text is unreadable: keep every letter once, and let CSS draw the copy (content: attr(data-letter))", url)
            return
        if not page.all_read:
            continue  # one of the copies may be hidden by a stylesheet nobody could read
        said = pieces(h, lambda k: k.a.get("aria-hidden") == "true" or away(k))  # one copy to read and one to look at is the usual, clean way
        run = "".join(c for c in said.lower() if c.isalnum())
        times = next((n for n in (2, 3, 4) if len(run) % n == 0 and len(run) >= 12 * n and run == run[:len(run) // n] * n), 0)
        if times and len(words(said)) >= 2 * times:
            iss.add("titles", "info", "h1-twice", f"The main heading (h1) says the same {('twice', 'three times', 'four times')[times - 2]} in the HTML: '{' '.join(said.split())[:90]}'. Google can take a page's title from its h1: say it once, and let CSS draw a copy that only serves an effect", url)
            return


def choices(url: str, page: Page, root: str) -> list[str]:
    """Addresses that only a select box leads to."""
    out = []
    for e in page.els:
        if e.tag == "select" and re.search(r"location|navigate|href|submit", e.a.get("onchange", ""), re.I):
            got = [normalize_url(o.a.get("value", ""), url) for o in e.all() if o.tag == "option" and re.match(r"https?:|/[\w-]", o.a.get("value", ""))]
            out += [g for g in got if g and same_site(g, root)]
    return list(dict.fromkeys(out))


_ADDRESS = re.compile(r"/(?!/)[\w%.~/-]*[\w/](?<!\.png)(?<!\.jpg)(?<!\.jpeg)(?<!\.svg)(?<!\.webp)(?<!\.avif)(?<!\.gif)(?<!\.mp4)")


def marks(page: Page) -> dict:
    """{name of a data attribute: the addresses of this website in it}."""
    out: dict = {}
    for e in page.els:
        for k, v in e.a.items():
            if k.startswith("data-") and v and _ADDRESS.fullmatch(v):
                out.setdefault(k[5:], []).append(v)
    return out


def cards(page: Page) -> list[tuple[str, str]]:
    """(class, text) of boxes that carry an address or id for a script but hold no link."""
    out = []
    for e in page.els:
        if e.tag in ("div", "li", "article", "section", "tr", "span") and (any(k in e.a for k in ("data-id", "data-url", "data-href", "data-link", "data-slug", "data-path")) or any(k.startswith("data-") and v and len(v) > 2 and _ADDRESS.fullmatch(v) for k, v in e.a.items())) and e.text() and not any(k.tag == "a" for k in e.all()) and not any(u.tag == "a" for u in e.ups()):
            out.append((" ".join(sorted(e.names)), e.text()[:60]))
    return out
