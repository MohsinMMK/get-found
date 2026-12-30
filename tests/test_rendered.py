"""What a real browser shows of a page (rendered.py), and the reading step (reading.py). The first part needs Chrome, Edge or Chromium."""
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from small_site import SCRIPTS, SmallSite  # noqa: E402

sys.path.insert(0, str(SCRIPTS))
import painted  # noqa: E402
import reading  # noqa: E402
import rendered  # noqa: E402
from speed import find_browser  # noqa: E402

BODY = ("<p>We mend bicycles next to the lock and hire them out by the day. A repair takes two days in spring and one in winter, and nobody has to book. "
        "Bring the lock with the key, take off the bags and tell us what makes the noise. We ring you before we change anything that costs more than forty pounds.</p>"
        "<p>Hire starts at nine. You get a pump, a map and our number, and the bicycle comes back by six. In the rain we lend you a cape for nothing.</p>")


def page(path, title, body=BODY, head="", canonical=None):
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{title}</title>'
            f'<link rel="canonical" href="{canonical or "{base}" + path}">{head}</head><body><nav><a href="/">Home</a></nav><main><h1>{title}</h1>{body}</main></body></html>')


late = "<script>setTimeout(() => {{ {} }}, 700)</script>".format
PAINTED = "<script>requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(() => { room.style.height = '400px' }, 500)))</script>"  # only what was seen can jump
SEEN = {  # page: (code, severity) that only a browser can see
    "canonical": (page("/canonical", "Hire by the day", BODY + late("document.querySelector('link[rel=canonical]')['hr' + 'ef'] = '/title'")), "canonical-by-script", "warn"),
    "robots": (page("/robots", "Repairs in winter", BODY + late("const m = document.createElement('me' + 'ta'); m.name = 'rob' + 'ots'; m.content = 'no' + 'index'; document.head.append(m)")), "noindex-by-script", "warn"),
    "title": (page("/title", "How to oil a chain without a mess", BODY + late("document['ti' + 'tle'] = 'Canal Bikes'")), "title-by-script", "warn"),
    "away": (page("/away", "Our old price list", BODY + late("window['loca' + 'tion'].href = '/title'")), "script-redirect", "warn"),
    "jump": (page("/jump", "Tours along the canal", "<div id=room></div>" + BODY + PAINTED), "banner-pushes-text", "info"),
    "box": (page("/box", "Lights and locks", BODY + late("const d = document.createElement('div'); d.className = 'lay'; d.textContent = 'Ten per cent off when you join our letter today'; document.body.append(d)"),
                 head="<style>.lay{position:fixed;inset:0;background:#fff;z-index:9}</style>"), "full-screen-popup", "info"),
    "busy": (page("/busy", "Wheels built by hand", BODY + late("const t = performance['no' + 'w'](); let n = 0; while (performance['no' + 'w']() - t < 1500) n++")), "long-task", "info"),
    "less": (page("/less", "A map of the towpath", '<section id="cut">' + BODY + "</section><p>The map hangs in the window and is free. Take one for a friend as well, we print them in the shop.</p>" + late("if (innerWidth < 700) cut.remove()")), "text-removed-by-script", "info"),
    "more": (page("/more", "Our workshop in pictures", "<p>Two rooms and a yard.</p><div id=in></div>" + late("document.getElementById('in').textContent = '" + "The second room smells of rubber and has a bench for people who want to learn. " * 6 + "'")), "text-only-by-script", "info"),
}
FINE = {  # nothing to say about these
    "same": page("/same", "Opening hours", BODY + late("document.querySelector('link[rel=canonical]').href = location.origin + '/same'; document.title = '(1) ' + document.title")),
    "room": page("/room", "Saddles for long days", '<div style="height:300px" id=ad></div>' + BODY + late("ad.textContent = 'Sale of saddles from Monday'")),
    "cookies": page("/cookies", "Child seats", BODY + late("const d = document.createElement('div'); d.className = 'lay'; d.textContent = 'We use cookies. Accept all, or choose which'; document.body.append(d)"), head="<style>.lay{position:fixed;inset:0;background:#fff;z-index:9}</style>"),
    "menu": page("/menu", "Tandems", BODY + '<div class="lay" hidden>Menu with all the pages of our shop</div>', head="<style>.lay{position:fixed;inset:0}[hidden]{display:none}</style>"),
    "table": page("/table", "Tyre sizes", BODY + '<div style="overflow-x:auto"><table style="width:900px"><tr><td>28</td><td>622</td></tr></table></div>'),
}


MOVES = "<script>const own = {own!r}, says = navigator.language.slice(0, 2); if ({when}) location.replace(own === 'en' ? '/de/hire' : '/en/hire')</script>"


@unittest.skipUnless(find_browser(), "no browser on this computer")
class LanguageTests(unittest.TestCase):
    def test_only_who_is_really_sent_on(self):
        """One version sends other languages away; the other one only reads the language after a choice was made."""
        pages = {"/": page("/", "Canal Bikes", BODY + '<a href="/en/hire">Hire</a> <a href="/de/hire">Mieten</a>'),
                 "/en/hire": page("/en/hire", "Bicycle hire", head=MOVES.format(own="en", when="says !== own")),
                 "/de/hire": page("/de/hire", "Mieten am Kanal", head=MOVES.format(own="de", when="localStorage.chosen && says !== own")).replace('lang="en"', 'lang="de"')}
        site = SmallSite(pages)
        try:
            found = site.audit()
        finally:
            site.close()
        self.assertEqual(found.get("/en/hire", {}).get("language-redirect"), "warn")
        self.assertNotEqual(found.get("/de/hire", {}).get("language-redirect"), "warn")


@unittest.skipUnless(find_browser(), "no browser on this computer")
class RenderedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pages = {"/" + k: v[0] for k, v in SEEN.items()} | {"/" + k: v for k, v in FINE.items()} if sys.version_info >= (3, 9) else {}
        pages["/"] = page("/", "Canal Bikes", BODY + "".join(f'<a href="{p}">All about {p[1:]}</a> ' for p in pages))
        site = SmallSite(pages)
        try:
            cls.found = site.audit()
        finally:
            site.close()

    def test_what_scripts_change_is_seen(self):
        for name, (_, code, severity) in SEEN.items():
            with self.subTest(page=name):
                self.assertEqual(self.found.get("/" + name, {}).get(code), severity)

    def test_ordinary_scripts_are_left_alone(self):
        codes = {c for _, c, _ in SEEN.values()} | {"wider-than-phone", "images-no-src", "ads-fill-screen"}
        for name in FINE:
            with self.subTest(page=name):
                self.assertEqual({c for c in self.found.get("/" + name, {}) if c in codes}, set())


class RenderedRulesTests(unittest.TestCase):
    """The same rules without a browser."""
    U = "https://shop.example/a"

    def told(self, page=None, **seen):
        d = {"status": 200, "href": self.U, "title": "Hats for rain", "canonical": [self.U], "robots": "", "viewport": "width=device-width", "empty": [], "images": 4, "text": "rain hats", "whole": "rain hats", **seen}
        p = {"canonical": self.U, "_read": {"title": "Hats for rain", "robots": "", "lines": ["rain hats"]}, **(page or {})}
        return {code: sev for _, sev, code, _ in rendered.differs(self.U, p, d, {"shop"})}

    def test_rules(self):
        self.assertEqual(self.told(), {})
        self.assertEqual(self.told(href=self.U + "/?utm_source=x#top", canonical=[self.U + "/"]), {})
        self.assertEqual(self.told(title="Hats for rain (2)"), {})
        self.assertEqual(self.told(title="Rain hats for all sizes"), {"title-by-script": "info"})
        self.assertEqual(self.told(title="Shop"), {"title-by-script": "warn"})
        self.assertEqual(self.told(status=503, title=""), {})
        self.assertEqual(self.told({"forwards_to": "/b"}, href="https://shop.example/b"), {})
        self.assertEqual(self.told({"noindex": True, "_read": {"title": "Hats for rain", "robots": "noindex", "lines": []}}), {"noindex-by-script": "warn"})
        self.assertEqual(self.told({"noindex": True, "_header_noindex": True, "_read": {"title": "Hats for rain", "robots": "noindex", "lines": []}}), {})
        self.assertEqual(self.told(cover="Choose your country to go on"), {})


class ReadingTests(unittest.TestCase):
    """reading.py takes only what can be quoted."""

    @classmethod
    def setUpClass(cls):
        event = json.dumps({"@context": "https://schema.org", "@type": "Event", "name": "Repair evening", "startDate": "2027-05-04T18:00", "eventStatus": "https://schema.org/EventScheduled", "location": "Yard"})
        long = "".join(f"<p>Note {i}: the {i}th bicycle of the year came in with a loose spoke, a dry chain and a story about the hill behind the church, which we wrote down.</p>" for i in range(80))
        pages = {"/": page("/", "Canal Bikes", BODY + '<a href="/evening">Repair evening</a> <a href="/long">Our diary</a> <a href="/quiet">Quiet days</a>'),
                 "/evening": page("/evening", "Repair evening", "<p>We had to call the evening off, because the yard is under water.</p>" + BODY, head=f'<script type="application/ld+json">{event}</script>'),
                 "/long": page("/long", "Our diary of the year", long), "/quiet": page("/quiet", "Quiet days", BODY + '<p style="font-size:0">cheap bikes near me, best bikes, buy bikes online today, bikes for sale</p>')}
        cls.dir = tempfile.TemporaryDirectory()
        cls.out = Path(cls.dir.name) / "audit-x"
        site = SmallSite(pages)
        try:
            subprocess.run([sys.executable, str(SCRIPTS / "audit.py"), site.base, "--no-browser", "--quiet", "--out", str(cls.out)], capture_output=True, timeout=120)
        finally:
            site.close()
        cls.report = cls.out.with_suffix(".json")

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    def tool(self, *args):
        r = subprocess.run([sys.executable, str(SCRIPTS / "reading.py"), *args], capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout + r.stderr

    def add(self, **f):
        return self.tool("add", str(self.report), *[x for k, v in f.items() for x in ("--" + k.replace("_", "-"), v)])

    def codes(self):
        return {(i["code"], i["severity"], i.get("by", "")) for i in json.loads(self.report.read_text())["issues"]}

    def test_in_order(self):
        n, out = self.tool("show", str(self.report))
        self.assertEqual(n, 0, out)
        for x in ("call the evening off", "EventScheduled", "event-status-not-as-shown", "characters more: show --page /long", "that was the last one"):
            self.assertIn(x, out)
        why = "The evening is off, but its markup still says that it takes place"
        for f, said in (({"quote": "the evening was cancelled", "against": "EventScheduled"}, "doesn't stand on"), ({"quote": "call the evening off"}, "second quote"),
                        ({"quote": "call the evening off", "against": "EventCancelled"}, "second quote")):
            n, out = self.add(code="event-status-not-as-shown", page="/evening", why=why, **f)
            self.assertEqual((n, said in out), (1, True), out)
        self.assertIn("unknown code", self.add(code="made-up", page="/evening", quote="call the evening off", why=why)[1])
        self.assertIn("not a page", self.add(code="soft-404-page", page="/nowhere", quote="call the evening off", why=why)[1])
        self.assertEqual(self.add(code="event-status-not-as-shown", page="/evening", quote="We had to call the evening off", against="EventScheduled", why=why)[0], 0)
        self.assertIn(("event-status-not-as-shown", "warn", "reading"), self.codes())
        self.assertIn("already in the report", self.add(code="event-status-not-as-shown", page="/evening", quote="We had to call the evening off", against="EventScheduled", why=why)[1])
        self.assertIn(why, self.report.with_suffix(".md").read_text())
        # something is missing: only after the whole page was seen
        gone = {"code": "page-does-nothing", "page": "/long", "quote": "Our diary of the year", "why": "The page promises a diary and has none"}
        self.assertIn("read all of it first", self.add(**gone)[1])
        self.tool("show", str(self.report), "--page", "/long")
        self.assertEqual(self.add(**gone)[0], 0)
        # a code of the audit goes in as a hint, with its source
        self.assertEqual(self.add(code="comment-links-open", page="/quiet", quote="nobody has to book", why="Visitors' links stand here without any mark")[0], 0)
        self.assertIn(("comment-links-open", "info", "reading"), self.codes())
        # and a warning that the page refutes becomes one
        self.assertIn(("hidden-text", "warn", ""), self.codes())
        self.assertIn("doesn't stand there", self.tool("doubt", str(self.report), "--code", "hidden-text", "--page", "/quiet", "--quote", "not on this page", "--why", "Visitors can open this text themselves")[1])
        self.assertEqual(self.tool("doubt", str(self.report), "--code", "hidden-text", "--page", "/quiet", "--quote", "best bikes, buy bikes", "--why", "Visitors can open this text themselves")[0], 0)
        self.assertNotIn(("hidden-text", "warn", ""), self.codes())
        self.assertIn("Visitors can open this text themselves", self.report.with_suffix(".md").read_text())

    def test_every_question_has_a_source(self):
        from checks import SOURCES
        named = {c for codes in SOURCES.values() for c in codes}
        self.assertEqual([q[0] for q in reading.QUESTIONS if q[0] not in named], [])
        self.assertLessEqual(reading.ABSENT, set(reading.BY_CODE))


class FilesThatAreMissing(unittest.TestCase):
    def test_a_file_that_only_another_script_asks_for_is_a_hint(self):
        root = "https://www.example.com/"
        got = {root: {"status": 200, "files": {root + "js/gone.js": {"type": "Script", "status": 404, "mime": "text/html", "size": 90, "keep": ""}}}}
        look = lambda named: {code: sev for _, sev, code, _, _ in painted.site_rows(root, got, {}, named)}  # noqa: E731
        self.assertEqual(look({"gone.js"}).get("file-missing"), "warn")
        self.assertEqual(look({"other.js"}).get("file-missing"), "info")


class LinesAddedByScripts(unittest.TestCase):
    def test_links_in_a_sentence_are_no_new_text(self):
        raw = {"lines": ["We mend [bicycles](/bicycles rel=nofollow) and [old lamps](/lamps) beside the lock"]}
        self.assertEqual(rendered.added_lines(raw, "We mend bicycles and old lamps beside the lock\nOpen until nine tonight"), ["Open until nine tonight"])



@unittest.skipUnless(find_browser(), "no Chrome, Edge or Chromium here")
class QuietBrowserTests(unittest.TestCase):
    """The browser behind an audit opens no other program and does not outlive the audit."""

    def test_no_page_opens_another_program(self):
        # With a made-up kind of link: should this ever break, a mailto: here would open the mail program of whoever runs the tests
        frame = page("/", "Write to us", BODY + '<iframe src="web+canalbikes:shop@canalbikes.example"></iframe>')
        script = page("/go", "Ring us", BODY + "<script>setTimeout(() => { location.href = 'web+canalbikes:shop@canalbikes.example' }, 300)</script>")
        site = SmallSite({"/": frame, "/go": script, "/moved": [302, {"Location": "web+canalbikes:shop@canalbikes.example"}, ""]})
        self.addCleanup(site.close)
        b = rendered.Browser(find_browser())
        self.addCleanup(b.close)
        for path in ("/", "/go"):
            t = b.tab()
            self.assertEqual(rendered.look(t, site.base + path)["href"], site.base + path)  # the page stays where it is
            said = [e["params"]["entry"]["text"] for e in t.events if e.get("method") == "Log.entryAdded"]
            self.assertTrue([x for x in said if "user gesture is required" in x], said)  # refused before it looked at the kind of link

    @unittest.skipIf(os.name == "nt", "Windows has no signal to say stop")
    def test_a_stopped_audit_leaves_no_browser_behind(self):
        code = f"import sys, time; sys.path.insert(0, {str(SCRIPTS)!r}); import rendered, speed; speed.leave_none_running(); b = rendered.Browser(speed.find_browser()); print(b.proc.pid, flush=True); time.sleep(60)"
        p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
        browser = int(p.stdout.readline())
        os.kill(browser, 0)  # it runs
        p.send_signal(signal.SIGTERM)
        self.assertEqual(p.wait(15), -signal.SIGTERM)
        p.stdout.close()
        for _ in range(100):
            try:
                os.kill(browser, 0)
            except ProcessLookupError:
                return
            time.sleep(0.1)
        self.fail("the browser still runs")


if __name__ == "__main__":
    unittest.main()
