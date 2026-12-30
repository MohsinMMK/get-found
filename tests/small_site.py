"""Serves the small sites of small_sites.json: a healthy workshop site in which each page carries one fault, or something that only looks like one."""
import hashlib
import http.server
import json
import struct
import subprocess
import sys
import tempfile
import threading
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "skills" / "get-found" / "scripts"
KIND = {"css": "text/css; charset=utf-8", "js": "text/javascript; charset=utf-8", "png": "image/png", "jpg": "image/jpeg", "txt": "text/plain; charset=utf-8", "xml": "application/xml; charset=utf-8", "json": "application/json",
        "mp4": "video/mp4", "pdf": "application/pdf", "svg": "image/svg+xml", "ico": "image/png"}
RUNNER = """import sys, datetime
sys.path.insert(0, sys.argv.pop(1))
import _common
_common.today = lambda: datetime.date(2026, 12, 30)  # the dates in the small sites belong to this day
import audit
sys.exit(audit.main())"""


def png(w, h, seed=1):
    rnd = hashlib.sha256(str(seed).encode()).digest()
    row = bytes((rnd[(x // 40) % 32] + c * 20) % 256 for x in range(w) for c in range(3))
    raw = b"".join(b"\0" + (row if (y // 40) % 2 else row[::-1]) for y in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))  # noqa: E731
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


class SmallSite:
    """pages: {path: text, {"png": [w, h, seed]}, [status, headers, body] or a function of the request that gives one of these}; "*": a function for all other addresses (None: not found); robots and sitemap likewise."""

    def __init__(self, pages, robots=None, sitemap=None):
        docs = [k for k in pages if "." not in k.rsplit("/", 1)[-1] and k != "*"]
        have = {"/robots.txt": robots or "User-agent: *\nAllow: /\n\nSitemap: {base}/sitemap.xml\n",
                "/sitemap.xml": sitemap or '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + "".join(
                    f"<url><loc>{{base}}{k}</loc><lastmod>2026-1{1 + len(k) % 2}-{10 + len(k) % 18}</lastmod></url>" for k in docs) + "</urlset>", **pages}
        site = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                path = self.path.split("?")[0]
                v = have.get(self.path, have.get(path, None if "*" not in have else have["*"](self))) or [404, {}, '<!doctype html><html lang="en"><head><title>Page not found</title></head><body><h1>Page not found</h1></body></html>']
                v = v(self) if callable(v) else v
                status, headers, body = v if isinstance(v, list) else [200, {}, v]
                body = png(*body["png"]) if isinstance(body, dict) else body.replace("{base}", site.base).encode()
                kind = KIND.get(path.rsplit(".", 1)[-1], "text/html; charset=utf-8") if "." in path else "text/html; charset=utf-8"
                self.send_response(status)
                for k, x in {"Content-Type": kind, "Content-Length": len(body), **headers}.items():
                    for one in x if isinstance(x, list) else [x]:
                        self.send_header(k, str(one).replace("{base}", site.base))
                self.end_headers()
                if self.command == "GET":
                    try:
                        self.wfile.write(body)
                    except OSError:
                        pass
            do_HEAD = do_GET

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def audit(self, *args):
        """{path: {code: severity}} of one audit; findings about the whole site stand under ''."""
        with tempfile.TemporaryDirectory(prefix="gf-sites-") as tmp:
            r = subprocess.run([sys.executable, "-c", RUNNER, str(SCRIPTS), self.base, "--quiet", "--max-pages", "200", "--max-seconds", "150", "--out", f"{tmp}/a", *args], cwd=tmp, capture_output=True, text=True, timeout=170)
            f = Path(tmp) / "a.json"
            if not f.exists():
                raise AssertionError(r.stderr[-1500:])
            found: dict = {}
            for i in json.loads(f.read_text(encoding="utf-8"))["issues"]:
                found.setdefault((i.get("url") or "").replace(self.base, ""), {})[i["code"]] = i["severity"]
        return found

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
