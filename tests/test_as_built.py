"""Faults in what crawlers get as it was written: robots.txt, sitemaps, titles, markup. Each stands next to a healthy page that resembles it.
The second half is the technical view of the reading step (asbuilt.py, reading.py show --code)."""
import json
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from small_site import SCRIPTS, SmallSite, png  # noqa: E402

sys.path.insert(0, str(SCRIPTS))
import _common  # noqa: E402
import asbuilt  # noqa: E402
from speed import find_browser  # noqa: E402

TEXTS = [
    "We mend bicycles beside the lock. A repair takes two days in spring and one in winter, and nobody has to book. Take off the bags and tell us what makes the noise.",
    "Hire starts at nine. You get a pump, a map and our number, and the bicycle comes back by six. When it rains we lend you a cape for nothing.",
    "The workshop has two rooms. Wheels are built in the back, where it is quiet, and chains are washed in the front beside the window with the old sign.",
]


def page(path, title, body="", head="", desc=None, text=True):
    words = " ".join(TEXTS) + f" This is what we have to say about {title.lower()}." if text else ""
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{title}</title>'
            f'<meta name="description" content="{desc or title + ": how we do it beside the canal, and when to come by."}"><link rel="canonical" href="{{base}}{path}"><style>img{{max-width:100%;height:auto}}</style>{head}</head>'
            f'<body><nav><a href="/">Home</a></nav><main><h1>{title}</h1><p>{words}</p>{body}</main></body></html>')


def ld(**data):
    return '<script type="application/ld+json">' + json.dumps({"@context": "https://schema.org", **data}) + "</script>"


def crumbs(*steps):
    return ld(**{"@type": "BreadcrumbList", "itemListElement": [{"@type": "ListItem", "position": n, "name": name, "item": "{base}" + path} for n, name, path in steps]})


LONG = "Buy good bicycles, bicycle parts and bicycle clothes online from Canal Bikes in Bath"
PAGES = {
    "/tours": page("/tours", "Tours along the towpath", head=crumbs((1, "Tours", "/tours"), (2, "Home", "/"))),
    "/hire": page("/hire", "Hire by the day", head=crumbs((1, "Home", "/"), (2, "Hire", "/hire"))),
    "/pumps": page("/pumps", LONG + " - Pumps"), "/bells": page("/bells", LONG + " - Bells"), "/locks": page("/locks", LONG + " - Locks"),
    "/news": page("/news", "News from the canal", '<ul><li><a href="/news/flood">The flood in March</a></li><li><a href="/news/swans">Swans on the slipway</a></li></ul><a href="/news/page/2">Older</a>'),
    "/news/page/2": page("/news/page/2", "News from the canal, page 2", '<ul><li><a href="/news/bridge">The new bridge</a></li><li><a href="/news/ice">Ice in January</a></li></ul><a href="/news/page/3">Older</a>', text=False),
    "/news/page/3": page("/news/page/3", "News from the canal, page 3", "<p>That was all.</p>", text=False),
    **{f"/news/{k}": page(f"/news/{k}", t) for k, t in {"flood": "The flood in March", "swans": "Swans on the slipway", "bridge": "The new bridge", "ice": "Ice in January"}.items()},
    "/gallery": page("/gallery", "Pictures of the workshop", '<img src="/a.png" width="600" height="400" alt="IMG_2041.jpg"><img src="/b.png" width="600" height="400" alt="DSC_0077">'),
    "/wheels": page("/wheels", "Wheels built by hand", '<img src="/c.png" width="600" height="400" alt="A wheel in the stand, seen from the side">'),
    "/evening": page("/evening", "An evening on the screen", "<p>Saturday, 6 March 2027, 7 pm</p>", head=ld(**{
        "@type": "Event", "name": "An evening on the screen", "startDate": "2027-03-06T19:00:00+00:00", "location": {"@type": "VirtualLocation", "url": "{base}/evening"}})),
    "/ride": page("/ride", "The ride at Easter", "<p>Sunday, 28 March 2027, 10 am at the lock, 3 Lock Lane, Bath BA1 1AA</p>", head=ld(**{
        "@type": "Event", "name": "The ride at Easter", "startDate": "2027-03-28T10:00:00+01:00",
        "location": {"@type": "Place", "name": "The lock", "address": {"@type": "PostalAddress", "streetAddress": "3 Lock Lane", "addressLocality": "Bath", "postalCode": "BA1 1AA", "addressCountry": "GB"}}})),
    "/a.png": {"png": [600, 400, 1]}, "/b.png": {"png": [600, 400, 2]}, "/c.png": {"png": [600, 400, 3]},
}
SHOP = ld(**{"@type": "LocalBusiness", "@id": "{base}/#shop", "name": "Canal Bikes", "url": "{base}/", "telephone": "01632 960118",
             "address": {"@type": "PostalAddress", "streetAddress": "3 Lock Lane", "addressLocality": "Bath", "postalCode": "BA1 1AA", "addressCountry": "GB"}})
HOME = page("/", "Canal Bikes: repairs and hire in Bath", "<ul>" + "".join(f'<li><a href="{k}">{k.strip("/")}</a></li>' for k in PAGES if "." not in k and "/page/" not in k) + "</ul>", head=SHOP)
ROBOTS = "User-agent: *\nDisallow: /basket/\nAllow: /basket/\nDisallow: /office/\nAllow: /office/map\nSitemap: {base}/sitemap.xml\n"


def alpha_png(w, h, thin):
    """The first `thin` rows are half see-through, the others solid; every filter kind is used."""
    rows, before = b"", bytes(w * 4)
    for y in range(h):
        row, how = b"".join(bytes((x % 256, y % 256, 9, 128 if y < thin else 255)) for x in range(w)), y % 3
        near = (lambda i: row[i - 4] if i >= 4 else 0) if how == 1 else (lambda i: before[i])
        rows += bytes([how]) + (bytes((row[i] - near(i)) & 255 for i in range(len(row))) if how else row)
        before = row
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))  # noqa: E731
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


class OneSiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.site, cls.tmp = SmallSite({"/": HOME, **PAGES}, robots=ROBOTS), tempfile.TemporaryDirectory()
        cls.report = Path(cls.tmp.name) / "a.json"
        subprocess.run([sys.executable, str(SCRIPTS / "audit.py"), cls.site.base, "--no-browser", "--quiet", "--out", str(cls.report.with_suffix(""))], capture_output=True, timeout=120)
        cls.issues = json.loads(cls.report.read_text(encoding="utf-8"))["issues"]

    @classmethod
    def tearDownClass(cls):
        cls.site.close()
        cls.tmp.cleanup()

    def of(self, code):
        return sorted(((i.get("url") or "").replace(self.site.base, ""), i["severity"]) for i in self.issues if i["code"] == code)

    def read(self, *args):
        r = subprocess.run([sys.executable, str(SCRIPTS / "reading.py"), *args], capture_output=True, text=True, timeout=60)
        return r.stdout + r.stderr

    def test_a_rule_that_another_one_cancels(self):
        found = [i["message"] for i in self.issues if i["code"] == "robots-allow-cancels"]
        self.assertEqual(len(found), 1, found)
        self.assertIn("/basket/", found[0])
        self.assertNotIn("/office/", found[0])  # opening one address inside a closed folder is what Allow is for

    def test_breadcrumb_numbered_backwards(self):
        self.assertEqual(self.of("breadcrumb-backwards"), [("/tours", "warn")])

    def test_titles_that_differ_after_the_cut(self):
        self.assertEqual([s for _, s in self.of("titles-boilerplate")], ["warn"])

    def test_a_list_page_after_the_last_one(self):
        self.assertEqual(self.of("empty-list-page"), [("/news/page/3", "warn")])

    def test_file_names_as_alt_text(self):
        self.assertEqual(self.of("alt-file-name"), [("/gallery", "warn")])

    def test_an_event_without_a_place_to_go_to(self):
        self.assertEqual(self.of("event-only-online"), [("/evening", "info")])

    def test_phone_without_country_code(self):
        self.assertEqual([s for _, s in self.of("phone-no-country-code")], ["info"])

    # ---------- the technical view
    def test_the_view_shows_what_was_written(self):
        out = self.read("show", str(self.report), "--code")
        for part in ("Disallow: /basket/", "titles and descriptions side by side", '"telephone": "01632 960118"', "<link rel=\"canonical\"", "content-type: text/html", "already found"):
            self.assertIn(part, out)
        n = 1
        while f"go on with --code --part {n + 1}" in out:
            n += 1
            out = self.read("show", str(self.report), "--code", "--part", str(n))
        self.assertIn("that was the last one", out)
        read = json.loads(self.report.read_text(encoding="utf-8"))["reading"]
        self.assertEqual(len(read["code"]), len([k for k in PAGES if "." not in k]) + 1)

    def test_findings_from_the_view(self):
        rule = "https://developers.google.com/search/docs/crawling-indexing/robots/robots_txt"
        rows = [
            {"page": "/robots.txt", "code": "other-rule", "quote": "Allow: /office/map", "why": "Opens the internal map of the office", "rule": rule},
            {"page": "/ride", "code": "other-rule", "quote": '"startDate": "2027-03-28T10:00:00+01:00"', "why": "The ride starts at ten", "rule": rule, "severity": "warn"},
            {"page": "/robots.txt", "code": "other-rule", "quote": "Disallow: /never-written/", "why": "Not there", "rule": rule},
        ]
        f = self.report.with_name("findings.json")
        f.write_text(json.dumps(rows), encoding="utf-8")
        out = self.read("add", str(self.report), "--file", str(f))
        got = [i for i in json.loads(self.report.read_text(encoding="utf-8"))["issues"] if i.get("by")]
        self.assertEqual(sorted((i["url"].replace(self.site.base, ""), i["severity"]) for i in got), [("/ride", "info"), ("/robots.txt", "info")], out)


    def test_a_doubt_about_an_address_nobody_read(self):
        """A finding may stand on a file or a missing page: the reader can still answer it with a line of the site."""
        report = json.loads(self.report.read_text(encoding="utf-8"))
        report["issues"].append({"item": "sitemap", "severity": "warn", "code": "sitemap-404", "message": "Gone", "url": self.site.base + "/sitemap-old.xml"})
        f = Path(self.tmp.name) / "b.json"
        f.write_text(json.dumps(report), encoding="utf-8")
        f.with_suffix(".texts").write_text(self.report.with_suffix(".texts").read_text(encoding="utf-8"), encoding="utf-8")
        out = self.read("doubt", str(f), "--page", "/sitemap-old.xml", "--code", "sitemap-404", "--quote", "Sitemap: " + self.site.base + "/sitemap.xml", "--why", "robots.txt names another file, not this one")
        self.assertIn("is now a hint", out)


class PartsTests(unittest.TestCase):
    def test_share_of_thin_pixels(self):
        for thin, share in ((0, 0.0), (8, 0.8), (10, 1.0)):
            with self.subTest(thin):
                self.assertAlmostEqual(_common.see_through(alpha_png(300, 10, thin)), share)
        self.assertIsNone(_common.see_through(png(30, 10)))  # no alpha at all
        self.assertIsNone(_common.see_through(b"<html>"))
        self.assertIsNone(_common.see_through(alpha_png(30, 10, 3)[:60]))

    def test_lines_of_a_page(self):
        html = ('<html lang="en"><head><!-- <meta name="robots" content="noindex"> --><meta name="theme-color" content="#fff"><meta property="og:image" content="/x.png">'
                '<script>var a = "<img src=never.png>"</script></head><body><img alt="a > b" src="data:image/png;base64,' + "A" * 900 + '"><script src="/a.js"></script></body></html>')
        lines = asbuilt.page_lines(html, {"content-type": "text/html", "x-robots-tag": "none"}, [{"@context": "x", "@graph": [{"@type": "Person", "name": "B" * 400}]}])
        text = "\n".join(lines)
        self.assertIn("x-robots-tag: none", lines[0])
        self.assertIn('content="/x.png"', text)
        self.assertIn('alt="a > b"', text)
        self.assertIn("/a.js", text)
        self.assertTrue(lines[-1].startswith('markup: {"@type": "Person"'), lines[-1][:80])
        for never in ("noindex", "never.png", "theme-color", "A" * 60, "B" * 200):
            self.assertNotIn(never, text)

    def test_a_huge_page_stays_small(self):
        html = "<html><head></head><body>" + "".join(f'<img src="/{i}.jpg" alt="Bell {i}">' for i in range(4000)) + "</body></html>"
        goods = [{"@type": "Product", "name": f"Bell {i}", "description": "x" * 900} for i in range(400)]
        self.assertLess(sum(map(len, asbuilt.page_lines(html, {}, goods))), asbuilt.ROOM + 400)

    def test_closed_for_maintenance(self):
        import finer
        for text, shut in (("System maintenance is in progress.", True), ("We offer boiler maintenance", False), ("Work in progress on our new boat", False)):
            self.assertEqual(bool(finer.CLOSED.search(text)), shut, text)

    def test_names_are_no_search_words(self):
        import audit
        import seen
        for text, n in (("The show is made possible by the Lock Fund, the Bridge Fund, the Fund for the Towpath, the Barge and Boat Fund, the Swan Fund and the Heron Fund", 0),
                        ("cheap bikes best bikes bikes near me cheap bike repair best bike repair town bikes cheap rental bikes best rental bikes", 1)):
            c = audit.Issues()
            seen.word_lists("https://canalbikes.example/x", seen.Page(f"<body><main><p>We mend bicycles.</p><p>{text}</p></main></body>", [], True), c)
            self.assertEqual(len(c.items), n, text)

    def test_old_reports_are_named(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "a.json"
            f.write_text(json.dumps({"site": "https://canalbikes.example", "issues": []}), encoding="utf-8")
            f.with_suffix(".texts").write_text(json.dumps({"pages": {"https://canalbikes.example/": {"title": "", "description": "", "lines": [], "markup": [], "scripts": []}}}), encoding="utf-8")
            r = subprocess.run([sys.executable, str(SCRIPTS / "reading.py"), "show", str(f), "--code"], capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertNotIn("Traceback", r.stderr)


class ShutTests(unittest.TestCase):
    def test_only_the_notice_is_reported(self):
        notice = '<!doctype html><html lang="en"><head><title>Canal Bikes</title></head><body><h1>We are working on it.</h1><p>System maintenance is in progress. Please try again in a few minutes.</p></body></html>'
        site = SmallSite({"/": notice, "/robots.txt": notice}, robots=notice, sitemap=notice)
        try:
            found = site.audit("--no-browser")
        finally:
            site.close()
        self.assertEqual({c for v in found.values() for c in v}, {"closed-for-now"})


@unittest.skipUnless(find_browser(), "no browser on this computer")
class ScriptErrorTests(unittest.TestCase):
    def test_own_script_that_stops(self):
        site = SmallSite({
            "/": page("/", "Canal Bikes", '<a href="/map">Map</a> <a href="/list">List</a>'),
            "/map": page("/map", "The map of the towpath", '<div id="m"></div><script src="/map.js"></script>'), "/map.js": "document.getElementById('nothing').textContent = 'x';",
            "/list": page("/list", "A list of the bridges", '<div id="m"></div><script src="/list.js"></script>'), "/list.js": "document.getElementById('m').textContent = 'Seven bridges';"})
        try:
            found = site.audit()
        finally:
            site.close()
        self.assertEqual({u: v["script-error"] for u, v in found.items() if "script-error" in v}, {"/map": "info"})


@unittest.skipUnless(find_browser(), "no browser on this computer")
class BrowserLookTests(unittest.TestCase):
    """What only shows when the page is drawn, or when somebody stays on it. Every fault has a page beside it that resembles it."""

    @classmethod
    def setUpClass(cls):
        far = "".join(f"<p>{t}</p>" for t in TEXTS * 9)
        box = "position:fixed;inset:0;background:#fff;z-index:9;padding:40px"
        late = lambda when: ("<script>" + when + f"(() => {{ const d = document.createElement('div'); d.style.cssText = '{box}'; "  # noqa: E731
                             "d.textContent = 'Join our letter and get news from the canal every month, free of charge'; document.body.append(d) }")
        plan = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 400" width="640" height="400"><rect width="640" height="400" fill="#ddd"/></svg>'
        site = SmallSite({
            "/blurred": page("/blurred", "A wardrobe from 1890", '<img src="/little.png" width="720" height="480" alt="Pine wardrobe with two doors"><script src="/prices.js"></script>'),
            "/sharp": page("/sharp", "A chest from 1870", '<img src="/large.png" width="720" height="480" alt="Oak chest"><script src="/lids.3f9a1c.js"></script>'),
            "/put-in": page("/put-in", "The weaving room", "", text=False).replace("<h1>", '<div id="v"></div><script src="/view.1.js"></script><h1>'),
            "/framed": page("/framed", "The dye house", "", text=False).replace("<h1>", '<div id="v" data-picture="/vats.png"></div><script src="/view.2.js"></script><h1>'),
            "/view.2.js": "const v = document.getElementById('v'), i = new Image(1200, 800); i.alt = 'Three vats'; i.src = v.dataset.picture; v.append(i)", "/vats.png": {"png": [1200, 800, 2]},
            "/plan": page("/plan", "Finding your way", '<img src="/ground.svg" width="640" height="400" alt="Plan of the ground floor">'),
            "/first-floor": page("/first-floor", "Finding your way upstairs", '<img src="/upstairs.svg" width="640" height="400" alt="Plan of the first floor">'
                                 "<ul id='k'></ul><script>const a = document.createElement('a'); a.href = '/apple'; a.textContent = 'The apple room'; document.getElementById('k').append(a)</script>"),
            "/apple": page("/apple", "The apple room"),
            "/adults": page("/adults", "Cider from our orchard", "<div style='position:fixed;inset:0;background:#fff;z-index:9;padding:40px'><p>Are you 18 or over? We sell alcohol, and the law makes us ask before you go on.</p><button>Yes, I am</button></div>"),
            "/little.png": {"png": [120, 80, 1]}, "/large.png": {"png": [1440, 960, 1]}, "/loom.png": {"png": [1200, 800, 2]}, "/upstairs.svg": plan, "/ground.svg": [200, {"Content-Type": "text/plain"}, plan],
            "/view.1.js": "const i = new Image(1200, 800); i.alt = 'The loom'; i.src = '/loom.png'; document.getElementById('v').append(i)",
            "/prices.js": [200, {"Cache-Control": "public, max-age=31536000, immutable"}, "window.p = 7"], "/lids.3f9a1c.js": [200, {"Cache-Control": "public, max-age=31536000, immutable"}, "window.l = 7"],
            "/": page("/", "Canal Bikes", "".join(f'<a href="{p}">{t}</a> ' for p, t in {"/blurred": "Wardrobe", "/sharp": "Chest", "/put-in": "Weaving", "/framed": "Dyeing", "/plan": "Plan", "/first-floor": "Upstairs", "/adults": "Cider", "/small": "Small", "/notes": "Notes", "/css": "Style", "/quote": "Quote", "/drawn": "Drawn", "/chart": "Chart"}.items())
                      + far + late("setTimeout") + ", 3500)</script>"),
            "/small": page("/small", "Small print everywhere", head="<style>main p{font-size:9px}</style>"),
            "/notes": page("/notes", "Notes under the table", "<small style='font-size:9px'>Prices with VAT.</small>"),
            "/css": page("/css", "Opening times of the shed", '<div class="t"></div>', head="<style>.t::before{content:'The shed is open on Saturday mornings from nine until noon'}</style>"),
            "/quote": page("/quote", "A word from a rider", "<q class='t'>They mended it while I waited</q>", head="<style>.t::before{content:'\\201C'}</style>"),
            "/drawn": page("/drawn", "Our prices on a board", "<canvas id='c' width='360' height='200'></canvas><script>const g=document.getElementById('c').getContext('2d');['Puncture repair nine pounds','Brake cable fourteen pounds','Chain cleaning eleven pounds','Wheel truing twenty pounds'].forEach((t,i)=>g.fillText(t,10,20+30*i))</script>"),
            "/chart": page("/chart", "Repairs in each month", "<canvas id='c' width='360' height='200'></canvas><script>const g=document.getElementById('c').getContext('2d');['Jan','Feb','Mar','40','80'].forEach((t,i)=>g.fillText(t,10,20+30*i))</script>")})
        try:
            cls.found = site.audit()
        finally:
            site.close()

    def test_letters_too_small_to_read(self):
        self.assertIn("text-too-small", self.found["/small"])
        self.assertNotIn("text-too-small", self.found.get("/notes", {}))

    def test_words_that_only_the_stylesheet_has(self):
        self.assertIn("text-in-css", self.found["/css"])
        self.assertNotIn("text-in-css", self.found.get("/quote", {}))

    def test_words_drawn_as_a_picture(self):
        self.assertIn("text-in-canvas", self.found["/drawn"])
        self.assertNotIn("text-in-canvas", self.found.get("/chart", {}))

    def test_pictures_scripts_and_links(self):
        for path, code in (("/blurred", "image-blurry"), ("/put-in", "main-image-late"), ("/framed", "main-image-late"), ("/blurred", "cache-no-version"), ("/plan", "image-broken")):
            self.assertIn(code, self.found.get(path, {}), path)
            self.assertEqual(sorted(u for u, v in self.found.items() if code in v), ["/framed", "/put-in"] if code == "main-image-late" else [path], code)
        self.assertNotIn("orphan-page", {c for v in self.found.values() for c in v})  # /apple has only a link that a script writes

    def test_a_box_that_waits(self):
        self.assertIn("full-screen-popup", self.found["/"])
        self.assertFalse([u for u, v in self.found.items() if u not in ("", "/") and "full-screen-popup" in v])

if __name__ == "__main__":
    unittest.main()
