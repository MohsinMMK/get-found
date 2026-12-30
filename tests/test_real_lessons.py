"""False alarms, slow spots and wrong wordings that showed up on real websites, each rebuilt on an invented page.
Next to every harmless page stands the real fault it looks like, which must still be reported."""
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_checks import FILLER, SCRIPTS, Collect, MemorySite, ld, page  # noqa: E402

import _common  # noqa: E402
import audit  # noqa: E402
import basics  # noqa: E402
import checks  # noqa: E402
import provable  # noqa: E402
import rendered  # noqa: E402
import seen  # noqa: E402
import spam  # noqa: E402
from _common import load_reference, parse_html  # noqa: E402

ROOT = "https://canalbikes.example"


def look(html, sheets=()):
    """Codes with severity from the checks on what visitors see."""
    c = audit.Issues()
    seen.page_checks(ROOT + "/x", seen.Page(html, list(sheets), True), ROOT, "", c)
    return {(i["code"], i["severity"]) for i in c.items}


def audited(pages, answers=None, sitemap=None, *args):
    site = MemorySite(only=pages, answers=answers, sitemap=sitemap)
    try:
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "a"
            subprocess.run([sys.executable, str(SCRIPTS / "audit.py"), site.base, "--no-browser", "--quiet", "--out", str(out), *args], capture_output=True, timeout=120)
            return json.loads(out.with_suffix(".json").read_text()), site
    finally:
        site.close()


class ServerTests(unittest.TestCase):
    def test_a_hiccup_is_not_an_outage(self):
        home = page("/", '<a href="/prices">Prices</a>', title="Bicycle repairs by the canal")
        r, _ = audited({"/": home, "/prices": page("/prices")}, {"/prices": [(500, {}), (200, {})]})
        codes = {(i["code"], i["severity"]) for i in r["issues"] if (i.get("url") or "").endswith("/prices")}
        self.assertIn(("answers-fail-at-times", "info"), codes)
        self.assertFalse({c for c, _ in codes if c.startswith("http-5")}, codes)

    def test_an_outage_is_still_reported(self):
        home = page("/", '<a href="/prices">Prices</a>', title="Bicycle repairs by the canal")
        r, _ = audited({"/": home, "/prices": page("/prices")}, {"/prices": [(500, {})]})
        self.assertIn("http-500", {i["code"] for i in r["issues"]})

    def test_refused_with_405(self):
        r, _ = audited({"/": page("/")}, {"/": [(405, {})]})
        codes = {i["code"] for i in r["issues"]}
        self.assertIn("audit-refused", codes)
        self.assertFalse(codes & {"client-rendered", "h1-missing", "title-missing", "org-missing"}, codes)


class HiddenTextTests(unittest.TestCase):
    CSS = [".off{opacity:0}"]

    def test_a_slider_repeats_its_line(self):
        line = "<p>Mended by hand beside the canal since 1996</p>"
        self.assertNotIn(("hidden-text", "warn"), look(f'<body><main><p>{FILLER}</p><div class="off">{line * 8}</div></main></body>', self.CSS))

    def test_a_list_of_search_words_does_not_pass(self):
        words = "cheap bikes best bikes bikes near me cheap bike repair best bike repair town bikes cheap rental bikes best rental bikes"
        self.assertIn(("hidden-text", "warn"), look(f'<body><main><p>{FILLER}</p><div class="off">{words}</div></main></body>', self.CSS))

    def test_other_alphabets_have_small_words_too(self):
        bengali = "আমরা খালের পাশে ছোট কর্মশালায় সাইকেল মেরামত করি এবং দিনের জন্য ভাড়া দিই। সকালে নিয়ে আসুন, বেশিরভাগ কাজ পাঁচটার মধ্যে শেষ হয়।"
        self.assertNotIn(("hidden-text", "warn"), look(f'<body><main><p>{FILLER}</p><div class="off">{bengali}</div></main></body>', self.CSS))


class PlaceListTests(unittest.TestCase):
    TOWNS = ["Ashford", "Barnsley", "Bolton", "Bradford", "Brighton", "Burnley", "Carlisle", "Chester", "Colchester", "Coventry", "Derby", "Doncaster", "Dover", "Exeter", "Gloucester", "Halifax", "Hastings", "Hereford", "Ipswich", "Kendal", "Lancaster", "Lincoln"]
    TOPICS = ["Cookery", "Gardening", "Self-Help", "Biography", "Sport", "History", "Poetry", "Travel", "Science", "Crafts", "Music", "Drama", "Fiction", "Crime", "Romance", "Comics", "Maps", "Reference", "Business", "Health", "Children", "Languages"]

    def codes(self, lead, names):
        c = Collect()
        spam.page_checks(ROOT + "/x", parse_html(page("/x", f"<h2>Shops near you</h2><p>{lead}</p><p>{', '.join(names)}</p>", title="Bicycle repairs", h1="Bicycle repairs")), ROOT, c)
        return {(code, sev) for sev, code, _, _ in c.rows if code == "place-list"}

    def test_areas_are_reported(self):
        self.assertIn(("place-list", "warn"), self.codes("Areas we cover:", self.TOWNS))

    def test_shelves_of_a_shop_are_not_places(self):
        self.assertNotIn(("place-list", "warn"), self.codes("In this shop:", self.TOPICS))


class PictureTests(unittest.TestCase):
    def srcset(self, value):
        html = page("/x", f'<img srcset="{value}" alt="Workshop">')
        c = Collect()
        provable.page_facts(ROOT + "/x", html, parse_html(html), seen.Page(html, [], True), [], False, load_reference("thresholds.json"), c)
        return {sev for sev, code, _, _ in c.rows if code == "image-only-srcset"}

    def test_a_placeholder_is_only_a_hint(self):
        self.assertEqual(self.srcset("data:image/svg+xml;base64,PHN2Zy8+"), {"info"})
        self.assertEqual(self.srcset("/img/bench.jpg 800w"), {"warn"})

    def test_picture_in_a_css_variable(self):
        p = parse_html('<div style="--photo:url(/img/bike.jpg)"></div>')
        self.assertTrue(any("bike.jpg" in str(x) for x in p.css_images), p.css_images)


class LanguageTests(unittest.TestCase):
    U = ROOT + "/"

    def told(self, url, href):
        d = {"status": 200, "href": href, "title": "Hire", "canonical": [url], "robots": "", "viewport": "width=device-width", "empty": [], "images": 4, "text": "hire a bike", "whole": "hire a bike"}
        return {code for _, _, code, _ in rendered.differs(url, {"canonical": url, "_read": {"title": "Hire", "robots": "", "lines": ["hire a bike"]}}, d, set())}

    def test_versions_of_one_page(self):
        for a, b in (("/de/preise", "/preise"), ("/ar/", "/"), ("/en-gb/hire", "/hire"), ("/de", "/fr/")):
            self.assertEqual(rendered.without_language(ROOT + a), rendered.without_language(ROOT + b), (a, b))
        self.assertNotEqual(rendered.without_language(ROOT + "/delivery"), rendered.without_language(ROOT + "/"))

    def test_moved_for_its_language_or_moved_away(self):
        self.assertEqual(self.told(ROOT + "/de/", self.U), {"language-redirect"})
        self.assertEqual(self.told(ROOT + "/old-prices", self.U), {"script-redirect"})


class MarkupTests(unittest.TestCase):
    def org(self, data):
        r, _ = audited({"/": page("/", head=ld(data) if data else "", title="Bicycle repairs by the canal")})
        return [i["message"] for i in r["issues"] if i["code"] == "org-missing"]

    def test_organization_inside_another_entry(self):
        self.assertEqual(self.org({"@type": "WebPage", "about": {"@type": "Organization", "name": "Canal Bikes", "url": "{base}/"}}), [])

    def test_an_empty_mention_is_named_as_such(self):
        said = self.org({"@type": "WebPage", "isPartOf": {"@type": "WebSite", "publisher": {"@type": "Organization", "@id": "{base}/#org"}}})
        self.assertEqual(len(said), 1)
        self.assertIn("mentions an Organization but says nothing about it", said[0])
        self.assertIn("has no Organization", self.org(None)[0])


class TitleAndTextTests(unittest.TestCase):
    def codes(self, title, body=""):
        r, _ = audited({"/": page("/", body, title=title)})
        return {(i["code"], i["severity"]) for i in r["issues"]}

    def test_a_name_twice(self):
        self.assertIn(("title-stuffed", "warn"), self.codes("Canal Bikes of Barnsley | Canal Bikes of Barnsley"))
        self.assertNotIn(("title-stuffed", "warn"), self.codes("Canal Bikes: repairs in Barnsley | Canal Bikes"))

    def test_codes_that_visitors_see(self):
        self.assertIn(("text-garbled", "info"), self.codes("Bicycle repairs by the canal", "<p>We don&amp;#039;t charge for a look.</p>"))
        self.assertNotIn(("text-garbled", "info"), self.codes("Bicycle repairs by the canal", "<p>We don&#039;t charge for a look, &amp; tea is free.</p>"))
        self.assertNotIn(("text-garbled", "info"), self.codes("Bicycle repairs by the canal", "<p>Write <code>&amp;nbsp;</code> to keep two words together.</p>"))


class TimeTests(unittest.TestCase):
    def test_a_megabyte_of_styles(self):
        """An audit once hung for minutes here: every animation's rule was looked for from the start of the file."""
        css = "".join(f"@keyframes a{i}{{from{{left:0}}to{{left:9px}}}}.b{i}{{animation:a{i} 2s infinite;color:red}}" + ".c{margin:0;padding:1px 2px}" * 90 for i in range(400))
        html = page("/x", '<div class="b7">Moving</div>')
        c, began = Collect(), time.process_time()
        basics.head_and_styles(ROOT + "/x", parse_html(html), html, {}, [css], c)
        self.assertGreater(len(css), 1_000_000)
        self.assertLess(time.process_time() - began, 8)

    def test_big_pages_stay_quick(self):
        """Thousands of products in the markup, thousands of comments, hundreds of boxes inside each other."""
        th, U = load_reference("thresholds.json"), ROOT + "/x"
        goods = json.dumps({"@context": "https://schema.org", "@graph": [{"@type": "Product", "name": f"Bell {i}", "offers": {"@type": "Offer", "price": f"{i}", "priceCurrency": "GBP"}} for i in range(1500)]})
        talk = "".join(f'<li><p>Rider {i} was glad about the new chain. <a href="https://r{i}.example/">Rider {i}</a></p></li>' for i in range(2500))
        for name, body in (("goods", f'<script type="application/ld+json">{goods}</script><p>Bells from £3.50</p>'), ("talk", f'<ul class="comments">{talk}</ul>'), ("deep", "<div>" * 1500 + "Bells" + "</div>" * 1500)):
            with self.subTest(name):
                html = page("/x", body)
                p, iss, began = parse_html(html), audit.Issues(), time.process_time()
                tree = seen.Page(html, [], True)
                checks.page_checks(U, p, ROOT, "Bells", "", [], p.jsonld()[0], p.visible_text(), iss, "", "")
                seen.page_checks(U, tree, ROOT, "", iss)
                provable.page_facts(U, html, p, tree, [], False, th, iss)
                self.assertLess(time.process_time() - began, 8)

    def test_words(self):
        self.assertEqual(_common.words("Don't  stop—Zürich, 2nd ‘try’ मेरी"), ["don't", "stop", "zürich", "2nd", "‘try".strip("‘"), "मेरी"])

    def test_a_check_that_takes_too_long_is_left_out_and_named(self):
        self.addCleanup(audit.TOO_SLOW.clear)
        clock, calls = iter([0.0, 9.0, 0.0, 0.1]), []
        old, audit.time = audit.time, type("T", (), {"thread_time": staticmethod(lambda: next(clock))})
        try:
            audit.step("styles", lambda u: calls.append(u), "/a")
            self.assertEqual(audit.step("styles", lambda u: calls.append(u), "/b"), {})
            audit.step("links", lambda u: calls.append(u), "/b")
        finally:
            audit.time = old
        self.assertEqual((calls, list(audit.TOO_SLOW)), (["/a", "/b"], ["styles"]))


if __name__ == "__main__":
    unittest.main()
