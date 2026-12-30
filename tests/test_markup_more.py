"""The finer markup rules: each one broken once, and beside it a harmless page that looks alike."""
import datetime as dt
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "get-found" / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import audit  # noqa: E402
import markup_more  # noqa: E402
import markup_types  # noqa: E402
import markup_use  # noqa: E402
from _common import parse_html, today  # noqa: E402
from small_site import SmallSite  # noqa: E402

AT = "https://www.example.com/page"
YEAR = today().year + 1
SOON = f"{YEAR}-05-14"          # in summer time
OLD = f"{today().year - 2}-01-05"


def codes(markup, body="", url=AT, head="", severities=("warn", "info")) -> set:
    objs = markup if isinstance(markup, list) else [markup]
    block = json.dumps([{"@context": "https://schema.org", **o} for o in objs]) if objs else "[]"
    html = f'<html lang="en"><head><title>{head or "A page"}</title><script type="application/ld+json">{block}</script></head><body><main>{body}</main></body></html>'
    p, iss = parse_html(html), audit.Issues()
    h1s = [t for level, t in p.headings if level == 1]
    g = markup_use.Page(url, objs, p, p.visible_text(), p.title or "", h1s, html, iss, "Example")
    facts = markup_more.page_checks(g, html)
    return {i["code"] for i in iss.items if i["severity"] in severities} | {code for sev, code, _ in facts.get("once", {}) if sev in severities}


def event(**more):
    return {"@type": "Event", "name": "Night of Cellos", "startDate": f"{SOON}T19:30:00+02:00",
            "location": {"@type": "Place", "name": "Old Mill Hall", "address": {"@type": "PostalAddress", "streetAddress": "Mill Lane 4", "addressLocality": "Exampletown", "addressCountry": "DE"}}, **more}


def job(**more):
    return {"@type": "JobPosting", "title": "Joiner", "description": "<p>You build oak tables.</p>", "datePosted": str(today()), "hiringOrganization": {"@type": "Organization", "name": "Oak and Ash"},
            "jobLocation": {"@type": "Place", "address": {"@type": "PostalAddress", "addressLocality": "Exampletown", "postalCode": "12345", "addressCountry": "DE"}}, **more}


def product(offer=None, **more):
    return {"@type": "Product", "name": "Oak Lamp", "image": "https://www.example.com/lamp.jpg", "offers": {"@type": "Offer", "price": "89.00", "priceCurrency": "EUR", "availability": "https://schema.org/InStock", **(offer or {})}, **more}


def group(*kids, **more):
    return {"@type": "ProductGroup", "name": "Oak Lamp", "productGroupID": "L", "variesBy": ["https://schema.org/color"], "hasVariant": list(kids), **more}


def kid(which, **more):
    return {"@type": "Product", "name": f"Oak Lamp {which}", "sku": f"L-{which}", "color": which, "image": f"https://www.example.com/{which}.jpg",
            "offers": {"@type": "Offer", "price": 89, "priceCurrency": "EUR", "url": f"https://www.example.com/page?color={which}"}, **more}


FREE_BACK = {"@type": "MerchantReturnPolicy", "applicableCountry": "GB", "returnPolicyCountry": "GB", "returnPolicyCategory": "https://schema.org/MerchantReturnFiniteReturnWindow", "merchantReturnDays": 30,
             "returnMethod": "https://schema.org/ReturnByMail", "returnFees": "https://schema.org/FreeReturn"}


def article(author, **more):
    return {"@type": "Article", "headline": "Oiling oak", "author": author, **more}


def person(name="Jane Miller", **more):
    return {"@type": "Person", "name": name, **more}


def trail(*steps):
    return {"@type": "BreadcrumbList", "itemListElement": [{"@type": "ListItem", "position": i, "name": n, "item": at} for i, n, at in steps]}


def shop(**more):
    return {"@type": "BikeStore", "name": "Example Bikes", "address": {"@type": "PostalAddress", "streetAddress": "4 Mill Lane", "addressLocality": "Exampletown", "addressCountry": "GB"}, **more}


def hours(**more):
    return shop(openingHoursSpecification=[{"@type": "OpeningHoursSpecification", **more}])


def post(**more):
    return {"@type": "DiscussionForumPosting", "headline": "Which oil?", "author": person("ann_k", url="https://www.example.com/u/ann"), "datePublished": "2026-03-01", "text": "Which oil do you use?", **more}


def question(**more):
    return {"@type": "QAPage", "mainEntity": {"@type": "Question", "name": "Which oil for oak?", "answerCount": 1, "acceptedAnswer": {"@type": "Answer", "text": "Hard wax oil, two thin coats."}, **more}}


def recipe(**more):
    return {"@type": "Recipe", "name": "Rye Bread", "image": "https://www.example.com/bread.jpg", **more}


def film(**more):
    return {"@type": "VideoObject", "name": "Oiling a table", "thumbnailUrl": "https://www.example.com/t.jpg", "uploadDate": "2026-03-01", "contentUrl": "https://www.example.com/oil.mp4", **more}


def rate(value=4.6, count=20):
    return {"@type": "AggregateRating", "ratingValue": value, "reviewCount": count}


def review(stars=5, who="Ann Kay", **more):
    return {"@type": "Review", "author": person(who), "reviewRating": {"@type": "Rating", "ratingValue": stars}, **more}


CART = "<h1>Oak Lamp</h1><p>€89.00</p><button>Add to cart</button><p>In stock</p>"
LONG = "We oil the table top with a soft cloth and let it dry for a whole day before the second coat goes on"
STEPS = "<ol><li>Mix</li><li>Knead</li><li>Bake</li></ol>"

# (finding, broken: (markup, body), harmless: (markup, body))
CASES = [
    # ---------- values
    ("markup-leftover", (product(sku="undefined"), ""), (product(description="undefined behaviour in C explained"), "")),
    ("markup-leftover", (product(brand={"@type": "Brand", "name": "{{ product.vendor }}"}), ""), (person("Nan"), "")),
    ("markup-leftover", (product(image="https://www.example.com/undefined"), ""), (product(name="None"), "")),
    ("sd-property-typo", (product({"priceCurency": "EUR"}), ""), (product(additionalProperty=[]), "")),
    ("sd-property-typo", (product(AggregateRating=rate()), ""), (product(aggregateRating=rate()), "")),
    ("sd-property-typo", (article(person(), datepublished="2026-01-01"), ""), (article(person(), dateCreated="2026-01-01"), "")),
    ("markup-html-in-name", (product(name="<b>Oak Lamp</b>"), ""), (product(name="Lamps < 40 cm"), "")),
    ("image-object-empty", (product(image={"@type": "ImageObject", "caption": "Lamp"}), ""), (product(image={"@id": "https://www.example.com/#lamp"}), "")),
    ("sd-range", (product({"@type": "AggregateOffer", "lowPrice": 189, "highPrice": "89"}), ""), (product({"@type": "AggregateOffer", "lowPrice": 900, "highPrice": "1,200"}), "")),
    ("country-code", (product({"shippingDetails": {"@type": "OfferShippingDetails", "shippingDestination": {"@type": "DefinedRegion", "addressCountry": "Germany"}}}), ""),
     (product({"shippingDetails": {"@type": "OfferShippingDetails", "shippingDestination": {"@type": "DefinedRegion", "addressCountry": "DE"}}}), "")),
    # ---------- stars
    ("rating-wrong-type", ({"@type": "Service", "name": "Floor sanding", "aggregateRating": rate()}, ""), ({"@type": ["Service", "Product"], "name": "Floor sanding", "aggregateRating": rate()}, "")),
    ("rating-wrong-type", (review(itemReviewed={"@type": "Thing", "name": "Oak Lamp"}), ""), (review(itemReviewed={"@type": "Book", "name": "Oak"}), "")),
    ("rating-no-average", (product(review=[review(5), review(4)]), ""), (product(review=[review(5)]), "")),
    ("rating-no-average", (product(review=[review(5), review(4), review(3)]), ""), (product(review=[review(5), review(4)], aggregateRating=rate()), "")),
    ("rating-average-wrong", (product(review=[review(2), review(3)], aggregateRating=rate(5, 2)), ""), (product(review=[review(2), review(3)], aggregateRating=rate(4.8, 90)), "")),
    ("review-other-item", (product(review=review(itemReviewed={"@type": "Product", "name": "Garden Bench"})), ""), (product(review=review(itemReviewed={"@type": "Product", "name": "Oak Lamp"})), "")),
    ("review-author-filler", (product(review=[review(who="Verified Buyer"), review(who="Verified Buyer")]), ""), (product(review=review(who="Guest House Miller")), "")),
    ("reviews-for-reward", (shop(), "<p>Get 10% off your next order for a five-star review.</p>"), (shop(), "<p>We are proud of every five-star review. Sale: 10% off chairs.</p>")),
    ("rating-of-category", ({"@type": "Product", "name": "Lamps", "aggregateRating": rate()}, "<h1>Lamps</h1>" + "".join(f'<a href="/lamp-{i}">Lamp {i}</a> €{i}9' for i in range(1, 9))),
     ({"@type": "Product", "name": "Oak Lamp", "aggregateRating": rate(), "offers": {"@type": "Offer", "price": 89, "priceCurrency": "EUR"}}, "<h1>Oak Lamp</h1>" + "".join(f'<a href="/lamp-{i}">Lamp {i}</a> €{i}9' for i in range(1, 9)))),
    # ---------- events
    ("event-time-offset", (event(startDate=f"{SOON}T19:30:00Z"), "<p>14 May, 19:30, Old Mill Hall</p>"), (event(startDate=f"{SOON}T17:30:00Z"), "<p>14 May, 19:30, Old Mill Hall</p>")),
    ("event-time-offset", (event(startDate=f"{SOON}T19:30:00+01:00"), "<p>Starts 7.30 pm</p>"), (event(startDate=f"{SOON}T19:30:00+02:00"), "<p>Starts 7.30 pm</p>")),
    ("event-time-offset", (event(startDate=f"{SOON}T19:30"), "<p>Starts 7.30 pm</p>"), (event(startDate=SOON), "")),
    ("event-time-missing", (event(startDate=SOON), "<p>14 May, 7.30 pm, Old Mill Hall</p>"), (event(startDate=SOON), "<p>Box office opens on 14 May, 9.30 am</p>")),
    ("event-several-dates", (event(startDate=[SOON, f"{YEAR}-05-21"]), ""), (event(endDate=f"{YEAR}-05-21"), "")),
    ("event-place-thin", (event(location={"@type": "Place", "name": "Old Mill Hall", "address": {"@type": "PostalAddress", "addressLocality": "Exampletown"}}), ""),
     (event(location={"@type": "Place", "name": "Old Mill Hall", "address": "Mill Lane 4, Exampletown"}), "")),
    ("event-ticket-status", (event(offers={"@type": "Offer", "price": 20, "availability": "https://schema.org/Discontinued"}), ""), (event(offers={"@type": "Offer", "price": 20, "availability": "https://schema.org/SoldOut"}), "")),
    ("event-name-promo", (event(name="Night of Cellos www.example.com"), ""), (event(name="Exampletown Marathon"), "")),
    # ---------- opening hours and firms
    ("hours-round-the-clock", (hours(dayOfWeek=["Monday"], opens="00:00", closes="00:00"), "<p>Open 24 hours</p>"), (hours(dayOfWeek=["Sunday"], opens="00:00", closes="00:00"), "<p>We answer within 24 hours. Closed on Sundays.</p>")),
    ("hours-incomplete", (hours(opens="09:00", closes="17:00"), ""), (hours(validFrom=f"{YEAR}-12-24", validThrough=f"{YEAR}-12-24", opens="09:00", closes="12:00"), "")),
    ("hours-out-of-date", (hours(validFrom=f"{today().year - 2}-01-01", validThrough=OLD, opens="09:00", closes="12:00"), ""), (hours(validFrom=f"{YEAR}-12-24", validThrough=f"{YEAR}-12-26", opens="09:00", closes="12:00"), "")),
    ("business-type-general", ({"@type": "LocalBusiness", "name": "Mill Lane Dentists", "address": {"@type": "PostalAddress", "streetAddress": "4 Mill Lane"}}, ""), ({"@type": "Dentist", "name": "Mill Lane Dentists", "address": {"@type": "PostalAddress", "streetAddress": "4 Mill Lane"}}, "")),
    ("geo-wrong", (shop(geo={"@type": "GeoCoordinates", "latitude": -0.12776, "longitude": 51.50735}), ""), (shop(geo={"@type": "GeoCoordinates", "latitude": 51.50735, "longitude": -0.12776}), "")),
    ("geo-wrong", (shop(geo={"@type": "GeoCoordinates", "latitude": 0, "longitude": 0}), ""), (shop(), "")),
    ("sd-url-format", ({**shop(), "@type": "Restaurant", "menu": "see website"}, ""), ({**shop(), "@type": "Restaurant", "hasMenu": {"@type": "Menu"}}, "")),
    ("markup-retired", ({"@type": "SpecialAnnouncement", "name": "Closed"}, ""), ({"@type": "Course", "name": "Joinery"}, "")),
    ("return-terms", (product({"hasMerchantReturnPolicy": {"@type": "MerchantReturnPolicy", "returnFees": "https://schema.org/ReturnShippingFees", "merchantReturnLink": "https://www.example.com/r"}}), ""),
     (product({"hasMerchantReturnPolicy": {"@type": "MerchantReturnPolicy", "returnFees": "https://schema.org/FreeReturn", "merchantReturnLink": "https://www.example.com/r"}}), "")),
    # ---------- jobs
    ("job-closing-date", (job(), "<h1>Joiner</h1><p>Apply by 31 March.</p>"), (job(), "<h1>Joiner</h1><p>The job starts on 1 April.</p>")),
    ("job-closing-date", (job(validThrough=f"{YEAR}-06-30"), "<p>Closing date: 31 March</p>"), (job(validThrough=f"{YEAR}-03-31T23:59"), "<p>Closing date: 31 March</p>")),
    ("return-terms", (product({"hasMerchantReturnPolicy": FREE_BACK}), "<p>Send it back within 30 days. We deduct £6.50 for the return.</p>"),
     (product({"hasMerchantReturnPolicy": FREE_BACK}), "<p>Send it back within 30 days. Returns are free, and we deduct nothing. Delivery is £6.50.</p>")),
    ("salary-missing", (job(), "<p>Salary: €48,000 to €55,000 a year</p>"), (job(), "<p>€500 bonus for each referral</p>")),
    ("salary-format", (job(baseSalary="competitive"), ""), (job(baseSalary={"@type": "MonetaryAmount", "currency": "EUR", "value": {"@type": "QuantitativeValue", "value": 48000, "unitText": "YEAR"}}), "")),
    ("job-place", (job(jobLocation="Exampletown"), ""), (job(), "")),
    ("job-remote", (job(jobLocationType="Remote"), ""), (job(jobLocationType="TELECOMMUTE", applicantLocationRequirements={"@type": "Country", "name": "DE"}), "<p>You work from home.</p>")),
    ("job-remote", (job(jobLocationType="TELECOMMUTE"), "<p>You build oak tables.</p>"), (job(), "<p>You build oak tables.</p>")),
    ("job-remote", (job(jobLocationType="TELECOMMUTE", applicantLocationRequirements={"@type": "Country", "name": "Worldwide"}), "<p>A remote job.</p>"), (job(jobLocationType="TELECOMMUTE", applicantLocationRequirements={"@type": "State", "name": "Texas, USA"}), "<p>A remote job.</p>")),
    ("job-description-plain", (job(description="You build oak tables. " * 40), ""), (job(description="&lt;p&gt;You build oak tables.&lt;/p&gt;" * 40), "")),
    ("job-dates", (job(datePosted=f"{YEAR}-08-01"), ""), (job(datePosted=str(today() + dt.timedelta(days=1))), "")),
    ("job-title-extra", (job(title="We are hiring: Joiner"), ""), (job(title="Joiner (m/f/d)"), "")),
    # ---------- products and offers
    ("product-no-image", ({k: v for k, v in product().items() if k != "image"}, CART), ({k: v for k, v in product().items() if k != "image"}, "<h1>Oak Lamp in our test</h1>")),
    ("price-old", (product({"price": "119.00"}), "<h1>Oak Lamp</h1><p><del>€119.00</del> €89.00</p><button>Add to cart</button>"), (product({"price": "89.00"}), "<h1>Oak Lamp</h1><p><del>€119.00</del> €89.00</p><button>Add to cart</button>")),
    ("offer-kind", (product({"@type": "AggregateOffer", "lowPrice": 89}), CART), (product({"@type": "AggregateOffer", "lowPrice": 89}), CART + "<p>Offers from 4 sellers</p>")),
    ("offer-kind", (product({"url": "https://www.other-shop.example/lamp"}), ""), (product({"url": "https://www.example.com/page?variant=2"}), "")),
    ("offer-format", (product({"availability": ["https://schema.org/InStock", "https://schema.org/OnlineOnly"]}), ""), (product(), "")),
    ("offer-format", ({"@type": "Product", "name": "Oak Lamp", "offers": "€89"}, ""), (product(), "")),
    ("price-type", ({"@type": "Product", "name": "Oak Lamp", "offers": {"@type": "Offer", "priceSpecification": {"@type": "UnitPriceSpecification", "priceType": "https://schema.org/ListPrice", "price": 89}}}, ""),
     (product({"priceSpecification": {"@type": "UnitPriceSpecification", "priceType": "https://schema.org/StrikethroughPrice", "price": 119}}), "")),
    ("price-type", (product({"priceSpecification": {"@type": "UnitPriceSpecification", "priceType": "https://schema.org/StrikethroughPrice", "price": 79}}), ""), (product({"priceSpecification": {"@type": "UnitPriceSpecification", "price": 79, "referenceQuantity": {"value": 1}}}), "")),
    ("price-expired", (product({"validThrough": OLD}), ""), (product({"validThrough": SOON}), "")),
    ("brand-value", (product(brand={"@type": "Brand", "name": "N/A"}), ""), (product(brand={"@type": "Brand", "name": "Nonesuch"}), "")),
    ("sku-format", (product(sku="OAK LAMP 12"), ""), (product(sku="OAK-12", mpn="OAK 12"), "")),
    ("shipping-details", (product(), CART + "<p>Free delivery on this lamp.</p>"), (product(), CART + "<p>Free delivery over €50.</p>")),
    ("delivery-time", (product({"shippingDetails": {"@type": "OfferShippingDetails", "deliveryTime": {"@type": "ShippingDeliveryTime", "transitTime": {"@type": "QuantitativeValue", "minValue": 1, "maxValue": 3, "unitCode": "business days"}}}}), ""),
     (product({"shippingDetails": {"@type": "OfferShippingDetails", "deliveryTime": {"@type": "ShippingDeliveryTime", "transitTime": {"@type": "QuantitativeValue", "minValue": 1, "maxValue": 3, "unitCode": "DAY"}}}}), "")),
    ("offer-format", (product({"shippingDetails": {"@type": "OfferShippingDetails", "shippingRate": {"@type": "MonetaryAmount", "value": "4,90 €", "currency": "EUR"}}}), ""),
     (product({"shippingDetails": {"@type": "OfferShippingDetails", "shippingRate": {"@type": "MonetaryAmount", "value": 4.9, "currency": "EUR"}}}), "")),
    # ---------- variants
    ("variant-incomplete", (group(kid("oak"), {"@type": "Product", "sku": "L-2", "color": "ash"}), ""), (group(kid("oak"), {"@type": "Product", "url": "https://www.example.com/lamp-ash"}), "")),
    ("variant-address", (group(*(kid(c, offers={"@type": "Offer", "price": 89, "url": AT}) for c in ("oak", "ash"))), ""), (group(kid("oak"), kid("ash")), "")),
    ("varies-by", (group(kid("oak"), kid("ash"), variesBy=["Farbe"]), ""), (group(kid("oak"), kid("ash"), variesBy=["color"]), "")),
    ("varies-by", (group(kid("oak", color=""), kid("ash", color="")), ""), (group(kid("oak"), kid("ash")), "")),
    # ---------- writers
    ("sd-author-name", (article(person("Dr. Jane Miller")), ""), (article(person("Drew Miller")), "")),
    ("sd-author-name", (article(person("Jane Miller, Senior Editor")), ""), (article(person("Martin Luther King, Jr.")), "")),
    ("sd-author-name", (article(person("Posted by Jane Miller")), ""), (article(person("Miller, Jane")), "")),
    ("sd-author-name", (article(person(["Jane Miller", "Paul Berg"])), ""), (article([person(), person("Paul Berg")]), "")),
    ("author-type", (article({"@type": "Thing", "name": "Jane Miller"}), ""), (article({"@type": "NewsMediaOrganization", "name": "Example News"}), "")),
    ("author-type", (article(person("Oak and Ash Ltd")), ""), (article(person("Sam Teamer")), "")),
    ("author-address", (article(person()), '<p>By <a href="/team/jane-miller">Jane Miller</a></p>'), (article(person()), "<p>By Jane Miller</p>")),
    ("author-missing-in-markup", (article(person()), "<p>By Jane Miller and Paul Berg</p>"), (article(person()), "<p>By Jane Miller and photos by Paul Berg</p>")),
    ("paywall-open", (article(person(), isAccessibleForFree=True), "<p>Subscribe to read on.</p>"), (article(person(), isAccessibleForFree=True), "<p>Subscribe to our letter.</p>")),
    ("paywall-selector", (article(person(), isAccessibleForFree=False, hasPart={"@type": "WebPageElement", "isAccessibleForFree": False}), ""),
     (article(person(), isAccessibleForFree=False, hasPart={"@type": "WebPageElement", "isAccessibleForFree": False, "cssSelector": ".closed"}), "")),
    ("paywall-selector", (article(person(), isAccessibleForFree=False, hasPart={"@type": "WebPageElement", "isAccessibleForFree": False, "cssSelector": ".closed > p"}), ""), (article(person()), "")),
    # ---------- ways and lists
    ("breadcrumb-format", (trail((0, "Home", "https://www.example.com/"), (1, "Guides", "https://www.example.com/guides")), ""), (trail(("1", "Home", "https://www.example.com/"), ("2", "Guides", "https://www.example.com/guides")), "")),
    ("breadcrumb-format", ({"@type": "BreadcrumbList", "itemListElement": [{"@type": "WebPage", "name": "Guides", "url": AT}]}, ""), ({"@type": "BreadcrumbList", "itemListElement": [{"@id": "https://www.example.com/#one"}]}, "")),
    ("breadcrumb-format", (trail((1, "Guides", {"@type": "WebPage", "name": "Guides"}), (2, "Oiling", AT)), ""), (trail((1, "Guides", {"@type": "WebPage", "@id": "https://www.example.com/guides"}), (2, "Oiling", {"@type": "WebPage", "name": "Oiling"})), "")),
    ("breadcrumb-other-site", (trail((1, "Home", "https://old-example.org/"), (2, "Guides", AT)), ""), (trail((1, "Home", "https://example.com/"), (2, "Shop", "https://shop.example.com/")), "")),
    ("breadcrumb-other-site", (trail((1, "Home", "https://staging.example.com/"), (2, "Guides", AT)), ""), (trail((1, "Home", "/"), (2, "Guides", AT)), "")),
    ("breadcrumb-not-as-shown", (trail((1, "Home", "https://www.example.com/"), (2, "Cheap oak furniture", "https://www.example.com/g"), (3, "Oiling", AT)), '<nav class="breadcrumb"><a href="/">Home</a> <a href="/g">Guides</a> Oiling</nav>'),
     (trail((1, "Start", "https://www.example.com/"), (2, "Guides", "https://www.example.com/g"), (3, "Oiling", AT)), '<nav class="breadcrumb"><a href="/">Home</a> <a href="/g">Guides</a> Oiling</nav>')),
    ("list-markup", ({"@type": "ItemList", "itemListElement": [{"@type": "Recipe", "name": "Rye"}, {"@type": "Recipe", "name": "Wheat"}]}, ""), ({"@type": "ItemList", "itemListElement": [{"@type": "ListItem", "position": i, "url": f"https://www.example.com/{i}"} for i in (1, 2)]}, "")),
    ("list-markup", ({"@type": "ItemList", "itemListElement": [{"@type": "ListItem", "position": i, "url": f"https://www.example.com/{i}"} for i in (0, 1)]}, ""), ({"@type": "ItemList", "itemListElement": [{"@type": "ListItem", "position": i, "url": f"https://www.example.com/{i}"} for i in (21, 22)]}, "")),
    # ---------- posts, questions
    ("forum-comment-incomplete", (post(comment=[{"@type": "Comment", "text": "Hard wax oil."}]), ""), (post(comment=[{"@type": "Comment", "text": "Hard wax oil.", "author": person("ben"), "datePublished": "2026-03-02"}]), "")),
    ("forum-author", (post(author={"@type": "Person", "url": "https://www.example.com/u/ann"}), ""), (post(author=person("Guest")), "")),
    ("post-text-cut", (post(text=LONG), f"<p>{LONG} and then we wait again.</p>"), (post(text=LONG + "."), f"<p>{LONG}.</p><p>Edited on 3 March</p>")),
    ("qa-answers-missing", (question(), "<h2>12 answers</h2>"), (question(answerCount=12), "<h2>12 answers</h2>")),
    ("sd-missing", (question(name=""), ""), (question(), "")),
    ("sd-missing", (question(acceptedAnswer={"@type": "Answer", "upvoteCount": 3}), ""), (question(acceptedAnswer={"@type": "Answer", "image": "https://www.example.com/a.jpg"}), "")),
    ("qa-page-misused", ({"@type": "Question", "name": "Which oil?", "acceptedAnswer": {"@type": "Answer", "text": "Hard wax oil."}}, ""), ({"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": "Which oil?", "acceptedAnswer": {"@type": "Answer", "text": "Hard wax oil."}}]}, "")),
    # ---------- recipes and films
    ("recipe-steps-format", (recipe(recipeInstructions=[{"@type": "HowToStep", "name": f"Step {i}", "text": "Mix."} for i in (1, 2)]), ""), (recipe(recipeInstructions=[{"@type": "HowToStep", "text": "Mix."}, {"@type": "HowToStep", "text": "Bake."}]), "")),
    ("recipe-steps-format", (recipe(recipeInstructions="Mix the flour with the water. " * 10), STEPS), (recipe(recipeInstructions="Mix and bake."), STEPS)),
    ("recipe-ingredients-format", (recipe(recipeIngredient=["500 g flour, 300 ml milk, salt"]), ""), (recipe(recipeIngredient=["Salt and pepper, to taste", "1 kg flour, sifted"]), "")),
    ("recipe-ingredients-format", (recipe(recipeIngredient=["For the dough:", "500 g flour"]), ""), (recipe(recipeIngredient=["500 g flour"]), "")),
    ("recipe-times", (recipe(prepTime="PT20M", cookTime="PT40M", totalTime="PT30M"), ""), (recipe(prepTime="PT20M", cookTime="PT0M", totalTime="PT20M"), "")),
    ("video-address", (film(embedUrl="https://www.youtube.com/watch?v=abc"), ""), (film(embedUrl="https://www.youtube.com/embed/abc"), "")),
    ("video-address", (film(contentUrl="https://vimeo.com/123456"), ""), (film(), "")),
    ("video-live", (film(publication={"@type": "BroadcastEvent", "isLiveBroadcast": True, "startDate": f"{OLD}T18:00:00+00:00"}), ""), (film(publication={"@type": "BroadcastEvent", "isLiveBroadcast": True, "startDate": f"{SOON}T18:00:00+00:00"}), "")),
    ("video-clip", (film(hasPart=[{"@type": "Clip", "name": "Sanding", "startOffset": "1:20", "url": AT + "?t=80"}]), ""), (film(hasPart=[{"@type": "Clip", "name": "Sanding", "startOffset": 80, "url": AT + "?t=80"}]), "")),
    ("video-clip", (film(hasPart=[{"@type": "Clip", "name": "Sanding", "startOffset": 80, "url": AT + "?t=30"}]), ""), (film(hasPart=[{"@type": "Clip", "name": "Sanding", "startOffset": 80, "url": AT + "#sanding"}]), "")),
    ("markup-image-placeholder", (product(image="https://www.example.com/img/no-image.jpg"), ""), (product(image="https://www.example.com/default/lamp.jpg"), "")),
]


class Rules(unittest.TestCase):
    def test_each_rule_names_the_fault_and_spares_its_double(self):
        for n, (code, (bad, bad_body), (fine, fine_body)) in enumerate(CASES):
            with self.subTest(n=n, code=code, markup=str(bad)[:120]):
                self.assertIn(code, codes(bad, bad_body))
            with self.subTest(n=n, fine=code, markup=str(fine)[:120]):
                self.assertNotIn(code, codes(fine, fine_body))

    def test_context(self):
        page = '<script type="application/ld+json">{"@context": "%s", "@type": "Product", "name": "Oak Lamp"}</script><p>x</p>'
        for at, wrong in (("https://schema.com", True), ("https://shema.org", True), ("http://schema.org/", False), ("https://www.schema.org", False), ("https://www.w3.org/ns/activitystreams", False)):
            html, iss = page % at, audit.Issues()
            p = parse_html(html)
            markup_more.page_checks(markup_use.Page(AT, [{"@type": "Product", "name": "Oak Lamp"}], p, "x", "", [], html, iss), html)
            self.assertEqual("sd-context" in {i["code"] for i in iss.items}, wrong, at)

    def test_a_clean_shop_page_has_no_finding(self):
        self.assertEqual(codes(product({"shippingDetails": {"@type": "OfferShippingDetails", "shippingRate": {"@type": "MonetaryAmount", "value": 0, "currency": "EUR"},
                                                            "shippingDestination": {"@type": "DefinedRegion", "addressCountry": "DE"},
                                                            "deliveryTime": {"@type": "ShippingDeliveryTime", "handlingTime": {"@type": "QuantitativeValue", "minValue": 0, "maxValue": 1, "unitCode": "DAY"},
                                                                             "transitTime": {"@type": "QuantitativeValue", "minValue": 1, "maxValue": 3, "unitCode": "DAY"}}}}, sku="L-1", aggregateRating=rate()), CART + "<p>Free delivery</p>"), set())

    def test_markup_against_what_the_page_says(self):
        def look(markup, body):
            html = f'<html lang="en"><head><title>A page</title></head><body><main>{body}</main></body></html>'
            p, iss = parse_html(html), audit.Issues()
            markup_use.page_checks(AT, [markup], p, p.visible_text(), "A page", [], "Example", html, iss)
            return {i["code"] for i in iss.items if i["severity"] == "warn"}
        moved = "<h1>Night of Cellos</h1><p>First planned for 14 May. The concert has been moved to {}, 7.30 pm.</p>"
        self.assertIn("event-date-not-as-shown", look(event(), moved.format("21 May")))
        self.assertNotIn("event-date-not-as-shown", look(event(), moved.replace("14 May", "7 May").format("14 May")))
        pay = job(baseSalary={"@type": "MonetaryAmount", "currency": "GBP", "value": {"@type": "QuantitativeValue", "minValue": 27000, "maxValue": 31000, "unitText": "YEAR"}})
        text = "<h1>Joiner wanted</h1><p>" + "You build oak tables with three others, sharpen your own tools and learn to run the saw. " * 7 + "{}</p>"
        self.assertIn("salary-not-as-shown", look(pay, text.format("We pay well.")))
        self.assertNotIn("salary-not-as-shown", look(pay, text.format("We pay £27,000 to £31,000 a year.")))

    def test_livestream_is_no_event_that_is_over(self):
        self.assertFalse(markup_types.is_event({"BroadcastEvent"}))


def lamp(n, stars=(4.9, 312)):
    data = {"@context": "https://schema.org", "@type": "Product", "name": n, "image": f"/closed/{n.split()[0].lower()}.jpg", "offers": {"@type": "Offer", "price": 89, "priceCurrency": "EUR"},
            "aggregateRating": {"@type": "AggregateRating", "ratingValue": stars[0], "reviewCount": stars[1]}}
    return f'<html lang="en"><head><title>{n}</title><meta name="description" content="{n} from solid wood"><script type="application/ld+json">{json.dumps(data)}</script></head><body><main><h1>{n}</h1><p>€89. Rated {stars[0]} by {stars[1]} customers.</p><a href="/">Home</a></main></body></html>'


class WholeSite(unittest.TestCase):
    def test_rules_over_several_pages(self):
        author = {"@context": "https://schema.org", "@type": "Article", "headline": "Oiling oak", "author": [{"@type": "Person", "name": "Jane Miller", "url": "/team/gone"}]}
        site = SmallSite({
            "/": '<title>Home</title><main><h1>Lamps</h1><a href="/a">A</a> <a href="/b">B</a> <a href="/c">C</a> <a href="/d">D</a> <a href="/post">Post</a></main>',
            "/a": lamp("Oak Shelf"), "/b": lamp("Ash Bench"), "/c": lamp("Elm Stool"), "/d": lamp("Pine Crate", (4.1, 17)),
            "/post": f'<title>Oiling oak</title><script type="application/ld+json">{json.dumps(author)}</script><main><h1>Oiling oak</h1><p>By Jane Miller</p></main>',
        }, robots="User-agent: *\nDisallow: /closed/\n")
        try:
            found = site.audit("--no-browser")
        finally:
            site.close()
        every = {c for v in found.values() for c in v}
        for code in ("rating-same-everywhere", "markup-image-blocked", "markup-address-dead"):
            self.assertIn(code, every)

    def test_branches_small_pictures_and_dates(self):
        def branch(town, address, picture):
            data = {"@context": "https://schema.org", "@type": "BikeStore", "name": f"Example Bikes {town}", "address": address, "telephone": "+44 20 7946 0000", "image": picture, "url": "/"}
            return f'<html lang="en"><head><title>Our shop in {town}</title><script type="application/ld+json">{json.dumps(data)}</script></head><body><main><h1>{town}</h1><p>{address if isinstance(address, str) else "9 High Street, " + town}</p><a href="/">Home</a></main></body></html>'
        post = {"@context": "https://schema.org", "@type": "Article", "headline": "Oiling oak", "datePublished": "2026-03-01T08:00:00", "author": {"@type": "Person", "name": "Jane Miller"}}
        site = SmallSite({
            "/": '<title>Home</title><main><h1>Bikes</h1><a href="/north">North</a> <a href="/south">South</a> <a href="/post">Post</a></main>',
            "/north": branch("Northtown", "4 Mill Lane, Northtown", "/small.png"),
            "/south": branch("Southtown", {"@type": "PostalAddress", "streetAddress": "9 High Street", "addressLocality": "Southtown", "addressCountry": "GB"}, "/gallery"),
            "/post": f'<title>Oiling oak</title><script type="application/ld+json">{json.dumps(post)}</script><main><h1>Oiling oak</h1><p>By Jane Miller</p></main>',
            "/small.png": {"png": [150, 150, 3]}, "/gallery": "<!doctype html><html><title>Gallery</title><p>Our pictures</p></html>",
        })
        try:
            found = site.audit("--no-browser")
        finally:
            site.close()
        self.assertEqual(found["/north"].get("branch-markup-incomplete"), "warn")
        self.assertNotEqual(found["/south"].get("branch-markup-incomplete"), "warn")
        self.assertIn("branch-same-url", {c for v in found.values() for c in v})
        self.assertIn("markup-image-small", found["/north"])
        self.assertIn("markup-image-no-picture", found["/south"])
        self.assertIn("date-no-zone", found["/post"])


if __name__ == "__main__":
    unittest.main()
