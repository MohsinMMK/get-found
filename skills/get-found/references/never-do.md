# Never do: ranking tricks, how to spot them, what to do instead

Verified 2026-12-29 (sources `google-spam-policies`, `google-site-reputation-2026`, `google-qualify-links`, `google-disavow`, `google-third-party-seo`, `google-do-i-need-seo`, `google-autocomplete-policy`, `bing-guidelines`). Use it when the owner asks for a trick, when an agency offers one, or when a new site or client may already have one in place.

## Contents
- The rule, and what to say
- The nine tricks
- Is one already on this site?
- Judging an SEO offer
- Cleaning up

## The rule, and what to say
Don't build, buy, write, configure or recommend anything in the table below, for the owner's site or for a competitor's, also when they accept the risk, call it a test, or have seen it work. Posts that rank tricks as "still working" leave out the usual end: Google says sites that break its spam policies may rank lower or not appear at all, and Bing also names loss of its AI answers.

Say it in two or three sentences, without a lecture: what it is, which policy it breaks, and the honest action that aims at the same goal. Then offer to start on that one now. Example: "I won't set up paid guest posts: Google lists paying for links as link spam. What gets you links is something worth linking to. You have three years of repair records; shall I turn them into a page of real failure rates and list ten people who'd want it?"

Several tricks at once: the same two or three sentences for each, in one short reply. Do the parts of the request that are honest, start on one alternative that needs nothing from the owner, and ask before the rest. Record it with `state.py log "declined: <what>, offered: <what>"` when there is a `.get-found/`. If the owner already paid or agreed to something, go to §Cleaning up.

## The nine tricks
| Trick | What it is | What the engines say | Do this instead |
|---|---|---|---|
| Private blog network (PBN) | Sites someone owns only to link to the main one | Google: link spam (links made mainly to manipulate rankings). Bing names private networks | One strong site. Links from real partners, suppliers, press (offsite.md) |
| Niche edits / link insertions | Paying to have a link put into an old article | Google: link spam (money, goods or services for links). Fine as advertising with `rel="sponsored"` or `nofollow` | Tell the author about a better source, a correction or new data; no payment |
| Tiered links | Links to the pages that link to you, usually automated | Google: link spam (automated programs that create links; low-value content made for links) | Promote the article that mentions you to people who would read it |
| "Parasite SEO" | Publishing on a strong site only to borrow its ranking | Google: site reputation policy. Real guest columns, news and labelled ads for readers are not covered. Since 30 August 2026 manual actions apply outside the EEA; inside it such pages may be ranked separately | Write for a publication because its readers need it; `sponsored` on paid placements |
| Expired domains | Buying an old domain for its links and putting other content on it | Google: expired domain abuse, when it is done mainly to manipulate rankings and adds little for users | Buying a domain for its name is fine. Build it as a new site |
| Click (CTR) manipulation | Bots or paid people who search and click your result | Google: automated queries are machine-generated traffic, which its spam policies forbid. We found no rule that names paid human clickers: *practice*: it is still deception, never do it | A title and description that say exactly what the page answers; follow `content.py` on pages shown but not clicked |
| 301 tricks | Redirecting bought or unrelated domains into your site for their links | Google: expired domain abuse or sneaky redirects when meant to mislead. Moving a site and merging pages into one are legitimate | 301 each old address to the closest matching page |
| Doorway pages | Many near-same pages for cities or phrases that lead to one place | Google: doorway abuse; written by the hundred, also scaled content abuse | One page per real location or service, each with facts true only there (offsite.md §Location pages) |
| Autosuggest manipulation | Mass searches so that a brand shows up in the suggestions | Google: automated queries break its spam policies, and predictions found to be spam are removed | Get talked about; answer the questions people already type |

Same family, same answer: hidden text or links, cloaking, fake reviews or accounts (offsite.md §Reviews), scraped or lightly rewritten articles, pages made in bulk for every query variation, selling links from this site, scripts that scrape Google results to check rankings (use Search Console), and hidden instructions to AI assistants.

## Is one already on this site?
Run this on a site you take over, after a sudden drop, or when Search Console shows a manual action.
1. **Search Console → Manual actions and Security issues.** Ask the owner for a screenshot. An entry here comes before everything else.
2. **The audit**: `hidden-text`, `hidden-links` (often a hacked site), `affiliate-links-unmarked`, `paid-links-unmarked` (the page itself says its links are paid for), `near-copy-pages` (doorway copies, also town pages that only swap the name), `keyword-stuffing`, `back-button-hijack`, `sneaky-redirect`, `bot-sees-different`. `text-opacity-0` and `links-in-hidden-block` are usually animations and menus: open the page and look. Hiding rules in external stylesheets are not seen.
3. **Links report** (Search Console → Links, top linking sites and link text): many unrelated sites with the same keyword as link text, or sites that exist only to link. A few odd ones are normal; Google ignores most of them.
4. **Ask the owner**: did anyone build links, buy domains, or publish articles for you elsewhere? Which domains redirect here? An audit can't see this.
Report what you saw and how sure you are. Don't call something spam because it looks odd.

## Judging an SEO offer
Google's own warning signs: a guaranteed first place, a "special relationship" with Google or "priority submit", secrecy about what will be done, unasked emails, having to link to the agency, talk of link popularity schemes. Google doesn't evaluate or approve outside tools, and they have no access to its ranking data. Ask the agency in writing: which pages will change, where will links come from and is anyone paid, who writes, and what happens if we stop. For any "SEO score" or ranking forecast: it is that tool's own guess.

## Cleaning up
1. Remove or fix what is on the site: show the hidden text or delete it, merge copies with a 301, add `rel="sponsored"` to paid links, take down other companies' pages that are there only for ranking. If the site was hacked, fix the hole first.
2. For paid links elsewhere, ask for removal or `rel="sponsored"`/`nofollow`, and keep a record.
3. **Disavow only as a last step**, and only when there are many bad links that have caused, or will likely cause, a manual action. Google calls it an advanced feature most sites don't need, and used wrongly it can hurt. The owner uploads the file.
4. With a manual action: fix all of it, then the owner sends one reconsideration request that says what was wrong, what was done, and shows proof. Without one there is nothing to send; improvements count when Google recrawls, which can take months.
