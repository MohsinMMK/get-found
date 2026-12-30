"""Rules on structured data that need several pages or a request: pictures Google may not load, dead addresses, one rating on every product (standard library only).

Used by checks.py with what markup_more.page_checks collected on each page.
"""
from __future__ import annotations

import concurrent.futures as cf
from collections import defaultdict

from _common import fetch, path_of, same_site, split_url, time_left
from markup_types import squash
from robots import Robots

PICTURE = (b"\xff\xd8", b"\x89PNG", b"GIF8", b"RIFF", b"BM", b"<svg", b"<?xml")


def allowed(robots, others: dict, url: str, root: str) -> bool | None:
    """May Google's picture crawler load this address? None = not known."""
    if same_site(url, root) and split_url(url).netloc == split_url(root).netloc:
        return robots.allowed("Googlebot-Image", url)[0] if robots is not None else True
    host = f"{split_url(url).scheme}://{split_url(url).netloc}"
    if host not in others:
        if len(others) >= 3 or time_left() < 30:
            return None
        r = fetch(host + "/robots.txt", timeout=8, retries=0, max_bytes=200_000)
        others[host] = Robots(r.text()) if r.status == 200 and "html" not in r.headers.get("content-type", "") else None
    return others[host].allowed("Googlebot-Image", url)[0] if others[host] else None


def pictures(root: str, facts: dict, robots, issues, size_of) -> None:
    others: dict = {}
    shut, small, odd, shared = [], [], [], defaultdict(set)
    asked = 0
    for u, f in facts.items():
        for kind, name, pics, article in f.get("pictures", []):
            for x in pics[:1]:
                if name:
                    shared[x].add(squash(name))
            may = [allowed(robots, others, x, root) for x in pics]
            if False in may:
                shut.append((u, kind, name, pics[may.index(False)], may.count(False) == len(pics)))
            elif asked < 24 and time_left() > 30 and same_site(pics[0], root) and not (article and len(pics) == 1):  # a single article picture is measured in markup_use
                asked += 1
                sizes = [s for x in pics if (s := size_of(x))]
                if len(sizes) == len(pics) and max(w * h for w, h in sizes) < 50_000:
                    small.append((u, kind, name, pics[0], max(sizes)))
                elif not sizes and asked <= 12:
                    r = fetch(pics[0], timeout=8, retries=0, max_bytes=4096)
                    if r.status == 200 and "html" in r.headers.get("content-type", "") and not r.body.lstrip().startswith(PICTURE) and b"<html" in r.body.lower() + b"<html" * (b"<!doctype html" in r.body.lower()):
                        odd.append((u, kind, name, pics[0]))
    if hard := [x for x in shut if x[4]]:
        u, kind, name, pic, _ = hard[0]
        issues.add("structured-data", "warn", "markup-image-blocked", f"robots.txt of {split_url(pic).netloc} stops Google from loading {path_of(pic)}, the picture in the {kind} markup of '{name[:40]}'{f' (and on {len(hard) - 1} more pages)' if len(hard) > 1 else ''}: allow it, or name a picture Google may load", u)
    elif shut:
        issues.add("structured-data", "info", "markup-image-blocked", f"robots.txt stops Google from loading one of the pictures in the markup of '{shut[0][2][:40]}' ({path_of(shut[0][3])})", shut[0][0])
    for u, kind, name, pic, (w, h) in small[:3]:
        issues.add("structured-data", "info", "markup-image-small", f"The {'largest ' if len(small) else ''}picture in the {kind} markup of '{name[:40]}', {path_of(pic)}, is {w} × {h} pixels: Google wants at least 50,000 pixels in all (width × height), better 1200 wide", u)
    for u, kind, name, pic in odd[:3]:
        issues.add("structured-data", "warn", "markup-image-no-picture", f"The picture in the {kind} markup of '{name[:40]}', {path_of(pic)}, is a web page, not a picture file: name the address of the file itself", u)
    if many := next(((x, names) for x, names in shared.items() if len(names) >= 5), None):
        issues.add("structured-data", "info", "markup-image-placeholder", f"{len(many[1])} different things have the same picture in the markup ({path_of(many[0])}): Google wants a photo of each")


def site_checks(root: str, html_pages: dict, pages: dict, robots, issues, size_of) -> None:
    facts = {u: f for u, p in html_pages.items() if (f := (p.get("_checks") or {}).get("more"))}
    if not facts:
        return
    pictures(root, facts, robots, issues, size_of)
    said = defaultdict(list)
    for u, f in facts.items():
        for key, msg in f.get("once", {}).items():
            said[key].append((u, msg))
    for (sev, code, _), rows in said.items():
        issues.add("structured-data", sev, code, rows[0][1] + (f". The same on {len(rows) - 1} more pages" if len(rows) > 1 else ""), rows[0][0])
    # ---------- the shop's own rating on every product
    same = defaultdict(dict)
    for u, f in facts.items():
        for name, value, count in f.get("stars", []):
            if value and count and count.isdigit() and int(count) > 10:
                same[value, count][" ".join(name.lower().split()[:3])] = u
    for (value, count), names in same.items():
        if len(names) >= 3:
            issues.add("structured-data", "warn", "rating-same-everywhere", f"{len(names)} different products have the same rating in the markup, {value} from {count} reviews ({', '.join(list(names)[:3])}): a rating is about one product. "
                       "The shop's own rating doesn't belong there", next(iter(names.values())))
            break
    # ---------- several authors with one address, or the homepage
    by_url = defaultdict(set)
    where = {}
    for u, f in facts.items():
        for name, at, firm in f.get("authors", []):
            if at and not firm:
                by_url[at].add(name)
                where.setdefault(at, u)
    for at, names in by_url.items():
        home = split_url(at).path in ("", "/") and not split_url(at).query and same_site(at, root)
        if len({squash(n) for n in names}) > 1:
            issues.add("structured-data", "info", "author-address", f"{len(names)} authors have the same url in the markup ({path_of(at)}: {', '.join(sorted(names)[:3])}): each needs the address of their own page", where[at])
        elif home and squash(next(iter(names))) not in squash(split_url(root).hostname):
            issues.add("structured-data", "info", "author-address", f"The author {next(iter(names))[:40]} has the homepage as url in the markup: Google wants a page that tells who the author is", where[at])
    # ---------- addresses that lead nowhere
    ask: dict = {}
    for u, f in facts.items():
        for at, what in [*f.get("addresses", []), *((a, f"the author {n[:30]}") for n, a, _ in f.get("authors", []))]:
            if at and at.startswith("http"):
                ask.setdefault(at.split("#")[0], (what, u))
    known = {at: pages[at].get("status") for at in ask if at in pages}
    rest = [at for at in ask if at not in known][:30 if time_left() > 60 else 8 if time_left() > 25 else 0]
    with cf.ThreadPoolExecutor(max_workers=8) as pool:
        known.update(zip(rest, pool.map(lambda x: fetch(x, timeout=8, retries=0, max_bytes=2048).status, rest)))
    dead = [(at, s) for at, s in known.items() if s in (404, 410)]
    for at, status in dead[:4]:
        what, u = ask[at]
        issues.add("structured-data", "warn", "markup-address-dead", f"The markup leads to a missing page for {what}: {path_of(at) if same_site(at, root) else at[:80]} answers {status}. Correct the address or take it out", u)
    # ---------- branches
    homes = {squash(str(b[0])) for u, f in facts.items() if split_url(u).path in ("", "/") for b in f.get("branches", [])}
    rows = defaultdict(list)
    for u, f in facts.items():
        for place, name, miss, url in f.get("branches", []):
            rows[place or name].append((u, name, miss, url))
    lone = [(k, v[0]) for k, v in rows.items() if len(v) <= max(2, len(facts) // 3) and k not in homes]
    thin = [(name, u, miss) for _, (u, name, miss, _) in lone if any(m.startswith(("address", "name")) for m in miss)]
    lean = [(name, u, miss) for _, (u, name, miss, _) in lone if miss and not any(m.startswith(("address", "name")) for m in miss)]
    for name, u, miss in thin[:3]:
        issues.add("structured-data", "warn", "branch-markup-incomplete", f"The markup of the branch '{name[:40]}' lacks: {', '.join(miss)}. Google requires name and full address of each branch as a PostalAddress and asks for the rest", u)
    if lean:
        issues.add("structured-data", "info", "branch-markup-incomplete", f"The markup of {len(lean)} branch page{'s' if len(lean) > 1 else ''} lacks {', '.join(lean[0][2])}, e.g. '{lean[0][0][:40]}': Google asks for the same details as on the homepage", lean[0][1])
    at_one = {x[3].rstrip("/") for _, x in lone if x[3]}
    if len(lone) >= 2 and len(at_one) == 1 and sum(bool(x[3]) for _, x in lone) == len(lone):
        issues.add("structured-data", "info", "branch-same-url", f"All {len(lone)} branches have the same url in the markup ({next(iter(at_one))[:60]}): give each the address of its own page", lone[0][1][0])
    # ---------- small things, once per site
    if no_zone := [u for u, f in facts.items() if f.get("no_zone")]:
        issues.add("structured-data", "info", "date-no-zone", f"Dates with a time but without a time zone on {len(no_zone)} page{'s' if len(no_zone) > 1 else ''}: Google then assumes the one of its own crawler. Add the offset, such as +01:00", no_zone[0])
    films = defaultdict(dict)
    for u, f in facts.items():
        for name, text, file in f.get("films", []):
            if text and file:
                films[squash(text)][file] = u
    if twin := next((v for v in films.values() if len(v) >= 3), None):
        issues.add("structured-data", "info", "videos-same-name", f"{len(twin)} different videos have the same description in the markup: Google wants a text of its own for each", next(iter(twin.values())))
