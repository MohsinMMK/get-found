"""Structured data, the finer points: formats, nested fields, rarer types, misspelt types, microdata and RDFa (standard library only).

Used by markup.py. What each type requires was read on Google's page for that type on 2026-12-30 (references/sources.json).
"""
from __future__ import annotations

import difflib
import re
from html.parser import HTMLParser

import entity
from _common import _VOID, normalize_url, parse_date, path_of, site_key, split_url, today

NO_EVENT = {"BroadcastEvent", "OnDemandEvent", "PublicationEvent", "DeliveryEvent"}  # parts of other things, not something to attend
APP_TYPES = {"SoftwareApplication", "MobileApplication", "WebApplication"}
KNOWN = {"Product", "ProductGroup", "Organization", "LocalBusiness", "BreadcrumbList", "WebSite", "WebPage", "Article", "BlogPosting", "NewsArticle", "Event", "Recipe", "VideoObject", "ImageObject", "Review",
         "AggregateRating", "Offer", "AggregateOffer", "PostalAddress", "JobPosting", "FAQPage", "QAPage", "Question", "Answer", "Person", "Restaurant", "Dentist", "Store", "ListItem", "ItemList", "Course",
         "SoftwareApplication", "OpeningHoursSpecification", "GeoCoordinates", "ContactPoint", "Service", "Place", "HowTo", "Rating", "ProfilePage", "SearchAction", "Corporation", "OfferCatalog", "ItemPage",
         "MobileApplication", "WebApplication", "CourseInstance", "HowToStep", "HowToSection", "Brand", "Country", "Dataset", "Movie", "Book", "ContactPage", "AboutPage", "CollectionPage", "SearchResultsPage"}
DATES = ("datePublished", "dateModified", "uploadDate", "startDate", "endDate", "datePosted", "validThrough", "priceValidUntil", "expires", "dateCreated", "validFrom", "previousStartDate", "foundingDate")
DAYS = {"Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday", "PublicHolidays", "Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"}
DURATION = re.compile(r"P(?=.)(\d+Y)?(\d+M)?(\d+W)?(\d+D)?(T(?=.)(\d+H)?(\d+M)?(\d+(\.\d+)?S)?)?")
DECIMAL_COMMA = re.compile(r"\s*\D{0,4}(\d{1,3}(?:\.\d{3})+|\d+),(\d{1,2})\s*\D{0,4}")
# "a|b" = one of them. Checked wherever the type stands, except inside an item that is only being reviewed or offered.
MORE = {
    "ProductGroup": ["name"], "EmployerAggregateRating": ["itemReviewed", "ratingValue", "ratingCount|reviewCount"], "QAPage": ["mainEntity"], "ProfilePage": ["mainEntity"],
    "DiscussionForumPosting": ["author", "datePublished", "text|image|video|sharedContent"], "SocialMediaPosting": ["author", "datePublished", "text|image|video|sharedContent"],
    "Course": ["name", "description"], "Dataset": ["name", "description"], "HowToSection": ["name", "itemListElement"], "MemberProgram": ["name", "description", "hasTiers"], "MemberProgramTier": ["name", "hasTierBenefit"],
}


def as_list(x) -> list:
    return x if isinstance(x, list) else [] if x is None else [x]


def types_of(node: dict) -> set:
    return {str(t).rsplit("/", 1)[-1] for t in as_list(node.get("@type"))}


def given(node: dict, key: str) -> bool:
    return node.get(key) not in (None, "", [], {})


def is_event(t: set) -> bool:
    return any(x.endswith("Event") or x in ("Festival", "Hackathon") for x in t - NO_EVENT)


def squash(s) -> str:
    return re.sub(r"\W|_", "", str(s or "").lower())


class Names:
    """Who the site is, to tell ratings about yourself from ratings about others."""

    def __init__(self, url: str, objs: list, site_name: str = ""):
        self.home = entity.is_home_path(url)
        self.names = {squash(site_name), squash(site_key(split_url(url).hostname or "").split(".")[0])}
        self.names |= {squash(o.get("name")) for o in objs if isinstance(o, dict) and "WebSite" in types_of(o)}
        self.names -= {""}

    def own(self, node: dict) -> bool:
        name = squash(node.get("name"))
        return self.home or bool(name) and any(name == n or len(n) >= 5 and (n in name or name in n and len(name) >= 5) for n in self.names)


def details(url: str, nodes: list, by_id: dict, text: str, who: Names, iss) -> None:
    """nodes: (node, parent, key it stands under)."""
    def add(sev, code, msg):
        iss.add("structured-data", sev, code, msg, url)

    full = lambda v: [by_id.get(x["@id"], x) if isinstance(x, dict) and isinstance(x.get("@id"), str) and len(x) <= 2 else x for x in as_list(v)]  # noqa: E731
    rated = {squash(n.get("name")) for n, _, _ in nodes if types_of(n) & (entity.BUSINESS_TYPES | entity.ORG_TYPES) and (given(n, "aggregateRating") or given(n, "review"))} - {""}
    for n, parent, key in nodes:
        t = types_of(n)
        ref = len(n) <= 2 and n.get("@id")
        passive = key in ("itemReviewed", "itemOffered", "about", "mentions", "isRelatedTo", "isSimilarTo", "isPartOf", "hasPart", "workFeatured", "subEvent", "superEvent")
        # ---------- a type nobody knows
        for typ in t:
            if ":" in typ or typ in KNOWN or typ in entity.BUSINESS_TYPES or not typ:
                continue
            near = next((k for k in sorted(KNOWN | set(MORE) | entity.BUSINESS_TYPES) if k.lower() == typ.lower()), None) or next(iter(difflib.get_close_matches(typ, sorted(KNOWN), 1, 0.87)), None)
            if near and typ not in MORE:
                add("warn", "sd-type-typo", f"The markup has the type '{typ}', which schema.org doesn't know. Probably {near} is meant: search engines ignore it as it stands")
        # ---------- required fields of the rarer types
        for typ in t & set(MORE) if not ref and not passive else []:
            miss = [f.replace("|", " or ") for f in MORE[typ] if not any(given(n, k) for k in f.split("|"))]
            if typ in ("DiscussionForumPosting", "SocialMediaPosting") and given(n, "url") and (normalize_url(str(n["url"]), url) or "").split("#")[0].rstrip("/") != url.split("#")[0].rstrip("/"):
                miss = [f for f in miss if not f.startswith("text")]  # a list that names the post's own page; Google reads the text there
            if miss:
                add("warn", "sd-missing", f"{typ} markup has no {', '.join(miss)}: Google lists it as required, so no rich result. Add it only if it is true and on the page")
        # ---------- dates and durations
        for k in DATES:
            v = n.get(k)
            if isinstance(v, str) and v.strip() and not parse_date(v) and not re.fullmatch(r"\d{4}(-\d\d)?|\d{8}(T\d+Z?)?|T?\d\d:\d\d(:\d\d)?", v.strip()):
                add("warn", "sd-date-format", f"{k} is '{v[:40]}': write dates as ISO 8601, such as 2026-05-14 or 2026-05-14T09:15:00+01:00. Google can't read this one")
                break
        for k in ("prepTime", "cookTime", "totalTime", "duration"):
            v = n.get(k)
            if isinstance(v, str) and v.strip() and t & {"Recipe", "VideoObject", "HowTo", "AudioObject"} and not DURATION.fullmatch(v.strip()):
                add("warn", "sd-duration-format", f"{k} is '{v[:30]}': write durations as ISO 8601, such as PT1H30M")
        # ---------- numbers with a decimal comma
        for k in ("ratingValue", "price", "lowPrice", "highPrice"):
            if isinstance(n.get(k), str) and DECIMAL_COMMA.fullmatch(n[k]):
                add("warn", "sd-decimal-comma", f"{k} is '{n[k][:20]}': markup needs a point, not a comma ({DECIMAL_COMMA.sub(lambda m: m.group(1).replace('.', '') + '.' + m.group(2), n[k]).strip()})")
        # ---------- reviews and ratings
        if "Review" in t and not ref:
            for r in full(n.get("reviewRating")):
                if isinstance(r, dict) and not given(r, "ratingValue") and not (len(r) <= 2 and r.get("@id")):
                    add("warn", "sd-missing", "The review's reviewRating has no ratingValue: Google lists it as required, so no stars")
            for a in full(n.get("author")):
                if isinstance(a, dict) and not (given(a, "name") or a.get("@id")):
                    add("warn", "sd-missing", "The review's author has no name: Google requires the name of a person or team")
                elif len(str(a.get("name") if isinstance(a, dict) else a)) > 100:
                    add("warn", "sd-author-name", "The review's author is longer than 100 characters: Google then ignores the review")
        for r in full(n.get("itemReviewed")) if t & {"Review", "AggregateRating", "EmployerAggregateRating"} else []:
            if isinstance(r, dict) and not given(r, "name") and not r.get("@id"):
                add("warn", "sd-missing", "The reviewed item has no name: Google requires itemReviewed.name")
        if "AggregateRating" in t and not ref:
            if parent is None and not given(n, "itemReviewed"):
                add("warn", "sd-missing", "The AggregateRating stands alone and doesn't say what is rated: put it inside the item, or add itemReviewed")
            count = [str(n[k]).strip() for k in ("ratingCount", "reviewCount") if given(n, k) or n.get(k) == 0]
            if count and all(c == "0" for c in count):
                add("warn", "rating-zero", "The markup has a rating from 0 reviews: leave the rating out until there is one")
        if t & {"AggregateRating", "Review"} and not ref:
            about = [parent] if parent and key in ("aggregateRating", "review", "reviews") else [x for x in full(n.get("itemReviewed")) if isinstance(x, dict)]
            for b in about:
                if types_of(b) & (entity.BUSINESS_TYPES | entity.ORG_TYPES) and not types_of(b) & {"Product", "Event"} and len(rated) <= 1 and who.own(b):
                    add("info", "self-serving-rating", "Rating markup about your own business on your own site: Google shows no stars for it")
                    break
        # ---------- products and apps
        if t & ({"Product"} | APP_TYPES) and not ref and not passive:
            offers = [o for o in full(n.get("offers")) if isinstance(o, dict) and not (len(o) <= 2 and o.get("@id"))]
            for o in offers:
                many = "AggregateOffer" in types_of(o)
                miss = ["lowPrice"] if many and o.get("lowPrice") in (None, "") else []
                miss += ["priceCurrency"] if many and not o.get("priceCurrency") else []
                if not many and o.get("price") in (None, "") and not any(isinstance(s, dict) and (s.get("price") not in (None, "") or s.get("minPrice") not in (None, "")) for s in full(o.get("priceSpecification"))) \
                        and not any(k in o for k in ("lowPrice", "offers")):
                    miss = ["price"]
                if miss:
                    add("info" if t & APP_TYPES else "warn", "offer-no-price", f"The {'AggregateOffer' if many else 'offer'} in the {sorted(t)[0]} markup has no {' and no '.join(miss)}: Google needs it for a price in the result. No fixed price? Then leave the offer out")
                    break
        if "ProductGroup" in t and not given(n, "productGroupID") and not any(isinstance(v, dict) and given(v, "inProductGroupWithID") for v in full(n.get("hasVariant"))):
            add("info", "sd-missing", "ProductGroup markup has no productGroupID: Google recommends one so it can tell which variants belong together")
        # ---------- events
        if is_event(t) and not ref and not passive:
            places = full(n.get("location"))
            if places and not any(isinstance(p, dict) and (given(p, "address") or "VirtualLocation" in types_of(p) or p.get("@id") and len(p) <= 2) for p in places):
                add("warn", "event-no-address", f"The event's location ({str(places[0].get('name') if isinstance(places[0], dict) else places[0])[:40]}) has no address: Google requires location.address, as a PostalAddress")
            elif places and all(isinstance(p, dict) and "VirtualLocation" in types_of(p) for p in places) and not str(n.get("eventAttendanceMode")).endswith("MixedEventAttendanceMode"):
                add("info", "event-only-online", "The event takes place only online: Google's event results are for events with a place to go to, so this markup brings nothing there. Take it out, or name the place if there is one")
        # ---------- jobs
        if "JobPosting" in t and not ref:
            for h in full(n.get("hiringOrganization")):
                if isinstance(h, dict) and not given(h, "name") and not h.get("@id"):
                    add("warn", "sd-missing", "The job's hiringOrganization has no name: Google requires it")
            remote = "TELECOMMUTE" in as_list(n.get("jobLocationType"))
            for p in full(n.get("jobLocation")):
                a = next((x for x in full(p.get("address")) if isinstance(x, dict)), None) if isinstance(p, dict) and not (p.get("@id") and len(p) <= 2) else {"addressCountry": 1}
                if not a or not given(a, "addressCountry"):
                    add("warn", "job-no-country", "The job's jobLocation has no address with addressCountry: Google requires the country")
                    break
            if remote and not given(n, "applicantLocationRequirements") and not given(n, "jobLocation"):
                add("warn", "job-no-country", "The remote job doesn't say where applicants may live: add applicantLocationRequirements with a country")
        # ---------- opening hours, place on the map
        for h in full(n.get("openingHoursSpecification")):
            if not isinstance(h, dict):
                continue
            bad = [str(h[k]) for k in ("opens", "closes") if given(h, k) and not re.fullmatch(r"(?:[01]\d|2[0-4]):[0-5]\d(:[0-5]\d)?([+-]\d\d:\d\d|Z)?", str(h[k]).strip().removeprefix("T"))]
            bad += [str(d) for d in as_list(h.get("dayOfWeek")) if isinstance(d, str) and re.split(r"[/#:]", d)[-1] not in DAYS]
            if bad:
                add("warn", "hours-format", f"Opening hours in the markup hold {'a whole list of times in one field' if bad[0].lstrip().startswith('[') else repr(bad[0][:30])}: write times as 09:00 or 17:30 and days in English, such as Monday")
                break
        for g in full(n.get("geo")):
            try:
                lat, lng = (str(g.get(k)).strip() for k in ("latitude", "longitude")) if isinstance(g, dict) else ("", "")
                if lat not in ("", "None") and (not -90 <= float(lat) <= 90 or not -180 <= float(lng) <= 180):
                    raise ValueError
                if lat not in ("", "None") and max(len(x.partition(".")[2]) for x in (lat, lng)) < 4:
                    add("info", "geo-imprecise", f"The place on the map in the markup ({lat}, {lng}) is only right to about {'100 metres' if max(len(x.partition('.')[2]) for x in (lat, lng)) == 3 else 'a kilometre or more'}: Google asks for at least five decimals")
            except ValueError:
                add("warn", "geo-format", f"The place on the map in the markup isn't a pair of plain numbers: {str(g.get('latitude'))[:20]}, {str(g.get('longitude'))[:20]}. Write 51.50735, -0.12776")
        # ---------- authors
        if t & {"Article", "BlogPosting", "NewsArticle", "TechArticle"} and not ref and not passive:
            for a in full(n.get("author")):
                name = str(a.get("name") or "") if isinstance(a, dict) else str(a or "")
                if isinstance(a, dict) and types_of(a) - {"Person"} or not name.strip():
                    continue
                if re.search(r"^(?:by|von|par|por|di|door|written by)\s|\s(?:and|und|et|&)\s|;|@|^https?:|/", name.strip(), re.I) or name.count(",") >= 2:
                    add("warn", "sd-author-name", f"The markup's author is '{name[:60]}': give only the name, and each author an entry of their own (Google's advice for author markup)")
                elif squash(name) in ("admin", "administrator", "editor", "webmaster", "author", "user", "root", "siteadmin", "wpadmin"):
                    add("info", "sd-author-name", f"The markup's author is '{name}': name the person or the team that wrote it")
        # ---------- video
        if "VideoObject" in t and not ref:
            end = parse_date(n.get("expires"))
            if end and end.date() < today():
                add("warn", "video-expired", f"The video's expires date was {end.date()}: Google no longer shows it. Remove the date if the video is still there")
            if any(isinstance(n.get(k), str) and n[k].split("#")[0].rstrip("/") == url.split("#")[0].rstrip("/") for k in ("contentUrl", "embedUrl")):
                add("warn", "video-address", "The video's contentUrl or embedUrl is the address of the page itself: it must lead to the video file or the player")
        # ---------- breadcrumbs
        if "BreadcrumbList" in t and not who.home:
            steps = [s for s in as_list(n.get("itemListElement")) if isinstance(s, dict)]
            if len(steps) == 1:
                add("info", "breadcrumb-short", "The breadcrumb markup has only one step: Google needs at least two to show a path")
            pos = [str(s.get("position")) for s in steps if given(s, "position")]
            if len(pos) != len(set(pos)):
                add("warn", "breadcrumb-incomplete", "Two breadcrumb steps have the same position: number them 1, 2, 3 …")
            else:
                order = sorted((s for s in steps if str(s.get("position")).isdigit()), key=lambda s: int(s["position"]))
                leads = [normalize_url(str(x.get("@id") or x.get("url") or "") if isinstance(x, dict) else str(x or ""), url) for x in (s.get("item") for s in order)]
                if len(leads) >= 2 and leads[-1] and split_url(leads[-1]).path in ("", "/") and leads[0] and split_url(leads[0]).path not in ("", "/"):
                    add("warn", "breadcrumb-backwards", f"The breadcrumb markup is numbered backwards: position {order[0]['position']} is {path_of(leads[0])} and the homepage comes last. Position 1 is the start of the path")
        # ---------- questions and answers
        if "QAPage" in t:
            qs = [q for q in full(n.get("mainEntity")) if isinstance(q, dict)]
            if len(qs) > 1:
                add("warn", "qa-page-misused", f"QAPage markup with {len(qs)} questions: Google allows it only for a page with one question that visitors can answer. For your own questions and answers, plain text is enough")
            elif qs and qs[0].get("answerCount") in (None, "") and "Question" in types_of(qs[0]):
                add("warn", "sd-missing", "The question in the QAPage markup has no answerCount: Google lists it as required")
        if "ProfilePage" in t:
            for m in full(n.get("mainEntity")):
                if isinstance(m, dict) and not given(m, "name") and not given(m, "alternateName") and not m.get("@id"):
                    add("warn", "sd-missing", "The ProfilePage's mainEntity has no name: Google requires the name of the person or organisation")
        # ---------- text behind a paywall
        if str(n.get("isAccessibleForFree")).lower() == "false":
            for part in as_list(n.get("hasPart")):
                sel = part.get("cssSelector") if isinstance(part, dict) else None
                if isinstance(sel, str) and not sel.strip().startswith("."):
                    add("warn", "paywall-selector", f"The paywall markup's cssSelector is '{sel[:40]}': Google supports only class names, such as .paywall")
        if "HowToStep" in t and key == "recipeInstructions" and not given(n, "text") and not given(n, "itemListElement") and not given(n, "name"):
            add("warn", "sd-missing", "A step of the recipe has no text: Google requires it for each HowToStep")
        if "MerchantReturnPolicy" in t and not ref and not given(n, "merchantReturnLink") and not (given(n, "applicableCountry") and given(n, "returnPolicyCategory")):
            add("warn", "sd-missing", "The return policy in the markup needs applicableCountry and returnPolicyCategory, or merchantReturnLink")
        if "Dataset" in t and isinstance(n.get("description"), str) and not 50 <= len(n["description"]) <= 5000:
            add("warn", "sd-length", f"The dataset's description has {len(n['description'])} characters: Google needs 50 to 5,000")
        if "ImageObject" in t and given(n, "acquireLicensePage") and not given(n, "license"):
            add("info", "sd-missing", "The picture's markup has acquireLicensePage but no license: Google needs license for the 'Licensable' badge")


class _Items(HTMLParser):
    """Microdata (itemscope, itemprop) and RDFa Lite (typeof, property) as JSON-LD-like objects."""

    def __init__(self, scope: str, kind: str, prop: str):
        super().__init__(convert_charrefs=True)
        self.scope, self.kind, self.prop = scope, kind, prop
        self.top, self.open = [], []  # open: [tag, item or None, (owner, name, text pieces) or None]
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        names = [x for x in a.get(self.prop, "").split() if self.kind == "itemtype" or ":" not in x or x.startswith("schema:")]
        names = [x.rsplit("/", 1)[-1].removeprefix("schema:") for x in names]
        owner = next((o[1] for o in reversed(self.open) if o[1] is not None), None)
        item = text = None
        if self.scope in a and (a.get(self.kind) or names):
            item = {"@type": [x.rstrip("/").rsplit("/", 1)[-1].removeprefix("schema:") for x in a.get(self.kind, "").split()]}
            if "itemref" in a:
                item["_ref"] = True
            if a.get("itemid") or a.get("resource"):
                item["@id"] = a.get("itemid") or a["resource"]
            if names and owner is not None:
                for x in names:
                    self.put(owner, x, item)
            else:
                self.top.append(item)
        elif names and owner is not None:
            value = a.get("content") if "content" in a else a.get({"a": "href", "link": "href", "area": "href", "img": "src", "audio": "src", "video": "src", "iframe": "src", "source": "src", "embed": "src",
                                                                    "object": "data", "time": "datetime", "data": "value", "meter": "value"}.get(tag, ""))
            if value is not None:
                for x in names:
                    self.put(owner, x, value.strip())
            elif tag not in _VOID:
                text = (owner, names, [])
        if tag not in _VOID:
            self.open.append([tag, item, text])
        if tag in ("script", "style"):
            self.skip += 1

    @staticmethod
    def put(owner, name, value):
        owner[name] = value if name not in owner else as_list(owner[name]) + [value]

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(0, self.skip - 1)
        i = next((i for i in range(len(self.open) - 1, -1, -1) if self.open[i][0] == tag), None)
        for _, _, text in reversed(self.open[i:]) if i is not None else []:
            if text:
                for x in text[1]:
                    self.put(text[0], x, " ".join("".join(text[2]).split()))
        if i is not None:
            del self.open[i:]

    def handle_data(self, data):
        for _, _, text in self.open if not self.skip else []:
            if text:
                text[2].append(data)


def embedded_items(html: str, known: set) -> list:
    """Items marked up in the HTML itself. Types that the page also describes in JSON-LD (known) are left out: one complete description is enough to check."""
    out = []
    for hint, args in (("itemscope", ("itemscope", "itemtype", "itemprop")), ("typeof=", ("typeof", "typeof", "property"))):
        if hint not in html or "schema.org" not in html:
            continue
        p = _Items(*args)
        try:
            p.feed(html)
            p.close()
        except Exception:
            continue
        out += [i for i in p.top if i["@type"] and not i.get("_ref") and not set(i["@type"]) & known]
    return out
