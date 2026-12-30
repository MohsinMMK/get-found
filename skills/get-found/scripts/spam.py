"""Checks for things Google's spam policies name, used by audit.py (standard library only).

Finds what a page's own HTML can show: text or links hidden with inline CSS or a <style> rule, affiliate links
without rel="sponsored"/"nofollow", and pages that repeat each other's wording (city or keyword copies). It can't
see bought links, private blog networks or rules in external stylesheets: see references/never-do.md.
"""
from __future__ import annotations

import re
from collections import Counter

from _common import join_url, split_url, path_of, site_key, words
from seen import stuffed

# networks whose links are always affiliate links, and parameters that mark one on a normal shop
AFFILIATE_HOSTS = re.compile(
    r"(^|\.)(amzn\.to|shareasale\.com|shrsl\.com|awin1\.com|linksynergy\.com|anrdoezrs\.net|jdoqocy\.com|tkqlhce\.com|dpbolvw\.net|"
    r"kqzyfj\.com|prf\.hn|pxf\.io|sjv\.io|7eer\.net|hop\.clickbank\.net|avantlink\.com|skimresources\.com|rstyle\.me|fkrt\.it|"
    r"ojrq\.net|tradedoubler\.com|partnerize\.com)$")
AFFILIATE_PARAM = re.compile(r"(^|&)(tag=[\w-]+-\d\d|affid=|aff_id=|affiliate_id=|aff=|affiliate=|ascsubtag=)", re.I)


JUNK = re.compile(r"\b(?:casinos?|online (?:slots?|poker|betting)|viagra|cialis|levitra|tramadol|payday loans?|(?:cheap|fast|instant|quick|easy) (?:cash )?loans?|loans? (?:online|approved|without)|cheap (?:pills|meds|replica)|(?:pills|meds) (?:online|without)|without prescription|"
                  r"replica (?:watch(?:es)?|bags?|handbags?)|crypto(?:currency)? (?:profits?|investments?|signals)|earn \$?\d+ (?:a|per) day|porn|xxx|escorts?|seo services|buy (?:backlinks|followers|instagram)|essay writing service|sports? betting|free spins|jackpot)\b", re.I)
_LABEL = re.compile(r"\W*(?:advertisement|advertorial|sponsored|promoted|paid (?:post|content)|anzeige|werbung|publicité|publi-?rédactionnel|publicidad|pubblicità)\W*", re.I)
_KEYWORDS = re.compile(r"^(?:cheap|best|top|buy|affordable|low[- ]cost|discount|günstige?|billige?|meilleurs?|baratos?)\s+\w+(?:\s+\w+)+$|^(?!.*\bby\b)[\w ]+ (?:near me|online|for sale)$", re.I)
_AI_SPEAKS = re.compile(r"\bas an? (?:AI|artificial intelligence)(?: language)? (?:model|assistant)\b|\bas a (?:large )?language model\b|\bmy (?:knowledge|training)(?: data)? (?:cut-?off|only goes|was last updated)\b|\bI (?:cannot|can['’]t|don['’]t have the ability to) (?:browse|access) (?:the internet|real[- ]time)|"
                        r"\bCertainly! Here(?:['’]s| is| are)\b|\bHere(?:['’]s| is) (?:a|the|your) (?:rewritten|revised|SEO[- ]optimi[sz]ed|optimi[sz]ed) (?:version|article|text|blog post)\b|\[(?:insert|add|your) [\w ]{3,40}\](?!\()|\bRegenerate response\b|\bals KI-Sprachmodell\b|\ben tant que modèle de langage\b|\bcomo modelo de lenguaje\b", re.I)
_MONEY_WORDS = {"buy", "cheap", "sale", "online", "shop", "discount", "deals", "best", "price", "prices", "kaufen", "günstig", "billig", "acheter", "comprar", "barato", "kopen", "goedkoop"}
_ABOUT_AI = re.compile(r"\b(?:AI|KI|IA|chat-?gpt|gpt-?\d?|LLMs?|language models?|claude|gemini|copilot|chatbots?|prompts?|artificial intelligence)\b", re.I)


def is_affiliate(url: str) -> bool:
    u = split_url(url)
    if "tag=googhydr" in u.query:
        return False  # Google's own tag, left in an address that was copied from an ad
    if re.search(r"(^|\.)eventbrite\.", u.hostname or ""):
        return False  # there, aff= only tells the organiser where a visitor came from
    return bool(AFFILIATE_HOSTS.search(u.hostname or "") or AFFILIATE_PARAM.search(u.query))


def qualified(rel: str) -> bool:
    return bool({"sponsored", "nofollow", "ugc"} & set(rel.lower().split()))


_IN_RETURN = (r"\blinks? (?:partners?|exchange|swaps?)\b|\breciprocal links?\b|\bpartner links\b",
              r"\b(?:in return|in exchange)\b[^.!?]{0,80}\b(?:link|place|listed|page|site|here)\b|\blink\b[^.!?]{0,80}\b(?:in return|in exchange)\b",
              r"\b(?:one|a|new) (?:new )?link\b[^.!?]{0,30}\bfor (?:each|every|one|a|your) link\b",
              r"\b(?:put|place|add|paste|copy|publish) (?:this|our|the|a) (?:text|link|code|banner|line)\b[^.!?]{0,60}\b(?:your|their) (?:own )?(?:web ?)?(?:site|page|blog)",
              r"\b(?:check|make sure|see)\b[^.!?]{0,40}\b(?:our|the|your) link\b[^.!?]{0,30}\b(?:still|there|removed|live)\b|\b(?:remove|take down|drop|delete)[^.!?]{0,40}\b(?:link|partners?)\b[^.!?]{0,60}\b(?:remov|no longer|link back|taken down)",
              r"\b(?:link(?:s|ed|ing)?|point(?:s|ed|ing)?) back to (?:us|our)\b|\byou link to us\b|\blinks? to us\b[^.!?]{0,60}\blink to (?:you|them)\b|\bwe link to you\b")


def page_checks(url: str, p, root: str, iss) -> dict:
    """Hidden text and links, unmarked affiliate links on one page. p is a _common.PageParser. Returns facts for odd_pages."""
    own = site_key(split_url(root).hostname or "")
    hidden = {}
    for how, text in p.hidden_text:
        hidden.setdefault(how, []).append(text)
    for how, parts in hidden.items():
        text = " ".join(" ".join(parts).split())
        if how == "opacity 0":  # Google lists it, but on real sites it is nearly always text that fades in
            if len(words(text)) >= 12:
                iss.add("crawlability", "info", "text-opacity-0", f"{len(words(text))} words start at opacity 0: '{text[:80]}…'. Fine if they fade in; if they never appear, it is hidden text", url)
        elif len(words(text)) >= 12:
            iss.add("crawlability", "warn", "hidden-text", f"{len(words(text))} words are hidden from visitors ({how}): '{text[:80]}…'. "
                    "Google's spam policies name this; remove it, or show it", url)
    out = []
    for a in p.anchor_info:
        full = join_url(url, a["href"])
        host = split_url(full).hostname
        if host and full.startswith("http") and site_key(host) != own:
            out.append((full, site_key(host), a))
    tricked = [u for u, _, a in out if a["hidden"] and a["hidden"] != "opacity 0"]
    folded = {h for _, h, a in out if a["folded"] and not a["furniture"] and not qualified(a["rel"])}
    if tricked:
        iss.add("crawlability", "warn", "hidden-links", f"{len(tricked)} links to other sites are hidden from visitors (e.g. {tricked[0]}): remove them. "
                "If you didn't add them, the site may be hacked", url)
    elif len(folded) >= 5:
        iss.add("crawlability", "info", "links-in-hidden-block", f"Links to {len(folded)} other sites sit in a display:none block (e.g. {sorted(folded)[0]}). Fine if a button opens it; if nothing does, remove it", url)
    aff = [u for u, _, a in out if is_affiliate(u) and not qualified(a["rel"])]
    if aff:
        known = [u for u in aff if AFFILIATE_HOSTS.search(split_url(u).hostname or "") or re.search(r"(^|&)tag=[\w-]+-\d\d", split_url(u).query)]
        iss.add("crawlability", "warn" if known else "info", "affiliate-links-unmarked", f"{len(aff)} affiliate links have no rel=\"sponsored\" (or nofollow), e.g. {known[0][:90]}" if known
                else f"{len(aff)} links carry a partner number, e.g. {aff[0][:90]}. If you are paid for them, add rel=\"sponsored\"", url)
    bare = list(dict.fromkeys(u for u, _, a in out if not a["furniture"] and not qualified(a["rel"]) and not is_affiliate(u)))
    listed = place_list(p.main_parts, " ".join([p.title or "", url, *(t for _, t in p.headings)]), " ".join([p.title or "", url]))
    if listed and not listed[2]:
        iss.add("crawlability", "info", "place-list", f"A block of {listed[0]} names stands in the text without a word of explanation: '{listed[1]}…'. If these are places you want to be found for, Google's spam policies name that as keyword stuffing; if not, say above it what they are", url)
    elif listed:
        iss.add("crawlability", "warn", "place-list", f"A block lists {listed[0]} places in a row: '{listed[1]}…'. Google's spam policies name such lists as keyword stuffing. Say something true about the places you serve, or name the area in one sentence", url)
    about = " ".join([p.title or "", *(t for _, t in p.headings)])
    more = other_tricks(url, p, own, out, about, iss)
    paid = says_paid(p.main_parts) if bare else ""
    if paid:
        iss.add("crawlability", "warn", "paid-links-unmarked", f"The page says '{paid[:90]}', and {len(bare)} links to other sites have no rel=\"sponsored\" (or nofollow), e.g. {bare[0][:80]}. "
                "Paid links without it break Google's spam policies: mark every link that was paid for", url)
    return more


def other_tricks(url: str, p, own: str, out: list, about: str, iss) -> dict:
    """More things the spam policies name. out: (address, site, link) of links that leave the site. Returns what site_checks needs."""
    text = " ".join(p.main_parts)
    # ---------- links that hacked sites carry
    foreign = {h: a["text"].strip() for u, h, a in out if not a["comment"] and not a["furniture"] and JUNK.search(a["text"]) and not qualified(a["rel"])}
    if len(foreign) >= 2 and not JUNK.search(about):
        iss.add("crawlability", "error", "links-spam", f"Links that have nothing to do with this page lead to {len(foreign)} other sites: {', '.join(repr(t[:30]) for t in list(foreign.values())[:3])}. This is what hacked sites look like: if you didn't write them, have the site cleaned and change the passwords", url)
    # ---------- places, one per line
    links = {a["text"].strip() for a in p.anchor_info}
    run: list = []
    for part in [*p.main_parts, ""]:
        w = part.split()
        same = bool(run) and 2 <= len(w) <= 6 and part not in links and len(w) >= 2 and (w[:-1] == run[0].split()[:-1] or w[1:] == run[0].split()[1:]) and part not in run
        if same:
            run.append(part)
            continue
        ends = {x.split()[-1] for x in run}
        changing = [x.split()[-1] if len(ends) > 1 else x.split()[0] for x in run]
        if len(run) >= 12 and not re.search(r"[€$£¥₹]|\([A-Z]{3}\b", run[0]) and all(re.fullmatch(r"[^\W\d_][\w'’-]{2,}", x) and x[0].isupper() for x in changing):
            iss.add("crawlability", "warn" if len(run[0].split()) > 2 or _AREA.search(about) else "info", "place-list", f"A list repeats the same words for {len(run)} places: '{run[0]}', '{run[1]}', '{run[2]}' …. Google's spam policies name such lists as keyword stuffing. Name the area in one sentence, and say something true about it", url)
            break
        run = [part] if 2 <= len(w) <= 6 and part not in links else []
    # ---------- telephone numbers
    alone = [x for x in p.main_parts if re.fullmatch(r"\s*(?:\+|0)\d[\d ()/.-]{6,16}\d\s*", x)]
    if len(alone) >= 40 and sum(len(x.split()) for x in p.main_parts if x not in alone and re.search(r"[^\W\d_]{2,}", x)) < 2 * len(alone):
        iss.add("crawlability", "warn", "number-list", f"The page is a list of {len(alone)} telephone numbers and says nothing about them: '{alone[0].strip()}', '{alone[1].strip()}' …. Google's spam policies name such lists as keyword stuffing", url)
    for part in p.main_parts:
        n = len(re.findall(r"(?:\+|\b0)\d[\d ()/-]{6,14}\d", part))
        if n >= 20 and len(re.findall(r"[^\W\d_]{2,}", part)) <= n / 2:
            iss.add("crawlability", "warn", "number-list", f"A block lists {n} telephone numbers without a word about them: '{part[:60]}…'. Google's spam policies name this as keyword stuffing. Give the number people should call", url)
            break
    # ---------- links for sale, links in return for links
    ours = re.search(r"\b(?:on (?:this|our|my) (?:page|site|blog|website)|(?:our|my) (?:page|site|blog|prices?|rates)|contact (?:us|me)|we (?:offer|sell|accept)|advertise (?:here|with us)|write for us)\b", text, re.I)
    sale = next((s for s in re.split(r"(?<=[.!?])\s+", text) if re.search(r"\bdo-?follow\b|\b(?:back)?links? (?:insertion|placement)|\bguest posts?\b|\bsponsored posts?\b|\bbacklinks?\b", s, re.I) and re.search(r"[£$€]\s?\d|\d\s?(?:£|\$|€|EUR|USD|GBP)\b", s) and re.search(r"\b(?:buy|order|get|purchase|from|only|per|each|price|book|costs?|sell)\b", s, re.I) and not _DENIED.search(s)), "")
    if sale and ours:
        iss.add("crawlability", "warn", "links-for-sale", f"The page offers links for money: '{sale[:100]}'. Google's spam policies name buying and selling links that count for ranking: sell advertising with rel=\"sponsored\", and say so", url)
    bare = {h for u, h, a in out if not a["furniture"] and not a["comment"] and not qualified(a["rel"])}
    swap = re.search(r"\blink to (?:us|our (?:site|page|website))\b[^.!?]{0,40}\b(?:we|and we)(?:['’]ll| will)?\b[^.!?]{0,20}\blink\b[^.!?]{0,20}|\bwe(?:['’]ll| will)? link back\b|\b(?:exchange|swap) links with (?:us|our)\b", text, re.I)
    if not swap and len(bare) >= 3:  # no fixed phrase, but two different signs that links are given for links
        signs = [m for r in _IN_RETURN for m in [re.search(r, text, re.I)] if m and not _DENIED.search(text[max(0, m.start() - 40):m.end() + 20])]
        swap = signs[0] if len(signs) >= 2 else None
    if swap and len(bare) >= 3 and not _DENIED.search(swap.group(0)):
        iss.add("crawlability", "warn", "link-exchange", f"The page swaps links ('{swap.group(0).strip()[:70]}') and leads to {len(bare)} other sites without rel=\"nofollow\": Google's spam policies name excessive link exchanges and partner pages made for them. Keep the partners you would recommend anyway", url)
    # ---------- a label for an advert, and a link in it that counts
    for i, part in enumerate(p.main_parts):
        if _LABEL.fullmatch(part):
            near = p.main_parts[i + 1:i + 8]
            ad = next(((u, a["text"].strip()) for u, _, a in out if not a["furniture"] and not a["comment"] and not qualified(a["rel"]) and len(a["text"].split()) >= 2 and a["text"].strip() in near), None)
            if ad and sum(len(words(x)) for x in near) >= 12:
                iss.add("crawlability", "warn" if re.search(r"\bour sponsors?\b", " ".join(near), re.I) else "info", "advert-link-unmarked", f"Below the label '{part.strip()}' the link '{ad[1][:50]}' ({ad[0][:60]}) has no rel=\"sponsored\": if someone paid for this text, Google's spam policies ask for it", url)
                break
    # ---------- code to embed that carries a link with keywords
    code = re.search(r"&lt;a\s[^&]{0,20}href=(?:&quot;|&#34;|[\"'])?https?://(?:www\.)?([\w.-]+)(?:(?!&gt;).){0,200}&gt;((?:(?!&lt;).){6,80})&lt;/a", p.html, re.I | re.S)
    label = code.group(2).strip() if code else ""
    called = {w for w in words((p.meta("og:site_name") or "") + " " + re.sub(r"[-.]", " ", own)) if len(w) > 2}
    if code and site_key(code.group(1)) == own and len(label.split()) >= 4 and not re.search(r"nofollow|sponsored|ugc", code.group(0), re.I) and not called & set(words(label)) and not _KEYWORDS.search(label):
        iss.add("crawlability", "warn" if stuffed(label) or len(_MONEY_WORDS & set(words(label))) >= 1 else "info", "widget-link", f"The code that others should put on their sites carries the link '{label[:50]}' to you: Google's spam policies name keyword links in widgets. Use your name as the text, and add rel=\"nofollow\"", url)
    elif code and (site_key(code.group(1)) == own or re.search(r"\bon (?:your|their|other) (?:own )?(?:web)?(?:site|page|blog)|\bembed\b", text, re.I)) and len(code.group(2).split()) >= 3 and not re.search(r"nofollow|sponsored", code.group(0), re.I) and _KEYWORDS.search(code.group(2).strip()):
        iss.add("crawlability", "warn", "widget-link", f"The code that others should put on their sites carries the link '{code.group(2).strip()[:50]}' to you: Google's spam policies name keyword links in widgets. Use your name as the text, and add rel=\"nofollow\"", url)
    # ---------- words of a writing tool that nobody took out
    if not _ABOUT_AI.search(about):
        kept = re.sub(r"<(blockquote|q|pre|code|textarea|script|style)\b.*?</\1>", " ", p.html, flags=re.I | re.S)
        left = next((m for x in p.main_parts for m in [_AI_SPEAKS.search(x)] if m and not re.search(r"[\"“„«'‘]\s*$", x[:m.start()]) and m.group(0)[:12] in kept), None)
        if left:
            iss.add("ai-readable", "warn", "ai-text-leftover", f"The text still holds words of a writing tool: '{left.string[max(0, left.start() - 10):left.end() + 50].strip()[:110]}'. Nobody has read this page before it went live: check the whole text, and take these words out", url)
    # ---------- a list of products from elsewhere, and nothing else
    aff = [a for u, _, a in out if is_affiliate(u)]
    told = len(words(text)) - sum(len(words(a["text"])) for a in aff)
    if len(aff) >= 10 and told / len(aff) < 15:
        iss.add("crawlability", "warn" if told / len(aff) < 10 else "info", "affiliate-thin", f"{len(aff)} affiliate links and only {told} words of text: Google's spam policies call pages thin that add nothing to what the shop itself says. Write what you tested, measured or compared", url)
    return {"junk": bool(JUNK.search((p.title or "") + " " + " ".join(t for lvl, t in p.headings if lvl == 1))), "words": len(words(text)), "letters": script_of(text),
            "footer": [(h, a["text"].strip()) for u, h, a in out if a["furniture"] and not qualified(a["rel"]) and (JUNK.search(a["text"]) or _KEYWORDS.search(a["text"].strip()))]}


def script_of(text: str) -> str:
    """The alphabet most letters belong to: latin, cyrillic, greek, east asian, arabic …; '' when there is little text."""
    got = Counter()
    for c in text[:6000]:
        o = ord(c)
        if c.isalpha():
            got["latin" if o < 0x250 or 0x1E00 <= o < 0x1F00 else "greek" if o < 0x400 or 0x1F00 <= o < 0x2000 else "cyrillic" if o < 0x530 else "hebrew" if 0x590 <= o < 0x600 else "arabic" if 0x600 <= o < 0x780 or 0xFB50 <= o < 0xFF00 else "thai" if 0xE00 <= o < 0xE80
                else "korean" if 0xAC00 <= o < 0xD7B0 else "chinese or japanese" if 0x3040 <= o < 0xA000 else "other"] += 1
    top = got.most_common(1)
    return top[0][0] if top and sum(got.values()) >= 60 and top[0][1] >= 0.6 * sum(got.values()) else ""


def odd_pages(html_pages: dict, issues) -> None:
    """Pages that don't belong to the site, and links that stand on every page."""
    facts = {u: p["_spam"] for u, p in html_pages.items() if p.get("_spam")}
    if len(facts) < 4:
        return
    some = next(((u, f["footer"]) for u, f in facts.items() if len({h for h, _ in f["footer"]}) >= 2 and any(JUNK.search(t) for _, t in f["footer"])), None)
    rest = Counter(f["letters"] for f in facts.values() if f["letters"])
    for letters, n in rest.items():
        us = [u for u, f in facts.items() if f["letters"] == letters]
        main = rest.most_common(1)[0]
        if letters != main[0] and main[1] >= 4 * n and n <= 3:
            us = [u for u in us if not (html_pages[u].get("_checks") or {}).get("alternates") and not re.search(r"/(?:[a-z]{2}(?:[-_]\w{2,4})?)(?:/|$)|[?&](?:lang|hl|locale)=", split_url(u).path + "?" + split_url(u).query, re.I) and (html_pages[u].get("lang") or "x")[:2].lower() in ("x", *{(html_pages[v].get("lang") or "")[:2].lower() for v in facts if v not in us})]
            if us:
                issues.add("crawlability", "error", "page-foreign", f"{path_of(us[0])} is written in {letters} letters on a site in {main[0]} ones, with no language version around it: '{(html_pages[us[0]].get('title') or '')[:50]}'. Hacked sites get such pages: if you didn't write it, have the site cleaned and let the address answer 410", us[0])
    odd = [u for u, f in facts.items() if f["junk"] and not html_pages[u].get("noindex")]
    if odd and len(odd) <= 0.25 * len(facts):
        issues.add("crawlability", "warn", "page-off-topic", f"{len(odd)} pages are about something the rest of the site never deals with: '{(html_pages[odd[0]].get('title') or '')[:60]}' ({path_of(odd[0])}). If someone else wrote it to use your good name, Google's spam policies call that site reputation abuse; if nobody here knows it, the site was hacked. Remove it, or set it to noindex", odd[0])
    feet = Counter(x for f in facts.values() for x in set(f["footer"]))
    every = [x for x, n in feet.items() if n >= 0.6 * len(facts)]
    if len({h for h, _ in every}) >= 2 or any(JUNK.search(t) for _, t in every):
        issues.add("crawlability", "warn", "footer-links-keywords", f"Every page carries links with search words to other sites: {', '.join(repr(t[:40]) for _, t in every[:3])}. Google's spam policies name such links in footers and templates: remove them, or add rel=\"nofollow\"")
    elif some:
        issues.add("crawlability", "warn", "footer-links-keywords", f"The footer or menu of {path_of(some[0])} carries links with search words to other sites: {', '.join(repr(t[:40]) for _, t in some[1][:3])}. If you didn't add them, the site may be hacked: remove them", some[0])


_POST_AREAS = set("AB AL B BA BB BD BH BL BN BR BS BT CA CB CF CH CM CO CR CT CV CW DA DD DE DG DH DL DN DT DY E EC EH EN EX FK FY G GL GU HA HD HG HP HR HS HU HX IG IP IV KA KT KW KY L LA LD LE LL LN LS LU M ME MK ML N NE NG NN NP NR NW OL OX PA PE PH PL PO PR RG RH RM S SA SE SG SK SL SM SN SO SP SR SS ST SW SY TA TD TF TN TQ TR TS TW UB W WA WC WD WF WN WR WS WV YO ZE".split())
_AREA = re.compile(r"\b(areas?|towns?|cities|locations?|suburbs|villages|neighbou?rhoods|near (?:you|me)|we (?:cover|serve|travel)|serving|orte|städte|einzugsgebiet|zonas|ciudades|pueblos|villes|communes|zone servite|città)\b", re.I)


def place_list(parts: list[str], about: str, top: str = "") -> tuple[int, str, bool] | None:
    """A block that only lists places to rank for: (how many, its start, does the page call them places). about: title, headings and address of the page."""
    for i, part in enumerate(parts):
        codes = [w for w in re.findall(r"\b([A-Z]{1,2})\d{1,2}[A-Z]?\b", part) if w in _POST_AREAS] or re.findall(r"\b\d{5}\b", part)
        if len(codes) >= 20 and len(codes) >= 0.7 * len(part.split()):
            lead = " ".join(parts[max(0, i - 1):i + 1])
            of_use = re.search(r"\b(?:deliver\w*|deliver(?:y|ies)|collect\w*|postage|shipping|zone|surcharge|charge|liefer\w*|livr\w*|env[ií]\w*|consegn\w*|bezorg\w*)\b", lead, re.I)
            return len(codes), part[:80], not of_use and (len(set(codes)) >= 2 or bool(_AREA.search(about + " " + lead)))
        items = [x.strip(" .") for x in re.sub(r",? (?:and|or|und|oder|y|et|e) ", ", ", part).split(",")]
        items = [x for x in items if x]
        named = sum(len(x.split()) <= 3 and x[:1].isupper() for x in items[1:])
        if len(items) >= 20 and named >= 0.9 * (len(items) - 1) and (_AREA.search(about + " " + " ".join(parts[max(0, i - 1):i]) + " " + items[0])):
            near = _AREA.search(" ".join(parts[max(0, i - 1):i]) + " " + items[0]) or _AREA.search(top or about)
            return len(items), part[:80], bool(near)  # a heading somewhere on the page ("Shops near you") says little about this list
        # names without a word that says what they are: only a hint, they may be stops, people or wines
        lead = " ".join(parts[max(0, i - 1):i])
        if len(items) >= 25 and named >= 0.95 * (len(items) - 1) and len(words(lead)) > 12 and not re.search(r":\s*$", lead):
            return len(items), part[:80], False
    return None


# text that says outside links are paid for. Single labels ("Sponsored post") count only as a line of their own
_PAID = re.compile(r"\b(?:pays?|paid|paying) (?:us|me) (?:to (?:publish|write|post|run|include|feature|review|test|try|mention|link|recommend)|for (?:this|the|an?|our|my) (?:article|post|review|feature|link|page|mention|test))\b|"
                   r"\b(?:pays?|paid|paying) (?:us|me)\b[^.!?]{0,60}\b(?:links?|linked|listing|listed|placements?|place here|mention|mentioned|featured)\b|"
                   r"\b(?:this|the) (?:post|article|page|review|section|content|link) (?:is|was|has been) (?:sponsored|paid for)\b|\b(?:in exchange|in return) for (?:a |the |this |your )?(?:back)?links?\b|"
                   r"\blinks? (?:on this page |here |below )?(?:is|are|was|were|has been|have been) (?:paid for|paid(?! (?!by|and|or|for)\w)|sponsored|sold|bought)\b", re.I)
_PAID_LABEL = re.compile(r"\W*(?:(?:sponsored|paid) (?:links?|posts?|articles?|content|listings?|placements?|partners?|partnership|review)|advertorial|(?:advertisement|advertising|promotional|paid) (?:feature|promotion)|(?:lien|article|contenu)s? sponsorisés?|"
                         r"(?:enlaces?|artículos?|contenido) patrocinados?|(?:link|articolo|contenuto) sponsorizzat[oi]|gesponserte[rn]? (?:beitrag|artikel|link)s?|bezahlte[rn]? (?:partnerschaft|link|beitrag)s?)\b", re.I)
_DENIED = re.compile(r"\b(?:not|never|no|nor|none|nobody|without|refuse|don['’]t|doesn['’]t|isn['’]t|aren['’]t|won['’]t|can['’]t|cannot|didn['’]t)\b", re.I)


def says_paid(parts: list[str]) -> str:
    """The words with which a page says that its links or places are paid for, or ''."""
    for s in re.split(r"(?<=[.!?])\s+", " ".join(parts)):
        m = _PAID.search(s)
        if m and not _DENIED.search(s):
            return m.group(0)
    return next((x for x in parts if len(words(x)) <= 8 and _PAID_LABEL.match(x)), "")


def fingerprint(text_parts: list[str], common: set) -> set:
    """Word triples of a page's own text, without the lines most pages share (menus, footers)."""
    w = words(" ".join(t for t in text_parts if t not in common))
    return {tuple(w[i:i + 3]) for i in range(len(w) - 2)}


def same_but_for_names(a: list[str], b: list[str], most: int = 4) -> tuple[set, set] | None:
    """The few words by which two texts differ (a town, a colour), or None when they differ in more. a, b: words in order."""
    x, y = set(a), set(b)
    only_a, only_b = x - y, y - x
    return (only_a, only_b) if 0 < len(only_a) <= most and 0 < len(only_b) <= most and len(x & y) >= 40 else None


_TERMS = re.compile(r"\b(?:deliver(?:y|ed)|shipping|shipped|returns?|send it back|refund|warranty|guarantee|payment|pay by|dispatch|lieferung|versand|rückgabe|garantie|livraison|retours?|envío|devoluci[oó]n|spedizione|reso|verzending)\b", re.I)


def only_terms_shared(a: list[str], b: list[str]) -> bool:
    """Two short product pages that share, word for word, the terms of delivery and return, and else say their own."""
    same = set(a) & set(b)
    x, y = (words(" ".join(t for t in s if t not in same)) for s in (a, b))
    if min(len(x), len(y)) < 8 or len(_TERMS.findall(" ".join(same))) < 2:
        return False
    return len(set(x) & set(y)) <= 0.5 * min(len(set(x)), len(set(y)))


def near_copies(pages: dict, share: float, min_words: int) -> list[list[str]]:
    """Groups of pages with nearly the same wording. pages: {url: [main text parts]}."""
    seen = Counter(t for parts in pages.values() for t in set(parts))
    common = {t for t, n in seen.items() if len(pages) >= 5 and n >= 0.6 * len(pages)}
    home = next((u for u in pages if split_url(u).path in ("", "/")), None)
    if home and 3 <= len(pages) < 5:  # too few pages for that count: what the homepage and all others share is a menu or hidden terms
        common |= {t for t, n in seen.items() if n == len(pages)}
    prints = {u: fingerprint(parts, common) for u, parts in pages.items()}
    prints = {u: s for u, s in prints.items() if len(s) >= min_words}
    text = {u: words(" ".join(t for t in pages[u] if t not in common)) for u in prints}

    def alike(a: str, b: str) -> float:
        got = len(prints[a] & prints[b]) / len(prints[a] | prints[b])
        if got >= share and only_terms_shared([t for t in pages[a] if t not in common], [t for t in pages[b] if t not in common]):
            return 0.0
        swapped = None if got >= share else same_but_for_names(text[a], text[b])
        if not swapped:
            return got
        x, y = (fingerprint([" ".join("_" if w in names else w for w in text[u])], set()) for u, names in ((a, swapped[0]), (b, swapped[1])))
        return len(x & y) / len(x | y)

    urls, group = sorted(prints), {}
    for i, a in enumerate(urls):
        for b in urls[i + 1:]:
            small, big = sorted((len(prints[a]), len(prints[b])))
            if small / big >= 0.6 and alike(a, b) >= share:
                g = group.get(a) or group.get(b) or [a]
                for u in (a, b):
                    if u not in g:
                        g.append(u)
                    group[u] = g
    out = []
    for g in group.values():
        if g not in out:
            out.append(g)
    return out


def differ(group: list[str], own: dict) -> str:
    """' (only these words change: leeds, bradford)' when the pages of a group swap a name."""
    names = []
    for u in group[1:]:
        swapped = same_but_for_names(words(" ".join(own[group[0]])), words(" ".join(own[u])))
        names += sorted((swapped[0] if not names else set()) | swapped[1]) if swapped else []
    return f" (only a few words change: {', '.join(names[:5])})" if names else ""


def site_checks(indexable: dict, th: dict, issues) -> None:
    """Pages that repeat each other. indexable: {url: page} with page["_text_parts"]."""
    own = {u: p["_text_parts"] for u, p in indexable.items()
           if p.get("_text_parts") and (p.get("canonical") or u).rstrip("/") == u.rstrip("/")
           # a big file with hardly any text is filled in by script: what is left is shared pop-ups, not the page
           and not (p.get("html_bytes", 0) > 150_000 and len(words(" ".join(p["_text_parts"]))) < 200)}
    for g in near_copies(own, th["near_copy_page_share"], th["near_copy_page_min_words"]):
        for u in list(g):  # versions of one page in several languages may share names, prices and tables
            others = {(x or "").rstrip("/") for k in ("alternates", "also_alternates") for x in ((indexable[u].get("_checks") or {}).get(k) or {}).values()}
            if len(g) > 1 and any(o != u and o.rstrip("/") in others for o in g):
                g.remove(u)
        if len(g) < 2:
            continue
        shown = ", ".join(path_of(u) for u in g[:6]) + (" …" if len(g) > 6 else "")
        nested = g[0].rstrip("/") != g[1].rstrip("/") and max(g[:2], key=len).startswith(min(g[:2], key=len).rstrip("/") + "/")  # /news and /news/all
        # two pages can be alike by accident (a form, a notice); three, or two that only swap a name, are made that way
        # two short pages share most of what little they have, and so do the pages for the followers of two networks
        thin = len(g) == 2 and (min(len(words(" ".join(own[u]))) for u in g) < 100 or bool(re.search(r"\b(?:instagram|tiktok|facebook|pinterest|youtube)\b", differ(g, own))))
        issues.add("crawlability", "warn" if len(g) > 2 or differ(g, own) and not thin else "info", "near-copy-pages",
                   f"{len(g)} pages have nearly the same text{differ(g, own)}: {shown}. " + (
                       "That is one page under two addresses: keep one, and redirect the other to it or name the first as its canonical" if len(g) == 2 and nested else
                       "If they were made for cities or keywords, Google's spam policies call them doorway pages: merge them, or write what is true only for each one. For variants of one product, point the canonical at one of them"))
