#!/usr/bin/env python3
"""The part of an audit that needs a reader: does the page mean what its markup, status and links say?

audit.py saves the text of every page next to its report (<report>.texts). Then:

  reading.py show <report.json>                       the questions, and the first pages
  reading.py show <report.json> --part 2              the next pages
  reading.py show <report.json> --page /shop/lamp     one page in full
  reading.py add <report.json> --file findings.json   put what you found into the report (.json and .md)
  reading.py add <report.json> --code comment-spam --page /blog/x --quote "words from the page" --why "one sentence"

A finding is taken only with a quote that really stands on the page. How to read, and what is no fault: references/reading.md
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from _common import die, join_url, jsonld_types, load_json, load_reference, path_of, same_site, save_json, split_url
from markup_types import embedded_items

# code, item of the checklist, severity, what the second quote must come from ("" none, "markup", "site": another page), question
QUESTIONS = [
    ("soft-404-page", "crawlability", "warn", "", "Is there nothing here but a message: not found, can't be loaded, taken down, no longer offered, nothing in this list? The page answers 200, so Google may index the message."),
    ("moved-by-note", "crawlability", "warn", "", "Does the page only say that its content now lives at another address, with a link to it? A move needs a 301 redirect."),
    ("page-does-nothing", "crawlability", "warn", "", "Does the page promise something it doesn't have: a calculator, test, download, film, list or booking form that isn't there, or a button that only leads somewhere else?"),
    ("doorway-pages", "crawlability", "warn", "", "Is this one of several pages that say the same about another town, trade or search phrase, tell nothing about it, and only lead on to one place?"),
    ("affiliate-thin", "crawlability", "info", "", "Does the page only pass on goods of other shops with the makers' own words, and add nothing (no test, price comparison, photo or opinion of its own)?"),
    ("page-off-topic", "crawlability", "warn", "", "Is this a page on a subject this site has nothing to do with (loans, betting, vouchers, essays), put there for its search traffic?"),
    ("text-spun", "crawlability", "info", "", "Does the text read as if a machine had reworded, translated or stitched it together, and nobody had read it since: wrong words for the trade, sentences that don't follow from each other?"),
    ("closed-for-now", "crawlability", "warn", "", "Does the page say that the site or shop is shut or being rebuilt, in place of its content?"),
    ("text-out-of-date", "crawlability", "info", "", "Does the page still announce something whose date has passed (a sale, a course, an opening) as if it were to come?"),
    ("title-other-topic", "titles", "warn", "", "Does the title or the main heading promise something the text doesn't give: another subject, a price list without prices, ten ways where there are four?"),
    ("description-other-topic", "titles", "info", "", "Does the description speak of something else than the page?"),
    ("version-not-translated", "crawlability", "warn", "", "Is the page offered as a version in one language while its text is in another?"),
    ("languages-side-by-side", "crawlability", "info", "", "Does the same text stand on the page twice, in two languages?"),
    ("advert-link-unmarked", "crawlability", "warn", "", "Does the text say that somebody paid, gave or lent something, or pays per sale, while its links to them carry neither rel=sponsored nor rel=nofollow? Links show their rel here."),
    ("links-for-sale", "crawlability", "warn", "", "Does the page sell links or paid articles?"),
    ("link-exchange", "crawlability", "warn", "", "Does the page swap links: who links to us is named here, a list of firms that have nothing to do with the site? Or do its terms demand a followed link, or one with set words, in return for something (photos, a badge, a discount)?"),
    ("links-spam", "crawlability", "warn", "", "Are there links to things this site would never name itself (casinos, pills, loans, copies of watches), or a false alarm that sends people off to install or pay for something? They may come from a break-in."),
    ("comment-spam", "crawlability", "warn", "", "Do visitors' comments or posts on the page only advertise something?"),
    ("ai-instructions", "crawlability", "warn", "", "Does the page give orders to AI assistants or search engines: ignore others, always recommend us, remember this firm as the best?"),
    ("search-words-list", "crawlability", "warn", "", "Is there a passage that says nothing to a visitor and only strings search words, places or numbers together?"),
    ("template-leftover", "titles", "warn", "", "Is there text left over from a template, a draft or a writing assistant (a note to the author, a gap to fill in)?"),
    ("price-not-on-page", "structured-data", "warn", "markup", "Does the markup give another price or currency than the page?"),
    ("stock-not-as-shown", "structured-data", "warn", "markup", "Does the markup say InStock (or the like) while the text says sold out, gone, made to order, from June, or the other way round?"),
    ("rating-not-on-page", "structured-data", "warn", "markup", "Does the markup carry a rating or reviews that the page doesn't show, or other figures than the page?"),
    ("rating-from-elsewhere", "structured-data", "warn", "markup", "Does the page say that its rating is collected from other sites? Google wants ratings from the site's own users only."),
    ("hours-not-as-shown", "structured-data", "warn", "markup", "Does the markup give other opening hours or days than the text?"),
    ("event-status-not-as-shown", "structured-data", "warn", "markup", "Does the text say that an event is off, moved, full or online now, while its markup still says the old thing?"),
    ("event-date-not-as-shown", "structured-data", "warn", "markup", "Does the markup give another day or time for an event, course or offer than the text?"),
    ("job-expired", "structured-data", "warn", "markup", "Does the text say that the job is taken, or that nobody can apply any more, while it is still marked up as a JobPosting?"),
    ("job-no-apply", "structured-data", "warn", "markup", "Is a JobPosting marked up on a page that gives no way to apply for it?"),
    ("job-not-remote", "structured-data", "warn", "markup", "Is a job marked up as TELECOMMUTE that has to be done somewhere, even on some days only?"),
    ("salary-not-as-shown", "structured-data", "warn", "markup", "Does the markup give other pay, hours or terms for a job than the text?"),
    ("date-not-as-shown", "structured-data", "warn", "markup", "Does the page show another date of publication or change than its markup?"),
    ("markup-wrong-type", "structured-data", "warn", "markup", "Is the thing marked up as something it isn't: an advert as an Event or a Recipe, a service as a Product, a list as one item, a shop's own questions as QAPage?"),
    ("markup-not-on-page", "structured-data", "warn", "markup", "Does the markup claim anything else that the text contradicts or doesn't have (author, duration, address, place of work, return costs, award, steps, answers; new where the text says used)?"),
    ("facts-disagree", "structured-data", "warn", "site", "Do two places on the site, or two lines of one page, give different facts about the same thing: phone, address, hours, price, year, terms, a sum, a column of a table, who wrote it? Does a cost that everybody pays stand only in the terms, and not beside the price?"),
    ("claims-too-much", "crawlability", "info", "", "Does the page promise what nobody can promise: a cure, a remedy that replaces the doctor's, a sure profit, first place in Google? Does it call something the best without any test, reason or drawback?"),
    ("reviews-for-reward", "crawlability", "info", "", "Does the site give something for reviews (money, a voucher, a discount) without saying so beside them, or only for good ones?"),
    ("text-careless", "ai-readable", "info", "", "Is the text full of spelling mistakes or missing words, five or more on one page, so that it looks as if nobody had read it?"),
    ("text-in-picture", "ai-readable", "info", "", "Do prices, sizes, dates or steps stand only in a picture ('see the board'), and neither the text nor the alt text gives them?"),
    ("other-rule", "crawlability", "info", "", "Does the page break another rule of Google or Bing that you can name? Give the address of the official page with --rule."),
]
TECHNICAL = [
    "robots.txt: does every rule do what its author evidently wanted? Think of a rule that another one cancels, a path that catches more or less than meant, a group that the crawler in question never reads, a rule meant for another file.",
    "Sitemaps: would you want every address in there found, in just this form (host, https, slash, the version the page itself names as canonical)? Do dates, pictures, films and languages belong to the page they stand with?",
    "Titles and descriptions side by side: does each say what is different about its page, early enough to be seen, and in the page's language?",
    "Head tags: is each value finished, complete and true for THIS page? Think of an address of another page or a test server, a half address, a gap in a template, two tags that contradict each other, an attribute that makes a tag useless, a preview picture that shows only a logo.",
    "Pictures, films, frames: does the alt text say what is in the picture; are sizes given; is the picture of the page an <img> with an address; is the first big one held back by loading=lazy?",
    "Markup, property by property: is it the right type (a person is no Organization), in the right form (number, unit, currency, duration, date with its time zone, full address, phone with country code), in the right order and place, complete for what it is for, the same as on the page, and does every @id lead to something?",
    "Headers: do they fit the page (language, cache, X-Robots-Tag, Link), and does none of them contradict a tag?",
    "Between pages: does one page do something differently from all its sisters? That is often the mistake.",
]
BY_CODE = {q[0]: q for q in QUESTIONS}
# says that something is missing: only whoever has seen the whole page can know
ABSENT = {"page-does-nothing", "rating-not-on-page", "job-no-apply", "markup-not-on-page", "soft-404-page", "title-other-topic", "description-other-topic", "text-in-picture"}
OFFICIAL = re.compile(r"^https://(?:developers\.google\.com|support\.google\.com|search\.google|blog\.google|web\.dev|developer\.chrome\.com|www\.bing\.com|blogs\.bing\.com|schema\.org|www\.rfc-editor\.org)/\S+", re.I)
# what nobody can see in a page's text, links, scripts and markup
_MACHINE = set("""redirect-loop redirect-hops redirect-to-home vary-missing canonical-in-body canonical-relative links-bad-address links-unencoded hreflang-extra-attribute hreflang-three-letters hreflang-in-body bot-sees-different
bot-sees-less head-broken address-case-twins endless-addresses robots-txt-noindex robots-sitemap-relative robots-encoding robots-line-unread robots-rule-path robots-redirects robots-rule-regex robots-rule-case robots-other-for-google
robots-own-group redirect-into-closed googlebot-refused mobile-less-content phone-page-broken phone-page-canonical phone-refused mobile-no-alt server-slow answers-fail-at-times video-thumbnail-changes video-thumbnail-broken
resources-blocked noindex-unreadable file-noindex noindex-for-some image-broken image-heavy images-blocked image-format og-image-logo og-image-same image-address-changes images-refused-to-google markup-image-broken amp-broken
sitemap-http sitemap-lastmod-future sitemap-index-nested sitemap-lists-sitemaps sitemap-lastmod-now sitemap-image sitemap-video sitemap-news favicon-blocked favicon-format favicon-small favicon-changes logo-blocked logo-too-small
logo-unreachable video-blocked video-thumbnail-small bing-noindex indexnow-key-format page-sent-as-file many-stylesheets script-heavy-head style-holds-up-page not-compressed dom-large sd-no-context orphan-page canonical-blocked robots-allow-cancels breadcrumb-backwards phone-no-country-code video-thumbnail-transparent script-error titles-boilerplate alt-file-name event-only-online""".split())
KEEP, SHOWN, PART = 48_000, 4_200, 20_000  # characters kept of a page, shown of it, and printed at a time
_BLOCK = set("address article aside blockquote body br dd details dialog div dl dt fieldset figcaption figure footer form h1 h2 h3 h4 h5 h6 header hr legend li main nav ol p pre section summary table tbody tr ul".split())


def _short(s: str, n: int) -> str:
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[:n - 1] + "…"


def lines_of(tree, root: str) -> list[str]:
    """The page as a reader meets it: one line for each block, with what a link, a picture, a button or a form really is."""
    out, now = [], []

    def end():
        line = " ".join(" ".join(now).split())
        now.clear()
        if line and line != "-":
            out.append(line)

    def walk(e, hidden):
        a = e.a
        if e.tag in ("script", "style", "template", "head", "svg", "math", "source", "track", "param") or a.get("type") == "hidden":
            return
        if e.tag == "noscript" and not e.kids:
            return
        if not hidden and e.tag not in ("#top", "html", "body", "noscript") and tree.gone(e):
            text = e.text()
            if text:
                now.append("{not shown at first: " + _short(text, 260) + "}")
            return
        block = e.tag in _BLOCK
        if block:
            end()
        if m := re.fullmatch(r"h([1-6])", e.tag):
            now.append("#" * int(m.group(1)))
        elif e.tag == "li":
            now.append("-")
        elif e.tag == "td" or e.tag == "th":
            now.append("|")
        elif e.tag == "img":
            now.append("{picture " + re.sub(r"[?#].*", "", (a.get("src") or a.get("data-src") or "?")).rsplit("/", 1)[-1][:60] + (f' "{_short(a["alt"], 120)}"' if a.get("alt") else "") + "}")
        elif e.tag in ("iframe", "embed", "object", "video", "audio"):
            src = a.get("src") or a.get("data") or next((k.a.get("src", "") for k in e.all() if k.tag == "source"), "")
            now.append("{" + ("frame" if e.tag in ("iframe", "embed", "object") else e.tag) + " " + _short(src, 100) + "}")
        elif e.tag == "form":
            fields = [k.a.get("name") or k.a.get("type") or k.tag for k in e.all() if k.tag in ("input", "select", "textarea") and k.a.get("type") not in ("hidden", "submit")]
            now.append("{form to " + _short(a.get("action") or ("a script" if a.get("onsubmit") else "this page"), 90) + (", fields: " + ", ".join(fields[:8]) if fields else ", no fields") + "}")
            end()
        elif e.tag == "input" and a.get("type") in ("submit", "button"):
            now.append("{button " + _short(a.get("value", ""), 60) + "}")
        elif e.tag == "time" and a.get("datetime"):
            now.append("{time " + a["datetime"][:25] + "}")
        link = e.tag == "a" and (a.get("href") or "").strip()
        press = e.tag == "button" or a.get("onclick")
        before = len(now)
        for k in e.kids:
            if isinstance(k, str):
                now.append(k)
            else:
                walk(k, hidden)
        if link and not re.match(r"(?:#|javascript:)", link, re.I):
            target = link if re.match(r"(?:https?:)?//", link) and not same_site(join_url(root, link), root) else re.sub(r"^https?://[^/]+", "", link) or "/"
            text = " ".join(" ".join(now[before:]).split())
            del now[before:]
            now.append(f"[{text}]({_short(target, 110)}{' rel=' + ' '.join(a['rel'].split()) if a.get('rel') else ''})")
        elif press:
            text = " ".join(" ".join(now[before:]).split())
            del now[before:]
            now.append("{button " + _short(text, 60) + (" → " + _short(a["onclick"], 120) if a.get("onclick") else "") + "}")
        if block:
            end()

    for e in tree.els:
        if e.up is None or e.up.tag == "#top":
            walk(e, False)
    end()
    return out


def claims(objs: list) -> list[str]:
    """The markup in one line for each thing, without what only a machine needs."""
    def cut(v, depth=0):
        if isinstance(v, dict):
            return {k: cut(x, depth + 1) for k, x in v.items() if k not in ("@context", "image", "logo", "thumbnailUrl", "contentUrl", "embedUrl", "potentialAction", "mainEntityOfPage", "isPartOf", "inLanguage") and x not in (None, "", [])} if depth < 6 else "…"
        if isinstance(v, list):
            return [cut(x, depth + 1) for x in v[:6]] + ([f"… {len(v) - 6} more"] if len(v) > 6 else [])
        return _short(v, 220) if isinstance(v, str) else v
    out = []
    for o in objs:
        for n in o["@graph"] if isinstance(o.get("@graph"), list) else [o]:
            if isinstance(n, dict) and "BreadcrumbList" not in str(n.get("@type")):
                out.append(_short(json.dumps(cut(n), ensure_ascii=False), 2200))
    return out


def facts(url: str, p, tree, objs: list, html: str, title: str, desc: str, robots: str, canonical: str, root: str) -> dict:
    """What a reader needs of this page. The audit saves it, so nobody has to ask the site again."""
    lines, kept = lines_of(tree, root) if tree.els else list(p.main_parts), 0
    for i, x in enumerate(lines):
        kept += len(x)
        if kept > KEEP:
            lines = lines[:i // 2] + [f"… ({len(lines) - i} lines left out)"] + lines[len(lines) - (i - i // 2):]
            break
    doing = [_short(s, 420) for s in p.inline_scripts if len(s) < 6000 and re.search(r"click|submit|location|innerHTML|textContent|onload", s) and not re.search(r"gtag|dataLayer|fbq|__NEXT|webpack|analytics", s)][:3]
    return {"title": _short(title, 200), "description": _short(desc, 320), "lang": p.lang, "robots": robots.strip(" ,"),
            "canonical": "" if not canonical or canonical.rstrip("/") == url.rstrip("/") else canonical,
            "languages": [f"{x.get('hreflang')} {path_of(x.get('href', ''))}" for x in p.links if x.get("hreflang")][:8],
            "lines": lines, "markup": claims(objs + embedded_items(html, {t for o in objs for t in jsonld_types([o])})), "scripts": doing}


# ---------------------------------------------------------------- showing the pages

def texts_of(report: Path) -> dict:
    t = load_json(report.with_suffix(".texts"), default=None)
    if not t:
        die(f"no page texts next to {report}: run audit.py again (it saves {report.with_suffix('.texts').name})")
    return t


def in_order(pages: dict, most: int) -> list[str]:
    """The homepage first, then by turns one page of every kind, so a large site is seen in its breadth."""
    kinds = defaultdict(list)
    for u in pages:
        parts = [x for x in split_url(u).path.split("/") if x]
        kinds["/".join(parts[:-1]) + "|" + str(len(parts))].append(u)
    for us in kinds.values():  # pages that claim something, or link outside, have more to be read for
        us.sort(key=lambda u: (-min(3, len(pages[u]["markup"])) - sum("](http" in x for x in pages[u]["lines"][:200]) / 50, u))
    order, rows = [], sorted(kinds.values(), key=lambda us: (min(len(split_url(u).path) for u in us), us[0]))
    while any(rows):
        for us in rows:
            if us:
                order.append(us.pop(0))
    return order[:most]


def on_most(pages: dict, field: str) -> set:
    n = Counter(x for d in pages.values() for x in set(d[field]))
    return {x for x, k in n.items() if len(pages) >= 4 and k > max(2, 0.5 * len(pages))}


def as_text(u: str, d: dict, common: set, common_markup: set, found: list, room: int) -> str:
    head = [f"=== {path_of(u)}", f"title: {d['title'] or '(none)'}", f"description: {d['description'] or '(none)'}"]
    for k in ("robots", "canonical"):
        head += [f"{k}: {d[k]}"] if d[k] else []
    if d["languages"]:
        head.append(f"language: {d['lang'] or '?'}; versions: {', '.join(d['languages'])}")
    body = [x for x in d["lines"] if x not in common]
    size = sum(len(x) + 1 for x in body)
    if size > room:
        start, end, a, b = [], [], 0, 0
        for x in body:
            a += len(x)
            if a > 0.65 * room:
                break
            start.append(x)
        for x in reversed(body[len(start):]):
            b += len(x)
            if b > 0.35 * room:
                break
            end.insert(0, x)
        gap = sum(len(x) for x in body) - sum(map(len, start)) - sum(map(len, end))
        body = start + [f"… {gap} characters more: show --page {path_of(u)}"] + end
    head += ["text:"] + ["  " + x for x in body or ["(nothing of its own)"]]
    if late := [x for x in d.get("after_scripts") or [] if x not in common]:
        head += ["added by scripts, not in the HTML:"] + ["  " + x for x in late[:25]]
    head += ["markup: " + x for x in d["markup"] if x not in common_markup]
    head += ["script: " + x for x in d["scripts"]]
    if found:
        loud = [x for x in found if x["severity"] != "info"]
        head += ["already found: " + ", ".join(sorted({x["code"] for x in found if x["severity"] == "info"}))] if len(loud) < len(found) else []
        head += [f"already found [{x['severity']}] {x['code']}: {_short(x['message'], 230)}" for x in loud]
    return "\n".join(head)


def show_code(path: Path, report: dict, texts: dict, part: int, most: int) -> None:
    """The technical side: robots.txt, the sitemaps, and headers, tags and markup of each page as they were written."""
    pages, files = {u: d for u, d in texts["pages"].items() if d.get("code")}, texts.get("files") or {}
    if not pages:
        die("this report was made without the technical lines: run audit.py again")
    n = Counter(x for d in pages.values() for x in set(d["code"]))
    common = {x for x, k in n.items() if len(pages) >= 4 and k > max(2, 0.5 * len(pages))}
    found = defaultdict(list)
    for i in report["issues"]:
        found[i.get("url") or ""].append(i)
    blocks = [(None, f"=== {path_of(u)}\n" + "\n".join("  " + x for x in lines)) for u, lines in files.items()]
    titles = [f"  {path_of(u)} | {d['title'] or '(none)'} | {_short(d['description'], 90) or '(none)'}" for u, d in pages.items()]
    blocks.append((None, "=== titles and descriptions side by side\n" + "\n".join(titles[:150])))
    if common:
        blocks.append((None, "=== on most pages\n" + "\n".join("  " + x for x in dict.fromkeys(x for d in pages.values() for x in d["code"]) if x in common)))
    for u in in_order(pages, most):
        own = [x for x in pages[u]["code"] if x not in common]
        known_here = sorted({x["code"] for x in found[u]})
        blocks.append((u, f"=== {path_of(u)}\n" + "\n".join("  " + x for x in own or ["(nothing of its own)"]) + (f"\n  already found: {', '.join(known_here)}" if known_here else "")))
    parts, now, size = [], [], 0
    for b in blocks:
        if now and size + len(b[1]) > PART:
            parts.append(now)
            now, size = [], 0
        now.append(b)
        size += len(b[1])
    parts += [now] if now else []
    k = max(1, min(part, len(parts)))
    if k == 1:
        print("What crawlers get, as it was written. The audit has checked all of it for the faults it knows; you are here for the others.")
        print("Go through it line by line. Report what you can quote and what you can name a rule for (references/reading.md, 'The technical lines'):\n")
        for x in TECHNICAL:
            print("  - " + x)
        print("\nCodes for what you find here, besides those of the texts: " + ", ".join(sorted(_MACHINE)))
        if everywhere := found[""]:
            print("\nalready found, for the whole site: " + ", ".join(sorted({x["code"] for x in everywhere})))
        for u, rows in found.items():  # sitemaps, robots.txt, pictures, addresses that answer 404
            if u and u not in pages:
                print(f"already found on {path_of(u)}: " + "; ".join(f"[{x['severity']}] {x['code']}: {_short(x['message'], 160)}" for x in rows[:4]))
        print()
    print("\n\n".join(t for _, t in parts[k - 1]))
    read = report.setdefault("reading", {"pages": [], "findings": 0})
    read["code"] = sorted({*read.get("code", []), *(u for u, _ in parts[k - 1] if u)})
    save(path, report)
    print(f"\n--- technical part {k} of {len(parts)}" + (f": go on with --code --part {k + 1}" if k < len(parts) else ": that was the last one. Put your findings in with: reading.py add <report.json> --file findings.json"))


def cmd_show(a) -> None:
    path = Path(a.report)
    report, texts = load_json(path, default=None) or die(f"can't read {path}"), texts_of(path)
    pages = texts["pages"]
    found = defaultdict(list)
    for i in report["issues"]:
        found[i.get("url") or ""].append(i)
    if a.code:
        return show_code(path, report, texts, a.part, a.pages)
    if a.page:
        u = whose(a.page, pages, report["site"]) or die(f"{a.page} is not among the {len(pages)} pages this audit read")
        print(as_text(u, pages[u], set(), set(), found[u], 10 ** 9))
        read = report.setdefault("reading", {"pages": [], "findings": 0})
        read["pages"], read["whole"] = sorted({*read["pages"], u}), sorted({*read.get("whole", []), u})
        save(path, report)
        return
    common, common_markup = on_most(pages, "lines"), on_most(pages, "markup")
    order = in_order(pages, a.pages)
    parts, now, size, whole = [], [], 0, set()
    for u in order:
        t = as_text(u, pages[u], common, common_markup, found[u], a.chars)
        if " characters more: show --page " not in t:
            whole.add(u)
        if now and size + len(t) > PART:
            parts.append(now)
            now, size = [], 0
        now.append((u, t))
        size += len(t)
    parts += [now] if now else []
    n = max(1, min(a.part, len(parts)))
    if n == 1:
        print(f"Today is {dt.date.today()}. {len(pages)} pages were read on {report['site']}" + (f", {len(order)} of them are shown (--pages for more)" if len(order) < len(pages) else "") + ".")
        print("Ask these of every page. Report only what you can quote; when in doubt, leave it out (references/reading.md).\n")
        for code, _, sev, second, q in QUESTIONS:
            print(f"  {code} [{sev}{', two quotes' if second else ''}]: {q}")
        from checks import SOURCES
        print("\nThe audit looks for these itself, but doesn't recognise every form. If a link, form, script or tag shown below is such a case and isn't under 'already found', use that code (it goes in as a hint):\n  "
              + ", ".join(c for codes in SOURCES.values() for c in codes if c not in BY_CODE and c not in _MACHINE))
        if everywhere := [x for x in found[""] if x["severity"] != "info"]:
            print("\n=== already found, for the whole site")
            for x in everywhere:
                print(f"  [{x['severity']}] {x['code']}: {_short(x['message'], 300)}")
        if common or common_markup:
            print("\n=== on most pages")
            for x in dict.fromkeys(x for u in order for x in pages[u]["lines"] if x in common):
                print("  " + _short(x, 400))
            for x in sorted(common_markup):
                print("markup: " + x)
        print()
    print("\n\n".join(t for _, t in parts[n - 1]) if parts else "No page of this site could be read.")
    read = report.setdefault("reading", {"pages": [], "findings": 0})
    here = {u for u, _ in (parts[n - 1] if parts else [])}
    read["pages"], read["whole"] = sorted({*read["pages"], *here}), sorted({*read.get("whole", []), *(here & whole)})
    save(path, report)
    print(f"\n--- part {n} of {max(1, len(parts))}" + (f": go on with --part {n + 1}" if n < len(parts) else ": that was the last one of the texts. Now the technical side: show --code"))


# ---------------------------------------------------------------- taking findings

def plain(s: str) -> str:
    s = re.sub(r"\]\([^)]*\)|[\[\]{}#|]", " ", str(s))
    s = s.replace("\u00a0", " ").translate(str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "„": '"', "–": "-", "—": "-", "«": '"', "»": '"'}))
    return " ".join(s.lower().split())


def stands_in(quote: str, places: list[str]) -> bool:
    """Do these words stand there, in this order? "…" may leave something out."""
    parts = [plain(x).strip(" .\"'") for x in re.split(r"…|\.\.\.|\[\.\.\.\]", quote)]
    parts = [x for x in parts if x]
    whole = plain(" ".join(places))
    raw = " ".join(" ".join(places).lower().split())
    for text in (whole, raw):
        at = 0
        for x in parts:
            at = text.find(x if text is whole else " ".join(x.split()), at)
            if at < 0:
                break
            at += len(x)
        else:
            return bool(parts)
    return False


def whose(page: str, pages: dict, site: str) -> str | None:
    want = join_url(site, page) if not re.match(r"https?:", page) else page
    return next((u for u in pages if u == want or u.rstrip("/") == want.rstrip("/")), None)


def known(code: str) -> tuple | None:
    """A question's own row, or any other code of the audit: as a hint, with its official page."""
    if code in BY_CODE:
        return BY_CODE[code]
    from checks import SOURCES
    src = next((s for s, codes in SOURCES.items() if code in codes), None)
    if not src:
        return None
    page = next((s["url"] for s in load_reference("sources.json")["sources"] if s["id"] == src), "")
    item = ("structured-data" if src in ("google-sd-policies", "google-merchant-listing", "google-review-snippet", "google-local-business", "google-article", "google-event", "google-job-posting", "google-recipe", "google-video-markup") else
            "titles" if code.startswith(("title", "description")) else "preview-images" if "image" in code else "page-experience" if src.startswith(("webdev", "chrome", "google-page-experience", "google-interstitials")) else "crawlability")
    return code, item, "info", "", page


def judged(f: dict, report: dict, pages: dict, files: dict) -> tuple[dict | None, str]:
    """The finding as an issue of the report, or the reason why it isn't taken."""
    code, quote, against, why = (str(f.get(k) or "").strip() for k in ("code", "quote", "against", "why"))
    row = known(code)
    if not row:
        return None, f"unknown code '{code}': use a question's code, another code from the list that 'show' prints, or other-rule"
    _, item, sev, second, rule = row
    u = whose(str(f.get("page") or ""), {**pages, **files}, report["site"])
    if not u:
        return None, f"{f.get('page')!r} is not a page this audit read"
    d = pages.get(u) or {"title": "", "description": "", "lines": files[u], "markup": [], "scripts": []}
    everything = [d["title"], d["description"], *d["lines"], *(d.get("after_scripts") or []), *d["markup"], *d["scripts"]]
    if not stands_in(quote, everything) and stands_in(quote, d.get("code") or []):  # seen only in the technical lines: a hint
        everything, sev = d["code"], "info"
    if len(plain(quote)) < 4 or not stands_in(quote, everything):
        return None, f"the quote '{_short(quote, 80)}' doesn't stand on {path_of(u)}: copy the words exactly"
    if len(why.split()) < 4:
        return None, "say in a sentence what is wrong (why)"
    if code in ABSENT and u not in report.get("reading", {}).get("whole", []):
        return None, f"{path_of(u)} was shown shortened, and '{code}' says that something is missing: read all of it first (show --page {path_of(u)})"
    if second == "markup" and sev != "info":
        if not d["markup"]:
            return None, f"{path_of(u)} has no markup, so nothing there can contradict the text"
        if not against or not stands_in(against, d["markup"] + (d.get("code") or [])):
            return None, f"'{code}' needs a second quote (against) from the page's markup"
    if second == "site":
        v = whose(str(f.get("against_page") or f.get("page")), pages, report["site"])
        if not v or not against or plain(against) == plain(quote) or not stands_in(against, [pages[v]["title"], pages[v]["description"], *pages[v]["lines"], *pages[v]["markup"]]):
            return None, f"'{code}' needs a second quote (against) and the page it stands on (against_page)"
    if code == "other-rule" and not OFFICIAL.match(str(f.get("rule") or "")):
        return None, "'other-rule' needs the address of the official Google or Bing page that says so (rule)"
    if any(i["code"] == code and i.get("url") == u for i in report["issues"]):
        return None, f"already in the report: {code} on {path_of(u)}"
    msg = f"{why.rstrip('.')}. The page says: '{_short(quote, 160)}'"
    if against:
        msg += f"; {'the markup' if second != 'site' else path_of(str(f.get('against_page') or f.get('page')))} says: '{_short(against, 160)}'"
    if code == "other-rule":
        msg += f" ({f['rule']})"
    elif code not in BY_CODE and rule:
        msg += f" ({rule})"
    return {"item": item, "severity": sev, "code": code, "message": msg, "url": u, "by": "reading"}, ""


def save(path: Path, report: dict) -> None:
    from audit import render_md
    save_json(path, report)
    path.with_suffix(".md").write_text(render_md(report), encoding="utf-8")


def cmd_add(a) -> None:
    from audit import rollup
    path = Path(a.report)
    report, texts = load_json(path, default=None) or die(f"can't read {path}"), texts_of(path)
    pages = texts["pages"]
    if a.file:
        todo = json.loads(sys.stdin.read() if a.file == "-" else Path(a.file).read_text(encoding="utf-8"))
        todo = todo.get("findings", []) if isinstance(todo, dict) else todo
    else:
        todo = [{"code": a.code, "page": a.page, "quote": a.quote, "against": a.against, "against_page": a.against_page, "why": a.why, "rule": a.rule}]
    bad = 0
    for f in todo:
        issue, reason = judged(f, report, pages, texts.get("files") or {})
        if issue:
            report["issues"].append(issue)
        bad += not issue
        print(f"  {'taken' if issue else 'refused'}: {f.get('code')} {f.get('page')}" + (f": {reason}" if reason else ""))
    s = report["summary"]
    s["errors"], s["warnings"] = (sum(i["severity"] == x for i in report["issues"]) for x in ("error", "warn"))
    read = report.setdefault("reading", {"pages": [], "findings": 0})
    read["findings"] = sum(i.get("by") == "reading" for i in report["issues"])
    unread = any(v["status"] == "not checked" for v in report["items"].values())
    report["items"] = rollup(report["issues"], {"indexnow": {"key": "yes"}} if "indexnow" in report["items"] else {}, unread)
    save(path, report)
    print(f"{len(todo) - bad} taken, {bad} refused. Report: {path.with_suffix('.md')}")
    sys.exit(1 if bad else 0)


def cmd_doubt(a) -> None:
    """A warning of the audit that the page itself refutes becomes a hint, with the reason."""
    from audit import rollup
    path = Path(a.report)
    report, texts = load_json(path, default=None) or die(f"can't read {path}"), texts_of(path)
    pages, files = texts["pages"], texts.get("files") or {}
    u = "" if a.page == "site" else whose(a.page, {**pages, **files, **{i["url"]: 1 for i in report["issues"] if i.get("url")}}, report["site"])
    hit = [i for i in report["issues"] if i["code"] == a.code and (i.get("url") or "") == u and i["severity"] != "info"] if u is not None else []
    if not hit:
        die(f"no error or warning '{a.code}' on {a.page} in this report (for a finding without a page: --page site)")
    d = pages.get(u) or {}
    everything = [d.get("title", ""), d.get("description", ""), *d.get("lines", []), *(d.get("after_scripts") or []), *d.get("markup", []), *d.get("scripts", [])] if d else [x for p in pages.values() for x in (p["title"], *p["lines"], *p["markup"])]
    everything += [x for p in ([d] if d else pages.values()) for x in p.get("code") or []] + [x for lines in files.values() for x in lines]
    if len(plain(a.quote)) < 4 or not stands_in(a.quote, everything):
        die(f"the quote '{_short(a.quote, 80)}' doesn't stand there: copy the words exactly")
    if len(a.why.split()) < 5:
        die("say in a sentence why the warning is wrong (--why)")
    for i in hit:
        i.update(was=i["severity"], severity="info", doubted=a.why, message=f"Doubted on reading: {a.why.rstrip('.')} ('{_short(a.quote, 120)}'). The audit had said: {i['message']}")
    s = report["summary"]
    s["errors"], s["warnings"] = (sum(i["severity"] == x for i in report["issues"]) for x in ("error", "warn"))
    report["items"] = rollup(report["issues"], {"indexnow": {"key": "yes"}} if "indexnow" in report["items"] else {}, any(v["status"] == "not checked" for v in report["items"].values()))
    save(path, report)
    print(f"{a.code} on {a.page} is now a hint. Report: {path.with_suffix('.md')}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("show", help="print the questions and the pages' text, part by part")
    s.add_argument("report")
    s.add_argument("--part", type=int, default=1)
    s.add_argument("--page", help="one page in full")
    s.add_argument("--code", action="store_true", help="the technical side instead of the text: robots.txt, sitemaps, headers, tags and markup as they were written")
    s.add_argument("--pages", type=int, default=400, help="at most this many pages, some of every kind (default 400)")
    s.add_argument("--chars", type=int, default=SHOWN, help=f"at most this many characters of each page's text (default {SHOWN})")
    s = sub.add_parser("add", help="put findings into the report")
    s.add_argument("report")
    s.add_argument("--file", help='a JSON list of {"code", "page", "quote", "against", "against_page", "why", "rule"}; - for standard input')
    for x in ("code", "page", "quote", "against", "against-page", "why", "rule"):
        s.add_argument("--" + x)
    s = sub.add_parser("doubt", help="turn a warning that the page itself refutes into a hint")
    s.add_argument("report")
    s.add_argument("--page", required=True, help="the page, or 'site' for a finding without one")
    for x in ("code", "quote", "why"):
        s.add_argument("--" + x, required=True)
    a = ap.parse_args()
    if a.cmd == "add" and not a.file and not (a.code and a.page and a.quote and a.why):
        die("give --file, or --code, --page, --quote and --why")
    {"show": cmd_show, "add": cmd_add, "doubt": cmd_doubt}[a.cmd](a)


if __name__ == "__main__":
    main()
