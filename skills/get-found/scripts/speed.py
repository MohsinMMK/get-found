#!/usr/bin/env python3
"""Measure how fast a page loads on a phone, with the Chrome/Edge/Chromium already on this computer. No key, no download.

  speed.py https://example.com/ [more urls] [--desktop] [--runs 3] [--json]

A lab test: one simulated mid-range phone on slow 4G (1.6 Mbit/s, 150 ms, 4x slower processor), cold cache. It gives
LCP and CLS, the time scripts block the page, and what to fix. It can't give INP (that needs real taps) and is not what
Google ranks with: that is field data from real visitors, in Search Console > Core Web Vitals (or the CrUX API).

Exit code: 0 = within Google's "good" limits, 1 = something to fix, 2 = could not measure.
"""
from __future__ import annotations

import argparse
import atexit
import base64
import json
import os
import shutil
import signal
import socket
import statistics
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import die, split_url, fetch, load_reference  # noqa: E402

BROWSERS = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge", "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
]
NAMES = ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "chrome"]
PHONE_UA = ("Mozilla/5.0 (Linux; Android 11; moto g power (2022)) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{v}.0.0.0 Mobile Safari/537.36")

WATCH = """(() => { const m = window.__m = {lcp:0, el:'', url:'', cls:0, shift:'', block:0};
const name = n => !n || !n.tagName ? '' : n.tagName.toLowerCase() + (n.id ? '#'+n.id : '') + (typeof n.className==='string' && n.className ? '.'+n.className.trim().split(/\\s+/)[0] : '');
const on = (type, fn) => { try { new PerformanceObserver(l => l.getEntries().forEach(fn)).observe({type, buffered:true}) } catch (e) {} };
on('largest-contentful-paint', e => { m.lcp = e.renderTime || e.loadTime || e.startTime; m.el = name(e.element); m.url = e.url || ''; m.lazy = !!(e.element && e.element.loading === 'lazy') });
let start = 0, last = 0, sum = 0;
on('layout-shift', e => { if (e.hadRecentInput) return;
  if (e.startTime - last < 1000 && e.startTime - start < 5000) sum += e.value; else { sum = e.value; start = e.startTime }
  last = e.startTime; if (sum > m.cls) { m.cls = sum; const s = (e.sources||[])[0]; if (s) m.shift = name(s.node) } });
on('longtask', e => { m.block += Math.max(0, e.duration - 50) }); })()"""
READ = """JSON.stringify({...window.__m, ttfb: (performance.getEntriesByType('navigation')[0]||{}).responseStart||0,
 load: (performance.getEntriesByType('navigation')[0]||{}).loadEventEnd||0,
 sized: [...document.images].filter(i => !(i.getAttribute('width') && i.getAttribute('height')) && !getComputedStyle(i).aspectRatio.match(/\\d/) && i.offsetHeight > 40).length,
 wide: document.documentElement.scrollWidth > window.innerWidth + 1,
 tiny: [...document.querySelectorAll('p,li')].filter(e => e.innerText && e.innerText.length > 40 && parseFloat(getComputedStyle(e).fontSize) < 12).length})"""


_running = set()


def start_browser(path: str, profile: str, *more: str) -> subprocess.Popen:
    """A browser without a window. Call hands_off() with its first tab before it opens a page."""
    proc = subprocess.Popen([path, "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check", "--disable-extensions",
                             "--disable-background-networking", "--mute-audio", *more, "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _running.add(proc)
    return proc


def hands_off(first: Tab) -> None:
    """Keep pages from opening other programs. Chrome hands a mailto: link to the mail program without a click, and an <iframe src="mailto:…">
    or a script is enough. But it lets only one such request through until somebody clicks, and nobody clicks here: this uses that one up,
    with a kind of link that no program knows. (Page.navigate has to say transitionType="link": a typed address counts like a click.)"""
    first.call("Runtime.evaluate", expression="location.href = 'web+getfound:nothing'")
    first.wait("never", 0.3)


def stop_browser(proc: subprocess.Popen, profile: str) -> None:
    proc.terminate()
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        proc.kill()
    _running.discard(proc)
    shutil.rmtree(profile, ignore_errors=True)  # only the throw-away profile its caller made


def leave_none_running() -> None:
    """When this program is told to stop half-way, its browsers stop too."""
    def end(*_) -> None:
        for p in list(_running):
            p.terminate()

    def told(number, _) -> None:
        end()
        signal.signal(number, signal.SIG_DFL)
        os.kill(os.getpid(), number)

    atexit.register(end)
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, told)


class Tab:
    """Just enough of a WebSocket client to talk to the browser (the standard library has none)."""

    def __init__(self, ws_url: str):
        u = split_url(ws_url)
        self.s = socket.create_connection((u.hostname, u.port), timeout=10)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET {u.path} HTTP/1.1\r\nHost: {u.netloc}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        self.buf = b""
        while b"\r\n\r\n" not in self.buf:
            self.buf += self.s.recv(4096)
        self.buf = self.buf.split(b"\r\n\r\n", 1)[1]
        self.n, self.events, self.part = 0, [], b""

    def _take(self, n: int) -> bytes:
        while len(self.buf) < n:
            more = self.s.recv(65536)
            if not more:
                raise ConnectionError("browser closed the connection")
            self.buf += more
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def recv(self) -> dict:
        while True:
            a, b = self._take(2)
            n = b & 127
            n = struct.unpack(">H", self._take(2))[0] if n == 126 else struct.unpack(">Q", self._take(8))[0] if n == 127 else n
            data = self._take(n)
            if a & 15 in (0, 1, 2):
                self.part += data
                if a & 128:
                    msg, self.part = self.part, b""
                    return json.loads(msg)

    def call(self, method: str, **params) -> dict:
        self.n += 1
        raw = json.dumps({"id": self.n, "method": method, "params": params}).encode()
        mask = os.urandom(4)
        size = bytes([128 | len(raw)]) if len(raw) < 126 else b"\xfe" + struct.pack(">H", len(raw)) if len(raw) < 65536 else b"\xff" + struct.pack(">Q", len(raw))
        self.s.sendall(b"\x81" + size + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(raw)))
        me, stop = self.n, time.monotonic() + 40
        while time.monotonic() < stop:
            m = self.recv()
            if m.get("id") == me:
                if "error" in m:
                    raise RuntimeError(f"{method}: {m['error'].get('message')}")
                return m.get("result", {})
            self.events.append(m)
        raise TimeoutError(method)

    def wait(self, event: str, seconds: float) -> bool:
        stop = time.monotonic() + seconds
        while time.monotonic() < stop:
            if any(e.get("method") == event for e in self.events):
                return True
            self.s.settimeout(max(0.1, stop - time.monotonic()))
            try:
                self.events.append(self.recv())
            except (socket.timeout, TimeoutError):
                break
            finally:
                self.s.settimeout(10)
        return any(e.get("method") == event for e in self.events)


def find_browser() -> str | None:
    env = os.environ.get("CHROME_PATH")
    return next((p for p in ([env] if env else []) + BROWSERS if os.path.exists(p)), None) or next(filter(None, map(shutil.which, NAMES)), None)


def measure(browser: str, url: str, desktop: bool) -> dict:
    """One cold load in its own browser with a throw-away profile."""
    profile = tempfile.mkdtemp(prefix="get-found-speed-")
    proc = start_browser(browser, profile)
    try:
        port_file, stop = Path(profile) / "DevToolsActivePort", time.monotonic() + 20
        while not (port_file.exists() and port_file.read_text().strip()):
            if time.monotonic() > stop or proc.poll() is not None:
                raise RuntimeError("the browser did not start")
            time.sleep(0.1)
        port = port_file.read_text().split()[0]
        tabs = json.loads(fetch(f"http://127.0.0.1:{port}/json/list").body)
        t = Tab(next(x for x in tabs if x["type"] == "page")["webSocketDebuggerUrl"])
        hands_off(t)
        for domain in ("Page", "Network", "Runtime"):
            t.call(domain + ".enable")
        t.call("Network.setCacheDisabled", cacheDisabled=True)
        if desktop:
            t.call("Emulation.setDeviceMetricsOverride", width=1350, height=940, deviceScaleFactor=1, mobile=False)
            t.call("Network.emulateNetworkConditions", offline=False, latency=40, downloadThroughput=10_240_000 / 8, uploadThroughput=10_240_000 / 8)
        else:
            major = t.call("Browser.getVersion")["product"].split("/")[-1].split(".")[0]
            t.call("Emulation.setDeviceMetricsOverride", width=412, height=823, deviceScaleFactor=1.75, mobile=True)
            t.call("Emulation.setUserAgentOverride", userAgent=PHONE_UA.format(v=major))
            t.call("Emulation.setCPUThrottlingRate", rate=4)
            t.call("Network.emulateNetworkConditions", offline=False, latency=150, downloadThroughput=1_638_400 / 8, uploadThroughput=750_000 / 8)
        t.call("Page.addScriptToEvaluateOnNewDocument", source=WATCH)
        nav = t.call("Page.navigate", url=url, transitionType="link")
        if nav.get("errorText"):
            raise RuntimeError(nav["errorText"])
        loaded = t.wait("Page.loadEventFired", 20)
        t.wait("never", 3)  # late shifts and late big images
        out = json.loads(t.call("Runtime.evaluate", expression=READ, returnByValue=True)["result"]["value"])
        out["finished"] = loaded
        reqs, status = {}, None
        for e in t.events:
            p = e.get("params", {})
            if e.get("method") == "Network.responseReceived":
                r = p["response"]
                reqs[p["requestId"]] = {"url": r["url"], "type": p.get("type", ""), "bytes": 0, "mime": r.get("mimeType", ""), "done": False}
                if p.get("type") == "Document" and status is None:
                    status = r["status"]
            elif e.get("method") == "Network.dataReceived" and p["requestId"] in reqs:
                reqs[p["requestId"]]["bytes"] += p.get("encodedDataLength", 0)
            elif e.get("method") == "Network.loadingFinished" and p["requestId"] in reqs:
                reqs[p["requestId"]].update(bytes=p.get("encodedDataLength", 0), done=True)
        out["status"], out["requests"] = status, list(reqs.values())
        return out
    finally:
        stop_browser(proc, profile)


def advice(r: dict, th: dict) -> list[str]:
    tips, reqs = [], sorted(r["requests"], key=lambda q: -q["bytes"])
    kb = lambda q: f"{q['bytes'] // 1024} KB {q['url'].split('?')[0][-70:]}"  # noqa: E731
    if not r["finished"]:
        slow = [q for q in reqs if not q["done"]][:3]
        tips.append("Still loading after 20 s" + (": " + "; ".join(f"{q['url'].split('?')[0][-70:]} ({q['bytes'] // 1024} KB so far)" for q in slow) if slow else "")
                    + ". Make images small enough for the size they are shown at (WebP or AVIF).")
    if r["lcp"] > th["lcp_good_ms"]:
        what = f"the largest thing on the first screen is {r['el'] or 'an element'}" + (f" ({r['url'].split('?')[0][-70:]})" if r["url"] else "")
        tips.append(f"LCP: {what}.")
        if r.get("lazy"):
            tips.append("LCP: that image has loading=\"lazy\". Remove it there and add fetchpriority=\"high\".")
        if r["ttfb"] > 800:
            tips.append(f"LCP: the server took {r['ttfb'] / 1000:.1f} s to answer (slow-4G delay included). Cache the page or use a CDN.")
    if r["cls"] > th["cls_good"]:
        tips.append(f"CLS: {r['shift'] or 'content'} moves while loading. Give images, embeds and banners a fixed width and height." + (f" {r['sized']} images have none." if r["sized"] else ""))
    if r["block"] > 300:
        js = [q for q in reqs if q["type"] == "Script"][:3]
        tips.append(f"Scripts block the page for {r['block'] / 1000:.1f} s; heaviest: " + "; ".join(map(kb, js)))
    big = [q for q in reqs if q["type"] in ("Image", "Media", "Font") and q["bytes"] > 200 * 1024][:3]
    if big:
        tips.append("Large files: " + "; ".join(map(kb, big)))
    if r["wide"]:
        tips.append("The page is wider than the phone screen, so visitors have to scroll sideways.")
    if r["tiny"] >= 3:
        tips.append(f"{r['tiny']} paragraphs have text under 12 px.")
    return tips


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("urls", nargs="+")
    ap.add_argument("--desktop", action="store_true")
    ap.add_argument("--runs", type=int, default=3, help="loads per page; the middle result counts (default 3)")
    ap.add_argument("--state", help="project state dir (reads thresholds overrides)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    th = load_reference("thresholds.json", Path(a.state) if a.state else None)
    leave_none_running()
    browser = find_browser()
    if not browser:
        die("no Chrome, Edge or Chromium found (set CHROME_PATH if it is somewhere else). Open https://pagespeed.web.dev/ in any browser, "
            "enter the page address and read the Mobile tab instead")
    out, worst = [], 0
    for url in a.urls:
        runs, err, began = [], "", time.monotonic()
        for _ in range(max(1, a.runs)):
            if runs and time.monotonic() - began > 25:  # so slow that another load can't change the verdict
                break
            try:
                runs.append(measure(browser, url, a.desktop))
            except (RuntimeError, OSError, TimeoutError, KeyError, StopIteration) as e:
                err = str(e)
        if not runs:
            print(f"{url}\n  could not measure: {err}. Try https://pagespeed.web.dev/ instead", file=sys.stderr)
            worst = 2
            continue
        r = dict(sorted(runs, key=lambda x: x["lcp"])[len(runs) // 2])
        r["cls"] = statistics.median(x["cls"] for x in runs)
        good = r["lcp"] <= th["lcp_good_ms"] and r["cls"] <= th["cls_good"] and (r["status"] or 200) < 400 and r["finished"]
        worst = max(worst, 0 if good else 1)
        rec = {"url": url, "device": "desktop" if a.desktop else "phone, slow 4G", "runs": len(runs), "http_status": r["status"], "lcp_ms": round(r["lcp"]),
               "lcp_range_ms": [round(min(x["lcp"] for x in runs)), round(max(x["lcp"] for x in runs))], "cls": round(r["cls"], 3),
               "blocking_ms": round(r["block"]), "requests": len(r["requests"]), "kb": sum(q["bytes"] for q in r["requests"]) // 1024, "finished": r["finished"], "good": good, "tips": advice(r, th)}
        out.append(rec)
        if not a.json:
            if (r["status"] or 200) >= 400:
                print(f"{url}\n  HTTP {r['status']}: this is the error page's speed, not the real page's")
            print(f"{url}  ({rec['device']}, middle of {rec['runs']} loads)\n"
                  f"  LCP {rec['lcp_ms'] / 1000:.1f} s {'good' if rec['lcp_ms'] <= th['lcp_good_ms'] else 'TOO SLOW'} (limit {th['lcp_good_ms'] / 1000:.1f} s; loads ranged {rec['lcp_range_ms'][0] / 1000:.1f}-{rec['lcp_range_ms'][1] / 1000:.1f} s)\n"
                  f"  CLS {rec['cls']:.2f} {'good' if rec['cls'] <= th['cls_good'] else 'TOO HIGH'} (limit {th['cls_good']})\n"
                  f"  scripts block for {rec['blocking_ms'] / 1000:.1f} s · {rec['requests']} files · {rec['kb']} KB", flush=True)
            for tip in rec["tips"]:
                print(f"  - {tip}", flush=True)
    if a.json:
        print(json.dumps(out, indent=2))
    elif out:
        print("Lab test on a simulated device. Google uses real visitors' data: check Search Console > Core Web Vitals.")
    sys.exit(worst)


if __name__ == "__main__":
    main()
