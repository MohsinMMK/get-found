"""Finer rules for sitemap files: what Google's and sitemaps.org's pages say about an index, dates, pictures, films and news."""
from __future__ import annotations

import datetime as dt
import re

from _common import family, normalize_url, parse_date, path_of, split_url, today

SPACES = {"image": "http://www.google.com/schemas/sitemap-image/1.1", "video": "http://www.google.com/schemas/sitemap-video/1.1", "news": "http://www.google.com/schemas/sitemap-news/0.9", "link": "http://www.w3.org/1999/xhtml"}
PLAIN = {"http://www.sitemaps.org/schemas/sitemap/0.9", "http://www.google.com/schemas/sitemap/0.84", "http://www.google.com/schemas/sitemap/0.9", ""}
NO_FILM = re.compile(r"\.(?:swf|html?|php|aspx?)$", re.I)
VIDEO_TIME = re.compile(r"\d{4}-\d\d-\d\d(?:T\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d:?\d\d))?$")


def tail(e) -> str:
    return e.tag.rsplit("}", 1)[-1].lower() if isinstance(e.tag, str) else ""


def space(e) -> str:
    return e.tag[1:].partition("}")[0] if isinstance(e.tag, str) and e.tag.startswith("{") else ""


def plain_file(url: str, body: bytes, issues) -> None:
    """What holds for every sitemap file, before anybody reads its lines."""
    first = body[:200].lower()
    named = re.search(rb"encoding=[\"']([\w-]+)", first)
    if body[:2] in (b"\xff\xfe", b"\xfe\xff") or (named and named.group(1) not in (b"utf-8", b"utf8", b"us-ascii", b"ascii")):
        issues.add("sitemap", "info", "sitemap-encoding", f"{url} is not written in UTF-8 ({named.group(1).decode() if named else 'UTF-16'}): sitemaps.org and Google ask for UTF-8. Save it that way, or letters outside English may arrive as rubbish", url)


def index(url: str, entries: list, th: dict, issues) -> None:
    """entries: the <sitemap> elements of an index."""
    rows = [({tail(c): (c.text or "").strip() for c in e}) for e in entries]
    if entries and space(entries[0]) not in PLAIN:
        issues.add("sitemap", "warn", "sitemap-namespace", f"The index {url} is marked with the namespace '{space(entries[0])[:80]}': write xmlns=\"http://www.sitemaps.org/schemas/sitemap/0.9\", letter by letter", url)
    folder = split_url(url).path.rpartition("/")[0] + "/"
    above = [r["loc"] for r in rows if re.match(r"https?://[^/]", r.get("loc", ""), re.I) and split_url(r["loc"]).hostname == split_url(url).hostname and not split_url(r["loc"]).path.startswith(folder)]
    if above:
        issues.notes.setdefault("index_above", []).append((url, folder, above))
    away = [r["loc"] for r in rows if re.match(r"https?://[^/]", r.get("loc", ""), re.I) and family(split_url(r["loc"]).hostname or "") != family(split_url(url).hostname or "")]
    if away:
        issues.add("sitemap", "warn", "sitemap-index-other-site", f"The index {url} names {len(away)} sitemap{'s' if len(away) > 1 else ''} on another site (e.g. {away[0]}): Google takes an index only for files on its own site, unless both sites are verified in Search Console by the same owner. Serve the files here, or submit them there", url)
    bad = [r["lastmod"] for r in rows if r.get("lastmod") and not parse_date(r["lastmod"])]
    late = [r["lastmod"] for r in rows if (d := parse_date(r.get("lastmod"))) and d.date() > today() + dt.timedelta(days=1)]
    if bad:
        issues.add("sitemap", "warn", "sitemap-bad-lastmod", f"{len(bad)} dates in the index {url} can't be read (e.g. '{bad[0][:40]}'): write them like 2026-05-14 or 2026-05-14T10:00:00+02:00", url)
    elif late:
        issues.add("sitemap", "warn", "sitemap-lastmod-future", f"{len(late)} dates in the index {url} lie in the future (e.g. {late[0]}): give the day the file last changed", url)
    if len(rows) > th["sitemap_max_urls"]:
        issues.add("sitemap", "error", "sitemap-too-many-urls", f"The index {url} names {len(rows)} sitemaps (limit {th['sitemap_max_urls']}): use a second index", url)


def entries(url: str, root, rows: list, th: dict, issues) -> None:
    """rows: the <url> elements; root: the <urlset>."""
    films, wrong, names, dates, langs, gone, thousands, n_news = {}, [], [], [], [], [], [], 0
    spaces: dict = {}
    if space(root) not in PLAIN:
        issues.add("sitemap", "warn", "sitemap-namespace", f"{url} is marked with the namespace '{space(root)[:80]}': sitemaps have xmlns=\"http://www.sitemaps.org/schemas/sitemap/0.9\", letter by letter" + (" (with http, also on an https site: it is a name, no address)" if space(root).startswith("https://www.sitemaps.org") else "") + ". Search Console reports anything else as a wrong namespace", url)
    for e in rows:
        loc = next((c.text.strip() for c in e if tail(c) == "loc" and c.text), "")
        pictures = 0
        for c in e:
            kind = tail(c)
            if kind in SPACES and (kind != "link" or c.get("hreflang")):
                if space(c) != SPACES[kind]:
                    spaces.setdefault((kind, space(c)), loc)
                    continue
            pictures += kind == "image"
            kids = {tail(x): (x.text or "").strip() for x in c}
            kids.update({f"{tail(x)}:{k}": v for x in c for k, v in x.attrib.items() if tail(x) == "restriction"})
            if kind == "video":
                films.setdefault(loc, []).append(kids)
                same = lambda u: bool(u) and (normalize_url(u) or u).rstrip("/") == (normalize_url(loc) or loc).rstrip("/")  # noqa: E731
                film, player = kids.get("content_loc", ""), kids.get("player_loc", "")
                if same(film) or same(player):
                    wrong.append((loc, "content_loc" if same(film) else "player_loc", "repeats the address of the page: it must be the video file, and player_loc the address of the player alone"))
                elif film and NO_FILM.search(split_url(film).path):
                    wrong.append((loc, "content_loc", f"names '{path_of(film)[:60]}', which is no video file"))
                elif player and split_url(player).path.lower().endswith(".swf"):
                    wrong.append((loc, "player_loc", "names a Flash file, which nothing plays any more"))
                length = kids.get("duration", "")
                if length and not (re.fullmatch(r"\d+", length) and 1 <= int(length) <= 28800):
                    wrong.append((loc, "duration", f"is '{length[:20]}': write the length in whole seconds, 1 to 28800"))
                rated = kids.get("rating", "")
                if rated and not (re.fullmatch(r"\d(?:\.\d+)?", rated) and float(rated) <= 5):
                    wrong.append((loc, "rating", f"is '{rated[:20]}': Google takes 0.0 to 5.0"))
                if len(kids.get("description", "")) > 2048:
                    wrong.append((loc, "description", f"has {len(kids['description'])} characters: the limit is 2048"))
                if sum(tail(x) == "tag" for x in c) > 32:
                    wrong.append((loc, "tag", "stands there more than 32 times, the limit"))
                for k in ("publication_date", "expiration_date"):
                    if kids.get(k) and not VIDEO_TIME.match(kids[k]):
                        wrong.append((loc, k, f"is '{kids[k][:40]}': write it like 2026-05-14 or 2026-05-14T10:00:00+02:00"))
                if (d := parse_date(kids.get("expiration_date"))) and d.date() < today():
                    gone.append((loc, kids["expiration_date"][:10]))
            elif kind == "news":
                n_news += 1
                paper = {tail(x): (x.text or "").strip() for y in c if tail(y) == "publication" for x in y}
                title = kids.get("title", "")
                if paper.get("name") and re.search(r"\s[-–—|:]\s*" + re.escape(paper["name"]) + r"\s*$", title, re.I):
                    names.append((loc, title))
                if paper.get("language") and not re.fullmatch(r"[a-z]{2,3}|zh-cn|zh-tw", paper["language"]):
                    langs.append((loc, paper["language"]))
                if kids.get("publication_date") and not parse_date(kids["publication_date"]):
                    dates.append((loc, kids["publication_date"]))
        if pictures > 1000:
            thousands.append((loc, pictures))
    for (kind, got), loc in spaces.items():
        issues.add("sitemap", "warn", "sitemap-namespace", f"The {'hreflang links' if kind == 'link' else kind + ' entries'} in {url} are bound to the namespace '{got[:80] or 'none'}' (e.g. for {path_of(loc)}): Google reads them only under xmlns:{'xhtml' if kind == 'link' else kind}=\"{SPACES[kind]}\", letter by letter", url)
    seen = set()
    for loc, field, why in wrong:
        if field not in seen:
            seen.add(field)
            n = sum(f == field for _, f, _ in wrong)
            issues.add("sitemap", "warn", "sitemap-video", f"<video:{field}> for {path_of(loc)} in {url} {why}" + (f" ({n} entries have a fault of this kind)" if n > 1 else ""), url)
    if gone:
        issues.add("sitemap", "warn", "sitemap-video-expired", f"The video entry for {path_of(gone[0][0])} in {url} has expired ({gone[0][1]})" + (f", as have {len(gone) - 1} more" if len(gone) > 1 else "") + ": Google stops showing such a video. Take the date out if it still plays, or the entry if it doesn't", url)
    if names:
        issues.add("sitemap", "warn", "sitemap-news", f"<news:title> in {url} carries the paper's name ('{names[0][1][:80]}'): give the headline alone, as it stands on the page", url)
    if langs:
        issues.add("sitemap", "warn", "sitemap-news", f"<news:language> in {url} is '{langs[0][1][:20]}': write the two- or three-letter code, such as en or de", url)
    if dates:
        issues.add("sitemap", "warn", "sitemap-news", f"<news:publication_date> in {url} can't be read ('{dates[0][1][:30]}'): write it like 2026-05-14 or 2026-05-14T10:00:00+02:00", url)
    if n_news > 1000:
        issues.add("sitemap", "warn", "sitemap-news", f"{url} has {n_news} news entries: Google takes at most 1,000 in one file", url)
    if thousands:
        issues.add("sitemap", "info", "sitemap-image", f"{path_of(thousands[0][0])} has {thousands[0][1]} pictures in {url}: Google takes 1,000 for each page", url)
    if films:
        issues.notes.setdefault("video_pages", {}).update({(normalize_url(k) or k).rstrip("/"): v for k, v in films.items()})


def site_checks(root: str, html_pages: dict, sitemap_urls: dict, named: list, issues) -> None:
    """The dates and films of the sitemap beside the pages themselves."""
    for url, folder, above in issues.notes.get("index_above", []):
        if above := [u for u in above if u not in named]:  # those in robots.txt Google finds that way
            issues.add("sitemap", "warn", "sitemap-index-other-site", f"The index {url} lies in the folder {folder} and names {len(above)} sitemap{'s' if len(above) > 1 else ''} outside it (e.g. {above[0]}): Google takes only files from the index's own folder or below it. Move the index up to where they lie, or name each sitemap in robots.txt", url)
    # ---------- a film that Google may show only abroad
    home = next((c for p in html_pages.values() for c in (p.get("_countries") or [])), "")
    for at, films in issues.notes.get("video_pages", {}).items():
        for f in films:
            how, where = f.get("restriction:relationship", ""), f.get("restriction", "").upper().split()
            shut = home and (how == "allow" and home not in where or how == "deny" and home in where)
            if where and (shut or how == "allow" and len(where) <= 2 and not home):
                issues.add("sitemap", "warn" if shut else "info", "sitemap-video-region", f"The video sitemap {'lets Google show' if how == 'allow' else 'keeps'} the film on {path_of(at)} {'only in' if how == 'allow' else 'out of'} {' '.join(where)[:60]}" + (f", and your own address is in {home}: there it never appears in search" if shut else ": everywhere else it never appears in search") + ". Take <video:restriction> out, unless you have no right to show the film elsewhere", at)
                break
    # ---------- every date is that of the last build
    stamps = {(normalize_url(u) or u).rstrip("/"): d for u, m in sitemap_urls.items() if (d := parse_date(m))}
    if len(stamps) >= 8 and not any(i["code"] in ("sitemap-uniform-lastmod", "sitemap-lastmod-now", "lastmod-datemodified-mismatch") for i in issues.items):
        times = sorted(d.replace(tzinfo=None) for d in stamps.values())
        span = times[-1] - times[0]
        own = {u: d for u, p in html_pages.items() if (d := parse_date(p.get("date_modified") or p.get("date_published"))) and u.rstrip("/") in stamps}
        older = [u for u, d in own.items() if (stamps[u.rstrip("/")].replace(tzinfo=None) - d.replace(tzinfo=None)).days > 60]
        if span <= dt.timedelta(hours=2) and len(set(times)) > 1:
            issues.add("sitemap", "warn" if len(older) >= 2 else "info", "sitemap-uniform-lastmod", f"All {len(times)} dates in the sitemap lie within {max(1, round(span.total_seconds() / 60))} minutes of each other ({times[0]:%Y-%m-%d %H:%M}): that is when the site was built, not when each page changed"
                       + (f". {path_of(older[0])} itself says {own[older[0]]:%Y-%m-%d}" if older else "") + ". Google stops using dates that aren't true: write the day the page's content last changed, or leave the date out")
    # ---------- a film that isn't on the page
    empty = []
    for at, films in issues.notes.get("video_pages", {}).items():
        p = html_pages.get(at) or html_pages.get(at + "/")
        if p and not p.get("forwards_to") and (p.get("_frame") or {}).get("can_play") is False:
            empty.append((at, films[0].get("title", "")))
    if empty:
        issues.add("sitemap", "info", "sitemap-video-not-on-page", f"The sitemap names a video for {path_of(empty[0][0])}" + (f" ('{empty[0][1][:60]}')" if empty[0][1] else "") + ", but that page's HTML shows no video, frame or link to one"
                   + (f" (the same for {len(empty) - 1} more)" if len(empty) > 1 else "") + ". Google shows a video only for a page on which people can watch it: correct the address", empty[0][0])
