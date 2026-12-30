"""Page and site checks that come from Google's and Bing's documentation, used by audit.py (standard library only).

Each code names its source in SOURCES (ids in references/sources.json). Ratios and word counts are rules of thumb.
"""
from __future__ import annotations

import base64
import concurrent.futures as cf
import functools
import re
from collections import Counter, defaultdict

import basics
from _common import PageParser, asset, fetch, image_size, join_url, split_url, normalize_url, parse_date, parse_html, path_of, has_rule, same_site, see_through, site_key, words
from markup import images_in, number, numbers, structured_data, thumbnails, truthful, types_of, walk, without_context  # noqa: F401  (some are used through this module)
from markup_types import embedded_items
import finer
from finer import PAGE_PATH
import markup_far
import markup_more
import markup_use
import visitors
from seen import ASKS_AGE

SOURCES = {
    "google-merchant-price": ["price-hidden"],
    "google-merchant-misrepresentation": ["claims-too-much"],
    "google-helpful-content": ["title-count", "text-careless", "no-way-to-contact", "text-out-of-date", "facts-disagree", "other-rule", "article-date-missing", "article-author-missing", "author-not-introduced", "no-about-page"],
    "google-http-status": ["not-found-page-bare", "redirect-loop", "redirect-hops", "soft-404-page", "redirect-to-home", "vary-missing"],
    "google-canonical": ["canonical-to-homepage", "canonical-other-page", "canonical-bad-target", "canonical-http", "canonical-in-body", "canonical-fragment", "canonical-ignored", "canonical-relative",
        "canonical-disagree", "links-to-duplicates", "canonical-blocked", "canonical-by-script", "canonical-own-parameter", "canonical-chain"],
    "google-pagination": ["canonical-to-first-page", "robots-blocks-lists", "list-scroll-only"],
    "google-multi-regional": ["language-redirect", "version-not-translated", "languages-side-by-side", "languages-only-in-form", "language-same-address", "versions-not-linked", "languages-by-parameter"],
    "google-links": ["scroll-reset", "links-not-crawlable", "links-bad-address", "links-empty", "links-generic-text", "orphan-page", "links-long-text", "links-unencoded", "links-to-redirects", "list-button-only",
        "links-only-in-select"],
    "google-hreflang": ["hreflang-bad-code", "hreflang-not-absolute", "hreflang-no-return", "hreflang-no-self", "hreflang-broken", "hreflang-extra-attribute", "hreflang-three-letters", "hreflang-twice",
        "hreflang-in-body", "hreflang-no-default", "hreflang-lists-differ", "hreflang-missing", "hreflang-bad-target"],
    "google-snippets": ["description-keywords", "description-other-topic", "description-is-title", "descriptions-alike"],
    "google-title-links": ["titles-boilerplate", "title-old-year", "title-language", "title-multiple", "title-half-empty", "template-leftover", "titles-one-word", "title-other-topic", "head-differs", "h1-small", "h1-doubled", "h1-twice"],
    "google-spam-policies": ["bot-sees-different", "keyword-stuffing", "page-does-nothing", "doorway-pages", "text-spun", "back-button-hijack", "search-words-list", "sneaky-redirect", "empty-list-page", "pages-from-one-sentence", "script-obfuscated", "hidden-links", "hidden-text",
        "text-not-visible", "text-opacity-0", "links-in-hidden-block", "hidden-iframe", "links-spam", "place-list", "number-list", "link-exchange", "links-for-sale", "affiliate-thin", "ai-text-leftover",
        "widget-link", "footer-links-keywords", "near-copy-pages", "page-foreign", "page-off-topic", "links-only-for-google", "bot-sees-less", "embeds-without-text"],
    "google-prevent-abuse": ["comment-spam"],
    "google-valid-metadata": ["head-broken"],
    "google-url-structure": ["links-hash-routes", "links-session-id", "address-case-twins", "endless-calendar", "endless-addresses", "links-odd-parameters", "links-relative-date", "links-personal-data", "links-tracking", "links-do-something", "address-underscores", "address-says-nothing", "address-order-twins"],
    "google-robots-spec": ["robots-line-ignored", "robots-allow-cancels", "robots-txt-noindex", "robots-sitemap-relative", "robots-encoding", "robots-line-unread", "robots-rule-path", "robots-redirects", "robots-rule-regex", "robots-rule-case",
        "robots-other-for-google", "robots-own-group", "redirect-into-closed", "robots-differ-by-address"],
    "google-js-seo": ["text-removed-by-script", "text-only-by-script", "only-loading", "script-redirect", "page-only-forwards", "noindex-by-script", "content-behind-hash", "soft-404-by-script", "title-by-script", "component-hides-text", "content-blocked",
        "video-after-click", "links-by-script", "links-removed-by-script", "description-by-script", "hreflang-by-script", "jump-links-broken"],
    "google-fix-js": ["script-error", "content-needs-location", "content-needs-camera", "content-from-storage", "content-by-websocket", "cookies-needed"],
    "google-verify-googlebot": ["googlebot-refused"],
    "chrome-render-blocking": ["script-holds-up-page"],
    "webdev-responsive": ["wider-than-phone"],
    "google-breadcrumb": ["breadcrumb-backwards", "breadcrumb-incomplete", "breadcrumb-short", "breadcrumb-bad-address", "breadcrumb-other-page",
        "breadcrumb-format", "breadcrumb-not-as-shown", "breadcrumb-other-site"],
    "google-merchant-listing": ["price-format", "price-currency", "price-expired", "sd-decimal-comma", "offer-no-price", "gtin-wrong",
        "offer-format", "offer-kind", "price-old", "price-type", "product-no-image", "brand-value", "sku-format"],
    "google-review-snippet": ["rating-out-of-range", "rating-zero", "rating-from-elsewhere", "reviews-left-out",
        "rating-average-wrong", "rating-no-average", "rating-of-category", "rating-wrong-type", "review-author-filler", "review-other-item"],
    "google-dates": ["dates-disagree", "date-not-as-shown", "date-not-visible"],
    "google-redirects": ["redirect-for-a-while", "moved-by-note", "redirect-temporary-inside", "meta-refresh-redirect", "http-not-redirected", "www-duplicate", "redirect-wrong-target", "redirect-through-http"],
    "google-mobile-first": ["image-blurry", "ads-fill-screen", "mobile-less-content", "text-after-click", "viewport-fixed", "text-hidden-on-phones", "phone-page-broken", "phone-page-canonical", "phone-page-unannounced", "phone-refused", "sent-elsewhere", "mobile-no-alt", "needs-plugin", "text-too-small"],
    "google-crawl-budget": ["server-slow", "answers-fail-at-times"],
    "google-video": ["video-no-address", "video-thumbnail-transparent", "video-thumbnail-changes", "video-thumbnail-broken", "video-file-blocked", "video-file-broken", "video-no-file"],
    "google-interstitials": ["full-screen-popup", "redirect-to-gate", "age-gate-blocks-text", "fixed-bars-large"],
    "google-robots-intro": ["robots-names-secrets", "resources-blocked", "blocked-linked-page", "subdomain-closed", "search-pages-open"],
    "google-robots-meta": ["nosnippet-open", "noindex-linked-page", "noindex-unreadable", "robots-rule-unknown", "nofollow-page", "unavailable-after-past", "nosnippet-main", "robots-value-wrong", "noimageindex",
        "robots-rule-alone", "nosnippet-wrong-tag", "robots-values-differ", "file-noindex", "noindex-for-some", "frame-noindex", "robots-name-unknown"],
    "google-images": ["svg-no-title", "alt-file-name", "text-in-picture", "image-broken", "image-heavy", "images-no-src", "images-blocked", "alt-keywords", "image-only-in-css", "main-image-lazy", "picture-no-img", "image-format", "og-image-logo",
        "og-image-same", "alt-repeated", "image-in-svg", "main-image-in-css", "image-address-changes", "images-refused-to-google", "image-only-srcset", "image-file-name"],
    "google-sd-policies": ["markup-wrong-type", "sd-missing", "price-not-on-page", "rating-not-on-page", "self-serving-rating", "job-expired", "event-over", "date-in-future", "markup-not-on-page", "stock-not-as-shown",
        "markup-image-broken", "sd-no-context", "sd-type-typo", "sd-length", "dates-backwards", "sd-unknown-value", "text-garbled", "jsonld-wrong-script",
        "rating-same-everywhere", "markup-image-blocked", "markup-image-placeholder", "markup-image-no-picture", "image-object-empty", "markup-address-dead", "reviews-for-reward", "markup-html-in-name"],
    "google-qualify-links": ["comment-links-open", "links-nofollow-internal", "advert-link-unmarked", "links-look-like-text", "paid-links-unmarked", "affiliate-links-unmarked", "rel-unknown", "links-all-nofollow"],
    "google-page-experience": ["no-https", "mixed-content", "images-over-http", "viewport-no-zoom"],
    "google-faceted": ["links-many-parameters", "sorted-lists-open"],
    "google-pause-business": ["closed-no-retry", "closed-for-now", "notice-answers-200"],
    "google-amp-validate": ["amp-broken", "amp-invalid"],
    "google-sitemaps": ["sitemap-bad-lastmod", "sitemap-uniform-lastmod", "sitemap-too-many-urls", "sitemap-encoding", "sitemap-index-other-site", "sitemap-namespace", "sitemap-http", "sitemap-lastmod-future", "sitemap-index-nested", "sitemap-lists-sitemaps", "sitemap-lastmod-now"],
    "google-image-sitemaps": ["sitemap-image"],
    "google-video-sitemaps": ["sitemap-video-region", "sitemap-video-expired", "sitemap-video-not-on-page", "sitemap-video"],
    "google-news-sitemaps": ["sitemap-news"],
    "google-favicon": ["favicon-blocked", "favicon-format", "favicon-small", "favicon-changes"],
    "google-site-names": ["website-name", "website-name-two", "website-url-wrong"],
    "google-organization": ["logo-blocked", "logo-too-small", "logo-unreachable",
        "organisation-address"],
    "google-local-business": ["phone-no-country-code", "hours-format", "geo-imprecise", "geo-format", "hours-not-as-shown",
        "business-type-general", "country-code", "geo-wrong", "hours-incomplete", "hours-out-of-date", "hours-round-the-clock", "branch-markup-incomplete", "branch-same-url"],
    "google-article": ["sd-author-name", "sd-date-format", "article-image", "headline-not-as-shown",
        "author-address", "author-type", "author-missing-in-markup", "date-no-zone", "markup-image-small"],
    "google-event": ["event-only-online", "event-no-address", "event-is-no-event", "event-date-not-as-shown", "event-list-markup", "event-midnight", "event-name-promo", "event-not-public", "event-status-not-as-shown",
        "event-place-thin", "event-several-dates", "event-ticket-status", "event-time-missing", "event-time-offset"],
    "google-job-posting": ["job-no-country", "job-list-markup", "job-costs-money", "job-description-short", "job-is-no-job", "job-no-apply", "job-not-remote", "job-title-extra", "salary-not-as-shown",
        "job-closing-date", "job-dates", "job-description-plain", "job-place", "job-remote", "salary-format", "salary-missing"],
    "google-recipe": ["recipe-is-no-food", "recipe-list-markup", "recipe-steps-empty",
        "recipe-ingredients-format", "recipe-steps-format", "recipe-times"],
    "google-video-markup": ["video-expired", "video-address", "sd-duration-format", "video-blocked", "video-clip", "video-not-on-page", "video-thumbnail-small", "videos-same-name", "video-no-markup",
        "video-live"],
    "google-qapage": ["qa-page-misused", "qa-answer-short",
        "qa-answers-missing"],
    "google-paywalled": ["paywall-selector", "paywall-unmarked",
        "paywall-open"],
    "bing-guidelines": ["bing-noindex", "ai-instructions"],
    "indexnow-docs": ["indexnow-key-format"],
    "google-page-indexing": ["page-sent-as-file", "login-instead-of-page"],
    "webdev-cls": ["ad-no-height", "iframe-no-size", "images-no-size", "banner-pushes-text"],
    "webdev-lcp": ["flicker-snippet", "image-in-html", "main-image-low-priority", "page-hidden-until-script", "many-stylesheets", "script-heavy-head", "style-holds-up-page", "main-image-late", "largest-late", "preload-unused", "styles-heavy"],
    "webdev-bfcache": ["unload-handler", "no-store", "beforeunload-always"],
    "google-explicit": ["marked-adult"],
    "webdev-permissions": ["permission-at-load"],
    "webdev-loading": ["styles-one-by-one"],
    "webdev-animations": ["animation-moves-layout"],
    "webdev-long-tasks": ["long-task"],
    "webdev-tap-targets": ["tap-targets-small"],
    "chrome-text-compression": ["not-compressed"],
    "webdev-preload": ["preload-without-as"],
    "chrome-dom-size": ["dom-large"],
    "google-course": ["course-name-promo"],
    "google-discussion-forum": ["forum-markup-misused",
        "forum-author", "forum-comment-incomplete", "post-text-cut"],
    "google-product-snippet": ["product-list-markup", "pros-cons-on-shop"],
    "google-product-variants": ["variant-codes",
        "variant-address", "variant-incomplete", "varies-by"],
    "google-carousel": ["list-markup"],
    "google-speakable": ["speakable-selector"],
    "google-profile-page": ["profile-markup-misused"],
    "google-canonicalization": ["noindex-and-canonical", "links-test-host", "address-twins"],
    "google-canonical-trouble": ["canonical-other-language", "canonical-other-site"],
    "webdev-video": ["video-no-poster"],
    "google-lazy-loading": ["frame-no-src"],
    "webdev-iframe-lazy": ["iframe-not-lazy"],
    "webdev-images": ["srcset-no-sizes", "image-larger-than-shown", "image-old-format", "pictures-heavy"],
    "google-technical": ["main-empty"],
    "google-crawl-errors": ["soft-404", "address-any-words", "list-never-ends", "redirects-to-one-page", "file-address-changes", "file-missing"],
    "google-starter-guide": ["headings-skip", "text-in-one-block"],
    "webdev-fonts": ["icon-font", "preload-font-twice", "font-hides-text", "font-in-css", "font-no-fallback", "font-heavy", "preconnect-fonts"],
    "webdev-font-size": ["fonts-many"],
    "webdev-preconnect": ["preconnect-no-crossorigin", "preconnect-many"],
    "webdev-third-party": ["head-scripts-block", "document-write"],
    "webdev-blocking-css": ["print-style-blocks"],
    "google-file-types": ["file-type-odd", "charset-missing", "file-wrong-type"],
    "google-discover": ["large-previews-not-allowed"],
    "google-keep-out": ["login-page-open"],
    "google-shop-pages": ["shop-no-returns"],
    "google-crawlers-overview": ["no-304", "last-modified-invalid", "file-too-large", "no-change-signal"],
    "google-site-move": ["canonical-old-address", "links-old-address"],
    "google-images-block": ["image-noindex"],
    "webdev-top-cwv": ["priority-on-all", "busy-at-load"],
    "webdev-img-lazy": ["images-not-lazy"],
    "google-developers": ["text-in-css", "text-in-canvas"],
    "webdev-http-cache": ["files-not-cached", "cache-no-version"],
    "google-sd-intro": ["sd-context", "sd-property-typo", "markup-leftover", "sd-range", "sd-url-format"],
    "google-sd-gallery": ["markup-retired"],
    "google-shipping-policy": ["shipping-details", "delivery-time"],
    "google-return-policy": ["return-terms"],
}

ISO639 = set("aa ab ae af ak am an ar as av ay az ba be bg bh bi bm bn bo br bs ca ce ch co cr cs cu cv cy da de dv dz ee el en eo es et eu fa ff fi fj fo fr fy ga gd gl gn gu gv ha he hi ho hr ht hu hy hz ia id ie ig ii ik io is it iu ja jv ka kg ki kj kk kl km kn ko kr ks ku kv kw ky la lb lg li ln lo lt lu lv mg mh mi mk ml mn mr ms mt my na nb nd ne ng nl nn no nr nv ny oc oj om or os pa pi pl ps pt qu rm rn ro ru rw sa sc sd se sg si sk sl sm sn so sq sr ss st su sv sw ta te tg th ti tk tl tn to tr ts tt tw ty ug uk ur uz ve vi vo wa wo xh yi yo za zh zu".split())
ISO3166 = set("AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW".split())

NOT_FOUND = re.compile(r"\b(page|class|product|item|event|article|post|listing|job|course|content)?\s*(can(?:no|'|’)?t (?:be found|find)|couldn['’]t find|could not (?:find|be found)|not found|no longer (?:available|exists?|here)|"
                       r"doesn['’]t exist|does not exist|has been removed|introuvable|nicht gefunden|no encontrad[ao]|non trovat[ao])|\b(?:error|http) 404\b|^\s*404\b", re.I)
A_WHILE = re.compile(r"\b(?:(?:closed?|paus(?:ed?|es)|rests?|resting|unavailable|away|sleeps?|on hold|break) [^.!?|]{0,40}?\b(?:until|till|for the winter|for the season)\b|(?:back|again|returns?|re-?opens?|resumes?|starts again) (?:in|on|from) (?:\d|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|spring|summer|autumn|winter|mon|tue|wed|thu|fri|sat|sun)\w*|temporarily (?:closed|unavailable|moved)|vorübergehend|wieder ab|temporairement|temporalmente|temporaneamente)", re.I)
FAILED = re.compile(r"\bsomething (?:went|has gone) wrong\b|\b(?:could(?:n['’]t| not)|can(?:['’]t|not)|failed to|unable to) (?:be )?(?:load(?:ed)?|display(?:ed)?|show(?:n)?|open(?:ed)?|retrieve[d]?|fetch(?:ed)?|process(?:ed)?)\b(?! (?:the )?(?:images?|video|map|comments|reviews)\b)|"
                    r"\b(?:an?|unexpected|internal|server|fatal|database|application) (?:unexpected |internal |unknown |server |technical )?error\b(?: (?:has )?occurred)?|^\W*(?:error|oops)\b|\bpage is (?:broken|temporarily unavailable)\b|\bservice unavailable\b|\bes ist ein fehler\b|\bune erreur\b|\bha ocurrido un error\b", re.I)
UTILITY = re.compile(r"/(login|log-in|signin|sign-in|signup|sign-up|register|account|my-|cart|basket|checkout|wishlist|search|print|admin|wp-|cdn-cgi|api|feed|rss|thank|privacy|terms|legal|"
                     r"cookies?|imprint|impressum|disclaimer|policies|tags?|authors?|page/\d|preview|draft|unsubscribe|forms?/recommend|data-?protection|datenschutz|password|download|(?:edit|create|delete|history|revisions?|diff|reply)(?:/|$))", re.I)
SELLS = re.compile(r"/(products?|shop|store|collections?|categor(?:y|ies)|pricing|prices?|services?|courses?|classes|events?|treatments?|rooms?|menu|hire|rental|locations?|branches|blog|guides?)(/|$|[-_.])", re.I)
GENERIC_LINK = set("""click here|here|read more|more|learn more|this|link|this page|see more|continue|continue reading|details|website|find out more|more info|more information|see here|this link|go|there|view|open|click|more details|discover more
hier|da|dort|mehr|mehr erfahren|weiterlesen|weiter|hier klicken|klicken sie hier|mehr infos|mehr dazu|zum artikel|ici|cliquez ici|en savoir plus|lire la suite|lire plus|plus|voir plus|suite|par ici|là|aquí|aqui|haz clic aquí|leer más|más|ver más|saber más|más información|allí
qui|clicca qui|leggi tutto|leggi di più|continua|scopri di più|di più|altro|là|hier klikken|klik hier|lees meer|meer|verder lezen|meer weten|daar|clique aqui|leia mais|saiba mais|mais|ver mais|här|klicka här|läs mer|mer|läs vidare|her|klik her|læs mere|mere|les mer|klikk her
tutaj|kliknij tutaj|czytaj więcej|więcej|zde|klikněte zde|více|číst dál|täältä|lue lisää|tässä""".replace("\n", "|").split("|"))
# common words that belong to one language only
_COMMON = {
    "en": "the and for with your our from how what are our you this that which when where", "fr": "les des pour avec votre notre dans sur aux est vous nous qui",
    "de": "der das und für mit ihre unser den eine ein von zu ist wir sie nicht auf", "es": "los las del para con una por el su y nuestra más cómo",
    "it": "il gli della di per con nel che sono dei alla più", "pt": "os dos das para com uma em seu não são às mais", "nl": "het een van voor met uw op en niet wij onze",
    "sv": "och för med att på ett inte vi är som", "pl": "w na do z dla jest nie się oraz jak", "da": "og med til det ikke vi er på som",
}
_ONCE = Counter(w for ws in _COMMON.values() for w in set(ws.split()))
OWN_WORDS = {w: lang for lang, ws in _COMMON.items() for w in ws.split() if _ONCE[w] == 1}

# codes that name a country in most people's minds and another language in hreflang
COUNTRY_NOT_LANGUAGE = {"be": "Belarusian", "ch": "Chamorro", "se": "Northern Sami", "br": "Breton", "ar": "Arabic", "co": "Corsican", "cu": "Church Slavonic", "si": "Sinhala", "my": "Burmese", "ie": "Interlingue", "lu": "Luba-Katanga", "ee": "Ewe", "cr": "Cree", "ve": "Venda"}
OTHER_SCRIPT = set("am ar as be bg bn bo dv dz el fa gu he hi hy ii ja ka kk km kn ko ky lo mk ml mn mr my ne or pa ps ru si sr ta te tg th ti ug uk ur yi zh".split())


def language(w: list[str], least: int) -> str | None:
    """The language most of these words belong to, by words that only one language uses; None when unclear."""
    top = Counter(OWN_WORDS[x] for x in w if x in OWN_WORDS).most_common(2)
    return top[0][0] if top and top[0][1] >= least and (len(top) == 1 or top[0][1] >= 3 * top[1][1]) else None


def latin_share(text: str) -> float:
    letters = [c for c in text if c.isalpha()]
    return sum(c < "\u0250" for c in letters) / len(letters) if letters else 1.0


def title_language(title: str, main: str) -> bool:
    """Is the title in another language or script than the text? Names and works quoted in the text don't count."""
    t, m = words(re.sub(r"\S+\.[a-z]{2,}\b", " ", title, flags=re.I)), words(main)  # "Shop.com" is a name, not Portuguese
    if len(t) < 3 or len(m) < 60 or sum(w in set(m) for w in t) > 0.5 * len(t):
        return False
    a, b = language(t, 1 if len(t) >= 5 else 2), language(m, 8)  # "En hire | Shop": one short word proves nothing
    return bool(a and b and a != b) or (len(t) >= 4 and latin_share(title) > 0.95 and latin_share(main) < 0.4)


_GO = r"location(?:\.href|\.assign|\.replace)?\s*(?:=(?!=)|\()\s*['\"`](?!#)"


def unmasked(target: str) -> str:
    """Some shops write their script links in base64 ("L3JldGFpbGVycy8=" is /retailers/)."""
    if re.fullmatch(r"(?:aHR0c|L)[A-Za-z0-9+/]{6,}={0,2}", target):
        try:
            return base64.b64decode(target + "=" * (-len(target) % 4)).decode("utf-8")
        except ValueError:
            pass
    return target


def takes_over_back(scripts: list[str]) -> bool:
    """A page's own script adds a history entry and sends people who press Back to another place, or keeps them here."""
    for js in scripts:
        for m in re.finditer(r"popstate", js) if "pushState" in js else []:
            handler = js[m.end():m.end() + 500]
            if re.search(_GO + r"|\b[\w$.]+\.(?:forward\(\s*\)|go\(\s*1\s*\))|pushState\([^)]*location\.href", handler):
                return True
    return False


def _marks(html: str) -> dict:
    """{name of a data attribute: the addresses in it}."""
    out: dict = {}
    for name, to in re.findall(r"\sdata-([\w-]+)=[\"'](/[\w%.~/-]+)[\"']", html[:400_000]):
        out.setdefault(name.lower(), []).append(to)
    return out


def loads_on_click(scripts: list[str], marks: dict | None = None) -> list[str]:
    """Addresses that an inline script fetches after a click and writes into the page. marks: {name of a data attribute: its addresses}."""
    out = []
    for js in scripts:
        for m in re.finditer(r"(?:addEventListener|\.on|\.one)\(\s*['\"](?:click|toggle)['\"]|\.(?:onclick|ontoggle)\s*=|\.click\(", js):
            handler = js[m.end():m.end() + 700]
            out += re.findall(r"\)\s*\.load\(\s*['\"]([^'\" ]+)", handler)[:1]
            got = re.search(r"fetch\(\s*(?:[\w$.]+\.)?dataset\.(\w+)\s*\)|fetch\(\s*[\w$.]+\.getAttribute\(\s*['\"]data-([\w-]+)", handler)
            if got and re.search(r"innerHTML|insertAdjacentHTML|append|replaceChildren", handler):
                name = got.group(2) or re.sub(r"([A-Z])", r"-\1", got.group(1)).lower()
                out += (marks or {}).get(name, [])[:2]
        for m in re.finditer(r"addEventListener\(\s*['\"]click['\"]|\.onclick\s*=", js):
            handler = js[m.end():m.end() + 900]
            got = re.search(r"fetch\(\s*['\"]([^'\"]+)['\"]\s*\)", handler)  # a second argument means a form or an API call
            if got and re.search(r"innerHTML|insertAdjacentHTML|append|replaceChildren|textContent", handler[got.end():]):
                out.append(got.group(1))
    return out


def bad_hreflang(code: str) -> str | None:
    if code.lower() == "x-default":
        return None
    parts = code.split("-")
    if re.fullmatch(r"[A-Za-z]{3}", parts[0]):
        return None  # a real language without a two-letter code; Google documents ISO 639-1 only, see page_checks
    if parts[0].lower() not in ISO639:
        return f"'{code}' ('{parts[0]}' is not a language code" + (", and a country alone is not allowed)" if parts[0].upper() in ISO3166 else ")")
    rest = [p for p in parts[1:] if len(p) != 4]
    if rest == ["419"]:
        return None  # Latin America: no country code, yet Google's own sites use it
    if rest and (len(rest) > 1 or rest[0].upper() not in ISO3166):
        return f"'{code}'" + (" (the United Kingdom is GB)" if rest[0].upper() == "UK" else f" ('{rest[0]}' is not a country code)")
    return None


REACH_TEXT = re.compile(r"[\w.+-]+@[\w-]+\.\w{2,}|(?:\+|\b00|\(0|\b0)\d[\d ().-]{6,}\d")


def page_checks(url: str, p: PageParser, root: str, title: str, desc: str, h1s: list, objs: list, text: str, iss, sent_rules: str = "", refresh: str = "") -> dict:
    """Checks on one page. Returns what site_checks needs later."""
    n_words = len(words(text))
    # ---------- a page that says it isn't there, but answers 200
    main = " ".join(p.main_parts)
    says = NOT_FOUND.search(title) or next((m for m in map(NOT_FOUND.search, h1s) if m), None) or (NOT_FOUND.search(main[:300]) if len(words(main)) < 60 else None)
    if says and re.search(r"\b(?:if|when|in case|should) (?:you|we|i|one)\W*$", says.string[:says.start()], re.I):
        says = None  # "if you can't find that email, ring us"
    if says and len(words(main)) >= 60 and (re.search(r"[\"“„«'‘]\s*$", says.string[:says.start()]) or len(words(says.string)) - len(words(says.group(0))) >= 5):
        says = None  # an article that quotes the words
    if says and len(words(main)) < 150:
        iss.add("crawlability", "warn", "soft-404-page", f"The page says '{says.group(0).strip()}' but answers 200. Return 404 or 410, or a 301 to a page that replaces it", url)
    failed = None if says else FAILED.search(title) or next((m for m in map(FAILED.search, h1s) if m), None) or (FAILED.search(main[:200]) if len(words(main)) < 60 else None)
    if failed and len(words(main)) < 80:
        iss.add("crawlability", "info" if p.root_containers else "warn", "soft-404-page", f"The page shows an error ('{failed.group(0).strip()[:60]}') but answers 200, so Google may keep it in its results or call it a soft 404. Repair the page; while it can't be shown, answer 404, 410 or 503", url)
    # ---------- description made of keywords
    parts = [x.strip() for x in re.split(r"[,;|]", desc) if x.strip()]
    if len(parts) >= 5 and sum(len(x.split()) <= 4 for x in parts) >= 0.8 * len(parts) and not re.search(r"[.!?]\s", desc + " "):
        iss.add("titles", "warn", "description-keywords", f"The description is a list of keywords: '{desc[:80]}'. Write one or two sentences about the page", url)
    year = re.search(r"\b(20\d\d)\b", title)
    changed = max((d.date() for o in objs for k in ("dateModified", "datePublished") if (d := parse_date(o.get(k)) if isinstance(o.get(k), str) else None)), default=None)
    if year and changed and int(year.group(1)) < changed.year - 1 and re.search(r"\b(best|guide|price|cost|top|review)", title, re.I):
        iss.add("titles", "info", "title-old-year", f"The title says {year.group(1)}, but the page was changed in {changed.year}: update the title if the content is current", url)
    said = " ".join(h1s)
    if year and re.search(r"\b20\d\d\b", said) and year.group(1) not in said and len(set(re.findall(r"\b20\d\d\b", title))) == 1:
        iss.add("titles", "warn", "title-old-year", f"The title says {year.group(1)}, the heading says {re.search(r'20[0-9][0-9]', said).group(0)}: correct the one that is out of date", url)
    if title_language(title, main):
        iss.add("titles", "warn", "title-language", f"The title '{title[:70]}' is in another language or script than the text. Google may show a title of its own instead", url)
    # ---------- a language version whose text was never translated
    own = next((l.get("hreflang", "") for l in p.link_rel("alternate") if (normalize_url(l.get("href", ""), url) or "").rstrip("/") == url.rstrip("/") and l.get("hreflang", "").lower() != "x-default"), "")
    folder = re.match(r"/([a-z]{2})(?:-[a-z]{2})?/", split_url(url).path, re.I)
    code = (own or (p.lang if folder and p.lang[:2].lower() == folder.group(1).lower() else "")).split("-")[0].lower()
    running_text = " . ".join(t for t in p.prose_parts if len(t.split()) >= 12)
    running = words(running_text)
    is_in = language(running, 12) if len(running) >= 80 else None
    if own and code in COUNTRY_NOT_LANGUAGE and not is_in:  # few words, or short sentences: the page's own lang says it too
        everything = words(" ".join(p.main_parts))
        is_in = language(everything, 8) if len(everything) >= 40 else None
        is_in, running_text = (is_in, " ".join(p.main_parts)) if is_in and p.lang[:2].lower() in ("", is_in) else (None, "")
    odd_one = is_in and code in {*COUNTRY_NOT_LANGUAGE, *OTHER_SCRIPT} and latin_share(running_text) > 0.95
    if own and odd_one:
        iss.add("crawlability", "warn", "version-not-translated", f"hreflang '{own}' stands for this page, but its text is in '{is_in}'. " + (f"'{code}' is the language {COUNTRY_NOT_LANGUAGE[code]}, not the country: for people there write '{is_in}-{code.upper()}'" if code in COUNTRY_NOT_LANGUAGE
                else f"Name the language people read, such as '{is_in}'"), url)
    elif code in _COMMON and is_in and is_in != code:
        iss.add("crawlability", "warn", "version-not-translated", f"This is the '{code}' version of the page, but its text is in '{is_in}'. Google goes by the text people see, so searches in '{code}' may not find the page: translate the text, or take the page out of the language versions", url)
    # ---------- metadata after a tag that doesn't belong in <head>
    if p.head_ended_by and p.lost_in_body:
        iss.add("crawlability", "warn", "head-broken", f"<{p.head_ended_by}> stands inside <head>, so Google ignores what comes after it: {', '.join(dict.fromkeys(p.lost_in_body))}. Move that tag into <body>", url)
    if takes_over_back(p.inline_scripts):
        iss.add("crawlability", "warn", "back-button-hijack", "A script on the page changes what the Back button does (pushState with a popstate handler that sends people elsewhere). "
                "Google's spam policies name this: remove the script, also when an ad or marketing tool added it", url)
    # ---------- links
    normal = {normalize_url(join_url(url, h)) for h in p.anchors if h}
    script = [(t, unmasked(target)) for t, target in p.script_links if target]
    dead = [t for t, target in script if same_site(join_url(url, target), root) and not UTILITY.search(target) and normalize_url(join_url(url, target)) not in normal]
    if dead:
        iss.add("crawlability", "warn", "links-not-crawlable", f"{len(dead)} links work only by script (e.g. '{dead[0][:40]}'): Google follows <a href=\"…\"> only", url)
    broken = [h for h in dict.fromkeys(re.sub(r"[\t\r\n]", "", x) for x in p.anchors) if re.match(r"https?:", h.strip(), re.I) and (not split_url(h.strip()).netloc or re.match(r"https?://(?:https?(?::|/|$)|[^/]*[\s\[\]{}<>\"%])", h.strip(), re.I))]
    if broken:
        iss.add("crawlability", "warn", "links-bad-address", f"{len(broken)} links have an address nobody can open, e.g. '{broken[0].strip()[:80]}'. Often a shortcode or template that was not filled in, or https:// written twice", url)
    empty = [a["href"] for a in p.anchor_info if not a["text"] and not a["hidden"] and not a["folded"] and not a["href"].startswith("#")]
    if empty:
        iss.add("ai-readable", "info", "links-empty", f"{len(empty)} links have no text or image alt (e.g. {empty[0][:60]})", url)
    vague = [a["text"] for a in p.anchor_info if a["text"].lower().strip(" .>→»") in GENERIC_LINK]
    if len(vague) >= 3:
        iss.add("ai-readable", "info", "links-generic-text", f"{len(vague)} links say only {', '.join(repr(x) for x in list(dict.fromkeys(v.strip() for v in vague))[:3])}: name what they lead to", url)
    # ---------- language versions
    alts, three, twice = {}, [], {}
    for l in p.link_rel("alternate"):
        code, href = l.get("hreflang", "").strip(), l.get("href", "").strip()
        if not code:
            continue
        bad = bad_hreflang(code)
        if bad:
            iss.add("crawlability", "warn", "hreflang-bad-code", f"hreflang {bad}: use a language, or language-COUNTRY, such as en or en-GB", url)
        elif re.match(r"[A-Za-z]{3}(-|$)", code):
            three.append(code)
        if not href.lower().startswith("http"):
            iss.add("crawlability", "warn", "hreflang-not-absolute", f"hreflang {code} has the address '{href}': use the full https:// address", url)
        twice[len(twice)] = normalize_url(href, url)
        alts.setdefault(code, twice[len(twice) - 1])
    if three:
        iss.add("crawlability", "info", "hreflang-three-letters", f"hreflang {', '.join(three[:5])}: Google documents two-letter language codes (ISO 639-1) only, so it may ignore these", url)
    if alts and url.rstrip("/") not in {(u or "").rstrip("/") for u in twice.values()}:
        plain = {re.sub(r"^https?://", "", u or "").rstrip("/") for u in alts.values()}
        named_as = next((normalize_url(l.get("href", ""), url) for l in p.link_rel("canonical")), None)
        elsewhere = named_as and named_as.rstrip("/") != url.rstrip("/")  # a copy of another page is no version of its own
        bare = re.sub(r"^https?://", "", url).rstrip("/")
        twin = next((u for u in plain if u.removeprefix("www.") == bare.removeprefix("www.")), "")
        if bare in plain or twin or not elsewhere:
            iss.add("crawlability", "warn", "hreflang-no-self", "The hreflang list names this page with http://: use the https:// address, for every version" if bare in plain
                    else f"The hreflang list names this page as https://{twin}, but it lives at {url}: use the final address, for every version" if twin
                    else "The hreflang list leaves out this page itself: each version must list itself and all others", url)
    # ---------- popups
    if p.overlays and len(words(p.overlays[0])) >= 5 and not ASKS_AGE.search(p.overlays[0]):
        iss.add("page-experience", "warn", "full-screen-popup", f"A popup covers the whole screen on load: '{p.overlays[0][:70]}'. Google asks for small banners instead (legal notices such as cookies or age checks are fine)", url)
    # ---------- the main picture
    f = p.first_image
    if f and f["lazy"] and f["words"] < 60 and not f["after_video"] and (int(f["width"]) >= 600 if f["width"].isdigit() else not re.search(r"icon|logo|badge|avatar|share|\.svg", f["src"], re.I)):
        iss.add("page-experience", "info", "main-image-lazy", f"The first picture near the top has loading=\"lazy\" ({f['src'][-60:]}). If people see it as soon as the page opens, remove that: it makes the largest picture load late", url)
    base = lambda u: split_url(u or "").path.rsplit("/", 1)[-1]  # noqa: E731
    named = {base(u) for u in images_in([o for o in objs if "Product" in str(o.get("@type"))], url)}
    only_css = [u for u in p.css_images if base(u) and base(u) in named and base(u) not in {base(x) for x in p.image_urls}]
    raster = {u for u in p.css_images if re.search(r"\.(jpe?g|png|webp|avif)(\?|$)", u, re.I)}
    if len(raster) >= 3 and len(p.image_urls) <= 1:  # one <img> is usually the logo
        iss.add("ai-readable", "warn", "image-only-in-css", f"All {len(raster)} pictures of this page are CSS backgrounds (e.g. {base(sorted(raster)[0])}): Google doesn't index those. Show the ones that matter with <img src alt>", url)
    elif len(raster) in (1, 2) and not only_css and (any("Product" in str(o.get("@type")) for o in objs) or re.search(r"[£$€]\s?\d|\d\s?(?:€|EUR|kr|zł|CHF)\b", text)) and not re.search(r"banner|hero|header|bg|background|pattern|texture", " ".join(raster), re.I) and not [s for s in p.image_urls if not re.search(r"logo|icon|\.svg", s or "", re.I)]:
        iss.add("ai-readable", "info", "image-only-in-css", f"The only picture of this page ({base(sorted(raster)[0])}) is a CSS background: Google doesn't index those. If it shows what the page is about, use <img src alt>", url)
    if only_css:
        iss.add("ai-readable", "warn", "image-only-in-css", f"The product's picture {base(only_css[0])} is only a CSS background: Google doesn't index those. Show it with <img src alt>", url)
    # ---------- repeated phrases
    # Running text only: a list of variants or buttons repeats the product's name for a reason. Code doesn't count at all.
    prose = list(dict.fromkeys(p.prose_parts))
    w, running = words(" ".join(prose)), words(" . ".join(t for t in prose if len(t.split()) >= 15))
    if len(w) >= 60:
        pairs = Counter((a, b) for a, b in zip(running, running[1:]) if len(a) > 3 and len(b) > 3)
        for (a, b), n in pairs.most_common(1):
            share = 2 * n / len(w)
            if n >= 10 and share >= (0.06 if len(w) >= 150 else 0.15):
                as_name = len(re.findall(rf"\b{re.escape(a.title())}\W{{1,3}}{re.escape(b.title())}\b", " ".join(prose)))
                if as_name >= 0.8 * n and a + b in re.sub(r"\W", "", (split_url(url).hostname or "").lower()):
                    continue  # the business's own name, written as a name: "Anna von Hartmann-Weiss" on a page about the family
                iss.add("ai-readable", "warn" if share >= 0.1 else "info", "keyword-stuffing", f"'{a} {b}' appears {n} times in {len(w)} words. " + ("Repeating a phrase until it sounds unnatural is keyword stuffing" if share >= 0.1 else "Read it aloud: if that sounds unnatural, say it in fewer places"), url)
    items = objs + embedded_items(p.source, {t for o in objs for n, _ in walk(o) for t in types_of(n)}) if p.source else objs
    structured_data(url, items, text, iss, p.meta("og:site_name") or "", p.html)
    truthful(url, items, text, title, p.times, iss, p.html, p.main_parts)
    use = markup_use.page_checks(url, items, p, text, title, h1s, p.meta("og:site_name") or "", p.html, iss)
    more = markup_more.page_checks(markup_use.Page(url, items, p, text, title, h1s, p.html, iss, p.meta("og:site_name") or ""), p.html) if items or "data-vocabulary" in p.html else {}
    if without_context(p.jsonld_raw):
        iss.add("structured-data", "warn", "sd-no-context", "The JSON-LD has no \"@context\": \"https://schema.org\", so search engines can't read it", url)
    robots_meta = ", ".join([v for n in ("robots", "googlebot") for v in p.meta_all(n)] + ([sent_rules] if sent_rules else [])).lower()
    basics.page_checks(url, p, title, desc, h1s, text, robots_meta, has_rule(robots_meta, "noindex", "none"), root, iss, refresh)
    return {"alternates": alts, "also_alternates": twice if len(twice) > len(alts) else {}, "resources": sorted({normalize_url(u, url) for u in p.resources if u} - {None}),
            "pictures_in_tags": {x for m in re.finditer(r"<(?:img|source|link|video|image)\b[^>]*", p.html, re.I) for a in re.finditer(r"\s(?:src|srcset|imagesrcset|href|xlink:href|poster)\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s>]+))", m.group(0), re.I) for x in re.findall(r"([\w%.~@+,-]{3,})(?=[\s?#,]|$)", next(g for g in a.groups() if g is not None))}
            | set(re.findall(r"([\w%.~@+-]+\.(?:png|jpe?g|webp|avif|gif|svg))[^)]*\)", p.html, re.I)),
            "pictures_named": set(re.findall(r"/([\w%.~@+,-]{3,})", p.html)) | set(re.findall(r"[\"'(\s]([\w%.~@+-]+\.(?:png|jpe?g|webp|avif|gif|svg|m?js|css))", p.html, re.I)),
            "image_urls": sorted({normalize_url(u, url) for u in p.image_urls if u and not u.startswith("data:")} - {None}), "words": n_words,
            "image_choices": {normalize_url(k, url): normalize_url(v, url) for k, v in p.image_choices.items() if not v.startswith("data:")},
            "click": sorted({normalize_url(u, url) for u in loads_on_click(p.inline_scripts, _marks(p.html))} - {None}), "scripts": sorted({normalize_url(u, url) for u in p.script_files} - {None}),
            "thumbs": sorted(thumbnails(objs, url)), "markup_images": sorted(images_in(objs, url)),
            "use": use, "more": more, "reach": p.reach or bool(REACH_TEXT.search(text)), "view": visitors.head_facts(p, url),
            "phone_page": next((normalize_url(l.get("href", ""), url) for l in p.link_rel("alternate") if re.search(r"max-width|handheld", l.get("media", "")) and l.get("href") and not l.get("hreflang")), None)}


def similar(a: list, b: list) -> float:
    from spam import fingerprint
    x, y = fingerprint(a, set()), fingerprint(b, set())
    return len(x & y) / max(min(len(x), len(y)), 1) if x and y else 1.0


def language_folder(path: str) -> bool:
    """/en, /de-at, /zh-hant: not /old-bike or /our-team."""
    m = re.fullmatch(r"/([a-z]{2,3})(?:[-_]([a-z]{2}|[a-z]{4}))?/?", path, re.I)
    return bool(m and m.group(1).lower() in ISO639 and (not m.group(2) or m.group(2).upper() in ISO3166 or m.group(2).lower() in ("hans", "hant", "latn", "cyrl")))


def redirect_issues(pages: dict, issues) -> None:
    for u, p in pages.items():
        hops, by = len(p.get("redirects") or []), p.get("linked_from") or []
        src = f" (linked from {', '.join(path_of(x) for x in by)})" if by else ""
        if 300 <= (p.get("status") or 0) < 400:
            issues.add("crawlability", "error", "redirect-loop", f"{path_of(u)} redirects in a loop or without a target, so nobody can open it{src}", u)
        elif hops >= 3:
            issues.add("crawlability", "warn", "redirect-hops", f"{path_of(u)} needs {hops} redirects to reach {path_of(p.get('final_url') or u)}{src}: point it straight at the last address", u)
    short = []
    for u, p in pages.items():
        frm, to = split_url(u), split_url(p.get("redirect_target") or "")
        if finer.GATE.search(to.path) and not finer.GATE.search(frm.path):
            continue  # finer.py names it
        if to.path and set(p.get("redirects") or []) & {302, 303, 307} and frm.path not in ("", "/") and frm.path.rstrip("/") != to.path.rstrip("/") and not frm.query \
                and site_key(frm.netloc) == site_key(to.netloc) and not UTILITY.search(frm.path) and not UTILITY.search(to.path) and not language_folder(frm.path) and not re.fullmatch(r"/[a-z]{2}(-[a-z]{2})?" + re.escape(frm.path.rstrip("/")) + "/?", to.path, re.I):
            short.append(f"{path_of(u)} → {to.path}")
    for u, p in pages.items():
        to = p.get("redirect_target") or ""
        there = pages.get(to) or pages.get(to.rstrip("/")) or p
        hops = set(p.get("redirects") or [])
        if to and hops & {301, 308} and not hops & {302, 303, 307} and same_site(u, to) and split_url(u).path.rstrip("/") != split_url(to).path.rstrip("/") and split_url(to).path not in ("", "/") \
                and (m := A_WHILE.search((there.get("title") or "") + ". " + (there.get("description") or ""))):
            issues.add("crawlability", "info", "redirect-for-a-while", f"{path_of(u)} sends people to {path_of(to)} for good (301), and that page speaks of a pause ('{m.group(0).strip()[:70]}'). Google then forgets the old address: for something that comes back, use 302, or leave the page where it is and say there when it goes on", u)
            break
    if short:
        issues.add("crawlability", "info", "redirect-temporary-inside", f"{len(short)} addresses redirect with a temporary code (302/303/307): {', '.join(short[:6])}{' …' if len(short) > 6 else ''}. "
                   "Google then keeps the old address in its results. If the page moved for good, use 301 or 308")


def sent_home(pages: dict, issues) -> None:
    """Old inner pages that all land on the homepage."""
    gone = [u for u, p in pages.items() if p.get("redirect_target") and split_url(p["redirect_target"]).path in ("", "/") and not split_url(u).query and same_site(u, p["redirect_target"])
            and split_url(u).path not in ("", "/") and not UTILITY.search(split_url(u).path) and not re.fullmatch(r"/(index|home|default|start|welcome|main|[a-z]{2}([-_][a-z]{2})?)(\.\w+)?/?", split_url(u).path, re.I)]
    if gone:
        issues.add("crawlability", "warn", "redirect-to-home", f"{len(gone)} linked addresses redirect to the homepage: {', '.join(path_of(u) for u in gone[:6])}. Visitors don't find what the link promised, and Google may treat it as a missing page. "
                   "Redirect to the page that replaces it, or answer 404 or 410, and correct the links")


def canonical_issues(html_pages: dict, pages: dict, robots, issues) -> None:
    for u, p in html_pages.items():
        c = p.get("canonical")
        if not c or p.get("noindex") or c.rstrip("/") == u.split("#")[0].rstrip("/"):
            continue
        cu, uu = split_url(c), split_url(u)
        first = PAGE_PATH.sub("/", u)
        if first != u and c.rstrip("/") == first.rstrip("/"):  # /blog/page/2/ that names /blog/
            seen = pages.get(first) or pages.get(first.rstrip("/")) or {}
            if len([l for l in p.get("links", []) if l not in set(seen.get("links", [])) and "?" not in l and not PAGE_PATH.search(l)]) >= 1:
                issues.add("crawlability", "warn", "canonical-to-first-page", f"{path_of(u)} names the first page of the list as canonical, although it lists other things. Google may never see those entries. Give every page of a list its own canonical", u)
            continue
        if cu.scheme == "http" and uu.scheme == "https":
            issues.add("crawlability", "warn", "canonical-http", f"Canonical of {path_of(u)} is the http:// address: use https://", u)
        target = pages.get(c) or pages.get(c.rstrip("/")) or pages.get(c.rstrip("/") + "/")
        if cu.path in ("", "/") and uu.path not in ("", "/") and site_key(cu.netloc) == site_key(uu.netloc) and not re.fullmatch(r"/(index|home)(\.\w+)?/?", uu.path):
            issues.add("crawlability", "warn", "canonical-to-homepage", f"Canonical of {path_of(u)} is the homepage: this asks Google to drop the page. Point it at itself", u)
        elif target:
            why = ("is noindex" if target.get("noindex") else f"answers {target['status']}" if target.get("status") not in (200, None) else "redirects" if target.get("redirect_target") else "")
            if why:
                issues.add("crawlability", "warn", "canonical-bad-target", f"Canonical of {path_of(u)} points to {path_of(c)}, which {why}", u)
            elif target.get("_text_parts") and p.get("_text_parts") and similar(p["_text_parts"], target["_text_parts"]) < 0.3:
                issues.add("crawlability", "warn", "canonical-other-page", f"Canonical of {path_of(u)} points to {path_of(c)}, which has different content: Google may drop this page", u)


def past_the_end(html_pages: dict, issues) -> None:
    """Page 3 of a list that ends on page 2: it links to nothing of its own, and still answers 200."""
    common = Counter(l for p in html_pages.values() for l in set(p.get("links", [])))
    for u, p in html_pages.items():
        first = PAGE_PATH.sub("/", u)
        if first == u or p.get("noindex") or len(p.get("_main_words") or []) >= 120:
            continue
        list_page = html_pages.get(first) or html_pages.get(first.rstrip("/")) or {}
        own = lambda q: [l for l in q.get("links", []) if common[l] < 0.6 * len(html_pages) and not PAGE_PATH.search(l) and l.rstrip("/") != first.rstrip("/")]  # noqa: E731
        if len(own(list_page)) >= 2 and not own(p) and not any(i["code"] == "empty-list-page" and i["url"] == u for i in issues.items):
            issues.add("crawlability", "warn", "empty-list-page", f"{path_of(u)} is a page of a list with no entry on it, and answers 200: Google treats such pages as soft 404. Answer 404 after the last page, and don't link to the next one from there", u)


PAGED = re.compile(r"[?&](?:page|paged|pg|seite|pagina|p%C3%A1gina)=(\d+)$", re.I)


def later_pages(root: str, html_pages: dict, robots, issues, most: int = 10) -> tuple[set, bool]:
    """Page 2, 3 … of a list. The crawl skips addresses with a question mark, so a few are read here.
    Returns the addresses they link to, and whether all of them were read."""
    want = lambda links: {l for l in links if (m := PAGED.search(l)) and int(m.group(1)) > 1 and same_site(l, root)}  # noqa: E731
    seen, linked, wrong = set(), set(), []
    queue = sorted(want(l for p in html_pages.values() for l in p.get("links", [])), key=lambda l: int(PAGED.search(l).group(1)))
    while queue and len(seen) < most:
        u = queue.pop(0)
        if u in seen or robots is not None and not robots.allowed("Googlebot", u)[0]:
            continue
        seen.add(u)
        r = fetch(u, timeout=12, retries=0)
        if r.status != 200:
            continue
        q = parse_html(r.text())
        links = {normalize_url(h, u) for h in q.anchors if h} - {None}
        linked |= links
        queue += sorted(want(links) - seen - set(queue))
        c = normalize_url(next((l.get("href", "") for l in q.link_rel("canonical")), ""), u)
        first = PAGED.sub("", u)
        own = links - set((html_pages.get(first) or {}).get("links", []))
        if c and c.rstrip("/") != u.rstrip("/") and PAGED.sub("", c).rstrip("/") == first.rstrip("/") and len([l for l in own if "?" not in l]) >= 1:
            wrong.append(u)
    if wrong:
        issues.add("crawlability", "warn", "canonical-to-first-page", f"{', '.join(path_of(u) for u in wrong[:3])}{' …' if len(wrong) > 3 else ''}: later pages of a list that name the first page as canonical, although they list other things. "
                   "Google may never see those entries. Give every page of a list its own canonical", wrong[0])
    return linked, not [l for l in queue if l not in seen]


def language_redirect(home: str, html_pages: dict, issues) -> None:
    """Does the homepage send people away because of the language of their browser?"""
    page = html_pages[home]
    names = {c.lower(): t for p in html_pages.values() for c, t in ((p.get("_checks") or {}).get("alternates") or {}).items()}
    if (names.get("x-default") or "").rstrip("/") == home.rstrip("/"):
        return  # Google's own way to mark a homepage that picks the language
    own = (page.get("lang") or "en")[:2].lower()
    folders = {m.group(1).lower() for l in page.get("links", []) if same_site(l, home) and language_folder(split_url(l).path) and (m := re.match(r"/([a-z]{2})(?:[-_/]|$)", split_url(l).path, re.I))}
    for code in sorted(({c[:2] for c in names if c != "x-default"} | folders) - {own})[:3]:
        r = fetch(home, headers={"Accept-Language": f"{code};q=1.0"}, follow_redirects=False, timeout=12, retries=0)
        to = normalize_url(r.headers.get("location", ""), home) if r.status in (301, 302, 303, 307, 308) else None
        if to and same_site(to, home) and split_url(to).path.rstrip("/") != split_url(home).path.rstrip("/"):
            issues.add("crawlability", "warn", "language-redirect", f"A browser set to '{code}' is sent from {path_of(home)} to {path_of(to)} without being asked, and may never see the other version. Google advises against it: "
                       "show a link or a small banner instead. If the homepage is only there to pick a language, mark it as hreflang x-default", home)
            return


def site_checks(root: str, pages: dict, html_pages: dict, robots, sitemap_urls: dict, complete: bool, config: dict, issues, th: dict, probe: bool, disallowed: dict) -> None:
    redirect_issues(pages, issues)
    sent_home(pages, issues)
    unseen = [u for u, p in html_pages.items() if p.get("noindex") and robots is not None and not robots.allowed("Googlebot", u)[0]]
    if unseen:
        issues.add("crawlability", "warn", "noindex-unreadable", f"{len(unseen)} pages have a noindex that Google can't read, because robots.txt blocks them: {', '.join(path_of(u) for u in unseen[:6])}. They can still appear in results: allow them in robots.txt")
    canonical_issues(html_pages, pages, robots, issues)
    past_the_end(html_pages, issues)
    basics.site_checks(root, pages, html_pages, robots, issues)
    home = next((u for u in html_pages if split_url(u).path in ("", "/")), None)
    wanted = [e if isinstance(e, str) else e.get("path", "") for e in config.get("intentional_noindex") or []]
    planned = lambda u: any(w and split_url(u).path.startswith(w) for w in wanted)  # noqa: E731
    # ---------- noindex or robots.txt on pages the site itself points visitors to
    listed = {(normalize_url(u) or u).rstrip("/") for u in sitemap_urls}
    shut = [u for u, p in html_pages.items() if p.get("noindex") and p.get("linked_from") and u.rstrip("/") not in listed and not UTILITY.search(split_url(u).path) and not planned(u)]
    if shut:
        issues.add("crawlability", "warn", "noindex-linked-page", f"{len(shut)} noindex pages are linked on the site: {', '.join(path_of(u) for u in shut[:8])}. They can't appear in Google. "
                   "Intended? Record them in intentional_noindex in config.json; if not, remove the noindex (meta tag or X-Robots-Tag header)")
    # ---------- scripts and styles Google may not load
    if robots is not None:
        stopped = defaultdict(list)
        for u, p in html_pages.items():
            for r in (p.get("_checks") or {}).get("resources", []):
                if same_site(r, root) and not re.search(r"/cdn-cgi/|/checkouts/internal/", r) and not robots.allowed("Googlebot", r)[0]:
                    stopped[r.split("?")[0]].append(u)
        for r, on in sorted(stopped.items(), key=lambda x: -len(x[1]))[:8]:
            few = min((html_pages[u].get("word_count") or 0) for u in on)
            issues.add("crawlability", "warn" if few < 100 or r.split("?")[0].endswith(".css") else "info", "resources-blocked", f"robots.txt stops Google from loading {path_of(r)}, used on {', '.join(path_of(u) for u in on[:3])}" + (" …" if len(on) > 3 else "")
                       + (". The page has little text without it, so Google may see it as empty" if few < 100 else "") + ". Unblock it if it changes what the page shows", on[0])
    if home:
        language_redirect(home, html_pages, issues)
    # ---------- language versions must point back
    for u, p in html_pages.items():
        if p.get("canonical") and normalize_url(p["canonical"], u).rstrip("/") != u.rstrip("/"):
            continue  # a second address of a page: Google takes the languages from the canonical one
        for code, target in ((p.get("_checks") or {}).get("alternates") or {}).items():
            other = target and (html_pages.get(target) or html_pages.get(target.rstrip("/")) or html_pages.get(target.rstrip("/") + "/"))
            if other and other is not p and u.rstrip("/") not in {(x or "").rstrip("/") for k in ("alternates", "also_alternates") for x in ((other.get("_checks") or {}).get(k) or {}).values()}:
                issues.add("crawlability", "warn", "hreflang-no-return", f"{path_of(u)} names {path_of(target)} as its {code} version, but that page doesn't name it back, so Google ignores the pair", u)
    # ---------- pages without any link to them
    linked, all_read = later_pages(root, html_pages, robots, issues)
    linked = {x for l in linked for x in (l.rstrip("/"), l.split("?")[0].rstrip("/"))}  # with a parameter it is still the way to that page
    if complete and sitemap_urls:
        lone = [u for u, p in html_pages.items() if u.rstrip("/") not in linked and not p.get("noindex") and u != home and not p.get("linked_from") and (p.get("canonical") or u).rstrip("/") == u.rstrip("/")
                and not any(o.get("redirect_target") == u and o.get("linked_from") for o in pages.values())]
        if lone:
            issues.notes["orphans"] = lone
            issues.add("crawlability", "warn" if all_read else "info", "orphan-page", f"{len(lone)} page{'s have' if len(lone) > 1 else ' has'} no link from any other page: {', '.join(path_of(u) for u in lone[:8])}. Link them from a related page: Google finds and weighs pages through links")
    # ---------- nobody can get in touch (practice, not a search rule: the visit ends there)
    if complete and len(html_pages) >= 3 and not any((p.get("_checks") or {}).get("reach") for p in html_pages.values()):
        kinds = config.get("site_types") or config.get("type") or []
        issues.add("ai-readable", "warn" if "local" in kinds or config.get("local_business") else "info", "no-way-to-contact",
                   "No phone number, email address, message link or form in the HTML of any page. Visitors and AI assistants can't tell anyone how to reach or book you")
    images(html_pages, issues, th)
    after_click(root, html_pages, robots, issues)
    video_thumbnails(html_pages, issues)
    size_of = functools.lru_cache(maxsize=256)(lambda x: size if all((size := image_size(fetch(x, timeout=8, retries=0, max_bytes=65536).body)[:2])) else None)
    markup_use.site_checks(root, html_pages, robots, issues, size_of)
    markup_far.site_checks(root, html_pages, pages, robots, issues, size_of)
    slow_answers(html_pages, issues, th)


def after_click(root: str, html_pages: dict, robots, issues) -> None:
    """Text that only a click brings in: Google doesn't click."""
    on_page, seen = {}, set()
    for u, p in html_pages.items():
        found = list((p.get("_checks") or {}).get("click") or [])
        for js in ((p.get("_checks") or {}).get("scripts") or [])[:8]:
            if same_site(js, root) and (robots is None or robots.allowed("Googlebot", js)[0]):
                found += [normalize_url(x, u) for x in loads_on_click([asset(js, 40_000)], (p.get("_seen") or {}).get("marks"))]
        on_page[u] = [x for x in found if x]
    for u, found in on_page.items():
        for src in found[:2]:
            if src in seen:
                continue
            seen.add(src)
            if not same_site(src, root) or robots is not None and not robots.allowed("Googlebot", src)[0]:
                continue
            r = fetch(src, timeout=10, retries=0, max_bytes=500_000)
            ctype = r.headers.get("content-type", "").lower()
            text = parse_html(r.text()).visible_text() if "html" in ctype else r.text() if "json" in ctype or "text/plain" in ctype else ""
            n = sum(len(w) > 2 and not w.isdigit() for w in words(text))
            if r.ok and n >= 40:
                issues.add("ai-readable", "warn", "text-after-click", f"About {n} words load from {path_of(src)} only after a click. Google and AI crawlers don't click, so they never see them: put main content in the page itself", u)
            elif r.ok and "html" in ctype and len(re.findall(r"<(?:tr|li)\b", r.text(), re.I)) >= 5 and n >= 2:
                issues.add("ai-readable", "info", "text-after-click", f"A table or list loads from {path_of(src)} only after a click. Google and AI crawlers don't click, so they never see it: put it in the page itself, folded away if need be", u)


def video_thumbnails(html_pages: dict, issues) -> None:
    for u, thumbs in [(u, t) for u, p in html_pages.items() if (t := (p.get("_checks") or {}).get("thumbs"))][:10]:
        again = thumbnails(parse_html(fetch(u, timeout=15, retries=0).text()).jsonld()[0], u)
        if again and not again & set(thumbs):
            issues.add("structured-data", "warn", "video-thumbnail-changes", f"The video's thumbnailUrl is another address on every load (e.g. {thumbs[0][:100]}). Google needs one stable address for each video, or it may not index the video", u)
        elif fetch(thumbs[0], method="HEAD", timeout=8, retries=0).status in (404, 410):
            issues.add("structured-data", "warn", "video-thumbnail-broken", f"The video's thumbnailUrl is missing (404): {thumbs[0][:110]}", u)
        elif re.search(r"\.png(\?|$)", thumbs[0], re.I) and (thin := see_through(fetch(thumbs[0], timeout=10, retries=0, max_bytes=2_000_000).body)) and thin > 0.2:
            issues.add("structured-data", "warn", "video-thumbnail-transparent", f"The video's thumbnail {path_of(thumbs[0])} is {100 * thin:.0f}% transparent: Google wants at least 80% of its pixels solid. Use a picture without a see-through background", u)


def slow_answers(html_pages: dict, issues, th: dict) -> None:
    """Pages whose server takes long to answer. Asked again twice, one at a time, so the crawl's own load doesn't count."""
    limit = th["server_answer_poor_ms"]
    todo = sorted((u for u, p in html_pages.items() if (p.get("elapsed_ms") or 0) > limit), key=lambda u: -html_pages[u]["elapsed_ms"])[:5]
    slow = [(ms, u) for u in todo if (ms := min(fetch(u, timeout=15, retries=0, max_bytes=2048).elapsed_ms for _ in range(2))) > limit]
    if slow:
        slow.sort(reverse=True)
        issues.add("page-experience", "warn" if slow[0][0] > 1.5 * limit else "info", "server-slow", f"The server takes long to answer: {', '.join(f'{path_of(u)} {ms / 1000:.1f} s' for ms, u in slow)} (measured three times from this computer; "
                   f"over {limit / 1000:.1f} s counts as poor). Google crawls slow sites less. Look at caching, the database and the hosting", slow[0][1])


def images(html_pages: dict, issues, th: dict) -> None:
    """Broken and very heavy images: one HEAD request each, for a sample over all pages."""
    where = {}
    lists = [(u, (p.get("_checks") or {}).get("image_urls") or []) for u, p in html_pages.items()]
    for i in range(12):
        for u, imgs in lists:
            if i < len(imgs) and len(where) < th["image_checks_max"] and not re.search(r"pixel_?id|/pixel\b|attribution|/(?:fire|collect|track|beacon|impression)\b", imgs[i], re.I):  # counting pixels
                where.setdefault(imgs[i], u)

    def head(img):
        # ask as a browser does: many image services send it a much smaller WebP or AVIF
        r = fetch(img, method="HEAD", timeout=8, retries=0, headers={"Accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8"})
        size = r.headers.get("content-length", "")
        return r.status, int(size) if size.isdigit() else 0

    chosen = {k: v for _, p in html_pages.items() for k, v in ((p.get("_checks") or {}).get("image_choices") or {}).items() if k and v}
    broken, heavy = defaultdict(list), []
    with cf.ThreadPoolExecutor(max_workers=12) as pool:
        for (img, page), (status, size) in zip(where.items(), pool.map(head, where)):
            if status in (404, 410):
                broken[page].append(img)
            elif status == 200 and size > th["image_max_bytes"] and not re.search(r"\.(gif|svg)(\?|$)", img, re.I):
                img = chosen.get(img, img)  # browsers take the file that fits the screen, not the one in src
                status, size = min(head(img), head(img), key=lambda x: x[1])  # some services send the big original only until the small copy is ready
                if status == 200 and size > th["image_max_bytes"]:
                    heavy.append((size, img, page))
            elif status == 200 and size > th["image_max_bytes"] and re.search(r"\.gif(\?|$)", img, re.I):
                issues.add("page-experience", "warn", "image-heavy", f"A moving GIF is {size / 1048576:.1f} MB: {img[:110]}. The same clip as a video (<video autoplay muted loop playsinline> with MP4 or WebM) is many times smaller", page)
    named = {}
    for u, p in html_pages.items():
        for img in (p.get("_checks") or {}).get("markup_images", [])[:4]:
            if img not in where:
                named.setdefault(img, u)
    named = dict(list(named.items())[:th["image_checks_max"] // 2])
    with cf.ThreadPoolExecutor(max_workers=12) as pool:
        for (img, page), (status, _) in zip(named.items(), pool.map(head, named)):
            if status in (404, 410):
                issues.add("structured-data", "warn", "markup-image-broken", f"The markup names an image that is missing ({status}): {img[:110]}" if re.search(r"\.\w{2,5}$|\?|image|media|upload", img) else f"The picture in the markup is no picture's address: it leads to {img[:110]} ({status}). Give the full address of the image file, or leave the line out", page)
    for page, imgs in broken.items():
        issues.add("crawlability", "warn", "image-broken", f"{len(imgs)} images are missing (404), e.g. {imgs[0][:110]}", page)
    for size, img, page in sorted(heavy, reverse=True)[:10]:
        issues.add("page-experience", "warn", "image-heavy", f"An image is {size / 1048576:.1f} MB: {img[:110]}. Resize it to the width it is shown at and use WebP or AVIF", page)
