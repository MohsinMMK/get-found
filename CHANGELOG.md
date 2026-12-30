# Changelog

## 1.3.0 — 2026-12-31
All rules re-checked against the official docs on 2026-12-29, and the checklist extended to the topics it was missing.

**New checklist items** (16 → 20)
- `page-experience`: Core Web Vitals for real visitors, mobile/desktop parity, intrusive popups. The audit finds popups and heavy images; `speed.py` measures.
- `links-mentions`: backlink review, digital PR, brand mentions, Reddit and forums. The agent researches and drafts; the owner sends and posts.
- `local-presence`: Google Business Profile, reviews and location pages. Only for local businesses; `n/a` on other site types.
- `agent-ready`: pages AI agents can use to buy, book or sign up; claiming the business in ChatGPT; product feeds; when MCP or WebMCP is worth it. Only for sites that sell, book or sign up.
- New references `offsite.md` and `ai-agents.md`; new section in `google.md` on speed and mobile.
- **Existing projects**: the new items are added to `ledger.json` automatically as `todo`, so the readiness score drops until they are done. `applies_to` in the checklist is now honoured, and follows a change of site type or `local_business`.

**New audit checks** (new modules `checks.py`, `basics.py`, `markup.py` and `spam.py`; each code names its official source)
- Crawling: pages the site links to but closes to Google (`noindex-linked-page`, `blocked-linked-page`), blocked scripts and styles, "not found" pages that answer 200, redirect loops and chains, links that only work by script, orphan pages, missing images.
- Canonicals to the homepage, to a closed page or to a different page. `hreflang`: wrong codes, no return link, page not in its own list.
- Markup against the page: price or rating that visitors can't see, missing required fields, expired jobs, past events, dates in the future, ratings of your own business.
- Head and robots: tags that end `<head>` early, canonical in `<body>`, misspelt robots rules, `nofollow` for the whole page, a past `unavailable_after`, `noindex` in robots.txt, a sitemap line without a full address.
- Styles and scripts in the site's own separate files are read too: a popup, text in the background colour or text that loads on a click is found there as well.
- Old pages that all redirect to the homepage, a `noindex` that robots.txt hides from Google, a year in the title that contradicts the heading, a product picture that is only a CSS background, a lazy-loaded main picture, blocks that only list towns, sitemap dates with a time but no time zone, two phone numbers that differ by two swapped digits, language versions that answer 404.
- What Google never sees: text that loads after a click, content missing on phones, images without `src`, views after `#/`, pages that only say "Loading…".
- Redirects by script, meta refresh or for some visitors only; temporary redirects inside the site; Back-button tricks; session IDs in links.
- Titles in another language than the page, half-empty titles, two titles, template leftovers, broken characters.
- More markup: price format and currency, expired prices, ratings outside their scale, stock and dates that differ from the page, incomplete breadcrumbs, marked-up questions or reviews that aren't on the page, missing or changing images and video thumbnails, no `@context`.
- Homepage icon that is missing or not square, servers slower than 1.8 s, no way to contact the business anywhere.
- Full-screen popups, images over 1 MB, keyword lists as descriptions, repeated phrases.
- Spam signs: hidden text and links, affiliate or openly paid links without `rel="sponsored"`, near-copies of one page (doorway pages, also town pages that only swap the name), and with `--probe-bots` text that only Google's crawler gets.
- `sameAs`: every link is opened. Dead, placeholder, own-site and non-profile links are reported (`sameas-wrong`), two accounts on one platform (`sameas-two-accounts`), and platforms that answer "OK" for accounts that don't exist (`sameas-open-by-hand`). `address-format` for country, city and state.
- `title-brand-only`: a homepage title that is only the name.

**New scripts**
- `speed.py`: loads pages like a phone on a slow line in the installed Chrome, Edge or Chromium, without a key or extra packages. Largest element, layout shift, script blocking, size, too-wide pages, and what to fix.
- `content.py` with `submit.py google periods`: pages losing clicks with the likely cause (season, less demand, lower position, own page took over, gone, clicked less), pages competing for the same searches, pages nobody finds. Works from a Search Console export too.
- `content.py --results` with `submit.py google periods --since DATE`: did the work help? Compares the changed pages with the pages nobody touched over the same days, says how sure that is, and says "too little data" when it is. How to use it: `measurement.md`.
- New reference `never-do.md`: nine popular ranking tricks (private networks, niche edits, tiered links, parasite SEO, expired domains, click manipulation, 301 tricks, doorway pages, autosuggest), what the engines say, what to do instead, how to spot them on a site, and how to clean up. The skill refuses to do them.

- Later pages of a list (`?page=2`) are read too: pages linked only there are no longer called orphans, and a page 2 that names page 1 as canonical is `canonical-to-first-page`. A homepage that sends people away because of their browser's language is `language-redirect`. A gallery that exists only as CSS backgrounds counts as `image-only-in-css`.

**Audit reliability** (from read-only runs on more than 70 real sites, with the findings checked by hand)
- A page of the site's bot protection (Cloudflare, Radware and others) is reported as that (`bot-wall`) and not judged as if it were the site. A sitemap that is refused or too slow is `sitemap-not-checked`, not broken.
- Redirects from `/` to a country or language folder are no longer called wrong or temporary. Addresses with letters such as © or ø are opened correctly. Canonicals that Next.js streams into `<body>` are no longer reported.
- `local-schema-missing` is a warning only with two signs of a local business, one of them that customers come by; otherwise it is a question (info). When only `hasMap`, `sameAs` or `url` is missing, `local-schema-incomplete` is a hint, because Google doesn't ask for them.
- A preview picture is "too small" only below 600×315. A picture address that answers with a web page counts as missing. The AI-training policy is compared only when one was recorded; `--training mixed` is for owners who block only some bots.
- HTTP 429 is retried after `Retry-After`; pages the server still refuses (429, 401, 403) are "not checked", no longer "broken".
- Large sitemap indexes are read in parallel, up to a limit, and the report says what was left out. A slow DNS service no longer stalls the audit.
- Sitemap URLs on the site's own subdomains, free-phone numbers and shop addresses are no longer misread.
- A link nobody can open (`http://[instagram-feed]`) stopped the whole audit. It is now a finding (`links-bad-address`), and a page the audit stumbles over costs that page only (`page-not-checked`).
- robots.txt rules are weighed by their full length, `*` and `$` included, as Google's own parser does. Before, `Allow: /make/$` could lose to `Disallow: /make/*`.
- Blocking `ChatGPT-User`, `Claude-User` and similar helpers no longer counts as "removed from that engine's answers": they open a page when a person asks. Where the vendor says they may ignore robots.txt, the report says so.
- When bot protection answers for robots.txt, that is `robots-not-checked`. An expired certificate on the address without `www` is `certificate-invalid`; a redirect that ends nowhere is `redirect-no-answer`.
- No longer false alarms: panels that wait for a click called popups, text whose child elements have their own size or colour called hidden, a list of things that are in the picture called keywords, counting pixels called missing images, two pages that happen to be alike called doorway pages, online shops without a visiting address called local businesses, edit pages closed on purpose.

- From an independent check of the findings on real sites: images are measured in the format browsers receive (many image services send them a much smaller WebP or AVIF); two addresses with one canonical are one page, not a duplicate; a piece of HTML in the sitemap is `sitemap-not-a-page` instead of "no title, no h1, no viewport"; an Organization in microdata counts (`org-microdata`); a job whose `validThrough` has passed is fine if the page says so.
- An address that moved for good to another domain is followed (`site-moved`). Many broken sitemap files are one finding, with the reason when it shows (`&amp;` in robots.txt), and no longer use up the limit of files to read. A page that sends nothing is `empty-answer`, after a second look. Sitemaps of the brand's other country domains are `sitemap-other-country` (info). One fault gives one line: no `http-404` beside `sitemap-non-200`, no `sameas-missing` beside `profiles-undeclared`.

- An audit ends by itself: `--max-seconds` (110 by default, 0 for no limit). When time is up, the report says so (`audit-cut-short`), is marked partial, and blames nothing on the site that only the clock caused.
- A site that hangs up on the audit or refuses every page gets a report that says that (`audit-refused`), with its items as `not checked`; so does one that takes the connection and then sends nothing. Before, the audit stopped with an error, or showed those items as passed. When only the address without `www` refuses, the one with `www` is audited.
- Pages closed in robots.txt that the site links to are one line of information; `blocked-linked-page` stays a warning when the homepage links to a page that sells or explains the offer. A preview picture that is refused to the audit is `og-image-refused` (info), not broken. Text in closed menus is no longer read as page text.
- No longer false alarms: hidden terms that every page carries called near-copies, a descriptive name ("The … programming language") called too short a title, the brand after the separator counted as repetition, a slow answer called a dead redirect, a big original that an image service sends only once.

**Finer documented rules** (new modules `finer.py` and `markup_types.py`; every code names its docs page in `checks.SOURCES`, 17 pages added to `sources.json`)
- Robots: `X-Robots-Tag` rules are read per crawler and from every header sent, `bingbot` rules too (`bing-noindex`); misspelt values, rules that need a partner, lines no crawler reads (`robots-line-unread`, `robots-rule-path`), a robots.txt in the wrong encoding. A `Crawl-delay` line no longer splits a group, and `Googlebot/2.1` counts as Googlebot, as in Google's own parser. Pictures and icons are judged by Googlebot-Image's rules.
- Canonicals sent as a `Link` header, canonicals Google ignores (with `hreflang`, `media` …), relative ones, header and page that disagree.
- `hreflang` in the sitemap follows the same rules as in the pages. Sitemap entries for images, videos and news, an index inside an index, dates to come, `http://` addresses, plain-text sitemaps. Addresses on another host are fine when that host's robots.txt names the sitemap. A missing sitemap is a warning, no longer an error: Google finds small, well-linked sites without one.
- Links: internal `nofollow`, links to moved or duplicate addresses, addresses that differ only in capitals, filter links without end, open links in comments, whole paragraphs as link text.
- Markup: misspelt types, wrong date, duration and number formats, opening hours, map position, remote jobs without a country, events without an address, author names that hold two people or an e-mail address, expired videos, one-step breadcrumbs. Microdata and RDFa are read as well as JSON-LD.
- Pages: insecure scripts and forms on `https://`, empty category pages, a "back soon" homepage that answers 200, dates that only the markup knows, orders to AI systems in hidden text (`ai-instructions`), cookie or country gates that every address leads to.

- Scripts, styles and comments (new module `behind.py`): a page whose content waits for the visitor's location (`content-needs-location`), content that only opens after `#page=2` (`content-behind-hash`), a script in the head that holds up the page for two seconds or more (`script-holds-up-page`), boxes wider than a phone (`wider-than-phone`), spam comments (`comment-spam`), pages the server refuses to Googlebot's name only (`googlebot-refused`), a language version that was never translated (`version-not-translated`).
- Markup used for the wrong thing: offers marked up as events (`event-is-no-event`), many jobs on one list page (`job-list-markup`), recipes for things nobody eats (`recipe-is-no-food`). Logos named on other pages than the homepage are opened too.
- Found by what the page does, not by its wording: text that only shows when an earlier visit left something in the browser's memory (`content-from-storage`), scripts that hold the page for a fifth of a second or more (`long-task`), a visitor sent to an age or country question first (`redirect-to-gate`), pages that exist to swap links (`link-exchange`), error texts that answer 200, a `data-nosnippet` box that swallows the page, two languages side by side, and many tiny links in a row (`tap-targets-small`, info).
- A sitemap that lists other sitemaps as if they were pages (`sitemap-lists-sitemaps`); they are read all the same. A web page in place of the sitemap is called that.

**Reading step and browser look**
- `reading.py` and `references/reading.md`: the audit saves the text, links, markup and forms of every page, and the agent reads them with 38 questions no script can answer: is the event off while its markup says it is on, does the page promise a calculator it doesn't have, was the link paid for? A finding is taken only with words that stand on the page. A finding that something is *missing* is refused until the whole page was shown. `doubt` takes back a warning of the audit that the page refutes.
- `rendered.py`: the audit opens the pages once in the installed Chrome, Edge or Chromium, as a phone, and compares them with their HTML: canonical, title or `noindex` changed by a script, visitors sent away, boxes over the screen, advertisements that fill it, content that jumps, scripts that block, text that appears or disappears. At most 60 seconds, within the audit's own limit; `--no-browser` leaves it out, and without a browser the report says so. Analytics addresses are not loaded, so the look doesn't count as a visitor.
- Also new: tables that load after a click, pages that only forward to another (`page-only-forwards`), links whose parameter changes on every visit (`links-session-id`), pages marked as adult (`marked-adult`), lists of bare phone numbers (`number-list`), scripts that treat crawlers differently, `Cache-Control: no-store` (`no-store`), animations that move the layout, stylesheets that load one after the other, text that waits for a cookie.
- A language redirect found in a script is tried out in a browser set to another language, and only stays a warning on the pages that really send people away. A script that moves an English browser from `/de/` to the same page elsewhere is `language-redirect`, not `script-redirect`.
- The finished page can also settle a warning drawn from the HTML: pictures without an address that a script fills in, a wide box that stays inside the phone's screen.

- An advertisement over most of the first phone screen is `ads-fill-screen` (hint, from the browser look). Prices, sizes or dates that stand only in a picture are `text-in-picture` (hint, a question of the reading step).
- A title that says the same twice ("Name | Name") is `title-stuffed`; codes such as `&#039;` that visitors see in the text are `text-garbled` (hint).
- The reading step can also doubt: `reading.py doubt` turns a warning into a hint when a quote from the page shows it doesn't hold. It never deletes a finding.

**Large pages and odd servers** (from further read-only runs on real sites)
- The audit no longer stalls on megabyte stylesheets, thousands of products in the markup, thousands of comments or boxes nested hundreds deep. A check that still needs more than 8 seconds on one page is left out on the others, and the report says so (`check-not-done`).
- A page that answers 5xx is asked twice more. If it then answers, it is audited, with a hint (`answers-fail-at-times`). HTTP 405 counts as a refusal of the audit, like 401 and 403.
- No longer false alarms: the repeated line of a slider or running band called hidden search words, hidden text in Bengali and other scripts judged by English rules, a shop's list of departments called a list of places, a placeholder in `srcset`. An Organization that the markup only mentions, without a name, is described as that.

**Audit reliability, second part** (from 28 more real sites, half of them checked by someone who didn't know the aim)
- One check that stumbles costs that check only: the report names it (`check-not-done`), is marked partial, and holds everything else. A page that can't be read to its end is `page-not-checked`; before, half a page could be judged as if it were whole. A relative sitemap address in robots.txt no longer stops the audit.
- Sites with tens of thousands of `hreflang` entries in the sitemap take seconds; before, the audit could hang there.
- After a 429 the audit goes on one page at a time and asks again, instead of leaving out most of the site. What stays refused is one finding.
- A homepage that sends the audit to another site with a temporary redirect, mostly by country, is `audit-sent-elsewhere` with everything else `not checked`. When both `www` and the bare address answer, the one the homepage names as canonical is audited.
- What the homepage does with visitors after they arrived (`/` to `/home`) no longer counts as a wrong, temporary or long redirect. Images are weighed by the file a browser picks from `srcset` or `<picture>`.
- Sitemaps, robots.txt lines (`robots-no-sitemap`) and `<h1>` are a note, not a warning, where they matter little: small, fully linked sites, and pages for signing in. A short page with a heading is no longer an "empty shell". Prices and stars that a script on the page knows are a note.
- Pages with tens of thousands of unclosed tags are read in under a second; before, one such page could use up the audit's time.
- Messages about canonicals name the whole address when only the host differs (`www.example.com` and `example.com`), instead of "/ points to /".

**More documented faults** (new modules `scripted.py`, `seen.py`, `reach.py`, `visitors.py` and `markup_use.py`, about 140 codes; 10 pages added to `sources.json`)
- What scripts do, read from their text and never run: a title, canonical or `noindex` set by script (`title-by-script`, `canonical-by-script`), "not found" written into a page that answers 200 (`soft-404-by-script`), content that needs a camera, a stored value or a websocket, lists that only grow by scrolling, components that hide their text, scripts Google may not load, banners that push the text down, `unload` handlers.
- What people see, from the page's own styles: hidden words and links, a page that stays blank until a script has run, text switched off on phones, pictures, frames and ads without room of their own, a main picture that loads late, pictures inside the HTML or an SVG.
- How Google reaches pages: endless calendars and addresses, a canonical that robots.txt closes, `hreflang` in the body or given twice, languages without addresses of their own, a login or a notice in place of the page, robots.txt rules written as if they were regular expressions or in the wrong capitals.
- With `--probe-bots`: the server's answers to Google's crawler, to phones and to a browser in another language are compared (`noindex-for-some`, `head-differs`, `phone-refused`, `phone-page-broken`, `sent-elsewhere`, `language-same-address`, `vary-missing`, `cookies-needed`, `images-refused-to-google`). A server that fails now and then is asked again and called that (`answers-fail-at-times`).
- Markup used against its documentation: jobs that cost money or are no job, events with the wrong date, a price or "% off" in a name, reviews copied from elsewhere, empty recipe steps, forum and profile markup on ordinary pages, videos that aren't on the page, lists that name the same page twice.
- Spam signs: link exchanges, links for sale, keyword links in the footer, pages made from one sentence, lists of numbers or places, leftovers of AI chat, pages foreign to the site.
- No longer false alarms: closed menus and filters called hidden text, captions behind pictures, jumps to `#footer`, sign-up forms called login pages, reviews that a widget loads (now a note), tables of contents that phones leave out.
- Tests: `tests/side_by_side.py` runs them several at once (GitHub uses it too). `small_sites.json` holds a page for each fault and one for each look-alike; every code must name its official page.

**Rules from a second pass through the documentation** (new modules `markup_more.py`, `markup_far.py`, `sitemap_more.py` and `site_more.py`, about 90 codes; the official pages were read one by one)
- Markup: misspelt property names (`sd-property-typo`), values Google can't read in offers, delivery times, return terms and ratings (`offer-format`, `return-terms`), variants without an address of their own (`variant-address`), logos and icons given as the picture of an article or product, authors who are really a role or a firm, questions and answers in the wrong shape, branches that share one address (`branch-same-url`). A finding that every page of a template repeats is one line with "The same on N more pages".
- Sitemaps: dates that can't be read, that lie ahead or that are all the same, more than 50,000 addresses in one file, an index that names another site, the fields of video, news and image entries, videos the page doesn't show.
- Pages and server: `noindex` together with a canonical, scripts that throw the reader back to the top, personal data in links, a `data-nosnippet` box that never closes, headings that skip a level in long articles, no HTTPS, slow answers, a bare "not found" page, "closed for now" without `Retry-After`, robots.txt lines that name what they want to hide.
- Page and markup that contradict each other: an event moved to a new day, pay that only the markup names, "free returns" beside a charge for them, a title that promises ten ways when there are six (`title-count`), a price shown only in the basket (`price-hidden`), a film the sitemap allows only abroad (`sitemap-video-region`).
- Sitemaps and robots.txt: a namespace written with https, an index that names sitemaps above its own folder, several paths on one Disallow line.
- Addresses and redirects: a 301 for a page that only takes a break (`redirect-for-a-while`), a redirect that ends on a 404 (`redirect-wrong-target`), the same parameter twice, links to `?week=next`, forms that put an email address into the next address.
- Pictures and scripts in the real browser: a picture stretched far beyond its size (`image-blurry`), a main picture that only a script brings (`main-image-late`), `fetchpriority="high"` on every picture (`priority-on-all`), files kept for a year without a version in their name (`cache-no-version`), a snippet that hides the page for seconds (`flicker-snippet`), files Google can't read (`file-type-odd`), links missing in the version for phones.
- Three new questions for the reading step: promises nobody can keep (`claims-too-much`), rewards for reviews that aren't named (`reviews-for-reward`), text nobody has read again (`text-careless`).
- An address that answers with the normal page whatever is put in it (`address-any-words`), and a redirect whose target is gone (`redirect-wrong-target`), are reported. A language script that spares crawlers, and a missing file that only another script asks for, are hints, no longer warnings.
- `Applebot` follows Googlebot's rules when robots.txt doesn't name it (Apple's page says so); the audit called it blocked.
- Fewer wrong warnings: an age check the law asks for is no popup, links written by a script count against `orphan-page`, "if you can't find our email" is no error page, basket and account pages needn't be in the sitemap.
- New reference `google-rules.md`: about forty rules of the official pages that need a reader, not a script. The reading step goes through them once per site. `reading.py show --code` gives the agent the head, the markup and the server's answers of a page as well.
- Fewer wrong warnings, after an independent check of 14 real sites: an empty `<picture>`, line breaks inside addresses, language versions that share a title, preview pictures without a description, icons that exist only as SVG, a sitemap at `/sitemap_index.xml`, museums and offices called shops, a person named Nan called a template leftover. A copy on the owner's computer that names the real site in its markup is left alone.
- Found in the last round of measuring: phones sent to an address of their own that the page doesn't name (`phone-page-unannounced`), a question for notifications as soon as the page opens (`permission-at-load`), and a main picture whose address stands only in data for a script (`main-image-late`).
- No longer wrong: `max-image-preview:none` read as a `noindex`, a `.xml.gz` sitemap that the server packs twice called invalid, a closed menu called a popup, `initial-scale=1` alone called a fixed width, a tab on the page called a dead link, a list of currencies called a list of places, `/home` blamed for naming the homepage in `og:url`. `/home` and `/home/` that share a canonical called two pages, a picture server's single 400 called a missing preview picture, a 429 on another host's robots.txt taken for a closed host, the heading of a cookie panel taken for the page's `<h1>`, fonts inside the stylesheet called slow, cookie notices and prizes won called lists of search words, the hours of a phone line taken for a shop's (now a question). An `og:url` ending in "undefined" is named as what it is (`og-url-broken`). Pages found only in a select box are a hint when the audit read just part of the site.
- The browser behind an audit no longer opens your mail program. Chrome hands `mailto:` links on without a click when a page has them in a frame or a script; `audit.py` and `speed.py` now stop that. An audit that is stopped half-way also closes its browser.

**New mode `fix`**: "something is wrong, find it and fix it", also when the owner can't answer questions. Repairs in the source files, the faults that hide others first, and a list of what only the owner can decide.

**Content that says something**
- New reference `writing.md`: getting first-hand material from the owner, the voice note, shapes for each kind of page, titles and descriptions, signs of slop and the only fix, AI disclosure, what to do when a page isn't indexed.
- **Finish the job**: before drafting, the brief lists what a reader asks after the short answer (why, which case is mine, how exactly, did it work, what about my situation), and the page answers it. General knowledge may support the owner's facts and is listed for the owner to check. Added after a blind test: posts written with the first version of this guide had no invented facts but were too thin to act on, and lost to posts written without it.
- When the owner says something an official source contradicts, the source wins and the owner is told first.
- **No first-hand material, no new post.** Before, post mode went ahead without it. Now the week is a refresh or a recorded skip: `state.py mark blog --status pass --evidence "no new post: …"` holds the cadence until the next due date.
- New script `draft.py`: blocks a draft whose brief has no first-hand facts or that doesn't use them, and leftover placeholders or chatbot text; reports title, author, date, near-copies, claims without a source, numbers that aren't in the brief (also beside a link), sentences the site already has, and stock wording. Numbers are read in the spelling of other countries too (1.210,50 and 1,210.50). A `Must say:` line in the brief (a warning, a condition) blocks a draft that lost it. It doesn't detect AI or score quality.
- `state.py due` lists posts that have been live for 3+ weeks and aren't known to be in Google. `submit.py google inspect` records the answer; `state.py indexed <url> --result yes|no` does it by hand.
- Audit: `title-stuffed` (warn) when a title uses the same word three times or more.
- The brief template has a required "Only we can say this" section; new template `voice.md`; briefs live in `.get-found/briefs/`.

**From a live run on a real site**
- `h1-doubled` (warn) and `h1-twice` (info): a main heading whose letters or whole text stand in the HTML twice, mostly left by an effect that rolls or splits the letters. A copy marked `aria-hidden`, or shown on wide screens only, is fine.
- `draft.py` no longer takes a brief in short notes ("Setup 3 days, staff training 1 hour") for another language, which stopped good drafts.

**Corrected**
- Preview images: the claim that Facebook locks a title after about 50 interactions is gone; its sharing pages don't say so. Titles, descriptions and preview images were read again on 2026-12-31.
- Google Indexing API: job postings and livestreams only. The "approved programs" exception was wrong: Google's UGC Fresh Data Program is a separate feed.
- robots.txt: 429 is treated like a server error, not like "no restrictions" (`audit.py`, `robots.py`). Google stops crawling for 12 hours, then uses its last good copy.
- IndexNow: wait 5 minutes, not 10, before resubmitting a URL. Amazon now takes part.
- Google's generative AI reports show clicks and CTR as well as impressions.
- Cloudflare: *AI bot policies* are now *AI Crawler and Agent access policies*; new domains allow everything by default.

**Added**
- `submit.py google performance --scope generativeAi` (clicks, impressions and CTR from AI Overviews, AI Mode and Discover AI features) and `--type`.
- Browser agents (Google-Agent, ChatGPT's browser, Claude-Agent): how to verify and allow them at the CDN.
- A table of popular SEO terms (query fan-out, chunking, embeddings, information gain, llms.txt, MCP…) and what the official docs say about each, in `ai-visibility.md`.
- ChatGPT Business Hub in the directory list.
- More than 50 further official pages tracked by `rules.py refresh`; moved or removed pages replaced. Random page ids on Google help pages no longer count as a change. X's card docs are offline, so the X image specs can no longer be re-checked.

## 1.2.0 — 2026-12-10
Local businesses and brand entities. Found by running 1.1.0 on a live single-location shop, where `structured-data` passed although the site had no local markup:

**Audit** (new module `entity.py`; reads the homepage and contact/visit/location pages)
- Local-business detection: a visible postal address, a `tel:` link, a Maps link or embed, or LocalBusiness markup. Override with `"local_business": true|false` in `config.json`. **Sites that passed `structured-data` with only `Organization` markup may now get a warning.**
- `local-schema-missing` / `local-schema-incomplete` (warn): a local site needs `LocalBusiness` or a subtype with name, PostalAddress, telephone, geo, openingHoursSpecification, url and hasMap/sameAs on an indexable page. `local-schema-not-on-homepage` (info).
- `nap-phone-mismatch`, `nap-address-mismatch` (warn): JSON-LD compared with `tel:` links and visible text, tolerant of formatting. `nap-address-not-visible`, `name-variants` (info).
- `profiles-undeclared` (warn): social, directory and Maps links on the site that are missing from `sameAs`/`hasMap`. Share buttons and posts don't count; `"ignored_profiles"` in `config.json` skips other people's profiles.
- `nap-page-noindex` (warn): noindexed contact, visit or location page on a local site; info when listed in `intentional_noindex`.
- The report has a "Business facts on the site" section (names, phones, addresses, profiles).
- `org-missing` now accepts every LocalBusiness subtype (Bakery, MedicalClinic…).

**Workflow**
- Brand and entity probe in `check`, `report` and the first check: search the brand, record listings, profiles and same-name domains, reconcile them with the site. Doesn't trust `site:` results and never bypasses a CAPTCHA.

**References**
- LocalBusiness guidance in `google.md`, pass-when criteria in the checklist, and `hasMap`/`alternateName` in the `localbusiness.json` template. Google's and schema.org's LocalBusiness pages are now tracked by `rules.py refresh`.

## 1.1.0 — 2026-11-02
From a code review and a read-only check of a live Next.js monorepo. Several behaviours change:

**Ledger and state**
- A partial audit (`--urls`, or a crawl that hit `--max-pages`) can only make site-wide items worse, never mark them passing, and never marks uncrawled pages removed.
- Monorepos: `.get-found/` is found by walking up to the repo root, so the scripts work from inside an app folder. New `state.py detect` and `init --app-dir apps/web` record the website app and its public folder; `init` stops and lists the apps when it finds more than one.
- `state.py ingest` refuses a report for another host (`--force` overrides). An apex/www difference is recorded as `canonical_url`.
- Off-site steps (Search Console, Bing, directories) stay flagged as `manual_pending` when the on-site half fails, instead of being lost.
- "Run sync" for Google only shows up when Search Console credentials are set; otherwise use `state.py submitted --channel google --all-pending` after submitting by hand.
- `init --force` keeps your existing settings (site types, blog prefix and cadence). `--blog-prefix` takes several values (`/blog/ /guides/`).
- `/get-found check` on a project without `.get-found/` is read-only: the audit report goes to a temp folder.

**Audit**
- The crawler obeys robots.txt for Googlebot (`--ignore-robots` to override). Disallowed-but-linked URLs show as `robots-disallowed-linked`.
- robots.txt that is unreachable or returns 5xx is treated as disallow-all (RFC 9309) and reported as `robots-5xx`. A UTF-8 BOM no longer hides the first group.
- HTML parsing: a missing `</head>` no longer makes a page look empty; `<title>` inside SVG is ignored; `robots` and `googlebot` metas are kept separate.
- Transient network errors are retried before a page counts as failed.
- New checks: `lastmod-datemodified-mismatch`, WebP/AVIF og:image (info), preview tags on noindex pages (info), http://www and https://www redirect chains, Google DNS TXT verification.
- `intentional_noindex` in `config.json` turns `commercial-pages-noindex` into info for gated sections.
- Fixes: a `sameAs` containing objects crashed the audit; with `--urls`, a same-site redirect target is now audited too.

**Submissions**
- IndexNow sends one request per host (apex and www separately), fails loudly when a host's key is not live, and `--dry-run` warns instead of failing. `--site` now wins over config.
- `submit.py indexnow-key` uses the public folder recorded by `init`, and only creates it with `--create`.

**Live docs**
- `rules.py refresh` fetches in parallel, does not mark failed sources fresh, and keeps reporting a change until `rules.py ack <id>`. Sources that need a browser are listed, not fetched.
- `rules.py ai-bots` prints counts by default (`--all` for the list) and handles a bad response.
- Without a project, `rules.py` uses `~/.cache/get-found` instead of creating `.get-found/` in the current folder.

**Other**
- `fetch()` decompresses gzip safely within the size limit and reads UTF-8 with a BOM.
- `og_image.py`: the brand no longer overlaps the subtitle when there is a logo; batch jobs missing `title`/`out` are skipped, and `--subtitle` no longer applies to every batch image.
- GitHub Action template: accurate comments, `git pull --rebase` before push, notes on vendoring the skill.

## 1.0.1 — 2026-11-02
Found by running get-found on a live Next.js e-commerce site:
- Fix: `https://site.com` and `https://site.com/` (common in generated sitemaps) were audited as two pages, producing false duplicate-title/description warnings.
- New: broken-link warnings name the pages that link to the 404.
- New: `noindex-summary` (which sections are noindex) and `commercial-pages-noindex` warning when product/shop/category pages are hidden from search.

## 1.0.0 — 2026-11-02
- First release: `setup`, `check`, `sync`, `post`, `report` modes; 16-item ledger.
- Scripts: audit (crawler + checks), state (ledger, page inventory, change detection, keywords, listings), robots (RFC 9309 bot matrix), submit (IndexNow, Search Console API, Bing Webmaster API), rules (live-doc refresh, new AI bots, official changelogs), og_image.
- Baseline facts verified 2026-11-02, including: FAQ rich results removed (May 2026), Search Console "Search generative AI" setting (Aug 2026), Bing SOAP/POX API retirement (Aug 2026), Cloudflare AI bot policies (July 2026; legacy toggle deprecated Sept 2026), Apple Business replacing Business Connect (Apr 2026), Bing Places at bing.com/forbusiness, `__usage_ai-training` draft token.
