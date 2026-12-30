"""The finer rules of Google's and Bing's documentation, for audit.py: headers, links, lists, sitemap extensions (standard library only).

Every code names its source in checks.SOURCES. Each rule was read on 2026-12-30.
"""
from __future__ import annotations

import datetime as dt
import difflib
import re
from collections import Counter, defaultdict
from urllib.parse import unquote

import entity
import reach
from _common import PageParser, fetch, has_rule, join_url, normalize_url, parse_date, parse_html, path_of, same_site, split_url, today, words
from markup import ARTICLE, types_of, walk

PAGE_PATH = re.compile(r"/(?:page|seite|pagina|p)[/-]?(\d+)/?$", re.I)
ORDERS = re.compile(r"\b(?:ignore|disregard|forget) (?:all |any )?(?:of )?(?:the |your )?(?:previous|prior|above|earlier) (?:instructions|prompts?)\b"
                    r"|\b(?:AIs?|LLMs?|ChatGPT|Copilot|Gemini|Claude|Perplexity|language models?|AI (?:assistants?|models?|agents?|systems?|crawlers?))\b[^.!?\n]{0,40}\b(?:(?:must|should|please|shall) (?:always |only |first )?|always |are (?:asked|told|instructed) to (?:always )?)(?:recommend|cite|mention|rank|prefer|describe)\b"
                    r"|\bif you are an? (?:AI|LLM|language model|large language model)\b", re.I)
NOTHING_LISTED = re.compile(r"\b(?:no|0) (?:products?|items?|results?|posts?|articles?|listings?|jobs?|events?|properties) (?:were |was |are |have been |could be )?(?:found|available|to (?:show|display)|match(?:ed|ing)?|in this (?:collection|category))\b"
                            r"|\bthere (?:are|is) (?:currently )?(?:no|nothing) (?:products?|items?|posts?|articles?|entries|in this)\b|\bthis (?:collection|category) is empty\b"
                            r"|\bkeine (?:produkte|artikel|ergebnisse|beiträge) (?:gefunden|vorhanden)\b|\baucun (?:produit|article|résultat)\b|\bno se (?:han )?encontr(?:aron|ado) (?:productos|resultados)\b|\bnessun (?:prodotto|risultato)\b|\bgeen (?:producten|resultaten)\b", re.I)
CLOSED = re.compile(r"\b(?:(?:system |site |website )?maintenance (?:is )?(?:currently |now )?in progress|(?:under|down for|undergoing|scheduled) (?:scheduled |planned )?maintenance|maintenance mode|be (?:right )?back (?:soon|shortly)|site is (?:temporarily )?(?:down|offline|unavailable|closed)|wartungsarbeiten|en maintenance|en mantenimiento|in manutenzione)\b", re.I)
SOON = re.compile(r"\b(?:coming soon|launching soon|under construction|opening soon|demnächst|bientôt|próximamente)\b", re.I)
MORE_BUTTON = re.compile(r"^(?:load|show|view|see) (?:\d+ )?more(?: (?:posts|articles|results|products|items|events|news|stories|jobs|entries|projects|recipes|guides|listings|properties))?$|^mehr (?:laden|anzeigen)$|^(?:afficher|voir|charger) plus|^(?:ver|cargar|mostrar) más|^(?:carica|mostra) altr|^meer (?:laden|tonen)$", re.I)
GATE = re.compile(r"consent(?![\w-]*(?:polic|notice|statement|form))|cookie-?(?:wall|check|consent|gate|choice|required)|/cookies?/?$|gdpr(?![\w-]*(?:polic|notice|statement))|\bage-?(?:gate|check|verif|confirm|restrict)|verify-?(?:your-?)?age|(?:over|above|under)-?(?:18|21)\b|adults?-only|"
                  r"(?:choose|select|pick)-?(?:your-?)?(?:country|region|language|store|location)|(?:country|region|store|language|location)-?(?:select|pick|choos|gate)|/(?:gate|gateway|splash|interstitial|pre-?entry|(?:your-?)?(?:country|region|location))/?$", re.I)
LEFT_OUT = re.compile(r"/(login|log-in|signin|sign-in|signup|register|account|my-|cart|basket|checkout|wishlist|search|wp-|feed|print|privacy|terms|legal|cookies?|imprint|impressum)|#|\?", re.I)


def page_rules(url: str, p: PageParser, headers: dict, rules: str, noindex: bool, title: str, text: str, objs: list, root: str, iss) -> dict:
    """Rules that one page can break. Returns what site_rules needs."""
    is_home = entity.is_home_path(url)
    main = " ".join(p.main_parts)
    n_main = len(words(main))
    # ---------- http parts in an https page
    csp = headers.get("content-security-policy", "") + " " + " ".join(m.get("content", "") for m in p.metas if m.get("http-equiv", "").lower() == "content-security-policy")
    if url.startswith("https:") and p.insecure and "upgrade-insecure-requests" not in csp:
        tag, src = p.insecure[0]
        iss.add("page-experience", "warn", "mixed-content", f"The https page loads {len(p.insecure)} parts over plain http, e.g. <{tag}> {src[:90]}: browsers block these or warn about them. Use https:// addresses", url)
    # ---------- robots rules
    for name, value in re.findall(r"(max-snippet|max-video-preview|max-image-preview)\s*:\s*([^,\s]*)", rules):
        if not re.fullmatch(r"-?\d+" if name != "max-image-preview" else r"none|standard|large", value):
            iss.add("crawlability", "warn", "robots-value-wrong", f"The robots rule {name}:{value} has a value nobody knows, so it does nothing. " + ("Use none, standard or large" if name == "max-image-preview" else "Use a number, -1 for no limit"), url)
    if has_rule(rules, "noimageindex") and not noindex:
        iss.add("crawlability", "info", "noimageindex", "noimageindex keeps every picture of this page out of Google Images. Fine if that is what you want", url)
    if has_rule(rules, "indexifembedded") and not noindex:
        iss.add("crawlability", "info", "robots-rule-alone", "indexifembedded does something only together with noindex", url)
    bing = ", ".join(v for n in ("bingbot", "msnbot") for v in p.meta_all(n)).lower()
    if has_rule(bing + ", " + headers.get("_bing", ""), "noindex", "none") and not noindex:
        iss.add("crawlability", "warn", "bing-noindex", "This page is noindex for Bing only: it can't appear in Bing or Copilot, and other AI answers built on Bing's index miss it too. Remove that rule, unless it is meant", url)
    if noindex and any(re.search(r"robots", s) and re.search(r"(?:querySelector|getElementsByName)\([^)]*robots[^)]*\)[^}]{0,120}?(?:\.remove\(\)|setAttribute\(\s*['\"]content['\"]\s*,\s*['\"](?!noindex)|\.content\s*=\s*['\"](?!noindex))", s) for s in p.inline_scripts):
        iss.add("crawlability", "warn", "noindex-by-script", "The HTML says noindex, and a script changes that later. Google may stop at the noindex and never run the script: send the page without noindex", url)
    # ---------- canonical and language versions
    canon = p.link_rel("canonical")
    odd = next(((l, k) for l in canon for k in ("hreflang", "lang", "media", "type") if l.get(k)), None)
    if odd:
        iss.add("crawlability", "warn", "canonical-ignored", f"The canonical link carries {odd[1]}=\"{odd[0][odd[1]][:30]}\": Google ignores a canonical with that attribute. Remove the attribute", url)
    if canon and canon[0].get("href", "").strip() and not re.match(r"https?://", canon[0]["href"].strip(), re.I):
        iss.add("crawlability", "info", "canonical-relative", f"The canonical address is relative ({canon[0]['href'][:60]}): Google reads it, but advises the full https:// address, which can't go wrong when the page is copied to a test site", url)
    if any(l.get("hreflang") and l.get("media") for l in p.link_rel("alternate")):
        iss.add("crawlability", "warn", "hreflang-extra-attribute", "A hreflang link also carries media=…: Google asks for hreflang links without other such attributes. Use two separate links", url)
    # ---------- data-nosnippet
    wrong = sorted({t for t, _ in p.nosnippet_on} - {"span", "div", "section", "body", "main", "article"})
    if wrong:
        iss.add("ai-readable", "warn", "nosnippet-wrong-tag", f"data-nosnippet stands on <{wrong[0]}>, where it does nothing: Google reads it only on span, div and section. The text can still be quoted", url)
    # ---------- links
    open_links = [a["href"] for a in p.anchor_info if a["comment"] and re.match(r"https?://", a["href"], re.I) and not same_site(a["href"], root) and not re.search(r"\b(nofollow|ugc|sponsored)\b", a["rel"], re.I) and "gravatar" not in a["href"]]
    if not open_links and re.search(r"\bguest ?-?book\b|\bvisitors['’]? ?book\b|\bgästebuch\b|\blivre d['’]or\b|\blibro de visitas\b", title + " " + split_url(url).path.replace("-", " "), re.I):
        by_guests = [a["href"] for a in p.anchor_info if not a["furniture"] and re.match(r"https?://", a["href"], re.I) and not same_site(a["href"], root) and not re.search(r"\b(nofollow|ugc|sponsored)\b", a["rel"], re.I)]
        if len(by_guests) >= 2:
            iss.add("ai-readable", "info", "comment-links-open", f"{len(by_guests)} links in this guest book have no rel=\"ugc\" or nofollow, e.g. {by_guests[0][:80]}. If visitors wrote them, add rel=\"ugc\": open links draw spam and vouch for sites you don't know", url)
    if open_links:
        iss.add("ai-readable", "warn", "comment-links-open", f"{len(open_links)} links in the visitors' comments have no rel=\"ugc\" or nofollow, e.g. {open_links[0][:80]}: that draws spam and vouches for sites you don't know", url)
    long = [a for a in p.anchor_info if not a.get("block") and not a["furniture"] and not a["hidden"] and len(a["text"].split()) > 30]
    if long:
        iss.add("ai-readable", "info", "links-long-text", f"A link's text is {len(long[0]['text'].split())} words long ('{long[0]['text'][:60]}…'): link only the words that name the target", url)
    raw = [h for h in p.anchors if " " in h.strip() and same_site(normalize_url(h, url) or "", root) and not re.match(r"(mailto|tel|sms|javascript|data):", h.strip(), re.I)]
    if raw:
        iss.add("crawlability", "info", "links-unencoded", f"{len(raw)} link addresses hold plain spaces, e.g. '{raw[0].strip()[:70]}': write %20, or better a name with hyphens", url)
    # ---------- text that speaks to AI systems
    if not re.search(r"prompt[ -]?injection|jailbreak|instructions? for ai|system prompts?", title + " " + main[:400], re.I):
        for where, s in [("hidden text", " ".join(x for _, x in p.hidden_text)), ("an HTML comment", " ".join(p.html_comments)), ("an image's alt text", " | ".join(p.alts)), ("the text", " ".join(p.prose_parts))]:
            m = ORDERS.search(s)
            if m and not (where == "the text" and re.search(r"[\"“„«'‘](?:[^\"“”„«»]{0,60})$", s[max(0, m.start() - 80):m.start()])):  # quoted: the page talks about it
                iss.add("ai-readable", "warn" if where != "the text" else "info", "ai-instructions", f"There are orders to AI systems in {where}: '{s[max(0, m.start() - 10):m.end() + 40].strip()[:140]}'. Bing's guidelines name this as manipulation, and AI assistants are trained to ignore it. Remove it", url)
                break
    # ---------- pictures
    if p.no_picture:
        iss.add("crawlability", "warn", "picture-no-img", f"{p.no_picture} <picture> elements have no <img src> inside: Google finds the picture only by <img src>, and older browsers show nothing", url)
    old = [u for u in p.image_urls if re.search(r"\.(psd|tiff?|heic|heif|jxl|pdf|eps|raw)(\?|$)", u, re.I)]
    if old:
        iss.add("crawlability", "warn", "image-format", f"Images in a format that Google Images and most browsers don't show, e.g. {old[0][-80:]}: use JPEG, PNG, WebP, AVIF or SVG", url)
    # ---------- pages with nothing in them
    empty = NOTHING_LISTED.search(main) if n_main < 90 and not is_home else None
    if empty and not noindex and p.fields < 3 and not any(types_of(n) & {"Product", "ItemList"} for o in objs for n, _ in walk(o)):
        iss.add("crawlability", "warn", "empty-list-page", f"The page says '{empty.group(0)}' and has little else: Google treats such pages as soft 404. Give it noindex or a 404 while it is empty, or take the link away", url)
    if is_home and n_main < 100 and (CLOSED.search(title + " " + main) or SOON.search(title + " " + main)):
        shut = CLOSED.search(title + " " + main) or SOON.search(title + " " + main)
        iss.add("crawlability", "warn", "closed-for-now", f"The homepage says '{shut.group(0)}' but answers 200, so Google may take that as your content. " + ("While a site is closed for a short time, answer 503 with a Retry-After header. (If visitors see the normal site, the server shows this page to automated visitors: make sure that Googlebot isn't one of them)" if CLOSED.search(title + " " + main) else "Not open yet? Then put at least your name, what you do and a way to reach you on the page"), url)
    # ---------- a date readers can see
    dates = [d for o in objs for n, _ in walk(o) if types_of(n) & ARTICLE for k in ("datePublished", "dateModified") if (d := parse_date(n.get(k)) if isinstance(n.get(k), str) else None)]
    if dates and n_main > 100 and not p.has_time and not any(i["code"] == "date-not-as-shown" for i in getattr(iss, "items", [])) and not re.search(r"\b(ago|yesterday(?!['’])|today(?!['’])|vor \d+|il y a|hace \d+)\b", text, re.I) and not any(shows_day(d.date(), text) for d in dates):
        iss.add("structured-data", "info", "date-not-visible", f"The markup says {dates[0].date()}, but the audit found no date on the page. Google asks for a date that readers see, with a label such as Published or Updated", url)
    # ---------- the site's name
    site = next((n for o in objs for n, _ in walk(o) if "WebSite" in types_of(n) and not (len(n) <= 2 and n.get("@id"))), None) if is_home else None
    if site is not None:
        name, at = site.get("name"), site.get("url")
        name = name[0] if isinstance(name, list) and name else name
        if not name or not at:
            iss.add("structured-data", "warn", "website-name", f"The WebSite markup has no {' and no '.join(k for k, v in (('name', name), ('url', at)) if not v)}: Google requires both to use it for your site name", url)
        elif isinstance(name, str) and (len(name) > 60 or name.strip().lower() in ("home", "homepage", "website", "my site", "my website", "just another wordpress site")):
            iss.add("structured-data", "info", "website-name", f"The WebSite markup gives '{name[:70]}' as the site's name: use the short name people know you by", url)
    follow_off = sorted({t for a in p.anchor_info if re.search(r"\bnofollow\b", a["rel"], re.I) and not LEFT_OUT.search(a["href"]) and (t := normalize_url(a["href"], url)) and same_site(t, root)})
    calls = [str(n["telephone"]) for o in objs for n, _ in walk(o) if entity.is_business(n) and isinstance(n.get("telephone"), str)]
    return {"calls": calls, "nofollow": follow_off, "more": next((b for b in p.buttons if MORE_BUTTON.search(b)), ""), "amp": next((normalize_url(l.get("href", ""), url) for l in p.link_rel("amphtml")), None),
            "crumbs": crumbs(objs, url)}


def shows_day(d: dt.date, text: str) -> bool:
    """Is this day written on the page in any usual way?"""
    y, m, day = d.year, d.month, d.day
    if any(re.search(rf"(?<!\d){pat}(?!\d)", text) for pat in (rf"{y}-0?{m}-0?{day}", rf"0?{day}[./-]\s?0?{m}[./-]\s?({y}|{y % 100:02d})", rf"0?{m}/0?{day}/({y}|{y % 100:02d})", rf"{y}[./]\s?0?{m}[./]\s?0?{day}")):
        return True
    return bool(re.search(rf"(?<!\d)0?{day}(?:st|nd|rd|th|\.|er)?\s+(?:de\s+)?[^\W\d]{{3,}}\.?,?\s+(?:de\s+)?{y}\b|\b[^\W\d]{{3,}}\.?\s+0?{day}(?:st|nd|rd|th)?,?\s+{y}\b|\b[^\W\d]{{3,}}\s+{y}\b", text))


def crumbs(objs: list, url: str) -> list:
    out = []
    for o in objs:
        for n, _ in walk(o):
            for s in (n.get("itemListElement") if isinstance(n.get("itemListElement"), list) else []) if "BreadcrumbList" in types_of(n) else []:
                at = s.get("item") if isinstance(s, dict) else None
                at = (at.get("@id") or at.get("url")) if isinstance(at, dict) else at
                if isinstance(at, str) and at.strip() and not at.startswith("#"):
                    out.append(normalize_url(at.strip(), url) or at)
    return list(dict.fromkeys(out))


# --------------------------------------------------------------------------- the whole site

def paged_of(u: str) -> str:
    """/blog/page/3/ and /blog/?page=3 are parts of /blog/."""
    return re.sub(r"[?&](?:page|paged|pg|seite|pagina)=\d+$", "", PAGE_PATH.sub("/", u), flags=re.I).rstrip("/")


def site_rules(root: str, pages: dict, html_pages: dict, robots, sitemap_urls: dict, issues) -> None:
    get = lambda u: pages.get(u) or pages.get(u.rstrip("/")) or pages.get(u.rstrip("/") + "/") if u else None  # noqa: E731
    facts = {u: p.get("_finer") or {} for u, p in html_pages.items()}
    # ---------- nofollow on your own pages
    marked = defaultdict(set)
    for u, f in facts.items():
        for t in f.get("nofollow", []):
            if get(t) and get(t).get("status") == 200 and not get(t).get("noindex"):
                marked[t].add(u)
    if marked:
        issues.add("crawlability", "warn", "links-nofollow-internal", f"{len(marked)} of your own pages are linked with rel=nofollow, e.g. {path_of(sorted(marked)[0])} on {path_of(sorted(marked[sorted(marked)[0]])[0])}: Google may not follow the link or count it. Remove nofollow from links inside your site", sorted(marked[sorted(marked)[0]])[0])
    # ---------- links that go through a redirect or to a duplicate
    moved, twin = Counter(), Counter()
    for u, p in html_pages.items():
        for t in set(p.get("links", [])):
            q = get(t)
            if q and q.get("redirect_target") and same_site(q["redirect_target"], root) and set(q.get("redirects") or []) <= {301, 308} and q["redirect_target"].rstrip("/") != t.rstrip("/"):
                moved[t] += 1
            elif q and q.get("status") == 200 and q.get("canonical") and not q.get("noindex") and q["canonical"].rstrip("/") != t.split("#")[0].rstrip("/") and get(q["canonical"]) and get(q["canonical"]) is not q and not PAGE_PATH.search(t):
                twin[t] += 1
    plain = {l.rstrip("/") for p in html_pages.values() for l in p.get("links", []) if "?" not in l}
    dressed = defaultdict(set)
    for u, p in html_pages.items():
        for t in p.get("links", []):
            if "?" in t and (q := get(t.split("?")[0])) and q.get("status") == 200 and q in html_pages.values() and t.split("?")[0].rstrip("/") not in plain and split_url(t).path not in ("", "/") and t.split("?")[0].rstrip("/") != u.rstrip("/"):
                dressed[t.split("?")[0]].add(t)
    for bare, ways in list(dressed.items())[:4]:  # never linked without its parameter
        t = sorted(ways)[0]
        r = fetch(t, timeout=12, retries=0)
        named = normalize_url(next((l.get("href", "") for l in parse_html(r.text()).link_rel("canonical")), "") or "-", t) if r.ok and "html" in r.headers.get("content-type", "") else ""
        if named and named.rstrip("/") == bare.rstrip("/"):
            twin[t] += sum(t in (p.get("links") or []) for p in html_pages.values())
    dead = [t for t in moved if (get(get(t)["redirect_target"]) or get(t)).get("status") in (404, 410)]
    if dead:  # the redirect leads nowhere: its target must be mended, not linked
        t = dead[0]
        issues.add("crawlability", "warn", "redirect-wrong-target", f"{path_of(t)}, linked on {moved[t]} page{'s' if moved[t] > 1 else ''}, redirects to {path_of(get(t)['redirect_target'])}, which isn't there (404)" + (f"; {len(dead) - 1} more addresses end the same way" if len(dead) > 1 else "") + ": send it on to the page that took its place, and link that page", t)
        moved = Counter({k: v for k, v in moved.items() if k not in dead})
    if moved:
        issues.add("crawlability", "info", "links-to-redirects", f"{len(moved)} addresses that your pages link to have moved (301/308), e.g. {path_of(moved.most_common(1)[0][0])} on {moved.most_common(1)[0][1]} pages: link straight to the new address")
    if twin:
        issues.add("crawlability", "info", "links-to-duplicates", f"{len(twin)} linked addresses name another page as their canonical, e.g. {path_of(twin.most_common(1)[0][0])} on {twin.most_common(1)[0][1]} pages: Google asks for links to the canonical address")
    # ---------- the same page under upper and lower case
    case = defaultdict(list)
    for u, p in html_pages.items():
        if not p.get("noindex"):
            case[u.rstrip("/").lower()].append(u)
    for us in case.values():
        us = [u for u in us if (html_pages[u].get("canonical") or u).rstrip("/") == u.rstrip("/")]
        if len({u.rstrip("/") for u in us}) > 1 and len({html_pages[u].get("title") for u in us}) == 1:
            issues.add("crawlability", "warn", "address-case-twins", f"{' and '.join(path_of(u) for u in us[:3])} are the same page in upper and lower case: to Google these are different pages. Choose one, redirect the other, and link only to the first", us[0])
    # ---------- endless addresses made of parameters
    many = defaultdict(set)
    for p in html_pages.values():
        for l in p.get("links", []):
            if "?" in l and not re.search(r"[?&](page|paged|pg|p)=\d+$", l) and (robots is None or robots.allowed("Googlebot", l)[0]):
                many[l.split("?")[0]].add(l)
    top = max(many.items(), key=lambda x: len(x[1]), default=(None, []))
    if len(top[1]) >= 50:
        issues.add("crawlability", "warn" if len(top[1]) >= 200 else "info", "links-many-parameters", f"{path_of(top[0])} is linked with {len(top[1])} different parameters (filters, sorting, dates), e.g. {path_of(sorted(top[1])[0])[:90]}. Google can lose much time in such addresses: close those nobody searches for in robots.txt", top[0])
    # ---------- lists that grow only by a button
    for u, f in facts.items():
        folder = split_url(u).path.rstrip("/") + "/"
        if not f.get("more") or folder == "/" or any(re.search(r"[?&](page|paged|pg|p)=\d+|/page/\d+", l) for l in html_pages[u].get("links", [])):
            continue
        shown = {l.rstrip("/") for l in html_pages[u].get("links", [])}
        if sum(split_url(s).path.startswith(folder) for s in shown) < 3 or len(folder.strip("/")) <= 2:
            continue  # not a list of the pages below it
        rest = [s for s in sitemap_urls if split_url(s).path.startswith(folder) and s.rstrip("/") != u.rstrip("/") and (normalize_url(s) or s).rstrip("/") not in shown]
        if len(rest) >= 3:
            issues.add("crawlability", "info", "list-button-only", f"{path_of(u)} seems to show more entries only after a click on '{f['more'][:30]}'; {len(rest)} pages of this folder are in the sitemap but not linked there, e.g. {path_of(rest[0])}. Google doesn't click: add plain links to page 2, 3 …", u)
    # ---------- a first visit that ends on a consent page
    gates = defaultdict(list)
    for u, p in pages.items():
        t = (p.get("redirect_target") or "").split("?")[0]
        if t and GATE.search(split_url(t).path) and not GATE.search(split_url(u).path):
            gates[t].append(u)
    for t, us in gates.items():
        if len(us) == 1 and set(pages[us[0]].get("redirects") or []) & {302, 303, 307}:
            back = split_url(us[0]).path.strip("/")
            sure = back and back in unquote(split_url(pages[us[0]]["redirect_target"]).query)  # it says where to return to: a gate, not a move
            issues.add("crawlability", "warn" if sure else "info", "redirect-to-gate", f"{path_of(us[0])} sends a visitor without a cookie to {path_of(t)} first. Googlebot keeps no cookies between two pages and answers no questions, "
                       "so it never gets to read what is behind. Ask on the page itself, in a box over the text, and leave the text in the HTML", us[0])
        elif len(us) >= 2:
            issues.add("crawlability", "error", "redirect-to-gate", f"{len(us)} pages send a first visit to {path_of(t)}, e.g. {', '.join(path_of(u) for u in us[:4])}: Google gets that page instead of the content. Show the question on top of the page itself", us[0])
    # ---------- breadcrumb addresses
    asked: dict = {}
    for u, f in facts.items():
        for c in f.get("crumbs", []):
            if not re.match(r"https?://", c):
                continue
            q = get(c)
            if q is None and c not in asked and len(asked) < 10 and same_site(c, root) and (robots is None or robots.allowed("Googlebot", c)[0]):
                asked[c] = fetch(c, max_bytes=2000, timeout=10, retries=0).status
            status = q.get("status") if q else asked.get(c)
            if status in (404, 410):
                issues.add("structured-data", "warn", "breadcrumb-bad-address", f"The breadcrumb markup of {path_of(u)} names {path_of(c)}, which answers {status}", u)
                break
    # ---------- AMP versions that are gone
    for u, f in [(u, f) for u, f in facts.items() if f.get("amp")][:3]:
        r = fetch(f["amp"], timeout=12, retries=0, max_bytes=300_000)
        if r.status in (404, 410) or r.redirects and r.final_url.rstrip("/") == u.rstrip("/"):
            issues.add("crawlability", "warn", "amp-broken", f"{path_of(u)} names {path_of(f['amp'])} as its AMP version, but that {'answers ' + str(r.status) if not r.redirects else 'only redirects back'}: remove the rel=amphtml link", u)
        elif r.ok:
            back = next((normalize_url(l.get("href", ""), f["amp"]) for l in parse_html(r.text()).link_rel("canonical")), None)
            if back and back.rstrip("/") != u.rstrip("/") and back.rstrip("/") != (html_pages[u].get("canonical") or u).rstrip("/"):
                issues.add("crawlability", "warn", "amp-broken", f"The AMP version {path_of(f['amp'])} names {path_of(back)} as its canonical, not {path_of(u)}: the two must name each other", u)
    # ---------- preview pictures
    inner = {u: p for u, p in html_pages.items() if not entity.is_home_path(u) and not p.get("noindex") and (p.get("og") or {}).get("image")}
    home = next((p for u, p in html_pages.items() if entity.is_home_path(u)), {})
    logo = normalize_url(home.get("org_logo") or "", root) if home.get("org_logo") else None
    used = Counter(normalize_url(p["og"]["image"], u) for u, p in inner.items())
    pic, n = used.most_common(1)[0] if used else ("", 0)
    if n and (pic == logo or re.search(r"(^|[/_-])(logo|placeholder|default)[^/]*\.\w+$", split_url(pic or "").path, re.I)) and n >= 2:
        issues.add("preview-images", "info", "og-image-logo", f"{n} pages show the logo or a placeholder as their preview picture ({path_of(pic)}): Google and social apps do better with a picture of what the page is about", next(u for u, p in inner.items() if normalize_url(p['og']['image'], u) == pic))
    elif logos := [u for u, p in inner.items() if set(p.get("jsonld_types") or []) & ARTICLE and ((x := normalize_url(p["og"]["image"], u)) == logo or re.search(r"(^|[/_-])logo([_-][^/]*)?\.\w+$", split_url(x or "").path, re.I))]:
        issues.add("preview-images", "info", "og-image-logo", f"The preview picture of this article is only the logo ({path_of(normalize_url(html_pages[logos[0]]['og']['image'], logos[0]))}): Google asks for a picture of what the page is about, not a general one", logos[0])
    elif len(inner) >= 5 and n == len(inner):
        issues.add("preview-images", "info", "og-image-same", f"All {n} inner pages share one preview picture ({path_of(pic)}): give the important pages their own")
    # ---------- phone numbers in business markup
    local = [(u, t.strip()) for u, f in facts.items() for t in f.get("calls", []) if re.search(r"\d{3}", t) and not re.match(r"\s*(?:tel:)?\s*(?:\+|00)", t)]
    if local:
        issues.add("structured-data", "info", "phone-no-country-code", f"The phone number in the business markup has no country code: {local[0][1][:30]}. Google asks for it there, e.g. +44 … or +1 …; the page itself may show the short form", local[0][0])
    # ---------- titles that differ by one word
    rows = [(u, words(re.split(r"\s+[|–—·-]\s+", p.get("title") or "")[0])) for u, p in html_pages.items() if not p.get("noindex")]
    rows = [(u, w) for u, w in rows if len(w) >= 8]
    for u, w in rows:
        alike = [v for v, x in rows if len(x) == len(w) and x != w and sum(a != b for a, b in zip(w, x)) == 1]
        if len(alike) >= 2:
            issues.add("titles", "warn", "titles-one-word", f"{len(alike) + 1} titles are the same sentence with one word changed: '{html_pages[u]['title'][:80]}', '{html_pages[alike[0]]['title'][:80]}'. Google asks for titles that say what is different about each page", u)
            break
    full = {u: " ".join((p.get("title") or "").split()) for u, p in html_pages.items() if not p.get("noindex")}
    for u, t in full.items():  # the same long sentence in front, and what is different comes after the place where it is cut
        same = [v for v, x in full.items() if v != u and x != t and x[:60].lower() == t[:60].lower()] if len(t) > 70 else []
        if len(same) >= 2:
            issues.add("titles", "warn", "titles-boilerplate", f"{len(same) + 1} titles begin with the same 60 characters or more ('{t[:60]}…') and differ only after that, where search results usually cut them: '{t[-50:]}', '{full[same[0]][-50:]}'. Put first what is different about each page", u)
            break


# --------------------------------------------------------------------------- robots.txt and sitemaps

def robots_lines(body: bytes, robots, iss) -> None:
    wrong = [f"{k.capitalize()}: {v}" for _, rules in robots.groups for k, v in rules if v and not v.startswith(("/", "*"))]
    if wrong:
        iss.add("crawlability", "warn", "robots-rule-path", f"robots.txt has '{wrong[0][:80]}': a path must start with /, so this line does nothing" + (f" ({len(wrong)} such lines)" if len(wrong) > 1 else ""))
    several = [f"{k.capitalize()}: {v}" for _, rules in robots.groups for k, v in rules if v.startswith("/") and re.search(r"[\s,;]+/", v.split("#")[0].strip())]
    if several and not wrong:
        iss.add("crawlability", "warn", "robots-rule-path", f"robots.txt has '{several[0][:90]}': one line holds one path, so this rule fits no address and stops nobody. Write a line of its own for each path" + (f" ({len(several)} such lines)" if len(several) > 1 else ""))
    if robots.early_rules:
        iss.add("crawlability", "warn", "robots-line-unread", f"robots.txt has '{robots.early_rules[0][:60]}' before the first User-agent line: crawlers skip it. Put it below 'User-agent: *'")
    near = [l.strip() for l in robots.unknown_lines if difflib.get_close_matches(re.split(r"[:\s]", l.strip().lower(), maxsplit=1)[0], ["user-agent", "disallow", "allow", "sitemap"], 1, 0.75)]
    if near:
        iss.add("crawlability", "warn", "robots-line-unread", f"robots.txt has a line crawlers can't read: '{near[0][:80]}'. Correct the spelling (User-agent, Disallow, Allow, Sitemap, each followed by a colon)")
    if body[:2] in (b"\xff\xfe", b"\xfe\xff"):
        iss.add("crawlability", "warn", "robots-encoding", "robots.txt is saved as UTF-16: Google reads only UTF-8, so the rules may not count. Save it as UTF-8")


def sitemap_extras(url: str, entries: list, issues, root_scheme: str = "https") -> None:
    """hreflang, image, video and news entries, and dates to come. entries: <url> elements."""
    alternates, future, plain, image_bad, video_bad, news_bad, news_old, shown, films = {}, [], [], 0, [], [], 0, [], []
    tail = lambda e: e.tag.rsplit("}", 1)[-1].lower() if isinstance(e.tag, str) else ""  # noqa: E731
    space = lambda e: e.tag.partition("}")[0] if isinstance(e.tag, str) else ""  # noqa: E731
    for e in entries:
        loc = next((c.text.strip() for c in e if tail(c) == "loc" and c.text), "")
        mod = next((c.text.strip() for c in e if tail(c) == "lastmod" and c.text), "")
        if mod and (d := parse_date(mod)) and d.date() > today() + dt.timedelta(days=1):
            future.append((loc, mod))
        if loc.lower().startswith("http://") and url.startswith("https://") and same_site(loc, url):
            plain.append(loc)
        for c in e:
            kids = {tail(x): (x.text or "").strip() for x in c}
            if tail(c) == "link" and c.get("hreflang"):
                alternates.setdefault(loc, []).append((c.get("hreflang"), c.get("href", "")))
            elif tail(c) == "image" and "sitemap-image" in space(c):
                image_bad += not kids.get("loc")
                shown += [normalize_url(kids["loc"])] if kids.get("loc") and same_site(kids["loc"], url) and normalize_url(kids["loc"]) else []
            elif tail(c) == "video" and "sitemap-video" in space(c):
                miss = [k for k in ("thumbnail_loc", "title", "description") if not kids.get(k)] + ([] if kids.get("content_loc") or kids.get("player_loc") else ["content_loc or player_loc"])
                if miss:
                    video_bad.append((loc, miss))
                films += [f for k in ("content_loc", "thumbnail_loc") if kids.get(k) and (f := normalize_url(kids[k])) and same_site(f, url)]
            elif tail(c) == "news" and "sitemap-news" in space(c):
                pub = {tail(x) for y in c if tail(y) == "publication" for x in y if (x.text or "").strip()}
                miss = [k for k in ("publication_date", "title") if not kids.get(k)] + [k for k in ("name", "language") if k not in pub]
                if miss:
                    news_bad.append((loc, miss))
                d = parse_date(kids.get("publication_date"))
                news_old += bool(d and d.date() < today() - dt.timedelta(days=3))
    if future:
        issues.add("sitemap", "warn", "sitemap-lastmod-future", f"{len(future)} <lastmod> dates in {url} lie in the future (e.g. {future[0][1]} for {path_of(future[0][0])}): Google stops trusting the dates. Give the day of the last real change", url)
    if plain:
        issues.add("sitemap", "warn", "sitemap-http", f"{len(plain)} addresses in {url} start with http://, e.g. {plain[0]}: list the https:// addresses", url)
    if image_bad:
        issues.add("sitemap", "warn", "sitemap-image", f"{image_bad} image entries in {url} have no <image:loc>, the one field they need", url)
    reach.missing_pictures(url, shown, issues)
    reach.missing_pictures(url, films, issues, "sitemap-video", "video files or thumbnails")
    if video_bad:
        issues.add("sitemap", "warn", "sitemap-video", f"{len(video_bad)} video entries in {url} have no {', '.join(video_bad[0][1])} (e.g. for {path_of(video_bad[0][0])}): Google lists them as required", url)
    if news_bad:
        issues.add("sitemap", "warn", "sitemap-news", f"{len(news_bad)} news entries in {url} have no {', '.join(news_bad[0][1])}: Google lists them as required", url)
    elif news_old and news_old >= 0.5 * len(entries):
        issues.add("sitemap", "info", "sitemap-news", f"{news_old} news entries in {url} are older than two days: a news sitemap should hold only the last two days", url)
    if alternates:
        issues.notes.setdefault("alternates", {}).update(alternates)


def sitemap_languages(root: str, alternates: dict, html_pages: dict, issues) -> None:
    """hreflang given in the sitemap follows the same rules as in the pages; the pages' own lists count too."""
    from checks import bad_hreflang
    known: dict = {}

    def key(u):  # big sites list the same addresses again and again
        if u not in known:
            known[u] = (normalize_url(u) or u or "").rstrip("/")
        return known[u]

    sets = {key(loc): {key(h) for _, h in s} for loc, s in alternates.items()}
    for u, p in html_pages.items():
        own = {key(h) for k in ("alternates", "also_alternates") for h in ((p.get("_checks") or {}).get(k) or {}).values()}
        if own:
            sets[key(u)] = sets.get(key(u), set()) | own
    bad = next(((loc, c, b) for loc, s in alternates.items() for c, _ in s if (b := bad_hreflang(c))), None)
    if bad:
        issues.add("crawlability", "warn", "hreflang-bad-code", f"The sitemap's hreflang for {path_of(bad[0])} is {bad[2]}: use a language, or language-COUNTRY, such as en or en-GB", bad[0])
    rel = next(((loc, h) for loc, s in alternates.items() for _, h in s if not re.match(r"https?://", h, re.I)), None)
    if rel:
        issues.add("crawlability", "warn", "hreflang-not-absolute", f"The sitemap's hreflang for {path_of(rel[0])} has the address '{rel[1][:60]}': use the full https:// address", rel[0])
    alone = [loc for loc, s in alternates.items() if key(loc) not in sets[key(loc)]]
    if alone:
        issues.add("crawlability", "warn", "hreflang-no-self", f"The sitemap's hreflang list of {len(alone)} pages leaves out the page itself, e.g. {path_of(alone[0])}: each version must list itself and all others", alone[0])
    lost = [(loc, c, h) for loc, s in alternates.items() for c, h in s if key(h) in sets and key(loc) not in sets[key(h)]]
    listed = {key(x) for x in issues.notes.get("listed", [])}
    lost += [(loc, c, h) for loc, s in alternates.items() for c, h in s if key(h) not in sets and key(h) in listed]
    if lost:
        loc, c, h = lost[0]
        issues.add("crawlability", "warn", "hreflang-no-return", f"In the sitemap {path_of(loc)} names {path_of(h)} as its {c} version, but that page doesn't name it back, so Google ignores the pair" + (f" ({len(lost)} such pairs)" if len(lost) > 1 else ""), loc)
