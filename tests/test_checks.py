"""Tests for the documentation-based audit checks, content.py, speed.py and never-do.md. No internet needed:
a small in-memory site holds one fault per page, plus clean pages that only look faulty."""
import hashlib
import http.server
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_get_found import SCRIPTS, run  # noqa: E402

import _common  # noqa: E402
import checks  # noqa: E402
import content  # noqa: E402
import entity  # noqa: E402
import speed  # noqa: E402
import spam  # noqa: E402
from _common import covers_screen, parse_html  # noqa: E402

FILLER = ("We repair and rent bicycles from a small workshop beside the canal. Every bike is checked by hand before it leaves, "
          "with new cables, clean gears and tyres pumped to the right pressure. Bring yours in the morning and most jobs are done by "
          "five. If a part has to be ordered we call first, tell you the price and wait for a yes before any work starts. ")


class Collect:
    """Stands in for the audit's list of issues."""

    def __init__(self):
        self.rows, self.notes = [], {}

    def add(self, item, severity, code, message, url=None):
        self.rows.append((severity, code, message, url))

    def codes(self, *severities):
        return sorted({c for s, c, _, _ in self.rows if not severities or s in severities})


def page(path, body="", head="", title=None, desc=None, h1=None, canonical=None):
    name = title if title is not None else f"{path.strip('/').replace('/', ' ').replace('-', ' ').title() or 'Canal Bikes: repairs and rentals'} at Canal Bikes"
    unique = " ".join(hashlib.md5(f"{path}{i}".encode()).hexdigest()[:7] for i in range(30))
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f'<title>{name}</title><meta name="description" content="{desc if desc is not None else "How " + name + " works, what it costs and when to come by."}">'
            f'<link rel="canonical" href="{{base}}{canonical or path}">{head}</head><body><header><nav><a href="/">Home</a></nav></header>'
            f'<main><h1>{h1 or name}</h1><p>{unique} {FILLER}</p>{body}</main></body></html>')


def ld(data):
    data = {"@context": "https://schema.org", **data} if isinstance(data, dict) else data
    return f'<script type="application/ld+json">{json.dumps(data)}</script>'


POPUP = '<div style="position:fixed;inset:0;z-index:99">{}</div>'
FAULTS = {  # path -> (page, code the audit must report for it)
    "/noindexed": (page("/noindexed", head='<meta name="robots" content="noindex">'), "noindex-linked-page"),
    "/gone": (page("/gone").replace(FILLER, "").replace(" at Canal Bikes</h1>", "</h1>").split("<main>")[0] + "<main><h1>Page not found</h1><p>Sorry about that.</p></main></body></html>", "soft-404-page"),
    "/to-home": (page("/to-home", canonical="/"), "canonical-to-homepage"),
    "/to-other": (page("/to-other", canonical="/noindexed"), "canonical-bad-target"),
    "/keywords": (page("/keywords", desc="bike repair, bike shop, cheap bikes, bike rental, bikes near me, best bikes"), "description-keywords"),
    "/onclick": (page("/onclick", '<p><span onclick="location.href=\'/prices\'">See our prices</span></p>'), "links-not-crawlable"),
    "/price": (page("/price", "<p>City bike: £480</p>" + ld({"@type": "Product", "name": "City bike", "offers": {"@type": "Offer", "price": "380", "priceCurrency": "GBP"}})), "price-not-on-page"),
    "/stars": (page("/stars", "<p>City bike: £480</p>" + ld({"@type": "Product", "name": "City bike", "aggregateRating": {"@type": "AggregateRating", "ratingValue": 4.9, "reviewCount": 212}})), "rating-not-on-page"),
    "/job": (page("/job", ld({"@type": "JobPosting", "title": "Mechanic", "description": "Repairs", "datePosted": "2024-01-02", "validThrough": "2024-02-02", "hiringOrganization": {"@type": "Organization", "name": "C"}, "jobLocation": {"@type": "Place"}})), "job-expired"),
    "/event": (page("/event", ld({"@type": "Event", "name": "Ride", "startDate": "2099-05-01"})), "sd-missing"),
    "/shop-markup": (page("/shop-markup", ld({"@type": "BikeStore", "name": "Canal Bikes", "telephone": "+44 20 7946 0000"})), "sd-missing"),
    "/lang": (page("/lang", head='<link rel="alternate" hreflang="en-UK" href="{base}/lang">'), "hreflang-bad-code"),
    "/lang-de": (page("/lang-de", head='<link rel="alternate" hreflang="en" href="{base}/lang-de"><link rel="alternate" hreflang="en-IE" href="{base}/plain">'), "hreflang-no-return"),
    "/popup": (page("/popup", POPUP.format("Join our list for ten percent off your first repair")), "full-screen-popup"),
    "/scripted": (page("/scripted", '<div id="app"></div><script src="/widgets/list.js"></script>').replace(FILLER, ""), "resources-blocked"),
    "/stuffed": (page("/stuffed", "<p>" + " ".join(f"Our bike repair is the bike repair people in town {w} want." for w in "really always often mostly truly simply surely clearly firmly gladly".split()) + "</p>"), "keyword-stuffing"),
    "/cloaked": (page("/cloaked"), "bot-sees-different"),
    "/hidden": (page("/hidden", '<div style="font-size:0">cheap bikes best bikes bikes near me cheap bike repair best bike repair town bikes cheap rental bikes</div>'), "hidden-text"),
    "/partner": (page("/partner", '<p><a href="https://www.amazon.co.uk/dp/B000?tag=canal-21">Our favourite pump</a></p>'), "affiliate-links-unmarked"),
    "/pictures": (page("/pictures", '<img src="/img/big.jpg" alt="Workshop"><img src="/img/none.jpg" alt="Bench">'), "image-heavy"),
}
CLEAN = {  # look faulty to a careless tool, but are fine
    "/onclick-too": page("/onclick-too", '<p><span onclick="location.href=\'/prices\'">Prices</span> <a href="/prices">Our prices</a> <span onclick="location.href=\'/account/orders\'">My orders</span></p>'),
    "/plain": page("/plain", head='<link rel="alternate" hreflang="en-IE" href="{base}/plain">'),
    "/cookies": page("/cookies", '<div class="cookie-consent" style="position:fixed;inset:0">We use cookies to remember your basket and language, choose which ones to allow</div>'),
    "/accordion": page("/accordion", "<details><summary>Do you repair e-bikes?</summary><p>Yes, all common makes, and we test the battery first.</p></details>"),
    "/faq-404": page("/faq-404", "<p>Why does the shop say page not found? Old links from before 2020 no longer work.</p>"),
    "/euro": page("/euro", "<p>Tourenrad: 1.299,00 €</p>" + ld({"@type": "Product", "name": "Tourenrad", "offers": {"@type": "Offer", "price": 1299, "priceCurrency": "EUR"}})),
    "/reader": page("/reader", '<a class="sr-only" style="position:absolute;left:-9999px" href="/plain">Skip to content</a>'),
    "/marked": page("/marked", '<p><a rel="sponsored" href="https://www.amazon.co.uk/dp/B000?tag=canal-21">Our favourite pump</a></p>'),
    "/buttons": page("/buttons", "".join(f'<p><a href="/plain">Book repair</a> slot {i}</p>' for i in range(20))),
}
HOME_LD = {"@type": "Organization", "name": "Canal Bikes", "url": "{base}/", "logo": "{base}/img/logo.jpg",
           "sameAs": ["{base}/about", "facebook.com/canalbikes", "https://profiles.example/company/your-company"]}


class MemorySite:
    """Serves the pages above; robots.txt blocks /widgets/, /cloaked changes for Googlebot, /chain redirects three times."""

    def __init__(self, only=None, answers=None, sitemap=None):
        """only: {path: html} instead of the fault pages; answers: {path: [(status, headers), ...]} given in turn; sitemap: its body."""
        self.hits = []
        answers = {k: list(v) for k, v in (answers or {}).items()}
        pages = {**{k: v[0] for k, v in FAULTS.items()}, **CLEAN} if only is None else dict(only)
        if only is None:
            self.add_home(pages)
        site = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def log_message(self, *a):
                pass

            def send(self, status, body=b"", kind="text/html; charset=utf-8", **headers):
                self.send_response(status)
                self.send_header("Content-Type", kind)
                for k, v in {"Content-Length": len(body), **headers}.items():
                    self.send_header(k.replace("_", "-"), str(v))
                self.end_headers()
                if self.command == "GET":
                    self.wfile.write(body)

            def do_GET(self):
                path = self.path.split("?")[0]
                site.hits.append(path)
                if path in answers:
                    status, headers = answers[path].pop(0) if len(answers[path]) > 1 else answers[path][0]
                    if status != 200:
                        return self.send(status, b"no", **headers)
                hop = {"/chain": "/chain-1", "/chain-1": "/chain-2", "/chain-2": "/plain", "/loop": "/loop-1", "/loop-1": "/loop"}.get(path) if only is None else None
                if hop:
                    return self.send(301, Location=site.base + hop)
                if path == "/robots.txt":
                    return self.send(200, f"User-agent: *\nDisallow: /widgets/\nSitemap: {site.base}/sitemap.xml\n".encode(), "text/plain")
                if path == "/sitemap.xml":
                    urls = "".join(f"<url><loc>{site.base}{p}</loc></url>" for p in pages if p not in ("/noindexed", "/gone", "/to-home", "/to-other"))
                    return self.send(200, (sitemap.replace("{base}", site.base) if sitemap else f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>').encode(), "application/xml")
                if path in ("/img/big.jpg", "/img/logo.jpg"):
                    return self.send(200, b"x" if self.command == "GET" else b"", "image/jpeg", **({"Content_Length": 5_000_000} if self.command == "HEAD" and "big" in path else {}))
                if path not in pages:
                    return self.send(404, b"<h1>Not found</h1>")
                html = pages[path].replace("{base}", site.base)
                if path == "/cloaked" and "Googlebot" in (self.headers.get("User-Agent") or ""):
                    html = html.replace("</main>", "<p>" + " ".join(f"cheap bikes offer {i}" for i in range(20)) + "</p></main>")
                return self.send(200, html.encode(), {"css": "text/css", "js": "text/javascript"}.get(path.rsplit(".", 1)[-1], "text/html; charset=utf-8"))
            do_HEAD = do_GET

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    @staticmethod
    def add_home(pages):
        links = "".join(f'<li><a href="{p}">{p.strip("/")}</a></li>' for p in [*pages, "/chain", "/loop"])
        pages["/"] = page("/", f"<ul>{links}</ul>", head=ld(HOME_LD))
        pages["/lonely"] = page("/lonely")

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class FaultSiteTests(unittest.TestCase):
    """One audit of the whole site; each test reads its report."""

    @classmethod
    def setUpClass(cls):
        cls.site = MemorySite()
        cls.tmp = tempfile.mkdtemp(prefix="gf-checks-")
        r = run(SCRIPTS / "audit.py", cls.site.base, "--probe-bots", "--quiet", "--max-pages", "80", "--out", Path(cls.tmp) / "a", cwd=cls.tmp)
        cls.report = json.loads((Path(cls.tmp) / "a.json").read_text(encoding="utf-8"))
        cls.output = r.stdout + r.stderr

    @classmethod
    def tearDownClass(cls):
        cls.site.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def found(self, code):
        return [i for i in self.report["issues"] if i["code"] == code]

    def test_every_planted_fault_is_named_with_its_page(self):
        for path, (_, code) in FAULTS.items():
            with self.subTest(path=path, code=code):
                self.assertTrue([i for i in self.found(code) if (i.get("url") or "").endswith(path) or path in i["message"]],
                                f"{code} not reported for {path}")

    def test_redirects_orphans_and_broken_images(self):
        self.assertTrue(any("/chain" in i["message"] and "3 redirects" in i["message"] for i in self.found("redirect-hops")))
        self.assertTrue(any("/loop" in i["message"] for i in self.found("redirect-loop")))
        self.assertIn("/lonely", self.found("orphan-page")[0]["message"])
        self.assertIn("/img/none.jpg", self.found("image-broken")[0]["message"])

    def test_brand_links_that_identify_nobody(self):
        message = self.found("sameas-wrong")[0]["message"]
        for bad in ("/about", "facebook.com/canalbikes", "your-company"):
            self.assertIn(bad, message)

    def test_pages_that_only_look_faulty_get_no_warning(self):
        new = {c for codes in checks.SOURCES.values() for c in codes} | {"hidden-text", "hidden-links", "affiliate-links-unmarked"}
        wrong = [(i["code"], i["url"]) for i in self.report["issues"] if i["severity"] != "info" and i["code"] in new
                 and any((i.get("url") or "").endswith(p) for p in CLEAN)]
        self.assertEqual(wrong, [])

    def test_private_page_text_stays_out_of_the_report(self):
        self.assertNotIn("_text_parts", json.dumps(self.report))
        self.assertNotIn('"_checks"', json.dumps(self.report))


class SmallSiteTests(unittest.TestCase):
    """Answers a server gives an audit that say nothing about the page itself."""

    def audit(self, **kw):
        site = MemorySite(**kw)
        tmp = tempfile.mkdtemp(prefix="gf-small-")
        try:
            r = run(SCRIPTS / "audit.py", site.base, "--quiet", "--out", Path(tmp) / "a", cwd=tmp)
            self.assertTrue((Path(tmp) / "a.json").exists(), r.stderr)
            return json.loads((Path(tmp) / "a.json").read_text(encoding="utf-8")), site
        finally:
            site.close()
            shutil.rmtree(tmp, ignore_errors=True)

    def home(self, *links):
        return page("/", "".join(f'<p><a href="{x}">{x}</a></p>' for x in links))

    def test_a_site_nobody_can_contact(self):
        pages = {"/": self.home("/a", "/b"), "/a": page("/a"), "/b": page("/b")}
        found = lambda only: "no-way-to-contact" in {i["code"] for i in self.audit(only=only)[0]["issues"]}  # noqa: E731
        self.assertTrue(found(pages))
        for way in ('<a href="tel:+353123">Call</a>', "<form><textarea></textarea></form>", "Ring 01 234 5678 any day"):
            self.assertFalse(found({**pages, "/b": pages["/b"].replace("</main>", way + "</main>")}), way)

    def test_a_busy_server_is_asked_again_and_never_called_broken(self):
        report, site = self.audit(only={"/": self.home("/once", "/always"), "/once": page("/once"), "/always": page("/always")},
                                  answers={"/once": [(429, {"Retry-After": 1}), (200, {})], "/always": [(429, {"Retry-After": 1})]})
        codes = [(i["code"], i.get("url", "") or "") for i in report["issues"]]
        self.assertTrue(any(c == "rate-limited" and u.endswith("/always") for c, u in codes), codes)
        self.assertFalse(any(u.endswith("/once") and c in ("rate-limited", "http-429") for c, u in codes))
        self.assertGreater(site.hits.count("/once"), 1)
        self.assertFalse(any(c == "sitemap-non-200" for c, _ in codes))

    def test_a_refused_page_is_unchecked_not_wrong(self):
        report, _ = self.audit(only={"/": self.home("/members"), "/members": page("/members")}, answers={"/members": [(403, {})]})
        issue = next(i for i in report["issues"] if i["code"] == "http-403")
        self.assertIn("not checked", issue["message"])
        self.assertNotIn("sitemap-non-200", [i["code"] for i in report["issues"]])

    def test_a_homepage_title_that_is_only_the_name(self):
        for title, expected in (("Welcome", False), ("Canal Bikes", True), ("Canal Bikes: repairs by the canal", False)):
            report, _ = self.audit(only={"/": page("/", title=title, head='<meta property="og:site_name" content="Canal Bikes">')})
            self.assertEqual("title-brand-only" in [i["code"] for i in report["issues"]], expected, title)

    def test_a_large_sitemap_index_is_read_in_part_and_says_so(self):
        import audit
        files = "".join(f"<sitemap><loc>{{base}}/s{i}.xml</loc></sitemap>" for i in range(9))
        parts = {f"/s{i}.xml": f"<urlset><url><loc>{{base}}/{i}</loc></url></urlset>" for i in range(9)}
        site = MemorySite(only=parts, sitemap=f"<sitemapindex>{files}</sitemapindex>")
        try:
            th = {**_common.load_reference("thresholds.json", None), "sitemap_max_files": 5}
            _, left = audit.read_sitemaps([site.base + "/sitemap.xml"], audit.Issues(), th)
            self.assertEqual(len(left), 5)
        finally:
            site.close()


class PeriodsTests(unittest.TestCase):
    def test_three_periods_are_saved_and_kept_out_of_git(self):
        tmp = tempfile.mkdtemp(prefix="gf-periods-")
        try:
            run(SCRIPTS / "state.py", "init", "--site", "https://example.com", "--type", "saas", cwd=tmp)
            ignore = Path(tmp) / ".get-found" / ".gitignore"
            self.assertIn("search-console.json", ignore.read_text())
            ignore.write_text("rules-cache/\n")
            stub = ("import json, sys; sys.path.insert(0, sys.argv.pop(1)); import submit\n"
                    "def gcall(method, url, body=None):\n"
                    "    print('BODY ' + json.dumps(body)); return {'rows': [{'keys': ['https://example.com/'] * len(body['dimensions']), 'clicks': 1, 'impressions': 2, 'position': 3}]}\n"
                    "submit.gcall = gcall; submit.main()")
            r = run("-c", stub, SCRIPTS, "google", "periods", "--days", "28", "--property", "sc-domain:example.com", cwd=tmp)
            self.assertEqual(r.returncode, 0, r.stderr)
            data = json.loads((Path(tmp) / ".get-found" / "search-console.json").read_text())
            self.assertEqual(set(data) & {"now", "before", "year_ago"}, {"now", "before", "year_ago"})
            self.assertEqual(len(r.stdout.split("BODY ")) - 1, 5, "pages and queries for two periods, pages only a year ago")
            self.assertIn("search-console.json", ignore.read_text())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class PageCheckTests(unittest.TestCase):
    def sd(self, data, text="Some text"):
        c = Collect()
        checks.structured_data("https://a.example/", data if isinstance(data, list) else [data], text, c)
        return c

    def test_numbers_in_different_countries(self):
        for shown in ("$1,299.00", "1.299,00 €", "1 299 kr", "CHF 1'299"):
            self.assertIn("1299", checks.numbers(shown), shown)
        self.assertIn("4.9", checks.numbers("rated 4,9 of 5"))

    def test_hreflang_codes(self):
        for good in ("en", "en-GB", "zh-Hant", "zh-Hant-TW", "x-default", "ceb"):
            self.assertIsNone(checks.bad_hreflang(good), good)
        for bad in ("en-UK", "us", "en-EU", "english"):
            self.assertIsNotNone(checks.bad_hreflang(bad), bad)

    def test_rating_about_the_own_business(self):
        c = self.sd({"@type": "Dentist", "name": "A", "address": {"streetAddress": "1"}, "aggregateRating": {"@type": "AggregateRating", "ratingValue": 5, "reviewCount": 3}}, "5 of 5 from 3 reviews")
        self.assertIn("self-serving-rating", c.codes())
        self.assertNotIn("rating-not-on-page", c.codes())

    def test_references_to_a_described_node_are_not_incomplete(self):
        self.assertEqual(self.sd({"@type": "WebPage", "mainEntity": {"@type": "Product", "@id": "#p"}}).codes(), [])

    def test_a_price_is_only_compared_when_the_page_shows_prices(self):
        offer = {"@type": "Product", "name": "X", "offers": {"price": "20.00"}}
        self.assertNotIn("price-not-on-page", self.sd(offer, "Call us for the price of all 12 models").codes())
        self.assertNotIn("price-not-on-page", self.sd(offer, "Now $20").codes())
        self.assertIn("price-not-on-page", self.sd(offer, "Now $25").codes())

    def test_full_screen_boxes(self):
        self.assertTrue(covers_screen("position:fixed;top:0;left:0;width:100%;height:100vh"))
        for fine in ("position:fixed;bottom:0;left:0;right:0", "position:fixed;inset:0;display:none", "position:fixed;inset:0;opacity:0",
                     "position:absolute;inset:0", "position:fixed;inset:0;pointer-events:none"):
            self.assertFalse(covers_screen(fine), fine)

    def test_links_that_work_only_by_script(self):
        p = parse_html('<a onclick="location.href=\'/a\'">A</a><a href="javascript:go(\'/b\')">B</a><a href="/c" onclick="track(\'/c\')">C</a><button onclick="openMenu()">Menu</button>')
        self.assertEqual([t for _, t in p.script_links], ["/a", "/b"])

    def test_every_check_has_a_registered_source(self):
        known = {s["id"] for s in _common.load_reference("sources.json", None)["sources"]}
        self.assertLessEqual(set(checks.SOURCES), known)


class SpamTests(unittest.TestCase):
    def check(self, html):
        c = Collect()
        spam.page_checks("https://a.example/x", parse_html(html), "https://a.example/", c)
        return c

    def test_text_that_fades_in_is_no_warning(self):
        text = "word " * 30
        self.assertEqual(self.check(f'<body><p style="opacity:0">{text}</p></body>').codes("warn", "error"), [])
        self.assertIn("hidden-text", self.check(f'<body><p style="font-size:0">{text}</p></body>').codes("warn"))

    def test_hidden_links_but_not_menus(self):
        link = '<div style="position:absolute;left:-9999px"><a href="https://b.example/">b</a></div>'
        self.assertIn("hidden-links", self.check(f"<body><main>{link}</main></body>").codes("warn"))
        self.assertEqual(self.check('<body><nav><div style="display:none"><a href="https://b.example/">b</a></div></nav></body>').codes(), [])

    def test_doorway_pages(self):
        base = ["We fix boilers in {}.", "Our engineers in {} arrive the same day and carry spare parts for all common boilers and pumps.",
                "Every repair in {} comes with a written price before work starts and a guarantee of twelve months on parts.",
                "Call the {} number for a visit this week, evenings and weekends included, with no extra charge for the first hour."]
        pages = {f"https://a.example/{t}": [x.format(t) for x in base] for t in ("bath", "wells", "frome")}
        pages["https://a.example/guide"] = ["How to bleed a radiator without calling anyone, step by step, with the key you find in most hardware shops and a towel under the valve."]
        self.assertEqual([sorted(g) for g in spam.near_copies(pages, 0.6, 30)], [[f"https://a.example/{t}" for t in ("bath", "frome", "wells")]])


class BrandTests(unittest.TestCase):
    def codes(self, node, answers=None):
        c = Collect()
        entity.check_brand_markup({"nodes": [node]}, "https://a.example/", answers or {}, c)
        return c

    def test_address_format(self):
        node = {"@type": "Store", "name": "A", "address": {"@type": "PostalAddress", "streetAddress": "1 High St", "addressLocality": "Pune, MH", "addressCountry": "INDIA"}}
        self.assertIn("address-format", self.codes(node).codes("info"))
        node["address"].update(addressLocality="Pune", addressRegion="MH", addressCountry="IN")
        self.assertNotIn("address-format", self.codes(node).codes())


class ContentTests(unittest.TestCase):
    """Two periods with known answers: each page has one cause."""

    SITE = "https://tiles.example"

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="gf-content-")
        self.dir = Path(self.tmp) / ".get-found"
        self.dir.mkdir()
        now = {"/": (400, 5000, 3), "/cost": (60, 5000, 19), "/pool": (60, 1300, 3.2), "/seal": (145, 5000, 2.2), "/gone": (0, 0, 0), "/a": (30, 1500, 7.5), "/b": (28, 1400, 6), "/new": (1, 5, 40)}
        old = {"/": (410, 5100, 3), "/cost": (300, 6000, 4), "/pool": (180, 4000, 3), "/seal": (150, 5000, 2.2), "/gone": (90, 900, 5), "/a": (33, 1500, 7.4), "/b": (29, 1400, 6)}
        year = {"/pool": (62, 1350, 3.1)}
        table = lambda d: [{"keys": [self.SITE + k], "clicks": c, "impressions": i, "position": p} for k, (c, i, p) in d.items() if i]  # noqa: E731
        q = lambda query, path, c, i, p: {"keys": [query, self.SITE + path], "clicks": c, "impressions": i, "position": p}  # noqa: E731
        data = {"now": {"pages": table(now), "queries": [q("mosaic ideas", "/a", 20, 900, 7), q("mosaic ideas", "/b", 18, 800, 6), q("tiles co", "/", 90, 400, 1), q("tiles co", "/b", 2, 300, 4)]},
                "before": {"pages": table(old), "queries": [q("tile cost", "/cost", 200, 3000, 4)]}, "year_ago": {"pages": table(year)}}
        known = {"/gone": {"removed": "2026-01-01"}, "/tag/misc": {"word_count": 30}, "/": {}, "/cost": {}, "/pool": {}, "/seal": {}, "/a": {}, "/b": {}}
        (self.dir / "search-console.json").write_text(json.dumps(data))
        (self.dir / "pages.json").write_text(json.dumps({"pages": {self.SITE + k: {"first_seen": "2024-01-01T00:00:00Z", "word_count": 800, **v} for k, v in known.items()}}))
        (self.dir / "config.json").write_text(json.dumps({"site_url": self.SITE + "/", "brand": "Tiles Co"}))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def report(self):
        r = run(SCRIPTS / "content.py", "--state", self.dir, "--json", cwd=self.tmp)
        self.assertIn(r.returncode, (0, 1), r.stderr)
        return json.loads(r.stdout), r

    def test_losing_competing_and_unseen(self):
        rep, r = self.report()
        text = json.dumps(rep)
        losing = json.dumps(rep["losing"])
        self.assertEqual(r.returncode, 1)
        for path, cause in (("/cost", "large-drop"), ("/pool", "season"), ("/gone", "page-gone")):
            row = next(x for x in rep["losing"] if x["url"].endswith(path))
            self.assertEqual(row["why"], cause, path)
        for steady in ("/seal", self.SITE + "/a\""):
            self.assertNotIn(steady, losing)
        self.assertIn("mosaic ideas", json.dumps(rep["competing"]))
        self.assertNotIn("tiles co", json.dumps(rep["competing"]), "brand searches show several pages on purpose")
        self.assertIn("/tag/misc", json.dumps(rep["unseen"]))
        self.assertNotIn("/new", json.dumps(rep["unseen"]), text[:200])

    def two_periods(self, factor, n=12, clicks=40):
        """n changed and 3n untouched pages; the season takes a third from everyone, the change multiplies by factor."""
        old, now = [], []
        for i in range(4 * n):
            c = clicks and clicks + 7 * (i % 5)
            later = round(c * (0.66 + 0.02 * (i % 3)) * (factor if i < n else 1))
            for rows, k in ((old, c), (now, later)):
                rows.append({"keys": [f"{self.SITE}/p{i}"], "clicks": k, "impressions": 30 * k, "position": 8})
        return {"since": "2026-11-01", "now": {"start": "2026-11-01", "end": "2026-11-28", "pages": now, "queries": []},
                "before": {"start": "2026-10-04", "end": "2026-10-31", "pages": old, "queries": []}}

    def test_did_the_work_help(self):
        th = _common.load_reference("thresholds.json", None)["content"]
        changed = {content.same_address(f"{self.SITE}/p{i}") for i in range(12)}
        for factor, wanted in ((1.6, "helped"), (1.0, "no-clear-difference"), (0.5, "hurt")):
            got = content.results(self.two_periods(factor), changed, set(), th)
            self.assertEqual(got["verdict"], wanted, got)
        # clicks fell on the changed pages too, because of the season: against the others they still did better
        got = content.results(self.two_periods(1.3), changed, set(), th)
        self.assertLess(got["changed_clicks"][1], got["changed_clicks"][0])
        self.assertEqual(got["verdict"], "helped")
        self.assertEqual(content.results(self.two_periods(2, clicks=0), changed, set(), th)["verdict"], "too-little-data")
        self.assertEqual(content.results(self.two_periods(2), set(sorted(changed)[:3]), set(), th)["verdict"], "too-little-data")

    def test_did_the_work_help_from_the_command_line(self):
        (self.dir / "search-console.json").write_text(json.dumps(self.two_periods(1.6)))
        pages = {f"{self.SITE}/p{i}": {"first_seen": "2026-01-05T00:00:00Z", "last_changed": "2026-11-02T00:00:00Z" if i < 12 else "2026-01-05T00:00:00Z"} for i in range(48)}
        pages[f"{self.SITE}/fresh"] = {"first_seen": "2026-11-05T00:00:00Z", "last_changed": "2026-11-05T00:00:00Z"}
        (self.dir / "pages.json").write_text(json.dumps({"pages": pages}))
        r = run(SCRIPTS / "content.py", "--state", self.dir, "--results", "--json", cwd=self.tmp)
        got = json.loads(r.stdout)
        self.assertEqual((got["changed"], got["others"], got["new_pages"], got["verdict"]), (12, 36, 1, "helped"), r.stderr)
        listed = Path(self.tmp) / "changed.txt"
        listed.write_text("# what we rewrote\n/p1\n/p2\n")
        r = run(SCRIPTS / "content.py", "--state", self.dir, "--results", "--changed", listed, cwd=self.tmp)
        self.assertIn("No answer yet", r.stdout, r.stderr)

    def test_a_small_wobble_is_no_loss(self):
        data = {"now": {"pages": [{"keys": ["u"], "clicks": 67, "impressions": 600, "position": 3}], "queries": []},
                "before": {"pages": [{"keys": ["u"], "clicks": 87, "impressions": 660, "position": 3}], "queries": []}}
        th = _common.load_reference("thresholds.json", None)["content"]
        self.assertEqual(content.losing(data, {}, th)[0], [])
        data["now"]["pages"][0]["clicks"] = 40
        self.assertEqual(len(content.losing(data, {}, th)[0]), 1)

    def test_pages_a_site_needs_in_other_languages(self):
        for path in ("/aviso-legal/", "/politica-de-privacidad/", "/datenschutz", "/kontakt", "/mentions-legales", "/careers", "/shop/widerrufsbelehrung/", "/cancellation-and-refund-policy",
                     "/allergenes", "/track-order", "/politique-de-confidentialite", "/author/meera-shah"):
            self.assertTrue(content.NEEDED.search(path), path)
        for path in ("/blog/hello-world", "/areas/kilworth", "/author/admin", "/blog/police-checks", "/tag/politics"):
            self.assertFalse(content.NEEDED.search(path), path)

    def test_new_pages_get_time_and_index_files_are_the_same_page(self):
        th = _common.load_reference("thresholds.json", None)["content"]
        recent = _common.today().isoformat() + "T00:00:00Z"
        known = {self.SITE + "/old": {"first_seen": "2024-01-01T00:00:00Z"}, self.SITE + "/fresh": {"first_seen": recent}}
        empty = {"now": {"pages": []}, "before": {"pages": []}}
        self.assertEqual([x["url"] for x in content.unseen(empty, known, th)], [self.SITE + "/old"])
        post = {self.SITE + "/blog/how-long-does-a-refund-take": {"first_seen": "2024-01-01T00:00:00Z"}, self.SITE + "/refunds": {"first_seen": "2024-01-01T00:00:00Z"}}
        self.assertEqual(len(content.unseen(empty, post, th)), 1, "a post about refunds is no policy page")
        self.assertEqual(content.same_address(self.SITE + "/menu/index.html"), content.same_address(self.SITE + "/menu/"))

    def test_two_languages_do_not_compete(self):
        s = self.SITE
        self.assertTrue(content.translations(s + "/heizung/", s + "/en/heating-repair/", {}))
        self.assertTrue(content.translations(s + "/a", s + "/b", {s + "/a": {"lang": "de"}, s + "/b": {"lang": "en-GB"}}))
        self.assertFalse(content.translations(s + "/a", s + "/b", {s + "/a": {"lang": "en"}, s + "/b": {}}))
        self.assertFalse(content.translations(s + "/it/support", s + "/support", {s + "/it/support": {"lang": "en"}, s + "/support": {"lang": "en-US"}}))

    def test_nothing_to_read_is_an_error_not_a_clean_result(self):
        (self.dir / "search-console.json").unlink()
        r = run(SCRIPTS / "content.py", "--state", self.dir, cwd=self.tmp)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn("google periods", r.stderr + r.stdout)


class SpeedTests(unittest.TestCase):
    def test_without_a_browser_it_names_the_other_way(self):
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import speed; speed.find_browser = lambda: None; "
                "sys.argv = ['speed.py', 'https://a.example/']; speed.main()")
        r = run("-c", code, str(SCRIPTS), cwd=tempfile.gettempdir())
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("pagespeed.web.dev", r.stderr + r.stdout)

    def test_chrome_path_wins(self):
        before = os.environ.get("CHROME_PATH")
        os.environ["CHROME_PATH"] = sys.executable
        try:
            self.assertEqual(speed.find_browser(), sys.executable)
        finally:
            os.environ.pop("CHROME_PATH") if before is None else os.environ.update(CHROME_PATH=before)


    def test_a_page_that_never_finishes_is_not_good(self):
        th = json.loads((SCRIPTS.parent / "references" / "thresholds.json").read_text())
        r = {"lcp": 400, "cls": 0, "block": 0, "ttfb": 50, "wide": False, "tiny": 0, "sized": 0, "el": "p", "url": "", "finished": False,
             "requests": [{"url": "https://a.example/huge.png", "type": "Image", "bytes": 4_000_000, "mime": "image/png", "done": False}]}
        self.assertIn("huge.png", speed.advice(r, th)[0])


class DnsTests(unittest.TestCase):
    def test_one_silent_resolver_does_not_matter(self):
        import time
        real = _common.fetch

        def fake(url, **kw):
            if "dns.google" in url:
                time.sleep(3)
                return _common.Response(url=url, error="timeout")
            return _common.Response(url=url, status=200, body=json.dumps({"Answer": [{"type": 16, "data": '"v=spf1 " "-all"'}]}).encode())
        _common.fetch = fake
        try:
            t = time.monotonic()
            self.assertEqual(_common.dns_txt("a.example"), ["v=spf1 -all"])
            self.assertLess(time.monotonic() - t, 2)
        finally:
            _common.fetch = real


if __name__ == "__main__":
    unittest.main()
