"""One page per fault and one per look-alike (small_sites.json), audited together as two sites; what needs a site of its own gets one."""
import json
import re
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from small_site import SCRIPTS, SmallSite  # noqa: E402

sys.path.insert(0, str(SCRIPTS))
import behind  # noqa: E402
import checks  # noqa: E402

DATA = json.loads((Path(__file__).resolve().parent / "small_sites.json").read_text(encoding="utf-8"))
# What comes only from so many test pages on one site: same titles, same text, dates in the sitemap that nobody chose
TOGETHER = {"title-duplicate", "description-duplicate", "near-copy-pages", "pages-from-one-sentence", "og-image-same", "orphan-page", "titles-one-word", "canonical-shared", "lastmod-datemodified-mismatch"}


def whole(v):
    if isinstance(v, str):
        return re.sub(r"§(\d+)§", lambda m: DATA["parts"][int(m.group(1))], v)
    if isinstance(v, list):
        return [whole(x) for x in v]
    return {k: whole(x) for k, x in v.items()} if isinstance(v, dict) else v  # or a function that answers a request


def audited(pages, *args, **kw):
    site = SmallSite(whole(pages), **kw)
    try:
        return site.audit(*args)
    finally:
        site.close()


class SmallSitesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        jobs = {name: ({**DATA["pages"], **DATA[name]["pages"], "/": DATA[name]["home"]}, {}) for name in ("faults", "fine")}
        for k, s in DATA["alone"].items():
            jobs[k] = ({p: v for p, v in {**DATA["pages"], **s["pages"]}.items() if p not in s["without"]}, {"robots": whole(s["robots"]), "sitemap": whole(s["sitemap"])})
        with ThreadPoolExecutor(8) as pool:
            cls.found = dict(zip(jobs, pool.map(lambda j: audited(j[0], **j[1]), jobs.values())))

    def test_each_fault_is_named_on_its_page(self):
        for k, paths in DATA["faults"]["main"].items():
            got = {c for p in paths for c in self.found["faults"].get(p, {})}
            for code in DATA["faults"]["expect"][k]:
                with self.subTest(site=k, code=code):
                    self.assertIn(code, got)

    def test_look_alikes_get_no_warning(self):
        for k, paths in DATA["fine"]["main"].items():
            with self.subTest(site=k):
                self.assertEqual({c: s for p in paths for c, s in self.found["fine"].get(p, {}).items() if s != "info" and c not in TOGETHER}, {})

    def test_faults_of_a_whole_site(self):
        for k, s in DATA["alone"].items():
            got = {c for codes in self.found[k].values() for c in codes}
            for code in s["expect"]:
                with self.subTest(site=k, code=code):
                    self.assertIn(code, got)


def who(request):
    ua = request.headers.get("User-Agent") or ""
    return "pictures" if "Googlebot-Image" in ua else "google" if "Googlebot" in ua else "phone" if "iPhone" in ua or "Android" in ua else "computer"


class VisitorTests(unittest.TestCase):
    """What the server sends to Google's crawler, to phones, and to a browser set to another language (visitors.py)."""
    PATH = "/city-bike"

    @classmethod
    def setUpClass(cls):
        text = whole(DATA["pages"]["/prices"]).replace("/prices", cls.PATH).replace("Prices for repairs and rentals", "City bike with five gears")
        cls.html = text.replace("</main>", "<p>" + " ".join(f"gear{i} brake{i} saddle{i}" for i in range(40)) + "</p></main>")
        html, cut = cls.html, text[:text.index("<p>", text.index("<main>"))] + "<p>Please open this page on a computer.</p></main></body></html>"
        german = re.sub(r"(?s)<main>.*</main>", "<main><h1>Stadtrad mit fünf Gängen</h1><p>" + "Wir reparieren und vermieten Räder in einer kleinen Werkstatt am Kanal, und jedes Rad wird von Hand geprüft, bevor es das Haus verlässt. " * 4 + "</p></main>", html).replace('lang="en"', 'lang="de"').replace("<title>City bike", "<title>Stadtrad")
        turns = {"n": 0}

        def flaky(r):
            turns["n"] += 1
            return [500, {}, "error"] if turns["n"] % 2 == 0 else html
        no_entry = [403, {}, "Forbidden"]
        only = lambda name, other, usual=html: lambda r: other if who(r) in name else usual  # noqa: E731
        g, both = ("google",), ("google", "phone")
        home = [302, {"Location": "{base}/"}, ""]
        robot = "User-agent: *\nAllow: /\nSitemap: {base}/sitemap.xml\n"
        linked = html.replace("</main>", "".join(f'<p><a href="/x{n}">Repairs of kind {n}</a></p>' for n in range(5)) + "</main>")
        cls.cases = {  # name: (page, the code that must appear, more for the site)
            "refused": (only(g, no_entry), "googlebot-refused", {}), "noindex": (only(g, [200, {"X-Robots-Tag": "noindex"}, html]), "noindex-for-some", {}),
            "title": (only(g, html.replace("<title>City bike with five gears", "<title>Cheap bikes best bikes")), "head-differs", {}), "away": (only(g, home), "sent-elsewhere", {}), "phones-away": (only(both, home), "sent-elsewhere", {}),
            "links": (only(g, html.replace("</main>", '<p><a href="https://slots.example/">casino bonus</a> <a href="https://pills.example/">cheap pills</a></p></main>')), "links-only-for-google", {}),
            "words": (only(g, html.replace("</main>", "<p>" + "cheap city bike hire in every town near you today " * 8 + "</p></main>")), "bot-sees-different", {}),
            "phones-less": (only(both, cut), "mobile-less-content", {}), "phones-refused": (only(("phone",), no_entry), "phone-refused", {}),
            "phones-links": (only(both, linked.replace('<a href="/x', '<a data-to="/x'), linked), "mobile-less-content", {}),
            "vary": (only(both, html.replace("</main>", "<p>Ring us from here, one tap is enough to reach the workshop.</p></main>")), "vary-missing", {}),
            "language": (lambda r: german if (r.headers.get("Accept-Language") or "").startswith("de") else html, "language-same-address", {}), "flaky": (flaky, "answers-fail-at-times", {}),
            "picture": (html.replace("</main>", '<img src="/img/hot.png" alt="A tour bike" width="1200" height="675"></main>'), "images-refused-to-google", {"/img/hot.png": only(("pictures",), no_entry, {"png": [1200, 675, 9]})}),
            "robots": (html, "robots-other-for-google", {"/robots.txt": only(g, [503, {}, ""], robot)}),
            "cookie": (lambda r: html if "seen=1" in (r.headers.get("Cookie") or "") else [200, {"Set-Cookie": "seen=1; Path=/"}, re.sub(r"(?s)<main>.*</main>", "<main><h1>One moment</h1><p>Please switch on cookies to go on.</p></main>", html)], "cookies-needed", {}),
            "same-for-all": (html, None, {}),
        }
        run = lambda c: audited({**DATA["pages"], "/": whole(DATA["pages"]["/about"]).replace("/about", "/").replace("</main>", f'<a href="{cls.PATH}">City bike</a></main>'), cls.PATH: c[0], **c[2]}, "--probe-bots")  # noqa: E731
        with ThreadPoolExecutor(8) as pool:
            cls.found = dict(zip(cls.cases, pool.map(run, cls.cases.values())))

    def test_each_difference_is_named(self):
        for name, (_, code, _) in self.cases.items():
            with self.subTest(case=name):
                got = {**self.found[name].get("", {}), **self.found[name].get(self.PATH, {})}
                if code:
                    self.assertIn(code, got)
                else:
                    self.assertEqual(sorted(set(got) & {c for _, c, _ in self.cases.values()}), [])

    def test_what_google_and_phones_both_get_is_no_cloaking(self):
        for name in ("phones-less", "phones-away", "vary"):
            self.assertFalse({"bot-sees-different", "bot-sees-less"} & set(self.found[name].get(self.PATH, {})), name)
        self.assertEqual((self.found["phones-away"][self.PATH]["sent-elsewhere"], self.found["away"][self.PATH]["sent-elsewhere"]), ("warn", "error"))


class SeenOnRealSitesTests(unittest.TestCase):
    """False alarms from practice runs on real sites, rebuilt small. None may come back."""

    @classmethod
    def setUpClass(cls):
        text = whole(DATA["pages"]["/prices"])
        words_ = "Oak frames, steel frames, gravel tyres, road tyres, mudguards, racks, lights, bells, locks, pumps, saddles, grips, pedals, chains, brakes and baskets for every size of bike"
        list_ = "".join(f"<li><a href='/prices?part={i}'>{w.strip()}</a></li>" for i, w in enumerate(words_.split(",")))
        review = "Friendly workshop that repaired my old touring bike within two days for a fair price"
        ld = lambda o: '<script type="application/ld+json">' + json.dumps({"@context": "https://schema.org", **o}) + "</script>"  # noqa: E731
        job = {"@type": "JobPosting", "title": "Bike mechanic", "description": "<p>" + "Repair bikes, talk to customers and keep the stock in order. " * 6 + "</p>", "datePosted": "2026-12-01", "validThrough": "2027-02-01T00:00",
               "hiringOrganization": {"@type": "Organization", "name": "Canal Workshop"}, "jobLocation": {"@type": "Place", "address": {"@type": "PostalAddress", "addressLocality": "Leeds", "addressCountry": "GB"}}}
        more = {  # path: (what stands at the end of <main>, the codes that must not come)
            "/menu-closed": (f"<div class='filter-panel' style='height:0;overflow:hidden'><p>{words_}</p><ul>{list_}</ul></div>", {"hidden-text", "text-not-visible"}),
            "/address-from-a-template": ("<script>function go(lang){window.location.href=`/${lang}/start`}</script>", {"script-redirect"}),
            "/newsletter": ("<form action='/join' method='post'><h2>Sign up for news</h2><label>Name <input name='name'></label><label>Email <input type='email' name='email'></label><label>Password <input type='password' name='pw'></label>"
                            "<label>Town <input name='town'></label><label>Phone <input name='phone'></label><label>Bike <input name='bike'></label><button>Join</button></form>", {"login-instead-of-page"}),
            "/linked-full-stop": ("<p>See <a href='https://trail.example/map'>the trail map</a><a href='https://trail.example/map'>.</a></p>", {"hidden-links"}),
            "/picture-with-caption": ("<div style='position:relative'><img src='/img/a.png' alt='A tour' width='400' height='225'><div class='lightbox__content' style='position:absolute;z-index:-1'><p>Read the <a href='https://trail.example/a'>trail report"
                                      "</a>, the <a href='https://club.example/b'>club diary</a> and <a href='https://www.instagram.com/p/x'>our photos</a>.</p></div></div>", {"hidden-links"}),
            "/jumps": ("<p><a href='#footer'>To the footer</a> <a href='#menu'>Menu</a></p><script>addEventListener('hashchange',function(){fetch('/part'+location.hash).then(r=>r.text()).then(t=>{document.querySelector('main').innerHTML=t})})</script>",
                       {"content-behind-hash"}),
            "/contents-list": (f"<style>@media (max-width:700px){{.toc{{display:none}}}}</style><div class='toc'><ul>{list_}</ul></div>", {"text-hidden-on-phones"}),
            "/job-closed": ("<h2>Bike mechanic</h2><p>Bike mechanic in Leeds at Canal Workshop. This position has been filled and we no longer accept applications.</p>" + ld(job), {"job-no-apply"}),
        }
        cls.quiet = {k: codes for k, (_, codes) in more.items()}
        page = lambda k, end: text.replace("/prices", k).replace("Prices for repairs and rentals", k.strip("/").replace("-", " ").capitalize() + " at the workshop").replace("</main>", end + "</main>")  # noqa: E731
        pages = {**DATA["pages"], **{k: page(k, end) for k, (end, _) in more.items()}, "/reviews-by-script": page("/reviews-by-script", "<h2>City bike</h2><div class='reviews-widget'></div><script src='/js/reviews.js'></script>"
                 + ld({"@type": "Product", "name": "City bike", "review": {"@type": "Review", "author": {"@type": "Person", "name": "Ann Lee"}, "reviewBody": review}})),
                 "/reviews-nowhere": page("/reviews-nowhere", "<h2>City bike</h2>" + ld({"@type": "Product", "name": "City bike", "review": {"@type": "Review", "author": {"@type": "Person", "name": "Ann Lee"}, "reviewBody": review}})), "/js/reviews.js": "/* loads the reviews */"}
        pages["/"] = whole(DATA["pages"]["/about"]).replace("/about", "/").replace("</main>", "".join(f'<p><a href="{k}">{k.strip("/")}</a></p>' for k in [*more, "/reviews-by-script", "/reviews-nowhere"]) + "</main>")
        cls.found = audited(pages, robots="User-agent: *\nDisallow: /webresource.*\nSitemap: {base}/sitemap.xml\n")

    def test_no_alarm(self):
        for path, codes in self.quiet.items():
            with self.subTest(page=path):
                self.assertEqual(codes & set(self.found.get(path, {})), set())
        self.assertNotIn("robots-rule-regex", self.found.get("", {}))

    def test_reviews_a_widget_brings_are_a_hint(self):
        self.assertEqual([self.found[p].get("markup-not-on-page") for p in ("/reviews-by-script", "/reviews-nowhere")], ["info", "warn"])


class CompressionTests(unittest.TestCase):
    def test_only_a_real_server_without_gzip(self):
        answer = lambda h: mock.Mock(ok=True, headers=h)  # noqa: E731
        for host, headers, want in (("shop.example", {"server": "x"}, 1), ("shop.example", {"content-encoding": "br"}, 0), ("127.0.0.1:8000", {"server": "x"}, 0), ("shop.test", {"server": "x"}, 0)):
            got = mock.Mock()
            with self.subTest(host=host, headers=headers), mock.patch.object(behind, "fetch", return_value=answer(headers)):
                behind.uncompressed({f"https://{host}/": {"html_bytes": 90_000}}, got)
                self.assertEqual(got.add.call_count, want)


class BySignalTests(unittest.TestCase):
    """Checks that look for what a page does, not for the wording of one example. Each fault stands beside pages that only look like it."""

    @classmethod
    def setUpClass(cls):
        text = whole(DATA["pages"]["/prices"])
        start, end = text.index("<main>") + 6, text.index("</main>")
        story = "The workshop has stood beside the lock since the canal was cut, and the doors are still the ones the first owner hung. We repair what people bring us, from racing frames to delivery trikes. "
        link = lambda n: "".join(f"<li><a href='https://partner{i}.example/'>Partner number {i} and what they sell</a></li>" for i in range(n))  # noqa: E731
        job = lambda k, words_: f"<h1>{k}</h1><p>{words_}</p><p>{story * 2}</p>" + '<script type="application/ld+json">' + json.dumps({  # noqa: E731
            "@context": "https://schema.org", "@type": "JobPosting", "title": k, "description": f"<p>{words_}</p><p>{story * 2}</p>", "datePosted": "2026-12-01", "validThrough": "2027-02-01T00:00", "jobLocationType": "TELECOMMUTE",
            "applicantLocationRequirements": {"@type": "Country", "name": "GB"}, "hiringOrganization": {"@type": "Organization", "name": "Canal Bikes"}}) + "</script>"
        script = lambda k, js, box="<div id='box'></div>": f"<h1>{k}</h1><p>{story * 2}</p>{box}<script>{js}</script>"  # noqa: E731
        welsh = ["Mae'r gweithdy ar agor bob dydd heblaw dydd Sul", "Gallwch adael eich beic wrth y drws gwyrdd", "Rydym yn trwsio pob math o feiciau yma"]
        english = ["The workshop is open every day except Sunday", "You can leave your bike by the green door", "We repair every kind of bicycle here"]
        dates = "".join(f"<a href='/prices?day={i}'>{i} May</a>" for i in range(1, 11))
        cls.cases = {  # path: (main text, code, severity; None = must not come)
            "/quiet-box": (f"<h1>Our story</h1><div data-nosnippet><p>Offer until May.</p><p>{story * 4}</p>", "nosnippet-main", "warn"),
            "/quiet-line": (f"<h1>Our house</h1><p data-x>{story * 3}</p><div data-nosnippet><p>{story}</p></div>", "nosnippet-main", None),
            "/two-tongues": ("<h1>Welcome</h1>" + "".join(f"<p>{a}</p><p lang='cy'>{b}</p>" for a, b in zip(english, welsh)), "languages-side-by-side", "info"),
            "/one-tongue": (f"<h1>Welcome back</h1><p>{story}</p><p lang='cy'>{welsh[0]}</p><p>{story}</p><ul><li lang='de'>Deutsch</li><li lang='fr'>Français</li></ul>", "languages-side-by-side", None),
            "/job-two-days": (job("Bookkeeper", "You work with us in the workshop on Mondays and Thursdays, and do the remaining days from home."), "job-not-remote", "warn"),
            "/job-week": (job("Translator", "Every other week you join us for a day at our Leeds studio, and that is part of the job."), "job-not-remote", "warn"),
            "/job-home": (job("Proofreader", "You work from home all the time. If you like, come by on Fridays for a coffee in the workshop. The shop is open from Monday to Saturday for visitors."), "job-not-remote", None),
            "/friends": (f"<h1>Friends of the workshop</h1><p>Paste our banner on your website, and in exchange you get a place on this list.</p><ul>{link(5)}</ul><p>{story}</p>", "link-exchange", "warn"),
            "/stockists": (f"<h1>Where to buy our bags</h1><p>These shops sell them. Is a link broken? Tell us and we will remove it.</p><ul>{link(5)}</ul><p>{story}</p>", "link-exchange", None),
            "/broken": ("<h1>Oops, this could not be loaded</h1><p>Please try again later.</p>", "soft-404-page", "warn"),
            "/about-errors": (f"<h1>What to do when a gear shift goes wrong</h1><p>{story * 3}</p><p hidden>Something went wrong, please try again.</p>", "soft-404-page", None),
            "/busy": (script("Busy", "function wait(ms){var end=Date.now()+ms;while(Date.now()<end){}} var pause=900; var t0=performance.now(); while(performance.now()-t0<pause){Math.random()}"), "long-task", "warn"),
            "/slices": (script("Slices", "async function work(q){const t=performance.now();while(q.length&&performance.now()-t<8){q.pop()()}} for(var i=0;i<5000;i++){window.x=i}"), "long-task", None),
            "/remembered": (script("Your season", "var pick=sessionStorage['season-choice'];if(pick){document.getElementById('box').innerHTML='<h2>'+pick+'</h2><p>All rides for this season</p>'}"), "content-from-storage", "info"),
            "/theme": (script("Night view", "var t=localStorage.getItem('theme');if(t){document.body.insertAdjacentHTML('beforeend','<i></i>')} var c=localStorage.getItem('rides');if(!c){fetch('/rides.json').then(r=>r.json()).then(d=>{box.innerHTML=d.html})}else{box.innerHTML=c}"), "content-from-storage", None),
            "/days": (f"<h1>Ride days</h1><style>.days a{{margin-right:3px;font:14px/16px Arial}}</style><div class='days'>{dates}</div><p>{story * 2}</p>", "tap-targets-small", "info"),
            "/days-roomy": (f"<h1>Ride days with room</h1><style>.room a{{display:inline-block;padding:14px 10px}}</style><div class='room'>{dates}</div><p>{story * 2}</p>", "tap-targets-small", None),
            "/own-canonical": (script("Own canonical", "var c=document.querySelector('link[rel=\"canonical\"]');c.setAttribute('href',location.origin+'/'+location.hash.slice(1))"), "canonical-by-script", "info"),
            "/same-canonical": (script("Same canonical", "var c=document.querySelector('link[rel=\"canonical\"]');c.href=location.origin+location.pathname"), "canonical-by-script", None),
        }
        page = lambda k, main: (text[:start] + main + text[end:]).replace("/prices", k).replace("Prices for repairs and rentals", k.strip("/").replace("-", " ").capitalize() + " at the workshop")  # noqa: E731
        pages = {**DATA["pages"], **{k: page(k, main) for k, (main, _, _) in cls.cases.items()}, "/cider": lambda r: page("/cider", f"<h1>Cider ride</h1><p>{story * 3}</p>") if "old=1" in (r.headers.get("Cookie") or "") else [302, {"Location": "/age-check?to=/cider"}, ""],
                 "/age-check": page("/age-check", f"<h1>How old are you?</h1><p>{story}</p>"), "/spring": [302, {"Location": "/about"}, ""]}
        pages["/"] = whole(DATA["pages"]["/about"]).replace("/about", "/").replace("</main>", "".join(f'<p><a href="{k}">{k.strip("/").replace("-", " ")}</a></p>' for k in [*cls.cases, "/cider", "/spring"]) + "</main>")
        cls.found = audited(pages)

    def test_faults_and_look_alikes(self):
        for path, (_, code, severity) in self.cases.items():
            with self.subTest(page=path, code=code):
                self.assertEqual(self.found.get(path, {}).get(code), severity)

    def test_a_gate_that_asks_for_a_cookie(self):
        self.assertEqual(self.found["/cider"].get("redirect-to-gate"), "warn")
        self.assertNotIn("redirect-to-gate", self.found.get("/spring", {}))


class RealSiteTests(unittest.TestCase):
    """What an independent check of real sites found wrong with the audit, rebuilt on a made-up site."""

    @classmethod
    def setUpClass(cls):
        text = whole(DATA["pages"]["/prices"])
        start, end = text.index("<main>") + 6, text.index("</main>")
        story = "The workshop has stood beside the lock since the canal was cut, and the doors are still the ones the first owner hung. We repair what people bring us, from racing frames to delivery trikes. "
        page = lambda k, main, lang="en", head="": (text[:start] + main + text[end:]).replace("/prices", k).replace("Prices for repairs and rentals", k.strip("/").replace("/", " ").replace("-", " ").capitalize() + " at the workshop").replace(  # noqa: E731
            '<html lang="en">', f'<html lang="{lang}">').replace("</head>", head + "</head>")
        towns = "".join(f"<tr><td>Maker {i}</td><td>Town{i * 7}</td><td>{i * 13} people</td><td>since {1950 + i}</td></tr>" for i in range(60))
        both = '<link rel="alternate" hreflang="en" href="{base}/en/makers"><link rel="alternate" hreflang="nb" href="{base}/no/makers">'
        door = """<!doctype html><html><head><meta charset="utf-8"><title>Canal Bikes</title><script>var l = navigator.language.slice(0, 2); location = "/" + (l == "nb" ? "no" : "en") + "/";</script>
<noscript><meta http-equiv="refresh" content="0; url={base}/en/"></noscript></head><body><p><a href="/en/">Click here</a> to go on.</p></body></html>"""
        inner = json.dumps({"@context": "https://schema.org", "@type": "WebPage", "name": "Home", "url": "{base}/en/", "isPartOf": {"@type": "WebSite", "name": "Canal Bikes", "url": "{base}/"},
                            "about": {"@type": "Organization", "name": "Canal Bikes", "url": "{base}/", "sameAs": ["https://www.wikidata.org/wiki/Q42"]}})
        front = page("/en/", f"<h1>Canal Bikes, repairs beside the lock</h1><p>{story * 4}</p>" + "".join(f'<p><a href="{k}">{k}</a></p>' for k in ("/en/makers", "/no/makers", "/no/no/shop", "/no/no/bags", "/no/no/tyres", "/en/talks", "/en/film")))
        front = front.replace("</head>", f'<script type="application/ld+json">{inner}</script></head>')
        cls.found = audited({**{k: v for k, v in DATA["pages"].items() if "." in k}, "/": door, "/en/": front,
                             "/en/makers": page("/en/makers", f"<h1>Our makers</h1><table>{towns}</table>", head=both), "/no/makers": page("/no/makers", f"<h1>Produsenter</h1><table>{towns}</table>", "nb", both),
                             **{f"/no/no/{k}": page(f"/no/no/{k}", f"<h1>All {k}</h1><p>{k} {story * 2}</p>") for k in ("shop", "bags", "tyres")},
                             "/en/talks": page("/en/talks", f'<h1>Talks</h1><p><a href="https://www.eventbrite.co.uk/e/lock-day-1?aff=oddtdtcreator">Book the lock day</a></p><p>{story}</p>'),
                             "/en/film": page("/en/film", f'<h1>Film</h1><video src="/i/ride.mp4" autoplay muted></video><img src="/i/a.jpg" alt="A bike" loading="lazy" width="1200" height="600"><p>{story * 2}</p>')})

    def test_an_empty_door_is_one_finding(self):
        self.assertEqual({k: v for k, v in self.found.get("/", {}).items() if v != "info"}, {"page-only-forwards": "warn"})

    def test_markup_inside_other_markup_counts(self):
        self.assertFalse({"org-missing", "sameas-missing", "website-missing"} & {c for codes in self.found.values() for c in codes})

    def test_language_versions(self):
        self.assertFalse({"near-copy-pages", "endless-addresses"} & {c for codes in self.found.values() for c in codes})

    def test_links_and_pictures(self):
        self.assertNotIn("affiliate-links-unmarked", self.found.get("/en/talks", {}))
        self.assertNotIn("main-image-lazy", self.found.get("/en/film", {}))


class SourceTests(unittest.TestCase):
    def test_every_code_the_scripts_use_has_an_official_page(self):
        known = {c for codes in checks.SOURCES.values() for c in codes}
        ids = {s["id"] for s in json.loads((SCRIPTS.parent / "references" / "sources.json").read_text(encoding="utf-8"))["sources"]}
        self.assertEqual(set(checks.SOURCES) - ids, set())
        for name in ("scripted", "seen", "reach", "visitors", "spam", "behind", "markup_use", "onpage", "asked", "painted", "markup_more", "markup_far", "sitemap_more", "site_more"):
            used = set(re.findall(r'"([a-z][a-z0-9]*(?:-[a-z0-9]+)+)",\s*f?"(?=[A-Z{\'\d])', (SCRIPTS / f"{name}.py").read_text(encoding="utf-8")))
            with self.subTest(module=name):
                self.assertGreater(len(used), 3)
                self.assertEqual(used - known - {"check-not-done"}, set())  # what the audit says about itself rests on no page


if __name__ == "__main__":
    unittest.main()
