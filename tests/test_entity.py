"""Tests for the local-business and brand-entity checks (entity.py). All names, numbers and addresses are made up."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_get_found import SCRIPTS, TEMPLATES, Site, run  # noqa: E402

import entity  # noqa: E402
from _common import parse_html  # noqa: E402

ORG = {"@type": "Organization", "name": "Example Bakery", "sameAs": ["https://www.instagram.com/examplebakery"]}
WEBSITE = {"@type": "WebSite", "name": "Example Bakery", "url": "https://bakery.example/"}
BAKERY = {
    "@type": "Bakery", "name": "Example Bakery", "url": "https://bakery.example/", "telephone": "+1 217 555 0123",
    "address": {"@type": "PostalAddress", "streetAddress": "12 Sample Road", "addressLocality": "Springfield",
                "addressRegion": "IL", "postalCode": "62701", "addressCountry": "US"},
    "geo": {"@type": "GeoCoordinates", "latitude": 39.78172, "longitude": -89.65015},
    "openingHoursSpecification": [{"@type": "OpeningHoursSpecification", "dayOfWeek": ["Monday"], "opens": "08:00", "closes": "18:00"}],
    "hasMap": "https://maps.app.goo.gl/abc123", "sameAs": ["https://www.instagram.com/examplebakery"],
}
PROSE = ("2026 Roadmap Drive 12345 users", "In 2024 Best Way to ship 10000 orders", "100 Days Free. Start Block 12345",
         "9 Great Court Cases 123456", "5 Reasons, Explained. Learn Our Way, Order 10000")
ADDRESS = "<p>12 Sample Road, Springfield, IL 62701</p>"
TEL = '<a href="tel:+12175550123">(217) 555-0123</a>'
MAP = '<a href="https://maps.app.goo.gl/abc123">Find us</a>'
INSTA = '<a href="https://www.instagram.com/examplebakery/">Instagram</a>'


def without(node, *keys):
    return {k: v for k, v in node.items() if k not in keys}


def page(base, path="/", body="", jsonld=(), title="Example Bakery | Fresh bread in Springfield", head=""):
    ld = json.dumps({"@context": "https://schema.org", "@graph": list(jsonld)}).replace("https://bakery.example/", f"{base}/")  # the markup names the site it stands on
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f'<title>{title}</title><meta name="description" content="Bread baked every morning in Springfield by Example Bakery, open six days a week.">'
            f'<link rel="canonical" href="{base}{path}"><link rel="icon" href="/favicon.png" type="image/png">{head}'
            f'<script type="application/ld+json">{ld}</script></head><body><h1>Example Bakery</h1>{body}</body></html>')


class EntityAuditTests(unittest.TestCase):
    """End-to-end: serve a synthetic site, run audit.py, look at the issues."""

    def setUp(self):
        self.proj = Path(tempfile.mkdtemp(prefix="gf-proj-"))
        self.site = Site()
        run(SCRIPTS / "state.py", "init", "--site", self.site.base, "--type", "local", cwd=self.proj)

    def tearDown(self):
        self.site.close()
        shutil.rmtree(self.proj, ignore_errors=True)

    def config(self, **kw):
        f = self.proj / ".get-found/config.json"
        f.write_text(json.dumps({**json.loads(f.read_text()), **kw}))

    def home(self, **kw):
        (self.site.dir / "index.html").write_text(page(self.site.base, "/", **kw), encoding="utf-8")

    def contact(self, name="contact.html", **kw):
        (self.site.dir / name).write_text(page(self.site.base, f"/{name}", title="Contact Example Bakery in Springfield", **kw), encoding="utf-8")

    def audit(self, *extra):
        out = self.proj / "rep"
        res = run(SCRIPTS / "audit.py", "--state", ".get-found", "--quiet", "--out", out, *extra, cwd=self.proj)
        self.assertIn(res.returncode, (0, 1), res.stderr)
        self.rep = json.loads(out.with_suffix(".json").read_text())
        return {i["code"]: i for i in self.rep["issues"]}

    NEW = {"local-schema-missing", "local-schema-incomplete", "local-schema-not-on-homepage", "nap-phone-mismatch", "nap-address-mismatch",
           "nap-address-not-visible", "nap-page-noindex", "nap-page-noindex-intended", "name-variants", "profiles-undeclared"}

    # ---- 1. local-business detection

    def test_non_local_site_gets_no_local_issues(self):
        codes = self.audit()  # the untouched base fixture: a SaaS site, even though init said --type local
        self.assertFalse(self.NEW & set(codes))
        self.assertFalse(self.rep["site_checks"]["local"]["is_local"])
        self.assertFalse([p for p in self.rep["pages"] if "_entity" in p], "working data must not reach the report")

    def test_organization_only_no_longer_passes_on_a_local_site(self):
        for name, body in (("address and phone", ADDRESS + TEL), ("maps link", MAP), ("address", ADDRESS),
                           ("maps embed", '<iframe src="https://www.google.com/maps/embed?pb=!1m18"></iframe>'),
                           ("address element", "<address>12 Sample Road<br>Springfield</address>")):
            with self.subTest(name):
                self.home(body=body, jsonld=[ORG, WEBSITE])
                codes = self.audit()
                # one sign alone is a question to the owner: companies must print their address too
                self.assertEqual(codes["local-schema-missing"]["severity"], "info")
                self.assertIn("do customers come to you", codes["local-schema-missing"]["message"])
                self.assertTrue(self.rep["site_checks"]["local"]["signals"])
        self.home(body=TEL, jsonld=[ORG, WEBSITE])
        self.assertNotIn("local-schema-missing", self.audit(), "every kind of company has a phone")
        self.home(body=MAP + TEL + "<p>Our honey is on the shelves of most supermarkets.</p>", jsonld=[ORG, WEBSITE])
        self.assertEqual(self.audit()["local-schema-missing"]["severity"], "info", "a map alone may lead to an office")
        self.home(body=ADDRESS + TEL + "<p>Mon-Fri 9:00 - 17:00</p>", jsonld=[ORG, WEBSITE], title="The Bread Museum | Springfield")
        self.assertIn("types of its own", self.audit()["local-schema-missing"]["message"])
        for name, body in (("address, phone and hours", ADDRESS + TEL + "<p>Mon-Fri 9:00 - 17:00</p>"), ("map, phone and an invitation", MAP + TEL + "<p>Our shop is behind the church.</p>")):
            with self.subTest(name):
                self.home(body=body, jsonld=[ORG, WEBSITE])
                self.assertEqual(self.audit()["local-schema-missing"]["severity"], "warn")
                self.assertEqual(self.rep["items"]["structured-data"]["status"], "warn")

    def test_prose_with_numbers_is_not_an_address(self):
        self.home(body="".join(f"<p>{t}</p>" for t in PROSE), jsonld=[ORG, WEBSITE])
        self.assertFalse(self.NEW & set(self.audit()))
        self.assertFalse(self.rep["site_checks"]["local"]["is_local"])

    def test_signal_on_contact_page_is_enough(self):
        self.home(body='<a href="/contact.html">Contact</a>', jsonld=[ORG, WEBSITE])
        self.contact(body=ADDRESS + TEL)
        self.assertIn("local-schema-missing", self.audit())

    def test_complete_local_business_passes(self):
        self.home(body=ADDRESS + TEL + MAP + INSTA, jsonld=[BAKERY, WEBSITE])
        codes = self.audit()
        self.assertFalse(self.NEW & set(codes), codes)
        self.assertNotIn("org-missing", codes)
        self.assertEqual(self.rep["items"]["structured-data"]["status"], "pass")
        md = (self.proj / "rep.md").read_text()
        self.assertIn("Local business: yes", md)

    def test_missing_fields_are_one_warning(self):
        node = without(BAKERY, "geo", "openingHoursSpecification", "hasMap", "sameAs")
        node["address"], node["openingHours"] = "12 Sample Road, Springfield", "Mo-Sa 08:00-18:00"
        self.home(body=ADDRESS + TEL, jsonld=[node, ORG, WEBSITE])
        hits = [i for i in (self.audit() and self.rep["issues"]) if i["code"] == "local-schema-incomplete"]
        self.assertEqual(len(hits), 1)
        for field in ("address (plain text", "geo", "openingHoursSpecification (only openingHours", "hasMap or sameAs"):
            self.assertIn(field, hits[0]["message"])
        self.assertNotIn("telephone", hits[0]["message"])

    def test_what_google_does_not_ask_for_is_a_hint(self):
        self.home(body=ADDRESS + TEL, jsonld=[without(BAKERY, "hasMap", "sameAs"), WEBSITE])
        self.assertEqual(self.audit()["local-schema-incomplete"]["severity"], "info")
        self.home(body=ADDRESS + TEL, jsonld=[without(BAKERY, "address"), WEBSITE])
        self.assertEqual(self.audit()["local-schema-incomplete"]["severity"], "warn")

    def test_config_override(self):
        self.home(body=TEL, jsonld=[ORG, WEBSITE])
        self.config(local_business=False)
        self.assertFalse(self.NEW & set(self.audit()))
        self.home(jsonld=[ORG, WEBSITE])
        self.config(local_business=True)
        self.assertIn("local-schema-missing", self.audit())

    def test_markup_on_contact_page_only(self):
        self.home(body=f'<a href="/contact.html">Contact</a>{TEL}', jsonld=[ORG, WEBSITE])
        self.contact(body=ADDRESS + TEL, jsonld=[BAKERY])
        codes = self.audit()
        self.assertNotIn("local-schema-missing", codes)
        self.assertEqual(codes["local-schema-not-on-homepage"]["severity"], "info")
        self.contact(body=ADDRESS + TEL, jsonld=[BAKERY], head='<meta name="robots" content="noindex">')
        self.assertIn("only on noindex pages", self.audit()["local-schema-missing"]["message"])

    # ---- 2. NAP consistency

    def test_phone_mismatch(self):
        self.home(body=ADDRESS + TEL.replace("0123", "0199"), jsonld=[BAKERY, WEBSITE])
        self.assertEqual(self.audit()["nap-phone-mismatch"]["severity"], "warn")
        self.home(body=ADDRESS + "<p>Phone: (217) 555-0199</p>", jsonld=[BAKERY, WEBSITE])
        self.assertIn("0199", self.audit()["nap-phone-mismatch"]["message"])
        self.home(body=ADDRESS + TEL + '<a href="https://wa.me/12175550188">WhatsApp</a>', jsonld=[BAKERY, WEBSITE])
        self.assertNotIn("nap-phone-mismatch", self.audit(), "a separate WhatsApp number is not a conflict")
        self.home(body=ADDRESS + TEL.replace("0123", "0199"), jsonld=[without(BAKERY, "telephone"), WEBSITE])
        codes = self.audit()
        self.assertNotIn("nap-phone-mismatch", codes, "nothing to compare")
        self.assertIn("telephone", codes["local-schema-incomplete"]["message"])

    def test_address_mismatch(self):
        for name, body in (("street", "<p>98 Other Avenue, Springfield, IL 62704</p>"), ("postcode", ADDRESS.replace("62701", "62704")),
                           ("no postcode", "<address>98 Other Avenue, Springfield</address>")):
            with self.subTest(name):
                self.home(body=body + TEL, jsonld=[BAKERY, WEBSITE])
                self.assertEqual(self.audit()["nap-address-mismatch"]["severity"], "warn")
        self.home(body=TEL, jsonld=[BAKERY, WEBSITE])
        codes = self.audit()
        self.assertNotIn("nap-address-mismatch", codes)
        self.assertEqual(codes["nap-address-not-visible"]["severity"], "info")

    def test_several_locations_match_on_any(self):
        other = {**BAKERY, "name": "Example Bakery North", "telephone": "+1 217 555 0177",
                 "address": {**BAKERY["address"], "streetAddress": "98 Other Avenue", "postalCode": "62704"}}
        self.home(body=ADDRESS + TEL, jsonld=[other, BAKERY, WEBSITE])
        self.assertFalse({"nap-phone-mismatch", "nap-address-mismatch"} & set(self.audit()))

    def test_name_variants(self):
        og = '<meta property="og:site_name" content="Example Bakery Springfield">'
        self.home(body=ADDRESS + TEL, jsonld=[BAKERY, WEBSITE], head=og)
        issue = self.audit()["name-variants"]
        self.assertEqual(issue["severity"], "info")
        self.assertIn("Example Bakery Springfield", issue["message"])
        self.home(body=ADDRESS + TEL, jsonld=[{**BAKERY, "alternateName": "Example Bakery Springfield"}, WEBSITE], head=og)
        self.assertNotIn("name-variants", self.audit())
        self.home(body=ADDRESS + TEL, jsonld=[BAKERY, WEBSITE], title="Fresh sourdough bread every morning")
        self.assertIn("<title>", self.audit()["name-variants"]["message"])

    # ---- 3. undeclared profiles

    def test_undeclared_profiles(self):
        second = '<a href="https://instagram.com/example.bakery.shop?igsh=x">Insta</a>'
        share = '<a href="https://www.facebook.com/sharer/sharer.php?u=x">Share</a><a href="https://www.instagram.com/p/Abc/">Post</a>'
        self.home(body=ADDRESS + TEL + MAP + INSTA + second + share, jsonld=[without(BAKERY, "hasMap"), WEBSITE])
        issue = self.audit()["profiles-undeclared"]
        self.assertEqual((issue["item"], issue["severity"]), ("social-profiles", "warn"))
        self.assertIn("example.bakery.shop", issue["message"])
        self.assertIn("maps.app.goo.gl", issue["message"])
        for ok in ("instagram.com/examplebakery/", "sharer", "/p/Abc"):
            self.assertNotIn(ok, issue["message"])
        self.config(ignored_profiles=["https://instagram.com/example.bakery.shop", "https://maps.app.goo.gl/abc123"])
        self.assertNotIn("profiles-undeclared", self.audit())

    # ---- 4. noindexed NAP pages

    def test_noindexed_contact_page(self):
        links = '<a href="/contact.html">Contact</a><a href="/visit-us.html">Visit</a>'
        self.home(body=links, jsonld=[ORG, WEBSITE])
        noindex = '<meta name="robots" content="noindex">'
        self.contact(head=noindex)
        self.assertNotIn("nap-page-noindex", self.audit(), "only matters on a local site")
        self.contact(body=ADDRESS + TEL, head=noindex)
        self.contact("visit-us.html", body=ADDRESS)
        codes = self.audit()
        self.assertEqual((codes["nap-page-noindex"]["item"], codes["nap-page-noindex"]["severity"]), ("crawlability", "warn"))
        self.assertIn("/contact.html", codes["nap-page-noindex"]["message"])
        self.assertNotIn("visit-us", codes["nap-page-noindex"]["message"])
        self.assertIn("local-schema-missing", codes, "facts on a noindex page still show this is a local business")
        self.config(intentional_noindex=[{"path": "/contact.html", "reason": "pre-launch"}])
        codes = self.audit()
        self.assertNotIn("nap-page-noindex", codes)
        self.assertEqual(codes["nap-page-noindex-intended"]["severity"], "info")

    def test_urls_run_without_homepage(self):
        self.contact(body=ADDRESS + TEL)
        codes = self.audit("--urls", "/contact.html")
        self.assertNotIn("local-schema-missing", codes, "can't judge the homepage's markup without fetching it")
        self.assertTrue(self.rep["site_checks"]["local"]["is_local"])


class EntityUnitTests(unittest.TestCase):
    def test_phones(self):
        for a, b, same in (("+1 (217) 555-0123", "tel:2175550123"[4:], True), ("+44 (0)20 7946 0123", "020 7946 0123", True),
                           ("+44 020 7946 0123", "+442079460123", True), ("0044 20 7946 0123", "+44 20 7946 0123", True),
                           ("+44-20-7946-0123", "02079460123", True), ("+1-800-555-CAKE", "18005552253", True),
                           ("+12175550123;ext=9", "+1 217 555 0123 x12", True), ("+12175550123", "+12175550124", False),
                           ("+12175550123", "+442175550123", False), ("+12175550123", "112", False)):
            self.assertEqual(entity.same_phone(a, b), same, (a, b))

    def test_business_types(self):
        addr = {"streetAddress": "12 Sample Road"}
        self.assertTrue(entity.is_business({"@type": ["Thing", "https://schema.org/Dentist"]}))
        self.assertTrue(entity.is_business({"@type": "School", "address": addr, "telephone": "1"}), "unlisted type with NAP")
        self.assertFalse(entity.is_business({"@type": "Organization", "address": addr, "telephone": "1"}))
        self.assertFalse(entity.is_business({"@type": "OnlineStore", "address": addr, "telephone": "1"}))
        self.assertFalse(entity.is_business({"@type": "Article"}))
        tpl = json.loads((TEMPLATES / "jsonld" / "localbusiness.json").read_text())
        self.assertTrue(entity.is_business(tpl))
        self.assertEqual(entity.missing_fields(tpl), [])

    def test_nodes_nested_merged_and_foreign(self):
        nodes = entity.entity_nodes([
            {"@type": "Organization", "@id": "#o", "name": "Example Bakery", "location": {"@type": "Store", "name": "Branch", "geo": {"@id": "#g"}}},
            {"@type": "Bakery", "@id": "#o", "telephone": "1"}, {"@id": "#g", "@type": "GeoCoordinates", "latitude": 1.5, "longitude": 2},
            {"@type": "Review", "itemReviewed": {"@type": "Restaurant", "name": "Someone else"}}])
        biz = {entity.label(n): n for n in nodes if entity.is_business(n)}
        self.assertEqual(set(biz), {"Example Bakery", "Branch"})
        self.assertEqual(biz["Example Bakery"]["telephone"], "1")
        self.assertNotIn("geo (latitude + longitude)", entity.missing_fields(biz["Branch"]))
        entity.entity_nodes([{"@type": 5, "address": 7, "sameAs": {"@id": "x"}}, {"@type": "Store", "geo": "x", "name": None}])  # junk: no crash

    def test_addresses(self):
        a = {"streetAddress": "12 Sample Rd.", "postalCode": "62701"}
        for text, want in (("Visit 12 Sample Road, Springfield IL 62701", "match"), ("12, SAMPLE ROAD", "match"),
                           ("12 Sample Road, Springfield 62704", "conflict"), ("21 Sample Road, Springfield 62701", "conflict"),
                           ("We deliver everywhere", "absent"), ("12 Sample Road. Call 55501 now", "match")):
            self.assertEqual(entity.compare_address(a, text)[0], want, text)
        self.assertFalse(entity._VISIBLE_ADDRESS.search("Founded 2019. 500 customers in Springfield rely on 3 plans on the road to 10000 orders"))

    def test_maps_links(self):
        for u in ("https://maps.app.goo.gl/abc", "https://www.google.com/maps/place/Example+Bakery/@39,-89", "https://goo.gl/maps/abc",
                  "https://maps.google.co.uk/?cid=123", "https://maps.apple.com/?q=Example+Bakery", "https://www.bing.com/maps?ty=18&q=x", "https://g.page/example"):
            self.assertTrue(entity.is_maps_link(u), u)
        for u in ("https://www.google.com/maps", "https://www.google.com/search?q=x", "https://maps.google.com/", "https://maps.apple.com/",
                  "https://www.bing.com/search?q=x", "https://example.com/maps/place/x"):
            self.assertFalse(entity.is_maps_link(u), u)

    def test_profile_links(self):
        key = entity.profile_key
        self.assertEqual(key("https://www.instagram.com/ExampleBakery/?hl=en"), key("http://instagram.com/examplebakery"))
        self.assertEqual(key("https://twitter.com/example"), key("https://x.com/example/"))
        self.assertEqual(key("https://in.linkedin.com/company/example/about/"), key("https://www.linkedin.com/company/example"))
        self.assertTrue(key("https://www.justdial.com/Springfield/Example-Bakery/ABC"))
        self.assertTrue(key("https://www.facebook.com/profile.php?id=100"))
        for u in ("https://www.facebook.com/sharer/sharer.php?u=x", "https://twitter.com/intent/tweet?text=x", "https://www.instagram.com/reel/x/",
                  "https://www.linkedin.com/shareArticle?url=x", "https://www.linkedin.com/in/person", "https://x.com/example/status/1",
                  "https://pinterest.com/pin/create/button/", "https://www.facebook.com/", "https://www.instagram.com/shopify", "https://wa.me/12175550123",
                  "https://notfacebook.com/example", "mailto:x@example.com", "https://[bad"):
            self.assertIsNone(key(u), u)

    def test_find_address(self):
        for text in ("12 Sample Road, Springfield, IL 62701", "12 Sample Road Springfield IL 62701", "221B Sample Street, London NW1 6XE",
                     "Shop 4, 1st Floor, Sample Road, Springfield 123456", "Plot 12, Road No. 3, Sample Nagar 123456"):
            self.assertTrue(entity.find_address(text), text)
        for text in PROSE:
            self.assertEqual(entity.find_address(text), "", text)

    def test_hostile_input(self):
        """Third-party HTML must not crash the audit or hang a regex."""
        import time
        start = time.time()
        for t in ("1-" * 20000, "12 " + "Aaaa " * 20000, "0 " * 20000, "1 A, " * 20000, "Phone " * 20000):
            entity.find_address(t)
            list(entity._LABELLED_PHONE.finditer(t)), list(entity._ANY_PHONE.finditer(t))
        self.assertLess(time.time() - start, 5)
        self.assertFalse(entity.is_maps_embed("http://["))

    def test_contact_paths(self):
        for u in ("/contact", "/contact-us/", "/en/contact.html", "/locations/springfield", "/visit", "/store-locator"):
            self.assertTrue(entity.is_contact_path("https://x.example" + u), u)
        for u in ("/contact/thank-you", "/contacts-api-docs", "/blog/visiting-springfield", "/blog/locations/", "/docs/contact", "/store/bread", "/"):
            self.assertFalse(entity.is_contact_path("https://x.example" + u), u)

    def test_parser_address_and_iframe(self):
        p = parse_html('<body><address>12 Sample Road<br>Springfield</address><iframe data-src="https://www.google.com/maps/embed?pb=x"></iframe>'
                       '<span itemprop="streetAddress">x</span></body>')
        self.assertEqual(p.address_blocks, ["12 Sample Road Springfield"])
        self.assertTrue(p.has_address_microdata and entity.is_maps_embed(p.iframes[0]))


if __name__ == "__main__":
    unittest.main()
