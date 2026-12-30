"""Warnings that an independent check of real sites found wrong. Each case stands here with the healthy page that caused it and, where it matters, with the fault that must still be found."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from small_site import SCRIPTS, SmallSite  # noqa: E402

sys.path.insert(0, str(SCRIPTS))
import _common  # noqa: E402
import basics  # noqa: E402

TEXT = ("We mend bicycles beside the lock. A repair takes two days in spring and one in winter, and nobody has to book. "
        "Take off the bags and tell us what makes the noise. Wheels are built in the back, where it is quiet.")


def page(path, title, body="", head="", lang="en", desc=None, icon='<link rel="icon" href="/icon.png">'):
    return (f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{title}</title>'
            f'<meta name="description" content="{desc or title + ": how we do it beside the canal, and when to come by."}"><link rel="canonical" href="{{base}}{path}">'
            f'<meta property="og:title" content="{title}"><meta property="og:image" content="{{base}}/big.png">{icon}{head}</head>'
            f'<body><main><h1>{title}</h1><p>{TEXT}</p>{body}</main></body></html>')


def versions(name):
    return "".join(f'<link rel="alternate" hreflang="{c}" href="{{base}}/{c}/{name}">' for c in ("en", "de"))


def ld(**data):
    return '<script type="application/ld+json">' + json.dumps({"@context": "https://schema.org", **data}) + "</script>"


GARDEN = "Tools for the garden made by hand"
PAGES = {
    "/": page("/", "Canal Bikes in Bath", "".join(f'<a href="{p}">{t}</a> ' for p, t in {
        "/pictures": "Pictures", "/address": "How to find us", "/en/tools": "Tools", "/de/tools": "Werkzeug", "/twin-a": "Twin A", "/twin-b": "Twin B", "/shut": "Winter", "/lost": "Your order"}.items()) + '<a href="/addr\n  ess">Again</a>'),
    "/pictures": page("/pictures", "Pictures of the workshop", '<picture></picture><picture><source srcset="/big.png"><img src="/big.png" width="600" height="400" alt="The bench by the window"></picture>'),
    "/address": page("/address", "How to find us", "<p>Down the steps behind the church.</p>"),
    "/en/tools": page("/en/tools", GARDEN, head=versions("tools")),
    "/de/tools": page("/de/tools", GARDEN, head=versions("tools"), lang="de"),
    "/twin-a": page("/twin-a", "Lamps for the towpath at night", desc="Lamps we like for riding home along the water at night, tested by us."),
    "/twin-b": page("/twin-b", "Lamps for the towpath at night", desc="Lamps we like for riding home along the water at night, tested by us."),
    "/lost": page("/lost", "Your order at the workshop", "<p>Use the link in our email. If you can't find it, ring us and we send it again.</p>"),
    "/shut": page("/shut", "The workshop in winter", "<p>We are closed on Mondays until March.</p>"),
    "/big.png": {"png": [1200, 630, 1]}, "/icon.png": {"png": [96, 96, 2]},
}


class HealthyPagesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        site = SmallSite(PAGES)
        try:
            cls.found = site.audit("--no-browser")
        finally:
            site.close()

    def test_an_empty_picture_is_no_missing_image(self):
        self.assertFalse({c for c, s in self.found.get("/pictures", {}).items() if s != "info"})

    def test_a_basket_needs_no_place_in_the_sitemap(self):
        links = "".join(f'<a href="{u}">{t}</a> ' for u, t in (("/basket", "Basket"), ("/my-account", "Account"), ("/pumps", "Pumps")))
        site = SmallSite({"/": page("/", "Canal Bikes in Bath", links), "/basket": page("/basket", "Your basket"), "/my-account": page("/my-account", "Your account"), "/pumps": page("/pumps", "Pumps we mend and sell")},
                         sitemap='<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{base}/</loc></url></urlset>')
        try:
            found = site.audit("--no-browser")
        finally:
            site.close()
        self.assertEqual([u for u, f in found.items() if "missing-from-sitemap" in f], ["/pumps"])

    def test_a_lost_email_is_no_missing_page(self):
        self.assertNotIn("soft-404-page", self.found.get("/lost", {}))

    def test_line_breaks_inside_an_address(self):
        self.assertEqual(_common.join_url("https://example.com/a", "/tou\n   rs/\toak".replace("   ", "")), "https://example.com/tours/oak")
        self.assertFalse({"broken-link", "links-bad-address"} & {c for f in self.found.values() for c in f})

    def test_language_versions_may_share_a_title(self):
        self.assertTrue({"duplicate-title", "duplicate-description"} <= set(self.found[""]))
        site = SmallSite({k: v for k, v in PAGES.items() if not k.startswith("/twin")})
        try:
            self.assertFalse({"duplicate-title", "duplicate-description"} & set(site.audit("--no-browser")[""]))
        finally:
            site.close()

    def test_closed_on_mondays_is_not_closed(self):
        self.assertFalse({"closed-for-now", "closed-no-retry"} & set(self.found.get("/shut", {})))


class LeftoverTests(unittest.TestCase):
    def test_a_person_named_nan(self):
        for text in ("Nan Goldin at the hall", "Bread from Nan", "Nan's kitchen"):
            self.assertIsNone(basics.LEFTOVER.search(text), text)
        for text in ("Price: NaN", "undefined | Shop", "Hello {{name}}"):
            self.assertIsNotNone(basics.LEFTOVER.search(text), text)


class OwnComputerTests(unittest.TestCase):
    """The markup may name the real site while a copy is tried out on the owner's computer."""

    def audit(self, canonical):
        head = ld(**{"@graph": [{"@type": "WebSite", "name": "Canal Bikes", "url": "https://canalbikes.example/"},
                                {"@type": "Organization", "name": "Canal Bikes", "url": "https://canalbikes.example/", "logo": "{base}/icon.png"}]})
        site = SmallSite({"/": page("/", "Canal Bikes in Bath", head=head).replace('rel="canonical" href="{base}/"', f'rel="canonical" href="{canonical}"').replace("{base}/big.png", canonical + "big.png"),
                          "/big.png": {"png": [1200, 630, 1]}, "/icon.png": {"png": [96, 96, 2]}})
        try:
            return site.audit("--no-browser")["/"]
        finally:
            site.close()

    def test_a_copy_names_the_real_site(self):
        self.assertFalse({"website-url-wrong", "organisation-address"} & set(self.audit("https://canalbikes.example/")))

    def test_the_site_itself_names_another(self):
        self.assertEqual(self.audit("{base}/").get("website-url-wrong"), "warn")


class AnyWordsTests(unittest.TestCase):
    """Shops that look only at the number in /news/13/nigella: no "soft 404", but a copy for every misspelt link."""

    def audit(self, canonical):
        names = {"13": "Nigella from seed", "14": "Poppies in a dry year", "15": "Sunflowers for the birds"}

        def answer(request):
            parts = request.path.strip("/").split("/")
            if len(parts) == 3 and parts[0] == "news" and parts[1] in names:
                if canonical == "sent" and parts[2] != "words":
                    return [302, {"Location": f"/news/{parts[1]}/words"}, ""]
                html = page(f"/news/{parts[1]}/{parts[2]}", names[parts[1]], f"<p>{names[parts[1]]}: what we saw in the trial beds behind the barn.</p>")
                return html if canonical == "own" else html.replace(f'href="{{base}}/news/{parts[1]}/{parts[2]}"', f'href="{{base}}/news/{parts[1]}/words"')
        site = SmallSite({"/": page("/", "Seeds from the canal", "".join(f'<a href="/news/{n}/words">{t}</a> ' for n, t in names.items())),
                          "/big.png": {"png": [1200, 630, 1]}, "/icon.png": {"png": [96, 96, 2]}, "*": answer})
        try:
            return {c: s for f in site.audit("--no-browser").values() for c, s in f.items()}
        finally:
            site.close()

    def test_no_word_is_looked_at(self):
        found = self.audit("own")
        self.assertEqual((found.get("address-any-words"), found.get("soft-404")), ("warn", None))

    def test_the_number_leads_to_the_right_page(self):
        self.assertFalse({"address-any-words", "soft-404"} & set(self.audit("sent")))

    def test_the_canonical_names_the_right_one(self):
        self.assertFalse({"address-any-words", "soft-404"} & set(self.audit("right")))


class SitemapTests(unittest.TestCase):
    def test_a_sitemap_at_the_other_usual_address(self):
        urls = "".join(f"<url><loc>{{base}}{p}</loc></url>" for p in ("/", "/address", "/pictures"))
        xml = f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'
        site = SmallSite({**PAGES, "/sitemap_index.xml": [200, {"Content-Type": "application/xml"}, xml]}, robots="User-agent: *\nAllow: /\n", sitemap=[404, {}, "no such page"])
        try:
            found = {c for f in site.audit("--no-browser").values() for c in f}
        finally:
            site.close()
        self.assertNotIn("sitemap-missing", found)


if __name__ == "__main__":
    unittest.main()
