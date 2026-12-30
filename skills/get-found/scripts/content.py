#!/usr/bin/env python3
"""Find pages that lose clicks, pages that compete for one search, and pages nobody finds (from Search Console data).

  submit.py google periods [--days 90]           # with API access: saves .get-found/search-console.json
  content.py [--state .get-found] [--brand NAME ...] [--json]
  content.py --pages-csv Pages.csv [--state ...]  # without API access: Performance > compare two periods > Pages > export
  content.py --results [--changed /page ... | --changed list.txt]  # did the work help? Changed pages against the ones nobody touched

It reads numbers and suggests where to look; it changes nothing. A page that lost clicks isn't automatically a bad page.

Exit code: 0 = nothing to look at, 1 = something to look at, 2 = no usable data.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import random
import re
import sys
import urllib.parse
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import split_url, die, find_state_dir, load_json, load_reference, parse_date, path_of, site_key, today  # noqa: E402

# pages a site needs whether or not anyone searches for them, in the languages the skill meets most
NEEDED = re.compile(r"^/?$|/(privacy|privacidad|privacidade|confidentialite|datenschutz|terms|terminos|termos|conditions|condiciones|condizioni|agb|legal|aviso|mentions|impressum|imprint|note-legali|"
                    r"cookies?|contact|contacto|contato|contatti|kontakt|about|sobre|chi-siamo|ueber-uns|uber-uns|quienes-somos|a-propos|login|sign-?in|account|careers?|jobs?|karriere|empleos?|emplois|nous-joindre|our-story|press|team|equipo|equipe|author/(?!admin\b)|cart|checkout|search|thank|gracias|merci|danke|"
                    r"returns?|refunds?|shipping|devoluciones|envios|versand|widerruf[a-z]*|zahlung[a-z]*|retours?|livraison|resi|spedizioni|accessibility|accesibilidad|sitemap)|[/-](privacidad|privacidade|privacy|confidentialite|legal|cookies)\b|"
                    # rules, orders, complaints and safety information, wherever they stand in the address
                    r"[/-](polic(y|ies)|politi(que|ca|k)s?|refunds?|cancell?ation|grievances?|complaints?|reclamations?|allerg[a-z]*|warranty|garantie|garantia|track(ing)?|order-status|suivi|"
                    r"licen[cs]es-and|safety-data|datenschutz[a-z]*|barrierefreiheit)(?=[/._-]|$)", re.I)
ARTICLE = re.compile(r"/(blog|news|guides?|articles?|posts?|ratgeber|magazin|journal|actualites|noticias|consejos)/.", re.I)
LOCALE = re.compile(r"^/[a-z]{2}([-_][a-z]{2,4})?(?=/|$)", re.I)


def clean(url: str) -> str:
    """Search Console reports jump links (#…) as separate addresses; they are the same page."""
    return url.split("#")[0]


def same_address(url: str) -> str:
    u = split_url(url)
    return site_key(u.netloc) + (re.sub(r"/index\.(html?|php)$", "", u.path).rstrip("/") or "/")


def totals(rows: list) -> dict:
    """{page: {clicks, impressions, position}} from rows keyed by page."""
    out = {}
    for r in rows:
        t = out.setdefault(clean(r["keys"][0]), {"clicks": 0, "impressions": 0, "_p": 0.0})
        t["clicks"] += r["clicks"]
        t["impressions"] += r["impressions"]
        t["_p"] += (r.get("position") or 0) * r["impressions"]
    for t in out.values():
        t["position"] = t.pop("_p") / t["impressions"] if t["impressions"] else None
    return out


def by_query(rows: list) -> dict:
    """{query: {page: {clicks, impressions, position}}} from rows keyed by query, page."""
    out = defaultdict(list)
    for r in rows:
        out[r["keys"][0]].append({**r, "keys": [r["keys"][1]]})
    return {q: totals(rs) for q, rs in out.items()}


def read_csv(path: str) -> dict:
    """The Pages export of a comparison: page, clicks now, clicks before, impressions now, before, (CTR ×2), position now, before."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    if len(rows) < 2 or len(rows[0]) < 5:
        die(f"{path}: expected the Pages export of a comparison of two periods (Performance > Date > Compare, Pages tab, Export)")
    num = lambda s: float(re.sub(r"[^\d.]", "", s) or 0)  # noqa: E731
    now, before = [], []
    for r in rows[1:]:
        pos = r[-2:] if len(r) >= 9 else ["0", "0"]
        now.append({"keys": [r[0]], "clicks": num(r[1]), "impressions": num(r[3]), "position": num(pos[0])})
        before.append({"keys": [r[0]], "clicks": num(r[2]), "impressions": num(r[4]), "position": num(pos[1])})
    return {"now": {"pages": now, "queries": []}, "before": {"pages": before, "queries": []}}


def is_brand(query: str, brands: list[str]) -> bool:
    squash = lambda s: re.sub(r"[\W_]+", "", s.lower())  # noqa: E731
    return any(b and squash(b) in squash(query) for b in brands)


def change(now: float, before: float) -> float:
    return (now - before) / before if before else 0.0


def losing(data: dict, known: dict, th: dict) -> tuple[list, dict]:
    now, before = totals(data["now"]["pages"]), totals(data["before"]["pages"])
    year = totals(data["year_ago"]["pages"]) if data.get("year_ago") else {}
    q_now, q_before = by_query(data["now"]["queries"]), by_query(data["before"]["queries"])
    site = {k: (sum(p[k] for p in now.values()), sum(p[k] for p in before.values())) for k in ("clicks", "impressions")}
    out = []
    has = lambda u: any(k in known for k in (u, u.rstrip("/"), u.rstrip("/") + "/"))  # noqa: E731
    current = [u for u, p in now.items() if p["clicks"] and "#" not in u]
    audited = len(current) >= 5 and sum(map(has, current)) >= 0.8 * len(current)  # the page list covers the site
    for url, b in before.items():
        n = now.get(url, {"clicks": 0, "impressions": 0, "position": None})
        lost = b["clicks"] - n["clicks"]
        if lost < th["losing_min_clicks"] or -change(n["clicks"], b["clicks"]) < th["losing_min_share"] or lost < 2 * math.sqrt(b["clicks"] + n["clicks"]):
            continue  # too small, or no bigger than counts move by chance
        # compare positions on the searches seen in both periods: an average over different searches misleads
        queries = []
        for q, pages in q_before.items():
            if url in pages:
                was, is_ = pages[url], q_now.get(q, {}).get(url)
                taken = [u for u, p in q_now.get(q, {}).items() if u != url and p["clicks"] > q_before[q].get(u, {"clicks": 0})["clicks"] and p["clicks"] >= 0.3 * was["clicks"]]
                queries.append({"query": q, "clicks": [was["clicks"], is_["clicks"] if is_ else 0], "impressions": [was["impressions"], is_["impressions"] if is_ else 0],
                                "position": [round(was["position"], 1), round(is_["position"], 1) if is_ and is_["position"] else None], "now_shown": taken[:1]})
        queries.sort(key=lambda x: x["clicks"][1] - x["clicks"][0])
        both = [q for q in queries if q["position"][1]]
        weight = sum(q["impressions"][0] for q in both)
        if weight:
            p0, p1 = (sum(q["position"][i] * q["impressions"][0] for q in both) / weight for i in (0, 1))
        else:
            p0, p1 = b["position"] or 0, n["position"] or 0
        imp = change(n["impressions"], b["impressions"])
        rec = known.get(url) or known.get(url.rstrip("/")) or known.get(url.rstrip("/") + "/") or {}
        y = year.get(url)
        moved = next((q["now_shown"][0] for q in queries[:3] if q["now_shown"]), None)
        if rec.get("removed") or rec.get("noindex"):
            why, do = "page-gone", "The page is " + ("removed" if rec.get("removed") else "set to noindex") + ". If that was not on purpose, bring it back; if it moved, add a 301 to the new address."
        elif not rec and audited:
            why, do = "page-gone", "The last audit did not find this page. Open it: if it is gone and you didn't mean that, bring it back, or add a 301 to the page that replaces it. If it loads, link it from a related page."
        elif y and y["impressions"] and n["impressions"] >= 0.6 * y["impressions"] and n["clicks"] >= 0.5 * y["clicks"] and b["impressions"] > 1.5 * y["impressions"] and abs(p1 - p0) < 3:
            why, do = "season", "It is searched for about as much as a year ago, so this looks like the season. Leave it, and refresh it before the next season."
        elif moved:
            why, do = "own-page-took-over", f"{path_of(moved)} now gets clicks for the same searches. If it answers them better, fine; if not, see 'Competing pages'."
        elif n["impressions"] <= 0.03 * b["impressions"]:
            why, do = "not-shown", "Google (almost) no longer shows it. Run submit.py google inspect on it, and check that it loads, isn't noindex and has the right canonical."
        elif p1 - p0 >= th["position_drop_large"]:
            why, do = "large-drop", ("It fell far in the results. Search its main query, read what ranks now, and compare honestly: is this page still the most useful, current and first-hand? "
                                     "Improve what is missing. Check the Search Status Dashboard for an update on those dates.")
        elif imp > -0.1 and abs(p1 - p0) < 1:
            why, do = "fewer-clicks-same-place", "Shown as often and in the same place, but clicked less. Look at the result page: is the title still the best answer, or does Google now answer above it? Rewrite the title and description if they are weak."
        elif abs(p1 - p0) < 1:
            why, do = "less-demand", "Fewer people search for it; the position is unchanged. Compare the topic in Google Trends before you touch the page."
        else:
            why, do = "small-drop", "It moved a few places. Google advises against drastic changes here: fix facts that are out of date, then wait a few weeks."
        out.append({"url": url, "why": why, "do": do, "clicks": [b["clicks"], n["clicks"]], "impressions": [b["impressions"], n["impressions"]],
                    "position": [round(p0, 1), round(p1, 1)] if p0 and p1 else None, "queries": queries[:3]})
    out.sort(key=lambda x: x["clicks"][1] - x["clicks"][0])
    return out, {"clicks": [site["clicks"][1], site["clicks"][0]], "impressions": [site["impressions"][1], site["impressions"][0]]}


def translations(a: str, b: str, known: dict) -> bool:
    """Pages in two languages: by what the audit read on both, else by a language folder in the address."""
    said = [(known.get(u) or {}).get("lang") or "" for u in (a, b)]
    folder = [m.group(0).strip("/") if m else "" for m in (LOCALE.match(split_url(u).path) for u in (a, b))]
    one, two = (re.split(r"[-_]", x)[0].lower() for x in (said if all(said) else folder))
    return one != two


def competing(data: dict, brands: list[str], th: dict, known: dict | None = None) -> tuple[list, list]:
    """Pairs of pages that Google shows for the same searches, and addresses that are the same page twice."""
    per_page, pairs, twice = defaultdict(float), {}, {}
    q_now = by_query(data["now"]["queries"])
    for q, pages in q_now.items():
        for u, p in pages.items():
            per_page[u] += p["impressions"]
    for q, pages in q_now.items():
        if is_brand(q, brands):
            continue
        ranked = sorted(pages.items(), key=lambda x: -x[1]["impressions"])
        total = sum(p["impressions"] for p in pages.values())
        if total < th["competing_min_impressions"]:
            continue
        for i, (a, pa) in enumerate(ranked):
            for b, pb in ranked[i + 1:]:
                if pb["impressions"] < th["competing_min_share"] * total:
                    break
                if same_address(a) == same_address(b):
                    twice.setdefault(same_address(a), set()).update((a, b))
                    continue
                pa_, pb_ = (LOCALE.sub("", split_url(u).path) for u in (a, b))
                if pa_.strip("/") == pb_.strip("/") or translations(a, b, known or {}):
                    continue  # language versions
                if pa["position"] <= 3.5 and pb["position"] <= 3.5:
                    continue  # two results at the top: nothing to fix
                rec = pairs.setdefault(tuple(sorted((a, b))), [])
                rec.append({"query": q, "impressions": {a: pa["impressions"], b: pb["impressions"]}, "clicks": {a: pa["clicks"], b: pb["clicks"]},
                            "position": {a: round(pa["position"], 1), b: round(pb["position"], 1)}})
    out = []
    for (a, b), qs in pairs.items():
        shared = {u: sum(q["impressions"][u] for q in qs) for u in (a, b)}
        # a real overlap is most of what the smaller page is shown for, not one stray query
        small = min((a, b), key=lambda u: per_page[u])
        if shared[small] < th["competing_min_overlap"] * per_page[small]:
            continue
        clicks = {u: sum(q["clicks"][u] for q in qs) for u in (a, b)}
        keep = max((a, b), key=lambda u: (clicks[u], shared[u]))
        qs.sort(key=lambda q: -sum(q["impressions"].values()))
        out.append({"pages": [keep, b if keep == a else a], "clicks": [clicks[keep], clicks[b if keep == a else a]], "queries": qs[:4], "shared_queries": len(qs)})
    out.sort(key=lambda x: -sum(sum(q["impressions"].values()) for q in x["queries"]))
    return out, [sorted(v) for v in twice.values()]


def unseen(data: dict, known: dict, th: dict) -> list:
    """Indexable pages, old enough, that almost nobody saw in Search in either period."""
    now, before = totals(data["now"]["pages"]), totals(data["before"]["pages"])
    seen = defaultdict(lambda: [0, 0])
    for t in (now, before):
        for u, p in t.items():
            seen[same_address(u)][0] += p["impressions"]
            seen[same_address(u)][1] += p["clicks"]
    out = []
    age = {u: (today() - d.date()).days for u, d in ((u, parse_date(r.get("first_seen"))) for u, r in known.items()) if d}
    watched = max(age.values(), default=0) >= th["unseen_min_age_days"]  # the page list is older than that, so a newcomer is really new
    for url, rec in known.items():
        path = LOCALE.sub("", split_url(url).path)
        if rec.get("removed") or rec.get("noindex") or (NEEDED.search(path) and not ARTICLE.search(path)):
            continue
        canon = rec.get("canonical")
        if canon and same_address(canon) != same_address(url):
            continue
        old = lambda d: bool(d) and (today() - d.date()).days >= th["unseen_min_age_days"]  # noqa: E731
        published = parse_date(rec.get("date_published"))
        if (published and not old(published)) or (not published and watched and age.get(url, 999) < th["unseen_min_age_days"]):
            continue
        imp, clicks = seen[same_address(url)]
        if clicks <= 1 and imp <= th["unseen_max_impressions"]:
            out.append({"url": url, "impressions": imp, "clicks": clicks, "words": rec.get("word_count"), "title": rec.get("title"),
                        "age_known": bool(published or old(parse_date(rec.get("first_seen"))))})
    return sorted(out, key=lambda x: (x["words"] or 0))


def results(data: dict, changed: set, new: set, th: dict) -> dict:
    """Did the changed pages do better than the pages nobody touched? Both had the same season, updates and demand,
    so the difference between them says more than "before and after" does."""
    now, before = ({}, {})
    for name, out in (("now", now), ("before", before)):
        for u, p in totals(data[name]["pages"]).items():
            t = out.setdefault(same_address(u), {"clicks": 0, "impressions": 0})
            for k in t:
                t[k] += p[k]
    zero = {"clicks": 0, "impressions": 0}
    rows = {u: (before.get(u, zero), now.get(u, zero)) for u in {*now, *before}}
    ours = [rows.get(u, (zero, zero)) for u in sorted(changed - new)]
    rest = [r for u, r in sorted(rows.items()) if u not in changed and u not in new]
    total = lambda g, k, i: sum(r[i][k] for r in g)  # noqa: E731
    out = {"changed": len(ours), "others": len(rest), "new_pages": len(new)}
    for name, g in (("changed", ours), ("others", rest)):
        out[f"{name}_clicks"], out[f"{name}_impressions"] = ([total(g, k, 0), total(g, k, 1)] for k in ("clicks", "impressions"))
    out["new_clicks"], out["new_impressions"] = (sum(now.get(u, zero)[k] for u in new) for k in ("clicks", "impressions"))
    out["shown"] = [sum(1 for r in ours if r[i]["impressions"]) for i in (0, 1)]
    if min(len(ours), len(rest)) < th["results_min_pages"]:
        return {**out, "verdict": "too-little-data", "why": f"at least {th['results_min_pages']} changed and {th['results_min_pages']} unchanged pages are needed"}
    for k, least in (("clicks", th["results_min_clicks"]), ("impressions", th["results_min_impressions"])):
        if all(total(g, k, 0) >= least for g in (ours, rest)):
            break
    else:
        return {**out, "verdict": "too-little-data", "why": "too few clicks and impressions before the change to compare with"}

    def ratio(g, h):  # +0.5: a group can have no clicks at all in one period
        a, b, c, d = (total(x, k, i) + 0.5 for x, i in ((g, 1), (g, 0), (h, 1), (h, 0)))
        return a / b / (c / d)
    # how much could the answer change by which pages happen to be in each group? Draw them again many times
    rng = random.Random(7)
    drawn = sorted(ratio(rng.choices(ours, k=len(ours)), rng.choices(rest, k=len(rest))) for _ in range(2000))
    low, high = drawn[50], drawn[-51]  # the middle 95%
    out |= {"measure": k, "times": round(ratio(ours, rest), 2), "range": [round(low, 2), round(high, 2)]}
    return {**out, "verdict": "helped" if low > 1 else "hurt" if high < 1 else "no-clear-difference"}


def print_results(r: dict, data: dict) -> None:
    span = f" ({data['before']['start']} to {data['before']['end']}, then {data['now']['start']} to {data['now']['end']})" if data["now"].get("start") else ""
    print(f"DID THE CHANGES HELP?{span}")
    for name, label in (("changed", "Changed pages"), ("others", "Pages nobody touched")):
        c, i = r[f"{name}_clicks"], r[f"{name}_impressions"]
        print(f"- {label} ({r[name]}): clicks {c[0]:.0f} → {c[1]:.0f}, impressions {i[0]:.0f} → {i[1]:.0f}")
    print(f"- Changed pages that Google showed at all: {r['shown'][0]} → {r['shown'][1]}")
    if r["new_pages"]:
        print(f"- New pages ({r['new_pages']}): {r['new_clicks']:.0f} clicks, {r['new_impressions']:.0f} impressions. Not in the comparison: they have no 'before'")
    if r["verdict"] == "too-little-data":
        print(f"\nNo answer yet: {r['why']}. Say that, not \"it worked\". Compare again when there is more data.")
        return
    says = {"helped": "The changed pages did better than the rest, by more than chance explains.",
            "hurt": "The changed pages did worse than the rest, by more than chance explains. Look at what was changed.",
            "no-clear-difference": "No clear difference: the range includes 1. Say that, not \"it worked\". Compare again in a few weeks."}
    print(f"\n{r['measure'].capitalize()} of the changed pages grew {r['times']} times as much as those of the others (likely between {r['range'][0]} and {r['range'][1]}; 1 = the same).\n{says[r['verdict']]}")
    print("Careful: pages chosen because they had just dropped often recover by themselves, and one page with most of the traffic can decide the result. "
          "A clear answer here is good evidence, not proof.")


ORDER = ("For each: does it help someone who is already on the site? Keep it. Otherwise, in this order: make it worth finding (first-hand facts, "
         "one clear question), or merge it into a stronger page with a 301, or noindex it if only some visitors need it. Google calls deleting a last resort.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--state", help="state dir (default: nearest .get-found/)")
    ap.add_argument("--data", help="file from 'submit.py google periods' (default: search-console.json in the state dir)")
    ap.add_argument("--pages-csv", help="Pages.csv exported from a two-period comparison in Search Console")
    ap.add_argument("--brand", nargs="*", default=[], help="brand names to leave out of competing pages (added to the config's name)")
    ap.add_argument("--results", action="store_true", help="did the work help? Compares the changed pages with the ones nobody touched (data from 'submit.py google periods --since DATE')")
    ap.add_argument("--changed", nargs="+", help="with --results: addresses of the changed pages, or one text file that lists them (default: what the state dir knows as changed since the date)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    state = find_state_dir(a.state)
    th = load_reference("thresholds.json", state)["content"]
    cfg = load_json(state / "config.json", {}) or {}
    if a.pages_csv:
        data = read_csv(a.pages_csv)
    else:
        path = Path(a.data) if a.data else state / "search-console.json"
        data = load_json(path)
        if not data or "now" not in data or "before" not in data:
            die(f"no Search Console data in {path}. Run submit.py google periods, or export the Pages table of a two-period comparison and pass it with --pages-csv")
    inv = load_json(state / "pages.json", {}) or {}
    known = inv.get("pages", {})
    if a.results:
        home = cfg.get("site_url") or next((r["keys"][0] for r in data["now"]["pages"] or data["before"]["pages"]), "")
        listed = a.changed or []
        if len(listed) == 1 and Path(listed[0]).is_file():
            listed = [x.strip() for x in Path(listed[0]).read_text(encoding="utf-8").splitlines() if x.strip() and not x.startswith("#")]
        since = parse_date(data.get("since") or data["now"].get("start"))
        if not listed and not since:
            die("say which pages were changed: --changed /page /other-page, or --changed list.txt")
        after = lambda r, k: (d := parse_date(r.get(k))) and d.date() >= since.date()  # noqa: E731
        first = min((d.date() for r in known.values() if (d := parse_date(r.get("first_seen")))), default=None)
        fresh = {same_address(u) for u, r in known.items() if since and not r.get("removed")
                 and (after(r, "date_published") or (after(r, "first_seen") and first and first < since.date()))}
        changed = {same_address(urllib.parse.urljoin(home, u)) for u in listed} or {same_address(u) for u, r in known.items() if not r.get("removed") and after(r, "last_changed")}
        if not changed:
            die("no changed pages known since that date. Name them: --changed /page /other-page, or --changed list.txt")
        r = results(data, changed, fresh, th)
        print(json.dumps(r, indent=2)) if a.json else print_results(r, data)
        sys.exit(0)
    host = split_url(cfg.get("site_url") or next(iter(known), "") or "").hostname or ""
    brands = a.brand + [x for x in (cfg.get("brand"), cfg.get("name"), cfg.get("site_name")) if isinstance(x, str)]
    if host:
        brands.append(site_key(host).split(".")[0])
    lost, site = losing(data, known, th)
    pairs, twice = competing(data, brands, th, known)
    low = unseen(data, known, th)
    drop = -change(site["clicks"][1], site["clicks"][0])
    whole = site["clicks"][0] >= 50 and drop >= th["site_drop_share"]
    if a.json:
        print(json.dumps({"site": {**site, "site_wide_drop": whole}, "losing": lost, "competing": pairs, "same_page_twice": twice, "unseen": low}, indent=2, ensure_ascii=False))
        sys.exit(1 if lost or pairs or twice or low else 0)
    print(f"Search clicks: {site['clicks'][0]:.0f} → {site['clicks'][1]:.0f}. Impressions: {site['impressions'][0]:.0f} → {site['impressions'][1]:.0f}.")
    if whole:
        print(f"\nThe whole site lost {drop:.0%} of its clicks. Look for one cause first: Manual actions and Security issues, Pages (indexing) and Crawl stats in Search Console, "
              "recent deploys, and the Search Status Dashboard. Only then go page by page.")
    print(f"\n1. LOSING CLICKS ({len(lost)})")
    for x in lost[:15]:
        pos = f", position {x['position'][0]} → {x['position'][1]}" if x["position"] else ""
        print(f"- {path_of(x['url'])}: clicks {x['clicks'][0]:.0f} → {x['clicks'][1]:.0f}, impressions {x['impressions'][0]:.0f} → {x['impressions'][1]:.0f}{pos}\n    {x['why']}: {x['do']}")
        for q in x["queries"][:2]:
            if q["clicks"][0] > q["clicks"][1]:
                print(f"    '{q['query']}' {q['clicks'][0]:.0f} → {q['clicks'][1]:.0f} clicks, position {q['position'][0]} → {q['position'][1] or 'not shown'}")
    print(f"\n2. COMPETING PAGES ({len(pairs)})" + ("" if data["now"]["queries"] else "  not checked: needs query data from submit.py google periods"))
    for x in pairs[:15]:
        q = x["queries"][0]
        k, o = x["pages"]
        print(f"- {path_of(k)} and {path_of(o)}: shown for the same {x['shared_queries']} searches, e.g. '{q['query']}' (positions {q['position'][k]} and {q['position'][o]})\n"
              f"    {path_of(k)} gets more clicks ({x['clicks'][0]:.0f} against {x['clicks'][1]:.0f}). Same question? Move what is unique into it and 301 the other. Different questions? Say so in both titles and first lines, and link them.")
    for g in twice:
        print(f"- One page under {len(g)} addresses: {', '.join(g)}. Redirect or canonicalise to one of them.")
    print(f"\n3. PAGES NOBODY FINDS ({len(low)})" + ("" if known else "  not checked: run audit.py and state.py ingest first"))
    for x in low[:25]:
        print(f"- {path_of(x['url'])}: {x['impressions']:.0f} impressions, {x['clicks']:.0f} clicks" + (f", {x['words']} words" if x["words"] else "")
              + ("" if x["age_known"] else " (age unknown: skip it if it is under 3 months old)"))
    if low:
        print(f"  First check that Google has them (submit.py google inspect). {ORDER}")
    print("\nThe limits used here are rules of thumb, not Google's. 'Competing pages' is SEO practice; Google has no rule against two pages on one topic.")
    sys.exit(1 if lost or pairs or twice or low else 0)


if __name__ == "__main__":
    main()
