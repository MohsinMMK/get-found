"""Structured data (JSON-LD) checks for audit.py: required fields, and markup that doesn't match the page (standard library only).

Google's general rule: mark up only what visitors can see, and keep it true (references/sources.json, google-sd-policies).
"""
from __future__ import annotations

import datetime as dt
import functools
import json
import re

import entity
import said
from _common import normalize_url, parse_date, today, words
from markup_types import APP_TYPES, DECIMAL_COMMA, Names, as_list, details, is_event, types_of

JOB_CLOSED = re.compile(r"\b(applications?(?: for [^.!?]{1,40}?)? (?:(?:are|is|have|has|were) )?(?:now )?closed(?! (?:to|for) )|no longer accepting applications|(?:position|post|role|vacancy|job) (?:has been|is|was) (?:now |already )?(?:filled|closed)|"
                        r"(?:stelle|position) (?:ist |wurde )?(?:bereits )?besetzt|bewerbungsfrist (?:ist )?abgelaufen|(?:poste|offre) (?:est |a été )?(?:déjà )?(?:pourvue?|clôturée?)|"
                        r"(?:puesto|plaza) (?:ya )?cubiert[oa]|oferta cerrada|posizione (?:chiusa|coperta)|vaga (?:preenchida|encerrada)|vacature (?:is )?(?:vervuld|gesloten))\b", re.I)

# what Google's page for each type lists as required (read 2026-12-29); "a|b" = one of them
REQUIRED = {
    "Product": ["name", "offers|review|aggregateRating"], "Event": ["name", "startDate", "location"],
    "JobPosting": ["title", "description", "datePosted", "hiringOrganization", "jobLocation|jobLocationType"],
    "VideoObject": ["name", "thumbnailUrl", "uploadDate"], "Recipe": ["name", "image"], "BreadcrumbList": ["itemListElement"],
    "Review": ["author", "reviewRating"], "AggregateRating": ["ratingValue", "ratingCount|reviewCount"],
    "SoftwareApplication": ["name", "offers", "aggregateRating|review"],
}
SAME_AS = {"MobileApplication": "SoftwareApplication", "WebApplication": "SoftwareApplication", **{t: "Event" for t in (
    "BusinessEvent ChildrensEvent ComedyEvent DanceEvent EducationEvent ExhibitionEvent Festival FoodEvent Hackathon LiteraryEvent MusicEvent ScreeningEvent SocialEvent SportsEvent TheaterEvent VisualArtsEvent").split()}}
ITEM_LIKE = {"Product"} | APP_TYPES
PASSIVE = {"itemReviewed", "itemOffered", "subEvent", "superEvent", "about", "mentions", "isRelatedTo", "isSimilarTo", "hasVariant"}  # described only in passing, or completed by the item around it


def walk_keys(node, parent=None, key=""):
    """Every typed object inside a JSON-LD object, with the object that holds it and the name it stands under."""
    if isinstance(node, dict):
        if node.get("@type"):
            yield node, parent, key
        for k, v in node.items():
            yield from walk_keys(v, node if node.get("@type") else parent, k)
    elif isinstance(node, list):
        for v in node:
            yield from walk_keys(v, parent, key)


def walk(node):
    for n, parent, _ in walk_keys(node):
        yield n, parent


def numbers(text: str) -> set:
    """Numbers as people write them: 1,299.00 and 1.299,00 both give 1299."""
    out = set()
    for raw in re.findall(r"\d[\d.,\u00a0\u202f' ]*\d|\d", text):
        s = re.sub(r"[\u00a0\u202f' ]", "", raw)
        for cand in {s, *re.split(r"[\u00a0\u202f ]", raw)}:
            m = re.fullmatch(r"(\d[\d.,]*?)(?:[.,](\d{1,2}))?", cand)
            if m:
                whole = re.sub(r"[.,]", "", m.group(1))
                out.add(f"{whole}.{(m.group(2) or '').rstrip('0')}".rstrip("."))
        if m := re.fullmatch(r"(\d[\d.,]*)[\u00a0\u202f ]+(\d\d)", raw.strip()):  # £480<sup>50</sup>
            out.add(f"{re.sub(r'[.,]', '', m.group(1))}.{m.group(2).rstrip('0')}".rstrip("."))
    return out


# review services that write the stars into the page by script
REVIEW_WIDGET = re.compile(r"trustpilot|bazaarvoice|yotpo|feefo|judge\.?me|reviews\.(?:io|co\.uk)|stamped\.io|okendo|powerreviews|reevoo|trustedshops|trusted-shops|turnto|loox|kiyoh|ekomi|revoo|junip|fera\.ai|rivyo|ryviu", re.I)


@functools.lru_cache(maxsize=8)
def without_markup(html: str) -> str:
    return re.sub(r"<script[^>]*ld\+json[^>]*>.*?</script>|<(?:meta|link|data)\b[^>]*\bitemprop\b[^>]*>", "", html, flags=re.I | re.S)


def put_in_by_script(html: str, value: str) -> bool:
    """Is this number in the page's scripts or attributes, outside the markup itself? Then a script may show it to visitors."""
    if "." in value:
        value = value + "0" if len(value.split(".")[1]) == 1 else value
    rest = without_markup(html)
    find = re.escape(value) + ("" if "." in value else r"(?:\.00?)?")
    if value.endswith("0") and "." in value:
        find = re.escape(value[:-1]) + "0?"
    return re.search(rf"(?<![\d.,]){find}(?![\d]|[.,]\d)", rest) is not None


def number(value) -> str | None:
    if m := DECIMAL_COMMA.fullmatch(str(value)):  # 49,90
        return f"{m.group(1).replace('.', '')}.{m.group(2).rstrip('0')}".rstrip(".")
    m = re.fullmatch(r"\s*[^\d]{0,4}(\d[\d,]*)(?:\.(\d+))?\s*", str(value))
    return f"{m.group(1).replace(',', '')}.{(m.group(2) or '').rstrip('0')}".rstrip(".") if m else None


def structured_data(url: str, objs: list, text: str, iss, site_name: str = "", html: str = "") -> None:
    seen, on_page, nodes, by_id = set(), None, [], {}
    top = {id(o) for o in objs}
    for obj in objs:
        for node, parent, key in walk_keys(obj):
            if id(node) in seen or (id(node) in top and node is not obj):
                continue
            seen.add(id(node))
            nodes.append((node, parent, key))
            if isinstance(node.get("@id"), str) and len(node) > 2:
                by_id.setdefault(node["@id"], node)
            t = types_of(node)
            t |= {SAME_AS[x] for x in t & set(SAME_AS)}
            if t & entity.BUSINESS_TYPES - entity.NOT_BUSINESS and node.get("name") and not node.get("address") and set(node) - {"@type", "@id", "@context", "name", "url", "sameAs", "logo", "image"} and parent is None:
                iss.add("structured-data", "warn", "sd-missing", f"{sorted(t)[0]} markup for '{str(node['name'])[:40]}' has no address: Google requires name and address for a local business", url)
            elif t & entity.BUSINESS_TYPES - entity.NOT_BUSINESS and parent is None and node.get("address") and not node.get("name") and not node.get("@id"):
                iss.add("structured-data", "warn", "sd-missing", f"{sorted(t)[0]} markup with an address has no name: Google requires both for a local business", url)
            for typ in t & set(REQUIRED) if key not in PASSIVE else []:
                if typ == "Review" and parent is None and not node.get("itemReviewed"):
                    miss = ["itemReviewed"]
                elif len(node) <= 2 and node.get("@id"):
                    continue  # a reference to a node described elsewhere
                elif typ == "Product" and "ProductGroup" in t:
                    continue
                else:
                    miss = [f.replace("|", " or ") for f in REQUIRED[typ] if not any(node.get(k) not in (None, "", []) for k in f.split("|"))]
                if miss:
                    iss.add("structured-data", "info" if typ == "SoftwareApplication" else "warn", "sd-missing", f"{typ} markup has no {', '.join(miss)}: Google lists it as required, so no rich result. "
                            "Add it only if it is true and on the page", url)
            if t & ITEM_LIKE and text:
                on_page = numbers(text) if on_page is None else on_page
                for offer in as_list(node.get("offers")):
                    if not isinstance(offer, dict):
                        continue
                    prices = [number(offer.get(k)) for k in ("price", "lowPrice") if offer.get(k) not in (None, "")]
                    prices += [number(s.get("price")) for s in as_list(offer.get("priceSpecification")) if isinstance(s, dict) and s.get("price")]
                    prices = [p for p in prices if p and p != "0"]
                    if prices and not set(prices) & (on_page | said.written_sums(text)) and said.shows_price(text, offer.get("priceCurrency") or ""):
                        by_script = any(put_in_by_script(html, x) for x in prices)
                        iss.add("structured-data", "info" if by_script else "warn", "price-not-on-page", f"The markup says the price is {prices[0]}, but the page's text shows other prices. Google requires markup to match what visitors see"
                                + (". A script on the page knows the price and may put it in: look at the page in a browser" if by_script else ""), url)
                        break
            if "AggregateRating" in t and text:
                on_page = numbers(text) if on_page is None else on_page
                value = number(node.get("ratingValue"))
                count = number(node.get("ratingCount") or node.get("reviewCount") or "")
                rounded = number(f"{float(value):.1f}") if value else None
                if value and not {value, rounded, count} & (on_page - {None}):
                    by_script = REVIEW_WIDGET.search(html) or any(put_in_by_script(html, x) for x in {value, rounded, count} if x)
                    iss.add("structured-data", "info" if by_script else "warn", "rating-not-on-page", f"The markup claims {value} stars{f' from {count} reviews' if count else ''}, but neither number is in the page's text. "
                            "Show the reviews or remove the markup (a review widget that loads by script is fine: look at the page)", url)
            if "JobPosting" in t:
                end = parse_date(node.get("validThrough"))
                if end and end.date() < today():
                    if not JOB_CLOSED.search(text):  # a past validThrough is one of Google's ways to end a job; visitors need to read it too
                        iss.add("structured-data", "info", "job-expired", f"JobPosting markup ended on {end.date()}, so Google no longer shows the job. The audit found no sentence on the page that says so to visitors: add one, or remove the page (404/410)", url)
                elif closed := next((m for m in JOB_CLOSED.finditer(text) if not re.search(r"\b(?:until|till|once|when|if|after|as soon as|before|unless|bis)\b[^.!?]{0,30}$", text[max(0, m.start() - 40):m.start()], re.I)), None):
                    iss.add("structured-data", "warn", "job-expired", f"The page says '{closed.group(0)}' but still has JobPosting markup{'' if end else ' and no validThrough date'}: remove the markup or the page (404/410), or set validThrough to a past date", url)
            if is_event(t):
                end = parse_date(node.get("endDate")) or parse_date(node.get("startDate"))
                if end and end.date() < today() - dt.timedelta(days=1):
                    iss.add("structured-data", "info", "event-over", f"Event '{str(node.get('name'))[:50]}' was on {end.date()}: update or remove the markup", url)
            for key in ("datePublished", "dateModified"):
                d = parse_date(node.get(key)) if isinstance(node.get(key), str) else None
                if d and d.date() > today() + dt.timedelta(days=1):
                    iss.add("structured-data", "warn", "date-in-future", f"{key} is {d.date()}, in the future", url)
    details(url, nodes, by_id, text, Names(url, objs, site_name), iss)


def thumbnails(objs: list, url: str) -> set:
    out = {t if isinstance(t, str) else (t or {}).get("url") for o in objs for n, _ in walk(o) if "VideoObject" in types_of(n) for t in as_list(n.get("thumbnailUrl"))}
    return {normalize_url(t, url) for t in out if t} - {None}


SOLD_OUT = re.compile(r"\b(sold out|out of stock|currently unavailable|no longer available|discontinued|ausverkauft|nicht (?:mehr )?(?:lieferbar|verfügbar)|épuisé|rupture de stock|agotado|esaurito|esgotado|uitverkocht)\b", re.I)
BUYABLE = re.compile(r"\b(in stock|add to (?:cart|bag|basket)|buy now|order now|pre-?order|in den warenkorb|auf lager|ajouter au panier|en stock|añadir al carrito|aggiungi al carrello|in winkelwagen)\b", re.I)
ARTICLE = {"Article", "BlogPosting", "NewsArticle", "TechArticle"}


def shown_dates(text: str, times: list[str], parts: list[str] = (), html: str = "", writers: list[str] = ()) -> set:
    """Dates a visitor reads as this page's own: 'Published 3 May 2026', a dated line with the writer's name, or the one or two <time> elements of the page."""
    out = said.own_dates(text, list(parts), html, list(writers))
    if not out and 0 < len(times) <= 2:
        out = {d.date() for x in times if (d := parse_date(x))}
    return out


def scale(value) -> float | None:
    try:
        return float(str(value).strip().replace(",", "."))
    except ValueError:
        return None


def truthful(url: str, objs: list, text: str, title: str, times: list[str], iss, html: str = "", parts: list[str] = ()) -> None:
    """Markup that contradicts the page or itself."""
    nodes, seen = [], set()
    for o in objs:
        for n, parent in walk(o):
            if id(n) not in seen:
                seen.add(id(n))
                nodes.append((n, types_of(n), parent))
    have = set(words(text + " " + title))
    # ---------- marked up, but not on the page
    missing = []
    for n, t, _ in nodes if len(have) >= 60 else []:
        for typ, key in (("Review", "reviewBody"), ("Question", "name"), ("Event", "name"), ("Recipe", "name"), ("JobPosting", "title")):
            w = [x for x in words(re.sub(r"<[^>]+>", " ", n[key])) if len(x) > 2] if typ in t and isinstance(n.get(key), str) else []
            if len(w) >= (4 if typ in ("Review", "Question") else 2) and sum(x in have for x in w) < 0.5 * len(w):
                missing.append((typ, n[key]))
    if missing:
        by_script = {t for t, _ in missing} == {"Review"} and (REVIEW_WIDGET.search(html) or re.search(r"<script[^>]+src=[^>]*review|class=[\"'][^\"']*reviews?-(?:widget|app|list|container|root)", html, re.I) or any(" ".join(x.split()[:4]) in re.sub(r"(?is)<script[^>]*ld\+json.*?</script>", "", html) for _, x in missing))
        iss.add("structured-data", "info" if by_script else "warn", "markup-not-on-page", f"{len(missing)} marked-up items are not in the text of the page's HTML, e.g. {missing[0][0]} '{missing[0][1][:70]}'. Google: don't mark up what visitors can't see. Show it or remove the markup" + (" (a review widget that loads by script is fine: look at the page)" if by_script else ""), url)
    for n, t, _ in nodes:
        # ---------- ratings outside their own scale
        value = scale(n.get("ratingValue")) if n.get("ratingValue") is not None else None
        best, worst = scale(n.get("bestRating") or 5), scale(n.get("worstRating") or 1)
        if value is not None and best is not None and worst is not None and not min(worst, 0 if value == 0 and n.get("worstRating") in (0, "0") else worst) <= value <= best:
            iss.add("structured-data", "warn", "rating-out-of-range", f"The markup rates {n['ratingValue']} on a scale from {worst:g} to {best:g} (Google assumes 1 to 5 when bestRating and worstRating are missing)", url)
        # ---------- prices
        if "Offer" in t or t & ITEM_LIKE:
            for o in [n] if "Offer" in t else [x for x in as_list(n.get("offers")) if isinstance(x, dict) and not types_of(x)]:
                price, cur = o.get("price"), o.get("priceCurrency")
                if isinstance(price, str) and price.strip() and not DECIMAL_COMMA.fullmatch(price) and scale(price) is None and not re.fullmatch(r"\d[\d,]*(\.\d+)?", price.strip()):
                    iss.add("structured-data", "warn", "price-format", f"The markup's price is '{price[:30]}': give only the number (49.90) and put the currency in priceCurrency", url)
                if price not in (None, "") and number(price) != "0" and not isinstance(cur, dict) and not re.fullmatch(r"[A-Z]{3}", str(cur or "")) and not o.get("priceSpecification"):
                    iss.add("structured-data", "warn", "price-currency", f"The markup's price has {'no priceCurrency' if not cur else 'the currency ' + repr(str(cur)[:12])}: Google needs the three-letter code, such as USD or EUR", url)
                end = parse_date(o.get("priceValidUntil"))
                if end and end.date() < today():
                    iss.add("structured-data", "warn", "price-expired", f"priceValidUntil was {end.date()}: Google may stop showing the price. Update or remove it", url)
        # ---------- breadcrumb steps
        if "BreadcrumbList" in t:
            steps = [s for s in as_list(n.get("itemListElement")) if isinstance(s, dict)]
            bad = [i for i, s in enumerate(steps) if s.get("position") in (None, "") or not (s.get("name") or isinstance(s.get("item"), dict) and s["item"].get("name")) or (not s.get("item") and i < len(steps) - 1)]
            if bad:
                iss.add("structured-data", "warn", "breadcrumb-incomplete", f"{len(bad)} of {len(steps)} breadcrumb steps have no position, name or item (only the last step may leave out item)", url)
    # ---------- stock
    offers = [o for n, t, _ in nodes if "Product" in t for o in as_list(n.get("offers")) if isinstance(o, dict)]
    told = text
    for n, t, _ in nodes:
        if "Review" in t and isinstance(n.get("reviewBody") or n.get("description"), str):
            told = told.replace((n.get("reviewBody") or n.get("description")).strip(), " ")
    says = next((m for m in SOLD_OUT.finditer(told) if not re.search(r"\b(?:was|were|often|sometimes|usually|always|when|if|once|until|before|had)\b[^.!?]{0,20}$", told[max(0, m.start() - 30):m.start()], re.I)), None)
    if offers and says and not BUYABLE.search(text) and all(str(o.get("availability", "")).endswith("InStock") for o in offers):
        iss.add("structured-data", "warn", "stock-not-as-shown", f"The markup says InStock, but the page says '{says.group(0)}'", url)
    # ---------- dates
    for n, t, _ in nodes:
        if not t & ARTICLE:
            continue
        a, b = (parse_date(n.get(k)) if isinstance(n.get(k), str) else None for k in ("datePublished", "dateModified"))
        if a and b and b.date() < a.date() - dt.timedelta(days=1):
            iss.add("structured-data", "warn", "dates-disagree", f"dateModified ({b.date()}) is before datePublished ({a.date()})", url)
        writers = [str(w.get("name") if isinstance(w, dict) else w or "") for w in as_list(n.get("author"))]
        marked, shown = {d.date() for d in (a, b) if d}, shown_dates(text, times, parts, html, writers)
        if marked and shown and not any(abs((x - y).days) <= 1 for x in marked for y in shown):
            iss.add("structured-data", "warn", "date-not-as-shown", f"The page shows {' and '.join(str(d) for d in sorted(shown))}, but the markup says {' and '.join(str(d) for d in sorted(marked))}. Google asks for the same dates in both", url)
        break


def without_context(raws: list[str]) -> bool:
    """JSON-LD without @context: search engines can't tell which vocabulary it uses."""
    for raw in raws:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        for o in data if isinstance(data, list) else [data]:
            if isinstance(o, dict) and o and "@context" not in o and (o.get("@type") or o.get("@graph")):
                return True
    return False


def images_in(objs: list, url: str) -> set:
    """Addresses of images named in the markup; Google must be able to load each one."""
    out = set()
    for o in objs:
        for n, _ in walk(o):
            for key in ("image", "logo"):  # a video's thumbnailUrl has its own check
                for x in as_list(n.get(key)):
                    x = (x.get("url") or x.get("contentUrl")) if isinstance(x, dict) else x
                    if isinstance(x, str) and x and not x.startswith(("data:", "#")):
                        out.add(normalize_url(x, url))
    return out - {None}
