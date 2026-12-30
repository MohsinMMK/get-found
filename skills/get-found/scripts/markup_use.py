"""Structured data on the right kind of page, and in agreement with it: events, recipes, jobs, questions, videos, products, lists (standard library only).

Used by checks.py. Each rule stands on Google's page for that type (checks.SOURCES); what can only be suspected from the HTML is reported as info.
"""
from __future__ import annotations

import datetime as dt
import functools
import json
import re

import entity
from _common import normalize_url, parse_date, path_of, same_site, split_url, words
from markup import ARTICLE, BUYABLE, ITEM_LIKE, JOB_CLOSED, number, numbers, walk_keys
from markup_types import APP_TYPES, Names, as_list, given, is_event, squash, types_of
from said import CLEAR as _MONTH, CLEAR_MONTHS as _MONTHS

ATTEND = re.compile(r"\b(?:talk|ride|walk|weekend|festival|concert|class|course|workshop|tour|night|evening|race|meet(?:ing|up)|market|fair|exhibition|volunteers?|party|show|tasting|webinar|seminar|conference|lecture|performance|screening|"
                    r"(?:boot|jumble|book|plant|bake|garage|yard|charity|craft) sale)s?\b", re.I)
OFFER_NAME = re.compile(r"(?<!\w)(?:\d+|ten|fifteen|twenty|thirty|forty|fifty)\s?(?:%|percent|per cent) (?:off\b(?!-)|discount|rabatt|de descuento|de réduction)|[$£€]\s?\d+ off\b(?!-)|\bsave (?:up to )?[$£€]?\d|\bspar(?:en|e) \d+|\b(?:coupons?|vouchers?|promo codes?|discount codes?|sale|"
                        r"special offers?|money off|buy one,? get one|clearance|free (?:delivery|shipping))\b|\b(?:opening|business) hours\b|\bopen\b.{0,30}?\d{1,2}(?::\d\d)?\s?(?:am|pm)?\s?(?:-|–|to)\s?\d{1,2}|\b\d+ days?\s?/\s?\d+ nights?", re.I)
NEVER_EVENT = re.compile(r"\bnow (?:in stock|available)\b|\b(?:has|have) arrived\b|\btrip package\b|\b(?:flight|hotel) (?:and|\+|&) (?:hotel|flight)\b", re.I)
PROMO_NAME = re.compile(r"\b\d+\s?% off\b(?!-)|\b(?:only|just|from)\s+[$£€]\s?\d|[-–|:]\s*[$£€]\s?\d+(?:\.\d\d)?\W*$|\blimited time\b|!{2,}|\bbuy (?:now|tickets)\b|\btickets? now\b|\bbook now\b", re.I)
CALLED_OFF = re.compile(r"\b(?:this|the|our|tonight['’]s) (?:[\w-]+ ){0,3}?(?:has been|have been|is|was|had to be) (?:now )?(cancelled|canceled|called off|postponed)\b|^(?:cancelled|canceled|postponed)\b[:!. ]", re.I | re.M)
ONLY_IF = re.compile(r"\b(?:if|when|whenever|should|unless|in case|where|once|in the event|any|until|provided)\b[^.!?]{0,60}$", re.I)
EDIBLE = re.compile(r"\bedible\b|cakes?\b|cookies?\b|biscuits?\b|jelly\b|bread\b|pies?\b|\bbak(?:e|ed|ing)\b|chocolates?\b|sweets?\b|candy\b|pudding|tart\b", re.I)
NO_DISH = re.compile(r"\b(?:salt dough|play ?dough|slime|soaps?|candles?|bath (?:bombs?|salts?)|detergent|(?:drain|oven|window|floor|all-purpose) cleaner|shampoo|(?:hand|face|foot) (?:cream|lotion)|body (?:lotion|butter)|(?:facial|face|body|sugar|foot|lip|hair) ?(?:scrubs?|masks?)|"
                     r"lip balm|potpourri|(?:party|gift|craft|decoration|table) ideas)\b", re.I)
NO_INGREDIENT = re.compile(r"\b(?:glue|(?:acrylic|wall|poster) paint|chalk|borax|wax|wick|lye|caustic soda|motor oil|white spirit|washing powder|bleach|plaster|soap flakes|fragrance oil|balloons?|music)\b", re.I)
NOT_EATEN = re.compile(r"\b(?:inedible|not edible|not for (?:eating|human consumption)|not (?:meant |suitable |fit |safe )?to (?:be eaten|eat)(?! (?:raw|the|them raw|it raw))|(?:do not|don['’]t|never|cannot|can['’]t be) eate?n? (?:it|this|them)\b(?! raw)|not to be eaten)", re.I)
ANSWERS = re.compile(r"<textarea|contenteditable|<form(?![^>]*(?:search|basket|cart|newsletter|subscri))[^>]*(?:answer|reply|comment|post)|\b(?:log|sign) ?in to (?:answer|reply|post|comment)|\b(?:join|register)\b[^<]{0,30}\bto (?:answer|reply|post)|\b(?:your|add an?|post an?|write an?|submit an?) (?:answer|reply|comment)|"
                     r">\s*(?:reply|antworten|répondre|responder|rispondi)\s*<", re.I)
PLAYER = re.compile(r"<video|<iframe|<embed|<object|player|youtu|vimeo|wistia|brightcove|dailymotion|vidyard|cloudinary|\.mp4|\.m3u8|\.webm|\.mov\b|data-video|video[-_]|[-_]video|videoid", re.I)
MANY_JOBS = re.compile(r"\b(?:jobs|vacancies|openings|careers|positions|stellenangebote|offres d'emploi|vacatures|empleos)\b", re.I)
HYBRID = re.compile(r"\bhybrid\b|\bdays? (?:a|per|each) week (?:in|at) (?:the|our) (?:[\w-]+ )?(?:office|workshop|shop|store|studio|site)\b|\bin[- ]office days?\b", re.I)
_WORKDAY = r"(?:mon|tues|wednes|thurs|fri|satur|sun)days?"
_SITE = r"(?:office|workshop|shop|store|studio|site|farm|warehouse|showroom|depot|lab|laboratory|clinic|practice|surgery|salon|school|factory|premises|head ?quarters|hq|building|gallery|kitchen|yard|barn|nursery|centre|center|branch|desk)"
ON_SITE = re.compile(rf"\b(?:{_WORKDAY}|(?:one|two|three|four|[1-4]) (?:set |fixed )?days?|days? (?:a|per|each|every) (?:week|month|fortnight)|(?:once|twice) (?:a|per|every) (?:week|month|fortnight)|every (?:other )?week)\b[^.!?;]{{0,70}}\b(?:in|at|into|to|from) (?:the|our) (?:[\w'’-]+ ){{0,2}}?{_SITE}\b", re.I)
AT_HOME = re.compile(r"\b(?:(?:other|remaining)(?: [\w-]+)? days?|rest of the (?:week|month|time))\b[^.!?]{0,60}\b(?:from home|at home|remote(?:ly)?)\b|\b(?:from home|remote(?:ly)?)\b[^.!?]{0,40}\b(?:(?:other|remaining)(?: [\w-]+)? days?|rest of the (?:week|month|time))\b", re.I)
_BY_CHOICE = re.compile(r"\b(?:if you (?:like|want|wish|prefer)|optional|welcome to|no need|don['’]t (?:have|need) to|never|not required|free to|may (?:also )?(?:come|drop)|can (?:also )?(?:come|drop))\b", re.I)


def part_on_site(text: str) -> str:
    """The words of a job page that say people work part of the time at the company's place."""
    if m := HYBRID.search(text):
        return m.group(0)
    for s in re.split(r"(?<=[.!?])\s+", text):
        if (m := AT_HOME.search(s) or ON_SITE.search(s) and re.search(r"\b(?:you|work|attend|expected|required|based|join us)\b", s, re.I)) and not _BY_CHOICE.search(s) and not re.search(r"\b(?:open|visitors|customers|course|class)\b", s, re.I):
            return (AT_HOME.search(s) or ON_SITE.search(s)).group(0)
    return ""


PAY_TO_APPLY = re.compile(r"\b(?:applicants?|you)(?: must| have to| need to| will)? pay\b[^.!?]{0,40}[$£€]\s?\d|\b(?:to apply|before you start)[^.!?]{0,30}\bpay\b[^.!?]{0,20}[$£€]\s?\d|[$£€]\s?\d+[^.!?]{0,20}\b(?:application|registration|starter[- ]kit) fee\b", re.I)
SEEKS_WORK = re.compile(r"\b(?:seeks|seeking|looking for) (?:work|a job|employment|a position)\b|\b(?:i am|i['’]m) (?:looking for|available for|seeking)\b", re.I)
NO_JOB = re.compile(r"\b(?:career|job|recruitment)s? (?:fair|day|event|evening)\b|\bopen (?:day|house|evening)\b", re.I)
JOB_WORDS = re.compile(r"\b(?:apply|application|applicants?|vacanc(?:y|ies)|salary|full[- ]time|part[- ]time|your role|the role|responsibilities|requirements|bewerb\w*|stelle|postul\w*|candidat\w*|solicit\w*|sollicit\w*)\b", re.I)
ELSEWHERE = r"(?:trustpilot|google(?: reviews?| maps)?|yelp|tripadvisor|amazon|facebook|booking\.com|checkatrade|g2|capterra)"
VALUES = {
    "eventStatus": ("EventScheduled EventCancelled EventPostponed EventRescheduled EventMovedOnline", ""),
    "eventAttendanceMode": ("OfflineEventAttendanceMode OnlineEventAttendanceMode MixedEventAttendanceMode", ""),
    "availability": ("InStock OutOfStock PreOrder PreSale BackOrder Discontinued InStoreOnly OnlineOnly LimitedAvailability SoldOut MadeToOrder Reserved", ""),
    "itemCondition": ("NewCondition UsedCondition RefurbishedCondition DamagedCondition", ""),
    "returnPolicyCategory": ("MerchantReturnFiniteReturnWindow MerchantReturnNotPermitted MerchantReturnUnlimitedWindow", ""),
    "returnFees": ("FreeReturn ReturnFeesCustomerResponsibility ReturnShippingFees", ""), "customerRemorseReturnFees": ("FreeReturn ReturnFeesCustomerResponsibility ReturnShippingFees", ""), "itemDefectReturnFees": ("FreeReturn ReturnFeesCustomerResponsibility ReturnShippingFees", ""),
    "returnMethod": ("ReturnByMail ReturnInStore ReturnAtKiosk", ""), "refundType": ("ExchangeRefund FullRefund StoreCreditRefund", ""), "returnLabelSource": ("ReturnLabelCustomerResponsibility ReturnLabelDownloadAndPrint ReturnLabelInBox", ""),
    "suggestedGender": ("Male Female Unisex male female unisex", ""), "hasAdultConsideration": ("SexualContentConsideration", ""),
    "employmentType": ("FULL_TIME PART_TIME CONTRACTOR TEMPORARY INTERN VOLUNTEER PER_DIEM OTHER", "exact"),
}
UNITS = "HOUR DAY WEEK MONTH YEAR"
_DAY = r"(mon|tues?|wed(?:nes)?|thur?s?|fri|sat(?:ur)?|sun)(?:day)?s?"
_CLOCK = r"(\d{1,2})(?:[:.](\d\d))?\s?(am|pm)?"
HOURS = re.compile(rf"\b{_DAY}\b(?:\s*(?:-|–|to|until|through)\s*{_DAY}\b)?[\s:,]*(?:from\s+)?{_CLOCK}\s*(?:-|–|to|until)\s*{_CLOCK}(?![\d%])", re.I)
WEEK = ["mo", "tu", "we", "th", "fr", "sa", "su"]
GRAMS = {"g", "kg", "ml", "tbsp", "tsp", "cup", "cups", "large", "small", "fresh", "ground", "chopped", "finely", "tablespoon", "tablespoons", "teaspoon", "teaspoons", "ounces", "ounce", "pinch", "sliced", "grated", "plus", "extra", "taste", "about", "optional", "medium", "pound", "pounds", "litre", "litres"}


def day_months(text: str) -> set:
    """(day, month) of every date in the text; an all-number date counts both ways round."""
    out = {(int(d), _MONTHS[m.lower()]) for d, m in re.findall(rf"\b(\d{{1,2}})(?:st|nd|rd|th|er|\.|º)?(?: of| de)? ({_MONTH})\b", text, re.I)}
    out |= {(int(d), _MONTHS[m.lower()]) for d, m in re.findall(rf"\b(\d{{1,2}})(?:st|nd|rd|th|\.)?\s?(?:-|–|to|until|and|&|/|\+)\s?\d{{1,2}}(?:st|nd|rd|th|\.)? ({_MONTH})\b", text, re.I)}  # 14 to 16 March
    out |= {(int(d), _MONTHS[m.lower()]) for m, d in re.findall(rf"\b({_MONTH})\.? (\d{{1,2}})(?:st|nd|rd|th)?\b", text, re.I)}
    for a, b in re.findall(r"\b(\d{1,2})[./-](\d{1,2})[./-](?:20)?\d\d\b", text):
        out |= {(int(a), int(b)), (int(b), int(a))}
    return out | {(int(d), int(m)) for m, d in re.findall(r"\b20\d\d-(\d\d)-(\d\d)\b", text)}


def seconds(v) -> float | None:
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?", str(v or "").strip())
    return sum(float(x or 0) * f for x, f in zip(m.groups(), (86400, 3600, 60, 1))) if m and any(m.groups()) else None


def clock(h, m, half, other_half="") -> int:
    h, half = int(h), (half or other_half or "").lower()
    return (h % 12 + (12 if half == "pm" else 0) if half else h) * 60 + int(m or 0)


@functools.lru_cache(maxsize=16)
def word_set(text: str) -> frozenset:
    return frozenset(words(text))


def shares(a: str, b: str) -> float:
    """How many of the longer words of a stand in b."""
    x = [w for w in words(a) if len(w) > 2]
    y = word_set(b)
    return sum(w in y for w in x) / len(x) if x else 1.0


class Page:
    """One page and its markup, for the rules below."""

    def __init__(self, url, objs, p, text, title, h1s, html, iss, site_name=""):
        self.url, self.p, self.text, self.title, self.h1s, self.iss = url, p, re.sub(r"[ \t\u00a0]+", " ", text), title, h1s, iss
        self.html = re.sub(r"<script[^>]*ld\+json[^>]*>.*?</script>", "", html, flags=re.I | re.S)
        self.who = Names(url, objs, site_name)
        self.nodes, self.by_id, seen = [], {}, set()
        top = {id(o) for o in objs}
        for o in objs:
            for n, parent, key in walk_keys(o):
                if id(n) not in seen and not (id(n) in top and n is not o):
                    seen.add(id(n))
                    self.nodes.append((n, types_of(n), parent, key))
                    if isinstance(n.get("@id"), str) and len(n) > 2:
                        self.by_id.setdefault(n["@id"], n)
        self.on_page = numbers(text)
        self.heads = " ".join([title, *h1s])
        self.main_links = {normalize_url(a["href"], url) for a in p.anchor_info if not a["furniture"] and not a["href"].startswith(("#", "mailto:", "tel:", "javascript:"))} - {None, url}
        self.main_links = {u for u in self.main_links if same_site(u, url) and u.split("#")[0].rstrip("/") != url.rstrip("/")}

    def add(self, sev, code, msg):
        self.iss.add("structured-data", sev, code, msg, self.url)

    def full(self, v) -> list:
        return [self.by_id.get(x["@id"], x) if isinstance(x, dict) and isinstance(x.get("@id"), str) and len(x) <= 2 else x for x in as_list(v)]

    def of(self, *kinds) -> list:
        """Nodes of these types that describe this page's own content."""
        passive = ("itemReviewed", "itemOffered", "about", "mentions", "isRelatedTo", "isSimilarTo", "isPartOf", "hasPart", "workFeatured", "superEvent", "subjectOf")
        return [n for n, t, _, key in self.nodes if t & set(kinds) and not (len(n) <= 2 and n.get("@id")) and key not in passive]


NEW_DAY = re.compile(r"\b(?:new date|(?:will )?now (?:takes? place|be held|on)|(?:has been |was |is |been )?(?:moved|rescheduled|put back|brought forward|postponed) (?:to|until|for)|neuer termin|verschoben auf|verlegt auf|nouvelle date|reporté au|nueva fecha|aplazado al)\b", re.I)


def events(g: Page) -> None:
    evs = [n for n, t, _, key in g.nodes if is_event(t) and not (len(n) <= 2 and n.get("@id")) and key not in ("about", "mentions", "itemReviewed", "superEvent", "workFeatured")]
    names = {squash(n.get("name")) for n in evs} - {""}
    for n in evs:
        name = str(n.get("name") or "")
        if NEVER_EVENT.search(name) or OFFER_NAME.search(name) and not ATTEND.search(name):
            g.add("warn", "event-is-no-event", f"The Event markup is about '{name[:60]}': Google allows it only for something people attend at a set time, not for offers, new goods, trip packages or opening hours. Remove it")
            continue
        if m := PROMO_NAME.search(name):
            g.add("warn", "event-name-promo", f"The event's name in the markup is '{name[:70]}': give only the title of the event. Prices and calls to buy ('{m.group(0).strip(' -–|:')[:20]}') belong in offers")
        place = next((x.get("name") for x in g.full(n.get("location")) if isinstance(x, dict) and x.get("name")), None)
        if place and squash(place) == squash(name):
            g.add("info", "event-name-promo", f"The event has the same name as its venue ('{name[:50]}'): Google asks for the title of the event itself")
        start, end = str(n.get("startDate") or ""), str(n.get("endDate") or "")
        day = parse_date(start)
        off = next((m for m in CALLED_OFF.finditer(g.text) if not ONLY_IF.search(g.text[max(0, m.start() - 60):m.start() + 1])), None)
        if len(names) == 1 and off and not re.search(r"Cancel+ed|Postponed|Rescheduled|MovedOnline", str(n.get("eventStatus"))):
            g.add("warn", "event-status-not-as-shown", f"The page says '{off.group(0).strip()[:70]}', but the Event markup shows it as going ahead: set eventStatus to EventCancelled or EventPostponed and keep the old date")
        if re.search(r"T00:00(?::00)?", start) and not re.search(r"\b(?:00[:.]00|midnight|12(?::00)? ?am|0 uhr|minuit|medianoche|mezzanotte)\b", g.text, re.I):
            g.add("info", "event-midnight", "The event's startDate says midnight (T00:00), which the page doesn't: when the time isn't known, give only the date, because Google shows the time as it stands")
        if day and len(names) == 1 and len(evs) == 1:
            shown = day_months(g.text)
            near = {((day + dt.timedelta(days=x)).day, (day + dt.timedelta(days=x)).month) for x in (-1, 0, 1)}
            if e := parse_date(end):
                near |= {(e.day, e.month)}
            real = {(d, m) for d, m in shown if 1 <= m <= 12 and 1 <= d <= 31}
            if shown and len(real) <= 2 and not near & shown and shares(name, g.text) >= 0.5:
                d, m = sorted(real)[0] if real else sorted(shown)[0]
                g.add("warn", "event-date-not-as-shown", f"The Event markup says {day.date()}, but the page shows {d} {next(k for k, v in _MONTHS.items() if v == m).title()}: Google shows the date from the markup. Correct the one that is wrong")
            fresh = next((x for m in NEW_DAY.finditer(g.text) if (x := {(d, mo) for d, mo in day_months(g.text[m.end():m.end() + 70]) if 1 <= mo <= 12 and 1 <= d <= 31})), set())
            if fresh and not near & fresh and near & shown and not re.search(r"Cancel+ed|Postponed", str(n.get("eventStatus"))):
                d, m = sorted(fresh)[0]
                g.add("warn", "event-date-not-as-shown", f"The page names {d} {next(k for k, v in _MONTHS.items() if v == m).title()} as the new day, the Event markup still says {day.date()}: put the new day into startDate and endDate, the old one into previousStartDate, with eventStatus EventRescheduled")
            span = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s?(?:-|–|to|until)\s?(\d{{1,2}})(?:st|nd|rd|th)? ({_MONTH})\b", g.text, re.I)
            if not end and span and int(span.group(1)) == day.day and _MONTHS[span.group(3).lower()] == day.month and int(span.group(2)) > day.day:
                g.add("info", "event-date-not-as-shown", f"The event runs from {span.group(0)}, but the markup has no endDate: Google then shows only the first day")
        if len(names) == 1 and re.search(r"\b(?:members only|only for members|by invitation only|invitation[- ]only)\b", g.text, re.I):
            g.add("info", "event-not-public", "The page says the event is for members or guests with an invitation only: Google wants Event markup only where everyone can book")
    if len(names) >= 3 and not any(given(n, "subEvent") for n in evs):
        lone = [n for n in evs if not n.get("url") or (normalize_url(str(n["url"]), g.url) or "").split("#")[0].rstrip("/") == g.url.rstrip("/")]
        if len(lone) >= 3:
            g.add("info", "event-list-markup", f"{len(lone)} different events are marked up on this one address: Google wants each event on a page of its own, with that page's address as url")


def recipes(g: Page) -> None:
    dishes = {squash(n.get("name")) for n in g.of("Recipe") if given(n, "recipeIngredient")} - {""}
    if len(dishes) >= 3 and not g.of("ItemList"):
        g.add("info", "recipe-list-markup", f"{len(dishes)} recipes are marked up on one page: Google wants each on a page of its own, and an ItemList on the page that lists them")
    for n in g.of("Recipe"):
        name = str(n.get("name") or "")
        food = [re.sub(r"<[^>]+>", " ", str(x)) for x in as_list(n.get("recipeIngredient"))]
        says = " ".join(str(x) for k in ("name", "recipeCategory", "keywords", "description") for x in as_list(n.get(k)))
        craft = re.search(r"\bcrafts?\b", " ".join(map(str, as_list(n.get("recipeCategory")))), re.I)
        bad = sum(bool(NO_INGREDIENT.search(x)) for x in food)
        if (NO_DISH.search(name) and not EDIBLE.search(name)) or craft or NOT_EATEN.search(says) or bad >= 2 or bad and bad >= 0.3 * len(food):
            g.add("warn", "recipe-is-no-food", f"Recipe markup stands on '{name[:60]}', which is nothing to eat: Google allows it only for dishes. Remove it")
            continue
        have = {w[:5] for w in words(g.text)}
        gone = [x for x in food if (own := [w for w in words(x) if len(w) > 3 and w not in GRAMS and not w.isdigit()]) and not any(w[:5] in have for w in own)]
        if len(gone) >= 2 and len(gone) >= 0.25 * len(food) and len(have) >= 40:
            g.add("warn", "markup-not-on-page", f"The recipe's markup lists {len(gone)} ingredients that the page doesn't show, e.g. '{gone[0][:40]}': Google wants the same list in both")
        steps = [s.get("text") if isinstance(s, dict) else s for s in g.full(n.get("recipeInstructions"))]
        steps = [str(s) for s in steps if isinstance(s, str)]
        junk = [s for s in steps if re.fullmatch(r"\W*(?:step \d+|directions?|method|instructions?)\W*", s, re.I) or len(s) < 60 and re.search(r"\bwatch (?:the|our|this) video\b|\bclick here\b|\bsee (?:the )?(?:video|website|link)\b", s, re.I)]
        if junk:
            g.add("warn", "recipe-steps-empty", f"A step in the recipe's markup only says '{junk[0][:50]}': put the instruction itself there, without 'Step 1' or 'Watch the video'")
        if given(n, "prepTime") != given(n, "cookTime") and not given(n, "totalTime"):
            g.add("info", "sd-missing", f"The recipe's markup gives only {'prepTime' if given(n, 'prepTime') else 'cookTime'}: Google wants prepTime and cookTime together, or totalTime")
        food_facts = next((x for x in g.full(n.get("nutrition")) if isinstance(x, dict)), {})
        if given(food_facts, "calories") and not given(n, "recipeYield"):
            g.add("info", "sd-missing", "The recipe's markup gives calories but no recipeYield: Google then can't tell how many servings they stand for")


def jobs(g: Page) -> None:
    nodes = [n for n in g.of("JobPosting") if n.get("title")]
    pin = lambda x: json.dumps(x, sort_keys=True, default=str)  # noqa: E731
    same_job = lambda n: pin([n.get("identifier"), n.get("jobLocation"), n.get("datePosted")])  # noqa: E731
    titles = {squash(n["title"]) for n in nodes}
    distinct = {(squash(n["title"]), pin(n.get("jobLocation")), pin(n.get("identifier"))) for n in nodes}
    translated = len(nodes) == 2 and len(titles) == 2 and same_job(nodes[0]) == same_job(nodes[1]) and (nodes[0].get("identifier") or nodes[0].get("inLanguage") != nodes[1].get("inLanguage") or shares(str(nodes[0].get("description")), str(nodes[1].get("description"))) < 0.3)
    head = " ".join([g.title, *(t for level, t in g.p.headings if level <= 2)])
    if len(distinct) >= 2 and not translated:
        what = f"{len(titles)} jobs" if len(titles) > 1 else f"the same job in {len(distinct)} places"
        g.add("warn", "job-list-markup", f"One page carries JobPosting markup for {what}: Google allows it only on a page about a single job. "
              + ("Give each job its own page with its own markup, and take it off the list" if len(titles) > 1 else "Put all places into one JobPosting (jobLocation as a list), or give each its own page"))
    elif len(titles) == 1 and len(g.main_links) >= 3 and MANY_JOBS.search(head) and not shares(str(nodes[0]["title"]), " ".join([g.title, *g.h1s])) >= 0.6:
        g.add("warn", "job-list-markup", "This page lists several jobs but carries JobPosting markup for one: Google allows it only on the page of that single job. Move it there")
    for n in nodes[:1] if len(titles) == 1 else []:
        title, text = str(n["title"]), g.text
        about = re.sub(r"<[^>]+>", " ", str(n.get("description") or ""))
        flat = " ".join(words(g.heads + " " + " ".join(t for _, t in g.p.headings) + " " + text))
        if NO_JOB.search(title) or SEEKS_WORK.search(title) or SEEKS_WORK.search(about[:300]):
            g.add("warn", "job-is-no-job", f"The JobPosting markup is about '{title[:60]}', which is no open position: Google allows it only for a job people can apply for. Remove it")
            continue
        if " ".join(words(title)) not in flat and shares(title, flat) <= 0.5 and not JOB_WORDS.search(text):
            g.add("warn", "markup-not-on-page", f"The page carries JobPosting markup for '{title[:60]}' but shows no job: Google counts that as misleading. Remove the markup")
            continue
        firm = next((str(h.get("name") if isinstance(h, dict) else h) for h in g.full(n.get("hiringOrganization"))), "")
        towns = [str(a["addressLocality"]) for q in g.full(n.get("jobLocation")) if isinstance(q, dict) for a in g.full(q.get("address")) if isinstance(a, dict) and a.get("addressLocality")]
        extra = re.search(r"[$£€]\s?\d[\d,.k]*", title) or re.search(r"\bref\b\W{0,3}\w*\d+|\b[A-Z]{1,4}-?\d{4,}\b", title, re.I)
        extra = extra.group(0) if extra else next((x for x in [firm, *towns] if len(x) >= 4 and re.search(rf"[-–|,(@]\s*{re.escape(x)}\b|\bat {re.escape(x)}\b", title, re.I)), "")
        if extra:
            g.add("warn", "job-title-extra", f"The job title in the markup is '{title[:80]}': Google wants only the title there, without pay, place, codes or company name ('{extra[:30]}')")
        letters = [c for c in title if c.isalpha()]
        if re.search(r"[!*★]{2,}", title) or len(re.findall(r"\b[A-Z]{4,}\b", title)) >= 3 and sum(c.isupper() for c in letters) > 0.7 * len(letters):
            g.add("info", "job-title-extra", f"The job title in the markup is written as an advert ('{title[:60]}'): Google may leave out titles with many capitals, ! or *")
        size, main = len(words(about)), len(words(" ".join(g.p.main_parts)))
        if size and (squash(about) == squash(title) or size < 10):
            g.add("warn", "job-description-short", f"The job's description in the markup is only '{about.strip()[:60]}': Google wants the whole description there, with duties and requirements, and not the same as the title")
        elif size < 40 and main > 8 * size and main >= 250:
            g.add("info", "job-description-short", f"The job's description in the markup has {size} words, the page has {main}: Google wants the whole description there")
        if "TELECOMMUTE" in as_list(n.get("jobLocationType")) and (said := part_on_site(text)):
            g.add("warn", "job-not-remote", f"The markup says the job is fully remote (TELECOMMUTE), but the page says '{said[:90]}': Google allows it only for jobs done from home all the time. Remove jobLocationType")
        paid = PAY_TO_APPLY.search(text)
        if paid and not re.search(r"\bwe (?:will )?(?:pay|cover)|\brefund", text[max(0, paid.start() - 30):paid.end() + 30], re.I):
            g.add("warn", "job-costs-money", f"The page asks applicants for money ('{paid.group(0)[:60]}'): Google doesn't allow that in jobs it shows")
        pay = [q for q in g.full(n.get("baseSalary")) if isinstance(q, dict)]
        for q in pay:
            v = q.get("value") if isinstance(q.get("value"), dict) else q
            sums = [number(v.get(k)) for k in ("value", "minValue", "maxValue") if v.get(k) not in (None, "") and not isinstance(v.get(k), dict)]
            sums = [x for x in sums if x and x != "0"]
            unit = v.get("unitText")
            if unit and str(unit) not in UNITS.split():
                g.add("warn", "sd-unknown-value", f"The salary's unitText is '{str(unit)[:20]}': Google reads only {', '.join(UNITS.split())}")
            per = {"HOUR": "hour|hr", "DAY": "day", "WEEK": "week", "MONTH": "month", "YEAR": "year|annum"}.get(str(unit), "")
            money = re.search(rf"[$£€]\s?\d[\d,.]*k?\s?(?:-|–|to|per|an?|/|each|p\.|\s)[^.!?]{{0,30}}\b(?:{per})\b", text, re.I) if per else None
            seen = g.on_page | {f"{x[:-1]}000" for x in re.findall(r"\b\d+k\b", text.lower())}
            if sums and money and not set(sums) & seen and not {x.split(".")[0] for x in sums} & {x.split(".")[0] for x in seen}:
                g.add("warn", "salary-not-as-shown", f"The markup says the job pays {' to '.join(dict.fromkeys(sums))} per {str(unit).lower()}, but the page shows '{money.group(0)[:40]}': Google wants the same in both")
            elif sums and not money and main >= 80 and not re.search(r"[$£€]\s?\d|\d\s?(?:[$£€]|eur|usd|gbp)\b|\d[\d.,]*\s?€|<iframe", g.html, re.I) and not set(sums) & seen and not {x.split(".")[0] for x in sums} & {x.split(".")[0] for x in seen}:
                g.add("warn", "salary-not-as-shown", f"The markup says the job pays {' to '.join(dict.fromkeys(sums))}{' per ' + str(unit).lower() if unit else ''}, the page names no pay at all: Google wants nothing in the markup that readers can't see. Write the pay on the page, or take baseSalary out")
                break
        if not n.get("directApply") and not JOB_CLOSED.search(text) and not re.search(r"<form(?![^>]*search)|mailto:|\b(?:apply|application|bewerb\w*|postul\w*|candidat\w*|solicit\w*|sollicit\w*|send (?:us )?your (?:cv|resume)|bring your cv|your cv)\b|[\w.+-]+@[\w-]+\.\w{2,}", g.html, re.I) \
                and not re.search(r"tel:", " ".join(a["href"] for a in g.p.anchor_info if not a["furniture"])):
            g.add("info", "job-no-apply", "The job page shows no way to apply: no link, form, address or phone number in its text. Google asks for one on every job page")


def questions(g: Page) -> None:
    takes = ANSWERS.search(g.html)
    for n in g.of("QAPage"):
        qs = [q for q in g.full(n.get("mainEntity")) if isinstance(q, dict)]
        if len(qs) == 1 and not takes:
            g.add("warn", "qa-page-misused", "QAPage markup, but the page shows no way for visitors to add an answer: Google allows it only where people can answer, not for your own questions, help pages or articles. Remove it")
        for q in qs[:1]:
            for a in [x for k in ("acceptedAnswer", "suggestedAnswer") for x in g.full(q.get(k)) if isinstance(x, dict)]:
                said = " ".join(str(a.get("text") or "").split())
                if len(said) >= 8 and re.search(r"(?:…|\.\.\.)$", said) and said.rstrip("….") in " ".join(g.text.split()) and said not in " ".join(g.text.split()):
                    g.add("info", "qa-answer-short", f"An answer in the markup is cut off ('{said[-40:]}'), while the page shows all of it: Google wants the whole text")
                    break
    for n in g.of("DiscussionForumPosting"):
        people = {squash(a.get("name") if isinstance(a, dict) else a) for c in g.full(n.get("comment")) if isinstance(c, dict) for a in as_list(c.get("author"))}
        if not takes and len(people) < 2:
            g.add("warn", "forum-markup-misused", "DiscussionForumPosting markup, but visitors can't post or reply here: Google allows it only for what people write in a forum, not for the site's own articles. Use Article instead")
            break


def videos(g: Page) -> None:
    nodes = g.of("VideoObject")
    if nodes and not PLAYER.search(g.html):
        g.add("info" if len(g.p.script_files) >= 3 else "warn", "video-not-on-page", f"VideoObject markup for '{str(nodes[0].get('name'))[:50]}', but the page's HTML has no video or player: Google wants the markup on the page where people can watch it"
              + (". If a script puts the player in, make sure it shows without a click" if len(g.p.script_files) >= 3 else ""))
    for n in nodes:
        clips = [c for c in g.full(n.get("hasPart")) if isinstance(c, dict) and "Clip" in types_of(c)]
        long, starts = seconds(n.get("duration")), []
        if clips and long and long < 30:
            g.add("warn", "video-clip", f"The markup divides a video of {long:g} seconds into {len(clips)} key moments: Google shows them only for videos of at least 30 seconds. Leave the clips out")
            continue
        for c in clips:
            try:
                a, b = float(c.get("startOffset")), float(c["endOffset"]) if given(c, "endOffset") else None
            except (TypeError, ValueError):
                continue
            goes = normalize_url(str(c.get("url") or ""), g.url) if c.get("url") else None
            why = ("starts after the video has ended" if long and a >= long else "ends before it starts" if b is not None and b <= a else "starts at the same second as another" if a in starts
                   else f"leads to {path_of(goes)}, not to this page" if goes and same_site(goes, g.url) and split_url(goes).path.rstrip("/") != split_url(g.url).path.rstrip("/") else "")
            starts.append(a)
            if why:
                g.add("warn", "video-clip", f"The key moment '{str(c.get('name'))[:40]}' in the video's markup {why}: Google ignores such clips")
                break


def priced_rows(html: str) -> int:
    """How many list entries or table rows of a page carry a name and a price of their own."""
    found = set()
    for m in re.finditer(r"<(li|tr)\b[^>]*>((?:(?!<\1\b).){4,600}?)</\1>", html, re.I | re.S):
        row = " ".join(re.sub(r"<[^>]+>", " ", m.group(2)).split())
        name = re.match(r"[^\d$£€]{8,}", row)
        if name and len(re.findall(r"[$£€]\s?\d", row)) == 1 and not re.match(r"(?:size|colou?r|delivery|shipping|postage|post|courier|collection|standard|express|with|set of|pack of|pair|single|extra|add)\b", row, re.I):
            found.add(" ".join(name.group(0).lower().split()[:3]))
    return len(found)


def products(g: Page) -> None:
    basket = BUYABLE.search(g.text)
    alone = {squash(n.get("name")) for n, t, parent, _ in g.nodes if "Product" in t and parent is None and given(n, "offers")} - {""}
    many = next((str(n.get("name")) for n, t, _, _ in g.nodes if "Product" in t and re.search(r"^(?:all|our)\s.*s$|\bin our (?:shop|store|range)$", str(n.get("name") or "").strip(), re.I)), "")
    if many:
        g.add("warn", "product-list-markup", f"The markup calls '{many[:60]}' a Product, but that is a whole group: Google shows ratings and prices only for one product you can name. Mark up each product on its own page")
    elif len(alone) == 1 and (rows := priced_rows(g.html)) >= 3 and str(next(n.get("name") for n in g.of("Product") if given(n, "offers"))).strip().lower().endswith("s"):
        g.add("info", "product-list-markup", f"The markup describes one Product, '{str(next(n.get('name') for n in g.of('Product') if given(n, 'offers')))[:50]}', but the page lists {rows} things with a price each. If these are different products, mark up each one on its own page; if they are sizes or colours of one product, use ProductGroup")
    elif len(alone) >= 3:
        g.add("info", "product-list-markup", f"The page carries Product markup for {len(alone)} different products: Google shows product results only for a page about one product. Put the markup on each product's own page")
    items = g.of("Product", "ProductGroup", *APP_TYPES)
    for n in items:
        t = types_of(n)
        offers = [o for o in g.full(n.get("offers")) if isinstance(o, dict)]
        free = [o for o in offers if number(o.get("price")) == "0"]
        if free and len(free) == len(offers) and "Product" in t and not t & APP_TYPES and basket and any(x not in ("0", "0.0") for x in g.on_page) and re.search(r"[$£€]\s?[1-9]", g.text) and not re.search(r"\bfree\b|\bgratis\b", str(n.get("name")), re.I):
            g.add("warn", "price-not-on-page", "The markup says the price is 0, but the page sells the product for money: Google shows the price from the markup. Put the real price there")
        for k, v in n.items():
            digits = re.sub(r"[\s-]", "", str(v))
            if re.fullmatch(r"gtin(?:8|12|13|14)?", k) and digits:
                if not digits.isdigit() or not 6 <= len(digits) <= 14 or (10 - sum(int(c) * (3 if i % 2 == 0 else 1) for i, c in enumerate(reversed(digits[:-1]))) % 10) % 10 != int(digits[-1]):
                    g.add("warn", "gtin-wrong", f"{k} is '{digits[:20]}', which is no valid GTIN (the last digit doesn't fit the others): copy it from the barcode, or leave it out")
        money = {o.get("priceCurrency") for o in offers if o.get("priceCurrency") and "AggregateOffer" not in types_of(o)}
        if len(money) > 1 and len({o.get("url") for o in offers}) == 1:
            g.add("info", "price-currency", f"One address gives the product's price in {' and '.join(sorted(map(str, money)))}: Google wants one currency per address")
        variants = [v for v in g.full(n.get("hasVariant")) if isinstance(v, dict) and not (len(v) <= 2 and v.get("@id"))]
        codes = [str(v.get("sku") or v.get("gtin") or v.get("gtin13") or v.get("mpn") or "") for v in variants]
        if len(variants) >= 2 and any(codes) and len(set(codes) - {""}) == 1 and len([c for c in codes if c]) > 1:
            g.add("warn", "variant-codes", f"All {len(variants)} variants in the markup have the same code ({codes[0] or next(c for c in codes if c)}): Google needs a different sku or gtin for each")
        for r in [n, *[r for r in g.full(n.get("review")) if isinstance(r, dict)]]:
            if (given(r, "positiveNotes") or given(r, "negativeNotes")) and basket:
                g.add("info", "pros-cons-on-shop", "The markup lists pros and cons on a page that sells the product: Google shows them only for editorial reviews, not for shop pages")
                break
        for o in offers:
            for s in g.full(o.get("shippingDetails")):
                if isinstance(s, dict) and not s.get("@id") and not given(s, "shippingDestination"):
                    g.add("info", "sd-missing", "The shipping details in the markup name no shippingDestination: Google can't tell for which country they hold")
                    break
    for n, t, _, _ in g.nodes:
        if "MerchantReturnPolicy" in t and "FiniteReturnWindow" in str(n.get("returnPolicyCategory")) and n.get("merchantReturnDays") in (None, ""):
            g.add("warn", "sd-missing", "The return policy in the markup has a limited window but no merchantReturnDays: Google requires the number of days")
        if t & {"Car", "Vehicle"} and "Product" not in t and (given(n, "offers") or given(n, "aggregateRating")):
            g.add("info", "sd-missing", "A car is marked up only as Car: for price or stars in the result Google wants both types, [\"Product\", \"Car\"]")
        if "EmployerAggregateRating" in t and (v := number(n.get("ratingValue"))) and v not in g.on_page:
            g.add("warn", "rating-not-on-page", f"The markup claims {v} stars as an employer, but the page doesn't show them: Google wants the rating where visitors can see it")
        if "VacationRental" in t and 0 < len(as_list(n.get("image"))) < 8:
            g.add("info", "sd-missing", f"The holiday home's markup has {len(as_list(n['image']))} pictures: Google asks for at least 8")
    # ---------- who said it
    for n, t, _, _ in g.nodes:
        if "Review" not in t:
            continue
        for a in g.full(n.get("author")):
            name = str(a.get("name") if isinstance(a, dict) else a or "")
            if re.search(r"\d+ ?% (?:off|discount)|[$£€]\s?\d|\b(?:sale (?:now|ends)|buy now|free shipping|limited time)\b", name, re.I):
                g.add("warn", "sd-author-name", f"A review's author in the markup is '{name[:50]}': Google requires the name of the person or team that wrote it")
    stars = [n for n, t, parent, key in g.nodes if "AggregateRating" in t and (parent is None or types_of(parent) & (ITEM_LIKE | entity.BUSINESS_TYPES | entity.ORG_TYPES))]
    for n in stars[:1]:
        for v in filter(None, (str(n.get("reviewCount") or n.get("ratingCount") or ""), str(n.get("ratingValue") or ""))):
            m = re.search(rf"(?<![\d.]){re.escape(v)}(?![\d]).{{0,45}}?\b(?:on|from|at|via) {ELSEWHERE}\b", g.text, re.I)
            if m:
                g.add("info", "rating-from-elsewhere", f"The rating in the markup is the one shown as '{m.group(0)[:70]}': Google doesn't want ratings copied from other websites. Mark up only reviews that you collected and show here")
                return
    marked = [scale for n, t, _, _ in g.nodes if "Review" in t for r in as_list(n.get("reviewRating")) if isinstance(r, dict) and (scale := number(r.get("ratingValue")))]
    shown = set(re.findall(r"\b([1-5]) (?:out of|/) 5\b", g.text))
    if len(marked) >= 2 and all(x[0] in "45" for x in marked) and shown & {"1", "2"} and len(shown) < 5:
        g.add("info", "reviews-left-out", f"The page shows reviews with {' and '.join(sorted(shown & {'1', '2'}))} stars, the markup only the good ones: Google wants all of them or none")


def lists(g: Page) -> None:
    for n in g.of("ItemList"):
        entries = [x for x in as_list(n.get("itemListElement")) if isinstance(x, dict) and "ListItem" in types_of(x)]
        if len(entries) < 2:
            continue
        pos = [str(x.get("position")) for x in entries if given(x, "position") or x.get("position") == 0]
        inner = [x["item"] for x in entries if isinstance(x.get("item"), dict)]
        at = [x.get("url") or (x["item"] if isinstance(x.get("item"), str) else (x.get("item") or {}).get("url")) for x in entries]
        at = [normalize_url(str(u), g.url) and str(u) for u in at if isinstance(u, str)]
        if len(pos) != len(set(pos)):
            g.add("warn", "list-markup", "Two entries of the ItemList markup have the same position: number them 1, 2, 3 …")
        elif not pos:
            g.add("info", "list-markup", "The entries of the ItemList markup have no position: Google requires it for a list in the results")
        if len(at) >= 2 and len(set(at)) < len(at):
            g.add("warn", "list-markup", f"Entries of the ItemList markup share one address ({path_of(next(u for u in at if at.count(u) > 1))}): each needs its own")
        far = [u for u in at if re.match(r"https?:", u) and not same_site(u, g.url)]
        if far:
            g.add("info", "list-markup", f"The ItemList markup leads to another website ({far[0][:60]}): Google accepts only pages of your own site in a list")
        kinds = {tuple(sorted(types_of(i))) for i in inner}
        if len(kinds) > 1:
            g.add("info", "list-markup", f"The ItemList markup mixes {' and '.join(sorted({k[0] for k in kinds if k})[:3])}: Google wants one type of item in a list")
        named = [str(x.get("name") or (x.get("item") or {}).get("name") if isinstance(x.get("item"), (dict, type(None))) else x.get("name") or "") for x in entries]
        named = [x for x in named if len(words(x)) >= 2 and x != "None"]
        if len(named) >= 3 and sum(shares(x, g.text) < 0.5 for x in named) > 0.5 * len(named) and len(words(g.text)) >= 60:
            g.add("info", "markup-not-on-page", f"Most entries of the ItemList markup are not on the page, e.g. '{next(x for x in named if shares(x, g.text) < 0.5)[:50]}': mark up only what the page shows")
        if inner and all("Course" in types_of(i) for i in inner) and len(entries) < 3:
            g.add("info", "list-markup", f"The course list in the markup has {len(entries)} courses: Google needs at least three")
    for n in g.of("Course"):
        name = str(n.get("name") or "")
        if re.search(r"[$£€]\s?\d|\d+\s?% off\b|\b(?:only|best price|cheap)\b.*!", name, re.I):
            g.add("warn", "course-name-promo", f"The course's name in the markup is '{name[:60]}': Google wants only the title, without prices or advertising")
        if not given(n, "provider"):
            g.add("info", "sd-missing", "The Course markup names no provider: Google recommends saying who offers it")


def others(g: Page) -> None:
    text = g.text
    # ---------- on a page that is about something else
    if len(words(text)) >= 60:
        for n, t, parent, key in g.nodes:
            kind = next((k for k in ("Product", "Course", "SoftwareApplication") if k in t), None)
            if kind and parent is None and len(words(str(n.get("name") or ""))) >= 2 and shares(str(n["name"]), text + " " + g.heads) < 0.5:
                paid = {str(o.get(k)) for o in g.full(n.get("offers")) if isinstance(o, dict) for k in ("price", "lowPrice", "highPrice") if len(re.sub(r"\D", "", str(o.get(k) or ""))) > 1}
                if paid and sum(bool(re.search(rf"(?<!\d){re.escape(re.sub(r'[.,]0+$', '', x))}(?!\d)", text)) for x in paid) >= max(1, 0.6 * len(paid)):
                    g.add("info", "markup-not-on-page", f"The {kind} markup calls it '{str(n['name'])[:60]}', and the page shows its prices but not that name: on a translated page, translate the markup too")
                else:
                    g.add("warn", "markup-not-on-page", f"The page carries {kind} markup for '{str(n['name'])[:60]}' but doesn't show it: Google wants markup to describe what visitors see. Remove it")
                break
    for n in g.of("ProfilePage") if split_url(g.url).path in ("", "/") else []:
        kinds = set().union(*(types_of(m) for m in g.full(n.get("mainEntity")) if isinstance(m, dict)))
        if kinds & (entity.BUSINESS_TYPES | entity.ORG_TYPES | {"Organization"}) and "Person" not in kinds:
            g.add("warn", "profile-markup-misused", "The homepage of a business is marked up as ProfilePage: Google wants that only on a page about one member or author. Use Organization or your business type instead")
    named = {squash(n.get("name")): str(n["name"]) for n, t, _, _ in g.nodes if "WebSite" in t and n.get("name")}
    if split_url(g.url).path in ("", "/") and len(named) > 1:
        g.add("warn", "website-name-two", f"The homepage has WebSite markup with {len(named)} names ({', '.join(list(named.values())[:3])}): Google can't tell which one is the site's name. Keep one")
    # ---------- articles
    logos = {normalize_url(str(x.get("url") if isinstance(x, dict) else x), g.url) for n, t, _, _ in g.nodes for x in g.full(n.get("logo")) if x}
    for n in g.of(*ARTICLE)[:1]:
        pics = [normalize_url(str(x.get("url") or x.get("contentUrl")) if isinstance(x, dict) else str(x), g.url) for x in g.full(n.get("image"))]
        if pics and all(u and (u in logos or re.search(r"(?:^|[/_-])logo[._-]", u, re.I)) for u in pics):
            g.add("info", "article-image", f"The article's picture in the markup is the logo ({path_of(pics[0])}): Google wants a picture that belongs to the article")
        head = str(n.get("headline") or "")
        if len(words(head)) >= 3 and (part := shares(head, " ".join([g.heads, g.p.meta("og:title") or "", *(t for _, t in g.p.headings)]))) < 0.34 and len(words(g.heads)) >= 3:
            g.add("warn" if part == 0 and shares(head, text) < 0.5 else "info", "headline-not-as-shown", f"The article's headline in the markup is '{head[:60]}', the page is headed '{(g.h1s or [g.title])[0][:60]}': use the same words in both")
        closed = re.search(r"class=[\"'][^\"']*\b(?:paywall|subscriber-only|premium-content)\b|\bsubscribe to (?:read|continue reading|unlock)\b", g.html, re.I)
        if closed and not any(k in str(x) for x in [json.dumps(n, default=str)] for k in ("isAccessibleForFree",)) and not any("isAccessibleForFree" in m for m, _, _, _ in g.nodes):
            g.add("info", "paywall-unmarked", "Part of this article seems to be for subscribers only, and the markup doesn't say so: with isAccessibleForFree and hasPart Google can tell a paywall from cloaking")
    for n, t, _, _ in g.nodes:
        for key, code, what in (("hasPart", "paywall-selector", "paywall"), ("speakable", "speakable-selector", "speakable")):
            for part in g.full(n.get(key)):
                for sel in as_list(part.get("cssSelector")) if isinstance(part, dict) else []:
                    if isinstance(sel, str) and re.fullmatch(r"[.#][\w-]+", sel.strip()) and not re.search(rf"[\"'\s=]{re.escape(sel.strip()[1:])}[\"'\s>/]", g.html):
                        g.add("info", code, f"The {what} markup points to '{sel.strip()}', but nothing in the page's HTML has that name: Google can't tell which part is meant")
        # ---------- end before start
        a, b = str(n.get("startDate") or ""), str(n.get("endDate") or "")
        x, y = parse_date(a), parse_date(b)
        if x and y and (y.date() < x.date() or len(a) > 16 and len(b) > 16 and a[19:] == b[19:] and b[:19] < a[:19]):
            g.add("warn", "dates-backwards", f"{sorted(t)[0] if t else 'An item'} in the markup ends ({b[:16]}) before it starts ({a[:16]})")
    # ---------- the path of the page
    for n in g.of("BreadcrumbList"):
        steps = [s for s in as_list(n.get("itemListElement")) if isinstance(s, dict)]
        at = [normalize_url(str(i.get("@id") or i.get("url") or "") if isinstance(i := s.get("item"), dict) else str(i), g.url) if s.get("item") else None for s in steps]
        here = {g.url.split("?")[0].rstrip("/"), (normalize_url(next((l.get("href", "") for l in g.p.link_rel("canonical")), "") or g.url, g.url) or g.url).split("?")[0].rstrip("/")}
        last = (at[-1] or "").split("?")[0].rstrip("/") if at else ""
        linked, called = set(), str(steps[-1].get("name") or (steps[-1].get("item") or {}).get("name") if isinstance(steps[-1].get("item"), dict) else steps[-1].get("name") or "") if steps else ""
        for a in g.p.anchor_info:  # a link to that address under another name is no sign of a shared parent page
            if not a["text"] or shares(called, a["text"]) > 0:
                linked.add((normalize_url(a["href"], g.url) or "").split("?")[0].rstrip("/"))
        if len(steps) >= 2 and last and same_site(last, g.url) and not here & {(u or "").split("?")[0].rstrip("/") for u in at} and last not in linked and not any(h.startswith(last + "/") for h in here) and not g.who.home:
            g.add("info", "breadcrumb-other-page", f"The breadcrumb markup ends at {path_of(last)}, which is not this page and not linked on it: it should lead to where the visitor is")
    # ---------- opening hours
    spans = {m.groups() for m in HOURS.finditer(text)}
    marked = [h for n, t, _, _ in g.nodes if t & (entity.BUSINESS_TYPES - entity.NOT_BUSINESS) for h in g.full(n.get("openingHoursSpecification")) if isinstance(h, dict) and not given(h, "validFrom")]
    if len(spans) == 1 and marked:
        d1, d2, h1, m1, half1, h2, m2, half2 = next(iter(spans))
        if half1 or half2 or (m1 and m2):
            first = d1[:2].lower()
            days = WEEK[WEEK.index(first):WEEK.index((d2 or d1)[:2].lower()) + 1] or [first]
            shown = (clock(h1, m1, half1, "" if half1 else "am" if int(h1) >= 6 and int(h1) != 12 else half2), clock(h2, m2, half2))
            told = []
            for h in marked:
                on = {re.split(r"[/#:]", str(d))[-1][:2].lower() for d in as_list(h.get("dayOfWeek"))}
                a, b = (re.match(r"T?(\d\d):(\d\d)", str(h.get(k) or "")) for k in ("opens", "closes"))
                if on & set(days) and a and b:
                    told.append(((int(a.group(1)) * 60 + int(a.group(2))), int(b.group(1)) * 60 + int(b.group(2))))
            if told and all(x[0] != shown[0] and x[1] != shown[1] for x in told):
                f = lambda x: f"{x // 60:02d}:{x % 60:02d}"  # noqa: E731
                g.add("info", "hours-not-as-shown", f"The page says {f(shown[0])} to {f(shown[1])} ({d1.title()}…), the markup {f(told[0][0])} to {f(told[0][1])}: if both are about the same opening hours, correct the wrong one")


def fixed_words(g: Page) -> None:
    """Fields that take one of a few values."""
    seen = set()
    for n, t, _, _ in g.nodes:
        for key, (allowed, exact) in VALUES.items():
            for v in as_list(n.get(key)):
                if not isinstance(v, str) or not v.strip() or (key, v) in seen or key == "employmentType" and "JobPosting" not in t:
                    continue
                seen.add((key, v))
                got = re.split(r"[/#]", v.strip().rstrip("/"))[-1].removeprefix("schema:")
                if got in allowed.split():
                    continue
                near = next((a for a in allowed.split() if squash(a) == squash(got) or squash(a) == squash(got) + "condition"), None)
                g.add("info" if near and not exact else "warn", "sd-unknown-value", f"{key} is '{v[:40]}': " + (f"write {near}, as Google documents it" if near else f"Google reads only {', '.join(allowed.split()[:5])}{' …' if len(allowed.split()) > 5 else ''}"))


def page_checks(url: str, objs: list, p, text: str, title: str, h1s: list, site_name: str, html: str, iss) -> dict:
    """Returns what site_checks needs: the videos and article pictures of the page."""
    if not objs:
        return {}
    g = Page(url, objs, p, text, title, h1s, html, iss, site_name)
    for rule in (events, recipes, jobs, questions, videos, products, lists, others, fixed_words):
        rule(g)
    clips = [{"name": str(n.get("name")), "file": normalize_url(str(n.get("contentUrl") or ""), url) if n.get("contentUrl") else None, "player": n.get("embedUrl"),
              "thumbs": [normalize_url(str(x.get("url") if isinstance(x, dict) else x), url) for x in as_list(n.get("thumbnailUrl")) if x]} for n in g.of("VideoObject")]
    pics = [normalize_url(str(x.get("url") or x.get("contentUrl")) if isinstance(x, dict) else str(x), url) for n in g.of(*ARTICLE)[:1] for x in g.full(n.get("image"))]
    offers = [o for n in g.of("Product") for o in g.full(n.get("offers")) if isinstance(o, dict)]
    return {"videos": clips, "article_images": [x for x in pics if x], "in_stock": len(offers) == 1 and str(offers[0].get("availability", "")).endswith("InStock")}


def site_checks(root: str, html_pages: dict, robots, issues, size_of) -> None:
    """size_of(address) → (width, height) or None."""
    named: dict = {}
    pictures: list = []
    for u, p in html_pages.items():
        use = (p.get("_checks") or {}).get("use") or {}
        for v in use.get("videos", []):
            for what, x in [("video file", v["file"])] + [("thumbnail", t) for t in v["thumbs"][:1]]:
                if x and robots is not None and same_site(x, root) and not robots.allowed("Googlebot", x)[0]:
                    issues.add("structured-data", "warn", "video-blocked", f"robots.txt stops Google from loading the {what} of '{v['name'][:40]}' ({path_of(x)}): without it the video can't appear in results. Allow it", u)
            if v["file"] or v["player"]:
                named.setdefault((v["name"], tuple(v["thumbs"][:1])), {}).setdefault(v["file"] or v["player"], u)
            pictures += [(t, u, "video") for t in v["thumbs"][:1]]
        pictures += [(t, u, "article") for t in use.get("article_images", [])] if len(use.get("article_images", [])) == 1 else []
    for (name, _), files in named.items():
        if len(files) > 1:
            issues.add("structured-data", "info", "videos-same-name", f"{len(files)} different videos have the same name and thumbnail in the markup ('{name[:50]}'), on {', '.join(path_of(x) for x in list(files.values())[:3])}: Google wants a title and picture of its own for each", next(iter(files.values())))
    asked = 0
    for pic, u, kind in dict.fromkeys(pictures):
        if not pic or asked >= 24 or not same_site(pic, root):
            continue
        asked += 1
        wh = size_of(pic)
        if wh and kind == "video" and (wh[0] < 60 or wh[1] < 30):
            issues.add("structured-data", "warn", "video-thumbnail-small", f"The video's thumbnail {path_of(pic)} is {wh[0]} × {wh[1]} pixels: Google needs at least 60 × 30, larger is better", u)
        elif wh and kind == "article" and wh[0] * wh[1] < 50_000:
            issues.add("structured-data", "info", "article-image", f"The article's picture in the markup, {path_of(pic)}, is {wh[0]} × {wh[1]} pixels: Google wants at least 50,000 pixels in all (width × height)", u)
