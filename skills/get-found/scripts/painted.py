"""What a page looks like and loads in the browser: sizes, late pictures, bars, files. Used by rendered.py, which opens the pages.

Nearly all of it is a hint: one visit from this computer, on a phone screen, without a click.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from _common import normalize_url, path_of, same_site, site_key, split_url, words

WIDTH, HEIGHT = 412, 823
# a version, a date or a hash somewhere in the address; build tools put it there by themselves
STAMPED = re.compile(r"\d|/(?:_nuxt|_next|_astro|_app|chunks)/|[_.-](?=[a-z]*[A-Z])[A-Za-z]{6,}\.(?:min\.)?\w+$|/(?=[A-Za-z_-]*[a-z])(?=[A-Za-z_-]*[A-Z]{2})[A-Za-z_-]{6,14}\.(?:min\.)?\w+$|/[A-Za-z0-9_-]{20,}/")
STATIC = {"Script", "Stylesheet", "Image", "Font"}
# runs before the page's own scripts
BEFORE = """(() => { const m = window.__gf; m.busy = 0; m.lcp = null; m.drawn = [];
const on = (type, fn) => { try { new PerformanceObserver(l => l.getEntries().forEach(fn)).observe({type, buffered: true}) } catch (e) {} };
on('longtask', e => { m.busy += Math.max(0, e.duration - 50) });
on('largest-contentful-paint', e => { const n = e.element; m.lcp = {time: e.startTime, tag: n ? n.tagName : '', src: e.url || '', lazy: !!(n && n.loading === 'lazy' && n.getAttribute('loading'))} });
try { const f = CanvasRenderingContext2D.prototype.fillText; CanvasRenderingContext2D.prototype.fillText = function (t) { if (m.drawn.length < 400) m.drawn.push(String(t)); return f.apply(this, arguments) } } catch (e) {} })()"""
READ = """(() => { const q = s => [...document.querySelectorAll(s)], one = e => (e.innerText || '').replace(/\\s+/g, ' ').trim(), H = innerHeight, W = document.documentElement.clientWidth, scale = Math.min(1, SCREEN / innerWidth);
const shown = e => { const s = getComputedStyle(e), r = e.getBoundingClientRect(); return s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > 0.05 && r.width > 0 && r.height > 0 };
const imgs = q('img').filter(shown).slice(0, 300).map(e => { const r = e.getBoundingClientRect(); return {src: e.currentSrc || e.src, nw: e.naturalWidth, w: Math.round(r.width), h: Math.round(r.height), top: Math.round(r.top + scrollY), lazy: e.getAttribute('loading') === 'lazy', set: !!(e.srcset || e.closest('picture')), done: e.complete, waits: !!(e.dataset.src || e.dataset.srcset || /lazy|blur|placeholder|lqip/i.test(e.className) || getComputedStyle(e).filter !== 'none')} });
const frames = q('iframe').filter(shown).filter(e => /^http/.test(e.src)).map(e => { const r = e.getBoundingClientRect(); return {src: e.src, top: Math.round(r.top + scrollY), lazy: e.getAttribute('loading') === 'lazy', w: r.width, h: r.height} });
const box = document.querySelector('main, [role=main]') || document.body; let small = 0, all = 0, tiny = '';
if (box) { const walk = document.createTreeWalker(box, 4); let n, i = 0; while ((n = walk.nextNode()) && i++ < 6000) { const t = n.data.trim(); if (t.length < 3 || !n.parentElement || !shown(n.parentElement)) continue; const s = parseFloat(getComputedStyle(n.parentElement).fontSize) * scale; all += t.length; if (s < 12) { small += t.length; if (t.length > tiny.length) tiny = t.slice(0, 60) } } }
const bars = q('body *').slice(0, 8000).filter(e => ['fixed', 'sticky'].includes(getComputedStyle(e).position) && shown(e)).map(e => { const r = e.getBoundingClientRect(); return {top: Math.max(0, r.top), bottom: Math.min(H, r.bottom), w: r.width, text: one(e).slice(0, 200), pos: getComputedStyle(e).position} }).filter(b => b.bottom - b.top > 8 && b.w > W * .6 && (b.pos === 'fixed' || b.top < 5 || b.bottom > H - 5));
const pseudo = []; for (const e of q('body *').slice(0, 6000)) for (const w of ['::before', '::after']) { const c = getComputedStyle(e, w).content; if (c && c.length > 12 && /^["']/.test(c) && /[a-zà-ÿ]{2,}[ ][a-zà-ÿ0-9]/i.test(c) && shown(e)) pseudo.push(c.slice(1, -1)) }
const size = e => parseFloat(getComputedStyle(e).fontSize), h1 = q('h1').filter(shown).filter(e => one(e) && !e.closest('dialog, [role=dialog], [role=alertdialog], [id*=cookie i], [class*=cookie i], [id*=consent i], [class*=consent i], [id*=onetrust i], [id*=privacy i]'))[0]; let rival = null;
if (h1) for (const e of q('body *').slice(0, 5000)) { const own = [...e.childNodes].filter(n => n.nodeType === 3).map(n => n.data).join(' ').trim(), n = own.split(/\\s+/).length; if (n < 3 || n > 15 || own.length < 8 || h1.contains(e) || e.closest('header, nav, footer') || !shown(e)) continue; const r = e.getBoundingClientRect(); if (r.top + scrollY < H && r.bottom > 0 && size(e) >= 1.5 * size(h1) && (!rival || size(e) > rival.size)) rival = {size: size(e), text: own.slice(0, 60), h1: size(h1)} }
const busy = 'a, button, input, select, label, summary, [role=button], [role=tab], [role=menuitem], [role=switch], [aria-expanded], [aria-haspopup]';
const fake = q('nav *, header li, [class*=menu] *').filter(e => ['SPAN', 'DIV', 'LI', 'P'].includes(e.tagName) && getComputedStyle(e).cursor === 'pointer' && e.parentElement && getComputedStyle(e.parentElement).cursor !== 'pointer' && !e.closest(busy) && !e.querySelector(busy) && shown(e) && one(e) && one(e).split(' ').length <= 5).map(one);
const far = q('h2[id], h3[id], section[id] h2').map(e => [e.id || e.closest('section').id, e.getBoundingClientRect().top + scrollY]).filter(x => x[0] && x[1] > 2 * H)[0];
const main = document.querySelector('main, [role=main]');
return JSON.stringify({imgs, frames, small, all, tiny, bars, pseudo: pseudo.slice(0, 60), rival, fake: [...new Set(fake)].slice(0, 20), far: far ? far[0] : '', links: [...new Set(q('a[href]').map(e => e.href))].slice(0, 800),
 description: (document.querySelector('meta[name=description i]') || {}).content || '', languages: q('link[rel~=alternate i][hreflang]').map(e => [e.hreflang, e.href]), films: q('video').map(e => e.currentSrc || e.src || '').slice(0, 10),
 main: main ? {text: one(main).slice(0, 200), things: main.querySelectorAll('img, picture, video, iframe, form, input, canvas, svg, object, audio, table').length} : null,
 busy: window.__gf.busy, lcp: window.__gf.lcp, drawn: window.__gf.drawn}) })()""".replace("SCREEN", str(WIDTH))
# last of all, because it touches the page: does the browser keep room for a picture before it has it?
LOOSE = """(() => { const out = []; for (const e of [...document.querySelectorAll('img')].slice(0, 150)) { const r = e.getBoundingClientRect(); if (r.height < 60 || r.width < 60 || !e.naturalWidth || e.closest('picture source[width]')) continue;
 const s = getComputedStyle(e); if (['absolute', 'fixed'].includes(s.position)) continue; const c = e.cloneNode(); for (const a of ['src', 'srcset', 'alt', 'id', 'onload', 'onerror']) c.removeAttribute(a); c.alt = ''; const box = e.parentElement, was = box.getBoundingClientRect().height; e.after(c); e.style.setProperty('display', 'none', 'important');
 const now = box.getBoundingClientRect().height, h = c.getBoundingClientRect().height; e.style.removeProperty('display'); c.remove(); if (h < 0.3 * r.height && was - now > 40) out.push(e.currentSrc || e.src) } return JSON.stringify(out) })()"""


def files_of(events: list) -> dict:
    """{address: {type, status, mime, size, keep, page}} for everything the page asked for."""
    out, ids = {}, {}
    for e in events:
        m, d = e.get("method"), e.get("params") or {}
        if m == "Network.responseReceived" and d.get("response"):
            r = d["response"]
            h = {k.lower(): v for k, v in (r.get("headers") or {}).items()}
            if r["url"].startswith("http"):
                ids[d["requestId"]] = r["url"]
                out[r["url"]] = {"type": d.get("type", ""), "status": r["status"], "mime": (r.get("mimeType") or "").lower(), "size": 0, "keep": h.get("cache-control", "") or ("expires " + h["expires"] if h.get("expires") else "")}
        elif m == "Network.loadingFinished" and d.get("requestId") in ids:
            f = out[ids[d["requestId"]]]
            f["size"] = max(f["size"], int(d.get("encodedDataLength") or 0))
    return out


def unused_preloads(events: list) -> list[str]:
    said = [(e["params"].get("entry") or {}).get("text", "") for e in events if e.get("method") == "Log.entryAdded"]
    return [m.group(1) for t in said if (m := re.search(r"The resource (\S+) was preloaded using link preload but not used", t))]


def page_rows(url: str, page: dict, d: dict, sizes: dict, asks_leave, not_found, failed) -> list[tuple]:
    """(item, severity, code, message) for one opened page. d: rendered.look()'s result with d['paint']."""
    v, out, raw = d.get("paint") or {}, [], page.get("_read") or {}
    if not v or d.get("status") != 200:
        return out
    say = lambda *x: out.append(x)  # noqa: E731
    kb = lambda u: sizes.get(u, 0) / 1024  # noqa: E731
    name = lambda u: path_of(u)[-70:] if same_site(u, url) else u[:90]  # noqa: E731
    text_words = set(words(d.get("whole", ""))) | set(words(d.get("text", "")))
    # ---------- pictures
    imgs = [i for i in v.get("imgs", []) if i["src"].startswith("http")]
    big = sorted((i for i in imgs if i["nw"] >= 5 * i["w"] and i["nw"] >= 600 and i["w"] >= 20 and kb(i["src"]) >= 100), key=lambda i: -kb(i["src"]))
    if big:
        i = big[0]
        say("page-experience", "info", "image-larger-than-shown", f"The picture {name(i['src'])} is {i['nw']} pixels wide and {kb(i['src']):.0f} KB, but a phone shows it {i['w']} pixels wide" + (f" ({len(big) - 1} more like it)" if len(big) > 1 else "")
            + ": people load many times what they see. " + ("Offer smaller files in srcset, and tell the browser the shown width in sizes" if not i["set"] else "Its srcset offers no file that fits, or sizes names too large a width: add a smaller one"))
    vague = [i for i in imgs if i["done"] and i["w"] >= 240 and 1 < i["nw"] < 0.55 * i["w"] and i["h"] >= 100 and not i.get("waits") and not re.search(r"\.svg(?:[?#]|$)", i["src"], re.I)]
    if vague:
        i = max(vague, key=lambda i: i["w"] / i["nw"])
        say("page-experience", "info", "image-blurry", f"The picture {name(i['src'])} is only {i['nw']} pixels wide, and a phone stretches it to {i['w']}" + (f" ({len(vague) - 1} more like it)" if len(vague) > 1 else "") + ": people see a blur. Google works with the phone version and asks for sharp pictures: "
            + ("offer larger files to phones in srcset too" if i["set"] else "use a file at least as wide as it is shown, better twice as wide"))
    old = sorted((u for u in {i["src"] for i in imgs} if kb(u) >= 250 and (d["files"].get(u) or {}).get("mime") in ("image/png", "image/jpeg")), key=lambda u: -kb(u))
    if old and not (big and old[0] == big[0]["src"] and len(old) == 1):
        say("page-experience", "info", "image-old-format", f"{name(old[0])} is a {'PNG' if 'png' in d['files'][old[0]]['mime'] else 'JPEG'} of {kb(old[0]):.0f} KB" + (f", and {len(old) - 1} more pictures are over 250 KB" if len(old) > 1 else "") + ": as WebP or AVIF, at the size it is shown, it would be a fraction of that")
    total = sum(kb(u) for u in {i["src"] for i in imgs})
    if total > 2500:
        say("page-experience", "info", "pictures-heavy", f"The pictures of this page weigh {total / 1024:.1f} MB together. On a phone network that takes many seconds: smaller files, WebP or AVIF, and loading=\"lazy\" on what lies further down")
    far = [i for i in imgs if i["top"] > 2.5 * HEIGHT and not i["lazy"] and i["done"] and i["nw"] > 60 and i["w"] > 60]
    if len(far) >= 5 or sum(kb(i["src"]) for i in far) >= 500 and len(far) >= 2:
        say("page-experience", "info", "images-not-lazy", f"{len(far)} pictures far down the page ({sum(kb(i['src']) for i in far):.0f} KB, e.g. {name(far[0]['src'])}) load before anybody scrolls there. Add loading=\"lazy\" to pictures below the first screen, not to those above")
    if d.get("loose"):
        say("page-experience", "info", "images-no-size", f"The browser keeps no room for {len(d['loose'])} picture{'s' if len(d['loose']) > 1 else ''} ({name(d['loose'][0])}): the text jumps down when {'each' if len(d['loose']) > 1 else 'it'} arrives. Write width=\"…\" and height=\"…\" on the <img>, with height: auto in the stylesheet")
    late = [f for f in v.get("frames", []) if f["top"] > 1.5 * HEIGHT and not f["lazy"] and f["w"] > 60 and f["h"] > 60]
    if late:
        say("page-experience", "info", "iframe-not-lazy", f"The embedded {late[0]['src'][:70]} lies {late[0]['top']} pixels down the page and loads at once, with all scripts of its own. Add loading=\"lazy\"")
    big_one = v.get("lcp") or {}
    if big_one.get("lazy") and big_one.get("tag") == "IMG":
        say("page-experience", "info", "main-image-lazy", f"The largest thing on the first screen, the picture {name(big_one['src'])}, has loading=\"lazy\": browsers fetch it late, though everybody sees it at once. Remove that, and add fetchpriority=\"high\"")
    in_html, in_tags = ((page.get("_checks") or {}).get(k) for k in ("pictures_named", "pictures_in_tags"))
    if big_one.get("tag") == "IMG" and big_one.get("src", "").startswith("http") and in_html is not None and split_url(big_one["src"]).path.rsplit("/", 1)[-1] not in in_html and split_url(big_one["src"]).path.rsplit("/", 1)[-1]:
        say("page-experience", "info", "main-image-late", f"The largest thing on the first screen, the picture {name(big_one['src'])}, stands nowhere in the HTML: a script puts it in, so the browser learns of it only once the scripts have run, and what people wait for comes last. Write it into the HTML as <img src=\"…\" fetchpriority=\"high\">, or name it in <link rel=\"preload\" as=\"image\">")
    elif big_one.get("tag") == "IMG" and big_one.get("src", "").startswith("http") and in_tags is not None and split_url(big_one["src"]).path.rsplit("/", 1)[-1] not in in_tags and split_url(big_one["src"]).path.rsplit("/", 1)[-1] and not split_url(big_one["src"]).query:
        say("page-experience", "info", "main-image-late", f"The largest thing on the first screen, the picture {name(big_one['src'])}, has no <img src> in the HTML, only its address in data for a script: the browser starts to load it only once that script has run, and what people wait for comes last. Write it into the HTML as <img src=\"…\" fetchpriority=\"high\">, or name it in <link rel=\"preload\" as=\"image\">")
    if big_one.get("time", 0) > 2500:
        say("page-experience", "info", "largest-late", f"The largest thing on the first screen" + (f" ({name(big_one['src'])})" if big_one.get("src") else "") + f" shows only after {big_one['time'] / 1000:.1f} seconds, measured here without the brakes of a phone. Google wants it within 2.5: see what stands in its way (scripts, stylesheets, a slow server, a heavy picture)")
    if 600 <= v.get("busy", 0) and d.get("task", 0) < 900:
        say("page-experience", "info", "busy-at-load", f"While the page loads, scripts keep it from answering for {v['busy'] / 1000:.1f} seconds altogether, on this computer; a phone takes several times as long. Load what isn't needed at once later, and drop scripts nobody uses")
    # ---------- text
    if v.get("all", 0) >= 300 and v["small"] >= 0.3 * v["all"]:
        say("page-experience", "info", "text-too-small", f"{100 * v['small'] // v['all']}% of the text is smaller than 12 pixels on a phone, e.g. '{v['tiny'][:50]}': people have to zoom in to read. Use 16 pixels for running text")
    css = list(dict.fromkeys(t for t in v.get("pseudo", []) if (w := words(t)) and len(w) >= 3 and sum(x in text_words for x in w) < 0.6 * len(w)))
    if sum(len(words(t)) for t in css) >= 4:
        say("ai-readable", "info", "text-in-css", f"Text that people read stands only in the stylesheet (content: '{css[0][:70]}'): Google doesn't index it, and AI crawlers never see it. Write it into the HTML")
    drawn = [w for t in v.get("drawn", []) for w in words(t) if not w.isdigit() and len(w) > 2]
    lost = list(dict.fromkeys(w for w in drawn if w not in text_words))
    if len(lost) >= 5:
        say("ai-readable", "info", "text-in-canvas", f"Words are drawn into a <canvas> and stand nowhere in the page's text ('{' '.join(lost[:8])}…'). Google can't read a drawing: write them into the HTML as well, e.g. as a table below it")
    r = v.get("rival")
    if r and not asks_leave.search(r["text"]):
        say("titles", "info", "h1-small", f"The main heading (h1) is {r['h1']:.0f} pixels high, and '{r['text']}' next to it is {r['size']:.0f}: Google may take the larger line for the page's title. Make the h1 the most striking line of the first screen")
    gone = not_found.search(d.get("title", "")) or next((m for x in d.get("h1", []) if (m := not_found.search(x))), None) or (not_found.search(d["text"][:300]) if len(words(d["text"])) < 60 else None)
    error = None if gone else next((m for x in d.get("h1", []) + [d.get("title", "")] if (m := failed.search(x))), None)
    if (gone or error) and len(words(d["text"])) < 150 and not any(i["code"] in ("soft-404-page", "soft-404-by-script") for i in page.get("issues", [])) and not re.search(re.escape((gone or error).group(0).strip()), " ".join(raw.get("lines", [])), re.I):
        say("crawlability", "warn" if gone else "info", "soft-404-page", f"Once its scripts have run, the page says '{(gone or error).group(0).strip()[:60]}', but the server answered 200: Google sees a page with nothing on it. Let the server answer 404 for this address, or take away the link to it")
    m = v.get("main")
    if m and len(words(m["text"])) < 12 and not m["things"] and not page.get("noindex") and len(words(d["text"])) >= 20 and not gone and not error:
        say("ai-readable", "warn", "main-empty", f"The main part of the page is empty, also in a browser{' (' + repr(m['text'][:50]) + ')' if m['text'] else ''}: only menu and footer are there. Google calls such a page a soft 404: fill it, or answer 404 until there is something to show")
    # ---------- bars
    bars = [b for b in v.get("bars", []) if not asks_leave.search(b["text"])]
    if bars and not d.get("cover"):
        rows = set()
        for b in bars:
            rows |= set(range(int(b["top"]), int(b["bottom"])))
        if 0.3 * HEIGHT <= len(rows) < 0.95 * HEIGHT:
            b = max(bars, key=lambda b: b["bottom"] - b["top"])
            say("page-experience", "info", "fixed-bars-large", f"Bars that stay in place cover {100 * len(rows) // HEIGHT}% of a phone's screen ('{b['text'][:60]}'): little is left to read in. Google asks for banners that take a small part: make them lower, or let them scroll away")
    # ---------- links and head
    links = {u for x in v.get("links", []) if (u := normalize_url(x)) and same_site(u, url) and split_url(u).path not in ("", "/")}
    had = {u for u in page.get("links", []) if split_url(u).path not in ("", "/")}
    new = {u for u in links if u.rstrip("/") not in {x.rstrip("/") for x in had}}
    if len(new) >= 5 and len(new) >= len(had):
        say("crawlability", "info", "links-by-script", f"{len(new)} of the page's {len(links)} links come from scripts (e.g. {path_of(sorted(new)[0])[:60]}). Google finds them only after rendering, and crawlers that run no scripts never do: put the menu and the main links into the HTML")
    lost_links = {u for u in had if u.rstrip("/") not in {x.rstrip("/") for x in links}}
    if len(lost_links) >= 3 and len(lost_links) >= 0.4 * len(had):
        say("crawlability", "info", "links-removed-by-script", f"{len(lost_links)} links that stand in the HTML are gone once the scripts have run (e.g. {path_of(sorted(lost_links)[0])[:60]}). Google goes by the finished page: keep them as <a href>")
    if len(v.get("fake", [])) >= 3:
        say("crawlability", "info", "links-not-crawlable", f"The menu has {len(v['fake'])} entries that react to a tap but are no links ({', '.join(v['fake'][:4])[:80]}). Google follows <a href=\"…\"> only")
    a, b = " ".join(words(page.get("description") or "")), " ".join(words(v.get("description") or ""))
    if b and a != b:
        say("titles", "info", "description-by-script", f"A script {'changes the description to' if a else 'writes the description:'} '{v['description'][:70]}'" + (f", while the HTML says '{page['description'][:50]}'" if a else "; the HTML has none") + ". Link previews and most crawlers read the HTML only: send the right one from the start")
    if len(v.get("languages", [])) >= 2 and not (page.get("_checks") or {}).get("alternates"):
        say("crawlability", "info", "hreflang-by-script", f"The {len(v['languages'])} hreflang lines are written by a script and missing in the HTML. Google may see them late or not at all: write them into the HTML, or into the sitemap")
    if any(x.startswith("blob:") for x in v.get("films", [])) and not re.search(r"contentUrl|embedUrl", " ".join(raw.get("code", []))):
        say("structured-data", "info", "video-no-file", "The video gets a new address of its own at every visit (blob:…), and no markup names the file. Google needs one lasting address: give contentUrl or embedUrl in VideoObject markup")
    return out


def site_rows(root: str, got: dict, sizes: dict, named: set | None = None) -> list[tuple]:
    """(item, severity, code, message, page) for the files behind all opened pages. named: the file names that stand in the HTML."""
    out, files, on = [], {}, defaultdict(list)
    for u, d in got.items():
        if d.get("status") != 200:
            continue
        for f, x in (d.get("files") or {}).items():
            if f not in files or x["size"] > files[f]["size"]:
                files[f] = x
            on[f].append(u)
    own = {f: x for f, x in files.items() if same_site(f, root)}
    kind = {"Script": "script", "Stylesheet": "stylesheet", "Font": "font", "Media": "video or sound"}
    broken = [(f, x) for f, x in own.items() if x["type"] in kind and (x["status"] in (404, 410) or x["status"] >= 500 or x["status"] == 200 and x["type"] in ("Script", "Stylesheet") and x["mime"] == "text/html") and "/cdn-cgi/" not in f]
    by_script = lambda b: b[1]["type"] == "Script" and named is not None and split_url(b[0]).path.rsplit("/", 1)[-1] not in named  # noqa: E731
    broken.sort(key=lambda b: (by_script(b), b[1]["type"] not in ("Stylesheet", "Script"), -len(on[b[0]])))
    if broken and by_script(broken[0]):  # it may be there for other browsers, and nobody can tell from outside what it was for
        f, x = broken[0]
        out.append(("crawlability", "info", "file-missing", f"On {', '.join(path_of(u) for u in on[f][:3])} another script asks for {path_of(f)[:80]}, which " + ("brings a web page instead" if x["status"] == 200 else f"answers {x['status']}") + ": if something on the page doesn't work, look there first", on[f][0]))
    elif broken:
        f, x = broken[0]
        out.append(("crawlability", "warn", "file-missing", f"{', '.join(path_of(u) for u in on[f][:4])}{' …' if len(on[f]) > 4 else ''} ask{'s' if len(on[f]) == 1 else ''} for the {kind[x['type']]} {path_of(f)[:80]}, which " + ("brings a web page instead" if x["status"] == 200 else f"answers {x['status']}")
                    + (f" ({len(broken) - 1} more files too: {', '.join(path_of(b[0])[:50] for b in broken[1:4])})" if len(broken) > 1 else "") + ": the page is missing what it was to add. Put the file back, or take the line out", on[f][0]))
    svg = lambda f, x: split_url(f).path.lower().endswith(".svg") and x["mime"] in ("text/plain", "text/xml", "application/xml", "application/octet-stream", "binary/octet-stream")  # noqa: E731
    wrong = [(f, x) for f, x in own.items() if x["type"] == "Image" and (x["status"] >= 500 or x["status"] == 200 and (x["mime"] == "text/html" or svg(f, x)))]
    if wrong:
        f, x = wrong[0]
        out.append(("crawlability", "warn", "image-broken", f"The picture {path_of(f)[:90]} " + (f"is sent as '{x['mime']}', and browsers draw an SVG only when it comes as image/svg+xml" if x["status"] == 200 and svg(f, x) else "brings a web page instead of a picture, with status 200" if x["status"] == 200 else f"answers {x['status']}") + (f" ({len(wrong) - 1} more like it)" if len(wrong) > 1 else "") + ": people see an empty frame. Correct the address or put the file back", on[f][0]))

    def short(keep: str) -> bool:
        if keep.startswith("expires "):
            return False
        m = re.search(r"max-age=(\d+)", keep)
        return not keep or "no-store" in keep or "no-cache" in keep or m is None or int(m.group(1)) < 86400
    static = {f: x for f, x in own.items() if x["type"] in STATIC and x["status"] == 200 and not re.search(r"/(?:gtag|gtm|cdn-cgi|analytics|collect|pixel)\b|[?&]id=(?:GTM|G|AW|UA)-", f, re.I)}  # a measuring tool's own script changes often
    brief = [f for f, x in static.items() if short(x["keep"])]
    if len(brief) >= 3 and len(brief) >= 0.5 * len(static):
        out.append(("page-experience", "info", "files-not-cached", f"{len(brief)} of {len(static)} pictures, scripts and stylesheets from the site's own address may not be kept by browsers for a day or longer (e.g. {path_of(brief[0])[:60]}: " + (f"'{static[brief[0]]['keep'][:40]}'" if static[brief[0]]["keep"] else "no Cache-Control at all")
                    + "): people load them again at every visit. Send Cache-Control: max-age=31536000 for files whose name changes with their content, and a few days for the rest", None))
    kept = lambda k: "immutable" in k or (m := re.search(r"max-age=(\d+)", k)) and int(m.group(1)) >= 15_552_000  # noqa: E731
    fixed = sorted((f for f, x in own.items() if x["type"] in ("Script", "Stylesheet") and x["status"] == 200 and kept(x["keep"]) and not split_url(f).query and not STAMPED.search(split_url(f).path)), key=lambda f: -len(on[f]))
    if fixed:
        out.append(("page-experience", "info", "cache-no-version", f"{path_of(fixed[0])[:80]} may be kept for {'good' if 'immutable' in own[fixed[0]]['keep'] else 'half a year or longer'} ('{own[fixed[0]]['keep'][:50]}'), but its name says no version" + (f" ({len(fixed) - 1} more files like it)" if len(fixed) > 1 else "")
                    + ": change the file, and everybody who has been here before goes on with the old one. Put a version or a hash into the name (prices.3f9a1c.js), or let browsers keep it for a short time", on[fixed[0]][0]))
    fonts = {f: x for f, x in files.items() if x["type"] == "Font" and x["status"] == 200}
    many = {u: [f for f in (d.get("files") or {}) if f in fonts] for u, d in got.items()}
    most = max(many, key=lambda u: len(many[u]), default=None)
    if most and len(many[most]) >= 6:
        out.append(("page-experience", "info", "fonts-many", f"{path_of(most)} loads {len(many[most])} font files: two or three weights are enough for most sites. Drop those that hardly show, or use one variable font", most))
    odd = sorted((f for f, x in fonts.items() if re.search(r"\.(?:ttf|otf|eot|woff)(?:\?|$)", f, re.I) and "woff2" not in x["mime"] and sizes.get(f, 0) > 10_000 or sizes.get(f, 0) > 120_000), key=lambda f: -sizes.get(f, 0))
    if odd:
        ext = (re.search(r"\.(ttf|otf|eot|woff)(?:\?|$)", odd[0], re.I) or [None, ""])[1].upper()
        out.append(("page-experience", "info", "font-heavy", f"The font {split_url(odd[0]).path.rsplit('/', 1)[-1][:60]} is {'a ' + ext + ' file' if ext else 'a file'} of {sizes.get(odd[0], 0) / 1024:.0f} KB. " + ("Save it as WOFF2, which is about a third smaller, and leave out" if ext else "Leave out") + " the letters of languages the site doesn't use", on[odd[0]][0]))
    weight = {u: sum(sizes.get(f, 0) for f, x in (d.get("files") or {}).items() if x["type"] == "Stylesheet") for u, d in got.items()}
    fat = max(weight, key=weight.get, default=None)
    if fat and weight[fat] > 150_000:
        out.append(("page-experience", "info", "styles-heavy", f"The stylesheets of {path_of(fat)} weigh {weight[fat] / 1024:.0f} KB as sent, and the page stays white until they are there. Minify them, and leave out rules this site doesn't use", fat))
    idle = Counter(f for d in got.values() for f in d.get("idle", []))
    if idle:
        f = idle.most_common(1)[0][0]
        u = next(u for u, d in got.items() if f in d.get("idle", []))
        out.append(("page-experience", "info", "preload-unused", f"{len(idle)} file{'s are' if len(idle) > 1 else ' is'} preloaded but not used in the first seconds (e.g. {f[-70:]} on {path_of(u)}): it takes the line away from what the page needs. Remove the preload", u))
    return out


def gather(rows: list[tuple], how_many: int) -> list[tuple]:
    """rows: (page, item, severity, message) of one code. More than three pages with the same hint become one line that names them."""
    if len(rows) <= 3:
        return rows
    u, item, sev, msg = rows[0]
    return [(u, item, sev, msg + f" (also on {', '.join(path_of(r[0]) for r in rows[1:8])}{' and more' if len(rows) > 8 else ''}: {len(rows)} of {how_many} pages)")]
