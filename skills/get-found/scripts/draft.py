#!/usr/bin/env python3
"""get-found draft check — run it on every post or page before it goes to the owner for approval.

  draft.py post.md --brief brief.md [--against content/blog]     # a blog post
  draft.py page.html --kind page --brief brief.md                # home, service, product, location page
  draft.py https://example.com/blog/post                         # a page that is already live

STOP    must be fixed first: no first-hand material in the brief, none of it used in the draft,
        nothing in it that isn't on the site already, a "Must say:" line missing, placeholders or chatbot text left in. Exit code 1.
FIX     problems Google's or Bing's docs describe: title, author, date, near-copies of other pages.
VERIFY  numbers and "studies show" claims with no link and no source in the brief. Check each one, then
        keep, correct or cut it. Don't add a number to the brief just to silence the line.
STYLE   wording habits; the phrase list is English only. Editorial practice, not a search-engine rule.
REPEATS sentences the site already has on another page (needs --against): link instead.
CONFIRM first-hand facts found in the draft, with who they came from. A made-up source shows here.
        A wrong claim without a number isn't caught: read every sentence against the brief.
ASK     questions only a person can answer. They decide whether the page is good; this script can't.

It doesn't detect AI and doesn't score quality. When a line is flagged, add a fact or cut the
sentence. Swapping words until the check goes quiet makes the page worse, not better.
Lists and limits: references/thresholds.json → "writing" (override in .get-found/thresholds.override.json).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import die, fetch, find_state_dir, load_reference, parse_html, repeated_title_words, words  # noqa: E402
from checks import OWN_WORDS  # noqa: E402

ASK = [
    "Which sentences could no competitor have written? If you can't point to any, don't publish.",
    "Is every fact true, and did you or a named person check it?",
    "Could a customer do it, or decide, with this page alone? Where would they get stuck?",
    "Would you publish this for your customers if search engines didn't exist?",
    "Does the title promise exactly what the page gives, without exaggerating?",
    "Has the person in the byline read it to the end, and is it how they would say it?",
]
FACTS_HEADING = re.compile(r"only we can say|first-hand", re.I)
MUST = re.compile(r"^\W*must(?: say)?\W*:\W*", re.I)
NOT_A_SOURCE = re.compile(r"^(an? )?(ai|llm|model|chatgpt|claude|gemini|assistant|agent|general knowledge|common knowledge|"
                          r"the (web|internet)|web|internet|assum\w*|estimated?|unknown|n/?a|tbd|todo(?! \w)|\?+)\b", re.I)
PLACEHOLDER = re.compile(r"\blorem ipsum\b|(?-i:\bTODO\b|\bTBD\b|\bTKTK?\b|\bXX+\b%?)|\[(?:(?:insert|your|add|enter)\b[^\]\n]*|[^\]\n]{0,30}\b(?:name|here|city|number|date|citation needed))\](?![(\[:])|"
                         r"\{\{[^}]*\}\}|<(?:working title|keyword|brand|name|number)>", re.I)
CHATBOT = re.compile(r"\bas an ai\b|\bas a (?:large )?language model\b|^(?:certainly|sure|absolutely|of course)[!,] (?:here|i)|"
                     r"^here(?:'|’)s (?:a|the|your) (?:draft|blog post|article|revised|rewritten)|\bi hope this helps\b|"
                     r"\blet me know if you(?:'|’)?d? (?:would )?(?:like|want|need)\b|\bmy (?:knowledge|training) cutoff\b", re.I)
NUMBER_CLAIM = re.compile(r"\d[\d.,]*\s?(?:%|percent\b|per cent\b)|(?:[$€£₹]|\b(?:Rs\.?|INR|USD|EUR|GBP|AED)\s?)\s?\d[\d.,]*|\b\d[\d.,]*\s?(?:x|times)\b|"
                          r"\b\d+ (?:out of|in) \d+\b|\b\d{1,3}(?:,\d{2,3})+\b|\b\d{5,}\b|\b\d[\d.,]*\s?(?:million|billion|lakh|crore)\b", re.I)
UNITS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {w: i * 10 for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
NUM_WORD = r"(?:(?:" + "|".join(TENS) + r")(?:[- ](?:" + "|".join(list(UNITS)[1:10]) + r"))?|" + "|".join(list(UNITS)[:1:-1]) + r")"  # not "one"
RANGE_CLAIM = re.compile(rf"(?<![\d.,-])(?:\d{{1,3}}|\b{NUM_WORD})(?:\s(?:to|or|out of|in)\s|\s?[-–]\s?)(?:\d{{1,3}}|{NUM_WORD}\b)(?![\d-])", re.I)
VAGUE_CLAIM = re.compile(r"\b(?:studies|study|research|surveys?|experts?|statistics|data|reports?)\s+(?:also\s+|clearly\s+|consistently\s+)?"
                         r"(?:shows?|suggests?|says?|agrees?|found|finds?|indicates?|proves?|reveals?)\b|"
                         r"\baccording to (?:an? |the )?(?:recent |latest |new )?(?:stud|research|expert|industry|survey|report)", re.I)
LINK = re.compile(r"\]\((?!#)[^)]+\)|<a\s[^>]*href|https?://", re.I)
ENGLISH = {"the", "and", "of", "to", "is", "in", "a", "for", "you", "it", "that", "on", "with", "are", "we", "or", "your", "this"}
# what notes keep when "the" and "is" are left out: "14 missed calls per week, 3 days setup"
NOTES = ENGLISH | set("at by from per no not as an be was were has had have our us they them all each every only after before until when than then but if one two new own most more less without "
                      "day days week weeks month months year years hour hours people customers staff calls".split())
CODE = {".tsx", ".jsx", ".ts", ".js", ".vue", ".svelte", ".astro", ".php", ".liquid", ".erb", ".njk"}
TOPICLESS = ENGLISH | {"how", "many", "much", "what", "why", "when", "where", "which", "does", "can", "best", "near"}
REFERENCE = re.compile(r"\b(?:number|no\.|nr\.?|step|point|question|section|table|figure|option|schritt|punkt|étape|paso|punto|passo)\s+\d{1,2}\b(?![.,]?\d|\s*[%€$£₹])", re.I)  # "as in step 8" is no figure
SKIP_DIRS = {"node_modules", "dist", "build", "vendor"}


def plain_number(n: str) -> str:
    """One spelling for every country: 1,000 and 1.000 → 1000; 1,5 → 1.5; 1.210,50 → 1210.50."""
    n = n.rstrip(".,")
    if re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?", n):  # 1.210 as in Germany, Spain, Brazil
        return n.replace(".", "").replace(",", ".")
    if re.fullmatch(r"\d+,\d{1,2}|0,\d+", n):
        return n.replace(",", ".")
    return n.replace(",", "")


def numbers(text: str) -> set[str]:
    """Numbers as digits, also those written as English words ("sixty-one" → 61; "one" is left out, it's rarely a number)."""
    found = {plain_number(n) for n in re.findall(r"\d[\d.,]*", text)}
    for m in re.finditer(rf"\b{NUM_WORD}\b", text, re.I):
        parts = re.split(r"[- ]", m.group(0).lower())
        found.add(str(sum(TENS.get(p, UNITS.get(p, 0)) for p in parts)))
    return found


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?।])\s+", text) if s.strip()]


# --------------------------------------------------------------------------- reading the draft

class Blocks(HTMLParser):
    """HTML → list of {kind, text, linked}, from <main>/<article> when there is one."""
    BLOCK = {"p", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "dd", "dt", "blockquote", "figcaption", "div", "section", "article", "main", "body"}
    SKIP = {"script", "style", "nav", "footer", "aside", "noscript", "svg", "template", "head", "button", "select"}

    def __init__(self, scoped: bool):
        super().__init__(convert_charrefs=True)
        self.blocks, self._buf, self._linked = [], [], False
        self._kind, self._skip, self._scope, self._scoped = "p", 0, 0, scoped

    def _flush(self):
        text = " ".join("".join(self._buf).split())
        if text:
            self.blocks.append({"kind": self._kind, "text": text, "linked": self._linked})
        self._buf, self._linked, self._kind = [], False, "p"

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1
        if tag in self.BLOCK:
            self._flush()
            self._kind = tag if re.fullmatch(r"h[1-6]", tag) else ("li" if tag in ("li", "tr", "dd", "dt") else "p")
        if tag in ("td", "th", "br"):
            self._buf.append(" ")
        if tag in ("main", "article"):
            self._scope += 1
        if tag == "a" and (dict(attrs).get("href") or "#")[0] != "#":
            self._linked = True

    def handle_endtag(self, tag):
        if tag in self.BLOCK:
            self._flush()
        if tag in self.SKIP and self._skip:
            self._skip -= 1
        if tag in ("main", "article") and self._scope:
            self._scope -= 1

    def handle_data(self, data):
        if not self._skip and (self._scope or not self._scoped):
            self._buf.append(data)


def read_html(html: str) -> dict:
    p = parse_html(html)
    b = Blocks(bool(re.search(r"<(main|article)\b", html, re.I)))
    b.feed(html)
    b._flush()
    objs, _ = p.jsonld()
    author = next((o["author"] for o in objs if o.get("author")), None) or p.meta("author")
    date = next((o["datePublished"] for o in objs if o.get("datePublished")), None) or p.meta("article:published_time")
    h1 = next((x["text"] for x in b.blocks if x["kind"] == "h1"), "")
    return {"title": " ".join((p.title or "").split()) or h1, "description": p.meta("description") or "", "author": bool(author), "date": bool(date), "blocks": b.blocks}


def read_markdown(text: str) -> dict:
    meta = {}
    m = re.match(r"\s*(---|\+\+\+)\s*\n(.*?)\n\1\s*(?:\n|$)", text, re.S)
    if m:
        text = text[m.end():]
        for line in m.group(2).splitlines():
            kv = re.match(r"([A-Za-z][\w-]*)\s*[:=]\s*(.*)", line)
            if kv:
                meta[kv.group(1).lower()] = kv.group(2).strip().strip("\"'") or "(set)"
    else:
        for key, names in (("title", "title"), ("description", "description"), ("author", "author|byline"), ("date", "date|pubDate|publish")):  # MDX: export const metadata = {…}
            kv = re.search(r"^export\s+const\s+\w+\s*=\s*\{.*?\b(?:" + names + r")\w*\s*:\s*[\"'`]([^\"'`]+)", text, re.S | re.M)
            if kv:
                meta[key] = kv.group(1)
    text = re.sub(r"<!--.*?-->|\{/\*.*?\*/\}", "", text, flags=re.S)
    text = re.sub(r"^(```|~~~).*?^\1\s*$", "", text, flags=re.S | re.M)
    text = re.sub(r"^export\s+const\s+\w+\s*=\s*\{.*?^\};?\s*$", "", text, flags=re.S | re.M)
    text = re.sub(r"^(?:import|export)\s.*$", "", text, flags=re.M)
    blocks, para = [], []

    def add(kind, raw):
        linked = bool(LINK.search(raw))
        t = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", raw)
        t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)
        t = " ".join(re.sub(r"</?[A-Za-z][^>]*>|[*`]|(?<!\w)_|_(?!\w)", "", t).split())
        if t:
            blocks.append({"kind": kind, "text": t, "linked": linked})

    def end():
        if para:
            add("p", " ".join(para))
            para.clear()

    for line in text.splitlines():
        h = re.match(r"(#{1,6})\s+(.*?)\s*#*$", line)
        li = re.match(r"\s*(?:[-*+]|\d+[.)])\s+(.*)", line)
        if h or li or line.lstrip().startswith("|") or not line.strip():
            end()
            if h:
                add(f"h{len(h.group(1))}", h.group(2))
            elif li:
                add("li", li.group(1))
            elif line.strip() and not re.fullmatch(r"[\s|:-]+", line):
                add("li", line.replace("|", " "))
        elif blocks and blocks[-1]["kind"] == "li" and not para and line[:1].isspace():
            blocks[-1]["text"] += " " + line.strip()
            blocks[-1]["linked"] |= bool(LINK.search(line))
        else:
            para.append(line.strip().lstrip("> "))
    end()
    has = lambda *keys: any(k in meta for k in keys)
    first = " ".join(b["text"] for b in blocks[:6])
    h1 = next((b["text"] for b in blocks if b["kind"] == "h1"), "")
    return {"title": meta.get("title") or h1, "description": meta.get("description") or "", "blocks": blocks,
            "author": has("author", "authors", "by", "byline") or bool(re.search(r"\b[Bb]y [A-Z]\w+", first)),
            "date": has("date", "pubdate", "published", "publishedat", "publishdate", "datepublished", "published_at")}


def read(src: str) -> dict:
    if re.match(r"https?://", src):
        r = fetch(src)
        if r.error or not r.ok:
            die(f"could not load {src}: {r.error or r.status}")
        return read_html(r.text())
    path = Path(src)
    if not path.is_file():
        die(f"no such file: {src}")
    if path.suffix.lower() in CODE:
        die(f"{src} is code, not text. Start the dev server and give the page's address (http://localhost:3000/...)")
    text = path.read_text(encoding="utf-8", errors="replace")
    return read_html(text) if path.suffix.lower() in (".html", ".htm") else read_markdown(text)


# --------------------------------------------------------------------------- the brief

def read_brief(text: str) -> dict:
    facts, sources, unsourced, on = [], [], [], False
    for line in text.splitlines():
        if re.match(r"#{1,6}\s", line):
            on = bool(FACTS_HEADING.search(line))
            continue
        m = re.match(r"\s*[-*+]\s+(.*\S)", line)
        if not on or not m or re.search(r"<[^>]*>", m.group(1)) or len(words(m.group(1))) < 4:
            continue
        body = m.group(1)
        src = re.search(r"\(\s*from\s*:\s*([^)]+)\)", body, re.I)
        if src and not NOT_A_SOURCE.match(src.group(1).strip()):
            facts.append(body[:src.start()].strip())
            sources.append(src.group(1).strip())
        else:
            unsourced.append(body)
    kw = re.search(r"\*\*Primary keyword\*\*\s*:\s*([^·\n<]+)", text)
    sourced = [l for l in text.splitlines() if re.search(r"\(\s*from\s*:|https?://|\(\s*worked out", l, re.I)]
    return {"facts": facts, "sources": sources, "unsourced": unsourced, "keyword": kw.group(1).strip().strip("\"'") if kw else "",
            "numbers": set().union(*(numbers(l) for l in sourced)) if sourced else set()}


def fact_used(fact: str, body_words: set, body_numbers: set, translated: bool) -> bool:
    if translated:  # brief and draft are in different languages: only the numbers can be compared
        return bool(numbers(fact) & body_numbers)
    key = {w for w in words(fact) if len(w) > 3 and not w.isdigit()}
    share = len(key & body_words) / len(key) if key else 0
    return share >= 0.5 or (bool(numbers(fact) & body_numbers) and share >= 0.2)


# --------------------------------------------------------------------------- checks

def shingles(text: str, n: int = 5) -> set:
    w = words(text)
    return {tuple(w[i:i + n]) for i in range(len(w) - n + 1)}


def other_pages(paths: list[str], own: str):
    own_path = None if re.match(r"https?://", own) else Path(own).resolve()
    for raw in paths:
        p = Path(raw)
        if not p.exists():
            die(f"--against: no such file or folder: {raw}")
        files = [p] if p.is_file() else sorted(f for f in p.rglob("*") if f.suffix.lower() in (".md", ".mdx", ".markdown", ".html", ".htm")
                                               and not (set(f.relative_to(p).parts) & SKIP_DIRS))
        for f in files[:500]:
            if f.resolve() != own_path:
                yield f


def latin_share(text: str) -> float:
    letters = [c for c in text if c.isalpha()]
    return sum(c < "\u0250" for c in letters) / len(letters) if letters else 1.0


def is_english(text: str) -> bool:
    w = words(text)
    return bool(w) and latin_share(text) > 0.8 and sum(x in ENGLISH for x in w) / len(w) >= 0.12


def other_language(facts: str, body: str) -> bool:
    """Is the brief in another language than the draft? English notes without "the" and "is" are not another language."""
    if is_english(facts) == is_english(body):
        return False
    if abs(latin_share(facts) - latin_share(body)) > 0.5:
        return True
    odd = words(body if is_english(facts) else facts)  # the one that doesn't read like English
    english = [x for x in odd if x in NOTES]
    foreign = Counter(OWN_WORDS[x] for x in odd if OWN_WORDS.get(x, "en") != "en" and x not in NOTES).most_common(1)
    if foreign and foreign[0][1] > len(english):
        return True
    if len(set(english)) >= 2:
        return False
    plain = {x for x in re.findall(r"[^\W\d_]{4,}", facts) if x == x.lower()}  # names are the same in every language
    shared = plain & set(words(body))
    return len(shared) < 2 or len(shared) < 0.2 * len(plain)


def check(src: str, kind: str, brief: dict | None, against: list[str], th: dict) -> dict:
    d = read(src)
    blocks, title = d["blocks"], d["title"]
    prose = [b for b in blocks if not b["kind"].startswith("h")]
    body = " ".join(b["text"] for b in prose)
    w = words(body)
    english = is_english(body)
    translated = bool(brief and brief["facts"]) and other_language(" ".join(brief["facts"]), body)
    out = {"stop": [], "fix": [], "verify": [], "style": [], "repeats": [], "confirm": []}

    # ---------- STOP
    if len(w) < 30:
        out["stop"].append(["no-text", f"Only {len(w)} words of text found, so nothing was really checked. "
                            "Give the source file, or the rendered page if it's built by JavaScript."])
    if brief is None:
        out["fix"].append(["no-brief", "No --brief given, so nothing shows what only this business can say. New posts and pages need one."])
    elif not brief["facts"]:
        why = f" ({len(brief['unsourced'])} line(s) don't say who or what they come from)" if brief["unsourced"] else ""
        out["stop"].append(["no-first-hand", "The brief has no usable first-hand fact" + why + ". Ask the owner, or refresh an existing page instead. "
                            "Never fill this in yourself."])
    else:
        used = [f for f in brief["facts"] if fact_used(f, set(w), numbers(body), translated)]
        out["confirm"] = [f"{f} (from: {s})" for f, s in zip(brief["facts"], brief["sources"]) if f in used]
        if not used and translated:
            out["fix"].append(["first-hand-unclear", "The brief and the draft are in different languages and share no numbers: "
                               "point to the sentences that use the first-hand facts."])
        elif not used:
            out["stop"].append(["first-hand-unused", "The draft uses none of the first-hand facts from the brief."])
        for f in brief["facts"]:
            if f in used:
                continue
            if MUST.match(f):
                out["stop"].append(["must-missing", f"The brief says this must be in the text, and it wasn't found: {MUST.sub('', f)}"
                                    + (" (languages differ: point to the sentence)" if translated else "")])
            elif not translated:
                out["style"].append(["fact-not-used", f"In the brief but not found in the draft: {f}"])
    for b in blocks:
        for code, rx in (("placeholder", PLACEHOLDER), ("chatbot-text", CHATBOT)):
            m = rx.search(b["text"])
            if m:
                out["stop"].append([code, f"'{m.group(0)}' in: {b['text'][:120]}"])

    # ---------- FIX
    if not title:
        out["fix"].append(["title-missing", "No title found (front matter, <title> or h1)."])
    else:
        own = re.split(r"\s[|–—-]\s", title)[0]
        rep = repeated_title_words(own, 2)
        if rep:
            out["fix" if repeated_title_words(own, 3) else "style"].append(["title-repeats", f"Title repeats {', '.join(rep)}: '{title}'"])
        hype = next((h for h in th["hype_titles"] if h in title.lower()), None)
        if hype:
            out["fix"].append(["title-hype", f"'{hype}' promises more than a page can give. Say what the reader gets: '{title}'"])
        if re.match(r"(?:top |the )?\d+ (?:\w+ ){0,3}(?:tips|ways|reasons|things|ideas|hacks|benefits|secrets)\b", title, re.I):
            out["fix"].append(["title-commodity", f"A list anyone could write (Google's own example of commodity content is '7 Tips for First-Time Homebuyers'): '{title}'"])
        if len(w) > 30 and abs(latin_share(title) - latin_share(body)) > 0.6:
            out["fix"].append(["title-language", "Title and page use different scripts; Google may replace the title."])
    if kind == "post":
        for key in ("author", "date"):
            if not d[key]:
                out["fix"].append([f"{key}-missing", f"No {key} found. Posts need a real person's byline and a visible date."])
    mine, live = shingles(body), bool(re.match(r"https?://", src))
    if against and len(mine) >= 40:
        already, copies, published, where = set(), len(out["fix"]), set(), {}
        for f in other_pages(against, src):
            other = read(str(f))
            if live and other["title"] == title:
                continue  # the source file of the page itself
            text = " ".join(b["text"] for b in other["blocks"] if not b["kind"].startswith("h"))
            there = shingles(text, 3)
            published |= {x for x in (brief["facts"] if brief else []) if len(shingles(x, 3) & there) >= 0.5 * max(len(shingles(x, 3)), 1)}
            same = mine & shingles(text)
            already |= same
            for s in (s for b in prose for s in sentences(b["text"])):
                grams = shingles(s)
                if len(grams) >= 4 and len(grams & same) >= 0.7 * len(grams):
                    where.setdefault(s, f)
            share = len(same) / len(mine)
            if share >= th["near_copy_share"]:
                out["fix"].append(["near-copy", f"{share:.0%} of the wording is also in {f}. Merge the pages, or write what is different here."])
        out["repeats"] = [f"{s[:160]}  [{f}]" for s, f in where.items()]
        if kind == "post" and brief and brief["facts"] and published == set(brief["facts"]):
            out["stop"].append(["nothing-new", "Every first-hand fact in the brief is already on the site's other pages. "
                                "Ask the owner for something new, or refresh the page that says it."])
        if len(out["fix"]) == copies and len(already) / len(mine) >= th["near_copy_share"]:
            out["fix"].append(["near-copy", f"{len(already) / len(mine):.0%} of the wording is already spread over the site's other pages. A new post needs something new."])
    kw = brief["keyword"] if brief else ""
    if kw and w and not translated:
        key = [x for x in words(kw) if len(x) > 2 and x not in TOPICLESS]
        stem = lambda x: x[:-1] if len(x) > 3 and x.endswith("s") and not x.endswith("ss") else x  # adult = adults
        kin = lambda x, y: x == y or min(len(x), len(y)) >= 6 and len(os.path.commonprefix([x, y])) >= max(5, 0.7 * min(len(x), len(y)))  # upholstery, upholster
        hit = lambda text: sum(any(kin(stem(x), stem(y)) for y in set(words(text))) for x in key) / len(key) >= 0.5 if key else True
        if title and not hit(title):
            out["fix"].append(["keyword-title", f"Title doesn't reflect the page's topic '{kw}'."])
        if not hit(" ".join(w[:120])):
            out["fix"].append(["answer-late", f"The first 120 words don't mention '{kw}'. Answer the question first."])
        n = len(re.findall(r"\b" + re.escape(kw.lower()) + r"\b", body.lower()))
        if n >= 5 and n / len(w) > th["keyword_max_share"]:
            out["fix"].append(["keyword-stuffing", f"'{kw}' appears {n} times in {len(w)} words. Write it the way you'd say it."])

    # ---------- VERIFY
    known = brief["numbers"] if brief else set()
    for where, s in [("title", title), ("description", d["description"])] + [("heading", b["text"]) for b in blocks if b["kind"][0] == "h"]:
        odd = numbers(s) - known - {"0", "1"} if brief else None
        if odd and not (where == "heading" and s == title):
            out["verify"].append(f"{where}: {s[:200]}  [not in the brief: {', '.join(sorted(odd))}]")
    for b in prose:
        for s in sentences(b["text"]):
            if len(words(s)) < 4:
                continue
            s = REFERENCE.sub(lambda m: re.sub(r"\d+", "#", m.group(0)), s)
            if b["linked"]:  # the link is the source, but nobody has compared the two yet
                odd = numbers(s) - known - {"0", "1"} if brief else None
                if odd:
                    out["verify"].append(s[:200] + f"  [beside a link: open it and compare {', '.join(sorted(odd))}]")
                continue
            if brief:  # every number should be one the brief gives; this is how a mistyped figure shows up
                odd = numbers(s) - known - {"0", "1"}
            else:
                odd = set().union(*(numbers(m.group(0)) for rx in (NUMBER_CLAIM, RANGE_CLAIM) for m in rx.finditer(s)))
            if odd or VAGUE_CLAIM.search(s):
                out["verify"].append(s[:200] + (f"  [not in the brief: {', '.join(sorted(odd))}]" if brief and odd else ""))

    # ---------- STYLE
    if english:
        hits = {}
        for rx in th["stock_phrases"]:
            for m in re.finditer(r"\b(?:" + rx + r")", body, re.I):
                hits[m.group(0).lower()] = hits.get(m.group(0).lower(), 0) + 1
        total = sum(hits.values())
        if total >= th["stock_min"] and total / max(len(w), 1) * 1000 >= th["stock_per_1000_words"]:
            out["style"].append(["stock-phrases", f"{total} stock phrases: " + ", ".join(sorted(hits))])
    for b in blocks:
        if b["kind"][0] == "h" and b["text"].lower().strip(" :.!?") in th["generic_headings"]:
            out["style"].append(["generic-heading", f"'{b['text']}' says nothing. Use the point or the question of the section."])
        elif b["kind"] == "p" and len(words(b["text"])) > th["paragraph_max_words"]:
            out["style"].append(["long-paragraph", f"{len(words(b['text']))} words: {b['text'][:80]}…"])
    return {"source": src, "kind": kind, "title": title, "words": len(w), "english": english, **out}


def render(r: dict) -> str:
    lines = [f"draft check — {r['source']} ({r['kind']}, {r['words']} words)"]
    for key, label in (("stop", "STOP"), ("fix", "FIX"), ("style", "STYLE")):
        if key == "style" and r["verify"]:
            lines.append(f"VERIFY  {len(r['verify'])} claim(s) or number(s) with no link and no source in the brief — check each, then source, correct or cut it:")
            lines += [f"          - {s}" for s in r["verify"][:20]]
            if len(r["verify"]) > 20:
                lines.append(f"          … {len(r['verify']) - 20} more (--json lists all)")
        lines += [f"{label:<7} {code}: {msg}" for code, msg in r[key]]
    if r["repeats"]:
        lines.append(f"REPEATS {len(r['repeats'])} sentence(s) are on another page already. One line and a link is enough:")
        lines += [f"          - {s}" for s in r["repeats"][:8]]
    if not r["english"]:
        lines.append("STYLE   wording not checked, and numbers written as words weren't either: both lists are English only. Have a native speaker read it.")
    if r["confirm"]:
        lines.append("CONFIRM with the person named that each fact is true and may be published. These are the brief's words: "
                     "read the draft's sentences against them.")
        lines += [f"          - {f}" for f in r["confirm"]]
        if any(MUST.match(f) for f in r["confirm"]):
            lines.append("          'Must say' lines are matched by their words only: check that the draft still means the same.")
    lines.append("ASK     put these to the owner with the draft:")
    lines += [f"          {i}. {q}" for i, q in enumerate(ASK, 1)]
    if r["stop"]:
        lines.append(f"Result: blocked. Clear {len(r['stop'])} STOP line(s) before anyone reviews it.")
    else:
        todo = " and ".join(k.upper() for k in ("fix", "verify") if r[k])
        lines.append((f"Result: not blocked, but clear the {todo} lines before review." if todo else "Result: ready for the owner to review.")
                     + " This is not a quality score: the owner's answers decide.")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("draft", help="Markdown, MDX or HTML file, or a URL (a local dev server is fine; use it for pages written in code)")
    ap.add_argument("--brief", help="the brief this was written from (assets/templates/blog-brief.md)")
    ap.add_argument("--kind", choices=["post", "page"], default="post", help="page skips the author and date checks")
    ap.add_argument("--against", nargs="*", default=[], help="folders or files with the site's other pages and posts: finds near-copies and facts already published")
    ap.add_argument("--state", help="state dir with overrides (default: the project's .get-found, if there is one)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    state = find_state_dir(a.state)
    th = load_reference("thresholds.json", state if state.is_dir() else None)["writing"]
    brief = None
    if a.brief:
        if not Path(a.brief).is_file():
            die(f"no such brief: {a.brief}")
        brief = read_brief(Path(a.brief).read_text(encoding="utf-8", errors="replace"))
    r = check(a.draft, a.kind, brief, a.against, th)
    print(json.dumps({**r, "ask": ASK}, indent=2, ensure_ascii=False) if a.json else render(r))
    raise SystemExit(1 if r["stop"] else 0)


if __name__ == "__main__":
    main()
