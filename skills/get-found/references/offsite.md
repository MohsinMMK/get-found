# Off-site: links, PR, mentions, communities, and local presence

Verified 2026-12-29 (sources `google-links`, `google-qualify-links`, `google-spam-policies`, `google-starter-guide`, `google-ai-optimization`, `bing-guidelines`, `reddit-*`, `gbp-*`, `google-maps-ugc-policy`, `google-review-snippet`). Steps marked *practice* are get-found's working method, not an engine's rule. Directories and the brand probe are in directories.md; social profiles in previews-social.md.

## Contents
- What engines say about links and mentions
- Links and digital PR (`links-mentions`)
- Communities: Reddit and forums (`links-mentions`)
- Google Business Profile (`local-presence`)
- Reviews (`local-presence`)
- Location pages (`local-presence`)

## What engines say about links and mentions
- Google uses links to find pages and to judge relevance. PageRank is one of many signals; there is more to Search than links. Links mostly come over time, and you can help by promoting the site: social media, communities, ads, word of mouth, offline material.
- Google's AI features can show what blogs, videos and forums say about a product. Google also says that seeking *inauthentic* mentions doesn't help as much as it seems to, and its spam policies cover attempts to manipulate AI answers.
- Bing lists buying links and artificial social promotion as abuse.
- So the job is to be worth mentioning and to tell the right people, not to build links.

**Never** (Google's link-spam policy): buy or sell links for ranking; swap products or services for a link; "link to me and I'll link to you" schemes; automated link building; keyword-stuffed links in guest posts, press releases, widgets, footers or forum signatures; low-quality directories; contracts that require a link. The popular tricks by name (private networks, niche edits, tiered links, parasite SEO, expired domains, click bots) and what to offer instead: never-do.md.
**Mark your own outgoing links**: paid or sponsored → `rel="sponsored"`; links added by users → `rel="ugc"`; a page you don't vouch for → `rel="nofollow"`. Ordinary editorial links need nothing, and citing sources helps readers trust the page.

## Links and digital PR
Monthly, about an hour of the owner's time. The agent researches and drafts; **the owner sends every message**.
1. **Baseline**: ask for Search Console → Links (top linking sites, top linked pages, link text) and Bing Webmaster → Backlinks. Both are samples. Note new sites, links to pages that now 404 (301 those pages to the closest match), and odd link text.
2. **One page worth citing** (*practice*): original numbers from the owner's own work, a survey, a free tool or template, a clear guide to something local or niche. Without one, outreach has nothing to offer. If none exists, add it to the keyword backlog first.
3. **List ≤ 10 real targets** in `.get-found/outreach.md` (name, why they would care, contact page, status, next date), warmest first:
   - people who already know the business: suppliers, partners, clients with a case study, associations, event organisers, schools or charities it supports
   - pages that already mention the brand without a link (from the brand probe): ask politely, once
   - local or trade journalists, newsletters and podcasts that cover the topic
4. **Pitch** (*practice*): two or three sentences — what is new, why their readers care, the link, one fact they can check, a real contact. One follow-up at most. Never invent data, quotes, customers or urgency.
5. **Press releases** are for real news only. Links in distributed releases are for readers: plain brand or URL text, `sponsored`/`nofollow` when placement is paid.
6. **On your side**: link to the new page from related pages with descriptive text; make sure it has a share image; announce it on the brand's profiles.
7. **Record**: `state.py mark links-mentions --status pass|warn --evidence "<month>: +3 linking sites, 6 pitches, 2 replies"`.
Don't judge this by link counts alone; look at referral visits, brand searches in Search Console and mentions in the probe. Google ignores most junk links by itself, so a few odd ones need no action.

## Communities: Reddit and forums
Goal: be useful where customers already ask, under a real identity.
1. **Find the places**: from the brand probe and the results for your keywords, note the subreddits, forums, Q&A sites and groups that come up. List at most 5 in `.get-found/outreach.md` with their self-promotion rules.
2. **Read each community's rules first.** Reddit's own rules: take part in communities where you have a genuine interest, follow their rules, don't spam, don't mislead people about who you are. If your posts are mostly links to your own business, Reddit asks you to be careful how often you post, or to use its ads. Moderators decide what counts as spam in their community.
3. **The owner or a named employee posts**, from their own account, and says who they work for. Answer the question fully in the post; link only when the page adds something. Mass-posting, unsolicited messages, several accounts, bots and AI-generated bulk posting all break Reddit's spam policy.
4. **The agent's part**: find relevant threads, summarise what people ask (these are also post ideas for the backlog), and draft an answer for the owner to edit. **The agent never posts, votes, messages or creates accounts**, and never drafts text posing as a customer.
5. **Wrong facts about the brand** in a thread: reply once, openly, with the correction and a source.
**If the site hosts its own forum or comments**: moderate it, add `rel="ugc"` to user links, and use `DiscussionForumPosting` or `QAPage` markup on real threads (Google: discussion forum and Q&A docs). Very large community platforms can apply for Google's UGC Fresh Data Program.

## Google Business Profile
Google ranks local results by **relevance** (how well the profile matches the search), **distance**, and **prominence** (how well known the place is, including links and reviews). Nobody can pay for a better local ranking. The owner does these steps at business.google.com:
1. **Check eligibility**: it must meet customers in person. Not allowed: online-only businesses, a virtual office or rented mailbox, homes for sale or rent, lead sellers, and an ongoing service, class or meeting at a place the owner doesn't own or have the authority to represent (a trainer in someone else's gym or pool: ask first). A business that travels to customers has one profile with a service area. One profile per business location.
2. **Claim and verify** the existing profile before adding a new one. A new or newly verified profile can take up to 30 days to show consistently.
3. **Name exactly as on the sign**. No added keywords, city or slogan: that breaks the guidelines and can get the profile suspended.
4. **Complete it**: address or service area, a local phone number the business controls, website, hours **and special hours**, the fewest categories that describe the core business, attributes (parking, accessibility…), services or products, recent photos. Shops in supported countries can show in-store products.
5. **Match the website**: same name, address and phone as the site and its `LocalBusiness` markup (the audit reports the site's facts; the brand probe compares).
6. **Website link**: the page for that location, not a redirect and not a social page.
7. **Monthly**: check hours (holidays), accept or reject suggested edits, answer reviews, add photos, read Performance (calls, directions, website clicks).
Then Bing Places (import from Google) and Apple Business: directories.md.

## Reviews
Google counts reviews towards prominence: more reviews and positive ratings can help local ranking. Rules and method:
1. **Ask every customer the same way**, soon after the visit: profile → *Read reviews* → *Get more reviews* gives a link and a QR code. Put them on receipts, in thank-you emails or messages, and on a card at the counter.
2. **Not allowed** (Google Maps policy; Google can remove reviews and restrict the profile):
   - anything in return for a review, a change to one, or its removal (discounts, gifts, free items, payment)
   - asking only happy customers, or discouraging bad reviews
   - pressing people to review while on the premises, or asking for particular wording or a staff member's name
   - review quotas for staff; reviews by owners, employees, or people with a conflict of interest; reviews of competitors
3. **Answer them**: short, specific, polite, no sales pitch. For criticism: thank them, own real mistakes, explain what you can do, move details to phone or email, never reveal personal information. Replies are public and usually checked by Google within 10 minutes (sometimes up to 30 days). The agent drafts; the owner posts.
4. **Fake or abusive reviews**: report them from the profile. Don't argue, and don't pay anyone who demands money to remove one: Google's *Manage reviews* help has a page for reporting review extortion.
5. **On the website**: quote real reviews with permission and a link to the source. Review stars in Google won't appear for `LocalBusiness`/`Organization` pages that show reviews about themselves, including embedded widgets, so don't add `AggregateRating` for that.
Never write, buy or invent reviews.

## Location pages
One page per **real** place customers can visit, or per area genuinely served with something specific to say.
- **Include**: name, full address, phone (`tel:` link), hours, map link, directions and parking, services available *there*, staff or photos of that place, prices if they differ, local reviews with source, a booking or contact action.
- **Markup**: `LocalBusiness` (most specific subtype) for that location on that page (google.md §Structured data). Indexable, in the sitemap, linked from the footer or a "Locations" page, self-canonical.
- **Link each Business Profile to its own location page.**
- **Not doorway pages**: near-identical "service in <city>" pages for places without a location, or that all funnel to one page, are listed as doorway abuse in Google's spam policies. If only the city name changes, make one good service-area page instead.
- Single location: the homepage or contact page does this job; don't add an extra page.
Record: `state.py mark local-presence --status pass|manual --evidence "GBP verified; 42 reviews, 0 unanswered; 1 location page"`.
