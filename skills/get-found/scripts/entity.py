"""Local-business and brand-entity checks used by audit.py (no network, standard library only).

page_facts() collects what one homepage/contact page says about the business; check() compares those facts
across pages and raises the issues. Facts are collected on noindex pages too: their content still tells us
what the business is, even though their markup cannot be used by search engines.

Config overrides in .get-found/config.json:
  "local_business": false   this is not a local business (e.g. SaaS with a support phone) — skip the local checks
  "local_business": true    treat it as local even if no address, tel: or Maps link was found
  "ignored_profiles": [...]  profile/Maps URLs linked on the site that aren't yours (customers, partners)
"""
from __future__ import annotations

import re
import urllib.parse

from _common import path_of

# schema.org LocalBusiness and every subtype (schema.org "current" release, checked 2026-12-10). Types added
# later are still recognised by is_business() when they carry an address plus a phone, geo or hours.
BUSINESS_TYPES = frozenset("""
AccountingService AdultEntertainment AmusementPark AnimalShelter ArchiveOrganization ArtGallery Attorney AutoBodyShop
AutoDealer AutoPartsStore AutoRental AutoRepair AutoWash AutomatedTeller AutomotiveBusiness Bakery BankOrCreditUnion
BarOrPub BeautySalon BedAndBreakfast BikeStore BookStore BowlingAlley Brewery CafeOrCoffeeShop Campground Casino
ChildCare ClothingStore ComedyClub ComputerStore ConvenienceStore CovidTestingFacility DaySpa Dentist DepartmentStore
Distillery DryCleaningOrLaundry Electrician ElectronicsStore EmergencyService EmploymentAgency EntertainmentBusiness
ExerciseGym FastFoodRestaurant FinancialService FireStation Florist FoodEstablishment FurnitureStore GardenStore
GasStation GeneralContractor GolfCourse GovernmentOffice GroceryStore HVACBusiness HairSalon HardwareStore
HealthAndBeautyBusiness HealthClub HobbyShop HomeAndConstructionBusiness HomeGoodsStore Hospital Hostel Hotel
HousePainter IceCreamShop IndividualPhysician InsuranceAgency InternetCafe JewelryStore LegalService Library
LiquorStore LocalBusiness Locksmith LodgingBusiness MedicalBusiness MedicalClinic MensClothingStore MobilePhoneStore
Motel MotorcycleDealer MotorcycleRepair MovieRentalStore MovieTheater MovingCompany MusicStore NailSalon NightClub
Notary OfficeEquipmentStore Optician OutletStore PawnShop PetStore Pharmacy Physician PhysiciansOffice Plumber
PoliceStation PostOffice ProfessionalService PublicSwimmingPool RadioStation RealEstateAgent RecyclingCenter Resort
Restaurant RoofingContractor SelfStorage ShoeStore ShoppingCenter SkiResort SportingGoodsStore SportsActivityLocation
SportsClub StadiumOrArena Store TattooParlor TelevisionStation TennisComplex TireShop TouristInformationCenter ToyStore
TravelAgency VacationRental WholesaleStore Winery
""".split())
# never a local business on their own, even with an address and phone
NOT_BUSINESS = {"Organization", "Corporation", "OnlineBusiness", "OnlineStore", "Person", "Place", "PostalAddress",
                "ContactPoint", "WebSite", "WebPage", "ContactPage", "AboutPage", "Event"}
ORG_TYPES = {"Organization", "Corporation", "OnlineBusiness", "OnlineStore", "NGO"}
# JSON-LD properties that point at somebody else's entity
FOREIGN_KEYS = {"itemReviewed", "review", "reviews", "author", "creator", "memberOf", "member", "affiliation", "alumniOf",
                "worksFor", "sponsor", "funder", "mentions", "citation", "brand", "manufacturer", "customer", "isBasedOn"}

CONTACT_PATH = re.compile(
    r"(^|/)(contact(-?us|-?info)?|get-in-touch|visit(-?us)?|locations?|our-locations?|stores|store-locator|store-finder|find-?us|find-a-store|"
    r"directions|getting-here|how-to-reach|where-to-find-us|our-(store|stores|shop|clinic|clinics|office|offices)|"
    r"kontakt|contacto|contato|contatti|nous-contacter)(/|\.\w+$|$)", re.I)
NOT_CONTACT_PATH = re.compile(r"thank|success|confirm|submitted|^/(blog|news|articles|posts|docs|help|products|collections|category|tags?)/", re.I)
HOME_PATH = re.compile(r"^/([a-z]{2}(-[a-z]{2})?/?)?$", re.I)


def is_contact_path(url: str) -> bool:
    path = urllib.parse.urlsplit(url).path
    return bool(CONTACT_PATH.search(path)) and not NOT_CONTACT_PATH.search(path)


def is_home_path(url: str) -> bool:
    return bool(HOME_PATH.match(urllib.parse.urlsplit(url).path or "/"))


def as_list(v) -> list:
    return v if isinstance(v, list) else [] if v in (None, "") else [v]


def strings(v) -> list:
    return [s.strip() for s in as_list(v) if isinstance(s, str) and s.strip()]


# --------------------------------------------------------------------------- JSON-LD

def types_of(node: dict) -> set:
    return {re.split(r"[/#:]", t)[-1] for t in strings(node.get("@type"))}


def entity_nodes(objs: list) -> list:
    """Every typed JSON-LD node on the page, nested ones included, with same-@id fragments merged and
    {"@id": ...} references in the fields we read resolved."""
    out, by_id, seen = [], {}, set()

    def walk(v, depth):
        if depth > 10:
            return
        if isinstance(v, list):
            for x in v:
                walk(x, depth)
        elif isinstance(v, dict) and id(v) not in seen:
            seen.add(id(v))
            nid = v.get("@id") if isinstance(v.get("@id"), str) else None
            if types_of(v) or (nid and len(v) > 1):
                if nid and nid in by_id:
                    known = by_id[nid]
                    known["@type"] = sorted(types_of(known) | types_of(v))
                    for k, val in v.items():
                        if k == "sameAs":
                            known[k] = as_list(known.get(k)) + as_list(val)
                        else:
                            known.setdefault(k, val)
                else:
                    n = dict(v)
                    out.append(n)
                    if nid:
                        by_id[nid] = n
            for k, val in v.items():
                if k not in FOREIGN_KEYS:
                    walk(val, depth + 1)

    walk(objs, 0)
    for n in out:
        for k in ("address", "geo", "openingHoursSpecification", "hasMap", "contactPoint"):
            if k in n:
                n[k] = [by_id.get(x["@id"], x) if isinstance(x, dict) and isinstance(x.get("@id"), str) and len(x) == 1 else x
                        for x in as_list(n[k])]
    return [n for n in out if types_of(n)]


def is_business(node: dict) -> bool:
    t = types_of(node)
    if t & BUSINESS_TYPES:
        return True
    return bool(t - NOT_BUSINESS) and bool(node.get("address")) and any(
        node.get(k) for k in ("telephone", "geo", "openingHoursSpecification", "openingHours"))


def _lat_lng(v) -> bool:
    return any(isinstance(g, dict) and g.get("latitude") not in (None, "") and g.get("longitude") not in (None, "") for g in as_list(v))


def missing_fields(node: dict) -> list:
    """What a LocalBusiness node still needs. Address and name are what Google requires; the rest is recommended."""
    miss = []
    if not strings(node.get("name")):
        miss.append("name")
    addr = as_list(node.get("address"))
    if not any(isinstance(a, dict) and a.get("streetAddress") for a in addr):
        miss.append("address (" + ("plain text — use a PostalAddress object" if any(isinstance(a, str) for a in addr)
                                   else "PostalAddress has no streetAddress" if addr else "PostalAddress") + ")")
    if not as_list(node.get("telephone")):
        miss.append("telephone")
    if not _lat_lng(node.get("geo")):
        miss.append("geo (latitude + longitude)")
    if not as_list(node.get("openingHoursSpecification")):
        miss.append("openingHoursSpecification" + (" (only openingHours text, which Google doesn't list)" if node.get("openingHours") else ""))
    if not strings(node.get("url")):
        miss.append("url")
    if not as_list(node.get("hasMap")) and not as_list(node.get("sameAs")):
        miss.append("hasMap or sameAs")
    return miss


def label(node: dict) -> str:
    return (strings(node.get("name")) or ["/".join(sorted(types_of(node)))])[0]


# --------------------------------------------------------------------------- phones

_KEYPAD = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "22233344455566677778889999")
_NUMBER = r"\+?\(?\d[\d\s().‐-–\-]{5,18}\d"
_LABELLED_PHONE = re.compile(r"\b(?:tel|telephone|phone|ph|call(?: us)?(?: on| at)?|mobile|mob)\b[.:\s]{0,3}(" + _NUMBER + r")(?!\w)", re.I)
_ANY_PHONE = re.compile(r"(?<![\w/])(" + _NUMBER + r")(?!\w)")


def phone_variants(raw: str) -> set:
    """Digit strings a phone number can be written as: with/without the trunk 0, "(0)", "00" prefix, vanity letters."""
    s = re.split(r"[;,]|(?:ext|x)\.?\s*\d", urllib.parse.unquote(str(raw)), maxsplit=1, flags=re.I)[0].strip()
    plus = s.startswith("+") or s.startswith("00")
    s = s.replace("(0)", "") if plus else s
    d = re.sub(r"\D", "", s.upper().translate(_KEYPAD))
    if s.startswith("00"):
        d = d[2:]
    out = {d, d.lstrip("0")}
    if plus:  # +44 020 ... written with the trunk 0 left in
        out |= {d[:n] + d[n + 1:] for n in (1, 2, 3) if len(d) > n and d[n] == "0"}
    return {x for x in out if 7 <= len(x) <= 15}


def same_phone(a: str, b: str) -> bool:
    for x in phone_variants(a):
        for y in phone_variants(b):
            lo, hi = sorted((x, y), key=len)
            if hi.endswith(lo) and len(hi) - len(lo) <= 4:  # country code (and area code for short local numbers)
                return True
    return False


# --------------------------------------------------------------------------- addresses

_STREET_WORD = (r"street|st|road|rd|avenue|ave|boulevard|blvd|lane|ln|drive|dr|highway|hwy|parkway|pkwy|square|sq|place|pl|"
                r"court|ct|terrace|way|close|crescent|marg|nagar|colony|circle|plaza|block|sector|phase")
_POSTCODE = (r"\b\d{5}(?:-\d{4})?\b|\b\d{6}\b|\b\d{3}\s\d{3}\b|\b[A-Z]{1,2}\d[A-Z\d]?\s?\d[A-Z]{2}\b|\b[A-Z]\d[A-Z]\s?\d[A-Z]\d\b|"
             r"\b\d{4}\s?[A-Z]{2}\b|\b(?:VIC|NSW|QLD|WA|SA|TAS|ACT|NT)\s\d{4}\b")
# candidates only, find_address() decides: a house number, then capitalised words ending in a street word, then a postcode close by: conservative on purpose, so
# prose like "3 plans on the road to 10000" isn't read as an address
_VISIBLE_ADDRESS = re.compile(r"(?<![\w.])(?:[A-Za-z]-)?\d{1,5}[A-Za-z]?(?:[-/]\w{1,5}){0,3},?\s+(?:[^\W_a-z][\w.'’-]*,?\s+){0,5}(?=[A-Z])(?i:" + _STREET_WORD
                              + r")\b(?P<rest>.{0,80}?)(?:" + _POSTCODE + r")")
_PROSE_OK = {"of", "and", "the", "near", "opp", "opposite", "behind", "no", "floor", "de", "la", "du", "den", "der", "von", "van"}


def find_address(text: str) -> str:
    """The first run of text that reads like a postal address, or "". Headlines and prose ("In 2024 Best Way to ship
    10000 orders") also pair a number, a street word and a postcode-like number, so more is asked of the match: a comma, a
    state code or a lettered postcode, no sentence break, and no lowercase words between the street and the postcode."""
    for m in _VISIBLE_ADDRESS.finditer(text):
        found = m.group(0)
        if not ("," in found or re.search(r"\b[A-Z]{2}\s\d{5}$|[A-Z]\s?\d?[A-Z]{1,2}$", found)):
            continue
        if re.search(r"[A-Za-z]{5,}[.!?]\s", found):
            continue
        if all(w in _PROSE_OK for w in re.findall(r"(?<![\w'’.-])[a-z][\w'’-]*", m.group("rest"))):
            return found
    return ""


_ABBR = {"st": "street", "str": "street", "rd": "road", "ave": "avenue", "av": "avenue", "blvd": "boulevard", "ln": "lane", "dr": "drive",
         "hwy": "highway", "pkwy": "parkway", "sq": "square", "pl": "place", "ct": "court", "ste": "suite", "fl": "floor", "flr": "floor",
         "bldg": "building", "apt": "apartment", "no": "", "opp": "opposite", "nr": "near", "n": "north", "s": "south", "e": "east", "w": "west",
         "and": ""}


_PHONE_WORDS = {"tel", "telephone", "phone", "ph", "call", "mobile", "mob", "fax", "whatsapp", "t", "p"}


def tokens(text: str) -> list:
    words = re.sub(r"['’]", "", str(text).casefold())
    return [w for w in (_ABBR.get(x, x) for x in re.findall(r"\w+", words)) if w]


def _find_street(street: list, text: list):
    """Index just past the best match of the street tokens in text, or None. All numbers must match; ≥70% of words."""
    nums = {t for t in street if any(c.isdigit() for c in t)}
    need = set(street)
    if not need:
        return None
    span = len(street) + 4
    first = street[0]
    for i, t in enumerate(text):
        if t not in need or (nums and t != first and t not in nums):
            continue
        window = text[i:i + span]
        if nums <= set(window) and len(need & set(window)) >= 0.7 * len(need):
            return i + max(j for j, w in enumerate(window) if w in need) + 1
    return None


def _shape(code: str) -> str:
    return re.sub(r"[A-Z]", "A", re.sub(r"\d", "9", code.upper()))


def compare_address(addr: dict, text: str, shown: bool = False) -> tuple:
    """('match'|'conflict'|'absent', detail) for a PostalAddress against visible page text.
    shown: the page is already known to display some address."""
    street, code = " ".join(strings(addr.get("streetAddress"))), re.sub(r"\s+", "", str(addr.get("postalCode") or "")).upper()
    toks, words = tokens(street), tokens(text)
    end = _find_street(toks, words)
    flat = re.sub(r"\s+", "", text).upper()
    if end is None:
        if (code and len(code) >= 5 and code in flat) or shown or find_address(text):
            return "conflict", f"street '{street}' is not in the page text"
        return "absent", ""
    if code and code not in flat:
        # street matches: is a different postcode of the same format printed right after it?
        near = words[end:end + 12]
        near = near[:next((i for i, w in enumerate(near) if w in _PHONE_WORDS), len(near))]
        for a, b in zip(near, near[1:] + [""]):
            for cand in (a, a + b):
                if _shape(cand) == _shape(code) and cand.upper() != code and any(c.isdigit() for c in cand):
                    return "conflict", f"postal code is {code} in JSON-LD but {cand.upper()} in the page text"
    return "match", ""


# --------------------------------------------------------------------------- maps and profile links

def is_maps_link(url: str) -> bool:
    """A link to one place on Google, Apple or Bing Maps (not a bare maps homepage)."""
    try:
        u = urllib.parse.urlsplit(url.strip())
    except ValueError:
        return False
    host, path, q = u.netloc.lower(), u.path, urllib.parse.parse_qs(u.query)
    host = host[4:] if host.startswith("www.") else host
    if host in ("maps.app.goo.gl", "g.page", "maps.apple"):
        return len(path.strip("/")) > 0
    if host == "goo.gl":
        return path.startswith("/maps/") and len(path) > 6
    if re.fullmatch(r"(maps\.)?google\.[a-z.]{2,6}", host):
        if host.startswith("google.") and not path.startswith("/maps"):
            return False
        return bool(re.search(r"/(place|dir|search)/.", path)) or any(k in q for k in ("q", "cid", "daddr", "destination", "query", "query_place_id"))
    if host == "maps.apple.com":
        return path.startswith("/place") or any(k in q for k in ("q", "address", "auid", "ll", "daddr", "place-id"))
    if host == "bing.com":
        return path.startswith("/maps") and bool(q)
    return False


def is_maps_embed(src: str) -> bool:
    try:
        u = urllib.parse.urlsplit(src.strip())
    except ValueError:
        return False
    return bool(re.search(r"(^|\.)google\.[a-z.]{2,6}$", u.netloc.lower())) and (
        u.path.startswith("/maps/embed") or (u.path.startswith("/maps") and "output=embed" in u.query))


# family -> (host regex, [(form, path regex whose group 1 is the handle)]). Share buttons, posts and login pages don't match.
_PROFILES = {
    "facebook": (r"(facebook|fb)\.com", [
        ("id", r"/(?:people/[^/]+|pages/[^/]+)/(\d+)"),
        ("name", r"/(?:pg/)?(?!(?:sharer|share|dialog|plugins|photo|photos|watch|events?|groups|hashtag|login|policies|help|tr|privacy|"
                 r"marketplace|business|reel|people|pages|stories|legal)(?:/|$))([^/?]+?)(?<!\.php)")]),
    "instagram": (r"instagram\.com", [("name", r"/(?!(?:p|reels?|explore|stories|tv|accounts|share|about|legal|developer)(?:/|$))([\w.]+)")]),
    "x": (r"(x|twitter)\.com", [("name", r"/(?!(?:intent|share|home|search|hashtag|i|login|privacy|tos)(?:/|$))(\w+)")]),
    "linkedin": (r"linkedin\.com", [("name", r"/((?:company|school|showcase)/[^/]+)(?:/.*)?")]),
    "youtube": (r"youtube\.com", [("handle", r"/@([\w.-]+)(?:/.*)?"), ("id", r"/channel/([\w-]+)(?:/.*)?"), ("name", r"/(?:c|user)/([^/]+)(?:/.*)?")]),
    "tiktok": (r"tiktok\.com", [("name", r"/@([\w.]+)")]),
    "threads": (r"threads\.(net|com)", [("name", r"/@([\w.]+)")]),
    "pinterest": (r"pinterest\.[a-z.]{2,6}", [("name", r"/(?!(?:pin|ideas|search|login|_)(?:/|$))([^/]+)")]),
    "bluesky": (r"bsky\.app", [("name", r"/profile/([^/]+)")]),
    "github": (r"github\.com", [("name", r"/(?!(?:features|topics|login|about|pricing|sponsors|orgs)(?:/|$))([\w-]+)")]),
    "crunchbase": (r"crunchbase\.com", [("name", r"/organization/([^/]+)(?:/.*)?")]),
    "trustpilot": (r"trustpilot\.com", [("name", r"/review/([^/]+)")]),
    "yelp": (r"yelp\.[a-z.]{2,6}", [("name", r"/biz/([^/]+)")]),
    "bbb": (r"bbb\.org", [("name", r"/(.+/profile/.+)")]),
    "tripadvisor": (r"tripadvisor\.[a-z.]{2,6}", [("name", r"/((?:Restaurant|Hotel|Attraction|ShopReview)\w*[-_].+)")]),
    "g2": (r"g2\.com", [("name", r"/products/([^/]+)(?:/.*)?")]),
    "capterra": (r"capterra\.com", [("name", r"/p/(\d+)(?:/.*)?")]),
    "product-hunt": (r"producthunt\.com", [("name", r"/products/([^/]+)(?:/.*)?")]),
    **{fam: (host, [("name", r"/(.+)")]) for fam, host in (
        ("justdial", r"justdial\.com"), ("sulekha", r"sulekha\.com"), ("indiamart", r"indiamart\.com"), ("practo", r"practo\.com"),
        ("zomato", r"zomato\.com"), ("magicpin", r"magicpin\.in"), ("opentable", r"opentable\.[a-z.]{2,6}"), ("foursquare", r"foursquare\.com"),
        ("yellowpages", r"(yellowpages|yell)\.[a-z.]{2,6}"), ("houzz", r"houzz\.[a-z.]{2,6}"), ("angi", r"angi\.com"),
        ("nextdoor", r"nextdoor\.[a-z.]{2,6}"), ("checkatrade", r"checkatrade\.com"))},
}
_PROFILES = {fam: (re.compile(r"([\w-]+\.)*" + host), [(form, re.compile(pat + r"/?", re.I)) for form, pat in pats])
             for fam, (host, pats) in _PROFILES.items()}
PLACEHOLDER_HANDLES = {"shopify", "wix", "squarespace", "wordpress", "wordpressdotcom", "webflow", "framer", "yourbrand", "yourpage", "username"}


def profile_key(url: str):
    """(family, form, handle) when url is a social or directory profile, else None."""
    try:
        u = urllib.parse.urlsplit(url.strip())
        host = (u.hostname or "").lower()
    except ValueError:
        return None
    if u.scheme not in ("http", "https"):
        return None
    for fam, (host_re, pats) in _PROFILES.items():
        if not host_re.fullmatch(host):
            continue
        if fam == "facebook" and u.path.rstrip("/") == "/profile.php":
            pid = urllib.parse.parse_qs(u.query).get("id")
            return (fam, "id", pid[0]) if pid else None
        for form, pat in pats:
            m = pat.fullmatch(urllib.parse.unquote(u.path))
            if m:
                handle = m.group(1).rstrip("/").lower()
                return None if handle in PLACEHOLDER_HANDLES else (fam, form, handle)
        return None
    return None


# --------------------------------------------------------------------------- per-page facts

def page_facts(url: str, p, objs: list, text: str, title: str):
    """Business facts on a homepage or contact/visit/location page; None for every other page."""
    home, contact = is_home_path(url), is_contact_path(url)
    if not (home or contact):
        return None
    tel, maps, profiles = [], [], {}
    for href in (a.strip() for a in p.anchors):
        low = href.lower()
        if low.startswith("tel:"):
            if phone_variants(href[4:]):
                tel.append(urllib.parse.unquote(href[4:]).strip("/ "))
        elif low.startswith(("http://", "https://", "//")):
            full = "https:" + href if href.startswith("//") else href
            key = profile_key(full)
            if is_maps_link(full):
                maps.append(full)
            elif key:
                profiles.setdefault(key, full)
    block = next((b for b in p.address_blocks if any(c.isdigit() for c in b)
                  and (re.search(_POSTCODE, b) or re.search(r"\b(" + _STREET_WORD + r")\b", b, re.I))), None)
    shown = find_address(text)
    return {
        "url": url, "home": home, "contact": contact, "nodes": entity_nodes(objs), "text": text, "title": title,
        "site_name": p.meta("og:site_name") or "", "tel": list(dict.fromkeys(tel)), "maps": list(dict.fromkeys(maps)),
        "maps_embed": any(is_maps_embed(s) for s in p.iframes), "profiles": profiles,
        "address": block or shown or ("microdata" if p.has_address_microdata else ""),
    }


# --------------------------------------------------------------------------- site-wide checks

def _short(items, n=4) -> str:
    items = list(items)
    return ", ".join(items[:n]) + (f" and {len(items) - n} more" if len(items) > n else "")


def _norm_name(s: str) -> str:
    return " ".join(re.findall(r"\w+", re.sub(r"['’]", "", s.casefold())))


def check(pages: dict, site: dict, issues, config: dict, acked_prefixes: list) -> None:
    """pages: reachable HTML pages (url -> page). Adds issues, and site["local"] / site["entity"] for the report."""
    facts = {u: p["_entity"] for u, p in pages.items() if p.get("_entity")}
    if not facts:
        return
    ordered = sorted(facts.values(), key=lambda f: (not f["home"], f["url"]))
    home = next((f for f in ordered if urllib.parse.urlsplit(f["url"]).path in ("", "/")), None) or next((f for f in ordered if f["home"]), None)
    indexable = [f for f in ordered if not pages[f["url"]].get("noindex")]
    nodes = [n for f in ordered for n in f["nodes"]]
    businesses = [n for n in nodes if is_business(n)]
    usable = [n for f in indexable for n in f["nodes"] if is_business(n)]  # markup on noindex pages is never read

    # ---------- is this a local business?
    signals = []
    for f in ordered:
        where = path_of(f["url"])
        if f["address"]:
            signals.append(f"postal address on {where}")
        if f["tel"]:
            signals.append(f"tel: link on {where}")
        if f["maps"] or f["maps_embed"]:
            signals.append(f"Maps {'link' if f['maps'] else 'embed'} on {where}")
        if any(is_business(n) for n in f["nodes"]):
            signals.append(f"LocalBusiness markup on {where}")
    override = config.get("local_business")
    local = override if isinstance(override, bool) else bool(signals)
    site["local"] = {"is_local": local, "source": "config" if isinstance(override, bool) else "detected", "signals": signals}

    tel = list(dict.fromkeys(t for f in ordered for t in f["tel"]))
    ignored = strings(config.get("ignored_profiles"))
    ignored_keys = {profile_key(u) for u in ignored}
    profiles = {}
    for f in ordered:
        for k, u in f["profiles"].items():
            if k not in ignored_keys:
                profiles.setdefault(k, u)
    maps = list(dict.fromkeys(m for f in ordered for m in f["maps"] if m not in ignored))
    same_as = list(dict.fromkeys(s for n in nodes for s in strings(n.get("sameAs"))))
    site["entity"] = {
        "names": sorted({s for n in nodes if is_business(n) or types_of(n) & ORG_TYPES for s in strings(n.get("name")) + strings(n.get("alternateName"))}
                        | {f["site_name"] for f in ordered if f["site_name"]}),
        "phones": sorted({str(t) for n in businesses for t in as_list(n.get("telephone"))} | set(tel)),
        "addresses": list(dict.fromkeys(f["address"] for f in ordered if f["address"] not in ("", "microdata"))),
        "same_as": same_as, "maps_links": maps, "profile_links": list(profiles.values()),
    }

    if local:
        _check_schema(issues, home, businesses, usable, signals, pages)
        _check_nap(issues, ordered, businesses, tel)
        _check_noindex(issues, [u for u in pages if pages[u].get("noindex") and is_contact_path(u)], acked_prefixes)
    if home:
        _check_names(issues, home, local)
        _check_profiles(issues, nodes, businesses, profiles, maps, same_as, local)


def _check_schema(issues, home, businesses, usable, signals, pages) -> None:
    if not home:
        return  # --urls run without the homepage: we can't tell what the site declares there
    optout = ' Not a local business? Set "local_business": false in .get-found/config.json.'
    if not usable:
        seen = f"This looks like a local business ({_short(signals, 3)}), but " if signals else "This site is set as a local business, but "
        why = ("its LocalBusiness JSON-LD is only on noindex pages, which search engines don't read" if businesses
               else "neither the homepage nor an indexable contact/location page has LocalBusiness JSON-LD (Organization alone isn't enough)")
        issues.add("structured-data", "warn", "local-schema-missing",
                   f"{seen}{why}. Add the most specific subtype (Store, Restaurant, Dentist…) with name, address, telephone, geo, "
                   f"openingHoursSpecification, url and hasMap/sameAs (assets/templates/jsonld/localbusiness.json).{optout}")
        return
    best = min(usable, key=lambda n: len(missing_fields(n)))
    miss = missing_fields(best)
    if miss:
        issues.add("structured-data", "warn", "local-schema-incomplete",
                   f"LocalBusiness JSON-LD for '{label(best)}' is missing: {', '.join(miss)}")
    if not pages[home["url"]].get("noindex") and not any(is_business(n) for n in home["nodes"]):
        issues.add("structured-data", "info", "local-schema-not-on-homepage",
                   "LocalBusiness JSON-LD is on a contact/location page but not on the homepage. Fine for several locations; "
                   "for a single location put it on the homepage too")


def _check_nap(issues, ordered, businesses, tel) -> None:
    text = " \n ".join(f["text"] for f in ordered)
    phones = list(dict.fromkeys(str(t) for n in businesses for t in as_list(n.get("telephone")) + [
        x for c in as_list(n.get("contactPoint")) if isinstance(c, dict) for x in as_list(c.get("telephone"))] if phone_variants(t)))
    if phones:
        labelled = list(dict.fromkeys(m.group(1).strip() for m in _LABELLED_PHONE.finditer(text) if phone_variants(m.group(1))))
        if tel and not any(same_phone(a, b) for a in phones for b in tel):
            issues.add("structured-data", "warn", "nap-phone-mismatch",
                       f"Phone in LocalBusiness JSON-LD ({_short(phones)}) differs from the tel: links ({_short(tel)})")
        elif labelled and not any(same_phone(a, m.group(1)) for a in phones for m in _ANY_PHONE.finditer(text)):
            issues.add("structured-data", "warn", "nap-phone-mismatch",
                       f"Phone in LocalBusiness JSON-LD ({_short(phones)}) differs from the one shown on the page ({_short(labelled)})")
    addresses = [a for n in businesses for a in as_list(n.get("address")) if isinstance(a, dict) and strings(a.get("streetAddress"))]
    if addresses:
        # several locations: the homepage/contact page usually shows only some of them, so one match is enough
        visible = any(f["address"] not in ("", "microdata") for f in ordered)
        results = [compare_address(a, text, visible) for a in addresses]
        shown = "; ".join(dict.fromkeys(", ".join(str(a[k]) for k in ("streetAddress", "addressLocality", "postalCode") if a.get(k)) for a in addresses[:2]))
        if not any(r == "match" for r, _ in results):
            conflict = next((d for r, d in results if r == "conflict"), None)
            if conflict:
                issues.add("structured-data", "warn", "nap-address-mismatch",
                           f"Address in LocalBusiness JSON-LD ({shown}) differs from the address shown on the site: {conflict}")
            else:
                issues.add("structured-data", "info", "nap-address-not-visible",
                           f"Address in LocalBusiness JSON-LD ({shown}) isn't in the visible text of the homepage or contact page — show it to visitors too")


def _check_noindex(issues, urls, acked_prefixes) -> None:
    known = [u for u in urls if any(urllib.parse.urlsplit(u).path.startswith(pfx) for pfx in acked_prefixes)]
    unknown = [u for u in urls if u not in known]
    if unknown:
        issues.add("crawlability", "warn", "nap-page-noindex",
                   f"Contact/location page is noindex: {_short(path_of(u) for u in unknown)} — customers and AI assistants can't find the address, "
                   "phone and hours there. Remove noindex, or if intended add its path to intentional_noindex in .get-found/config.json")
    if known:
        issues.add("crawlability", "info", "nap-page-noindex-intended",
                   f"Contact/location page is noindex as recorded in config.intentional_noindex: {_short(path_of(u) for u in known)}")


def _check_names(issues, home, local) -> None:
    org = next((n for n in home["nodes"] if is_business(n)), None) or next((n for n in home["nodes"] if types_of(n) & ORG_TYPES), None)
    website = next((n for n in home["nodes"] if "WebSite" in types_of(n)), {})
    if not org and not local:
        return
    found = {}  # normalised name -> "where 'name'"
    sources = [("JSON-LD name", strings((org or {}).get("name"))[:1]), ("og:site_name", strings(home["site_name"])),
               ("WebSite name", strings(website.get("name"))[:1])]
    for where, names in sources:
        for n in names:
            if _norm_name(n):
                found.setdefault(_norm_name(n), f"{where} '{n}'")
    alts = {_norm_name(a) for n in (org or {}, website) for a in strings(n.get("alternateName"))}
    variants = [v for k, v in found.items() if k not in alts] or list(found.values())[:1]
    title = _norm_name(home["title"])
    if found and title and not any(re.search(r"\b" + re.escape(k) + r"\b", title) for k in (set(found) | alts) if k):
        variants.append(f"<title> '{home['title']}'")
    if len(variants) > 1:
        issues.add("structured-data", "info", "name-variants",
                   f"The business name differs across the homepage: {'; '.join(variants)}. Use one name, and list real variants in alternateName")


def _check_profiles(issues, nodes, businesses, profiles, maps, same_as, local) -> None:
    owned = [n for n in nodes if is_business(n) or types_of(n) & (ORG_TYPES | {"Person", "WebSite"})]
    declared = {k for n in nodes for s in strings(n.get("sameAs")) + strings(n.get("url")) for k in [profile_key(s)] if k}
    # youtube.com/@handle and /channel/UC… (or a facebook id and name) can be the same profile: only compare like with like
    extra = [u for k, u in profiles.items() if k not in declared and not any(d[0] == k[0] and d[1] != k[1] for d in declared)]
    map_declared = any(as_list(n.get("hasMap")) for n in owned) or any(is_maps_link(s) for s in same_as)
    parts = []
    if extra:
        parts.append(f"missing from sameAs: {_short(extra, 6)}")
    if local and maps and not map_declared:
        parts.append(f"Maps link missing from hasMap: {maps[0]}")
    if parts:
        issues.add("social-profiles", "warn", "profiles-undeclared",
                   f"Profiles linked on the site but not declared in JSON-LD — {'; '.join(parts)}. Add the ones you own; list anyone else's in ignored_profiles in .get-found/config.json")
