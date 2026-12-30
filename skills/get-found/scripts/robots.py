#!/usr/bin/env python3
"""RFC 9309 robots.txt parser + AI/search bot access matrix.

Usage:
  python3 robots.py https://example.com                 # fetch live robots.txt, print bot matrix
  python3 robots.py --file robots.txt --paths / /blog/  # test a local file
  python3 robots.py https://example.com --json

Matching follows RFC 9309: case-insensitive product-token match (groups with the same
token are merged, "*" is the fallback), longest-path-match wins, Allow wins a tie,
"*" and "$" wildcards, /robots.txt itself is always allowed.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import join_url, split_url, fetch, load_reference  # noqa: E402


OTHER_FIELDS = {"crawl-delay", "content-signal", "content-usage", "host", "clean-param", "request-rate", "visit-time", "noindex", "nofollow", "noarchive", "comment", "license", "llms-txt", "schemamap", "robot-version"}


def _spelt(key: str) -> str:
    """Misspellings that Google's own parser accepts."""
    if key in ("useragent", "user agent"):
        return "user-agent"
    if key in ("dissallow", "dissalow", "disalow", "diasllow", "disallaw"):
        return "disallow"
    return "sitemap" if key == "site-map" else key


# whose rules a crawler follows when no group names it, before "*" (support.apple.com/en-us/119829)
STANDS_IN = {"applebot": "googlebot"}


class Robots:
    def __init__(self, text: str):
        self.groups: list[tuple[list[str], list[tuple[str, str]]]] = []
        self.sitemaps: list[str] = []
        self.unknown_lines: list[str] = []  # lines no crawler reads
        self.early_rules: list[str] = []  # allow/disallow before the first User-agent line
        self._parse(text or "")

    def _parse(self, text: str):
        text = text.lstrip("\ufeff")  # a UTF-8 BOM would otherwise hide the first User-agent line
        agents: list[str] = []
        rules: list[tuple[str, str]] = []
        last_was_agent = False
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            m = re.match(r"([^:]+?)\s*:\s*(.*)$", line) or re.match(r"([\w-]+)\s+(\S+)$", line)  # Google also reads "Disallow /path"
            if not m or ":" not in line and _spelt(m.group(1).lower()) not in ("user-agent", "allow", "disallow"):
                self.unknown_lines.append(raw)
                continue
            key, value = _spelt(m.group(1).strip().lower()), m.group(2).strip()
            if key == "user-agent":
                if not last_was_agent and agents:
                    self.groups.append((agents, rules))
                    agents, rules = [], []
                agents.append(value.lower())
                name = "*" if re.match(r"\*(\s|$)", value) else re.match(r"[A-Za-z_-]*", value).group(0).lower()  # Googlebot/2.1 and googlebot* mean googlebot
                if name and name != agents[-1]:
                    agents.append(name)
                last_was_agent = True
            elif key in ("allow", "disallow"):
                if agents:
                    rules.append((key, value))
                else:
                    self.early_rules.append(raw.strip())
                last_was_agent = False
            elif key == "sitemap":
                self.sitemaps.append(value)
            elif key not in OTHER_FIELDS:
                # Only allow and disallow end a list of User-agent lines: Google reads a crawl-delay between two of them as if it weren't there
                self.unknown_lines.append(raw)
        if agents:
            self.groups.append((agents, rules))

    def rules_for(self, token: str) -> list[tuple[str, str]] | None:
        token = token.lower()
        matched = [r for a, r in self.groups if token in a]
        if not matched and token in STANDS_IN:
            matched = [r for a, r in self.groups if STANDS_IN[token] in a]
        if not matched:
            matched = [r for a, r in self.groups if "*" in a]
        if not matched:
            return None
        merged = []
        for r in matched:
            merged.extend(r)
        return merged

    def has_specific_group(self, token: str) -> bool:
        return any(token.lower() in a for a, _ in self.groups)

    @staticmethod
    def _pattern_matches(pattern: str, path: str) -> bool:
        if pattern == "":
            return False
        anchored = pattern.endswith("$")
        if anchored:
            pattern = pattern[:-1]
        regex = "".join(".*" if ch == "*" else re.escape(ch) for ch in pattern)
        regex = "^" + regex + ("$" if anchored else "")
        return re.match(regex, path) is not None

    def image_allowed(self, url_or_path: str) -> tuple[bool, str]:
        """Googlebot-Image follows its own group, else Googlebot's, else the one for everybody."""
        return self.allowed("Googlebot-Image" if self.has_specific_group("Googlebot-Image") else "Googlebot", url_or_path)

    def allowed(self, token: str, url_or_path: str) -> tuple[bool, str]:
        """Return (allowed, matching_rule_description)."""
        p = split_url(url_or_path)
        path = (p.path or "/") + (("?" + p.query) if p.query else "")
        path = urllib.parse.unquote(path)
        if path == "/robots.txt":
            return True, "robots.txt is always allowed"
        rules = self.rules_for(token)
        if rules is None:
            return True, "no matching group"
        best = None  # (length, is_allow, rule)
        for kind, pattern in rules:
            pat = urllib.parse.unquote(pattern)
            if not self._pattern_matches(pat, path):
                continue
            # Google's parser compares the length of the whole written rule, "*" and "$" included; allow wins a tie
            length = len(urllib.parse.quote(pattern, safe="".join(map(chr, range(33, 127)))))
            cand = (length, kind == "allow", f"{kind}: {pattern}")
            if best is None or cand[0] > best[0] or (cand[0] == best[0] and cand[1] and not best[1]):
                best = cand
        if best is None:
            return True, "no matching rule"
        return best[1], best[2]


def bot_matrix(robots: Robots, bots: list[dict], paths: list[str]) -> list[dict]:
    rows = []
    for bot in bots:
        token = bot["token"]
        results = {}
        for path in paths:
            ok, why = robots.allowed(token, path)
            results[path] = {"allowed": ok, "rule": why}
        rows.append({
            "token": token,
            "note": bot.get("note", ""),
            "vendor": bot.get("vendor", ""),
            "category": bot.get("category", ""),
            "robots_txt": bot.get("robots_txt", ""),
            "specific_group": robots.has_specific_group(token),
            "results": results,
            "all_allowed": all(r["allowed"] for r in results.values()),
            "all_blocked": not any(r["allowed"] for r in results.values()),
        })
    return rows


def verdict(rows: list[dict]) -> list[dict]:
    """Translate the matrix into issues. Blocking search/user bots hides you from AI answers."""
    issues = []
    for r in rows:
        cat = r["category"]
        if r["all_allowed"]:
            continue
        blocked_paths = [p for p, v in r["results"].items() if not v["allowed"]]
        if cat == "user":  # opens a page because a person asks for it; the engine's own search bot decides about its answers
            loose = r.get("robots_txt") == "may-ignore"
            issues.append({"severity": "info" if loose else "warn", "code": "bot-blocked", "token": r["token"],
                           "message": f"{r['token']} ({r['vendor']}) is blocked for {', '.join(blocked_paths)}: it opens a page when a person asks the assistant about it. "
                                      + (f"{r['vendor']} says it may ignore robots.txt, so this line may do little; remove it, or block at the CDN if you mean it" if loose
                                         else "The assistant then can't read these pages for that person. Remove the line unless you mean it")})
        elif cat in ("search", "search-engine"):
            sev = "error" if r["all_blocked"] or "/" in blocked_paths else "warn"
            issues.append({"severity": sev, "code": "bot-blocked", "token": r["token"],
                           "message": f"{r['token']} ({r['vendor']}, {cat}) is blocked for {', '.join(blocked_paths)} — "
                                      + ("this removes the site from that engine's answers/results." if sev == "error" else "those pages can't be read for that engine's answers/results. Fine if they are private.")})
        elif cat == "training":
            issues.append({"severity": "info", "code": "training-bot-blocked", "token": r["token"],
                           "message": f"{r['token']} ({r['vendor']}) is blocked — a valid training opt-out; does not affect search visibility."
                                      + (f" Note: {r['note']}" if r.get("note") else "")})
        elif cat == "preview":
            if r.get("robots_txt") == "ignores":
                continue  # its maker says that it doesn't read robots.txt
            unsure = r.get("robots_txt") == "unknown"
            issues.append({"severity": "info" if unsure else "error", "code": "preview-bot-blocked", "token": r["token"],
                           "message": f"{r['token']} is blocked — link previews on that platform " + ("can break; its maker doesn't say whether it follows robots.txt. Remove the line if you want previews there" if unsure else "will break.")})
        else:
            issues.append({"severity": "info", "code": "bot-blocked", "token": r["token"],
                           "message": f"{r['token']} ({cat}) is blocked for {', '.join(blocked_paths)}."})
    return issues


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("site", nargs="?", help="site origin, e.g. https://example.com")
    ap.add_argument("--file", help="local robots.txt to test instead of fetching")
    ap.add_argument("--paths", nargs="*", default=["/"], help="paths to test (default: /)")
    ap.add_argument("--state", default=".get-found", help="project state dir (for ai-bots.override.json)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if args.file:
        text = Path(args.file).read_text(encoding="utf-8", errors="replace")
    elif args.site:
        r = fetch(join_url(args.site, "/robots.txt"))
        if r.error:
            print(f"could not fetch robots.txt: {r.error}", file=sys.stderr)
            sys.exit(1)
        text = r.text() if r.ok else ""
        if not r.ok:
            print(f"robots.txt returned HTTP {r.status} — RFC 9309 treats 4xx as 'allow all', 5xx as 'disallow all' "
                  "(Google also counts 429 as a server error).", file=sys.stderr)
            if r.status == 429 or r.status >= 500:
                text = "User-agent: *\nDisallow: /"
    else:
        ap.error("give a site URL or --file")

    reg = load_reference("ai-bots.json", Path(args.state))
    robots = Robots(text)
    rows = bot_matrix(robots, reg.get("bots", []), args.paths)
    issues = verdict(rows)
    if args.json:
        print(json.dumps({"sitemaps": robots.sitemaps, "matrix": rows, "issues": issues}, indent=2))
        return
    print(f"Sitemap lines: {robots.sitemaps or 'none'}")
    w = max(len(r["token"]) for r in rows) if rows else 10
    for r in rows:
        mark = "ALLOW" if r["all_allowed"] else ("BLOCK" if r["all_blocked"] else "PART ")
        print(f"  {mark}  {r['token']:<{w}}  {r['category']:<14} {r['vendor']}")
    for i in issues:
        print(f"[{i['severity']}] {i['message']}")


if __name__ == "__main__":
    main()
