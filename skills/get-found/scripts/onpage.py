"""Rules of Google's and web.dev's documentation that one page's HTML and stylesheets answer, used by audit.py.

Mostly hints: a warning only where the HTML alone proves that something doesn't work. Codes name their sources in checks.SOURCES.
"""
from __future__ import annotations

import datetime as dt
import re
from collections import Counter, defaultdict

from _common import has_rule, is_preview, join_url, normalize_url, path_of, same_site, site_key, split_url, words

ROBOTS_WORDS = {"noindex", "nofollow", "none", "nosnippet", "noarchive", "noimageindex", "index", "follow", "all", "notranslate", "indexifembedded"}
REL_TYPO = re.compile(r"^(?:no-follow|nofolow|nofollows|no_follow|nofallow|no-?folllow|sponsered|sponserd|sponsord|sponsor|sponsoring|paid|ugcs|user-generated(?:-content)?|usergenerated|no-?opner|affiliate|advert(?:isement)?)$", re.I)
CAMERA_NAME = re.compile(r"^(?:img|dsc[fn]?|dscn|image|images?|pic|picture|photo|foto|bild|untitled|unbenannt|screenshot|scan|p\d|gopr|mvimg|pxl|whatsapp-image|download|unnamed|file|asset)[-_ ]?[\d_\-() ]*(?:-?scaled|-?\d+x\d+)?$|^\d{1,12}(?:-?\d+x\d+)?$", re.I)
TEST_HOST = re.compile(r"^(?:localhost|127\.0\.0\.1|0\.0\.0\.0)(?::\d+)?$|^(?:staging|stage|dev|test|testing|preview|beta|uat|qa|preprod)[.-]|\.(?:local|test|localhost|internal|vercel\.app|netlify\.app|ngrok\.io|ngrok-free\.app|pages\.dev|herokuapp\.com|wpengine\.com|myshopify\.dev)(?::\d+)?$", re.I)
PLAYERS = re.compile(r"youtube(?:-nocookie)?\.com/embed|player\.vimeo\.com|google\.[\w.]+/maps/embed|maps\.google\.|facebook\.com/plugins|platform\.twitter|instagram\.com/.*embed|open\.spotify\.com/embed|w\.soundcloud\.com|dailymotion\.com/embed|tiktok\.com/embed|wistia", re.I)
FILM = re.compile(r"youtube(?:-nocookie)?\.com/embed/|player\.vimeo\.com/video|dailymotion\.com/embed|wistia\.(?:net|com)", re.I)
ARTICLE_PATH = re.compile(r"/(?:blogs?|news|journal|stories|articles?|magazine?n?|insights|guides?|posts?|aktuelles|ratgeber|actualites|noticias|notizie)/[^/]+", re.I)
MONTH = r"(?:jan|feb|m[aä]r|apr|ma[iyj]|jun|jul|aug|sep|o[ck]t|nov|de[cz]|janv|f[ée]vr|avr|juin|juil|ao[uû]t|d[ée]c|ene|abr|ago|dic|gen|mag|giu|lug|set|ott)\w*"
A_DATE = re.compile(rf"\b\d{{1,2}}(?:st|nd|rd|th|\.)? (?:de |of )?{MONTH}\.?,? (?:de )?\d{{4}}\b|\b{MONTH}\.? \d{{1,2}}(?:st|nd|rd|th)?,? \d{{4}}\b|\b{MONTH}\.? (?:19|20)\d\d\b|\b(?:19|20)\d\d[-/.]\d{{1,2}}[-/.]\d{{1,2}}\b|\b\d{{1,2}}[./-]\d{{1,2}}[./-](?:19|20)?\d\d\b|\b(?:\d+|an?|one|two|three) (?:days?|weeks?|months?|years?|hours?) ago\b", re.I)
A_NAME = r"[A-ZÀ-Þ][\w'’.-]+(?: (?:de|van|von|der|la|di|del|da|le))*(?: [A-ZÀ-Þ][\w'’.-]+){1,2}"
BYLINE = re.compile(rf"\b(?:[Bb]y|[Ww]ritten by|[Ww]ords(?: by)?:?|[Tt]ext(?: by)?:|[Aa]uthor:?|[Vv]on|[Gg]eschrieben von|[Aa]utor(?:in)?:?|[Pp]ar|[Pp]or|[Dd]i|[Ss]critto da|[Dd]oor|[Rr]eviewed by) ({A_NAME})")
NO_NAME = re.compile(r"\b(?:by|author:?|von|autor:?|par|por|written by) (admin(?:istrator)?|team|user\s?\d*|editor(?:ial team)?|staff|webmaster|redaktion|guest)\b", re.I)
AGE = re.compile(r"\b(?:are you|you must be|i am|i'm|bist du|sind sie|avez-vous|tienes|hai)\b[^.?!]{0,40}\b(?:18|21|eighteen|twenty-one|legal (?:drinking )?age|old enough)\b|\bover (?:18|21)\b|\bdate of birth\b|\b(?:18|21) (?:or over|years or older|and over|plus)\b|\bconfirm your age\b|\bage (?:check|verification|gate)\b", re.I)
ACTION = re.compile(r"[?&](?:add[-_]to[-_](?:cart|wishlist|basket|compare)|add|remove|action|do|vote|like|yith-wcan|add_item|cmd)=|/(?:cart|basket|wishlist|compare)/(?:add|remove)\b|/(?:logout|log-out|signout|sign-out)\b|[?&]logout\b", re.I)
TRACKED = re.compile(r"[?&](?:utm_\w+|gclid|fbclid|msclkid|mc_cid|mc_eid)=|[?&](?:ref|source|src|from)=(?:home\w*|footer|header|menu|nav\w*|banner|sidebar|button|teaser|blog)\b", re.I)
ABOUT = re.compile(r"\babout\b|\bwho we are\b|\bour (?:story|team|history|people)\b|\bmeet the\b|\bteam\b|über[- ]uns|ueber-uns|\bwir über\b|\bunternehmen\b|à[- ]propos|a-propos|qui[- ]sommes|\bnotre histoire\b|chi[- ]siamo|quiénes|quienes|sobre[- ]nosotros|\bsobre\b|\bnosotros\b|over[- ]ons|om[- ]oss|om[- ]os\b|o[- ]nas\b|\bimpressum\b|\bcompany\b|\bstory\b|\bhistory\b|\bhistoire\b|\bgeschichte\b|\bstoria\b|\bhistoria\b", re.I)
AFTER_SALE = re.compile(r"return|refund|deliver|shipping|dispatch|postage|versand|liefer|rückgabe|rueckgabe|widerruf|retour|livraison|remboursement|env[ií]o|devoluci|entrega|spedizion|consegna|resi\b|recesso|verzend|bezorg|frakt|levering|dostaw|zwrot|terms|agb|faq|help", re.I)
LANGUAGE_WORD = re.compile(r"\b(?:english|deutsch|français|francais|español|espanol|italiano|nederlands|português|svenska|dansk|norsk|suomi|polski|čeština|magyar|türkçe|русский|українська|日本語|中文|한국어|العربية)\b", re.I)


def _hidden(e) -> bool:
    return any(u.tag in ("noscript", "template") for u in e.ups())


def _in(e, *tags) -> bool:
    return any(u.tag in tags for u in e.ups())


def page_checks(url: str, p, tree, html: str, headers: dict, sheets: list[str], types: list, text: str, title: str, desc: str, h1s: list, robots: str, noindex: bool, root: str, iss) -> dict:
    """p: the parsed page, tree: seen.Page, sheets: texts of its stylesheet files. Returns what the checks across pages need."""
    els, facts = tree.els, {}
    main = " ".join(p.main_parts)
    n_main, own_host = len(words(main)), split_url(root).netloc.lower()
    main_box = next((e for e in els if e.tag == "main" or e.a.get("role") == "main"), None)
    heads(url, p, els, html, headers, sheets, noindex, iss)
    # ---------- robots and rel words nobody knows
    for m in p.metas:
        name, said = (m.get("name") or m.get("property") or m.get("http-equiv") or "").strip().lower(), re.split(r"[\s,]+", (m.get("content") or "").strip().lower())
        if name and said and set(said) <= ROBOTS_WORDS and {"noindex", "nofollow", "none", "nosnippet", "noarchive", "noimageindex"} & set(said) and (
                name in ("robot", "google", "google-bot", "googlebots", "robots.txt", "bing", "crawler", "crawlers", "spider", "seo", "index") or m.get("property") and not m.get("name") and name in ("robots", "googlebot")):
            iss.add("crawlability", "warn", "robots-name-unknown", f"<meta {'name' if m.get('name') else 'property' if m.get('property') else 'http-equiv'}=\"{name}\" content=\"{m.get('content')}\"> does nothing: crawlers look for name=\"robots\" (or googlebot, bingbot). Write name=\"robots\" if the page should follow this rule", url)
            break
    odd = Counter(t for a in p.anchor_info for t in re.split(r"[\s,;]+", a["rel"]) if t and REL_TYPO.match(t))
    if odd:
        w = odd.most_common(1)[0][0]
        iss.add("crawlability", "warn", "rel-unknown", f"rel=\"{w}\" on {sum(odd.values())} links is no value that search engines know, so it marks nothing. The words are nofollow, sponsored (paid links) and ugc (written by visitors)", url)
    # ---------- links
    out = [a for a in p.anchor_info if re.match(r"https?://", a["href"], re.I) and not same_site(a["href"], root)]
    if len(out) >= 5 and len({split_url(a["href"]).netloc for a in out}) >= 3 and all(re.search(r"\b(?:nofollow|sponsored|ugc)\b", a["rel"], re.I) for a in out) and any("nofollow" in a["rel"].lower() for a in out):
        iss.add("crawlability", "info", "links-all-nofollow", f"All {len(out)} links to other sites carry nofollow. Google asks for it on links you don't trust or were paid for, not on every one: links to sources you stand behind need none", url)
    facts["outside"] = sorted({a["href"] for a in out})[:200]
    personal = next((h for h in p.anchors if not re.match(r"(?:mailto|tel|sms|javascript|data|xmpp|sip):", h, re.I) and same_site(join_url(url, h), root) and re.search(r"[?&/=][\w.+-]+(?:@|%40)[\w-]+\.\w{2,}", h) and "/@" not in h and "cdn-cgi" not in h), None)
    if personal:
        iss.add("crawlability", "warn", "links-personal-data", f"A link carries an email address in its own address ('{re.sub(r'[A-Za-z0-9.+-]+(@|%40)', r'…', personal)[:70]}'): such addresses end up in search results, logs and other sites' statistics. Use a number or a code instead", url)
    tests = [(what, h) for what, hs in (("canonical", [l.get("href", "") for l in p.link_rel("canonical")]), ("hreflang", [l.get("href", "") for l in p.link_rel("alternate") if l.get("hreflang")]), ("og:url", p.meta_all("og:url")), ("og:image", p.meta_all("og:image")),
             ("link", p.anchors), ("picture", p.image_urls), ("script or stylesheet", p.resources)) for h in hs if h and re.match(r"(?:https?:)?//", h, re.I) and (host := split_url(join_url(url, h)).netloc.lower()) and TEST_HOST.search(host) and site_key(host) != site_key(own_host)
             and (re.match(r"localhost|127\.|0\.0", host) or host.endswith((".local", ".test", ".internal")) or own_base(own_host) and own_base(own_host).split(".")[0] in host)]
    if tests and not (re.match(r"localhost|127\.", own_host) and all(re.match(r"localhost|127\.", split_url(join_url(url, h)).netloc) for _, h in tests)):
        what, h = tests[0]
        iss.add("crawlability", "warn", "links-test-host", f"The page names a test copy of the site: {what} {h[:90]}" + (f" (and {len(tests) - 1} more such addresses)" if len(tests) > 1 else "") + ". Visitors and Google can't use it, or find the unfinished copy. Write the live address", url)
    for e in els:
        if e.tag == "a" and e.a.get("href") and e.up is not None and e.up.tag in ("p", "li") and len(words(e.text())) <= 2 and e.text().lower().strip(" .>→»") in ("here", "click here", "this", "link", "hier", "ici", "aquí", "aqui", "qui", "read more", "more") and len(words(e.up.text())) >= 7:
            if not any(i["code"] == "links-generic-text" for i in iss.items):
                iss.add("ai-readable", "info", "links-generic-text", f"A link in the text says only '{e.text()[:30]}' ('…{e.up.text()[:80]}'): name what it leads to, so that people and Google know before they follow it", url)
            break
    # ---------- films and frames
    films, frames = [e for e in els if e.tag == "video" and not _hidden(e)], [e for e in els if e.tag == "iframe" and not _hidden(e)]
    bare = [e for e in films if not e.a.get("poster") and "autoplay" not in e.a]
    if bare:
        iss.add("page-experience", "info", "video-no-poster", f"The video {media_name(bare[0])} has no poster picture: until somebody presses play, people see an empty or black box, and Google has no picture for it. Add poster=\"…\"" + ("" if bare[0].a.get("preload") in ("none", "metadata") else " and preload=\"none\""), url)
    waits = [e for e in frames + films if not e.a.get("src") and not any(k.tag == "source" and k.a.get("src") for k in e.all()) and next((v for k, v in e.a.items() if k.startswith("data-") and re.search(r"https?://|^/|\.(?:mp4|webm|html?)\b", v or "")), None)]
    if waits:
        iss.add("crawlability", "info", "frame-no-src", f"A <{waits[0].tag}> has its address only in a data- attribute ({next(v for k, v in waits[0].a.items() if k.startswith('data-') and re.search(r'https?://|^/|[.]', v or ''))[:70]}). Google finds it only if a script fills it in without a click or a scroll. Use src, with loading=\"lazy\" on a frame", url)
    before, late = 0, []
    for e in els:
        if e.tag in ("p", "li", "h2", "h3", "td"):
            before += len(words(e.own_text()))
        elif e.tag == "iframe" and e.a.get("src") and e.a.get("loading", "").lower() != "lazy" and before >= 150 and not _hidden(e) and (PLAYERS.search(e.a["src"]) or e.a["src"].startswith("http")) and e.a.get("width") not in ("0", "1") and not tree.gone(e):
            late.append(e)
    if late:
        iss.add("page-experience", "info", "iframe-not-lazy", f"{len(late)} embedded frame{'s' if len(late) > 1 else ''} far down the page (e.g. {late[0].a['src'][:70]}) load{'' if len(late) > 1 else 's'} at once, with all scripts of their own. Add loading=\"lazy\"", url)
    if len([e for e in frames if e.a.get("src", "").startswith("http") and not same_site(e.a["src"], root)]) >= 5 and n_main < 120:
        iss.add("ai-readable", "info", "embeds-without-text", f"The page consists of {len(frames)} things embedded from other sites and {n_main} words of its own. Google wants something of your own on a page: say what each one shows and why it is here", url)
    player = next((e for e in films if "controls" in e.a and not _in(e, "header", "footer")), None) or next((e for e in frames if FILM.search(e.a.get("src", "") or e.a.get("data-src", "")) and not _in(e, "header", "footer")), None)
    if player is not None and not any("Video" in str(t) or "Clip" in str(t) for t in types) and not p.meta("og:video") and "VideoObject" not in html:
        facts["film"] = media_name(player)
    facts["media"] = [normalize_url(x, url) for e in films for k in e.all() for x in ([k.a.get("src", "")] if k.tag in ("video", "source") else []) + ([e.a["poster"]] if k is e and e.a.get("poster") else []) if x and not x.startswith(("blob:", "data:"))][:8]
    # ---------- pictures
    named = [n for e in els if e.tag == "img" and e.a.get("src") and not e.a["src"].startswith("data:") and not _in(e, "header", "footer", "nav", "noscript") for n in [re.sub(r"\.\w{3,4}$", "", split_url(e.a["src"]).path.rsplit("/", 1)[-1])] if CAMERA_NAME.match(n) and re.search(r"\.(?:jpe?g|png|webp|avif|gif)\b", e.a["src"], re.I)]
    if len(set(named)) >= 2:
        iss.add("ai-readable", "info", "image-file-name", f"{len(set(named))} pictures have file names that say nothing ({', '.join(dict.fromkeys(named).keys() if len(set(named)) < 4 else list(dict.fromkeys(named))[:3])}). Google reads the name as a small hint: call the file what it shows, e.g. oak-table.jpg", url)
    first = [e for e in els if e.tag == "img" and e.a.get("fetchpriority", "").lower() == "high"]
    if len(first) >= 4:
        iss.add("page-experience", "info", "priority-on-all", f"{len(first)} pictures carry fetchpriority=\"high\": when everything comes first, nothing does, and the picture at the top waits for the others. Keep it on the one picture people see first, and give those further down loading=\"lazy\"", url)
    odd_files = [(m.group(1).lower(), a) for a in p.anchor_info if same_site(join_url(url, a["href"]), root) and (m := re.search(r"\.(pages|numbers|keynote|pub|indd|mobi|azw3?|one|xps|wps|cdr)$", split_url(a["href"]).path, re.I))]
    if odd_files:
        kind, a = odd_files[0]
        iss.add("crawlability", "info", "file-type-odd", f"The link '{str(a.get('text') or '')[:50]}' leads to a .{kind} file ({path_of(join_url(url, a['href']))[:70]}): Google can't read this type, and most people have no program for it. Put what it says on a page of its own, or offer a PDF", url)
    code = "\n".join(p.inline_scripts)[:200_000]
    for m in re.finditer(r"\.([\w-]+)(?:\s+(?:body|html|\*))?\s*\{[^}]*(?:opacity\s*:\s*0(?![.\d])|visibility\s*:\s*hidden)", " ".join(re.findall(r"<style\b[^>]*>(.*?)</style>", html[:300_000], re.S | re.I))):
        own = next((s for s in p.inline_scripts if re.search(rf"['\"\s]{re.escape(m.group(1))}\b", s) and re.search(r"documentElement|document\.body", s) and re.search(r"className|classList", s) and "setTimeout" in s), "") if m.group(1) in code else ""
        waits = [int(n) for n in re.findall(r"(?<![\w.])(\d{4,5})(?![\w.])", own)] if own and len(own) < 6000 else []
        if waits and 1500 <= max(waits) <= 20_000 and not any(i["code"] == "page-hidden-until-script" and i.get("url") == url for i in iss.items):
            iss.add("page-experience", "info", "flicker-snippet", f"A script makes the whole page invisible (class '{m.group(1)}') until a test tool is ready, or for up to {max(waits) / 1000:g} seconds: when the tool is slow or missing, everybody looks at an empty page that long. Take the snippet out while no test runs, and otherwise wait a few tenths of a second at most", url)
            break
    wide = [e for e in els if e.tag in ("img", "source") and re.search(r"\s\d+w\b", e.a.get("srcset", "")) and not e.a.get("sizes") and not _hidden(e) and not (e.a.get("loading") == "lazy" and e.a.get("sizes") == "auto") and not (e.tag == "img" and e.up is not None and e.up.tag == "picture")]
    if wide:
        iss.add("page-experience", "info", "srcset-no-sizes", f"{len(wide)} picture{'s' if len(wide) > 1 else ''} offer several widths in srcset but no sizes attribute (e.g. {(wide[0].a.get('src') or wide[0].a['srcset'].split()[0])[:60]}), so browsers take the file for the full width of the screen. Add sizes=\"…\" with the width it is shown at", url)
    for e in els:  # the first picture of the page, unless it is an icon
        if e.tag == "h2":
            break
        if e.tag == "img" and not _in(e, "header", "nav", "footer", "noscript"):
            real = e.a.get("data-src") or e.a.get("data-lazy-src") or e.a.get("data-original") or e.a.get("data-srcset") or ""
            if real and (not e.a.get("src") or e.a["src"].startswith("data:") or re.search(r"placeholder|blank|spacer|pixel|1x1|loading|lazy", e.a["src"], re.I)) and not e.a.get("srcset") and re.search(r"\.(?:jpe?g|png|webp|avif)|/", real):
                iss.add("page-experience", "info", "main-image-late", f"The first picture of the page has its address in a data- attribute ({real.split()[0][-60:]}), so the browser finds it only after a script has run, and what people wait for comes last. Write it into src or srcset", url)
            break
    # ---------- text
    if main_box is not None and not noindex:
        inside = [e for e in main_box.all() if e.tag in ("img", "picture", "video", "iframe", "form", "input", "canvas", "svg", "object", "audio", "table") or "-" in e.tag]
        n_box = len(words(main_box.text()))
        if n_box < 12 and not inside and len(words(text)) >= 30:
            iss.add("ai-readable", "info" if p.scripts or p.inline_scripts else "warn", "main-empty", f"The main part of the page holds {'nothing but ' + repr(main_box.text()[:60]) if n_box else 'nothing at all'}; the other {len(words(text)) - n_box} words are menu and footer. Google calls such a page a soft 404: fill it, or answer 404 until there is something to show", url)
    heads_in = [l for l, t in p.headings if l in (2, 3, "h2", "h3") and t.strip()]
    longest = max((len(words(e.text())) for e in els if e.tag == "p"), default=0)
    if n_main >= 700 and not heads_in or longest >= 350:
        iss.add("ai-readable", "info", "text-in-one-block", (f"{n_main} words of text and not one subheading" if not heads_in and n_main >= 700 else f"One paragraph runs to {longest} words") + ": people can't find their place, and Google and AI answers pick passages by their headings. Break it into paragraphs with a heading over each part", url)
    if title and desc and " ".join(words(title)) == " ".join(words(desc)):
        iss.add("titles", "info", "description-is-title", "The description repeats the title word for word. Use it to say what the title can't: what is on the page, for whom, from when", url)
    year = re.search(r"\b(20[0-3]\d)\b", title)
    if year and int(year.group(1)) <= dt.date.today().year - 2 and re.search(r"\b(best|top|guide|prices?|cost|rates?|calendar|tips|review|compared|comparison|beste[ns]?|preise|ratgeber|meilleurs?|prix|mejores|precios|migliori|prezzi)\b", title, re.I) and not any(i["code"] == "title-old-year" for i in iss.items) and not re.search(r"archiv|histor|report|review of|rückblick|annual|jahres", title + url, re.I):
        iss.add("titles", "info", "title-old-year", f"The title still says {year.group(1)} ('{title[:70]}'). For a page people read for current facts that looks out of date: bring it up to date, or take the year out", url)
    if AGE.search(main) and n_main < 60 and len(p.anchors) < 12 and not any(e.tag == "article" for e in els):
        facts["age"] = main[:80]
    article(url, p, els, types, text, main, n_main, headers, noindex, iss, facts)
    # ---------- what the pages next to it need
    facts["robots"] = robots
    facts["login"] = any(e.tag == "input" and e.a.get("type", "").lower() == "password" for e in els) and n_main < 150
    facts["search"] = next(((join_url(url, f.a.get("action") or ""), i.a["name"]) for f in els if f.tag == "form" and (f.a.get("method") or "get").lower() == "get" for i in f.all()
                            if i.tag == "input" and i.a.get("name") and (i.a.get("type") == "search" or i.a["name"].lower() in ("q", "s", "query", "search", "keyword", "suche", "k")) and same_site(join_url(url, f.a.get("action") or ""), root)), None)
    facts["about"] = any(ABOUT.search(a["text"] + " " + split_url(a["href"]).path) for a in p.anchor_info)
    facts["after_sale"] = any(AFTER_SALE.search(a["text"] + " " + split_url(a["href"]).path) for a in p.anchor_info)
    facts["languages_shown"] = sorted({normalize_url(a["href"], url) or "" for a in p.anchor_info if a["href"] and not a["href"].startswith("#")})
    facts["cart"] = bool(re.search(r"\badd to (?:cart|basket|bag)\b|\bin den warenkorb\b|\bajouter au panier\b|\bañadir al carrito\b|\baggiungi al carrello\b|\bin winkel(?:wagen|mand)\b|\bbuy now\b", text, re.I))
    facts["validators"] = bool(headers.get("etag") or headers.get("last-modified"))
    facts["files"] = sorted({u for x in p.script_files + p.resources if x and (u := normalize_url(x, url))})[:40]
    if re.search(r"<html[^>]*(?:\s(?:amp|⚡))[\s>=]", html[:3000], re.I):
        wrong = amp_faults(html)
        if wrong:
            iss.add("crawlability", "warn", "amp-invalid", f"This AMP page is not valid: {wrong}. Google leaves invalid AMP pages out of its AMP results. Look with validator.ampproject.org", url)
    if split_url(url).path in ("", "/"):
        website_address(url, p, iss)
    return facts


def own_base(host: str) -> str:
    """example.co.uk for www.example.co.uk: enough to see that staging.example.co.uk belongs to it."""
    parts = host.split(":")[0].split(".")
    if len(parts) < 2 or parts[-1].isdigit():
        return ""
    return ".".join(parts[-3:] if len(parts) >= 3 and len(parts[-2]) <= 3 and len(parts[-1]) == 2 else parts[-2:])


def media_name(e) -> str:
    src = e.a.get("src") or next((k.a["src"] for k in e.all() if k.tag == "source" and k.a.get("src")), "") or e.a.get("data-src", "")
    return src[:80] or "without an address"


def heads(url, p, els, html, headers, sheets, noindex, iss) -> None:
    """Fonts, preloads and scripts that hold up the first view."""
    fonts = [e for e in els if e.tag == "link" and "preload" in e.a.get("rel", "").lower() and (e.a.get("as", "").lower() == "font" or re.search(r"\.(?:woff2?|ttf|otf)\b", e.a.get("href", ""), re.I))]
    lone = [e for e in fonts if "crossorigin" not in e.a]
    if lone:
        iss.add("page-experience", "warn", "preload-font-twice", f"The preload of the font {lone[0].a.get('href', '')[-60:]} has no crossorigin attribute, so browsers can't use what it loads and fetch the font a second time. Add crossorigin, also for a file on your own server", url)
    warm = [e for e in els if e.tag == "link" and "preconnect" in e.a.get("rel", "").lower().split()]
    gives_fonts = [e for e in warm if re.search(r"fonts\.gstatic\.com|use\.typekit|fonts\.bunny", e.a.get("href", "")) and "crossorigin" not in e.a]
    if gives_fonts:
        iss.add("page-experience", "info", "preconnect-no-crossorigin", f"The preconnect to {split_url(gives_fonts[0].a['href']).netloc or gives_fonts[0].a['href']} has no crossorigin attribute. Fonts are fetched without cookies over a connection of their own, so this one isn't used: add crossorigin", url)
    if len({e.a.get("href") for e in warm}) >= 6:
        iss.add("page-experience", "info", "preconnect-many", f"{len({e.a.get('href') for e in warm})} preconnect lines: each opens a connection at the start and takes time from what the page needs first. Keep the two or three hosts it uses at once", url)
    if not warm and any(re.search(r"//fonts\.googleapis\.com/", e.a.get("href", "")) and "stylesheet" in e.a.get("rel", "").lower() for e in els if e.tag == "link"):
        iss.add("page-experience", "info", "preconnect-fonts", "The fonts come from Google Fonts without a preconnect, so browsers meet the font server only after the stylesheet has arrived. Add <link rel=\"preconnect\" href=\"https://fonts.gstatic.com\" crossorigin>, or serve the fonts yourself", url)
    first = [s for s in p.head_scripts if s]
    if len(first) >= 3:
        away = [split_url(join_url(url, s)).netloc for s in first if not same_site(join_url(url, s), url)]
        iss.add("page-experience", "info", "head-scripts-block", f"{len(first)} scripts in the head carry neither async nor defer" + (f", {len(away)} of them from other servers ({', '.join(dict.fromkeys(away))[:80]})" if away else f" (e.g. {first[0][-50:]})") + ": the page stays white until each has been fetched and run. Add defer, or async where the order doesn't matter", url)
    css = "\n".join(sheets + [k for e in els if e.tag == "style" for k in e.kids if isinstance(k, str)])
    faces = re.findall(r"@font-face\s*\{([^}]*)\}", css, re.I)
    named = lambda b: (re.search(r"font-family\s*:\s*[\"']?([^;\"'}]+)", b, re.I) or [None, "?"])[1].strip()  # noqa: E731
    slow = list(dict.fromkeys(named(b) for b in faces if not re.search(r"font-display\s*:\s*(?:swap|fallback|optional)", b, re.I) and not re.search(r"icon|awesome|glyph|symbol", b, re.I) and re.search(r"url\(\s*[\"']?(?!data:|[\"'])", b)))  # one that stands in the stylesheet itself needs no waiting
    linked = [e for e in els if e.tag == "link" and re.search(r"//fonts\.googleapis\.com/", e.a.get("href", "")) and "stylesheet" in e.a.get("rel", "").lower() and "display=" not in e.a["href"]]
    if slow or linked:
        iss.add("page-experience", "info", "font-hides-text", f"The font{'s' if len(slow) > 1 else ''} {', '.join(slow[:3]) or 'from Google Fonts'} come{'' if len(slow) > 1 else 's'} without font-display, so the text stays invisible for up to three seconds until the file is there. Add " + ("font-display: swap to each @font-face" if slow else "&display=swap to the address"), url)
    heavy = max((len(b) for b in faces if re.search(r"url\(\s*[\"']?data:", b)), default=0)
    if heavy > 40_000:
        iss.add("page-experience", "info", "font-in-css", f"A font of about {heavy * 3 // 4 // 1024} KB is written into the stylesheet itself: nothing is painted until all of it has arrived. Save it as a .woff2 file", url)
    lists = re.findall(r"(?:^|[}\s;])(?:html|body|:root)[^{}]*\{[^}]*?font-family\s*:\s*([^;}]+)", css, re.I)
    if lists and "var(" not in lists[-1] and "," not in lists[-1] and not re.search(r"\b(?:serif|sans-serif|monospace|system-ui|ui-\w+|cursive|inherit|initial|arial|helvetica|georgia|verdana|times)\b", lists[-1], re.I):
        iss.add("page-experience", "info", "font-no-fallback", f"The page's text has one font only (font-family: {lists[-1].strip()[:40]}). Until its file arrives, or if it fails, browsers take a font of their own and the lines jump. Add one like it and a general family at the end, e.g. , Arial, sans-serif", url)
    if any(re.search(r"document\.write(?:ln)?\s*\(\s*[^)]*<\s*(?:\\?/?)?scr", s, re.I) for s in p.inline_scripts):
        iss.add("page-experience", "warn", "document-write", "A script loads another script with document.write: the page stops until that one has arrived, and Chrome refuses it on slow connections. Use <script src=\"…\" async> or defer", url)
    if any(re.search(r"@import\s+(?:url\(|[\"'])", k, re.I) for e in els if e.tag == "style" for k in e.kids if isinstance(k, str)) and not any(i["code"] == "styles-one-by-one" for i in iss.items):
        iss.add("page-experience", "info", "styles-one-by-one", "A <style> block pulls in another stylesheet with @import: the browser learns of it late and shows nothing until it is there. Use <link rel=\"stylesheet\"> in the head", url)
    printed = next((e for e in els if e.tag == "link" and "stylesheet" in e.a.get("rel", "").lower() and re.search(r"(?:^|[/_.-])print(?:[_.-][\w.]*)?\.css", e.a.get("href", ""), re.I) and not e.a.get("media")), None)
    if printed is not None:
        iss.add("page-experience", "info", "print-style-blocks", f"The stylesheet for printing ({printed.a['href'][-50:]}) has no media=\"print\", so every visitor waits for it before the page shows", url)
    if not noindex and not re.search(r"charset", headers.get("content-type", ""), re.I) and not re.search(r"<meta[^>]+charset", html[:4000], re.I) and "<html" in html[:5000].lower():
        iss.add("crawlability", "info", "charset-missing", "Neither the page nor its Content-Type header says how its letters are stored. Google guesses then, and accents or signs can come out wrong: write <meta charset=\"utf-8\"> as the first line of the head", url)
    old = next((e for e in els if e.tag == "applet" or e.tag in ("object", "embed") and re.search(r"\.(?:swf|xap|jar|class)\b|shockwave|silverlight|java-", " ".join(str(v) for v in e.a.values()), re.I)), None)
    if old is not None:
        iss.add("page-experience", "warn", "needs-plugin", f"<{old.tag}> needs a plugin (Flash, Java or Silverlight) that no browser has any more, and Google doesn't read it. Show the same as text, pictures or an HTML video", url)
    if any(len(re.findall(r"beforeunload", s)) and not re.search(r"dirty|changed|unsaved|modified|isSubmit|formChanged", s, re.I) for s in p.inline_scripts):
        iss.add("page-experience", "info", "beforeunload-always", "A script asks 'leave this page?' on every visit (beforeunload). It annoys people and can keep browsers from storing the page for the Back button: set it only while a form holds unsaved text", url)


def article(url, p, els, types, text, main, n_main, headers, noindex, iss, facts) -> None:
    """Posts without Article markup: the checks on dates and authors would pass them by."""
    is_one = ARTICLE_PATH.search(split_url(url).path) or (p.meta("og:type") or "").lower() == "article"
    marked = any(re.search(r"Article|Posting", str(t)) for t in types)
    facts["article"] = bool(is_one or marked) and n_main >= 150
    if not is_one or n_main < 200 or noindex or re.search(r"/(?:page|tag|category|author)/", url) or any(re.search(r"Product|Event|Recipe|JobPosting|Course", str(t)) for t in types):
        return
    if not marked:
        if not p.has_time and not A_DATE.search(text):
            iss.add("ai-readable", "info", "article-date-missing", "This looks like an article, but it shows no date anywhere. People and Google want to know how old it is: write the day it came out near the headline, and add it to Article markup", url)
        by, anonymous = signed(els), NO_NAME.search(text)
        box = any(re.search(r"author|byline|autor|auteur", " ".join(e.names) + e.a.get("rel", "") + e.a.get("itemprop", ""), re.I) and e.text() for e in els)
        if anonymous and not by:
            iss.add("ai-readable", "info", "article-author-missing", f"The article is signed '{anonymous.group(0)}', which is nobody. Google asks whether it is clear who wrote a page: give the name, and say why this person knows", url)
        elif not by and not box:
            iss.add("ai-readable", "info", "article-author-missing", "This looks like an article, but it names no author. Google asks whether it is clear who wrote a page, above all for advice on health, money or safety: add a name, linked to a page about that person", url)
    by = signed(els)
    if by:
        name = by.group(1).lower()
        linked = any(name in " ".join(a["text"].lower().split()) or "author" in a["rel"].lower() for a in p.anchor_info) or len(re.findall(re.escape(name.split()[0]), main.lower())) >= 3
        if not linked and not any(re.search(r"author|bio|about-the", " ".join(e.names) + e.a.get("id", ""), re.I) and len(words(e.text())) >= 12 for e in els):
            facts["stranger"] = by.group(0)[:50]


def signed(els):
    """The line that names the author, looked for piece by piece, so that the next sentence doesn't end up in the name."""
    for e in els:
        if e.tag not in ("script", "style", "title", "option", "a"):
            whole = e.text() if e.tag in ("p", "span", "div", "small", "address", "footer", "li") and len(e.text()) < 90 else ""
            m = BYLINE.search(e.own_text()) or whole and BYLINE.search(whole)
            if m:
                return m
    return None


def amp_faults(html: str) -> str:
    bare = re.sub(r"<!--.*?-->", "", html, flags=re.S)
    if not re.search(r"<script[^>]+src=[\"']?https://cdn\.ampproject\.org/v0\.m?js", bare, re.I):
        return "the AMP script (cdn.ampproject.org/v0.js) is missing"
    if "amp-boilerplate" not in bare:
        return "the required <style amp-boilerplate> is missing"
    if re.search(r"<img\b", re.sub(r"<noscript>.*?</noscript>", "", bare, flags=re.S | re.I), re.I):
        return "it uses <img>, where AMP allows only <amp-img>"
    if own := re.search(r"<script(?![^>]*(?:cdn\.ampproject\.org|application/(?:ld\+)?json|text/plain))[^>]*>", bare, re.I):
        return f"it holds a script of its own ({own.group(0)[:60]})"
    if not re.search(r"<link[^>]+rel=[\"']?canonical", bare, re.I):
        return "it names no canonical"
    return ""


def website_address(url, p, iss) -> None:
    objs = p.jsonld()[0]
    flat = [n for o in objs for n in (o.get("@graph") if isinstance(o.get("@graph"), list) else [o]) if isinstance(n, dict)]
    site = next((o for o in flat if "WebSite" in str(o.get("@type"))), None)
    said = normalize_url(site["url"], url) if site and isinstance(site.get("url"), str) and site["url"].strip() else ""
    if not said:
        return
    a, b = split_url(said), split_url(url)
    if is_preview(p, url):
        return
    if site_key(a.netloc) != site_key(b.netloc):
        iss.add("structured-data", "warn", "website-url-wrong", f"The WebSite markup says that the site lives at {said}, but this is {url}. Google takes the site's name from the markup only if the address is that of the homepage", url)
    elif a.path.rstrip("/") not in ("", b.path.rstrip("/")) and a.path.rstrip("/") != split_url(next((normalize_url(l.get("href", ""), url) or "" for l in p.link_rel("canonical")), "")).path.rstrip("/"):
        iss.add("structured-data", "warn", "website-url-wrong", f"The WebSite markup gives {path_of(said)} as the site's address. Google asks for the homepage's own address there: {b.scheme}://{b.netloc}/", url)
    elif a.scheme == "http" and b.scheme == "https" or a.netloc != b.netloc:
        iss.add("structured-data", "info", "website-url-wrong", f"The WebSite markup says {said}, the homepage is {url}: write the address exactly as people reach it", url)


# ---------------------------------------------------------------- across the pages

def _shared_end(titles: list[str]) -> tuple[str, bool]:
    """The part that all titles end or begin with, cut at a word."""
    def common(rows):
        n = 0
        while n < min(map(len, rows)) and len({r[n] for r in rows}) == 1:
            n += 1
        return rows[0][:n]
    front = common(titles)
    back = common([t[::-1] for t in titles])[::-1]
    back = back[back.find(" ") + 1:] if " " in back else ""
    return (back.strip(" |–—-·:"), True) if len(back) >= len(front) else (front.strip(" |–—-·:"), False)


def site_checks(root: str, html_pages: dict, sitemap_urls: dict, video_pages: set, complete: bool, issues) -> None:
    live = {u: p for u, p in html_pages.items() if not p.get("noindex") and not p.get("forwards_to")}
    facts = {u: p.get("_onpage") or {} for u, p in live.items()}
    titles = [" ".join(p["title"].split()) for p in live.values() if p.get("title")]
    if len(set(titles)) >= 4:
        for group in ([t for u, p in live.items() if u.rstrip("/") != root.rstrip("/") and (t := " ".join((p.get("title") or "").split()))],):
            if len(set(group)) >= 4:
                part, at_end = _shared_end(list(dict.fromkeys(group)))
                if len(part) >= 38 and len(words(part)) >= 5:
                    issues.add("titles", "info", "titles-boilerplate", f"Every page title {'ends' if at_end else 'begins'} with the same {len(part)} characters: '{part[:90]}'. Google asks for a short part of that kind, such as the name alone: the rest crowds out what the page is about")
    rows = [(u, set(words(p["description"]))) for u, p in live.items() if len(words(p.get("description") or "")) >= 8]
    if len(rows) >= 4:
        alike = [u for u, w in rows if sum(len(w & x) >= 0.8 * len(w | x) for v, x in rows if v != u) >= 3]
        alike = [u for u in alike if sum((live[u]["description"] or "").lower() == (p.get("description") or "").lower() for p in live.values()) == 1]
        if len(alike) >= 4:
            issues.add("titles", "info", "descriptions-alike", f"{len(alike)} descriptions are one sentence with a word or two changed, e.g. '{live[alike[0]]['description'][:80]}' ({', '.join(path_of(u) for u in alike[:4])}). Google then rather takes a piece of the text: say for each page what only it has", alike[0])
    gates = [u for u, f in facts.items() if f.get("age")]
    if gates and (len(gates) >= 2 or any(split_url(u).path in ("", "/") for u in gates)):
        issues.add("crawlability", "warn", "age-gate-blocks-text", f"{len(gates)} page{'s' if len(gates) > 1 else ''} answer{'' if len(gates) > 1 else 's'} with nothing but the question for the visitor's age ('{facts[gates[0]]['age'][:60]}'): Google can't press the button and sees only that. Send the page's text and lay the question over it", gates[0])
    films = [u for u, f in facts.items() if f.get("film") and u.rstrip("/") not in video_pages]
    if films:
        issues.add("structured-data", "info", "video-no-markup", f"{', '.join(path_of(u) for u in films[:4])} show{'s' if len(films) == 1 else ''} a video ({facts[films[0]]['film'][:60]}) that no VideoObject markup, video sitemap or og:video describes. With name, thumbnailUrl and uploadDate Google can show it as a video", films[0])
    unknown = [u for u, f in facts.items() if f.get("stranger")]
    if unknown:
        issues.add("ai-readable", "info", "author-not-introduced", f"'{facts[unknown[0]]['stranger']}' under {path_of(unknown[0])} leads nowhere: no page and no line say who that is" + (f" (the same under {', '.join(path_of(u) for u in unknown[1:6])}{' …' if len(unknown) > 6 else ''})" if len(unknown) > 1 else "")
                   + ". Google's guide asks for a byline that leads to more about the author: link the name to a page about that person", unknown[0])
    posts = sorted((u for u, f in facts.items() if f.get("article")), key=lambda u: not ARTICLE_PATH.search(split_url(u).path))
    if len(posts) >= 1 and not any(re.search(r"max-image-preview", facts[u].get("robots") or "") for u in facts):
        issues.add("preview-images", "info", "large-previews-not-allowed", f"No article allows a large preview picture (e.g. {path_of(posts[0])}): Google Discover shows wide pictures only with <meta name=\"robots\" content=\"max-image-preview:large\">. Add it to all articles", posts[0])
    logins = [u for u, f in facts.items() if f.get("login")]
    if logins:
        issues.add("crawlability", "info", "login-page-open", f"{path_of(logins[0])} is a page to sign in on and may be shown in Google. Nobody searches for it on purpose: give it a noindex", logins[0])
    if complete and len(live) >= 4 and not any(f.get("about") for f in facts.values()):
        issues.add("ai-readable", "info", "no-about-page", "No page links to anything like 'About us', 'Our story' or 'Team'. Google's guide asks whether people can see who is behind a site, and AI answers look there too: add such a page and link it from the footer")
    shops = [u for u, f in facts.items() if f.get("cart")]
    if len(shops) >= 2 and not any(f.get("after_sale") for f in facts.values()):
        issues.add("ai-readable", "info", "shop-no-returns", f"The shop sells ({path_of(shops[0])}), but no page links to delivery, returns or terms. Buyers look for that first, and Google shows delivery and return details beside products: write a page for each and link it from the footer", shops[0])
    if facts and len(facts) >= 3 and not any(f.get("validators") for f in facts.values()):
        issues.add("crawlability", "info", "no-change-signal", "No page comes with an ETag or Last-Modified header, so crawlers have to fetch every page in full to learn whether it has changed. Let the server send one of them, and answer 304 when nothing is new")
    # ---------- languages
    lists = {u: {c.lower(): (t or "").rstrip("/") for c, t in ((p.get("_checks") or {}).get("alternates") or {}).items()} for u, p in live.items()}
    with_list = {u: a for u, a in lists.items() if len(a) >= 2}
    if with_list:
        lone = [u for u, a in with_list.items() if not any(t and t != u.rstrip("/") and t in {x.rstrip("/") for x in facts[u].get("languages_shown") or []} for c, t in a.items())]
        if len(lone) == len(with_list):
            issues.add("crawlability", "info", "versions-not-linked", f"The pages name their other language versions in hreflang, but none of them has a normal link there (e.g. {path_of(lone[0])}). People who land on the wrong version can't get to theirs: add a small language menu with real links", lone[0])
        full = [u for u, a in with_list.items() if len([c for c in a if c != "x-default"]) >= 3]
        if full and not any("x-default" in a for a in lists.values()):
            issues.add("crawlability", "info", "hreflang-no-default", f"There are {len([c for c in with_list[full[0]] if c != 'x-default'])} language versions, but no x-default: Google doesn't know which one to show people who speak none of these. Add hreflang=\"x-default\" for the page meant for everybody else", full[0])
        for u, a in with_list.items():
            other = next((v for v in a.values() if v and v != u.rstrip("/") and (lists.get(v) or lists.get(v + "/"))), None)
            b = (lists.get(other) or lists.get(other + "/")) if other else None
            if b and u.rstrip("/") in b.values() and set(a.values()) != set(b.values()) and len(b) >= 2:
                gone = sorted(set(a.values()) ^ set(b.values()))[0]
                issues.add("crawlability", "warn", "hreflang-lists-differ", f"{path_of(u)} and {path_of(other)} are versions of one page, but only one of them names {path_of(gone) if same_site(gone, root) else gone} as well. Each version needs the same full list, or Google drops the pair that isn't confirmed", u)
                break
    else:
        folder = lambda u: (re.match(r"/([a-z]{2})(?:-[a-z]{2})?(?=/|$)", split_url(u).path, re.I) or [None, ""])[1].lower()  # noqa: E731
        by = defaultdict(list)
        for u, p in live.items():
            code, lang = folder(u), (p.get("lang") or "")[:2].lower()
            if lang and (not code or code == lang):
                by[lang].append(u)
        many = {k: v for k, v in by.items() if len(v) >= 2 or any(folder(u) for u in v)}
        if len(many) >= 2 and any(folder(u) for v in many.values() for u in v) and not issues.notes.get("alternates"):
            few = min(many, key=lambda k: len(many[k]))
            most = max(many, key=lambda k: len(many[k]))
            issues.add("crawlability", "info", "hreflang-missing", f"The site has pages in {len(many)} languages ({', '.join(sorted(many))}), e.g. {path_of(many[most][0])} and {path_of(many[few][0])}, but nothing tells Google which belong together. Add hreflang lines to each pair, in the head or in the sitemap", many[few][0])
    asked = Counter()
    where = {}
    for u, p in live.items():
        for l in p.get("links", []):
            m = re.search(r"[?&](?:lang|language|locale|hl|lng|sprache|langue|idioma)=([a-z]{2}(?:[-_][a-z]{2})?)\b", l, re.I)
            if m:
                asked[m.group(1).lower()] += 1
                where.setdefault("u", (u, l))
    if len(asked) >= 1 and where:
        u, l = where["u"]
        issues.add("crawlability", "info", "languages-by-parameter", f"The other languages hang on a parameter ({path_of(l)[:60]}). Google advises against that: people and search engines can't tell the versions apart. Give each language a folder (/de/) or a subdomain of its own", u)
