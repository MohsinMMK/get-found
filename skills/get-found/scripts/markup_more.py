"""The finer rules of Google's pages on structured data: values, times, places, pay, offers, authors, lists, comments (standard library only).

Used by checks.py on the same Page as markup_use.py. A warning only where the markup contradicts itself, the page or a rule in plain words; the rest is info.
"""
from __future__ import annotations

import datetime as dt
import difflib
import re

import entity
from _common import family, is_preview, normalize_url, parse_date, path_of, same_site, split_url, today, words
from markup import ARTICLE, BUYABLE, number, numbers
from markup_types import APP_TYPES, as_list, given, is_event, squash, types_of
from markup_use import Page, day_months, seconds, shares

LEFT = re.compile(r"\s*(?:undefined|null|nan|\[object \w+\]|\{\{[^{}]{0,80}\}\}|\{%[^%]{0,80}%\}|%%?\w+%%?|\$\{[\w.]+\}|lorem ipsum.*)\s*", re.I)
NO_STARS = set("Service WebPage Article BlogPosting NewsArticle TechArticle Person Brand Place Thing WebSite CreativeWork Offer FAQPage ItemPage CollectionPage AboutPage ContactPage Trip TouristTrip TouristAttraction "
               "FinancialProduct Dataset Accommodation Apartment House Room PostalAddress ProfessionalServiceOffer Blog ItemList".split())
ZONES = {c: z for z, cs in {"Europe/Berlin": "DE", "Europe/Vienna": "AT", "Europe/Zurich": "CH", "Europe/Paris": "FR", "Europe/Rome": "IT", "Europe/Amsterdam": "NL", "Europe/Brussels": "BE", "Europe/Luxembourg": "LU", "Europe/Warsaw": "PL",
                            "Europe/Prague": "CZ", "Europe/Bratislava": "SK", "Europe/Budapest": "HU", "Europe/Copenhagen": "DK", "Europe/Stockholm": "SE", "Europe/Oslo": "NO", "Europe/Helsinki": "FI", "Europe/Tallinn": "EE",
                            "Europe/Riga": "LV", "Europe/Vilnius": "LT", "Europe/Athens": "GR", "Europe/Bucharest": "RO", "Europe/Sofia": "BG", "Europe/Zagreb": "HR", "Europe/Ljubljana": "SI", "Europe/London": "GB", "Europe/Dublin": "IE",
                            "Asia/Kolkata": "IN", "Asia/Tokyo": "JP", "Asia/Seoul": "KR", "Asia/Singapore": "SG", "Asia/Hong_Kong": "HK", "Asia/Bangkok": "TH", "Asia/Manila": "PH", "Asia/Dubai": "AE", "Europe/Istanbul": "TR",
                            "Africa/Johannesburg": "ZA", "Africa/Cairo": "EG", "Africa/Nairobi": "KE", "Africa/Lagos": "NG", "Pacific/Auckland": "NZ"}.items() for c in cs.split()}
COUNTRY = {"germany": "DE", "deutschland": "DE", "deu": "DE", "austria": "AT", "österreich": "AT", "switzerland": "CH", "schweiz": "CH", "france": "FR", "fra": "FR", "italy": "IT", "italia": "IT", "spain": "ES", "españa": "ES", "netherlands": "NL",
           "the netherlands": "NL", "nederland": "NL", "belgium": "BE", "united kingdom": "GB", "uk": "GB", "gbr": "GB", "great britain": "GB", "england": "GB", "scotland": "GB", "wales": "GB", "ireland": "IE", "united states": "US", "usa": "US",
           "united states of america": "US", "canada": "CA", "australia": "AU", "india": "IN", "japan": "JP", "poland": "PL", "sweden": "SE", "norway": "NO", "denmark": "DK", "portugal": "PT", "new zealand": "NZ"}
# rough boxes: south, north, west, east
BOX = {"GB": (49, 61, -9, 2), "IE": (51, 56, -11, -5), "DE": (47, 56, 5, 16), "FR": (41, 52, -6, 10), "IT": (35, 48, 6, 19), "ES": (27, 44, -19, 5), "PT": (30, 43, -32, -6), "NL": (50, 54, 3, 8), "BE": (49, 52, 2, 7), "AT": (46, 50, 9, 18), "CH": (45, 48, 5, 11),
       "US": (18, 72, -180, -66), "CA": (41, 84, -142, -52), "AU": (-44, -10, 112, 155), "NZ": (-48, -34, 166, 180), "IN": (6, 36, 68, 98), "SE": (55, 70, 10, 25), "NO": (57, 72, 4, 32), "DK": (54, 58, 8, 16), "PL": (49, 55, 14, 25), "ZA": (-35, -22, 16, 33), "JP": (24, 46, 122, 146)}
_AMOUNT = r"[$£€]\s?\d[\d,.]*\s?k?(?:\s?(?:-|–|to)\s?[$£€]?\s?\d[\d,.]*\s?k?)?"
PAY = re.compile(rf"\b(?:salary|pay|wages?|rate of pay|gehalt)\b[^.!?\n]{{0,30}}?{_AMOUNT}|{_AMOUNT}\s?(?:gross\s)?(?:a|per|an|each|/|p\.)\s?(?:hour|year|month|week|annum|day|hr)\b", re.I)
NOT_PAY = re.compile(r"\b(?:bonus|allowance|turnover|referral|voucher|travel|revenue|budget|grant)\b", re.I)
CLOSES = re.compile(r"\b(?:apply (?:by|before|until|no later than)|applications? (?:by|before|until|clos(?:e|es|ing)(?: date)?(?: on)?|deadline|(?:are )?due(?: by)?|must (?:reach us|arrive|be in) by|(?:are )?(?:welcome|open|accepted) until)|"
                    r"clos(?:es|ing)(?: date)?(?: for applications)?(?: is| on)?|deadline(?: for applications| to apply)?(?: is)?|last day (?:to apply|for applications)(?: is)?|bewerbungs(?:schluss|frist)(?: ist)?|bewerben (?:sie sich )?bis(?: zum)?|"
                    r"date limite(?: de candidature)?|fecha límite|scadenza|sluitingsdatum)\b\W{0,3}", re.I)
FROM_HOME = re.compile(r"\bremote(?:ly)?\b|\bwork(?:ing)? from (?:home|anywhere)\b|\bhome[- ]?(?:office|based|working)\b|\btele(?:commut\w+|work\w*|arbeit)\b|\banywhere\b|\bfrom home\b|\bvon zu ?hause\b|\bà distance\b|\ben remoto\b|\bat home\b", re.I)
DUTY = re.compile(r"\b(?:editor|author|writer|founder|co-?founder|ceo|cto|owner|director|manager|journalist|reporter|head of|consultant|specialist|expert|coach|professor|redakteur(?:in)?|autor(?:in)?|rédacteur|editora?)\b", re.I)
FIRM = re.compile(r"\b(?:ltd|limited|gmbh|inc|llc|plc|ag|kg|s\.?a\.?r\.?l|bv|team|editorial|redaktion|staff|newsroom)\.?\s*$", re.I)
FILLER = re.compile(r"\s*(?:anonymous|verified (?:buyer|customer|purchase)|customer|guest|user|admin|shop user|happy customer|satisfied customer|kunde|kundin|gast|anonym|client|cliente|n/?a|unknown)\s*", re.I)
NO_BRAND = re.compile(r"\s*(?:n/?a|none|no ?brand|unbranded|generic|default|unknown|brand|does not apply|-+)\s*", re.I)
KINDS = {"Dentist": r"dentists?|dental (?:practice|surgery|clinic)|zahnarzt\w*", "Restaurant": r"restaurants?|bistro|pizzeria|trattoria", "HairSalon": r"hair ?(?:salon|dressers?)|barber ?shop|friseur\w*", "Plumber": r"plumbers?|plumbing",
         "Hotel": r"hotel", "Bakery": r"bakery|bäckerei", "CafeOrCoffeeShop": r"caf[eé]|coffee ?(?:shop|house)", "Florist": r"florists?", "Pharmacy": r"pharmacy|apotheke", "Electrician": r"electricians?", "RealEstateAgent": r"estate agents?|realtors?",
         "AutoRepair": r"car repairs?|auto repair|garage services|autowerkstatt", "VeterinaryCare": r"vets?|veterinary (?:practice|clinic|surgery)|tierarzt\w*", "BookStore": r"book ?shop|bookstore|buchhandlung", "Locksmith": r"locksmiths?",
         "LegalService": r"solicitors?|law firm|lawyers?|rechtsanw\w+", "ExerciseGym": r"gym|fitness studio", "BikeStore": r"(?:bike|bicycle) (?:shop|store)", "RoofingContractor": r"roofers?|roofing"}
WORDS_FOR_IT = {"color": "color", "size": "size", "suggestedage": "suggestedAge", "suggestedgender": "suggestedGender", "material": "material", "pattern": "pattern"}
# names Google's pages use; a key that differs from one of these only by capitals or a slip of one or two letters is a mistake
NAMED = """acceptedAnswer address addressCountry addressLocality addressRegion aggregateRating alternateName answerCount applicantLocationRequirements applicableCountry applicationCategory author availability baseSalary bestRating brand breadcrumb
contactPoint contentUrl cookTime cssSelector dateModified datePosted datePublished dayOfWeek deliveryTime description directApply duration embedUrl employmentType endDate eventAttendanceMode eventStatus geo gtin handlingTime hasMerchantReturnPolicy
hasVariant headline highPrice hiringOrganization identifier image inProductGroupWithID interactionStatistic isAccessibleForFree itemCondition itemListElement itemOffered itemReviewed jobLocation jobLocationType keywords latitude logo longitude lowPrice
mainEntity merchantReturnDays nutrition offerCount offers openingHours openingHoursSpecification operatingSystem organizer performer position postalCode prepTime price priceCurrency priceRange priceSpecification priceValidUntil productGroupID
publisher ratingCount ratingValue recipeCategory recipeCuisine recipeIngredient recipeInstructions recipeYield returnFees returnMethod returnPolicyCategory review reviewCount reviewRating sameAs shippingDestination shippingDetails shippingRate
startDate startOffset streetAddress suggestedAnswer telephone thumbnailUrl totalTime transitTime upvoteCount uploadDate userInteractionCount validFrom validThrough variesBy worstRating""".split()
LOWER = {k.lower(): k for k in NAMED}
ALSO_REAL = {"brands", "reviews", "actor", "actors", "member", "founders", "employees", "performers", "colleagues", "members", "contactpoints", "awards", "award", "itemlistorder", "authors", "offer", "reviewbody", "reviewedby", "reviewaspect", "ratingexplanation",
             "servicetype", "openinghours", "publication", "images", "geowithin", "prices", "startoffset", "endoffset", "pricetype", "position", "positions", "validin", "validfor", "validuntil", "embeddedtextcaption", "datecreated", "dateissued",
             "datevehiclefirstregistered", "identifiers", "mainentityofpage", "addressregion", "keyword", "sizes", "gtin8", "gtin12", "gtin13", "gtin14", "geomidpoint", "productid", "eventschedule", "starttime", "endtime", "duedate", "bestof",
             "contentsize", "contentrating", "headline", "answerexplanation", "logos", "offersprice", "recipient", "orderstatus", "itemshipped", "isbn", "maintainer", "publishers", "startdate", "enddate"}


def clocks(text: str) -> set:
    """Times of day in a text, as minutes after midnight."""
    out = set()
    for h, m, half in re.findall(r"(?<![\d.,:€£$])(\d{1,2})[:.h](\d\d)(?!\d|[.,]\d)\s?([ap]\.?\s?m\b)?", text, re.I):
        out.add((int(h) % 12 + (12 if half.lower().startswith("p") else 0) if half else int(h)) * 60 + int(m))
    for h, half in re.findall(r"(?<![\d.,:€£$])(\d{1,2})\s?([ap]\.?\s?m\b)", text, re.I):
        out.add((int(h) % 12 + (12 if half.lower().startswith("p") else 0)) * 60)
    out |= {int(h) * 60 for h in re.findall(r"\b(\d{1,2}) (?:uhr|heures?)\b", text, re.I)}
    return {x for x in out if x < 1440}


def country_of(v) -> str:
    v = next((x for x in as_list(v)), "")
    v = str(v.get("name") or v.get("identifier") or "") if isinstance(v, dict) else str(v or "")
    return COUNTRY.get(v.strip().lower(), v.strip().upper() if len(v.strip()) == 2 else "")


def zone_of(country: str):
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(ZONES[country])
    except Exception:  # noqa: BLE001 - no such country in the table, or no time zone data on this computer
        return None


def is_firm(t: set) -> bool:
    return bool(t & (entity.ORG_TYPES | entity.BUSINESS_TYPES)) or any(x.endswith("Organization") for x in t)


_SUM = r"(?:[$£€]\s?\d+(?:[.,]\d\d)?|\d+(?:[.,]\d\d)?\s?(?:€|eur|usd|gbp|pounds?|dollars?|%))"
RETURN_COSTS = re.compile(rf"\b(?:take|takes|deduct|deducts|deducted|charge|charges|keep|withhold|subtract)\b[^.!?\n]{{0,30}}?{_SUM}[^.!?\n]{{0,60}}?\b(?:refund|returns?|returned)\b|"
                          rf"\b(?:returns?|refund)\b[^.!?\n]{{0,40}}?\b(?:costs?|fee of|less|minus|deduct\w*|charge\w* of)\b[^.!?\n]{{0,20}}?{_SUM}|"
                          r"\byou (?:arrange and )?(?:pay|cover|bear)[^.!?\n]{0,40}\breturn(?:s|ing)?\b|\breturns?\b[^.!?\n]{0,40}\bat your own (?:cost|expense)\b", re.I)


def once(g: Page, sev: str, code: str, about: str, msg: str) -> None:
    """A finding that a template repeats on many pages: markup_far.py reports it once, with the number of pages."""
    g.facts.setdefault("once", {}).setdefault((sev, code, about), msg)


def as_text(v) -> str:
    return str(v.get("name") or "") if isinstance(v, dict) else str(v or "")


def values(g: Page) -> None:
    """Every type: leftovers, country codes, names of properties, pictures without address, ranges."""
    from checks import ISO3166
    left, tags, typos, empty = {}, [], {}, []
    for n, t, parent, key in g.nodes:
        for k, v in n.items():
            for x in as_list(v):
                if isinstance(x, str) and k not in ("articleBody", "text", "@id", "@context") and (LEFT.fullmatch(x) and not (k in ("name", "alternateName") and x.strip()[1:] == "an")
                                                                                                    or re.search(r"/(?:undefined|null|NaN)$", x) and re.match(r"https?:|/", x)):
                    left.setdefault((k, x.strip()[:40]), t)
                if isinstance(x, str) and k in ("name", "headline", "sku", "recipeIngredient") and (m := re.search(r"</?(?:b|i|em|strong|span|br|p|div|a|sup|sub|h\d)\b[^>]*>|&(?:amp|quot|nbsp|lt|gt|#\d{2,4});", x)) and m.group(0) not in g.heads:
                    tags.append((k, x))
            low = k.lower()
            if k[:1] != "@" and ":" not in k and k not in NAMED:
                if low in LOWER and LOWER[low].lower() == low:
                    typos[k] = LOWER[low]
                elif len(k) >= 7 and low not in ALSO_REAL and (near := difflib.get_close_matches(low, LOWER, 1, 0.88)) and abs(len(near[0]) - len(low)) <= 1 and near[0].rstrip("s") != low.rstrip("s"):
                    typos[k] = LOWER[near[0]]
                elif len(k) >= 7 and low not in ALSO_REAL and any(sorted(low) == sorted(x) for x in LOWER):
                    typos[k] = LOWER[next(x for x in LOWER if sorted(low) == sorted(x))]
        for k in ("image", "logo", "thumbnailUrl"):
            for x in g.full(n.get(k)):
                if isinstance(x, dict) and not x.get("@id") and not any(given(x, w) for w in ("url", "contentUrl", "thumbnailUrl")) and types_of(x) <= {"ImageObject"}:
                    empty.append((k, sorted(t)[0] if t else "item"))
        for k in ("addressCountry", "applicableCountry", "returnPolicyCountry"):
            for x in as_list(n.get(k)):
                name = as_text(x).strip()
                if name and name.upper() not in ISO3166 and not LEFT.fullmatch(name) and name.upper() != "EU" and not (parent and types_of(parent) & entity.BUSINESS_TYPES and entity.is_home_path(g.url)):
                    code = country_of(name)
                    ship = k != "addressCountry" or key == "shippingDestination"
                    once(g, "warn" if ship else "info", "country-code", k, f"{k} is '{name[:30]}' in the {sorted(types_of(parent) if parent else t)[0]} markup: Google asks for the two-letter code{', ' + code if code and code != name.upper() else ', such as DE or US'}")
                    break
        for a, b in (("lowPrice", "highPrice"), ("minValue", "maxValue")):
            x, y = (float(v) if (v := number(n.get(k))) else None for k in (a, b))
            if x is not None and y is not None and x > y:
                g.add("warn", "sd-range", f"The markup's {a} ({n[a]}) is higher than its {b} ({n[b]}): swap them")
    for (k, x), t in list(left.items())[:3]:
        g.add("warn", "markup-leftover", f"{k} of the {sorted(t)[0]} markup is '{x}': a placeholder that the template or program left behind. Google takes it as the real value. Fill it in, or leave the property out")
    if tags:
        g.add("info", "markup-html-in-name", f"{tags[0][0]} in the markup is '{tags[0][1][:60]}': give plain text there, without HTML tags or encoded signs")
    for k, right in list(typos.items())[:4]:
        g.add("warn", "sd-property-typo", f"The markup has the property '{k}': schema.org writes it {right}, and capitals and spelling count. Google ignores the value as it stands")
    if empty:
        g.add("warn", "image-object-empty", f"{empty[0][0]} of the {empty[0][1]} markup is an ImageObject without url or contentUrl: Google can't tell which picture is meant")
    if any(n.get(k) and re.search(r"T\d\d:\d\d", str(n[k])) and not re.search(r"(?:Z|[+-]\d\d:?\d\d)$", str(n[k]).strip()) for n, t, _, _ in g.nodes if t & (ARTICLE | {"VideoObject", "DiscussionForumPosting", "Question", "Answer"}) for k in ("datePublished", "dateModified", "uploadDate")):
        g.facts["no_zone"] = True


def context(g: Page, html: str) -> None:
    for c in dict.fromkeys(re.findall(r"[\"']@context[\"']\s*:\s*\[?\s*[\"']([^\"']+)[\"']", "".join(re.findall(r"<script[^>]*ld\+json[^>]*>(.*?)</script>", html, re.I | re.S)))):
        host = (split_url(c if "://" in c else "https://" + c.lstrip("/")).hostname or "").removeprefix("www.")
        if host != "schema.org" and (difflib.SequenceMatcher(None, host, "schema.org").ratio() > 0.75):
            g.add("warn", "sd-context", f"The markup's @context is '{c[:50]}': only https://schema.org is read. With this address none of the block counts")
    if re.search(r"<[^>]+\b(?:itemtype|typeof|vocab)=[\"']?(?:https?:)?//(?:rdf\.|www\.)?data-vocabulary\.org", html, re.I):
        g.add("warn", "sd-context", "The page has markup in the old data-vocabulary.org vocabulary, which Google stopped reading in 2020: use the schema.org type instead")


def stars(g: Page) -> None:
    for n, t, parent, key in g.nodes:
        if not t & {"AggregateRating", "Review"}:
            continue
        about = [parent] if parent and key in ("aggregateRating", "review", "reviews") else [x for x in g.full(n.get("itemReviewed")) if isinstance(x, dict)]
        for b in about:
            kinds = types_of(b)
            if kinds and kinds <= NO_STARS:
                g.add("warn", "rating-wrong-type", f"The {'rating' if 'AggregateRating' in t else 'review'} in the markup belongs to a {sorted(kinds)[0]}{' (' + repr(as_text(b)[:40]) + ')' if as_text(b) else ''}: Google shows stars only for certain types, "
                      "such as Product, Recipe, Book, Course, Event, Movie, LocalBusiness or SoftwareApplication, and this isn't one of them")
                break
    for n, t, _, _ in g.nodes:
        inner = [r for k in ("review", "reviews") for r in g.full(n.get(k)) if isinstance(r, dict)]
        if t <= NO_STARS or len(inner) < 1:
            continue
        rated = [float(v) for r in inner for x in g.full(r.get("reviewRating")) if isinstance(x, dict) and (v := number(x.get("ratingValue")))]
        if len(rated) >= 2 and not given(n, "aggregateRating"):
            g.add("warn", "rating-no-average", f"The markup gives {len(rated)} reviews of {as_text(n)[:40] or 'the item'} but no aggregateRating: when several reviews are marked up, Google also wants their average")
        for a in g.full(n.get("aggregateRating")):
            count = number(a.get("reviewCount") or a.get("ratingCount")) if isinstance(a, dict) else None
            mean = number(a.get("ratingValue")) if isinstance(a, dict) else None
            if len(rated) >= 2 and mean and count == str(len(inner)) == str(len(rated)) and abs(sum(rated) / len(rated) - float(mean)) > 0.3:
                g.add("warn", "rating-average-wrong", f"The markup says {mean} stars from {count} reviews, but these {count} reviews, all in the markup, average {sum(rated) / len(rated):.1f}")
        for r in inner:
            other = next((as_text(x) for x in g.full(r.get("itemReviewed")) if isinstance(x, dict) and as_text(x)), "")
            if other and as_text(n) and squash(other) != squash(as_text(n)) and squash(other) not in squash(as_text(n)) and squash(as_text(n)) not in squash(other):
                g.add("warn", "review-other-item", f"A review inside the markup of '{as_text(n)[:40]}' names another item as reviewed: '{other[:40]}'. A review inside an item is about that item")
                break
    names = [as_text(a) for n, t, _, _ in g.nodes if "Review" in t for a in g.full(n.get("author"))]
    if bad := [x for x in names if FILLER.fullmatch(x)]:
        g.add("warn" if len(bad) >= 3 or len(bad) == len(names) >= 2 else "info", "review-author-filler", f"{len(bad)} of {len(names)} reviews in the markup were written by '{bad[0].strip()}': Google wants the real name of the person or team")
    elif two := next((x for x in names if re.fullmatch(r"[A-Z][\w.'’ -]+ (?:and|&) [A-Z][\w.'’ -]+", x) and not FIRM.search(x) and len(words(x)) >= 4), ""):
        g.add("info", "review-author-filler", f"One review's author is '{two[:50]}': name one person or team for each review")
    if m := re.search(r"(?:\b\d+\s?% off|\bdiscount|\bvoucher|\bcoupon|\bgift card|\bfree gift|[$£€]\s?\d+)[^.!?\n]{0,60}\b(?:five|5)[- ]star (?:review|rating)|\b(?:five|5)[- ]star (?:review|rating)[^.!?\n]{0,60}(?:\b\d+\s?% off|\bdiscount|\bvoucher|\bcoupon|\bgift card|\bfree gift)", g.text, re.I):
        g.add("warn", "reviews-for-reward", f"The page offers something for good reviews ('{m.group(0)[:80]}'): Google forbids reviews that are bought. Ask for honest ones, whatever the number of stars")


def times(g: Page) -> None:
    """When and where: events and opening hours."""
    evs = [n for n in (n for n, t, _, key in g.nodes if is_event(t) and key not in ("about", "mentions", "itemReviewed", "superEvent", "workFeatured") and not (len(n) <= 2 and n.get("@id")))]
    shown = clocks(g.text)
    for n in evs[:6]:
        name = as_text(n)[:40]
        places = [x for x in g.full(n.get("location")) if isinstance(x, dict)]
        real = [x for x in places if "VirtualLocation" not in types_of(x)]
        addr = [a for x in real for a in g.full(x.get("address"))]
        country = next((c for a in addr if isinstance(a, dict) and (c := country_of(a.get("addressCountry")))), "")
        starts = as_list(n.get("startDate"))
        if len(starts) > 1 or len({squash(as_text(x)) for x in real}) > 1:
            g.add("warn", "event-several-dates", f"The Event markup for '{name}' has {f'{len(starts)} start dates' if len(starts) > 1 else f'{len(real)} venues'}: Google wants one Event for each performance, with one start and one place")
            continue
        for k in ("startDate", "endDate"):
            v = str(n.get(k) or "").strip()
            m = re.fullmatch(r"(\d{4}-\d\d-\d\d)T(\d\d):(\d\d)(?::\d\d(?:\.\d+)?)?(Z|[+-]\d\d:?\d\d)?", v)
            if not m:
                day = parse_date(v) if re.fullmatch(r"\d{4}-\d\d-\d\d", v) else None
                if day and k == "startDate" and len(evs) == 1 and shown:
                    for d in re.finditer(rf"\b{day.day}(?:st|nd|rd|th|\.)?\b[^.!?\n]{{0,40}}", g.text):
                        near = g.text[d.start():d.end() + 25]
                        if (day.day, day.month) in day_months(near) and (at := clocks(near)) and not re.search(r"doors|box office|phone lines|bookings? (?:open|close)", g.text[max(0, d.start() - 30):d.end() + 25], re.I):
                            g.add("info", "event-time-missing", f"The page says when '{name}' starts ({min(at) // 60}:{min(at) % 60:02d}), the markup gives only the date: add the time with its offset, such as {v}T{min(at) // 60:02d}:{min(at) % 60:02d}:00+01:00")
                            break
                continue
            raw = int(m.group(2)) * 60 + int(m.group(3))
            if not m.group(4):
                if real:
                    g.add("info", "event-time-offset", f"{k} of '{name}' is {v} without an offset from UTC: Google asks for the local time with its offset, such as {v[:16]}:00+02:00")
                    break
                continue
            zone = zone_of(country)
            moment = parse_date(v)
            if zone and moment and moment.tzinfo:
                local = moment.astimezone(zone)
                at = local.hour * 60 + local.minute
                if at != raw and raw in shown and at not in shown:
                    off = dt.datetime.fromisoformat(f"{m.group(1)}T{m.group(2)}:{m.group(3)}:00").replace(tzinfo=zone).strftime("%z")
                    g.add("warn", "event-time-offset", f"{k} of '{name}' is {v}: the page says {raw // 60}:{raw % 60:02d}, but with this offset Google shows {local:%H:%M} in {country}. Write the local time with its own offset ({v[:16]}:00{off[:3]}:{off[3:]})")
                    break
        for a in addr[:1]:
            town = next((str(x.get("addressLocality")) for x in addr if isinstance(x, dict) and x.get("addressLocality")), "")
            if (isinstance(a, dict) and given(a, "addressLocality") and not given(a, "streetAddress")) or isinstance(a, str) and a.strip() and not re.search(r"\d|,", a):
                g.add("info", "event-place-thin", f"The address of '{name}' in the markup is only '{(town or str(a))[:40]}': Google asks for the street and number of the venue too")
            elif town and any(squash(as_text(x)) == squash(town) for x in real):
                g.add("info", "event-place-thin", f"The venue of '{name}' in the markup is called '{town[:40]}', the name of the town: give the name of the hall or place")
            title = as_text(n)
            venue = next((as_text(x) for x in real if len(as_text(x)) >= 5), "")
            extra = re.search(r"\bwww\.|https?://|\.(?:com|org|net|co\.uk|de|fr)\b", title, re.I) or (re.search(rf"(?:\bat\b|\bin\b|@|,|[-–|])\s*(?:the )?{re.escape(venue)}", title, re.I) if venue else None)
            if extra:
                once(g, "warn" if "." in extra.group(0) else "info", "event-name-promo", "name", f"The event's name in the markup is '{title[:70]}': give only the title. The {'web address' if '.' in extra.group(0) else 'venue'} has its own field")
            elif re.fullmatch(r"\s*(?:concert|workshop|party|event|show|festival|meeting|course|class)\s*", title, re.I):
                g.add("info", "event-name-promo", f"The event is called only '{title.strip()}' in the markup: give its real title, so that people can tell it from others")
        for o in g.full(n.get("offers")):
            state = str(o.get("availability") or "").rsplit("/", 1)[-1] if isinstance(o, dict) else ""
            if state and state not in ("InStock", "SoldOut", "PreOrder"):
                g.add("info", "event-ticket-status", f"The tickets for '{name}' are marked '{state[:30]}': for events Google reads only InStock, SoldOut and PreOrder")
                break
    # ---------- opening hours
    for n, t, _, _ in g.nodes:
        rows = [h for k in ("openingHoursSpecification", "specialOpeningHoursSpecification") for h in g.full(n.get(k)) if isinstance(h, dict)]
        if not rows:
            continue
        zero = [h for h in rows if re.match(r"T?00:00", str(h.get("opens") or "")) and re.match(r"T?00:00", str(h.get("closes") or "")) and not given(h, "validFrom")]
        days = {re.split(r"[/#]", str(d))[-1] for h in zero for d in as_list(h.get("dayOfWeek"))}
        if zero and (len(days) >= 7 or re.search(r"\b24/7\b|\bround the clock\b|\bopen (?:for )?24 hours\b|\b24 hours a day\b|\brund um die uhr\b", g.text, re.I)):
            g.add("warn", "hours-round-the-clock", "The opening hours in the markup run from 00:00 to 00:00: Google reads that as closed all day. For open round the clock write opens 00:00 and closes 23:59")
        half = [h for h in rows if given(h, "opens") != given(h, "closes")]
        nameless = [h for h in rows if not given(h, "dayOfWeek") and not given(h, "validFrom") and not given(h, "validThrough") and (given(h, "opens") or given(h, "closes"))]
        if half or nameless:
            g.add("warn", "hours-incomplete", f"An entry of the opening hours in the markup has {'only ' + ('opens' if given(half[0], 'opens') else 'closes') if half else 'no dayOfWeek'}: each entry needs its days, an opening and a closing time")
        season = [h for h in rows if given(h, "validFrom") or given(h, "validThrough")]
        if one := [h for h in season if given(h, "validFrom") != given(h, "validThrough") and given(h, "validThrough")]:
            g.add("info", "hours-out-of-date", f"Seasonal opening hours in the markup have validThrough {one[0]['validThrough']} but no validFrom: Google asks for the first and the last day")
        ends = [e.date() for h in season if (e := parse_date(str(h.get("validThrough") or "")))]
        if ends and len(ends) == len(season) and max(ends) < today() - dt.timedelta(days=60):
            g.add("info", "hours-out-of-date", f"The special opening hours in the markup ended on {max(ends)}: remove them or put in this year's")
        break


def jobs(g: Page) -> None:
    nodes = [n for n in g.of("JobPosting") if n.get("title")]
    if not nodes or len({squash(n["title"]) for n in nodes}) != 1:
        return
    n, text = nodes[0], g.text
    remote = "TELECOMMUTE" in as_list(n.get("jobLocationType"))
    ends = parse_date(str(n.get("validThrough") or ""))
    for m in CLOSES.finditer(text):
        found = {(d, mo) for d, mo in day_months(re.split(r"[.!?] [A-Z]|\n", text[m.end():m.end() + 40])[0]) if 1 <= mo <= 12 and 1 <= d <= 31}
        if not found:
            continue
        said_ = text[m.start():m.end() + 24].strip()
        if ends is None and not given(n, "validThrough"):
            g.add("warn", "job-closing-date", f"The page gives a closing date ('{said_}…'), the JobPosting markup has no validThrough: Google requires it when a job has an end date, else the job stays in the results after it is gone")
        elif ends and not found & {((ends + dt.timedelta(days=x)).day, (ends + dt.timedelta(days=x)).month) for x in (-1, 0, 1)}:
            g.add("warn", "job-closing-date", f"The page says '{said_}…', but validThrough in the markup is {ends.date()}: Google goes by the markup. Give both the same date")
        break
    if not given(n, "baseSalary") and (m := next((m for m in PAY.finditer(text) if not NOT_PAY.search(text[max(0, m.start() - 40):m.end() + 25])), None)):
        g.add("info", "salary-missing", f"The page names the pay ('{m.group(0)[:50]}'), the markup has no baseSalary: Google shows it and lets people filter by it")
    for q in as_list(n.get("jobLocation")):
        if isinstance(q, str) and q.strip():
            g.add("warn", "job-place", f"jobLocation is the text '{q[:40]}': Google requires a Place with an address (PostalAddress)")
        elif isinstance(q, dict) and not remote:
            for a in g.full(q.get("address")):
                if isinstance(a, dict) and not given(a, "addressLocality") and not given(a, "postalCode") and not a.get("@id"):
                    g.add("info", "job-place", "The job's address in the markup names no town and no postcode: Google shows a job to people nearby only when it knows where the work is")
        break
    kinds = [str(x).rsplit("/", 1)[-1] for x in as_list(n.get("jobLocationType")) if x]
    if kinds and "TELECOMMUTE" not in kinds:
        g.add("warn", "job-remote", f"jobLocationType is '{kinds[0][:30]}': Google knows only TELECOMMUTE, for jobs done from home all the time. Leave the property out for every other job")
    about = str(n.get("description") or "")
    if remote and not FROM_HOME.search(text + " " + about + " " + g.heads) and re.match(r"en|de|fr|es|$", (g.p.lang or "").lower()):
        g.add("warn", "job-remote", "The markup says the job is fully remote (TELECOMMUTE), but neither the page nor the description says so: Google requires the description to make it clear")
    where = [as_text(x) for x in as_list(n.get("applicantLocationRequirements"))]
    if where and not remote:
        g.add("warn", "job-remote", "The markup has applicantLocationRequirements without jobLocationType TELECOMMUTE: it is only for fully remote jobs")
    elif bad := next((x for x in where if re.fullmatch(r"\s*(?:anywhere|world ?wide|global(?:ly)?|remote|any|everywhere)\s*", x, re.I)), ""):
        g.add("warn", "job-remote", f"applicantLocationRequirements is '{bad.strip()}': Google needs the name of a country, state or town, so list the countries people may live in")
    for q in as_list(n.get("baseSalary")):
        if not isinstance(q, dict):
            g.add("info" if number(q) and given(n, "salaryCurrency") else "warn", "salary-format", f"baseSalary is '{str(q)[:30]}': Google reads it only as a MonetaryAmount with currency, value and unitText")
            break
        v = q.get("value") if isinstance(q.get("value"), dict) else q
        got = {k: v[k] for k in ("value", "minValue", "maxValue") if v.get(k) not in (None, "") and not isinstance(v.get(k), dict)}
        if wrong := next((str(x) for x in got.values() if not re.fullmatch(r"\s*\d+(?:\.\d+)?\s*", str(x)) or float(x) <= 0), None):
            g.add("warn", "salary-format", f"The pay in the markup is '{wrong[:30]}': give a plain number above 0, without currency sign, words or thousands separator")
        elif got and not (given(q, "currency") or given(v, "currency") or given(n, "salaryCurrency")):
            g.add("warn", "salary-format", "The pay in the markup has no currency: add the three-letter code, such as EUR")
        elif got and not given(v, "unitText"):
            g.add("info", "salary-format", f"The pay in the markup doesn't say for which period ({'unitText stands on MonetaryAmount; it belongs in value' if given(q, 'unitText') else 'no unitText'}): HOUR, DAY, WEEK, MONTH or YEAR")
        break
    if len(about) > 500 and not re.search(r"<\w+|&lt;\w+|\n", about):
        g.add("warn", "job-description-plain", f"The job's description in the markup is one block of {len(words(about))} words: Google requires paragraphs, with <p>, <br>, <ul> or line breaks")
    posted = parse_date(str(n.get("datePosted") or ""))
    if posted and (posted.date() > today() + dt.timedelta(days=1) or ends and posted.date() > ends.date()):
        g.add("warn", "job-dates", f"datePosted is {posted.date()}, {'after the closing date ' + str(ends.date()) if ends and posted.date() > ends.date() else 'in the future'}: give the day the job was first posted")
    if m := re.search(r"\bwe(?:['’]re| are) (?:hiring|looking)\b|\bnow hiring\b|\bjoin our team\b|\burgently\b|\bwanted\b|\bapply now\b|\bwir suchen\b|\bgesucht\b", str(n["title"]), re.I):
        g.add("info", "job-title-extra", f"The job title in the markup is '{str(n['title'])[:70]}': Google wants only the title there, without words such as '{m.group(0)}'")
    if (d := n.get("directApply")) not in (None, "", True, False) and str(d).lower() not in ("true", "false"):
        g.add("warn", "sd-unknown-value", f"directApply is '{str(d)[:20]}': only true or false")
    for x in g.full(n.get("experienceRequirements")):
        if isinstance(x, dict) and given(x, "monthsOfExperience") and not re.fullmatch(r"\s*\d+(?:\.\d+)?\s*", str(x["monthsOfExperience"])):
            g.add("warn", "sd-unknown-value", f"monthsOfExperience is '{str(x['monthsOfExperience'])[:20]}': give the number of months only")
    allowed = {"highschool", "associatedegree", "bachelordegree", "professionalcertificate", "postgraduatedegree"}
    for x in g.full(n.get("educationRequirements")):
        if isinstance(x, dict) and (c := next((str(c) for c in as_list(x.get("credentialCategory")) if squash(c) not in allowed), "")):
            g.add("warn", "sd-unknown-value", f"credentialCategory is '{c[:30]}': Google reads high school, associate degree, bachelor degree, professional certificate and postgraduate degree")


def struck_prices(html: str) -> tuple[set, str]:
    """(numbers that stand only in struck-through text, the page's HTML without that text)."""
    cut = re.sub(r"<(del|s|strike)\b[^>]*>.{0,300}?</\1>|<(\w+)\b[^>]*(?:text-decoration\s*:\s*line-through)[^>]*>.{0,300}?</\2>", " ", html, flags=re.I | re.S)
    if cut == html:
        return set(), html
    bare = lambda h: re.sub(r"<(script|style|template)\b.*?</\1>|<[^>]+>", " ", h, flags=re.I | re.S)  # noqa: E731
    return numbers(bare(html)) - numbers(bare(cut)), cut


def offers(g: Page) -> None:
    sells = BUYABLE.search(g.text)
    items = g.of("Product", "ProductGroup", *APP_TYPES)
    struck, rest = struck_prices(g.html)
    for n in items[:12]:
        t, name = types_of(n), as_text(n)[:40]
        got = [o for o in g.full(n.get("offers")) if isinstance(o, dict)]
        if any(isinstance(o, (str, int, float)) for o in as_list(n.get("offers")) if o not in ("",)):
            g.add("warn", "offer-format", f"offers of '{name}' is the plain value '{str(as_list(n['offers'])[0])[:30]}': Google needs an Offer with price and priceCurrency")
        group = [x for x, k, _, _ in g.nodes if "ProductGroup" in k and any(v is n for v in g.full(x.get("hasVariant")))]
        if "Product" in t and got and sells and not given(n, "image") and not any(given(x, "image") for x in group) and any(given(o, "price") or given(o, "priceSpecification") for o in got):
            g.add("warn", "product-no-image", f"The Product markup for '{name}' has an offer but no image: Google requires a picture for products that are for sale on the page")
        kinds = set().union(*(types_of(o) for o in got)) if got else set()
        if "Product" in t and kinds == {"AggregateOffer"} and sells and not any(given(o, "offers") for o in got) and not re.search(r"\b(?:sellers?|compare prices|marketplace|anbieter|preisvergleich)\b", g.text, re.I):
            low, high = (number(got[0].get(k)) for k in ("lowPrice", "highPrice"))
            g.add("warn" if not high or low == high else "info", "offer-kind", f"'{name}' is sold on this page, but its markup has an AggregateOffer, which is for lists of offers from several sellers: Google shows a product for sale only with an Offer and its price")
        for o in got:
            specs = [s for s in g.full(o.get("priceSpecification")) if isinstance(s, dict)]
            now = [s for s in specs if not given(s, "priceType")]
            paid = number(o.get("price")) or next((number(s.get("price")) for s in now if s.get("price")), None)
            if specs and not now and not given(o, "price"):
                g.add("warn", "price-type", f"Every price of '{name}' in the markup has a priceType ({str(specs[0]['priceType']).rsplit('/', 1)[-1][:24]}): the price people pay now must have none. priceType is for the old price beside it")
            for s in specs:
                old = number(s.get("price"))
                if re.search(r"Strikethrough|ListPrice|MSRP|SRP", str(s.get("priceType"))) and paid and old and float(old) < float(paid) and not given(s, "referenceQuantity") and not given(s, "validForMemberTier"):
                    g.add("warn", "price-type", f"The old price of '{name}' in the markup ({old}) is lower than the current one ({paid}): the two seem to be mixed up")
            low = {x for x in numbers(re.sub(r"<[^>]+>", " ", rest)) if paid and float(paid) * 0.2 <= float(x) < float(paid)} if paid in struck else set()
            if paid and paid in struck and any(re.search(rf"[$£€]\s?{re.escape(x.split('.')[0])}\b|\b{re.escape(x.split('.')[0])}(?:[.,]\d\d)?\s?[$£€]", g.text.replace(",", "")) for x in low):
                g.add("warn", "price-old", f"The markup's price for '{name}' is {paid}, which the page shows struck through: Google wants the price a customer pays now")
            over = next((d for x in [o, *now] for k in ("validThrough",) if (d := parse_date(str(x.get(k) or ""))) and d.date() < today() - dt.timedelta(days=1)), None)
            if over and not given(o, "priceValidUntil"):
                g.add("warn", "price-expired", f"The offer for '{name}' ended on {over.date()} according to validThrough: Google no longer shows it. Update or remove the date")
            if len(as_list(o.get("availability"))) > 1:
                g.add("warn", "offer-format", f"The offer for '{name}' has {len(as_list(o['availability']))} values of availability: give the one that is true")
            shipping(g, o, name)
            a, b = parse_date(str(o.get("validFrom") or "")), parse_date(str(o.get("validThrough") or o.get("priceValidUntil") or ""))
            if a and b and a.date() > b.date():
                g.add("warn", "dates-backwards", f"The offer for '{name}' ends ({b.date()}) before it starts ({a.date()})")
        brands = [as_text(x).strip() for x in g.full(n.get("brand"))]
        if len(set(brands)) > 1 or any(NO_BRAND.fullmatch(x) for x in brands if x):
            g.add("warn", "brand-value", f"The brand of '{name}' in the markup is {' and '.join(repr(x[:30]) for x in brands[:3])}: a product has one real brand. Without one, leave the property out")
        if (sku := n.get("sku")) and re.search(r"\s", str(sku)):
            g.add("warn", "sku-format", f"The sku of '{name}' is '{str(sku)[:30]}': Google allows no spaces in it")
    if sells and items and (m := re.search(r"\bfree (?:uk |standard |next[- ]day )?(?:delivery|shipping|postage)\b(?![^.!?\n]{0,25}\b(?:over|on orders|for members|when|from|above|if|with)\b)", g.text, re.I)):
        prices = [o for n in items for o in g.full(n.get("offers")) if isinstance(o, dict)]
        if prices and not any(given(s, "shippingRate") or given(s, "hasShippingService") for o in prices for s in g.full(o.get("shippingDetails")) if isinstance(s, dict)):
            once(g, "info", "shipping-details", "free", f"The page promises '{m.group(0)}', the offer in the markup doesn't: shippingDetails with a shippingRate of 0 lets Google show it. Not needed if Merchant Center has your delivery costs")
    if "VideoGame" in set().union(*(types_of(n) for n in g.of("VideoGame")), set()) and not any(types_of(n) & APP_TYPES for n in g.of("VideoGame")):
        g.add("info", "sd-missing", "A game is marked up only as VideoGame: for a result as an app Google wants a second type beside it, such as [\"VideoGame\", \"MobileApplication\"]")
    variants(g)


def shipping(g: Page, o: dict, name: str) -> None:
    for s in g.full(o.get("shippingDetails")):
        if not isinstance(s, dict) or s.get("@id") and len(s) <= 2:
            continue
        rates = [r for r in g.full(s.get("shippingRate")) if isinstance(r, dict)]
        miss = [w for w in ("shippingRate", "deliveryTime") if not given(s, w)]
        if miss and not given(s, "hasShippingService") and not s.get("@id"):
            once(g, "info", "shipping-details", "parts", f"The delivery details of '{name}' in the markup have no {' and no '.join(miss)}: Google uses them only with cost, time and area")
        for r in rates:
            if any(r.get(k) not in (None, "") and not re.fullmatch(r"\s*\d+(?:\.\d+)?\s*", str(r[k])) for k in ("value", "maxValue")):
                g.add("warn", "offer-format", f"The delivery cost of '{name}' in the markup is '{str(r.get('value') or r.get('maxValue'))[:20]}': give the plain number, with a point and without currency sign")
            elif r.get("currency") and o.get("priceCurrency") and r["currency"] != o["priceCurrency"] and float(r.get("value") or r.get("maxValue") or 0) > 0:
                g.add("warn", "offer-format", f"The delivery cost of '{name}' is in {r['currency']}, its price in {o['priceCurrency']}: Google wants one currency within an offer")
        for d in g.full(s.get("deliveryTime")):
            if isinstance(d, str) and d.strip():
                g.add("warn", "delivery-time", f"deliveryTime of '{name}' is the text '{d[:30]}': Google needs ShippingDeliveryTime with handlingTime and transitTime in days")
            for k in ("handlingTime", "transitTime"):
                for q in g.full(d.get(k)) if isinstance(d, dict) else []:
                    if not isinstance(q, dict):
                        continue
                    unit = str(q.get("unitCode") or q.get("unitText") or "")
                    odd = next((str(q[w]) for w in ("minValue", "maxValue", "value") if q.get(w) not in (None, "") and not re.fullmatch(r"\s*\d+\s*", str(q[w]))), "")
                    if odd or unit.upper() not in ("DAY", "D"):
                        once(g, "warn", "delivery-time", k, f"{k} of '{name}' {'is ' + repr(odd[:12]) if odd else 'has the unit ' + repr(unit[:20]) if unit else 'has no unitCode'}: Google wants whole days with unitCode DAY")
                        return


def variants(g: Page) -> None:
    for n in g.of("ProductGroup")[:3]:
        kids = [v for v in g.full(n.get("hasVariant")) if isinstance(v, dict)]
        full = [v for v in kids if set(v) - {"@type", "@id", "url", "@context"}]
        name = as_text(n)[:40]
        if not kids:
            g.add("info", "variant-incomplete", f"The ProductGroup '{name}' has no hasVariant: Google needs the variants, here or on their own pages with isVariantOf")
            continue
        if not full:
            continue
        lacks = [w for w in ("offers", "image", "name") if not given(n, w) and any(not given(v, w) for v in full)]
        if lacks:
            some = next(v for v in full if not given(v, lacks[0]))
            g.add("warn" if lacks != ["name"] else "info", "variant-incomplete", f"{sum(not given(v, lacks[0]) for v in full)} of {len(full)} variants of '{name}' have no {' and no '.join(lacks)} ({as_text(some)[:30] or some.get('sku') or 'without name'}): each variant needs what a product needs")
        at = [next((o.get("url") for o in g.full(v.get("offers")) if isinstance(o, dict) and o.get("url")), None) or v.get("url") for v in full]
        if len(full) >= 2 and (not any(at) or len(set(map(str, at))) == 1):
            g.add("warn" if any(at) else "info", "variant-address", f"All {len(full)} variants of '{name}' {'have the same address, ' + path_of(normalize_url(str(at[0]), g.url) or '/') if any(at) else 'have no address'}: each needs its own that opens the page with this variant chosen, such as ?color=oak")
        by = [re.split(r"[/#]", str(x))[-1] for x in as_list(n.get("variesBy")) if x]
        bad = [x for x in by if squash(x) not in WORDS_FOR_IT]
        if not by or bad:
            g.add("info", "varies-by", f"variesBy of '{name}' is {repr(bad[0][:30]) if bad else 'missing'}: Google knows color, size, suggestedAge, suggestedGender, material and pattern")
        good = [WORDS_FOR_IT[squash(x)] for x in by if squash(x) in WORDS_FOR_IT]
        if good and len(full) >= 2:
            kinds = [tuple(str(as_text(v.get(k)) or "") for k in good) for v in full]
            if any(not any(k) for k in kinds) or len(set(kinds)) < len(kinds):
                g.add("warn", "varies-by", f"The variants of '{name}' differ in {' and '.join(good)} according to variesBy, but {'some have no value for it' if any(not any(k) for k in kinds) else 'two of them have the same value'}: Google can't tell them apart")
        if len(full) >= 2 and not any(v.get(k) for v in full for k in ("sku", "gtin", "gtin13", "gtin12", "gtin14", "gtin8", "mpn", "@id")):
            g.add("info", "variant-codes", f"The variants of '{name}' have no sku or gtin: Google wants one for each, so that it can tell them apart")
        if len(full) >= 3 and len({squash(as_text(v)) for v in full}) == 1 and as_text(full[0]):
            g.add("info", "varies-by", f"All {len(full)} variants are called '{as_text(full[0])[:40]}': say in the name which one it is, such as '{as_text(full[0])[:30]} – oak, 40 cm'")


def writers(g: Page) -> None:
    kinds = ARTICLE | {"DiscussionForumPosting", "SocialMediaPosting"}
    site = {squash(as_text(n)) for n, t, _, _ in g.nodes if t & {"Organization", "WebSite", "NewsMediaOrganization"} | t & entity.ORG_TYPES} - {""}
    for n in g.of(*kinds)[:1]:
        people = g.full(n.get("author"))
        names = [as_text(a).strip() for a in people if not isinstance((a.get("name") if isinstance(a, dict) else a), list)]
        if any(isinstance(a, dict) and isinstance(a.get("name"), list) for a in people):
            g.add("warn", "sd-author-name", "The author's name in the markup is a list of names: give each author an entry of their own")
        for a, name in zip(people, names):
            t = types_of(a) if isinstance(a, dict) else set()
            org = is_firm(t)
            lead = re.match(r"(?:(?:Dr|Prof|Mr|Mrs|Ms|Mx|Dipl)\b\.?(?:[- ]\w+\.)?\s+(?=[A-Z])|(?i:posted|written|text|author|autor|reviewed)\b(?i:\s+(?:by|von))?\s*:?\s+(?=[A-Z]))", name)
            tail = re.search(r"\s(?:\||–|-|•)\s+(.+)$|,\s+(.+)$", name)
            duty = tail and not org and (DUTY.search(tail.group(1) or tail.group(2)) or squash(tail.group(1) or tail.group(2)) in site)
            if (lead and not org) or duty:
                g.add("warn", "sd-author-name", f"The author's name in the markup is '{name[:60]}': Google wants only the name there. {'The title goes into honorificPrefix' if lead and lead.group(0)[0] in 'DPM' and not duty else 'The post goes into jobTitle, the firm into publisher' if duty else 'Drop the lead-in'}")
            elif t and not org and not t & {"Person"} and "@id" not in a:
                g.add("warn", "author-type", f"The author '{name[:40]}' has the type {sorted(t)[0]} in the markup: Google knows only Person and Organization there")
            elif "Person" in t and name and (FIRM.search(name) or squash(name) in site):
                g.add("info", "author-type", f"The author '{name[:40]}' is marked up as Person but looks like a firm or team: use Organization")
            if isinstance(a, dict) and name and not given(a, "url") and not given(a, "sameAs") and not a.get("@id"):
                link = next((x["href"] for x in g.p.anchor_info if squash(x.get("text")) == squash(name) and x["href"] and not x["href"].startswith(("#", "mailto:"))), "")
                if link:
                    once(g, "info", "author-address", "no url", f"The page links the name {name[:40]} to {path_of(normalize_url(link, g.url) or '/')}, the author markup has no url: add it, so that Google can tell who the author is")
            elif isinstance(a, dict) and name and isinstance(a.get("url"), str):
                g.facts.setdefault("authors", []).append((name, normalize_url(a["url"], g.url), org or squash(name) in site))
        two = re.search(r"\b[Bb]y ([A-Z][\w'’-]+(?: [A-Z][\w'’.-]+){1,2}) (?:and|&) ([A-Z][\w'’-]+(?: [A-Z][\w'’-]+){1,2})\b", g.text[:6000])
        if two and len(names) == 1 and not FIRM.search(two.group(2)):
            on = [x for x in two.groups() if squash(x) in squash(names[0])]
            if len(on) == 1:
                g.add("warn", "author-missing-in-markup", f"The page names two authors, {two.group(1)} and {two.group(2)}, the markup only {on[0]}: Google wants every author in the markup, each in an entry of their own")
        # ---------- closed to visitors, open in the markup
        closed = re.search(r"class=[\"']?[^\"'>]*\b(?:paywall|subscriber-only|premium-content)\b|\bsubscribe to (?:read on|read|continue reading|keep reading|unlock)\b", g.html, re.I)
        if closed and str(n.get("isAccessibleForFree")).lower() == "true":
            g.add("warn" if re.search(r"\bsubscribe to (?:read on|continue reading|keep reading|unlock)\b", g.text, re.I) else "info", "paywall-open", "The markup says the article is free to read (isAccessibleForFree true), but the page asks visitors to subscribe to read on: set it to false and name the closed part in hasPart, or Google may take it for cloaking")
    for n, t, _, _ in g.nodes:
        if str(n.get("isAccessibleForFree")).lower() == "false" and "WebPageElement" not in t:
            for part in g.full(n.get("hasPart")):
                sel = part.get("cssSelector") if isinstance(part, dict) else None
                if isinstance(part, dict) and str(part.get("isAccessibleForFree")).lower() == "false" and not sel:
                    g.add("info", "paywall-selector", "The markup says a part of the article is closed but not which: add cssSelector with the class of that part, such as .paywall")
                elif any(isinstance(s, str) and s.strip().startswith(".") and not re.fullmatch(r"\s*\.[A-Za-z_-][\w-]*(?:\s*,\s*\.[A-Za-z_-][\w-]*)*\s*", s) for s in as_list(sel)):
                    g.add("info", "paywall-selector", f"The paywall markup's cssSelector is '{str(as_list(sel)[0])[:40]}': Google supports only a plain class name, such as .paywall")
    looked = [normalize_url(str(n.get("url")), g.url) for n in g.of("DiscussionForumPosting") if n.get("url")]
    g.facts["posts"] = looked


def ways(g: Page) -> None:
    """Breadcrumbs and lists."""
    site = split_url(g.url).hostname or ""
    for n in g.of("BreadcrumbList"):
        raw = [x for x in g.full(n.get("itemListElement")) if isinstance(x, dict)]
        if any("ListItem" not in types_of(x) and "@id" not in x for x in raw):
            g.add("warn", "breadcrumb-format", f"A step of the breadcrumb markup {'is a ' + sorted(types_of(x))[0] if (x := next(x for x in raw if 'ListItem' not in types_of(x) and '@id' not in x)) and types_of(x) else 'has no type'}: Google requires ListItem with position, name and item")
        steps = [x for x in raw if "ListItem" in types_of(x)]
        pos = [str(x.get("position")).strip() for x in steps if x.get("position") not in (None, "")]
        if pos and (any(not p.isdigit() for p in pos) or min(int(p) for p in pos if p.isdigit()) != 1):
            odd = next((p for p in pos if not p.isdigit()), min(pos))
            g.add("warn", "breadcrumb-format", f"The breadcrumb markup starts at position {odd!r}: number the steps 1, 2, 3 …")
        for i, x in enumerate(steps):
            item = x.get("item")
            lead = (item.get("@id") or item.get("url")) if isinstance(item, dict) else item
            if (isinstance(item, dict) and not lead or isinstance(item, str) and item.strip() and not re.match(r"https?://|/|\.|\?|#|[\w-]+[./]", item.strip())) and i < len(steps) - 1:
                g.add("warn", "breadcrumb-format", f"The step '{as_text(x)[:30] or i + 1}' of the breadcrumb markup has no address in item ({str(item if isinstance(item, str) else as_text(item))[:30]!r}): Google requires the page's URL there")
                break
            host = split_url(normalize_url(str(lead or ""), g.url) or "").hostname or ""
            if host and host != site and (family(host) != family(site) or re.match(r"(?:staging|dev|test|preview|localhost|stage)\b", host)):
                g.add("warn", "breadcrumb-other-site", f"The step '{as_text(x)[:30] or i + 1}' of the breadcrumb markup leads to {host}, not to this website: the steps must follow this site's own path")
                break
        nav = re.search(r"<(nav|ol|ul|div|p)\b[^>]*breadcrumb[^>]*>(.{10,3000}?)</\1>", g.html, re.I | re.S)
        trail = " ".join(re.sub(r"<[^>]+>", " ", nav.group(2)).split()) if nav else ""
        if trail and len(re.findall(r"<a\b", nav.group(2), re.I)) >= 2:
            off = [as_text(x) or as_text(x.get("item")) for x in steps[:-1]]
            off = [x for x in off if len(words(x)) >= 1 and shares(x, trail) == 0 and any(len(w) > 2 for w in words(x)) and not re.fullmatch(r"home(?:page)?|start(?:seite)?|accueil|inicio", x.strip(), re.I)]
            if off:
                g.add("info", "breadcrumb-not-as-shown", f"The breadcrumb markup has the step '{off[0][:40]}', the trail on the page reads '{trail[:70]}': use the names visitors see")
    for n in g.of("ItemList"):
        raw = [x for x in as_list(n.get("itemListElement")) if x]
        kinds = set().union(*(types_of(x.get("item")) if isinstance(x, dict) and isinstance(x.get("item"), dict) else types_of(x) if isinstance(x, dict) else set() for x in raw)) if raw else set()
        rich = bool(kinds & {"Recipe", "Course", "Movie", "Restaurant"})
        loose = [x for x in raw if isinstance(x, str) or "ListItem" not in types_of(x) and "@id" not in x]
        if loose and len(raw) >= 2:
            g.add("warn" if rich else "info", "list-markup", f"{len(loose)} of {len(raw)} entries of the ItemList markup are no ListItem: Google needs ListItem with position and either url or item")
        rows = [x for x in raw if isinstance(x, dict) and "ListItem" in types_of(x)]
        empty = [x for x in rows if not given(x, "url") and not given(x, "item")]
        whole = [x for x in rows if isinstance(x.get("item"), dict) and len(x["item"]) > 2]
        if rows and len(empty) == len(rows):
            g.add("info", "list-markup", "The entries of the ItemList markup have neither url nor item: Google can't tell which pages or things are listed")
        elif 0 < len(whole) < len(rows) and rich:
            g.add("warn", "list-markup", "Some entries of the ItemList markup hold the whole item and others only an address: Google wants one kind throughout")
        if any(str(x.get("position")).strip() == "0" for x in rows):
            g.add("warn", "list-markup", "The ItemList markup counts from 0: Google wants the first entry at position 1")
        lone = [normalize_url(str(x["item"].get("url") or x.get("url") or ""), g.url) or "" for x in whole]
        if rich and len(whole) >= 2 and any("#" in u and u.split("#")[0] == g.url.split("#")[0] and not re.search(rf"\b(?:id|name)=[\"']?{re.escape(u.split('#')[1])}[\"'\s>]", g.html) for u in lone):
            g.add("info", "list-markup", "An address in the ItemList markup points to an anchor that this page doesn't have: give the entry's heading that id")
        g.facts.setdefault("addresses", []).extend((u, "an entry of the list markup") for x in rows[:12] for u in [normalize_url(str(x.get("url") or (x["item"].get("url") if isinstance(x.get("item"), dict) else x.get("item")) or ""), g.url)] if u and "#" not in u)


def goes_on(g: Page, said_: str) -> str:
    """The words with which a text goes on on the page after the marked part ends in mid-sentence or mid-paragraph; '' if it doesn't."""
    s = " ".join(re.sub(r"<[^>]+>", " ", str(said_ or "")).split()).rstrip("…. ")
    page = " ".join(g.text.split())
    if len(s) < 60 or (at := page.find(s[-60:])) < 0:
        return ""
    rest = page[at + 60:]
    if re.match(r" ?[a-zäöüéè]|, |\w", rest):
        return rest[:40].strip()
    para = next((x for x in (" ".join(x.split()) for x in g.p.main_parts) if s[-60:] in x), "")
    more = para.split(s[-60:], 1)[1] if para else ""
    return more.strip(". ")[:40] if len(words(more)) >= 30 else ""


def talk(g: Page) -> None:
    """Forum posts, comments, questions and answers."""
    forum = bool(g.of("DiscussionForumPosting", "SocialMediaPosting"))
    bad = []
    for n, t, parent, key in g.nodes:
        if "Comment" in t and key == "comment" and not (len(n) <= 2 and n.get("@id")):
            miss = [k for k in ("author", "datePublished") if not given(n, k)] + ([] if any(given(n, k) for k in ("text", "image", "video", "sharedContent")) else ["text"])
            if miss:
                bad.append(miss)
        if t & {"DiscussionForumPosting", "SocialMediaPosting", "Comment", "Question", "Answer"} and (forum or "QAPage" in {x for m, y, _, _ in g.nodes for x in y}):
            for a in g.full(n.get("author")):
                if isinstance(a, dict) and not given(a, "name") and not a.get("@id"):
                    g.add("warn", "forum-author", f"The author of a {sorted(t)[0]} in the markup has no name: Google requires the name visitors see")
                elif isinstance(a, dict) and types_of(a) and "Person" not in types_of(a) and not is_firm(types_of(a)):
                    g.add("warn", "forum-author", f"The author of a {sorted(t)[0]} has the type {sorted(types_of(a))[0]}: Google knows only Person and Organization there")
                elif isinstance(a, str) and a.strip():
                    once(g, "info", "forum-author", "text", f"The author of a {sorted(t)[0]} is the plain text '{a[:30]}': Google asks for a Person or Organization with a name and the address of the profile")
                else:
                    continue
                break
            text = n.get("text") or n.get("articleBody")
            if isinstance(text, str) and not re.search(r"(?:…|\.\.\.)\s*$", text) and (more := goes_on(g, text)):
                g.add("warn" if re.match(r"[a-zäöü,]", more) else "info", "post-text-cut", f"The text of the {sorted(t)[0]} in the markup stops at '…{str(text).strip()[-40:]}', on the page it goes on ('{more}…'): Google wants the whole text")
    if bad:
        g.add("warn" if forum else "info", "forum-comment-incomplete", f"{len(bad)} comments in the markup have no {' and no '.join(max(bad, key=len))}: Google requires author, date and text for each comment")
    pages = g.of("QAPage")
    if len({id(n) for n in pages}) > 1 and len({str(sorted(squash(as_text(q)) for q in g.full(n.get("mainEntity")) if isinstance(q, dict))) for n in pages}) > 1:
        g.add("warn", "qa-page-misused", f"The page has {len(pages)} QAPage blocks with different questions: Google allows one per page")
    for n in pages[:1]:
        for q in [q for q in g.full(n.get("mainEntity")) if isinstance(q, dict)][:1]:
            if types_of(q) and "Question" not in types_of(q):
                g.add("warn", "qa-page-misused", f"mainEntity of the QAPage markup is a {sorted(types_of(q))[0]}: Google requires a Question there")
                continue
            if not given(q, "name"):
                g.add("warn", "sd-missing", "The question in the QAPage markup has no name: Google requires the title of the question there")
            answers = [a for k in ("acceptedAnswer", "suggestedAnswer") for a in g.full(q.get(k)) if isinstance(a, dict)]
            if any(not given(a, "text") and not given(a, "image") and not given(a, "video") for a in answers):
                g.add("warn", "sd-missing", "An answer in the QAPage markup has no text: Google requires the whole answer there")
            seen = re.search(r"\b(\d{1,3}) answers\b", " ".join(t for _, t in g.p.headings) + " " + g.text, re.I)
            if seen and int(seen.group(1)) > len(answers) and str(q.get("answerCount")) not in (seen.group(1), "None", ""):
                g.add("warn", "qa-answers-missing", f"The page shows {seen.group(0)}, the markup says answerCount {q.get('answerCount')} and holds {len(answers)}: Google wants the full number and every answer on the page")
    if not pages and not g.of("FAQPage", "Quiz") and any("Question" in t and parent is None and (given(n, "acceptedAnswer") or given(n, "suggestedAnswer")) for n, t, parent, _ in g.nodes):
        g.add("info", "qa-page-misused", "A Question with answers stands alone in the markup: Google reads it only as mainEntity of a QAPage, and only on pages where visitors can answer")


def recipes(g: Page) -> None:
    for n in g.of("Recipe")[:1]:
        how = as_list(n.get("recipeInstructions"))
        steps = [s for x in how if isinstance(x, dict) for s in ([x] if "HowToStep" in types_of(x) else [y for y in as_list(x.get("itemListElement")) if isinstance(y, dict)])]
        if len(how) == 1 and isinstance(how[0], str) and len(how[0]) > 200 and re.search(r"<ol\b[^>]*>(?:(?!</ol>).)*?(?:<li\b(?:(?!</ol>).)*?){3}", g.html, re.I | re.S):
            g.add("info", "recipe-steps-format", "The recipe's instructions are one block of text in the markup, on the page they are numbered steps: give each step as a HowToStep")
        if len(steps) >= 2 and all(re.fullmatch(r"\s*(?:step|schritt|étape|paso)?\s*\d+\s*[.:]?\s*", str(s.get("name") or "x"), re.I) for s in steps):
            g.add("info", "recipe-steps-format", f"The steps in the recipe markup are called '{str(steps[0]['name']).strip()}', '{str(steps[1]['name']).strip()}' …: say in the name what is done, or leave the name out")
        elif bad := next((str(s["text"]) for s in steps if re.match(r"\s*(?:step \d+\b|\d+[.)]\s|directions\b|instructions\b|watch the video)", str(s.get("text") or ""), re.I)), ""):
            g.add("info", "recipe-steps-format", f"A step's text in the recipe markup begins with '{bad.strip()[:20]}': give only the instruction, without number or heading")
        food = [str(x) for x in as_list(n.get("recipeIngredient")) if isinstance(x, str)]
        lump = next((x for x in food if "\n" in x.strip() or len(re.findall(r"(?:^|,\s*)\d+(?:[.,/]\d+)?\s?(?:g|kg|ml|l|tbsp|tsp|cups?|oz)\b", x, re.I)) >= 2), "")
        title = next((x for x in food if x.strip().endswith(":")), "")
        if lump or title:
            g.add("info", "recipe-ingredients-format", f"recipeIngredient has the entry '{(lump or title).strip()[:50]}': " + ("give each ingredient as an entry of its own" if lump else "that is a heading, not an ingredient. Leave it out"))
        a, b, c = (seconds(n.get(k)) for k in ("prepTime", "cookTime", "totalTime"))
        if c is not None and a is not None and b is not None and c < max(a, b):
            g.add("warn", "recipe-times", f"totalTime ({n['totalTime']}) is shorter than prepTime ({n['prepTime']}) or cookTime ({n['cookTime']}) alone")
        elif c is not None and a is not None and b is not None and c < a + b:
            g.add("info", "recipe-times", f"totalTime ({n['totalTime']}) is less than prepTime and cookTime together ({n['prepTime']}, {n['cookTime']})")
        elif (a is None) != (b is None) and c is None:
            g.add("info", "recipe-times", f"The recipe has {'cookTime' if a is None else 'prepTime'} without {'prepTime' if a is None else 'cookTime'}: Google wants both or totalTime")
        if (y := as_list(n.get("recipeYield"))) and not any(re.search(r"\d", str(x)) for x in y):
            g.add("info", "recipe-times", f"recipeYield is '{str(y[0])[:30]}': give the number of servings")


def clips(g: Page) -> None:
    films = g.of("VideoObject")
    for n in films[:4]:
        name = as_text(n)[:40]
        if (e := str(n.get("embedUrl") or "")) and re.search(r"youtube\.com/watch|youtu\.be/|//(?:www\.)?vimeo\.com/\d+", e):
            g.add("warn", "video-address", f"embedUrl of '{name}' is the page where the video is watched ({e[:50]}): Google needs the address of the player, such as https://www.youtube.com/embed/…")
        if (c := str(n.get("contentUrl") or "")) and re.search(r"youtube\.com/(?:watch|embed)|youtu\.be/|vimeo\.com/(?:video/)?\d+", c):
            g.add("warn", "video-address", f"contentUrl of '{name}' is a web page ({c[:50]}): it must be the video file itself. Use embedUrl for the player")
        if not given(n, "contentUrl") and not given(n, "embedUrl"):
            g.add("info", "video-address", f"The video '{name}' has neither contentUrl nor embedUrl in the markup: Google recommends one of them so that it can find the video")
        for b in g.full(n.get("publication")):
            if isinstance(b, dict) and "BroadcastEvent" in types_of(b):
                start = parse_date(str(b.get("startDate") or ""))
                miss = [k for k in ("isLiveBroadcast", "startDate") if b.get(k) in (None, "")]
                if start and start.date() < today() - dt.timedelta(days=1) and not given(b, "endDate"):
                    miss.append("endDate (it began on " + str(start.date()) + ")")
                if miss:
                    g.add("warn", "video-live", f"The livestream markup of '{name}' has no {' and no '.join(miss)}: Google needs isLiveBroadcast, startDate and, once it is over, endDate for the LIVE sign")
        for c in g.full(n.get("hasPart")):
            if isinstance(c, dict) and "Clip" in types_of(c):
                miss = [k for k in ("name", "url", "startOffset") if c.get(k) in (None, "")]
                at = re.search(r"[?&#](?:t|start|time_continue)=(\d+)s?\b", str(c.get("url") or ""))
                if miss:
                    g.add("warn", "video-clip", f"A Clip of '{name}' has no {', '.join(miss)}: Google requires all three for key moments")
                elif not re.fullmatch(r"\s*\d+(?:\.\d+)?\s*", str(c["startOffset"])):
                    g.add("warn", "video-clip", f"startOffset of the Clip '{as_text(c)[:30]}' is '{str(c['startOffset'])[:12]}': give the number of seconds, such as 80")
                elif at and abs(int(at.group(1)) - float(c["startOffset"])) > 1:
                    g.add("warn", "video-clip", f"The Clip '{as_text(c)[:30]}' starts at {c['startOffset']} seconds, its address leads to {at.group(1)}: both must be the same moment")
                else:
                    continue
                break
    g.facts["films"] = [(as_text(n), str(n.get("description") or ""), str(n.get("contentUrl") or n.get("embedUrl") or "")) for n in films]


def firms(g: Page) -> None:
    """The business itself, holiday homes, pictures with a licence, retired types."""
    home = entity.is_home_path(g.url)
    for n, t, parent, key in g.nodes:
        shop = t & entity.BUSINESS_TYPES - entity.NOT_BUSINESS
        if t == {"LocalBusiness"} and parent is None and (kind := next((k for k, w in KINDS.items() if re.search(rf"\b(?:{w})\b", as_text(n) + " | " + (g.heads if home else ""), re.I)), "")):
            g.add("info", "business-type-general", f"'{as_text(n)[:40]}' is marked up as plain LocalBusiness: Google asks for the most exact type, here {kind}")
        geo = next((x for x in g.full(n.get("geo")) if isinstance(x, dict)), n if given(n, "latitude") and "GeoCoordinates" not in t else None)
        if geo:
            try:
                lat, lng = float(geo.get("latitude")), float(geo.get("longitude"))
            except (TypeError, ValueError):
                lat = lng = None
            c = next((country_of(a.get("addressCountry")) for a in g.full(n.get("address")) if isinstance(a, dict)), "")
            inside = lambda a, b: BOX[c][0] <= a <= BOX[c][1] and BOX[c][2] <= b <= BOX[c][3]  # noqa: E731
            if lat == 0 and lng == 0:
                g.add("warn", "geo-wrong", f"The place on the map of '{as_text(n)[:40]}' is 0, 0, a point in the sea off Africa: put in the real latitude and longitude")
            elif lat is not None and c in BOX and not inside(lat, lng) and inside(lng, lat):
                g.add("warn", "geo-wrong", f"Latitude and longitude of '{as_text(n)[:40]}' are swapped in the markup ({lat}, {lng}): this way round the place isn't in {c}")
        if shop and parent is None and given(n, "address") and not home:
            a = next(iter(g.full(n.get("address"))), None)
            miss = [x for x in entity.missing_fields(n) if not x.startswith(("url", "hasMap"))]
            where = str(a) if isinstance(a, str) else " ".join(str(a.get(k) or "") for k in ("streetAddress", "postalCode", "addressLocality")) if isinstance(a, dict) else ""
            town = squash(str(a.get("addressLocality") or "")) if isinstance(a, dict) else ""
            here = squash(f"{g.heads} {split_url(g.url).path.replace('-', ' ')}")
            named = (town and town in here) or isinstance(a, str) and any(len(w) >= 5 and w.lower() in a.lower() for w in words(g.heads))
            if named or re.search(r"/(?:stores?|shops?|branch\w*|locations?|standorte?|filialen?|magasins?|tiendas?|negozi|clinics?|offices?|find-us|visit\w*|contact\w*|kontakt)\b", split_url(g.url).path, re.I):  # a page about that place, not the firm's data in the footer of every page
                g.facts.setdefault("branches", []).append((squash(where), as_text(n), miss, str(n.get("url") or "")))
        if shop and (menu := next((str(n[k]) for k in ("menu", "hasMenu") if isinstance(n.get(k), str) and n[k].strip()), "")):
            if not re.match(r"https?://", menu):
                g.add("warn", "sd-url-format", f"The restaurant's menu in the markup is '{menu[:40]}': Google needs the full address of the menu page, with https://")
            else:
                g.facts.setdefault("addresses", []).append((normalize_url(menu, g.url), "the menu in the markup"))
        if home and parent is None and (shop or t & entity.ORG_TYPES):
            own = split_url(normalize_url(str(n.get("url") or ""), g.url) or "").hostname or ""
            here = split_url(g.url).hostname or ""
            if own and own != here and not is_preview(g.p, g.url) and (family(own) != family(here) or re.match(r"(?:staging|dev|test|preview|stage)\b", own)):
                g.add("warn" if re.match(r"(?:staging|dev|test|preview|stage)\b", own) else "info", "organisation-address", f"The markup of '{as_text(n)[:40]}' gives {own} as its website, but this is {here}: Google uses url to tell which organisation this site belongs to")
            for p in g.full(n.get("contactPoint")):
                if isinstance(p, dict) and (tel := str(p.get("telephone") or "")) and not re.match(r"\s*(?:\+|00|tel:\+)", tel) and len(re.sub(r"\D", "", tel)) >= 8 and tel != str(n.get("telephone")):
                    g.add("info", "phone-no-country-code", f"The contact number in the markup has no country code: {tel[:24]}. Google asks for it, e.g. +44 … or +1 …")
                    break
                if isinstance(p, dict) and not p.get("@id") and not any(given(p, k) for k in ("telephone", "email", "url")):
                    g.add("info", "sd-missing", "The contactPoint in the markup has neither telephone nor email: Google can't show a way to reach you")
                    break
            if long := next((str(x) for x in as_list(n.get("alternateName")) if len(words(str(x))) >= 4 and re.search(r"\b(?:best|cheap(?:est)?|near me|affordable|top|buy|no\.? ?1)\b", str(x), re.I)), ""):
                g.add("info", "organisation-address", f"alternateName is '{long[:50]}': that reads like search words. Give only a name the firm really goes by")
        if "VacationRental" in t:
            place = next((x for x in g.full(n.get("containsPlace")) if isinstance(x, dict)), {})
            miss = [k for k in ("identifier", "containsPlace", "image") if not given(n, k)] + ([] if entity._lat_lng(n.get("geo")) or given(n, "latitude") else ["latitude and longitude"])
            miss += ["containsPlace.occupancy"] if place and not given(place, "occupancy") else []
            if miss:
                g.add("info", "sd-missing", f"The holiday home's markup has no {', no '.join(miss)}: Google requires it. The result type itself needs an agreement with Google")
        if "Movie" in t and parent is None and not given(n, "image"):
            g.add("info", "sd-missing", "The Movie markup has no image: Google requires name and image for films in a list")
        if "ImageObject" in t and (given(n, "license") or given(n, "acquireLicensePage")):
            text = next((str(n[k]) for k in ("license", "acquireLicensePage") if isinstance(n.get(k), str) and n[k].strip() and not re.match(r"https?://|/", n[k].strip())), "")
            if text:
                g.add("warn", "sd-url-format", f"The licence of a picture in the markup is '{text[:40]}': Google needs the address of the page with the terms")
            elif not given(n, "contentUrl"):
                g.add("warn", "sd-missing", "The licence markup of a picture has no contentUrl: Google can't tell which picture it is about")
            for k in ("license", "acquireLicensePage"):
                if isinstance(n.get(k), str) and re.match(r"https?://|/", n[k].strip()):
                    g.facts.setdefault("addresses", []).append((normalize_url(n[k], g.url), "the licence of a picture"))
        if "MerchantReturnPolicy" in t:
            if isinstance(n.get("merchantReturnLink"), str):
                g.facts.setdefault("addresses", []).append((normalize_url(n["merchantReturnLink"], g.url), "merchantReturnLink in the markup"))
            fees, sums = str(n.get("returnFees") or ""), n.get("returnShippingFeesAmount")
            if fees.endswith("ReturnShippingFees") and sums in (None, "", {}):
                g.add("warn", "return-terms", "returnFees is ReturnShippingFees, but returnShippingFeesAmount is missing: Google needs the amount the customer pays")
            elif fees.endswith("FreeReturn") and isinstance(sums, dict) and (number(sums.get("value")) or "0") != "0":
                g.add("warn", "return-terms", f"The return policy says FreeReturn and an amount of {sums.get('value')} at the same time: only one can be true")
            elif fees.endswith("FreeReturn") and (m := RETURN_COSTS.search(g.text)) and not re.search(r"\bfree returns?\b|\breturns? (?:is|are) free\b", g.text, re.I):
                g.add("warn", "return-terms", f"The markup promises free returns (FreeReturn), the page says '{m.group(0).strip()[:90]}': give ReturnShippingFees with the amount, or ReturnFeesCustomerResponsibility when buyers pay for it themselves")
            if given(n, "returnPolicyCategory") and "NotPermitted" not in str(n["returnPolicyCategory"]) and not given(n, "returnPolicyCountry") and not given(n, "merchantReturnLink"):
                once(g, "info", "return-terms", "country", "The return policy in the markup has no returnPolicyCountry: Google asks to which country goods are sent back")
        old = "EstimatedSalary markup" if "Occupation" in t and given(n, "estimatedSalary") else "SpecialAnnouncement markup" if "SpecialAnnouncement" in t else "learning video markup" if {"VideoObject", "LearningResource"} <= t else \
            "practice problem markup" if "Quiz" in t and any("ultiple" in str(q.get("eduQuestionType")) for q in g.full(n.get("hasPart")) if isinstance(q, dict)) else ""
        if old:
            g.add("info", "markup-retired", f"The page has {old}: Google no longer shows this kind of result. It does no harm, but it brings nothing either")
    for n, t, _, _ in g.nodes:
        for s in g.full(n.get("interactionStatistic")):
            if isinstance(s, dict) and s.get("userInteractionCount") not in (None, "") and not re.fullmatch(r"\s*\d+\s*", str(s["userInteractionCount"])):
                g.add("warn", "sd-unknown-value", f"userInteractionCount is '{str(s['userInteractionCount'])[:12]}': give the whole number, such as 1200")
                return


def pictures(g: Page) -> None:
    kinds = ARTICLE | {"Product", "ProductGroup", "Recipe", "Movie", "VacationRental", "Course"} | entity.BUSINESS_TYPES
    logos = {normalize_url(str(x.get("url") or x.get("contentUrl") if isinstance(x, dict) else x), g.url) for n, _, _, key in g.nodes if key not in ("brand", "manufacturer") for x in g.full(n.get("logo")) if x} - {None}
    out = []
    for n, t, _, key in g.nodes:
        if (t & kinds or is_event(t)) and key not in ("itemReviewed", "about", "mentions", "isRelatedTo", "isSimilarTo", "itemListElement", "item", "superEvent"):
            pics = [u for x in g.full(n.get("image")) if x and (u := normalize_url(str((x.get("url") or x.get("contentUrl") or "") if isinstance(x, dict) else x), g.url)) and u.startswith("http")]
            if pics:
                out.append((next(iter(sorted(t & kinds) or sorted(t))), as_text(n) or str(n.get("headline") or ""), pics[:3], bool(t & ARTICLE)))
                if t & {"Product", "Recipe"} or is_event(t):
                    bad = [u for u in pics if re.search(r"/[^/]*(?:placeholder|no-?image|image-?coming-?soon|coming-soon|noimg|default-?(?:product|image))[^/]*$", split_url(u).path, re.I) or u in logos]
                    if len(bad) == len(pics):
                        g.add("warn", "markup-image-placeholder", f"The picture of '{as_text(n)[:40]}' in the markup is {'the logo' if bad[0] in logos else 'a placeholder'} ({path_of(bad[0])}): Google wants a photo of the thing itself")
    g.facts["pictures"] = out[:6]


def page_checks(g: Page, html: str) -> dict:
    """Returns what site_checks in markup_far.py needs."""
    g.facts = {}
    context(g, html)
    for rule in (values, stars, times, jobs, offers, writers, ways, talk, recipes, clips, firms, pictures):
        rule(g)
    stars_of = [(as_text(n), number(a.get("ratingValue")), number(a.get("reviewCount") or a.get("ratingCount"))) for n in g.of("Product", "ProductGroup") for a in g.full(n.get("aggregateRating")) if isinstance(a, dict)]
    g.facts["stars"] = stars_of[:3]
    for n in (n for n, t, _, _ in g.nodes if is_event(t)):
        day = parse_date(str(n.get("startDate") or ""))
        if day and day.date() >= today():
            g.facts.setdefault("addresses", []).extend((normalize_url(o["url"], g.url), f"the tickets for '{as_text(n)[:30]}'") for o in g.full(n.get("offers")) if isinstance(o, dict) and isinstance(o.get("url"), str))
    for n in g.of("Product"):
        far = [str(o["url"]) for o in g.full(n.get("offers")) if isinstance(o, dict) and isinstance(o.get("url"), str) and re.match(r"https?:", o["url"]) and not same_site(o["url"], g.url)]
        if far:
            g.add("info", "offer-kind", f"The offer for '{as_text(n)[:40]}' leads to another shop ({split_url(far[0]).hostname}): Google shows such a page only as a review, not as a product for sale")
        price = [o for o in g.full(n.get("offers")) if isinstance(o, dict) and given(o, "price")]
        links = len(re.findall(r"[$£€]\s?\d", g.text))
        if given(n, "aggregateRating") and not price and any(squash(as_text(n)) == squash(h) for h in g.h1s) and links >= 6 and len(g.main_links) >= 6 and not any("AggregateOffer" in types_of(o) for o in g.full(n.get("offers")) if isinstance(o, dict)):
            g.add("warn", "rating-of-category", f"The markup gives '{as_text(n)[:40]}' a rating as one Product, but the page is a list of many: Google allows ratings only for one product you can name, not for a category")
    return g.facts
