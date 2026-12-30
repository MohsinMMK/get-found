"""Rules taken from the official documentation: sitemap files, robots.txt lines, heads and links, questions to the server. Each fault beside something harmless that looks like it."""
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "get-found" / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import audit  # noqa: E402
import seen  # noqa: E402
import site_more  # noqa: E402
import sitemap_more  # noqa: E402
from _common import parse_html, today  # noqa: E402
from robots import Robots  # noqa: E402
from small_site import SmallSite  # noqa: E402

AT = "https://www.example.com/sitemap.xml"
LIMITS = {"sitemap_max_urls": 50000}
NAMES = 'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:image="http://www.google.com/schemas/sitemap-image/1.1" xmlns:video="http://www.google.com/schemas/sitemap-video/1.1" xmlns:news="http://www.google.com/schemas/sitemap-news/0.9"'


def of(root, kind):
    return [e for e in root.iter() if e.tag.rsplit("}", 1)[-1] == kind]


def sitemap(inner, names=NAMES):
    root, iss = ET.fromstring(f"<urlset {names}><url><loc>https://www.example.com/film</loc>{inner}</url></urlset>"), audit.Issues()
    sitemap_more.entries(AT, root, of(root, "url"), LIMITS, iss)
    return {i["code"] for i in iss.items}


def video(inner="<video:content_loc>https://www.example.com/oil.mp4</video:content_loc>"):
    return f"<video:video><video:title>Oiling</video:title>{inner}</video:video>"


def news(title="Mill opens again", language="en", date="2026-12-29"):
    return f"<news:news><news:publication><news:name>Example Post</news:name><news:language>{language}</news:language></news:publication><news:publication_date>{date}</news:publication_date><news:title>{title}</news:title></news:news>"


class SitemapFiles(unittest.TestCase):
    def test_films(self):
        for inner, bad in ((video(), False), (video("<video:content_loc>https://www.example.com/film</video:content_loc>"), True), (video("<video:player_loc>https://www.example.com/player?v=1</video:player_loc>"), False),
                           (video("<video:content_loc>https://www.example.com/watch.html</video:content_loc>"), True), (video("<video:duration>PT3M</video:duration>"), True), (video("<video:duration>180</video:duration><video:rating>4.5</video:rating>"), False),
                           (video("<video:rating>9.5</video:rating>"), True), (video("<video:expiration_date>next May</video:expiration_date>"), True), (video("x" + "<video:tag>oil</video:tag>" * 33), True)):
            self.assertEqual("sitemap-video" in sitemap(inner), bad, inner[:120])
        self.assertIn("sitemap-video-expired", sitemap(video("<video:expiration_date>2025-01-31</video:expiration_date>")))
        self.assertNotIn("sitemap-video-expired", sitemap(video(f"<video:expiration_date>{today().year + 1}-01-31</video:expiration_date>")))

    def test_news(self):
        for entry, bad in ((news(), False), (news("Mill opens again - Example Post"), True), (news("Why the Example Post was right"), False), (news(language="english"), True), (news(language="zh-cn"), False), (news(date="May 4"), True)):
            self.assertEqual("sitemap-news" in sitemap(entry), bad, entry)

    def test_namespaces(self):
        self.assertEqual(sitemap("<image:image><image:loc>https://www.example.com/a.jpg</image:loc></image:image>"), set())
        self.assertIn("sitemap-namespace", sitemap("<image:image><image:loc>https://www.example.com/a.jpg</image:loc></image:image>", NAMES.replace("http://www.google.com/schemas/sitemap-image/1.1", "https://www.google.com/schemas/sitemap-image/1.0")))
        self.assertIn("sitemap-namespace", sitemap("", 'xmlns="http://www.example.com/sitemap"'))
        self.assertIn("sitemap-namespace", sitemap("", 'xmlns="https://www.sitemaps.org/schemas/sitemap/0.9"'))
        self.assertEqual(sitemap("", ""), set())

    def test_a_film_shown_only_abroad(self):
        def look(rule, country):
            root, iss = ET.fromstring(f"<urlset {NAMES}><url><loc>https://www.example.com/film</loc>{video(rule)}</url></urlset>"), audit.Issues()
            sitemap_more.entries(AT, root, of(root, "url"), LIMITS, iss)
            sitemap_more.site_checks("https://www.example.com", {"https://www.example.com/film": {"_countries": country}}, {}, [], iss)
            return {i["code"]: i["severity"] for i in iss.items}.get("sitemap-video-region")
        only = '<video:restriction relationship="allow">{}</video:restriction>'
        self.assertEqual(look(only.format("US"), ["GB"]), "warn")
        self.assertEqual(look(only.format("GB IE"), ["GB"]), None)
        self.assertEqual(look(only.format("US"), []), "info")
        self.assertEqual(look(only.replace("allow", "deny").format("KP"), ["GB"]), None)

    def test_an_index(self):
        def look(*rows):
            root, iss = ET.fromstring(f"<sitemapindex {NAMES}>" + "".join(f"<sitemap><loc>{a}</loc>{f'<lastmod>{d}</lastmod>' if d else ''}</sitemap>" for a, d in rows) + "</sitemapindex>"), audit.Issues()
            sitemap_more.index(AT, of(root, "sitemap"), LIMITS, iss)
            return {i["code"] for i in iss.items}
        self.assertEqual(look(("https://www.example.com/a.xml", "2026-05-14"), ("https://shop.example.com/b.xml", "")), set())
        self.assertIn("sitemap-index-other-site", look(("https://files.other-example.org/a.xml", "")))
        for at, named, bad in (("https://www.example.com/files/index.xml", [], True), ("https://www.example.com/files/index.xml", ["https://www.example.com/a.xml"], False), ("https://www.example.com/index.xml", [], False)):
            root, iss = ET.fromstring(f"<sitemapindex {NAMES}><sitemap><loc>https://www.example.com/a.xml</loc></sitemap></sitemapindex>"), audit.Issues()
            sitemap_more.index(at, of(root, "sitemap"), LIMITS, iss)
            sitemap_more.site_checks("https://www.example.com", {}, {}, named, iss)
            self.assertEqual({i["code"] for i in iss.items}, {"sitemap-index-other-site"} if bad else set(), (at, named))
        self.assertIn("sitemap-bad-lastmod", look(("https://www.example.com/a.xml", "14/05/2026")))
        self.assertIn("sitemap-lastmod-future", look(("https://www.example.com/a.xml", f"{today().year + 1}-05-14")))

    def test_encoding(self):
        for body, bad in ((b'<?xml version="1.0" encoding="UTF-8"?><urlset/>', False), (b"<urlset/>", False), (b'<?xml version="1.0" encoding="ISO-8859-1"?><urlset/>', True), ("https://www.example.com/a".encode("utf-16"), True)):
            iss = audit.Issues()
            sitemap_more.plain_file(AT, body, iss)
            self.assertEqual(bool(iss.items), bad, body[:50])

    def test_dates_of_the_last_build(self):
        def look(stamp, own):
            iss = audit.Issues()
            pages = {f"https://www.example.com/{n}": {"date_modified": own} for n in range(10)}
            sitemap_more.site_checks("https://www.example.com", pages, {u: stamp(n) for n, u in enumerate(pages)}, [], iss)
            return {i["code"]: i["severity"] for i in iss.items}
        self.assertEqual(look(lambda n: f"2026-12-20T03:00:{10 + n}+00:00", "2024-03-01"), {"sitemap-uniform-lastmod": "warn"})
        self.assertEqual(look(lambda n: f"2026-12-{10 + n}", "2024-03-01"), {})


class RobotsLines(unittest.TestCase):
    def test_lines(self):
        def look(text):
            iss = audit.Issues()
            body = text if isinstance(text, bytes) else text.encode()
            site_more.robots_lines(Robots(body.decode("latin-1")), body, iss)
            return {i["code"] for i in iss.items}
        self.assertEqual(look("User-agent: *\nDisallow: /cart/\nDisallow: /account/\n# Crawl-delay: 5\n"), set())
        self.assertEqual(look("User-agent: *\nCrawl-delay: 10\n"), {"robots-line-ignored"})
        self.assertEqual(look("User-agent: *\nDisallow: /backup-2024.zip\n"), {"robots-names-secrets"})
        self.assertEqual(look("User-agent: *\nDisallow: /user/password/\nDisallow: /reset-password\n"), set())  # a form, no secret
        self.assertEqual(look("User-agent: *\nDisallow: /büro/\n"), set())
        self.assertEqual(look("User-agent: *\nDisallow: /büro/\n".encode("latin-1")), {"robots-encoding"})


class PageFrame(unittest.TestCase):
    def look(self, html, noindex=False):
        page = f'<!doctype html><html lang="en"><head><title>Page</title></head><body>{html}</body></html>'
        iss = audit.Issues()
        facts = site_more.page_facts("https://www.example.com/page", parse_html(page), seen.Page(page, [], True), page, noindex, iss)
        return {i["code"] for i in iss.items} | ({"svg-no-title"} if facts["mute_drawing"] else set())

    def test_rules(self):
        for bad, fine, code in (
                ("<script>window.addEventListener('load', () => window.scrollTo(0, 0))</script>", "<script>up.addEventListener('click', () => window.scrollTo(0, 0))</script>", "scroll-reset"),
                ("<script>history.replaceState(null, '', location.pathname)</script>", "<script>history.replaceState(null, '', location.pathname + location.hash)</script>", "scroll-reset"),
                ('<a href="/unsubscribe?email=jane.doe@example.com">Stop</a>', '<a href="mailto:jane.doe@example.com">Mail</a> <a href="/@example.com-news">N</a> <a href="/img/logo@2x.png">Logo</a>', "links-personal-data"),
                ('<form method="get" action="/thanks"><input type="email" name="from"></form>', '<form method="post" action="/thanks"><input type="email" name="from"></form><form action="/search"><input name="q"></form>', "links-personal-data"),
                ("<div data-nosnippet><p>Small print<p>All the rest of the page", "<div data-nosnippet><div>Small print</div></div><p>All the rest</p>", "nosnippet-open"),
                ("<h1>A</h1><h4>B</h4><h2>C</h2><h6>D</h6>", "<h1>A</h1><h2>B</h2><h3>C</h3><h2>D</h2>", "headings-skip"),
                ("<h1>Ten ways to use a small kitchen</h1>" + "".join(f"<h2>{n}. Hang it up</h2><p>Hooks.</p>" for n in range(1, 7)), "<h1>Six ways to use a small kitchen</h1>" + "".join(f"<h2>{n}. Hang it up</h2><p>Hooks.</p>" for n in range(1, 7)), "title-count"),
                ("<p>Round, 60 cm. See the price in your basket.</p><button>Add to basket</button>", "<p>Round, 60 cm. Price: £140. Add two and see the price in your basket fall.</p><button>Add to basket</button>", "price-hidden"),
                ('<video src="blob:https://www.example.com/1"></video>', '<video src="/a.mp4"></video>', "video-no-address"),
                ('<svg width="600" height="300"><path d="M0 0"/></svg>', '<svg width="600" height="300"><title>Plan of the hall</title><path d="M0 0"/></svg><svg width="24"><path/></svg>', "svg-no-title"),
        ):
            self.assertIn(code, self.look(bad), bad)
            self.assertNotIn(code, self.look(fine), fine)

    def test_noindex_and_canonical(self):
        for where, bad in (("https://www.example.com/other", True), ("https://www.example.com/page", False)):
            self.assertEqual("noindex-and-canonical" in self.look(f'<link rel="canonical" href="{where}">', True), bad)


def page(title, body, head="", h1=None):
    return f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{title}</title><meta name="viewport" content="width=device-width, initial-scale=1"><link rel="canonical" href="{{at}}">{head}</head><body><main><h1>{h1 or title}</h1>{body}</main><footer><a href="/about">About us</a></footer></body></html>'


TEXT = "<p>We plane the boards by hand, oil them twice and let them rest for a week before anybody puts a cup on them. {}</p>"
# path: (fault or None, page)
PAGES = {
    "/old-year": ("title-old-year", page("Best wood oils of 2019 compared", TEXT.format("Six oils in one test."))),
    "/history": (None, page("The great flood of 1953 at the mill", TEXT.format("The water stood two metres high."))),
    "/late-src": ("frame-no-src", page("How to reach the workshop", TEXT.format("Bus 7 stops at the door.") + '<iframe data-src="https://maps.example.org/embed?q=mill" title="Map"></iframe>')),
    "/map": (None, page("Our second workshop by the river", TEXT.format("Bus 9 stops there.") + '<iframe src="https://maps.example.org/embed?q=river" loading="lazy" width="400" height="300" title="Map"></iframe>')),
    "/robots-typo": ("robots-name-unknown", page("Notes from the store room", TEXT.format("Oak on the left, ash on the right."), '<meta name="robot" content="noindex">')),
    "/rel-typo": ("rel-unknown", page("Friends of the workshop", TEXT.format("We like these.") + '<a href="https://www.example.org/" rel="no-follow">Example mill</a>')),
    "/one-block": ("text-in-one-block", page("A year with a cherry tree", "<p>" + "The tree stood behind the shed and gave more fruit than we could carry, so we cut it into boards one winter. " * 45 + "</p>")),
    "/writes": ("document-write", page("Opening hours of the yard", TEXT.format("Mondays closed."), "<script>document.write('<script src=\"/old.js\"><\\/script>')</script>")),
    "/plugin": ("needs-plugin", page("Floor plan of the hall", TEXT.format("The plan shows both doors.") + '<object data="/plan.swf" type="application/x-shockwave-flash"></object>')),
    "/film": ("video-no-markup", page("Oiling a table in ten minutes", TEXT.format("Watch how it is done.") + '<video src="/oil.mp4" poster="/oil.png" controls width="640" height="360" preload="none"></video>')),
    "/Wood_Types_And_Uses": (None, page("Wood types and what they are good for", TEXT.format("Oak for tables, ash for handles."))),
    "/all-first": ("priority-on-all", page("Mugs from our kiln", TEXT.format("Twelve colours.") + "".join(f'<img src="/oil.png" width="600" height="400" alt="Mug in glaze {n}" fetchpriority="high">' for n in range(6)))),
    "/one-first": (None, page("Bowls from our kiln", TEXT.format("Six colours.") + "".join(f'<img src="/oil.png" width="600" height="400" alt="Bowl in glaze {n}"{" fetchpriority=high" if not n else ""}>' for n in range(6)))),
    "/odd-file": ("file-type-odd", page("Measuring for curtains", TEXT.format("Six steps.") + '<a href="/files/steps.pages">The six steps for measuring your window</a>')),
    "/plain-file": (None, page("Measuring for blinds", TEXT.format("Five steps.") + '<a href="/pages/steps">The five steps for measuring your window</a>')),
    "/hides": ("flicker-snippet", page("Aprons for the workshop", TEXT.format("Brown canvas."), "<style>.wait{opacity:0!important}</style><script>(function(h){h.className+=' wait';setTimeout(function(){h.className=''},4000)})(document.documentElement)</script>")),
    "/fades": (None, page("Gloves for the workshop", TEXT.format("Thick leather."), "<style>.tip{opacity:0}</style><script>setTimeout(function(){document.documentElement.className+=' ready'},4000)</script>")),
    "/weeks": ("links-relative-date", page("What is on at the yard", TEXT.format("Two talks.") + '<a href="/weeks?week=next">Next week</a>')),
    "/dated-weeks": (None, page("What was on at the yard", TEXT.format("Three talks.") + '<a href="/dated-weeks?week=2026-51">The week before</a>')),
    "/colours": ("links-odd-parameters", page("Buttons of wood and horn", TEXT.format("Red and blue.") + '<a href="/colours?colour=red&amp;colour=blue">Red or blue</a>')),
    "/sizes": (None, page("Buttons of shell", TEXT.format("Small and large.") + '<a href="/sizes?colour=red&amp;size=blue">Red</a>')),
    "/letters": (None, page("Your orders", "<p>Use the link in our last email. If you can't find that email, ring us.</p>")),
    "/oak": (None, page("Oak, our favourite wood", TEXT.format("It is heavy and lasts."))),
}


class MainHeadings(unittest.TestCase):
    """An effect that rolls or splits the letters of the main heading leaves a second copy in the HTML."""
    STYLE = "<style>.wide{display:none}@media(min-width:800px){.wide{display:inline}.small{display:none}}</style>"

    def codes(self, heading, all_read=True):
        iss = audit.Issues()
        seen.heading_twice("https://www.example.com/", seen.Page(f"<html><head>{self.STYLE}</head><body><h1>{heading}</h1></body></html>", [], all_read), iss)
        return {i["code"]: i["severity"] for i in iss.items}

    def test_letters_that_stand_there_twice(self):
        roll = "".join(f"<span><span>{c}</span><span>{c}</span></span>" for c in "Oak tables from the valley.")
        self.assertEqual(self.codes(roll), {"h1-doubled": "warn"})
        self.assertEqual(self.codes(f'<span class="sr-only">Oak tables from the valley.</span><span aria-hidden="true">{roll}</span>', all_read=False), {"h1-doubled": "warn"})
        for fine in ("".join(f"<span>{c}</span>" for c in "Oak tables from the valley."), "".join(f'<span data-letter="{c}"></span><span>{c}</span>' for c in "Oak tables from the valley."),
                     "Bookkeeping for committees in Tennessee", "11223344556677", "Aaaaaaaaaaaaaaaah!"):
            self.assertEqual(self.codes(fine), {}, fine)

    def test_a_text_that_stands_there_twice(self):
        text = "Oak tables from the valley"
        self.assertEqual(self.codes(f"<span>{text}</span><span>{text}</span>"), {"h1-twice": "info"})
        self.assertEqual(self.codes(f"<span>{text}</span><span>{text}</span>", all_read=False), {}, "a stylesheet that wasn't read may hide one of them")
        for fine in (f'<span>{text}</span><span aria-hidden="true">{text}</span>', f'<span class="small">{text}</span><span class="wide">{text}</span>', "Let it snow! Let it snow! Let it snow!", "Location, location, location"):
            self.assertEqual(self.codes(fine), {}, fine)


class HeadsLinksAndServer(unittest.TestCase):
    def test_faults_and_look_alikes(self):
        pages = {k: v.replace("{at}", "{base}" + k) for k, (_, v) in PAGES.items()}
        pages["/"] = page("Example Joinery", TEXT.format("Tables and shelves from Exampletown.") + "".join(f'<a href="{k}">{k[1:].replace("-", " ")}</a> ' for k in [*PAGES, "/tracked", "/moved", "/forge", "/loom", "/old-chair", "/old-stool"])).replace("{at}", "{base}/")
        pages["/about"] = page("About us", TEXT.format("Jane Miller founded the workshop in 1998.")).replace("{at}", "{base}/about")
        pages["/tracked"] = page("Prices for repairs", TEXT.format("An hour costs 60 pounds.") + '<a href="/oak?utm_source=prices&amp;utm_medium=banner">Oak</a>').replace("{at}", "{base}/tracked")
        pages["/moved"] = page("Where we buy our wood", TEXT.format("Two sawmills in the valley."), '<link rel="canonical" href="{base}/gone-for-good">').replace('<link rel="canonical" href="{at}">', "")
        for path, title in (("/forge", "The forge rests until March"), ("/loom", "The big loom under the roof")):  # a pause told with a 301, and a page that moved
            pages[path], pages[path + "-2"] = [301, {"Location": path + "-2"}, ""], page(title, TEXT.format("Come and see.")).replace("{at}", "{base}" + path + "-2")
        for path, target in (("/old-chair", "/chairs/ash"), ("/old-stool", "/oak")):  # one leads to a page that is gone, one to a page that is there
            pages[path] = [301, {"Location": target}, ""]
        pages["/oil.mp4"], pages["/oil.png"] = "film", {"png": [640, 360, 4]}
        site = SmallSite(pages)
        try:
            found = site.audit("--no-browser")
        finally:
            site.close()
        for path, (code, _) in PAGES.items():
            if code:
                self.assertIn(code, found.get(path, {}), path)
            else:
                self.assertFalse({k for k, v in found.get(path, {}).items() if v != "info"} - {"og-title-missing", "og-image-missing", "description-missing"}, path)
        self.assertEqual([u for u, v in found.items() if "redirect-for-a-while" in v], ["/forge"])
        self.assertEqual([u for u, v in found.items() if "redirect-wrong-target" in v], ["/old-chair"])
        self.assertNotIn("page-hidden-until-script", found["/hides"], "one fault, one finding")
        self.assertIn("canonical-bad-target", found["/moved"])
        self.assertIn("links-tracking", {c for v in found.values() for c in v})
        self.assertNotIn("check-not-done", {c for v in found.values() for c in v})


class BareNotFoundPage(unittest.TestCase):
    def test_words_and_ways(self):
        body = page("Example Joinery", TEXT.format("Tables.") + '<a href="/oak">Oak</a>').replace("{at}", "{base}/")
        for answer, bad in (("<html><body>Not Found</body></html>", True), ('<html><head><title>Page not found</title></head><body><h1>This page is gone</h1><a href="/">Home</a></body></html>', False)):
            site = SmallSite({"/": body, "/oak": body.replace("Example Joinery", "Oak"), "/get-found-no-such-page": [404, {}, answer]})
            try:
                found = site.audit("--no-browser")
            finally:
                site.close()
            self.assertEqual("not-found-page-bare" in {c for v in found.values() for c in v}, bad)


if __name__ == "__main__":
    unittest.main()
