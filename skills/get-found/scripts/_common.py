"""Shared helpers for get-found scripts. Standard library only (Python 3.9+)."""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import queue
import re
import ssl
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zlib
from dataclasses import dataclass, field
from html import unescape
from html.parser import HTMLParser
from pathlib import Path

VERSION = "1.2.0"
SKILL_DIR = Path(__file__).resolve().parent.parent
REFERENCES = SKILL_DIR / "references"
USER_AGENT = f"Mozilla/5.0 (compatible; get-found-audit/{VERSION}; +https://github.com/MohsinMMK/get-found)"


# --------------------------------------------------------------------------- time / io

def now_iso(precise: bool = False) -> str:
    """UTC timestamp. precise=True keeps microseconds (used for change/submission ordering)."""
    d = _dt.datetime.now(_dt.timezone.utc)
    return (d if precise else d.replace(microsecond=0)).isoformat()


def today() -> _dt.date:
    return _dt.datetime.now(_dt.timezone.utc).date()


def parse_date(value) -> _dt.datetime | None:
    """Parse ISO-8601 / W3C datetime strings leniently. Returns aware UTC datetime or None."""
    if not value or not isinstance(value, str):
        return None
    v = value.strip()
    if v.endswith("Z"):
        v = v[:-1] + "+00:00"
    for candidate in (v, v[:10]):
        try:
            d = _dt.datetime.fromisoformat(candidate)
            if d.tzinfo is None:
                d = d.replace(tzinfo=_dt.timezone.utc)
            return d.astimezone(_dt.timezone.utc)
        except ValueError:
            continue
    return None


def load_json(path: Path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return default
    except json.JSONDecodeError as exc:
        die(f"{path} is not valid JSON: {exc}")


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False, sort_keys=False)
        fh.write("\n")
    os.replace(tmp, path)


def die(msg: str, code: int = 2):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(code)


def load_reference(name: str, state_dir: Path | None = None):
    """Load a JSON reference shipped with the skill, merged with an optional project override.

    Override file: <state_dir>/<stem>.override.json. Dicts merge recursively; lists in the
    override replace the baseline list unless the override uses {"append": [...]}.
    This is how live-doc deltas are applied without editing the skill itself.
    """
    base = load_json(REFERENCES / name, default={}) or {}
    if state_dir:
        override = load_json(Path(state_dir) / (Path(name).stem + ".override.json"), default=None)
        if override:
            base = _merge(base, override)
    return base


def _merge(base, over):
    if isinstance(base, dict) and isinstance(over, dict):
        out = dict(base)
        for k, v in over.items():
            out[k] = _merge(base.get(k), v) if k in base else v
        return out
    if isinstance(base, list) and isinstance(over, dict) and "append" in over:
        return base + list(over["append"])
    return over


STATE_DIRNAME = ".get-found"


def repo_root(start: Path | None = None) -> Path | None:
    """Nearest ancestor (or start itself) holding .git, else None."""
    here = (start or Path.cwd()).resolve()
    for d in (here, *here.parents):
        if (d / ".git").exists():
            return d
    return None


def find_state_dir(explicit: str | None = None, for_init: bool = False) -> Path:
    """Resolve the project state dir.

    An explicit --state path wins, except the bare default name ".get-found": then (as with no
    --state) look for an existing .get-found/config.json in the cwd and its parents up to the git
    root, so running from apps/<app>/ in a monorepo finds the one ledger at the repo root instead
    of creating a stray copy. `init` creates it at the git root (or the cwd outside git).
    """
    if explicit and Path(explicit).as_posix().rstrip("/") not in (STATE_DIRNAME, "./" + STATE_DIRNAME):
        return Path(explicit)
    # no --state, or the bare default name: search instead of trusting the cwd
    here = Path.cwd().resolve()
    top = repo_root(here)
    for d in (here, *here.parents) if top is not None else (here,):
        if (d / STATE_DIRNAME / "config.json").exists():
            return d / STATE_DIRNAME
        if d == top:
            break
    if for_init and top is not None:
        return top / STATE_DIRNAME
    return Path(STATE_DIRNAME)


def user_cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return Path(base) / "get-found"


def dns_txt(name: str) -> list[str] | None:
    """TXT records via DNS-over-HTTPS (stdlib only). None when no resolver answered. Both resolvers are asked at once
    and the first answer wins: some networks block one of them, and waiting for it stalls the whole audit."""
    answers: queue.Queue = queue.Queue()

    def ask(url):
        r = fetch(url, headers={"Accept": "application/dns-json"}, timeout=6, retries=0)
        try:
            data = json.loads(r.body) if r.ok else None
        except (ValueError, TypeError):
            data = None
        answers.put(data)

    urls = (f"https://dns.google/resolve?name={urllib.parse.quote(name)}&type=TXT",
            f"https://cloudflare-dns.com/dns-query?name={urllib.parse.quote(name)}&type=TXT")
    for url in urls:
        threading.Thread(target=ask, args=(url,), daemon=True).start()
    stop = time.monotonic() + 8
    for _ in urls:
        try:
            data = answers.get(timeout=max(0.1, stop - time.monotonic()))
        except queue.Empty:
            return None
        if isinstance(data, dict):
            return ["".join(re.findall(r'"((?:[^"\\]|\\.)*)"', a.get("data", ""))) or a.get("data", "").strip('"')
                    for a in data.get("Answer") or [] if a.get("type") == 16]
    return None


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:16]


# --------------------------------------------------------------------------- http

@dataclass
class Response:
    url: str
    status: int = 0
    final_url: str = ""
    headers: dict = field(default_factory=dict)
    body: bytes = b""
    error: str = ""
    redirects: list = field(default_factory=list)
    elapsed_ms: int = 0
    truncated: bool = False   # body was cut at max_bytes (compressed or decompressed)
    attempts: int = 1

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    def text(self) -> str:
        ctype = self.headers.get("content-type", "")
        m = re.search(r"charset=([\w-]+)", ctype, re.I)
        enc = m.group(1) if m else "utf-8"
        if enc.lower().replace("_", "-") in ("utf-8", "utf8"):
            enc = "utf-8-sig"  # drop a byte-order mark; it would otherwise corrupt the first line
        try:
            return self.body.decode(enc, "replace")
        except LookupError:
            return self.body.decode("utf-8", "replace")


class _RecordingRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self):
        self.chain = []

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.chain.append((code, newurl))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _ssl_context():
    ctx = ssl.create_default_context()
    bundle = os.environ.get("SSL_CERT_FILE") or os.environ.get("REQUESTS_CA_BUNDLE")
    if bundle and os.path.exists(bundle):
        ctx.load_verify_locations(bundle)
    return ctx


def joined_headers(headers) -> dict:
    """Header names in lower case. Several X-Robots-Tag headers stay on lines of their own, several Link headers become one list; of others the last one counts."""
    out: dict = {}
    for k, v in headers.items():
        k = k.lower()
        out[k] = out[k] + ("\n" if k == "x-robots-tag" else ", ") + v if k in out and k in ("x-robots-tag", "link") else v
    return out


VALUE_RULES = {"max-snippet", "max-image-preview", "max-video-preview", "unavailable_after"}  # robots rules that carry a value after a colon


def robots_header(value: str, who: str = "googlebot") -> str:
    """The rules of an X-Robots-Tag header that are meant for this crawler: 'otherbot: noindex' says nothing to Google."""
    rules = []
    for line in (value or "").lower().split("\n"):
        agent = "*"
        for part in line.split(","):
            m = re.match(r"\s*([a-z0-9_*-]+)\s*:\s*(.*)$", part, re.S)
            if m and m.group(1) not in VALUE_RULES:
                agent, part = m.group(1), m.group(2)
            if agent in ("*", who) and part.strip():
                rules.append(part.strip())
    return ", ".join(rules)


def has_rule(rules: str, *names: str) -> bool:
    """Is one of these robots rules set? 'max-image-preview:none' is not the rule 'none'."""
    bare = re.sub(r"[\w-]+\s*:\s*[^,\n]*", " ", (rules or "").lower())
    return bool(re.search(rf"(?<![\w-])(?:{'|'.join(names)})(?![\w-])", bare))


def header_links(value: str) -> list[dict]:
    """The entries of a Link header, as attributes like those of a <link> element."""
    out = []
    for href, rest in re.findall(r"<([^>]*)>\s*((?:;\s*[\w*-]+\s*(?:=\s*(?:\"[^\"]*\"|[^;,\s]*))?\s*)*)", value or ""):
        a = {k.lower(): v.strip('"') for k, v in re.findall(r"([\w*-]+)\s*=\s*(\"[^\"]*\"|[^;,\s]*)", rest)}
        out.append({**a, "href": href.strip()})
    return out


def ascii_url(url: str) -> str:
    """The address with spaces and letters such as ø or © written the way a browser sends them."""
    p = split_url(url)
    host = p.netloc
    if not host.isascii():
        try:
            host = host.encode("idna").decode("ascii")
        except UnicodeError:
            return url
    rest = urllib.parse.urlunsplit(("", "", p.path, p.query, p.fragment))
    return (f"{p.scheme}://{host}" if p.scheme else "") + re.sub(r"[^\x21-\x7e]", lambda m: urllib.parse.quote(m.group(0)), rest)


OUT_OF_TIME = "this audit's time was up"
_ends = None


def set_time_limit(seconds: float | None) -> None:
    """From now on, fetch() answers with the error OUT_OF_TIME once this many seconds have passed (None or 0: no limit)."""
    global _ends
    _ends = time.monotonic() + seconds if seconds else None


def time_left() -> float:
    return float("inf") if _ends is None else _ends - time.monotonic()


FAILED: dict[str, int] = {}  # address: how often it answered 5xx during this run, whichever check asked


def fetch(url: str, method: str = "GET", headers: dict | None = None, data: bytes | None = None,
          timeout: float = 20.0, max_bytes: int = 6_000_000, user_agent: str | None = None,
          follow_redirects: bool = True, range_bytes: int | None = None, retries: int = 1) -> Response:
    """HTTP request that never raises. Network/DNS/TLS/timeout errors are retried `retries` times
    (a single blip should not become a crawl error); HTTP error statuses are returned as-is."""
    resp = _fetch_once(url, method, headers, data, timeout, max_bytes, user_agent, follow_redirects, range_bytes)
    attempt = 1
    while attempt <= retries and time_left() > 10 and (resp.error or (method == "GET" and resp.status == 429)):
        wait = resp.headers.get("retry-after", "") if resp.headers else ""
        time.sleep(min(8.0, float(wait)) if wait.isdigit() else min(4.0, 1.5 * attempt))
        attempt += 1
        resp = _fetch_once(url, method, headers, data, timeout, max_bytes, user_agent, follow_redirects, range_bytes)
    resp.attempts = attempt
    if resp.status and resp.status >= 500:
        FAILED[url] = FAILED.get(url, 0) + 1
    return resp


def _fetch_once(url, method, headers, data, timeout, max_bytes, user_agent, follow_redirects, range_bytes) -> Response:
    hdrs = {"User-Agent": user_agent or USER_AGENT, "Accept": "*/*", "Accept-Encoding": "gzip"}
    if range_bytes:
        hdrs["Range"] = f"bytes=0-{range_bytes - 1}"
    hdrs.update(headers or {})
    try:
        req = urllib.request.Request(ascii_url(url), data=data, method=method, headers=hdrs)
    except ValueError as e:  # "/sitemap.xml" or "http://[shortcode]"
        return Response(url=url, error=f"not a web address: {e}")
    rec = _RecordingRedirect()
    handlers = [urllib.request.HTTPSHandler(context=_ssl_context()), rec]
    if not follow_redirects:
        class _NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        handlers = [urllib.request.HTTPSHandler(context=_ssl_context()), _NoRedirect()]
    opener = urllib.request.build_opener(*handlers)
    resp = Response(url=url)
    if time_left() <= 0:
        resp.error = OUT_OF_TIME
        return resp
    timeout = min(timeout, max(1.0, time_left()))
    t0 = time.monotonic()
    try:
        with opener.open(req, timeout=timeout) as r:
            resp.status = r.status
            resp.final_url = plain_port(r.geturl())
            resp.headers = joined_headers(r.headers)
            body, stop = b"", t0 + 3 * timeout  # a server that sends a few bytes at a time never trips the timeout itself
            while len(body) <= max_bytes and (piece := r.read1(min(262144, max_bytes + 1 - len(body)))):
                body += piece
                if time.monotonic() > stop or time_left() <= 0:
                    raise TimeoutError("timed out: the answer came too slowly to read it all")
    except urllib.error.HTTPError as e:
        resp.status = e.code
        resp.final_url = plain_port(e.geturl() or url)
        resp.headers = joined_headers(e.headers or {})
        try:
            body = e.read(max_bytes + 1)
        except Exception:
            body = b""
    except Exception as e:  # network, DNS, TLS, timeout
        resp.error = OUT_OF_TIME if time_left() <= 0 else f"{type(e).__name__}: {e}"
        resp.elapsed_ms = int((time.monotonic() - t0) * 1000)
        return resp
    resp.elapsed_ms = int((time.monotonic() - t0) * 1000)
    resp.truncated = len(body) > max_bytes
    for turn in range(2):  # a .xml.gz that the server packs once more on the way: browsers and crawlers open both
        if body[:2] != b"\x1f\x8b" and (turn or resp.headers.get("content-encoding", "").lower() != "gzip"):
            break
        try:
            # streaming + capped: a body cut at max_bytes still yields its decodable prefix,
            # and a small compressed body cannot expand without limit
            d = zlib.decompressobj(16 + zlib.MAX_WBITS)
            out = d.decompress(body[:max_bytes], max_bytes + 1)
            if len(out) > max_bytes or d.unconsumed_tail or not d.eof:
                resp.truncated = True
            body = out
        except zlib.error:
            break
    resp.body = body[:max_bytes]
    resp.redirects = rec.chain
    return resp


# --------------------------------------------------------------------------- urls

def split_url(url: str) -> urllib.parse.SplitResult:
    """urlsplit that never raises: an address nobody can read (http://[shop]) has no scheme and no host."""
    try:
        return urllib.parse.urlsplit(url)
    except ValueError:
        return urllib.parse.SplitResult("", "", "", "", "")


def join_url(base: str, url: str) -> str:
    """urljoin that never raises: "" for an address nobody can read. Line breaks and tabs inside an address are dropped, as browsers do."""
    url = re.sub(r"[\t\r\n]", "", url)
    try:
        return urllib.parse.urljoin(base, url)
    except ValueError:
        return ""


def plain_port(url: str) -> str:
    """https://a.com:443/ is https://a.com/."""
    return re.sub(r"^(https://[^/?#]+):443(?=[/?#]|$)|^(http://[^/?#]+):80(?=[/?#]|$)", lambda m: m.group(1) or m.group(2), url or "", flags=re.I)


def normalize_url(url: str, base: str | None = None) -> str | None:
    if base:
        url = join_url(base, url)
    p = split_url(plain_port(url.strip()))
    if p.scheme not in ("http", "https") or not p.netloc:
        return None
    path = p.path or "/"
    return urllib.parse.urlunsplit((p.scheme.lower(), p.netloc.lower(), path, p.query, ""))


def site_key(host: str) -> str:
    host = host.lower()
    return host[4:] if host.startswith("www.") else host


def same_site(url: str, root: str) -> bool:
    return site_key(split_url(url).netloc) == site_key(split_url(root).netloc)


def family(host: str) -> str:
    """example.co.uk for shop.example.co.uk: the part of a host name that was registered."""
    parts = host.lower().split(".")
    return ".".join(parts[-3 if len(parts) > 2 and parts[-2] in ("co", "com", "org", "net", "gov", "ac", "edu") else -2:])


def is_preview(p, url: str) -> bool:
    """A copy on this computer whose pages name the real site as their address: other hosts in the markup are then no fault."""
    if not re.search(r"^(?:localhost|127\.|\[?::1)|\.(?:localhost|test|local)$", split_url(url).hostname or ""):
        return False
    named = [l.get("href", "") for l in p.link_rel("canonical")] + [p.meta("og:url") or ""]
    return not any(split_url(x).netloc == split_url(url).netloc for x in named if x)


def path_of(url: str) -> str:
    p = split_url(url)
    return (p.path or "/") + (("?" + p.query) if p.query else "")


# --------------------------------------------------------------------------- html

# parts of a shop's or site's frame that wait outside the page: they say "your cart is empty" on every page
_DRAWER = re.compile(r"^#?(?:[\w-]*[-_])?(?:(?:mini|side|ajax|slide)-?(?:cart|basket|bag)|(?:cart|basket|bag|search|menu|account)[-_]?(?:drawer|modal|popup|overlay|flyout|dropdown|panel|sidebar)|predictive-?search[\w-]*|off-?canvas[\w-]*)$", re.I)
_SKIP_TEXT = {"script", "style", "noscript", "template", "svg", "math", "iframe", "canvas"}
# elements allowed in <head>; any other start tag means the (optional) </head> was omitted
_HEAD_TAGS = {"head", "title", "meta", "link", "style", "script", "base", "noscript", "template"}
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


def _from_srcset(srcset: str) -> str:
    """The file a common screen takes from a srcset: the widest up to 1,600 pixels, or the one for 1x."""
    found = [(m.group(1), float(m.group(2)), m.group(3)) for m in re.finditer(r"(\S+)\s+(\d+(?:\.\d+)?)([wx])\s*(?:,|$)", srcset or "")]
    if not found:
        return (srcset or "").split(",")[0].strip().split(" ")[0]
    fit = [x for x in found if x[2] == "w" and x[1] <= 1600]
    return (max(fit, key=lambda x: x[1]) if fit else min(found, key=lambda x: x[1]))[0]


_SCREEN_READER = re.compile(r"sr-only|visually-?hidden|screen-?reader|skip|a11y|assistive", re.I)


def hiding_trick(css: str) -> str:
    """The way a CSS declaration block hides text from people while leaving it on the page, or "". display:none and
    visibility:hidden are not counted: menus, tabs and dialogs use them."""
    d = {k.strip().lower(): v.replace("!important", "").strip().lower() for k, _, v in (x.partition(":") for x in css.split(";")) if v}
    if re.fullmatch(r"0(px|em|rem|%|pt)?", d.get("font-size", "")):
        return "font size 0"
    if re.fullmatch(r"0?\.?0+", d.get("opacity", "")) and "transition" not in css and "animation" not in css:
        return "opacity 0"
    if any(re.match(r"-\d{3,}(\.\d+)?(px|em|rem|%)?$", d.get(k, "")) and abs(float(re.match(r"-\d+", d[k]).group(0))) >= 500
           for k in ("left", "top", "right", "text-indent", "margin-left")):
        return "moved off-screen"
    white = {"white": "#fff", "#ffffff": "#fff", "rgb(255,255,255)": "#fff", "black": "#000", "#000000": "#000"}
    fg = d.get("color", "").replace(" ", "")
    bg = (d.get("background-color") or d.get("background", "")).replace(" ", "")
    if fg and fg not in ("inherit", "initial", "unset", "revert", "transparent", "currentcolor", "none") and white.get(fg, fg) == white.get(bg, bg):
        return "text in the background colour"
    return ""


def covers_screen(css: str) -> bool:
    """A fixed box over the whole window that is visible from the start."""
    d = {k.strip().lower(): v.replace("!important", "").strip().lower() for k, _, v in (x.partition(":") for x in css.split(";")) if v}
    if d.get("position") != "fixed" or d.get("display") == "none" or d.get("visibility") == "hidden" or d.get("pointer-events") == "none":
        return False
    if d.get("z-index", "").startswith("-") or re.fullmatch(r"0?\.?0+", d.get("opacity", "1")) or "translate" in d.get("transform", ""):
        return False
    zero, full = re.compile(r"0(px|%)?"), re.compile(r"100(%|vw|vh|dvh|svh)")
    if zero.fullmatch(d.get("inset", "")):
        return True
    wide = full.fullmatch(d.get("width", "")) or (zero.fullmatch(d.get("left", "")) and zero.fullmatch(d.get("right", "")))
    high = full.fullmatch(d.get("height", "")) or (zero.fullmatch(d.get("top", "")) and zero.fullmatch(d.get("bottom", "")))
    return bool(wide and high)


_REACH = re.compile(r"^(tel|sms|mailto):|/cdn-cgi/l/email-protection|//(wa\.me|api\.whatsapp\.com|t\.me|m\.me|line\.me|calendly\.com|cal\.com|forms\.gle|docs\.google\.com/forms|[\w-]*\.?typeform\.com)", re.I)


def fixed_width(body: str) -> int:
    """The width in px (500 and more) that a declaration block insists on, however narrow the screen; else 0."""
    d = {k.strip().lower(): v.replace("!important", "").strip().lower() for k, _, v in (x.partition(":") for x in body.split(";")) if v}
    px = lambda k: int(m.group(1)) if (m := re.fullmatch(r"(\d+)(?:\.\d+)?px", d.get(k, ""))) else 0  # noqa: E731
    if px("min-width") >= 500:
        return px("min-width")
    return px("width") if px("width") >= 500 and (d.get("max-width", "none") in ("none", "initial", "unset") or px("max-width") >= 500) else 0


def wide_rules(css: str) -> tuple[dict, set, set]:
    """From a stylesheet: {class, id or tag: fixed width}, names whose width gives way (max-width, a phone rule), names that hold wide things inside (they scroll)."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    block = r"@(?:media|supports|container|layer|(?:-\w+-)?keyframes)[^{;]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}"
    last = lambda s: (re.split(r"[\s>+~]+(?![^(]*\))", s.strip()) or [""])[-1]  # noqa: E731
    names = lambda s: [n.lstrip(".") for n in re.findall(r"[.#][\w-]+", last(s))] or re.findall(r"^[a-z][\w-]*", last(s))  # noqa: E731
    wide, gives_way, holds = {}, set(), set()
    for m in re.findall(block, css):
        for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", m.partition("{")[2]):
            for s in sel.split(","):
                gives_way.update(names(s) if re.search(r"width|display", body) else [])
                holds.update(names(s) if "overflow" in body else [])
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", re.sub(block, "", css)):
        px = fixed_width(body)
        for s in sel.split(","):
            if re.search(r"overflow(?:-x)?\s*:\s*(?:auto|scroll|hidden|clip)|position\s*:\s*(?:absolute|fixed)|display\s*:\s*none", body):
                holds.update(names(s))
            if re.search(r"max-width\s*:\s*(?:\d{1,2}(?:\.\d+)?|100)(?:%|vw)", body):
                gives_way.update(names(s))
            elif px and not re.search(r":(?:before|after|hover)", s):
                for n in names(s):
                    wide[n] = max(px, wide.get(n, 0))
    return wide, gives_way, holds


class PageParser(HTMLParser):
    """Collects the SEO-relevant parts of an HTML document in one pass."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lang = ""
        self.title = None
        self._in_title = False
        self._second_title = False
        self.metas = []          # list of dicts of attrs
        self.links = []          # <link> attrs
        self.anchors = []        # href values from <a>
        self.anchor_info = []    # {href, rel, hidden, folded} for each <a href>
        self.hidden_text = []    # (how, text) hidden from people with a CSS trick
        self.main_parts = []     # visible text outside header, nav, footer and aside
        self.prose_parts = []    # main_parts without code samples
        self._open = []          # open elements: (tag, trick, display:none, page furniture)
        self.noscript_refresh = ""
        self._tally = {}         # how many of each tag are open, so nobody has to search that list
        self._css = {}           # class or id -> trick, from <style> blocks
        self._own = {"font size 0": set(), "text in the background colour": set()}  # names and tags that set their own size or colour
        self._boxes = {}         # class or id -> covers the whole screen, from <style> blocks
        self._outside = {}       # class or id -> all its declarations, from stylesheet files
        self._hiding = set()     # (names an element must have, names it must not have) for the rules there that hide it
        self.videos_seen = 0
        self.first_image = None  # the first picture of the main text: {src, lazy, width, words before it}
        self.css_images = []     # pictures set as background in a style attribute
        self.overlays = []       # text of boxes that cover the whole screen on load
        self._overlay = None     # depth of the open box
        self._shut = None        # depth of an open box marked aria-hidden: a panel that waits for a click
        self.script_links = []   # (text, address in the script) for things that act as links without an href
        self._script_link = None
        self._link = None        # the open <a href>, while its text is collected
        self.resources = []      # <script src> and stylesheets
        self.script_files = []
        self.image_urls = []
        self.image_alts = []     # the alt text of each of them
        self.image_choices = {}  # src -> the file a browser takes instead, from srcset or <picture>
        self._sources = None  # inside <picture>: the first file it offers for every screen
        self._in_style = False
        self.reach = False       # a phone, email or messaging link, or a form to write in
        self.iframes = []        # src (or lazy-load data-src) of <iframe>
        self.address_blocks = []  # text of each <address>
        self._address_buf = None
        self.has_address_microdata = False
        self.item_types = set()  # microdata: the last part of each itemtype
        self.jsonld_raw = []
        self._in_jsonld = False
        self._jsonld_buf = []
        self.headings = []       # (level, text)
        self._heading = None
        self._heading_buf = []
        self.text_parts = []
        self._skip_depth = 0
        self.source = ""         # the HTML itself, when it holds microdata or RDFa
        self.insecure = []       # http:// scripts, styles, frames, media and forms
        self.no_picture = 0      # <picture> without an <img> that has an address
        self._picture = None
        self.buttons = []        # texts of buttons
        self._button = None
        self._comments = None    # depth of an open box that holds visitors' comments
        self.html_comments = []  # <!-- … -->
        self.comment_parts = []  # text of the visitors' comments
        self.ids = set()
        self.head_scripts = []   # <script src> in the head without async or defer
        self.too_wide = []       # (tag, px) for boxes that are wider than a phone whatever the screen
        self._wide, self._gives_way, self._holds = {}, set(), set()
        self._held = None        # depth of an open box that scrolls or hides what is too wide
        self._in_head = False
        self.head_ended_by = ""  # a tag that isn't allowed in <head>: browsers and Google end the head there
        self.lost_in_body = []   # metadata that came after it
        self._head_open = False
        self.inline_scripts = []
        self.titles = 0          # <title> elements outside <svg>
        self.title_texts = []
        self.fields = 0          # boxes to fill in, outside header and footer
        self.canonical_in_body = self.hreflang_in_body = False
        self.lazy_images = []    # data-src of images without src
        self.alts = []
        self.nosnippet_on = []   # (tag, id) with data-nosnippet
        self._quiet, self.quiet_words = None, 0  # depth of an open box with data-nosnippet; words of the main text inside such boxes
        self._tongues, self.main_langs = [], []  # (depth, lang) of open boxes with a lang of their own; that lang for each of main_parts
        self.has_time = False    # any <time> element
        self.times = []          # <time datetime> between the h1 and the first h2
        self._in_script = False
        self._foreign_depth = 0  # inside <svg>/<math>: their <title> is not the document title
        self.title_in_body = False
        self.images = 0
        self.images_no_alt = 0
        self.scripts = 0
        self.has_noscript_warning = False
        self._in_noscript = False
        self.root_containers = []  # ids of typical SPA mount points

    def _note_own(self, selectors: str, body: str) -> None:
        """Remember which class names, ids and tags get a visible font size or a colour of their own."""
        size = re.search(r"(?:^|[;\s])font(?:-size)?\s*:\s*([^;]+)", body)
        kinds = [k for k, hit in (("font size 0", size and not re.match(r"0(?:px|em|rem|%|pt)?\s*(?:!|$)", size.group(1))),
                                  ("text in the background colour", re.search(r"(?:^|[;\s])color\s*:", body) and hiding_trick(body) != "text in the background colour")) if hit]
        for sel in selectors.split(",") if kinds else []:
            last = (re.split(r"[\s>+~]+(?![^(]*\))", sel.strip()) or [""])[-1]
            found = [n.lstrip(".#") for n in re.findall(r"[.#][\w-]+", last)] or re.findall(r"^\w+", last)
            for k in kinds:
                self._own[k].update(found)

    def add_stylesheet(self, css: str) -> None:
        """Rules from a stylesheet file. Only what stands outside @media and the like counts."""
        self._note_widths(css)
        css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
        css = re.sub(r"@(?:media|supports|container|layer|(?:-\w+-)?keyframes)[^{;]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}", "", css)
        for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
            self._note_own(sel, body)
            hides = re.search(r"display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0(?![.\d]*[1-9])|pointer-events\s*:\s*none|translate", body)
            for s in sel.split(","):
                m = re.fullmatch(r"\s*(?:\w+)?([.#][\w-]+)\s*", s)
                if m:
                    name = m.group(1).lstrip(".")
                    self._outside[name] = self._outside.get(name, "") + ";" + body
                    if hiding_trick(body) == "text in the background colour":
                        self._css[name] = "text in the background colour"
                last = (re.split(r"[\s>+~]+(?![^(]*\))", s.strip()) or [""])[-1]
                if hides and "hidden" not in "".join(re.findall(r"\[[^\]]*\]", last)):  # [hidden], [aria-hidden]: read from the element itself
                    names = lambda x: frozenset(n.lstrip(".") for n in re.findall(r"[.#][\w-]+", x))  # noqa: E731
                    without = "".join(re.findall(r":not\([^)]*\)", last))
                    self._hiding.add((names(re.sub(r":not\([^)]*\)", "", last)), names(without)))

    def _note_widths(self, css: str) -> None:
        wide, gives_way, holds = wide_rules(css)
        self._wide.update(wide)
        self._gives_way |= gives_way
        self._holds |= holds

    def _width_of(self, tag: str, names: list, a: dict) -> int:
        """The px a box is fixed at, or 0. Tables, boxes with min-width or a style of their own, and boxes that wrap the page: others may shrink inside a flex row."""
        style = a.get("style", "")
        if tag not in ("table", "div", "main", "section", "article", "form", "pre", "header", "footer") or "max-width" in style and not fixed_width(style) or ({*names} if any(n in self._wide for n in names) else {tag, *names}) & self._gives_way:
            return 0
        own = fixed_width(style) or (int(a["width"]) if tag == "table" and a.get("width", "").isdigit() and int(a["width"]) >= 500 else 0)
        if own or tag != "table" and not any(re.search(r"wrap|container|page|content|main|site", n, re.I) for n in names):
            return own
        return max((self._wide.get(n.lstrip("."), 0) for n in ([tag] if tag == "table" else []) + names), default=0)

    def _popup_css(self, names: list, a: dict) -> str:
        """Declarations of a box that stylesheet files show from the start, if it looks like a popup; else ''."""
        if not (a.get("role") == "dialog" or a.get("aria-modal") == "true" or any(re.search(r"pop-?up|modal|overlay|newsletter|interstitial|lightbox|subscribe", n, re.I) for n in names)):
            return ""
        if a.get("aria-hidden") == "true" or "open" not in a and "dialog" == a.get("_tag") or any(must and must <= set(names) and not no & set(names) for must, no in self._hiding):
            return ""
        return ";".join(self._outside.get(n, "") for n in names)

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "head":
            self._in_head = self._head_open = True
        elif self._in_head and tag not in _HEAD_TAGS and not self._in_noscript:
            self._in_head = False
            if tag == "body":
                self._head_open = False
            else:
                self.head_ended_by = tag
        elif tag == "body":
            self._head_open = False
        elif self._head_open and self.head_ended_by and not self._foreign_depth:
            name = {"title": "title", "meta": a.get("name", "").lower(), "link": a.get("rel", "").lower()}.get(tag, "")
            if name in ("title", "description", "canonical") or name == "alternate" and a.get("hreflang"):
                self.lost_in_body.append("hreflang" if name == "alternate" else name)
        self._in_style = tag == "style"
        _, trick, folded, furniture = self._open[-1] if self._open else ("", "", False, False)
        names = a.get("class", "").split() + (["#" + a["id"]] if a.get("id") else [])
        if trick in self._own and (self._own[trick] & {tag, *(n.lstrip("#") for n in names)}
                                   or re.search(r"(?:^|;)\s*" + ("font(?:-size)?" if trick == "font size 0" else "color") + r"\s*:", a.get("style", ""), re.I)):
            trick = ""  # the box hides its own text, but this element inside it has a size or colour of its own
        if not trick and not any(_SCREEN_READER.search(n) for n in names) and a.get("aria-live") is None:
            trick = hiding_trick(a.get("style", "")) or next((self._css[n] for n in names if n in self._css), "")
        folded = folded or "hidden" in a or bool(re.search(r"display\s*:\s*none|visibility\s*:\s*hidden", a.get("style", ""), re.I))
        folded = folded or tag == "dialog" and "open" not in a
        furniture = furniture or tag in ("header", "nav", "footer", "aside", "dialog") or a.get("role") in ("dialog", "alertdialog", "listbox", "menu", "banner", "contentinfo", "navigation") \
            or tag not in ("body", "main", "article") and any(_DRAWER.search(n) for n in names)
        if a.get("id"):
            self.ids.add(a["id"])
        if tag not in _VOID:
            self._open.append((tag, trick, folded, furniture))
            self._tally[tag] = self._tally.get(tag, 0) + 1
            firm = any(n in self._wide for n in names)  # a class of its own overrules what the tag has
            if self._held is None and (folded or trick or ({*names} if firm else {tag, *names}) & self._holds or re.search(r"overflow(?:-x)?\s*:\s*(?:auto|scroll|hidden|clip)|position\s*:\s*(?:absolute|fixed)", a.get("style", ""), re.I)):
                self._held = len(self._open)
            elif self._held is None and (px := self._width_of(tag, names, a)):
                self.too_wide.append((tag, px))
            css = ";".join([self._popup_css(names, {**a, "_tag": tag})] + [self._boxes.get(n, "") for n in names] + [a.get("style", "")])
            if re.search(r"background|--[\w-]+\s*:\s*url", a.get("style", "")):
                self.css_images += [m.strip("'\" ") for m in re.findall(r"url\(([^)]+)\)", a["style"])]
            if self._shut is None and a.get("aria-hidden") == "true":
                self._shut = len(self._open)
            if self._quiet is None and "data-nosnippet" in a and tag in ("span", "div", "section"):
                self._quiet = len(self._open)
            if a.get("lang") and tag not in ("html", "body"):
                self._tongues.append((len(self._open), a["lang"].lower()[:2]))
            if self._overlay is None and self._shut is None and not folded and "fixed" in css and covers_screen(css) and not re.search(
                    r"cookie|consent|gdpr|age-?(gate|check|verif)|spinner|loader|preload|backdrop|(?:^|[\s#_-])(?:nav|menu|navigation|drawer|search|cart|basket)(?=$|[\s_-])|--?(?:hidden|closed|collapsed|inactive)(?=$|\s)", " ".join(names), re.I):
                self._overlay = len(self._open)
                self.overlays.append("")
            if self._comments is None and tag not in ("body", "html", "main", "article") and any(re.fullmatch(r"#?(?:wp-)?(comments?|comments?[-_]?(list|area|body|text|content|thread|section)|repl(?:y|ies)|reply-?list|discussion|responses|thread|g(?:uest|aeste|ä?ste)-?b(?:ook|uch)[\w-]*|(forum|topic)[-_]?(posts?|repl(y|ies)))", n, re.I) for n in names):
                self._comments = len(self._open)
        if tag == "button" or a.get("role") == "button":
            self._button = [len(self._open), a.get("aria-label", "")]
        plain = {"script": "src", "iframe": "src", "video": "src", "audio": "src", "source": "src", "embed": "src", "form": "action"}.get(tag) or ("href" if tag == "link" and "stylesheet" in a.get("rel", "").lower() else "")
        if plain and a.get(plain, "").strip().lower().startswith("http://"):
            self.insecure.append((tag, a[plain].strip()))
        if tag == "source" and a.get("srcset") and (not a.get("media") or "min-width" in a["media"]) and self._sources == "":
            self._sources = a["srcset"]  # browsers take the first one that fits
        if tag == "picture":
            self._sources = ""
            self._picture = 0
        elif tag == "source" and self._picture == 0 and self._picture is not False and self._picture is not None:
            self._picture = False
        elif tag == "img" and self._picture is not None and not self._picture:
            self._picture = any(v for k, v in a.items() if "src" in k)
        if self._link is not None and tag in ("h1", "h2", "h3", "h4", "h5", "h6", "p", "div", "img", "picture", "svg", "figure", "li", "article", "section"):
            self._link["block"] = True
        act = a.get("onclick", "")
        if tag in ("a", "span", "div", "li", "td", "button", "p") and not (tag == "a" and re.match(r"(https?:|/|\.|\?|[\w-]+(\.\w+|/))", a.get("href", ""))):
            go = re.search(r"(?:location(?:\.href)?\s*=|location\.(?:assign|replace)\(|window\.open\(|navigate\w*\(|router\.push\(|\bgo\w*\()\s*['\"]([^'\"]+)", act + ";" + (a.get("href", "") if a.get("href", "").startswith("javascript:") else ""))
            if (go or a.get("data-href")) and self._script_link is None:
                self._script_link = [len(self._open), "", go.group(1) if go else a["data-href"]]
        if tag in ("textarea", "select") or tag == "input" and a.get("type", "text").lower() not in ("hidden", "submit", "button", "search", "image", "reset"):
            self.fields += not furniture and not folded
        if tag == "textarea" or (tag == "input" and a.get("type", "").lower() in ("email", "tel")) or (tag in ("a", "area", "iframe") and _REACH.search(a.get("href") or a.get("src") or a.get("data-src") or "")):
            self.reach = True
        if tag == "script" and a.get("src"):
            self.resources.append(a["src"])
            self.script_files.append(a["src"])
            if (self._in_head or not self.headings and len(" ".join(self.main_parts)) < 200) and not ("async" in a or "defer" in a or a.get("type", "").lower() not in ("", "text/javascript", "application/javascript")):
                self.head_scripts.append(a["src"])
        elif tag == "link" and "stylesheet" in a.get("rel", "").lower() and a.get("href"):
            self.resources.append(a["href"])
        elif tag == "img":
            tracker = a.get("width") in ("0", "1") or a.get("height") in ("0", "1") or self._in_noscript
            if not tracker and "{{" not in a.get("src", ""):  # counting pixels and script templates aren't pictures
                self.image_urls.append(a.get("src", ""))
                self.image_alts.append(a.get("alt", ""))
                chosen = _from_srcset(self._sources or a.get("srcset", ""))
                if chosen and a.get("src"):
                    self.image_choices[a["src"]] = chosen
                if self.first_image is None and not furniture and not folded and not self._in_head and self.headings:
                    self.first_image = {"src": a.get("src", ""), "lazy": a.get("loading", "").lower() == "lazy", "width": a.get("width", ""), "words": len(" ".join(self.main_parts).split()), "after_video": self.videos_seen > 0}
            if self._link is not None:
                self._link["text"] += " " + a.get("alt", "")
        elif tag == "svg" and self._link is not None:
            self._link["text"] += " " + a.get("aria-label", "")
        elif tag in ("video", "iframe") and not folded:
            self.videos_seen += 1
        if tag in ("svg", "math"):
            self._foreign_depth += 1
        if a.get("itemtype"):
            self.item_types |= {t.rstrip("/").rsplit("/", 1)[-1] for t in a["itemtype"].split()}
        if a.get("itemprop", "").lower() == "streetaddress":
            self.has_address_microdata = True
        if "data-nosnippet" in a:
            self.nosnippet_on.append((tag, a.get("id", "")))
        self.has_time = self.has_time or tag == "time"
        if tag == "time" and a.get("datetime") and self.headings and self.headings[-1][0] == 1:
            self.times.append(a["datetime"])
        if tag == "address":
            self._address_buf = []
        elif tag == "iframe":
            self.iframes.append(a.get("src") or a.get("data-src") or "")
        if tag == "html":
            self.lang = a.get("lang", "")
        elif tag == "title" and self.title is not None and not self._foreign_depth:
            self.titles += 1
            self._second_title = True
            self.title_texts.append("")
        elif tag == "title" and not self._foreign_depth:
            self.titles += 1
            self._in_title = True
            self.title = ""
            self.title_texts.append("")
            self.title_in_body = not self._in_head
        elif tag == "meta" and self._in_noscript and a.get("http-equiv", "").lower() == "refresh":
            self.noscript_refresh = a.get("content", "")  # only for visitors without scripts
        elif tag == "meta":
            self.metas.append(a)
        elif tag == "link":
            self.links.append(a)
            if a.get("rel", "").lower() == "canonical" and self._tally.get("body"):
                self.canonical_in_body = True
            if "alternate" in a.get("rel", "").lower() and a.get("hreflang") and self._tally.get("body"):
                self.hreflang_in_body = True
        elif tag == "a" and a.get("href"):
            self.anchors.append(a["href"])
            self.anchor_info.append({"href": a["href"], "rel": a.get("rel", ""), "hidden": trick, "folded": folded, "furniture": furniture or "dialog" in names or a.get("role") == "menuitem", "comment": self._comments is not None,
                                     "text": a.get("aria-label") or a.get("title") or ("(labelled)" if a.get("aria-labelledby") else "")})
            self._link = self.anchor_info[-1]

        elif tag == "img":
            self.images += 1
            self.alts.append(a.get("alt", ""))
            later = next((v for k, v in a.items() if k in ("data-src", "data-lazy-src", "data-lazy", "data-original", "data-srcset") and v), "")
            if later and not self._in_noscript and not a.get("srcset") and a.get("src", "").split(",")[0] in ("", "#", "about:blank"):
                self.lazy_images.append(later)
            if "alt" not in a and not tracker:
                self.images_no_alt += 1
        elif tag == "script":
            self.scripts += 1
            self._in_script = not a.get("src") and a.get("type", "").lower() in ("", "text/javascript", "module", "application/javascript")
            if "ld+json" in a.get("type", "").lower():
                self._in_jsonld = True
                self._jsonld_buf = []
        elif tag in ("h1", "h2", "h3"):
            self._heading = int(tag[1])
            self._heading_buf = []
        elif tag == "noscript":
            self._in_noscript = True
        if tag in ("div", "main", "app-root") and a.get("id") in ("root", "app", "__next", "__nuxt", "svelte", "___gatsby") or tag == "app-root":
            self.root_containers.append(a.get("id") or tag)
        if tag in _SKIP_TEXT and tag not in _VOID:
            self._skip_depth += 1

    def handle_endtag(self, tag):
        self._in_style = False
        for i in range(len(self._open) - 1, -1, -1) if self._tally.get(tag) else ():
            if self._open[i][0] == tag:
                for o in self._open[i:]:
                    self._tally[o[0]] -= 1
                del self._open[i:]
                break
        if self._shut is not None and len(self._open) < self._shut:
            self._shut = None
        if self._quiet is not None and len(self._open) < self._quiet:
            self._quiet = None
        while self._tongues and len(self._open) < self._tongues[-1][0]:
            self._tongues.pop()
        if self._overlay is not None and len(self._open) < self._overlay:
            self._overlay = None
        if self._comments is not None and len(self._open) < self._comments:
            self._comments = None
        if self._held is not None and len(self._open) < self._held:
            self._held = None
        if self._button is not None and len(self._open) < self._button[0]:
            self.buttons.append(" ".join(self._button[1].split()))
            self._button = None
        if tag == "picture":
            self._sources = None
            self.no_picture += self._picture is False and not self._in_noscript
            self._picture = None
        if self._script_link is not None and len(self._open) < self._script_link[0]:
            self.script_links.append((" ".join(self._script_link[1].split()), self._script_link[2]))
            self._script_link = None
        if tag == "a" and self._link is not None:
            self._link["text"] = " ".join(self._link["text"].split())
            self._link = None
        if tag == "head":
            self._in_head = self._head_open = False
        if tag == "script":
            self._in_script = False
        if tag in ("svg", "math") and self._foreign_depth:
            self._foreign_depth -= 1
        if tag == "title":
            self._in_title = self._second_title = False
        elif tag == "script" and self._in_jsonld:
            self.jsonld_raw.append("".join(self._jsonld_buf))
            self._in_jsonld = False
        elif tag in ("h1", "h2", "h3") and self._heading:
            self.headings.append((self._heading, " ".join("".join(self._heading_buf).split())))
            self._heading = None
        elif tag == "noscript":
            self._in_noscript = False
        elif tag == "address" and self._address_buf is not None:
            self.address_blocks.append(" ".join(" ".join(self._address_buf).split()))
            self._address_buf = None
        if tag in _SKIP_TEXT and tag not in _VOID and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data):
        if self._in_style:
            self._note_widths(data)
            for sel, css in re.findall(r"([^{}]+)\{([^{}]*)\}", data):
                how, box = hiding_trick(css), "fixed" in css
                self._note_own(sel, css)
                for s in sel.split(",") if how or box else []:
                    m = re.fullmatch(r"\s*(?:\w+)?([.#][\w-]+)\s*", s)
                    if m and how and not _SCREEN_READER.search(m.group(1)):
                        self._css[m.group(1).lstrip(".")] = how
                    if m and box:
                        self._boxes[m.group(1).lstrip(".")] = css
        if self._in_title:
            self.title += data
        if self._in_title or self._second_title:
            self.title_texts[-1] += data
        if self._in_jsonld:
            self._jsonld_buf.append(data)
            return
        if self._in_script and len(data) < 200_000:
            self.inline_scripts.append(data)
        if self._in_noscript and re.search(r"enable javascript|requires javascript|need to enable", data, re.I):
            self.has_noscript_warning = True
        if self._heading:
            self._heading_buf.append(data)
        if self._skip_depth == 0 and not self._in_head:
            self.text_parts.append(data)
            if self._link is not None:
                self._link["text"] += " " + data
            if self._script_link is not None:
                self._script_link[1] += " " + data
            if self._button is not None:
                self._button[1] += " " + data
            if self._overlay is not None:
                self.overlays[-1] = (self.overlays[-1] + " " + " ".join(data.split())).strip()
            _, trick, folded, furniture = self._open[-1] if self._open else ("", "", False, False)
            part = " ".join(data.split())
            if part and trick and not (trick == "opacity 0" and (furniture or folded or self._shut is not None)):  # a closed menu is no hidden text
                self.hidden_text.append((trick, part))
            if part and self._comments is not None:
                self.comment_parts.append(part)
            if part and not furniture:
                self.main_parts.append(part)
                self.main_langs.append(self._tongues[-1][1] if self._tongues else "")
                if self._quiet is not None:
                    self.quiet_words += len(part.split())
                if not any(self._tally.get(t) for t in ("pre", "code", "kbd", "samp", "table")):
                    self.prose_parts.append(part)
            if self._address_buf is not None:
                self._address_buf.append(data)

    def handle_comment(self, data):
        if len(data) < 5000:
            self.html_comments.append(data)

    # convenience accessors -------------------------------------------------
    def meta(self, key: str) -> str | None:
        key = key.lower()
        for m in self.metas:
            if m.get("name", "").lower() == key or m.get("property", "").lower() == key:
                return m.get("content", "").strip()
        return None

    def meta_all(self, key: str) -> list[str]:
        key = key.lower()
        return [m.get("content", "").strip() for m in self.metas
                if m.get("name", "").lower() == key or m.get("property", "").lower() == key]

    def link_rel(self, rel: str) -> list:
        rel = rel.lower()
        return [l for l in self.links if rel in l.get("rel", "").lower().split()]

    def visible_text(self) -> str:
        return " ".join(" ".join(self.text_parts).split())

    def jsonld(self) -> tuple[list, list]:
        """Return (objects, errors). Flattens @graph and lists."""
        objs, errs = [], []
        for raw in self.jsonld_raw:
            try:
                data = json.loads(raw)
            except json.JSONDecodeError as e:
                errs.append(str(e))
                continue
            stack = data if isinstance(data, list) else [data]
            while stack:
                item = stack.pop(0)
                if isinstance(item, dict):
                    if "@graph" in item and isinstance(item["@graph"], list):
                        stack.extend(item["@graph"])
                    objs.append(item)
                elif isinstance(item, list):
                    stack.extend(item)
        return objs, errs


def parse_html(html: str, stylesheets: list | tuple = ()) -> PageParser:
    """Never raises. If a page can't be read to its end, .stumbled holds the reason: what was read then says nothing about the page."""
    for text in (html, re.sub(r"<!\[(?!CDATA)[^>]*>", "", html)):  # Python's own reader stops at some old Internet Explorer marks
        p = PageParser()
        for css in stylesheets:
            p.add_stylesheet(css)
        p.source = text if "schema.org" in text and re.search(r"\bitemscope\b|\btypeof=", text) else ""
        try:
            p.html = text
            p.feed(text)
            p.close()
            p.stumbled = None
            break
        except Exception as e:  # noqa: BLE001
            p.stumbled = e
    return p


_WALL_TITLE = re.compile(r"\W*(radware page|just a moment|attention required.{0,3} ?\|? ?cloudflare|access denied|pardon our interruption|access to this page has been denied|robot or human|"
                         r"are you (a )?(human|robot)|human verification|bot verification|security check(point)?|verifying (that )?you are human|one moment, please|ddos-guard|client challenge|"
                         r"checking your browser.{0,40}|vercel security checkpoint)\W*", re.I)
_WALL_CODE = ("_incapsula_resource", "_cf_chl_opt", "captcha-delivery.com", "px-captcha", "/_sec/cp_challenge", "awswafcookiedomainlist", "/_fs-ch-")


_ASSETS: dict = {}


def asset(url: str, most: int = 400_000) -> str:
    """A stylesheet or script of the site, read once per run; '' when it is missing or very large."""
    if url not in _ASSETS:
        r = fetch(url, timeout=8, retries=0, max_bytes=400_000) if len(_ASSETS) < 80 else None
        _ASSETS[url] = r.text() if r and r.ok and len(r.body) < 400_000 and "html" not in r.headers.get("content-type", "").lower() else ""
    return _ASSETS[url] if len(_ASSETS[url]) < most else ""


def stylesheets_of(html: str, url: str) -> list[str]:
    """The site's own stylesheet files that a page loads (the first four)."""
    found = [m.group(0) for m in re.finditer(r"<link\b[^>]*>", html[:200_000], re.I) if re.search(r"rel\s*=\s*[\"']?[^\"'>]*stylesheet", m.group(0), re.I)]
    hrefs = [m.group(1) for t in found if (m := re.search(r"href\s*=\s*[\"']?([^\"'\s>]+)", t, re.I)) and not re.search(r"media\s*=\s*[\"']?print", t, re.I)]
    full = [normalize_url(unescape(h), url) for h in hrefs]
    return [asset(u) for u in [u for u in full if u and same_site(u, url)][:4]]


def bot_wall(html: str, page: PageParser) -> str | None:
    """What a page of the site's bot protection calls itself, when it came instead of the page asked for."""
    title = (page.title or "").strip()
    if len(page.visible_text().split()) > 150:
        return None
    low = html[:200_000].lower()
    # protected sites load the same scripts on ordinary pages, so without the title it must also be nearly empty
    bare = len(page.visible_text().split()) < 40 and len(page.anchors) < 5
    if _WALL_TITLE.fullmatch(title) or bare and any(mark in low for mark in _WALL_CODE):
        return title or "a page without a title"
    return None


class _Letters(dict):
    """Letters, their marks and digits stay, everything else becomes a space. Each character is looked up once."""

    def __missing__(self, o: int) -> int:
        c = chr(o)
        self[o] = o if c in "'’" or unicodedata.category(c)[0] in "LMN" else 32
        return self[o]


_LETTERS = _Letters()


def words(text: str) -> list[str]:
    """Lower-case words. Keeps vowel signs (\\w drops them, which cuts Hindi or Tamil words into pieces)."""
    return [w for w in (x.strip("'’") for x in text.lower().translate(_LETTERS).split()) if w]


def repeated_title_words(title: str, times: int) -> list[str]:
    """Words of 4+ letters used at least `times` in a title (plural s ignored). Google: no reason to repeat words in a title."""
    seen: dict[str, int] = {}
    for w in (x for x in words(title) if len(x) > 3 and not x.isdigit()):
        w = w[:-1] if w.endswith("s") and not w.endswith("ss") else w
        seen[w] = seen.get(w, 0) + 1
    return [w for w, n in seen.items() if n >= times and w not in ("with", "your", "from", "that", "this")]


def jsonld_types(objs: list) -> list:
    types = []
    for o in objs:
        t = o.get("@type")
        if isinstance(t, list):
            types.extend(str(x) for x in t)
        elif t:
            types.append(str(t))
    return sorted(set(types))


# --------------------------------------------------------------------------- images

def see_through(data: bytes) -> float | None:
    """The share of a PNG's pixels that are not solid (alpha 250 or less). None: no alpha, or a kind that isn't read here."""
    try:
        if data[:8] != b"\x89PNG\r\n\x1a\n" or data[24] != 8 or data[28] or data[25] not in (3, 4, 6):
            return None
        w, h, kind = int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big"), data[25]
        if w * h > 1_000_000:  # plain Python: larger ones would take seconds
            return None
        at, raw, clear = 8, b"", b""
        while at < len(data) - 8:
            n, name = int.from_bytes(data[at:at + 4], "big"), data[at + 4:at + 8]
            raw += data[at + 8:at + 8 + n] if name == b"IDAT" else b""
            clear = data[at + 8:at + 8 + n] if name == b"tRNS" else clear
            at += n + 12
        if kind == 3 and not clear:
            return None
        flat, bpp = zlib.decompress(raw), {3: 1, 4: 2, 6: 4}[kind]
        wide, before, thin = w * bpp, bytearray(w * bpp), 0
        for y in range(h):
            how, row = flat[y * (wide + 1)], bytearray(flat[y * (wide + 1) + 1:(y + 1) * (wide + 1)])
            for i in range(wide) if how else ():
                a, b, c = row[i - bpp] if i >= bpp else 0, before[i], before[i - bpp] if i >= bpp else 0
                near = min((abs(b - c), 0, a), (abs(a - c), 1, b), (abs(a + b - 2 * c), 2, c))[2] if how == 4 else 0
                row[i] = (row[i] + (a if how == 1 else b if how == 2 else (a + b) // 2 if how == 3 else near)) & 255
            before = row
            thin += sum(1 for x in row if x < len(clear) and clear[x] <= 250) if kind == 3 else sum(1 for x in row[bpp - 1::bpp] if x <= 250)
        return thin / (w * h)
    except Exception:
        return None


def image_size(data: bytes):
    """Return (width, height, format) from the first bytes of PNG/JPEG/GIF/WebP/ICO, else (None, None, None)."""
    try:
        if data[:4] == b"\0\0\1\0" and data[4] and len(data) >= 6 + 16 * data[4]:  # an icon holds several sizes: take the largest
            w, h = max((data[6 + 16 * i] or 256, data[7 + 16 * i] or 256) for i in range(data[4]))
            return w, h, "ico"
        if data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
            return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big"), "png"
        if data[:6] in (b"GIF87a", b"GIF89a"):
            return int.from_bytes(data[6:8], "little"), int.from_bytes(data[8:10], "little"), "gif"
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            chunk = data[12:16]
            if chunk == b"VP8X":
                return 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little"), "webp"
            if chunk == b"VP8 ":
                return int.from_bytes(data[26:28], "little") & 0x3FFF, int.from_bytes(data[28:30], "little") & 0x3FFF, "webp"
            if chunk == b"VP8L":
                b = data[21:25]
                w = 1 + (((b[1] & 0x3F) << 8) | b[0])
                h = 1 + (((b[3] & 0xF) << 10) | (b[2] << 2) | ((b[1] & 0xC0) >> 6))
                return w, h, "webp"
        if data[:2] == b"\xff\xd8":
            i = 2
            while i < len(data) - 9:
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h = int.from_bytes(data[i + 5:i + 7], "big")
                    w = int.from_bytes(data[i + 7:i + 9], "big")
                    return w, h, "jpeg"
                seg_len = int.from_bytes(data[i + 2:i + 4], "big")
                i += 2 + seg_len
    except Exception:
        pass
    return None, None, None
