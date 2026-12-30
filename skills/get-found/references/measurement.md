# Measurement: the monthly get-found report, and what to do when traffic drops

## Data to pull (use what's connected; ask the user for exports otherwise)
| Source | How | What to extract |
|---|---|---|
| Google Search Console | `submit.py google performance --days 28 --dimensions query page --out ...` (compare with previous 28 days); UI for branded filter and Insights | clicks, impressions, CTR, avg position; top gaining/losing queries & pages; non-branded share |
| Losing, competing and unseen pages | `submit.py google periods` (last 90 days, the 90 before, the same days a year ago), then `content.py` | §When traffic drops |
| Google AI features | `submit.py google performance --scope generativeAi --days 28 --out ...` (add `--type discover` or `webMultimodal` for those), or the *Generative AI performance* report in the UI | clicks, impressions, CTR by page/country/device/date. No queries, no position. Already part of the overall numbers: report it as a share, don't add it |
| Search Console Pages, Core Web Vitals and Links reports | UI (no API) — ask for screenshot or numbers | indexed vs not indexed, top reasons; poor/needs-improvement URL groups on mobile; new linking sites |
| Bing Webmaster | `submit.py bing queries`; UI for AI Performance (CSV export) | clicks/impressions; **AI citations**, cited pages, grounding queries |
| Analytics (GA4, Plausible, etc.) | user export or connector | sessions from organic search; **AI referrals** — referrer hosts chatgpt.com, perplexity.ai, copilot.microsoft.com, gemini.google.com, claude.ai, and `utm_source=chatgpt.com` (ChatGPT adds it; OpenAI's page that said so is offline since late 2026, so confirm it in your own data). Google Search sends only `https://www.google.com/` as referrer, so AI Overviews/AI Mode clicks look like normal Google clicks; in the UK, clicks from its AI features carry `googsrc=ai-uk` — don't strip that parameter |
| ChatGPT Business Hub (if claimed) | UI: owner screenshot | how often ChatGPT mentions the business, and in which topics |
| Google Business Profile (local) | UI: Performance; review count and average | calls, direction requests, website clicks; new reviews, unanswered reviews |
| Server/CDN logs (optional) | log query or Cloudflare AI Crawl Control | AI bot hits by token, 404s served to bots |
| get-found state | `state.py status --json`, `listings`, `keywords` | readiness %, overdue items, listings live, posts published |
| Brand and entity probe | references/directories.md §Brand and entity probe | what a brand search shows: panel, listings, profiles, same-name domains; conflicts with the site |

## Report template (`assets/templates/monthly-report.md`)
1. Headline: 3 numbers vs last period (organic clicks, AI referrals/citations, indexed pages).
2. What moved and why (link to deploys/posts/annotations).
3. Keywords: wins (entered top 10), opportunities (pos 8–30 with impressions), losses.
4. AI visibility: Google AI-feature clicks and impressions, Bing citations, AI referrals, bot access status.
5. Checklist health: readiness %, items failing/overdue; speed (Core Web Vitals); new links and mentions; local reviews; brand and entity: conflicts found and who fixes them.
6. Next month: max 5 actions, each tied to a checklist item or backlog keyword.
Save as `.get-found/reports/report-YYYY-MM.md`, then `state.py mark measurement --status pass --evidence "report YYYY-MM"`. Update `keywords.json` (new backlog items from opportunities) and suggest the user add a Search Console annotation for big changes.

## When traffic drops (`content.py`)
Sources `google-traffic-drops`, `google-core-updates`, `google-do-i-need-seo`, read 2026-12-29. The limits in `content.py` are rules of thumb (`thresholds.json` → `content`).
1. **The whole site first.** If most pages fell together, look for one cause: Manual actions and Security issues; the Pages report and Crawl stats; a deploy, redirect or robots.txt change on that date; the Search Status Dashboard for an update. One technical cause beats fifty page edits.
2. **Then by cause**, as `content.py` names it. Check each one by looking at the page and the search result; it only reads numbers.
   | It says | What it means | Do |
   |---|---|---|
   | `page-gone` | Removed, noindex, or not found by the audit | Bring it back, or 301 to what replaces it |
   | `season` / `less-demand` | Fewer people search; same position | Leave it. Compare in Google Trends |
   | `not-shown` | Google stopped showing it | `submit.py google inspect`, then writing.md §After it's live |
   | `own-page-took-over` | Another page of yours gets those searches | Fine if it answers better; else see competing |
   | `small-drop` | Down a few places | Correct what is out of date, wait. Google advises against drastic changes |
   | `large-drop` | Far down for its searches | Read what ranks now; improve it with facts only the owner has (writing.md) |
   | `fewer-clicks-same-place` | Shown as before, clicked less | Better title and description; Google may now answer above the results |
3. **Competing pages** (*practice*: Google has no rule against two pages on one topic). Same question → move what is unique into the stronger page and 301 the other. Different questions → say so in both titles and first lines, and link them.
4. **Pages nobody finds.** First check they are indexed. A page that helps people already on the site stays. Otherwise: improve it, or merge it with a 301, or `noindex` it. Deleting comes last. Never delete or noindex a page without the owner's yes.
5. After a core update, wait until it has finished, plus a week, before you compare. Improvements can take months to show.

## Did the work help? (`content.py --results`)
"Clicks went up after the change" proves little: the season, a Google update or one busy week does that too. Compare the changed pages with the pages nobody touched, over the same days.
1. **Before you change anything**, write down the date and the pages (`state.py ingest` records both), and leave comparable pages alone. If everything changes at once, nothing can be compared.
2. **Wait** four weeks or more after the pages went live and were crawled again (`submit.py google inspect` shows the last crawl). Google says some changes take effect in hours, others take months (`google-starter-guide`).
3. `submit.py google periods --since <date>`, then `content.py --results`. Without API access: compare the two periods in Search Console, export Pages, and run `content.py --results --pages-csv Pages.csv --changed <pages or list.txt>`.
4. **Report what it says, also when that is "no clear difference" or "too little data".** It needs 5 changed and 5 untouched pages, and 30 clicks or 500 impressions in each group before the change. New pages are listed apart: they have no "before".
5. Don't pick pages because they had just dropped and then call the recovery a success: many recover by themselves.

*Practice, not a Google rule.* On made-up sites where the change did nothing, it said "helped" in 2–7 of 100 cases; a real gain of half as much again was seen in 70–90 of 100. For AI answers there is no such comparison: citations change from day to day, so report the trend over months.

## Reading the numbers sensibly
- Search Console data lags 2–3 days; compare equal-length periods; weekday/seasonality matter.
- A new page usually takes days to weeks to be crawled and indexed; don't change everything after one week.
- AI citations are volatile; look at trends over months.
- Position averages hide distribution — look at page-level data for decisions.
