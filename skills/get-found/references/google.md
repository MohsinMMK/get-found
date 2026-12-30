# Google: Search Console, API, and Search rules

Verified 2026-12-29. Re-check with `rules.py refresh --items search-console sitemap structured-data page-experience` before acting on anything that looks stale.

## Contents
- Setup (property, verification, users, AI setting)
- API access for automation
- Sitemaps and URL Inspection
- What NOT to use (Indexing API, sitemap ping)
- Titles, snippets, images, favicon, site name
- Page experience: speed and mobile
- Structured data that still matters
- AI Overviews / AI Mode
- Content rules that affect a weekly blog
- Reports to use in maintenance

## Setup (user does the clicks; agent supplies exact values)
1. **Property type**: create a **Domain property** for `example.com` (covers all subdomains and http/https). It is verifiable **only via DNS** (TXT or CNAME record at the registrar/DNS host). Add a URL-prefix property in addition only if path-level data or non-DNS verification is needed.
2. **Verification methods**: Domain → DNS TXT. URL-prefix → HTML file upload, `<meta name="google-site-verification">`, Google Analytics, Google Tag Manager, or DNS. Keep the token in place forever (removing it un-verifies after a grace period); adding a second method is a good backup.
   - If the repo controls `<head>`, the agent can add the meta tag via the framework's metadata (`verification: { google: '...' }` in Next.js).
3. **Submit the sitemap**: Sitemaps report → enter `sitemap.xml` (or index) → Submit. Also keep the `Sitemap:` line in robots.txt.
4. **Search generative AI setting** (Settings → *Search generative AI*, all sites since 2026-08-31): Include (default) / Exclude / inherit. Exclude removes the site from AI Overviews, AI Mode and Discover AI features (allow 1–2 days); it does **not** affect training (that's Google-Extended) and is not a ranking signal. For get-found the target is **Include** unless the owner decides otherwise — record the choice in config notes.
5. **Users**: Settings → Users and permissions. To automate, add the service account's email as **Owner** or **Full** user (Restricted users can't submit sitemaps or inspect).
6. **Platform properties** (since July 2026): add the brand's Instagram, TikTok, X and YouTube accounts as properties by authorising them — gives social search performance data. The API lists them as `sc-creator-profile:…` properties (`submit.py google sites`); they can be read there, not added or removed.
7. **Annotations**: Performance charts accept custom annotations (UI only). Ask the user to annotate major deploys/redesigns so later traffic changes have context.

## API access for automation (optional, recommended)
- APIs: Search Console API — `https://www.googleapis.com/webmasters/v3` (sites, sitemaps, searchAnalytics) and `POST https://searchconsole.googleapis.com/v1/urlInspection/index:inspect`.
- Auth: OAuth 2.0. Scope `https://www.googleapis.com/auth/webmasters` (`.readonly` for reports only).
- Easiest for a project: Google Cloud project → enable "Google Search Console API" → create a service account → download JSON key → add its email to the property (Owner/Full) → `export GOOGLE_APPLICATION_CREDENTIALS=/path/key.json` and `pip install google-auth requests`. Or provide a short-lived token in `GSC_ACCESS_TOKEN`.
- Never commit the key; add it to `.gitignore`; in CI use repository secrets.
- `siteUrl` format: `sc-domain:example.com` (Domain property) or `https://www.example.com/` (URL-prefix, trailing slash).
- Quotas: URL Inspection 2,000/day and 600/min per site; Search Analytics 1,200 QPM per site/user, max 25,000 rows per request (`startRow` to page), data lags 2–3 days; `dataState: "all"` includes fresh data.
- **AI features only** (since 2026-12-09): `scope: "generativeAi"` with `type` `web`, `webMultimodal` (Lens, Circle to Search, image uploads) or `discover`. Dimensions page, country, device, date; clicks, impressions and CTR, **no query and no position**; data from 2026-05-18. `submit.py google performance --scope generativeAi`. The default `overall` scope already includes this traffic — never add the two together.
- **Branded split**: dimension/filter `brandedClassification` (`BRANDED` / `NON_BRANDED`, operator `equals`, not combinable with a `query` filter, data from 2026-02-21, only for top-level properties with enough volume).

## Sitemaps and URL Inspection
- Limits: 50,000 URLs or 50 MB uncompressed per sitemap; sitemap index up to 50,000 sitemaps; children on the same site; an index can't list another index; HTML sitemaps can't be submitted.
- `lastmod`: only when the main content, structured data or links significantly changed. Footer/sidebar changes don't count. Omit it rather than fake it. A date alone is fine; if you give a time, include the time zone. Straight quotes only in hand-written XML.
- Image/video/news sitemaps exist for those content types (news: last 2 days only).
- URL Inspection API shows the **indexed** version (coverage, Google-selected canonical, last crawl). It cannot request indexing — "Request indexing" is a UI button; ask the user to press it for a handful of important new URLs at most.

## What NOT to use
- **Indexing API**: only for pages with `JobPosting`, or `BroadcastEvent` embedded in `VideoObject`. Submissions get spam detection and misuse can revoke access. Don't use it for blog posts or normal pages — sitemaps + Search Console are the route for everything else. (Large forums, Q&A and social platforms can apply to Google's *UGC Fresh Data Program*, since Oct 2026. That is a separate feed, independent of the Indexing API.)
- **Sitemap ping** (`google.com/ping?sitemap=`): retired in 2023, returns 404.
- **Redirecting removed pages to the homepage**, or blocking their 404s in robots.txt: let them return 404/410, or 301 to a real equivalent.
- **Redirects by script or meta refresh** where the server can send a 301/308. 302, 303 and 307 mean "for now": Google keeps showing the old address. A redirect only for visitors from Google or on phones, to somewhere they didn't ask for, is spam, and often the work of a hacker (`sneaky-redirect`).
- **Addresses that change or hide pages**: views after `#/`, session IDs in links, content that appears only after a click or only for desktop.
- **Changing the Back button** (an extra history entry that leads to an offer page): named in the spam policies (`back-button-hijack`), also when an ad script does it.
- **Changing dates** to look fresh, mass-generating pages for query variants (scaled content abuse), keyword-stuffed titles.

## Titles, snippets, images, favicon, site name
- Title links come from `<title>` mostly, but Google may use the h1, og:title, prominent text, anchor text or WebSite data. No length limit; truncation is by device width. Unique, descriptive, brand at start or end with a delimiter, same language as the page.
- Meta descriptions: no length limit; unique per page; used when they describe the page better than on-page text. `nosnippet` / `max-snippet` / `data-nosnippet` restrict snippets **and** AI Overview/AI Mode use.
- Robots meta in `<body>` is honoured too (since Mar 2026) — make sure components don't inject stray noindex.
- **What may stand in `<head>`**: only title, meta, link, script, style, base, noscript, template. At the first other tag (a `<div>`, an `<img>` from a tracking snippet) Google stops reading metadata, so a canonical, title or hreflang after it is lost (`head-broken`). `rel=canonical` counts only in `<head>`, as a full address without `#`.
- **Robots rules**: a misspelt rule (`no-index`) does nothing (`robots-rule-unknown`); of two contradicting rules the stricter wins; after the `unavailable_after` date the page is gone. In robots.txt Google reads only `user-agent`, `allow`, `disallow` and `sitemap` (a full address): `noindex` there does nothing.
- `max-image-preview:large` allows large image previews (Discover).
- Thumbnails: Google uses `og:image`, `primaryImageOfPage` or the main entity's `image`. Use a representative image, not just a logo or text-heavy graphic.
- **Favicon**: `<link rel="icon">` on the homepage, square, > 48×48 recommended, stable crawlable URL. Supported (as listed 2026-12): BMP, GIF, ICO, PNG, JPEG, PPM, TIFF — **SVG isn't listed** (re-check source `google-favicon`; the list was revised in Aug 2026), so always ship a PNG/ICO too.
- **Site name**: `WebSite` JSON-LD (`name`, optional `alternateName`, `url`) on the homepage only; consistent with `og:site_name` and the homepage title.

## Page experience: speed and mobile (`page-experience`)
Google's ranking systems use **Core Web Vitals**; there is no single "page experience" score, and the other aspects (HTTPS, no intrusive popups, restrained ads, clear main content) help visitors without directly raising rankings. Relevance still wins: get to "good", don't chase a perfect score.

| Metric | Good (75th percentile, mobile and desktop separately) | Usual causes when it's poor |
|---|---|---|
| LCP, loading | ≤ 2.5 s | slow server/no CDN, large or lazy-loaded hero image, render-blocking CSS/fonts |
| INP, response to input | ≤ 200 ms | heavy JavaScript, chat/ads/tag-manager scripts, long tasks on click |
| CLS, layout movement | ≤ 0.1 | images/embeds/ads without width and height, late banners, font swaps |

Steps:
1. **Real users first**: Search Console → Core Web Vitals, mobile then desktop. It groups similar URLs, so fix the template, not the page. "No data available" means too few visits, not a pass. By script: CrUX API, `POST https://chromeuxreport.googleapis.com/v1/records:queryRecord?key=…` with `{"origin":"https://example.com","formFactor":"PHONE"}` (free Google Cloud key, 150 queries/minute; 404 = not enough data).
2. **Then the lab**: `speed.py <url> …` for one page per template (home, product/service, post): it loads each page three times like a phone on a slow line, in the Chrome or Edge on this computer, and names the slowest element and what moved. No browser there: pagespeed.web.dev. Lab results explain causes; they aren't what Google uses. The PageSpeed Insights API still runs lab tests, but Google plans to drop real-user data from it, so read field data from CrUX.
3. **Fix by template** in the codebase, deploy, re-test in the lab at once. Field data is a 28-day rolling window, so expect the report to lag by weeks.
4. **Mobile parity**: Google indexes the **mobile** version. Same main content, headings, titles/descriptions, robots meta, structured data and image alt text as desktop. Responsive design gives you this for free. Tabs and accordions are fine if the text is in the HTML; content that loads only after a tap or swipe is not seen. The old Mobile-Friendly Test and Mobile Usability report are gone: check on a phone or in DevTools (no sideways scroll, readable text, tappable buttons).
5. **Popups**: no full-screen overlay over the content, and no redirect to a consent page. Use small banners. Legally required ones (age, consent) are exempt, but overlay them on the content instead of redirecting.
Record: `state.py mark page-experience --status pass|warn|fail --evidence "GSC CWV <date>: mobile 0 poor; LCP 2.1 s, INP 140 ms, CLS 0.03"`.

## Structured data that still matters (gallery as of 2026-12)
Article · Breadcrumb (desktop) · Carousel · Course list · Dataset · Discussion forum · Education Q&A · Employer rating · Event · Image metadata · Job posting · Local business · Math solver · Movie · Organization · Product · Profile page · Q&A · Recipe · Review snippet · Software app · Speakable · Paywalled content · Vacation rental · Video.
Removed: FAQ (May 2026), HowTo (2023), Course info, ClaimReview, Estimated salary, Learning video, Special announcement, Vehicle listing (2025), Practice problem (Jan 2026).
Organization: no required properties; `logo` ≥ 112×112 crawlable; `sameAs` list of profiles (previews-social.md §Social profiles). Address: `addressCountry` as the two-letter code (`IN`, `US`), the city alone in `addressLocality`, the state in `addressRegion` (`address-format`).
**Markup must be true and visible** (`google-sd-policies`). The audit reports a price that isn't the one on the page (`price-not-on-page`), a rating nobody can see (`rating-not-on-page`), required fields that are missing (`sd-missing`), expired jobs and past events. Add a missing field only if it is true: a site without reviews gets no `aggregateRating`. Google shows no stars for a rating of your own business on your own site (`self-serving-rating`).
**Local business** (source `google-local-business`, read 2026-12): use the most specific `LocalBusiness` subtype (several types go in an array); one block per location. Google *requires* `name` and `address` (PostalAddress). *Recommended*: `telephone` (with country and area code), `geo` (≥ 5 decimals), `openingHoursSpecification` (Google's page doesn't list the plain-text `openingHours`), `url`, `priceRange`. `hasMap`, `sameAs` and `alternateName` are schema.org properties Google doesn't list for this feature; they tie the site to its Maps place, profiles and name variants. It can go on any page, best where the business information is: the homepage for a single location, each location's page for several. The audit asks for all of these (`local-schema-incomplete`). Markup must match what visitors see, and the Business Profile — for local results the profile matters more than the markup.

## AI Overviews / AI Mode
- No special file, markup or "AI text" needed. A page must be indexed and snippet-eligible; ranking/quality systems decide.
- Google's AI optimization guide (2026): "AEO/GEO" is just SEO; the site must be *included* in the Search generative AI setting to be eligible; **llms.txt is ignored by Google Search** (neither helps nor harms); seeking inauthentic mentions doesn't help; don't chunk or rewrite content for AI; write non-commodity, first-hand content; creating pages for fan-out query variants = scaled content abuse.
- Controls: Search Console *Search generative AI* setting (site), `nosnippet`/`data-nosnippet`/`max-snippet`/`noindex` (page). `Google-Extended` only controls model training and grounding outside Search (Gemini Apps, Vertex) — not Search or AI Overviews.
- Reporting: AI Overviews/AI Mode clicks and impressions are inside the Performance report ("Web"); the separate *Generative AI performance* reports (Search and Discover) show clicks, impressions and CTR (clicks since 2026-12-01), without position or queries. Insights is getting a *Generative AI features* card (rolling out).
- Google aims to support the shared AI-training opt-out token in robots.txt (`__usage_ai-training`, IETF individual draft) in early 2027 — see ai-visibility.md.
- **Favorites** (called *preferred sources* until Dec 2026): readers can add a site as a favorite, which makes it more likely to show in Top Stories and as a supporting link in AI Mode/AI Overviews. For sites with regular readers, offer Google's "Add to favorites" button or link (developers.google.com/search/docs/appearance/favorites).

## Content rules that affect a weekly blog
- People-first: show first-hand experience, cite sources, byline with author page, no preferred word count, avoid producing lots of content on many unrelated topics.
- Generative AI is allowed, but fact-check everything (titles, descriptions, structured data, alt text) and consider disclosing how content was made. Many pages without added value = scaled content abuse. Merchant Center **requires** AI-written titles/descriptions and AI images to be labelled: writing.md §AI-made text and images.
- Dates: visible "Published"/"Updated" date + matching `datePublished`/`dateModified` with timezone; no future dates; never change dates without substantial changes.
- Freshness systems apply only to queries that deserve fresh results — posting often is not itself rewarded.
- How to write it: writing.md. Google guarantees neither indexing nor ranking.
- Internal links: every page you care about should be linked from at least one other page with descriptive anchor text. Google only follows real `<a href>` links; for an image link it reads the `alt` as the anchor text.

## Reports to use in maintenance
- Pages (indexing) report — reasons for "Crawled/Discovered – currently not indexed", duplicates, redirects.
- Performance — queries/pages; **branded vs non-branded filter**; weekly/monthly views; query groups in Insights.
- Generative AI performance (clicks, impressions, CTR in AI features; by page, country, device, date).
- Sitemaps report status and discovered URL counts.
- Core Web Vitals and HTTPS reports (fix "Poor" first, then "Need improvement"; §Page experience).
- Links report — who links to you, to which pages, with what text (a sample, max 1,000 rows; doesn't show `nofollow`). See offsite.md.
- Manual actions / Security issues (should be empty).
