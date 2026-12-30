# Content engine: one real keyword per page, one useful post per week

## Contents
- Keyword workflow (free, official data first)
- The keyword map (`.get-found/keywords.json`)
- Cannibalisation — act on data, not theory
- Post workflow (brief → draft → checks → publish → distribute)
- Refreshing old content
- Cadence honesty
- RSS/Atom feed

## Keyword workflow
Sources in order of trust:
1. **Search Console** — `submit.py google performance --days 90 --dimensions query page --out .get-found/reports/gsc-<date>.json`. Gold: queries with impressions at positions ~8–30 (you're already relevant; a better page can win). Also branded vs non-branded filter and Insights query groups in the UI.
2. **Bing Webmaster** — `submit.py bing queries`, Keyword Research tool (UI), and AI Performance *grounding queries* (what Copilot searched when it cited you).
3. **Google Keyword Planner** (free with an Ads account with billing set up; low-spend accounts see ranges), Google Trends (seasonality/comparisons), autocomplete and "People also ask" for phrasing.
4. Customer language: support tickets, sales calls, WhatsApp/DM questions, reviews, Reddit and forum threads — the questions people actually ask become posts.
For each candidate record: keyword, intent (informational / commercial / transactional / local / navigational), evidence (numbers + source + date), and which page should own it. Check the live results for the query: if the top results are a different content type (videos, product listings, government sites), match that type or pick another keyword. Prefer specific, achievable phrases ("whatsapp appointment reminders for clinics") over head terms ("clinic software") for a new site.

## The keyword map
```json
{
  "pages": {
    "/": {"primary": "clinic booking software", "secondary": ["hospital appointment system"], "intent": "commercial", "evidence": "GSC 90d: 1.2k impr, pos 14 (2026-11-02)"},
    "/blog/reduce-no-shows": {"primary": "how to reduce no-shows clinic", "intent": "informational", "evidence": "PAA + Planner 1k-10k"}
  },
  "backlog": [
    {"keyword": "whatsapp reminders for doctors", "intent": "informational", "status": "idea", "planned_for": "2026-11-10", "evidence": "GSC impressions on /features, pos 22", "notes": "answer: setup steps + template messages"}
  ]
}
```
Statuses: `idea → brief → draft → published` (set `url` when published). `state.py keywords --check` flags pages without a primary keyword, duplicate primaries, keywords not reflected in titles, and backlog items already owned by a page.

## Cannibalisation — act on data
Two pages targeting similar words is only a problem when Search Console shows both for the same queries. `content.py` (after `submit.py google periods`) lists such pairs; look at both pages before you decide. Then: merge into the stronger page (301 the weaker), or differentiate intent clearly, and update the map. Don't merge pages on theory.

## Post workflow
1. **Pick**: next backlog item (earliest `planned_for`, else highest evidence). Confirm no existing page owns the keyword — if one does, refresh that page instead.
2. **Material first** (writing.md §Getting the material): ask the owner 3–4 short questions. **No first-hand material, no new post**: refresh an existing page or skip the week, and record why (writing.md §The rule).
3. **Brief** (`assets/templates/blog-brief.md`): reader, search intent, *Only we can say this* with who it came from, facts from elsewhere with links, the answer in 2 sentences, what the reader asks next (writing.md §Finish the job), sections, internal links (from 2+ existing pages, to 1–2 money pages), next step, OG image text.
4. **Draft**: in the site's content system (MDX/markdown/CMS) following existing post conventions, in the owner's voice (`.get-found/voice.md`), using writing.md §Shapes, §Titles and §Sentences. Author byline (real person with an author page). AI-assisted drafting is fine — fact-check every claim, title, description, alt text and structured data.
5. **Draft check**: `draft.py <draft> --brief <brief> --against <folder(s) with the other pages and posts>`. Clear every `STOP` and `FIX`; check every `VERIFY` line, then source, correct or cut it. Fix by adding facts or cutting, not by swapping words. Then read it as a beginner, as someone in a hurry and as someone whose case is different: nobody should have to search again.
6. **On-page checks**: title (keyword + promise + brand), meta description, slug (short, keyword), h1, intro answers the query, internal links out (links in go live with the post), images with alt + compressed, OG image (per post), `BlogPosting` JSON-LD with author/datePublished/dateModified matching the visible date, canonical, in sitemap + feed.
7. **Publish**: hand over the draft with a short message (writing.md §Before the owner sees it); the owner approves/merges/deploys.
8. **Sync**: run sync mode (audit the new URL, IndexNow, Google sitemap status, update keyword map status → published, ledger `blog`).
9. **Distribute**: share on the brand's main profiles (preview checked), relevant communities where self-promotion is allowed (offsite.md §Communities), email newsletter; if the post has original data or a story, pitch it (offsite.md §Links and digital PR); link from related older posts.
10. **Follow up** after 3 weeks: is it in Google? `state.py due` lists the posts to check (writing.md §After it's live).
Never publish without the owner's approval; never invent quotes, statistics, testimonials or case studies.

## Refreshing old content
Monthly from the measurement report: posts losing clicks (`content.py` names the likely cause; a season or falling demand needs no rewrite, measurement.md §When traffic drops), high impressions/low CTR, outdated facts. Update substance (facts, screenshots, steps), then `dateModified` and the visible "Updated" date — never bump dates without real changes. Merge thin overlapping posts (301). Deleting old content just because it's old is not a Google recommendation; improve or consolidate instead.

## Cadence honesty
Google doesn't reward posting frequency itself; freshness matters only for queries that deserve it, and "lots of content on many topics" or mass AI pages are spam signals. The weekly cadence exists because consistent, useful posts compound coverage of what customers ask. If there is nothing first-hand to say this week, refresh an existing post or skip, and say so in the ledger evidence: `state.py mark blog --status pass --evidence "no new post: …"` holds the cadence until the next due date. Tell owners who can't supply material weekly to choose a slower cadence (`init --force --blog-cadence 30`).

## RSS/Atom feed
Keep an RSS/Atom feed for the blog (frameworks have plugins). Google and Bing accept feeds as supplementary sitemaps for recent URLs; newsletter tools and readers use them. Add `<link rel="alternate" type="application/rss+xml">` in `<head>`.
