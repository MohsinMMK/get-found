"""Tests for the head, robots, address and markup checks (basics.py, markup.py) and for checks that need a second look at a page. Each fault has a harmless look-alike."""
import datetime as dt
import json
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_checks import FILLER, SCRIPTS, Collect, MemorySite, page, run  # noqa: E402  (also puts scripts/ on the path)

import audit  # noqa: E402
import basics  # noqa: E402
import checks  # noqa: E402
import markup  # noqa: E402
import spam  # noqa: E402
from _common import ascii_url, bot_wall, normalize_url, parse_html  # noqa: E402
from robots import Robots  # noqa: E402

URL = "https://canalbikes.example/repairs"
PAST, SOON = (dt.date.today() - dt.timedelta(days=40)).isoformat(), (dt.date.today() + dt.timedelta(days=40)).isoformat()
TITLE = "Repairs at Canal Bikes"


def codes(body="", head="", title=TITLE, desc="What a repair costs and how long it takes.", url=URL, h1=None):
    """Every code the page checks report for one page."""
    html = page("/repairs", body, head=head, title=title, desc=desc, h1=h1).replace("{base}", "https://canalbikes.example")
    p, c = parse_html(html), Collect()
    objs, _ = p.jsonld()
    checks.page_checks(url, p, "https://canalbikes.example", " ".join((p.title or "").split()), p.meta("description") or "", [t for n, t in p.headings if n == 1], objs, p.visible_text(), c)
    return c.codes()


def ld(data):
    return f'<script type="application/ld+json">{json.dumps({"@context": "https://schema.org", **data})}</script>'


def product(**offer):
    return ld({"@type": "Product", "name": "City bike", "offers": {"@type": "Offer", "price": "900", "priceCurrency": "GBP", "availability": "https://schema.org/InStock", **offer}})


def article(**fields):
    return ld({"@type": "BlogPosting", "headline": TITLE, **fields})


def crumbs(*steps):
    return ld({"@type": "BreadcrumbList", "itemListElement": list(steps)})


STEP = {"@type": "ListItem", "position": 1, "name": "Repairs", "item": "https://canalbikes.example/repairs"}
IMG = '<img src="/a.jpg" alt="Workshop">'
PAIRS = {  # code -> (faults, look-alikes); each is the arguments for codes()
    "robots-rule-unknown": ([dict(head='<meta name="robots" content="no-index, follow">')], [dict(head='<meta name="robots" content="index, follow, max-snippet:-1, max-image-preview:large">'), dict(head=f'<meta name="robots" content="unavailable_after: Tue, 02 Jan 2035 10:00:00 GMT">')]),
    "nofollow-page": ([dict(head='<meta name="robots" content="index, nofollow">')], [dict(head='<meta name="robots" content="noindex, nofollow">'), dict(body='<a rel="nofollow" href="https://b.example/">b</a>')]),
    "unavailable-after-past": ([dict(head=f'<meta name="robots" content="unavailable_after: {PAST}">')], [dict(head=f'<meta name="robots" content="unavailable_after: {SOON}">')]),
    "nosnippet-main": ([dict(body="<article data-nosnippet>x</article>")], [dict(body="<p>Code <span data-nosnippet>4711</span></p>")]),
    "canonical-in-body": ([dict(body='<link rel="canonical" href="https://canalbikes.example/repairs">')],
                          [dict(), dict(body='<script>self.__next_f.push([1])</script><link rel="canonical" href="https://canalbikes.example/repairs">')]),
    "canonical-fragment": ([dict(head='<link rel="canonical" href="https://canalbikes.example/repairs#prices">')], [dict()]),
    "meta-refresh-redirect": ([dict(head='<meta http-equiv="refresh" content="0; url=/new-repairs">')], [dict(head='<meta http-equiv="refresh" content="300">'), dict(head='<meta http-equiv="refresh" content="60; url=/repairs">')]),
    "sneaky-redirect": ([dict(body='<script>if (document.referrer.indexOf("google") > -1) { window.location = "https://pills.example/buy"; }</script>')],
                        [dict(body='<script>track(document.referrer); function pay() { window.location = "https://pay.example/"; }</script>'),
                         dict(body='<script>if (/iPhone/.test(navigator.userAgent)) { location.href = "https://m.canalbikes.example/repairs"; }</script>')]),
    "script-redirect": ([dict(body='<script>window.location.href = "https://other.example/";</script>')], [dict(body='<script>document.querySelector("#b").onclick = () => { location.href = "https://pay.example/"; }</script>')]),
    "title-multiple": ([dict(head="<title>Second</title>")], [dict(body="<svg><title>Bike</title></svg>")]),
    "title-half-empty": ([dict(title="| Canal Bikes"), dict(title="Repairs –")], [dict(title="Repairs | Canal Bikes"), dict(title="C - and D - class repairs")]),
    "template-leftover": ([dict(title="{{ page.title }} | Canal Bikes"), dict(title="undefined | Canal Bikes"), dict(desc="Lorem ipsum dolor sit amet")], [dict(title="What an undefined noise from your bottom bracket means"), dict(title="Repairs [2027 prices]")]),
    "text-garbled": ([dict(title="CafÃ© bikes and repairs"), dict(desc="Weâ€™ll fix your bike today.")], [dict(title="Café bikes – São Paulo & Århus"), dict(desc="We’ll fix your bike “today”.")]),
    "viewport-fixed": ([], [dict()]),
    "images-no-src": ([dict(body='<img data-src="/a.jpg" alt="Workshop"><img data-src="/b.jpg" alt="Bike">')], [dict(body='<img src="/a.jpg" data-src="/a-big.jpg" loading="lazy" alt="Workshop">'), dict(body=IMG)]),
    "alt-keywords": ([dict(body='<img src="/a.jpg" alt="bike repair, cheap bikes, bike shop, best bike rental, bikes near me">')], [dict(body='<img src="/a.jpg" alt="Our tools: spoke key, chain whip, pump, cone spanners and a truing stand that came with the shop">'), dict(body='<img src="/a.jpg" alt="Logos of Audax, Brevet, Cadence, Domino, Echelon, and Fixie">')]),
    "links-hash-routes": ([dict(body='<a href="#/prices">Prices</a><a href="/#!/team">Team</a>')], [dict(body='<a href="#prices">Prices</a><a href="/faq#top">FAQ</a><a href="https://app.example/#/a">x</a><a href="https://app.example/#/b">y</a>')]),
    "links-session-id": ([dict(body='<a href="/prices?PHPSESSID=8f3a9c1d2e4b5f60">Prices</a>')], [dict(body='<a href="/prices?id=12345678">Prices</a><a href="https://b.example/?sid=8f3a9c1d2e4b">b</a>')]),
    "sd-no-context": ([dict(body='<script type="application/ld+json">{"@type": "Organization", "name": "Canal Bikes"}</script>')], [dict(body=ld({"@type": "Organization", "name": "Canal Bikes"}))]),
    "rating-out-of-range": ([dict(body="Rated 87 by 12 people" + ld({"@type": "Product", "name": "Bike", "aggregateRating": {"@type": "AggregateRating", "ratingValue": "87", "reviewCount": 12}}))],
                            [dict(body="Rated 87 by 12 people" + ld({"@type": "Product", "name": "Bike", "aggregateRating": {"@type": "AggregateRating", "ratingValue": "87", "bestRating": 100, "reviewCount": 12}}))]),
    "price-format": ([dict(body="£900" + product(price="£900"))], [dict(body="£1,299" + product(price="1,299.00")), dict(body="£900" + product())]),
    "price-currency": ([dict(body="£900" + product(priceCurrency="£")), dict(body="£900" + product(priceCurrency=None))], [dict(body="£900" + product())]),
    "price-expired": ([dict(body="£900" + product(priceValidUntil=PAST))], [dict(body="£900" + product(priceValidUntil=SOON))]),
    "breadcrumb-incomplete": ([dict(body=crumbs({**STEP, "item": None}, {**STEP, "position": 2}))], [dict(body=crumbs(STEP, {"@type": "ListItem", "position": 2, "name": "Brakes"}))]),
    "stock-not-as-shown": ([dict(body="<p>£900. Sold out.</p>" + product())], [dict(body="<p>£900. Red is sold out, blue is in stock.</p>" + product()), dict(body="<p>£900. Sold out.</p>" + product(availability="https://schema.org/OutOfStock"))]),
    "markup-not-on-page": ([dict(body="<p>" + FILLER + "</p>" + ld({"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": "Do you insure expensive carbon racing frames overseas?", "acceptedAnswer": {"@type": "Answer", "text": "Yes"}}]}))],
                           [dict(body="<h2>Do you insure expensive carbon racing frames overseas?</h2><p>" + FILLER + "</p>" + ld({"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": "Do you insure expensive carbon racing frames overseas?", "acceptedAnswer": {"@type": "Answer", "text": "Yes"}}]}))]),
    "dates-disagree": ([dict(body=article(datePublished="2026-05-03", dateModified="2025-05-03"))], [dict(body=article(datePublished="2026-05-03", dateModified="2026-05-03"))]),
    "date-not-as-shown": ([dict(body="<p>Published 3 May 2026</p>" + article(datePublished="2026-03-05"))], [dict(body="<p>Published 3 May 2026, updated June 2, 2026</p>" + article(datePublished="2026-05-03", dateModified="2026-06-02")), dict(body="<p>In 2019, on 4 March, we moved.</p>" + article(datePublished="2026-05-03"))]),
    "head-broken": ([dict(head='<div id="gtm"></div><meta name="description" content="Late">')], [dict(head='<noscript><img src="/pixel.gif"></noscript><meta name="description" content="Fine">'), dict(head='<div id="gtm"></div><meta name="robots" content="all">')]),
    "title-language": ([dict(title="Unsere Reparaturen und Preise für Ihr Fahrrad", h1="Repairs", body=f"<p>{FILLER}</p>" * 2)], [dict(title="Le Tour, Der Kommissar and other names for our bikes")]),
    "title-old-year": ([dict(title="Spring ride 2025", h1="Spring ride 2027")], [dict(title="Prices 2025 and 2026", h1="Prices 2026"), dict(title="Our 2019 tandem", h1="Our 2019 tandem, rebuilt in 2024")]),
    "main-image-lazy": ([dict(h1='Bikes</h1><img src="/i/a.jpg" alt="" loading="lazy" width="1200"><h1>And more')], [dict(h1='Bikes</h1><img src="/i/a.jpg" alt="" width="1200"><h1>And more'), dict(h1='Bikes</h1><img src="/i/a.jpg" alt="" loading="lazy" width="80"><h1>And more'), dict(body='<img src="/i/a.jpg" alt="A bike" loading="lazy" width="1200">')]),
    "image-only-in-css": ([dict(body='<div style="background-image:url(/i/city.jpg)"></div>' + ld({"@type": "Product", "name": "City", "image": "https://canalbikes.example/i/city.jpg"}))],
                          [dict(body='<div style="background-image:url(/i/city.jpg)"></div><img src="/i/city.jpg" alt="City">' + ld({"@type": "Product", "name": "City", "image": "https://canalbikes.example/i/city.jpg"})),
                           dict(body='<div style="background-image:url(/i/banner.jpg)"></div>')]),
    "back-button-hijack": ([dict(body='<script>history.pushState({}, ""); window.addEventListener("popstate", function () { location.href = "/offers"; });</script>')], [dict(body='<script>window.addEventListener("popstate", function (e) { render(e.state); }); function go(u) { history.pushState({}, "", u); }</script>')]),
    "job-expired": ([dict(body="<p>Applications closed. Thank you to everyone who applied.</p>" + ld({"@type": "JobPosting", "title": "Mechanic", "description": "d", "datePosted": "2026-01-02", "hiringOrganization": "Canal Bikes", "jobLocation": "Leeds", "validThrough": SOON}))],
                    [dict(body="<p>Applications closed.</p>" + ld({"@type": "JobPosting", "title": "Mechanic", "description": "d", "datePosted": "2026-01-02", "hiringOrganization": "Canal Bikes", "jobLocation": "Leeds", "validThrough": PAST}))]),
}


def _judged(start, hops, final, status, own):
    iss = audit.Issues()
    audit.judge_chain(start, {"hops": hops, "final": final, "status": status}, "https://www.example.com/", iss, own)
    return iss.items


class PairTests(unittest.TestCase):
    def test_faults_are_reported_and_look_alikes_are_not(self):
        for code, (faults, fine) in PAIRS.items():
            for kw in faults:
                with self.subTest(code=code, fault=str(kw)[:90]):
                    self.assertIn(code, codes(**kw))
            for kw in fine:
                with self.subTest(code=code, fine=str(kw)[:90]):
                    self.assertNotIn(code, codes(**kw))

    def test_viewport_and_loading_text(self):
        def run_on(html):
            c, p = Collect(), parse_html(html)
            basics.page_checks(URL, p, "Repairs", "", ["Repairs"], p.visible_text(), "", False, "https://canalbikes.example", c)
            return c.codes()
        self.assertIn("viewport-fixed", run_on('<html><head><meta name="viewport" content="width=1100"></head><body></body></html>'))
        self.assertIn("only-loading", run_on("<html><head></head><body><nav>Home</nav><main>Loading…</main></body></html>"))
        self.assertNotIn("only-loading", run_on("<html><head></head><body><main>Loading a cargo bike: heavy things go low.</main></body></html>"))

    def test_robots_file(self):
        for text, want in (("User-agent: *\nNoindex: /old\nSitemap: https://a.example/s.xml", ["robots-txt-noindex"]), ("User-agent: *\nDisallow: /cart\nSitemap: /sitemap.xml", ["robots-sitemap-relative"]),
                           ("# noindex: we use the meta tag\nUser-agent: *\nCrawl-delay: 5\nSitemap: https://a.example/s.xml", [])):
            c = Collect()
            basics.robots_file(text, Robots(text), c)
            self.assertEqual(c.codes(), want, text)

    def test_pages_that_say_their_links_are_paid(self):
        for paid in (["This post is sponsored by BetFast."], ["Sponsored links"], ["Shops pay us for a place in this listing."], ["Advertisement feature. Bell Bikes paid us to publish this article."]):
            self.assertTrue(spam.says_paid(paid), paid)
        for fine in (["This post is not sponsored: we paid for the bikes ourselves."], ["We never sell links."], ["Paid parking is behind the shop."], ["They paid us to repair the bikes."]):
            self.assertFalse(spam.says_paid(fine), fine)

    def test_town_pages_that_only_swap_names(self):
        words = " ".join(f"word{i}" for i in range(60))
        towns = {f"/repair-{t}": [f"Bike repair in {t}. We collect bikes in {t} and around {t}. {words} Call us from {t} or {t} East."] for t in ("leeds", "york", "hull")}
        self.assertEqual(len(spam.near_copies(towns, 0.8, 40)), 1)
        filled = {u: {"_text_parts": p, "html_bytes": 600_000} for u, p in towns.items()}
        c = Collect()
        spam.site_checks(filled, {"near_copy_page_share": 0.8, "near_copy_page_min_words": 40}, c)
        self.assertEqual(c.codes(), [], "pages filled in by script: only shared pop-ups are left in the HTML")
        spam.site_checks({u: {**p, "html_bytes": 9_000} for u, p in filled.items()}, {"near_copy_page_share": 0.8, "near_copy_page_min_words": 40}, c)
        self.assertEqual(c.codes(), ["near-copy-pages"])
        terms = [f"Clause {i}: " + " ".join(f"legal{i}x{j}" for j in range(30)) for i in range(4)]
        shop = {u: terms + [" ".join(f"{u[1:]}{i}" for i in range(20))] for u in ("/", "/ale", "/glass")}
        self.assertEqual(spam.near_copies(shop, 0.8, 40), [], "the same hidden terms on every page, the homepage included")
        other = {"/a": [words], "/b": [" ".join(f"other{i}" for i in range(60))]}
        self.assertEqual(spam.near_copies(other, 0.8, 40), [])


class SecondLookTests(unittest.TestCase):
    """Checks that ask the server again or need other pages."""

    @classmethod
    def setUpClass(cls):
        video = ld({"@type": "VideoObject", "name": "Fix a puncture", "uploadDate": "2026-05-03", "thumbnailUrl": "{base}/img/none.jpg"})
        pages = {
            "/click": page("/click", '<button>Sizes</button><div id="t"></div><script>document.querySelector("button").addEventListener("click", function () { fetch("/sizes.html").then(function (r) { return r.text(); }).then(function (t) { document.getElementById("t").innerHTML = t; }); });</script>'),
            "/sizes.html": "<html><body><p>" + " ".join(f"tyre{i} fits rim{i}" for i in range(40)) + "</p></body></html>",
            "/video": page("/video", "<p>Fix a puncture</p>" + video),
            "/pictured": page("/pictured", ld({"@type": "Organization", "name": "Canal Bikes", "logo": "{base}/img/lost-logo.png"})),
            "/lang": page("/lang", head='<link rel="alternate" hreflang="en" href="{base}/lang"><link rel="alternate" hreflang="de" href="{base}/de/lang">'),
            "/blocked-picture": page("/blocked-picture", '<img src="/widgets/shop.jpg" alt="The shop">'),
        }
        pages["/"] = page("/", "".join(f'<a href="{p}">{p}</a> ' for p in [*pages, "/de/lang"] if p != "/sizes.html"))
        cls.site, cls.tmp = MemorySite(only=pages), tempfile.mkdtemp(prefix="gf-second-")
        run(SCRIPTS / "audit.py", cls.site.base, "--quiet", "--out", Path(cls.tmp) / "a", cwd=cls.tmp)
        cls.issues = json.loads((Path(cls.tmp) / "a.json").read_text(encoding="utf-8"))["issues"]

    @classmethod
    def tearDownClass(cls):
        cls.site.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_each_is_reported_on_its_page_only(self):
        for code, path in {"text-after-click": "/click", "video-thumbnail-broken": "/video", "markup-image-broken": "/pictured", "hreflang-broken": "/lang", "images-blocked": "/blocked-picture"}.items():
            with self.subTest(code=code):
                self.assertEqual([i["url"].replace(self.site.base, "") for i in self.issues if i["code"] == code], [path])


class RefusedAndShortTests(unittest.TestCase):
    """A server that refuses the audit, short pages, counting pixels and lists of variants are not faults."""

    def test_pixels_templates_and_variant_lists(self):
        variants = "".join(f"<li>Mags Soft Low Armrest combination {i}</li>" for i in range(30))
        body = ('<h1>Mags Soft</h1><img src="/pixel?id=1" width="1" height="1" alt=""><img src="{{result.ImageUrl}}" alt="{{result.Name}}">'
                f"<p>{' '.join(f'word{i}' for i in range(160))}</p><ul>{variants}</ul>")
        codes = {i["code"] for i in self.audit({"/": page("/", '<a href="/sofa">Sofa</a>'), "/sofa": page("/sofa", body)})}
        self.assertFalse({"image-broken", "keyword-stuffing"} & codes, codes)

    def audit(self, pages, **kw):
        site, tmp = MemorySite(only=pages, **kw), tempfile.mkdtemp(prefix="gf-refused-")
        try:
            run(SCRIPTS / "audit.py", site.base, "--quiet", "--out", Path(tmp) / "a", cwd=tmp)
            return json.loads((Path(tmp) / "a.json").read_text(encoding="utf-8"))["issues"]
        finally:
            site.close()
            shutil.rmtree(tmp, ignore_errors=True)

    def test_phone_numbers_with_swapped_digits(self):
        from entity import swapped_digits
        self.assertTrue(swapped_digits("01632 960147", "+44 1632 960174"))
        for a, b in (("01632 960147", "+44 1632 960147"), ("01632 960147", "01632 960148"), ("01632 960147", "01632 960741"), ("12-21", "12-12")):
            with self.subTest(a=a, b=b):
                self.assertFalse(swapped_digits(a, b))

    def test_what_a_missing_file_with_status_200_hides(self):
        shell = page("/x", "<h1>Page not found</h1>")
        found = {i["code"]: i for i in self.audit({
            "/": page("/", '<a href="/a">All about brakes</a>', head='<meta property="og:image" content="{base}/share.png"><link rel="alternate" hreflang="en" href="{base}/"><link rel="alternate" hreflang="de" href="{base}/de/">'),
            "/a": page("/a"), "/share.png": shell})}
        self.assertIn("not a picture", found["og-image-broken"]["message"])
        self.assertIn("/de/", found["hreflang-broken"]["message"])

    def test_popups_and_steps_that_live_in_separate_files(self):
        css = ("/* .shut{display:none} */ .overlay,.menu-overlay,.shut{position:fixed;inset:0;background:#fff} .overlay[hidden],.overlay.gone,.menu-overlay:not(.open){display:none} @media print{.overlay{display:none}}"
               "#thin-modal{position:fixed;bottom:0;left:0;right:0} .ghost{color:#fff;background:#fff}")
        js = "document.getElementById('more').addEventListener('click', () => fetch('/rest').then(r => r.text()).then(t => { box.innerHTML = t }))"
        link = '<link rel="stylesheet" href="/site.css">'
        ask = "<p>Join our newsletter first and read on after that</p>"
        pages = {"/": page("/", "".join(f'<a href="/{x}">All about {x}</a> ' for x in ("popup", "menu", "thin", "ghost", "steps", "closed", "gone", "filter")) + "Ring 01 234 5678"),
                 "/popup": page("/popup", f'<div class="overlay" role="dialog">{ask}</div>', head=link), "/menu": page("/menu", f'<div class="menu-overlay">{ask}</div>', head=link),
                 "/thin": page("/thin", f'<div id="thin-modal" role="dialog">{ask}</div>', head=link), "/closed": page("/closed", f'<div class="overlay" aria-hidden="true">{ask}</div>', head=link),
                 "/gone": page("/gone", f'<div class="overlay gone" role="dialog">{ask}</div>', head=link),
                 "/filter": page("/filter", f'<div aria-hidden="true"><div class="overlay" role="dialog">{ask}</div></div>', head=link),
                 "/ghost": page("/ghost", '<p class="ghost">' + "cheap bikes near me " * 5 + "</p>", head=link),
                 "/steps": page("/steps", '<div id="box"></div><button id="more">Show the rest</button><script src="/more.js" defer></script>'),
                 "/site.css": css, "/more.js": js, "/rest": "<ol><li>" + " ".join(f"step{i}word" for i in range(60)) + "</li></ol>"}
        found = {(i["code"], (i.get("url") or "").rsplit("/", 1)[-1]) for i in self.audit(pages) if i["code"] != "full-screen-popup" or i["severity"] != "info"}  # info: seen in a browser
        self.assertEqual({u for c, u in found if c == "full-screen-popup"}, {"popup"})  # and not /filter: the box around it is aria-hidden
        self.assertEqual({u for c, u in found if c == "hidden-text"}, {"ghost"})
        self.assertEqual({u for c, u in found if c == "text-after-click"}, {"steps"})

    def test_text_that_only_looks_hidden(self):
        """Buttons that inherit both colours, and boxes at size 0 whose children set their own size, are normal design."""
        words = "saddles bags grips bar tapes pumps lights locks racks bells baskets mirrors gloves"
        css = (".plain{color:inherit;background-color:inherit} .btn{display:block;font-size:0} .btn .label{font-size:1rem} .ghost{color:#fff;background:#fff} "
               ".ghost a{color:#111} .tiny{font-size:0!important}")
        for html, hidden in ((f'<button class="plain">{words}</button>', False), (f'<a class="btn"><span class="label">{words}</span></a>', False),
                             (f'<div class="btn" ><span style="font-size: 14px">{words}</span></div>', False), (f'<div class="ghost"><a href="/x">{words}</a></div>', False),
                             (f'<div class="btn"><span>{words}</span></div>', True), (f'<div class="ghost"><p>{words}</p></div>', True), (f'<div class="btn"><span class="tiny">{words}</span></div>', True)):
            for where, p in (("file", parse_html(f"<body>{html}</body>", [css])), ("style block", parse_html(f"<style>{css}</style><body>{html}</body>"))):
                if hidden and where == "file" and "ghost" not in html:
                    continue  # from files only the colour trick is read
                with self.subTest(html[:60], where=where):
                    self.assertEqual(bool(p.hidden_text), hidden)

    def test_files_that_are_too_big_or_never_came(self):
        big = '<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + "<url><loc>{base}/a</loc></url>" * 40 + "</urlset>"
        site, c = MemorySite(only={"/": page("/")}, sitemap=big), Collect()
        try:
            audit.parse_sitemap(site.base + "/sitemap.xml", c, {"sitemap_max_bytes": 500, "sitemap_max_urls": 50000})
        finally:
            site.close()
        self.assertEqual(c.codes(), ["sitemap-too-large"])
        site, c = MemorySite(only={"/": page("/")}, sitemap="<urlset><url><loc>#</loc></url><url><loc>https://a.example/b</loc></url></urlset>"), Collect()
        try:
            self.assertEqual(list(audit.parse_sitemap(site.base + "/sitemap.xml", c, {"sitemap_max_bytes": 5000, "sitemap_max_urls": 50000})[0]), ["https://a.example/b"])
        finally:
            site.close()
        self.assertEqual(c.codes(), ["sitemap-loc-not-full"])

    def test_two_pages_that_are_alike_by_accident(self):
        shared = " ".join(f"notice{i}" for i in range(90))
        # twelve words of their own per page: too many to be a swapped name
        own = lambda n: " ".join(f"{n}{i}" for i in range(12))
        for names, want in ((("oak", "elm"), "info"), (("oak", "elm", "ash"), "warn")):
            c = Collect()
            spam.site_checks({f"https://a.example/{n}": {"_text_parts": [shared, own(n)]} for n in names}, {"near_copy_page_share": 0.6, "near_copy_page_min_words": 60}, c)
            self.assertEqual([(sev, code) for sev, code, _, _ in c.rows], [(want, "near-copy-pages")])

    def test_country_folders_and_topics_named_like_leftovers(self):
        root = "https://www.a.example/"
        hop = lambda url, to, status=301: {"url": url, "status": status, "location": to}
        for name, chain in (("underscore", [hop("http://a.example/", root), hop(root, root + "en_ES", 302)]),
                            ("folder first, host after", [hop("http://a.example/", "https://a.example/"), hop("https://a.example/", "https://a.example/fr-fr/"), hop("https://a.example/fr-fr/", root + "fr-fr/")])):
            with self.subTest(name):
                c = Collect()
                audit.judge_chain("http://a.example/", {"hops": chain, "final": chain[-1]["location"], "status": 200}, root, c)
                self.assertNotIn("redirect-wrong-target", c.codes())
                self.assertNotIn("redirect-temporary", c.codes())
        title = "Lorem Ipsum Generator | Canal Bikes"
        self.assertNotIn("template-leftover", codes(title=title, h1=title, url="https://canalbikes.example/lorem-ipsum-generator"))
        self.assertIn("template-leftover", codes(title="Lorem ipsum | Canal Bikes"))

    def test_blocks_that_only_list_places(self):
        towns = "Bike repair Amberwick, " + ", ".join(f"Town{i} Hill" for i in range(25)) + "."
        self.assertEqual(spam.place_list(["We come to you.", towns], "Areas we cover")[0], 26)
        for parts, about in ((["Our colours", towns], "Paints"), (["Amberwick, Ashcombe Leigh and Birkenholt."], "Areas we cover"),
                             (["We cover " + ", ".join(f"a very long part number {i} of the text" for i in range(25))], "Areas")):
            with self.subTest(parts[-1][:40]):
                self.assertIsNone(spam.place_list(parts, about))

    def test_old_pages_sent_to_the_homepage_and_hidden_noindex(self):
        site = MemorySite(only={"/": page("/", '<a href="/old-bike">The old bike</a> <a href="/en">English</a> <a href="/widgets/a">Widget</a> Ring 01 234 5678'), "/widgets/a": page("/widgets/a", head='<meta name="robots" content="noindex">')},
                          answers={"/old-bike": [(301, {"Location": "/"})], "/en": [(301, {"Location": "/"})]},
                          sitemap='<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{base}/</loc><lastmod>2026-05-14T09:15:00</lastmod></url></urlset>')
        tmp = tempfile.mkdtemp(prefix="gf-home-")
        try:
            run(SCRIPTS / "audit.py", site.base, "--quiet", "--ignore-robots", "--out", Path(tmp) / "a", cwd=tmp)
            found = {i["code"]: i for i in json.loads((Path(tmp) / "a.json").read_text(encoding="utf-8"))["issues"]}
        finally:
            site.close()
            shutil.rmtree(tmp, ignore_errors=True)
        self.assertIn("/old-bike", found["redirect-to-home"]["message"])
        self.assertNotIn("/en", found["redirect-to-home"]["message"])
        self.assertIn("/widgets/a", found["noindex-unreadable"]["message"])
        self.assertIn("time zone", found["sitemap-bad-lastmod"]["message"])

    def test_a_page_of_the_bot_protection_is_not_the_site(self):
        wall = '<html><head><title>Radware Page</title><meta name="description" content="Loader page."></head><body><script>go()</script></body></html>'
        found = {i["code"] for i in self.audit({"/": wall, "/a": wall})}
        self.assertIn("bot-wall", found)
        self.assertFalse({"org-missing", "h1-missing", "og-image-missing", "no-canonical", "duplicate-title"} & found, found)
        for title, body, want in (("Just a moment...", "", True), ("Access denied", "", True), ("", "<script>window._cf_chl_opt = {}</script>", True),
                                  ("Canal Bikes", "<script src='/_Incapsula_Resource?x'></script><p>" + "word " * 60 + "</p>", False),
                                  ("Access denied: what the 403 error means", "<p>word</p>", False)):
            html = f"<html><head><title>{title}</title></head><body>{body}</body></html>"
            with self.subTest(title=title):
                self.assertEqual(bool(bot_wall(html, parse_html(html))), want)

    def test_where_the_www_and_http_addresses_lead(self):
        root = "https://www.a.example/"
        hop = lambda url, to, status=301: {"url": url, "status": status, "location": to}
        for name, chain, want in (
                ("country folder", [hop("http://www.a.example/", root), hop(root, root + "gb", 302)], []),
                ("country folder at once", [hop("http://www.a.example/", root + "en-gb/", 302)], []),
                ("temporary", [hop("http://www.a.example/", root, 302)], ["redirect-temporary"]),
                ("elsewhere", [hop("http://www.a.example/", "https://www.a.example/shop")], ["redirect-wrong-target"]),
                ("none", [], ["http-not-redirected"])):
            with self.subTest(name):
                c = Collect()
                audit.judge_chain("http://www.a.example/", {"hops": chain, "final": chain[-1]["location"] if chain else "http://www.a.example/", "status": 200}, root, c)
                self.assertEqual(c.codes(), want)
        c = Collect()
        audit.judge_chain("http://www.a.example/", {"hops": [], "final": "http://www.a.example/", "status": 200, "wall": True}, root, c)
        self.assertEqual(c.codes(), [])

        for error, want in (("URLError: <urlopen error [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: certificate has expired>", "certificate-invalid"), ("TimeoutError: timed out", "redirect-no-answer")):
            c = Collect()
            audit.judge_chain("http://a.example/", {"hops": [hop("http://a.example/", "https://a.example/")], "final": "https://a.example/", "error": error}, root, c)
            self.assertEqual(c.codes(), [want])

    def test_broken_addresses_never_stop_an_audit(self):
        bad = ["http://[instagram-feed%20feed=1]", "http://[shop", "https://a]b/", "http://https://a.example/x", "https://", "https:///x", "//[x]/y", "http://a.example:port/", "http://\u2100.example/", "{{ url }}", "mailto:", "tel:", "javascript:", "\x00", "http://%zz/", "https://<?php echo $u ?>/"]
        esc = [b.replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;") for b in bad]
        body = "".join(f'<a href="{b}">Link number {i}</a><img src="{b}" srcset="{b} 2x" alt="x"><iframe src="{b}"></iframe><script src="{b}"></script><form action="{b}"><button>go</button></form><a data-href="{b}" onclick="location.href=\'{b}\'">t</a>'
                       for i, b in enumerate(esc))
        head = "".join(f'<link rel="canonical" href="{b}"><link rel="alternate" hreflang="de" href="{b}"><link rel="icon" href="{b}"><link rel="stylesheet" href="{b}"><meta property="og:image" content="{b}"><meta property="og:url" content="{b}"><meta http-equiv="refresh" content="0; url={b}">' for b in esc)
        marks = "".join(ld({"@type": "Organization", "name": "A", "url": b, "logo": b, "image": [b], "sameAs": [b, 5, None]}) for b in bad)
        pages = {"/": page("/", '<a href="/b">All about brakes</a>'), "/b": page("/b", body + marks, head=head)}
        for i, b in enumerate(esc):  # one at a time too: the first of a kind often hides the others
            pages[f"/c{i}"] = page(f"/c{i}", f'<a href="{b}">Read about it</a>' + ld({"@type": "Product", "name": "B", "url": bad[i], "image": bad[i]}), head=f'<link rel="alternate" hreflang="de" href="{b}"><meta property="og:image" content="{b}">')
        pages["/"] = page("/", "".join(f'<a href="{p}">All about {p}</a>' for p in pages if p != "/"))
        found = self.audit(pages)
        self.assertNotIn("page-not-checked", {i["code"] for i in found}, [i["message"] for i in found if i["code"] == "page-not-checked"])
        wrong = {(i.get("url") or "").rsplit("/", 1)[-1] for i in found if i["code"] == "links-bad-address"}
        self.assertLessEqual({"b", "c0", "c1", "c2", "c3", "c4", "c5"}, wrong)
        self.assertNotIn("", wrong)

    def test_no_alarm_for_what_visitors_never_get(self):
        """Findings an independent check of 14 real sites called wrong."""
        pages = {"/": page("/", '<a href="/home">Home</a><a href="/old">Old</a><a href="https://www.instagram.com/canalbikes/">Instagram</a><img src="/img/photo.png" alt="A bike"><img src="/img/huge.png" alt="A boat">'
                           '<div itemscope itemtype="https://schema.org/Organization"><a itemprop="url" href="/">Canal Bikes</a></div>', title="Bikes on the canal, repaired and rented", canonical="/home"),
                 "/home": page("/home", title="Bikes on the canal, repaired and rented"),
                 "/include/topbar": "<div><p>Version 9 is out</p></div>", "/lost": page("/lost")}
        pages["/home"] = pages["/"]
        site, tmp = MemorySite(only=pages), tempfile.mkdtemp(prefix="gf-quiet-")
        handler, plain = site.httpd.RequestHandlerClass, site.httpd.RequestHandlerClass.do_GET

        def answer(self):
            if self.path.startswith("/img/"):
                small = "photo" in self.path and "webp" in self.headers.get("Accept", "")
                return self.send(200, b"" if self.command == "HEAD" else b"x", "image/webp" if small else "image/png", Content_Length=90_000 if small else 3_000_000)
            if self.path == "/lost":
                return self.send(404, b"gone")
            return plain(self)
        handler.do_GET = handler.do_HEAD = answer
        try:
            run(SCRIPTS / "audit.py", site.base, "--quiet", "--out", Path(tmp) / "a", cwd=tmp)
            found = json.loads((Path(tmp) / "a.json").read_text(encoding="utf-8"))["issues"]
        finally:
            site.close()
            shutil.rmtree(tmp, ignore_errors=True)
        where = lambda code: [(i.get("url") or "").replace(site.base, "") for i in found if i["code"] == code]
        self.assertEqual([i["message"].split("/img/")[1][:8] for i in found if i["code"] == "image-heavy"], ["huge.png"])
        self.assertEqual(where("duplicate-title") + where("duplicate-description"), [], "both addresses have one canonical")
        self.assertEqual((where("sitemap-not-a-page"), where("title-missing"), where("viewport-missing")), (["/include/topbar"], [], []))
        self.assertEqual((where("org-missing"), len(where("org-microdata"))), ([], 1))
        self.assertEqual((where("sitemap-non-200"), where("http-404")), (["/lost"], ["/old"]), "one fault, one line")
        self.assertEqual((len(where("profiles-undeclared")), where("sameas-missing")), (1, []))

    def test_the_name_of_the_business_is_no_keyword(self):
        names = " ".join(f"Hartmann Weiss {n} joined the board in {1980 + i}." for i, n in enumerate("Anna Berta Carl Dora Emil Fritz Greta Hans Ida Jonas Klara Ludwig".split()))
        self.assertIn("keyword-stuffing", codes(f"<p>{names}</p>"))
        self.assertNotIn("keyword-stuffing", codes(f"<p>{names}</p>", url="https://www.hartmann-weiss.com/board"))
        cheap = names.replace("Hartmann Weiss", "cheap bikes")
        self.assertIn("keyword-stuffing", codes(f"<p>{cheap}</p>", url="https://www.cheap-bikes.com/board"), "a domain made of keywords is no excuse")

    def test_empty_answers_and_pieces_of_html(self):
        pages = {"/": page("/", '<a href="/blank">Blank</a><a href="/piece">Piece</a><a href="/hiccup">Prices</a>'), "/blank": "", "/piece": "<div>Only a part</div>", "/hiccup": page("/hiccup")}
        maps = '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{base}/</loc></url><url><loc>{base}/hiccup</loc></url></urlset>'
        site, tmp, asked = MemorySite(only=pages, sitemap=maps), tempfile.mkdtemp(prefix="gf-empty-"), []
        plain = site.httpd.RequestHandlerClass.do_GET

        def answer(self):
            if self.path == "/hiccup":
                asked.append(1)
                if len(asked) == 1:
                    return self.send(200, b"")
            return plain(self)
        site.httpd.RequestHandlerClass.do_GET = answer
        try:
            run(SCRIPTS / "audit.py", site.base, "--quiet", "--out", Path(tmp) / "a", cwd=tmp)
            d = json.loads((Path(tmp) / "a.json").read_text(encoding="utf-8"))
        finally:
            site.close()
            shutil.rmtree(tmp, ignore_errors=True)
        where = lambda code: [(i.get("url") or "").replace(site.base, "") for i in d["issues"] if i["code"] == code]
        self.assertEqual((where("empty-answer"), len(where("linked-not-a-page"))), (["/blank"], 1))
        self.assertEqual([p.get("title") for p in d["pages"] if p["url"].endswith("/hiccup")], ["Hiccup at Canal Bikes"])

    def small(self, pages, *flags, answers=None):
        site, tmp = MemorySite(only=pages, answers=answers), tempfile.mkdtemp(prefix="gf-small-")
        try:
            run(SCRIPTS / "audit.py", site.base, "--quiet", *flags, "--out", Path(tmp) / "a", cwd=tmp)
            return json.loads((Path(tmp) / "a.json").read_text(encoding="utf-8"))
        finally:
            site.close()
            shutil.rmtree(tmp, ignore_errors=True)

    def test_what_a_closed_menu_says_is_not_page_text(self):
        menu = '<header><div style="opacity:0">' + "Hidden menu words " * 5 + '</div><button>Menu</button></header>'
        self.assertNotIn("Hidden menu", " ".join(parse_html(f"<html><body>{menu}<main><p>Bikes for hire</p></main></body></html>").hidden_text))
        shown = parse_html('<html><body><main><p style="opacity:0">cheap bikes cheap bikes cheap bikes cheap bikes</p></main></body></html>')
        self.assertTrue(shown.hidden_text)

    def test_a_preview_picture_refused_to_the_audit_is_not_broken(self):
        d = self.small({"/": page("/", head='<meta property="og:image" content="{base}/pic.png">')}, answers={"/pic.png": [(403, {})]})
        got = {i["code"]: i["severity"] for i in d["issues"]}
        self.assertEqual(got.get("og-image-refused"), "info")
        self.assertNotIn("og-image-broken", got)

    def test_closed_pages_matter_when_they_sell(self):
        for path, warned in (("/widgets/pricing", True), ("/widgets/print", False)):
            d = self.small({"/": page("/", f'<a href="{path}">Look here</a>')})
            got = [i["code"] for i in d["issues"] if i["code"] in ("blocked-linked-page", "robots-disallowed-linked")]
            self.assertEqual(got, ["blocked-linked-page"] if warned else ["robots-disallowed-linked"], path)

    def test_names_that_describe_and_brands_said_twice(self):
        name = "The Alder programming language"
        for title, code, expected in ((name, "title-brand-only", False), ("Give to Kind and see that no kind act is lost | Kind", "title-stuffed", False),
                                      ("Bikes, cheap bikes and more bikes | Kind", "title-stuffed", True)):
            html = page("/", title=title).replace("<head>", f'<head><meta property="og:site_name" content="{name if title == name else "Kind"}">')
            site, tmp = MemorySite(only={"/": html}), tempfile.mkdtemp(prefix="gf-title-")
            try:
                run(SCRIPTS / "audit.py", site.base, "--quiet", "--out", Path(tmp) / "a", cwd=tmp)
                d = json.loads((Path(tmp) / "a.json").read_text(encoding="utf-8"))
            finally:
                site.close()
                shutil.rmtree(tmp, ignore_errors=True)
            self.assertEqual(code in [i["code"] for i in d["issues"]], expected, title)

    def test_a_site_that_refuses_the_audit_passes_nothing(self):
        for hang_up in (True, False):
            site, tmp = MemorySite(only={"/": page("/")}), tempfile.mkdtemp(prefix="gf-refused-")

            def answer(self):
                return self.connection.close() if hang_up else self.send(403, b"<html><body>Forbidden</body></html>")
            site.httpd.RequestHandlerClass.do_GET = answer
            try:
                run(SCRIPTS / "audit.py", site.base, "--quiet", "--out", Path(tmp) / "a", cwd=tmp)
                d = json.loads((Path(tmp) / "a.json").read_text(encoding="utf-8"))
            finally:
                site.close()
                shutil.rmtree(tmp, ignore_errors=True)
            self.assertIn("audit-refused", [i["code"] for i in d["issues"]])
            self.assertTrue(d["partial"])
            self.assertEqual({v["status"] for k, v in d["items"].items() if k in ("titles", "preview-images", "structured-data")}, {"not checked"})

    def test_what_counts_as_a_silent_server(self):
        for said, silent in (("TimeoutError: The read operation timed out", True), ("timeout: timed out", True), ("URLError: <urlopen error _ssl.c:989: The handshake operation timed out>", True),
                             ("URLError: <urlopen error timed out>", False), ("URLError: <urlopen error [Errno 61] Connection refused>", False)):
            self.assertEqual(bool(audit.SILENT.search(said)), silent, said)

    def test_time_is_up_says_so_and_blames_nobody(self):
        pages = {"/": page("/", "".join(f'<a href="/p{i}">Page {i}</a>' for i in range(30))), **{f"/p{i}": page(f"/p{i}") for i in range(30)}}
        site, tmp = MemorySite(only=pages), tempfile.mkdtemp(prefix="gf-slow-")
        plain = site.httpd.RequestHandlerClass.do_GET

        def answer(self):
            time.sleep(0.25)
            return plain(self)
        site.httpd.RequestHandlerClass.do_GET = answer
        try:
            t0 = time.time()
            run(SCRIPTS / "audit.py", site.base, "--quiet", "--max-seconds", "3", "--out", Path(tmp) / "a", cwd=tmp)
            took = time.time() - t0
            d = json.loads((Path(tmp) / "a.json").read_text(encoding="utf-8"))
        finally:
            site.close()
            shutil.rmtree(tmp, ignore_errors=True)
        self.assertLess(took, 8)
        self.assertTrue(d["truncated"])
        found = [i["code"] for i in d["issues"]]
        self.assertIn("audit-cut-short", found)
        self.assertFalse({"fetch-failed", "image-broken", "og-image-broken", "http-404", "sitemap-unreachable"} & set(found), found)
        self.assertFalse([i for i in d["issues"] if "time was up" in i["message"]])

    def test_dead_sitemap_files_leave_room_for_the_good_ones(self):
        maps = '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap><loc>{base}/good.xml</loc></sitemap></sitemapindex>'
        site = MemorySite(only={"/": page("/")}, sitemap=maps)
        plain = site.httpd.RequestHandlerClass.do_GET

        def answer(self):
            if self.path == "/good.xml":
                return self.send(200, f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{site.base}/</loc></url></urlset>'.encode(), "application/xml")
            return plain(self)
        site.httpd.RequestHandlerClass.do_GET = answer
        th = {**json.loads((SCRIPTS.parent / "references" / "thresholds.json").read_text(encoding="utf-8")), "sitemap_max_files": 4}
        try:
            found, left = audit.read_sitemaps([f"{site.base}/dead{i}.xml" for i in range(4)] + [site.base + "/sitemap.xml"], audit.Issues(), th)
        finally:
            site.close()
        self.assertEqual((list(found), left), ([site.base + "/"], []))

    def test_script_links_and_titles_with_a_domain(self):
        self.assertEqual(checks.unmasked("L3JldGFpbGVycy8="), "/retailers/")
        self.assertEqual(checks.unmasked("aHR0cHM6Ly9leGFtcGxlLmNvbS9wcmVzcy8="), "https://example.com/press/")
        self.assertEqual((checks.unmasked("/retailers/"), checks.unmasked("Leopards")), ("/retailers/", "Leopards"))
        text = "The table is made from oak and comes with four chairs. " * 12
        self.assertFalse(checks.title_language("LoCa - Shop at NorthHome.example", text))
        self.assertTrue(checks.title_language("Der Tisch ist aus Eiche und nicht aus Buche", text))

    def test_default_ports_are_no_part_of_an_address(self):
        for given, wanted in (("https://a.example:443/x", "https://a.example/x"), ("http://a.example:80", "http://a.example/"), ("https://a.example:8443/", "https://a.example:8443/"),
                              ("http://a.example:443/", "http://a.example:443/"), ("https://a.example/b:443/c", "https://a.example/b:443/c")):
            self.assertEqual(normalize_url(given), wanted)

    def test_homes_that_are_elsewhere(self):
        judge = lambda start, hops, final, status=200, own="": [i["code"] for i in _judged(start, hops, final, status, own)]  # noqa: E731
        hop = lambda a, b: {"url": a, "status": 301, "location": b}  # noqa: E731
        root, page_ = "https://www.example.com/", "https://www.example.com/en/index.html"
        self.assertEqual(judge("http://example.com/", [hop("http://example.com/", root), hop(root, page_)], page_, own=page_), [])  # the second hop is the homepage's own
        self.assertEqual(judge("http://example.com/", [hop("http://example.com/", page_)], page_), ["redirect-wrong-target"])
        self.assertEqual(judge("http://example.com/", [hop("http://example.com/", "http://www.example.com/")], "http://www.example.com/", 403), [])
        self.assertEqual(judge("http://example.com/", [], "http://example.com/"), ["http-not-redirected"])

    def test_an_address_that_moved_for_good_is_followed(self):
        new = MemorySite(only={"/": page("/", title="Bikes on the canal, repaired and rented")})
        old, tmp = MemorySite(only={"/": page("/")}), tempfile.mkdtemp(prefix="gf-moved-")
        there = new.base.replace("127.0.0.1", "localhost") + "/"
        old.httpd.RequestHandlerClass.do_GET = lambda self: self.send(301, Location=there)
        try:
            run(SCRIPTS / "audit.py", old.base, "--quiet", "--out", Path(tmp) / "a", cwd=tmp)
            d = json.loads((Path(tmp) / "a.json").read_text(encoding="utf-8"))
        finally:
            old.close(), new.close()
            shutil.rmtree(tmp, ignore_errors=True)
        self.assertEqual((d["site"], d["requested_site"]), (there, old.base))
        self.assertEqual([i["severity"] for i in d["issues"] if i["code"] == "site-moved"], ["info"])

    def test_many_broken_sitemaps_are_one_finding(self):
        site, tmp = MemorySite(only={"/": page("/")}), tempfile.mkdtemp(prefix="gf-maps-")
        plain = site.httpd.RequestHandlerClass.do_GET

        def answer(self):
            if self.path == "/robots.txt":
                return self.send(200, "".join(f"Sitemap: {site.base}/products.xml?part={i}&amp;lang=en\n" for i in range(5)).encode(), "text/plain")
            return self.send(500, b"no") if self.path.startswith("/products") else plain(self)
        site.httpd.RequestHandlerClass.do_GET = answer
        try:
            run(SCRIPTS / "audit.py", site.base, "--quiet", "--out", Path(tmp) / "a", cwd=tmp)
            found = [i["message"] for i in json.loads((Path(tmp) / "a.json").read_text(encoding="utf-8"))["issues"] if i["code"] == "sitemap-unreachable"]
        finally:
            site.close()
            shutil.rmtree(tmp, ignore_errors=True)
        self.assertEqual(len(found), 1)
        self.assertIn("5 sitemap files", found[0])
        self.assertIn("plain &", found[0])

    def test_lists_galleries_and_languages(self):
        story = lambda n: f'<a href="/s{n}">The story about boat number {n}</a> '
        shots = "".join(f'<div style="background-image:url(/i/{x}.jpg)"><p>{x} on the canal</p></div>' for x in ("dawn", "snow", "storm"))
        de = '<link rel="alternate" hreflang="de" href="{base}/de"><link rel="alternate" hreflang="en" href="{base}/">'
        pages = {"/": page("/", '<a href="/list">All stories</a><a href="/pics">Pictures</a><a href="/fine">Fine pictures</a><a href="/de">Deutsch</a>', head=de),
                 "/list": page("/list", story(1) + '<a href="/list?page=2">Older stories</a>'),
                 "/s1": page("/s1"), "/s2": page("/s2"), "/de": page("/de", head=de),
                 "/pics": page("/pics", shots), "/fine": page("/fine", shots + '<img src="/a.jpg" alt="a boat"><img src="/b.jpg" alt="a lock">')}
        second = page("/list", story(2))  # names /list as its canonical
        site, tmp = MemorySite(only=pages), tempfile.mkdtemp(prefix="gf-lists-")
        handler, plain = site.httpd.RequestHandlerClass, site.httpd.RequestHandlerClass.do_GET

        def answer(self):
            if self.path == "/list?page=2":
                return self.send(200, second.replace("{base}", site.base).encode())
            if self.path == "/" and self.headers.get("Accept-Language", "").startswith("de"):
                return self.send(302, Location=site.base + "/de")
            return plain(self)
        handler.do_GET = answer
        try:
            run(SCRIPTS / "audit.py", site.base, "--quiet", "--out", Path(tmp) / "a", cwd=tmp)
            found = json.loads((Path(tmp) / "a.json").read_text(encoding="utf-8"))["issues"]
        finally:
            site.close()
            shutil.rmtree(tmp, ignore_errors=True)
        where = lambda code: {(i.get("url") or "").replace(site.base, "") for i in found if i["code"] == code}
        self.assertEqual(where("canonical-to-first-page"), {"/list?page=2"})
        self.assertEqual(where("orphan-page"), set(), "/s2 is linked from the second page of the list")
        self.assertEqual(where("language-redirect"), {"/"})
        self.assertEqual(where("image-only-in-css"), {"/pics"})

    def test_a_page_the_audit_stumbles_over_costs_that_page_only(self):
        old, audit.audit_page = audit.audit_page, lambda *a: {}["x"]
        try:
            res = audit.one_page("https://a.example/b", "https://a.example/", {}, {})
        finally:
            audit.audit_page = old
        self.assertEqual([i["code"] for i in res["issues"]], ["page-not-checked"])
        self.assertIn("fault of the audit", res["issues"][0]["message"])

    def test_addresses_with_other_letters(self):
        self.assertEqual(ascii_url("https://a.example/img/© Beth 1.jpg?q=ø&x=%20"), "https://a.example/img/%C2%A9%20Beth%201.jpg?q=%C3%B8&x=%20")
        self.assertEqual(ascii_url("https://bücher.example/a?b=c#d"), "https://xn--bcher-kva.example/a?b=c#d")

    def test_refused_sitemap_is_not_checked(self):
        found = {i["code"]: i["severity"] for i in self.audit({"/": page("/", "<p>Hello</p>")}, answers={"/sitemap.xml": [(403, {})] * 6})}
        self.assertEqual(found.get("sitemap-not-checked"), "warn")
        self.assertFalse({"sitemap-unreachable", "sitemap-missing"} & set(found), found)

    def test_short_page_with_a_heading_is_not_script_rendered(self):
        three = "<script>1</script>" * 4
        short = f"<html><head><title>Breakfast with us</title></head><body><h1>Breakfast with us</h1><p>Tell us which city.</p>{three}</body></html>"
        empty = f'<html><head><title>App</title></head><body><div id="root"></div>{three}</body></html>'
        found = self.audit({"/": page("/", '<a href="/short">a</a> <a href="/empty">b</a>'), "/short": short, "/empty": empty})
        self.assertEqual([i["url"].rsplit("/", 1)[1] for i in found if i["code"] == "client-rendered"], ["empty"])


class ScriptReadingTests(unittest.TestCase):
    def test_addresses_loaded_on_a_click(self):
        self.assertEqual(checks.loads_on_click(['b.addEventListener("click", function () { fetch("/more.html").then(r => r.text()).then(t => { box.innerHTML = t }) })']), ["/more.html"])
        self.assertEqual(checks.loads_on_click(['fetch("/menu.json").then(show)']), [])

    def test_changing_video_thumbnails(self):
        a = markup.thumbnails([{"@type": "VideoObject", "thumbnailUrl": "https://a.example/t.jpg?x=1"}], URL)
        self.assertEqual(a, {"https://a.example/t.jpg?x=1"})

    def test_no_pattern_is_slow_on_long_lines(self):
        t0 = time.time()
        for s in ("a" * 60000, "{{" * 20000, "location = " * 8000, "Published " * 8000, "<% " * 20000):
            basics.LEFTOVER.search(s), basics.GARBLED.search(s), basics.client_redirect([s], URL), markup.shown_dates(s, [])
        self.assertLess(time.time() - t0, 4)


if __name__ == "__main__":
    unittest.main()
