# Writing pages and posts people want to read (`blog`, `titles`, `keywords`)

Verified 2026-12-29 (sources `google-helpful-content`, `google-ai-optimization`, `google-genai-content`, `google-spam-policies`, `google-title-links`, `google-snippets`, `google-write-reviews`, `google-starter-guide`, `google-how-search-works`, `google-page-indexing`, `google-merchant-ai-content`, `bing-guidelines`). Lines marked *practice* are editorial advice, not search-engine rules.

Google and Bing don't object to AI helping. They object to pages that add nothing: Google calls many such pages scaled content abuse, however they were made; Bing may leave out content generated at scale without editorial review, and counts light rewriting of other pages as scraping. So the test is never "does it sound like AI?" but "what does this page say that nobody else could?"

## Contents
- The rule: no first-hand material, no new post
- Getting the material in ten minutes
- The voice note
- Finish the job: could the reader act with this page alone?
- Shapes for each kind of page
- Titles and descriptions
- Sentences
- Signs of slop, and the only fix
- Before the owner sees it: the draft check
- AI-made text and images: what to disclose
- After it's live: is it in Google?
- Slop that's already on the site

## The rule: no first-hand material, no new post
A new post or page needs at least one fact, case, number, photo or opinion that comes from the business, written in the brief with who or what it came from. Without it:
1. Refresh an existing page (facts, prices, screenshots, missing answers), or
2. skip the week. Both are good results. Record it: `state.py mark blog --status pass --evidence "no new post: refreshed /blog/x"`. The cadence then waits until the next due date. After three skips in a row, suggest a slower cadence instead.

**The owner is busy, can't be reached, or says "just write something"**: the rule still holds; don't draft around the gap. Give them the 3–4 questions (in your summary if you can't message them), record `state.py mark blog --status manual --evidence "waiting for the owner's answers on <keyword>"`, and offer a refresh or a skip. Which one is their choice: `pass` is recorded only after they choose.

**Never write the first-hand part yourself**, and never pass off web research or your own knowledge as the owner's experience. The material must also be:
- **new**: what the site already says is background, not a reason for another post;
- **about the question**: a post on "how many sessions" needs the owner's own number of sessions. If the draft can't answer its title, it isn't ready.

Material can come from: the owner's words, their data (bookings, orders, support tickets, with permission), files in the repo, reviews they received, something you both can see (a screenshot, a price list).

## Getting the material in ten minutes
Ask for a voice note or rough lines, not an essay. Pick 3–4 questions that fit the keyword:
- What did a customer ask about this last week? What did you tell them?
- What do people get wrong about it before they come to you? What does that cost them?
- Tell me about one real case: what was the situation, what did you do, what happened? (Names only with permission.)
- What do you charge, how long does it take, and what makes it more or less?
- When do you tell someone *not* to buy or do this?
- How can a customer check at home which case is theirs? What do they ask you next?
- What do you disagree with in the usual advice?
- Do you have a photo, screenshot or number that shows it?
Put the answers in the brief (`.get-found/briefs/<slug>.md`) under **Only we can say this**, each with `(from: <who or what>, <date>)`. The brief is committed with the project: leave out customers' names, contact details and health details, even when the owner mentions them.

## Finish the job: could the reader act with this page alone?
Good stories from the owner aren't enough. Google also asks whether a page is a substantial, complete description of its topic, and whether the reader leaves having learned enough to reach their goal. So before drafting, list in the brief (**What the reader asks next**) what a reader still wants to know after the short answer, and answer each on the page:

| The reader asks | The page gives |
|---|---|
| Why does it happen? | The cause in a sentence or two, not only its name |
| Which case is mine? | A check they can do themselves, and what each result means |
| How exactly? | What you need, before step 1; then amounts, temperature, time and order |
| Did it work? What if it didn't? | What a good result looks like, and what to do otherwise |
| What about *my* situation? | Three typical cases worked out (early, late, already started; small, large), not one |
| "But won't it…?" | The objection customers really make, answered |
| I don't mind which: what should I do? | One clear default |

Leave out a row only if it doesn't fit the topic. **Where the answers come from, in this order:**
1. the owner: put the most important gaps into your 3–4 questions;
2. the owner's figures, worked out further: dates, totals, hours, which option is cheaper for whom (also when that speaks against the dearer one);
3. an official or expert page you opened, linked beside the claim;
4. general knowledge of the trade. This is allowed and expected as support *around* the first-hand part. Write it as a plain fact, never as something the owner saw or does ("I always…", "our customers…"), and list these sentences in the hand-over so the owner can strike what they see differently. For health, money, law and safety, *advice* comes only from 1 and 3; sums from the owner's own figures are fine.

**Then read the draft as three people**: a beginner who does exactly what it says, someone who is late or in a hurry, and someone whose case is different. Fill in every place where one of them gets stuck.

**Save the space elsewhere**: don't retell the price page, the about page or an older post (one line and a link); end with the next step in one or two sentences, not a tour of what you sell. Keep "from" when the price page says "from".

**Say it one way**: the title, the description, the opening and the last paragraph must agree on every month, price and limit.

## The voice note
Write `.get-found/voice.md` once (`assets/templates/voice.md`) from 2–3 pieces the owner wrote themselves: a page, an email, a long WhatsApp answer. Ask which one sounds most like them; if you can't ask, use what they signed and note "not confirmed yet" in the file. Copy *their* habits: how long the sentences are, how formal, which words they use for their own work, which language or mix of languages. If everything on the site is AI-written, say so and use the voice note from the interview instead. Read `voice.md` before every draft; when the owner changes a line in a draft, add the lesson to it.

## Shapes for each kind of page
A starting order, not a set of headings to copy: pages that all share the same headings look like a template. Leave out filler: what the reader already knows or didn't ask. Never leave out what they need to act. There is no ideal length.

| Page | The visitor wants to know | Order that works (*practice*) | What only the business can add |
|---|---|---|---|
| Home | Is this for me, and can I trust it? | What it is, for whom, where → proof → main services → one next step | Real customers, numbers, faces, place |
| Service or product | What do I get, for how much, and will it work for me? | What you get → price or "from" price → how it works → proof → who it's *not* for → next step | Prices, limits, photos of the real thing |
| How-to post | How do I do this? | The answer → what you need → the steps, each with how much, how long and how to tell it's right → what usually goes wrong → when to get help | Steps you really do, mistakes you've seen |
| Why or what's-wrong post | What causes this, and which cause is mine? | The likely causes → a check that tells them apart → each cause: why, and the fix → when it's serious | Which cause you find most often, and how you tell |
| Price or cost post | What will I pay? | The range → what moves it up or down → 2–3 real examples | Own quotes and examples |
| Comparison or review | Which one should I choose? | The verdict → how it was tested → differences that matter → drawbacks → who each one suits | Own measurements and photos (Google asks for evidence of use) |
| Case story | Did it work for someone like me? | The result → the start → what was done → what didn't work → what they'd do again | The whole page; client's permission |
| Location page | Are you near me, and open? | offsite.md §Location pages | Local team, photos, directions |

Each section: a heading that states the point or asks the reader's question, the answer in the first one or two sentences, then the detail. Tables for comparisons, numbered lists for steps, normal paragraphs for everything else. Link to the page that sells and to 1–2 related posts, with words that say where the link goes.

**Health, money, legal or safety topics**: Google holds these to a higher standard of trust. Someone qualified signs the page and is named on it. A warning about immediate danger ("go to a hospital the same day") goes near the top; any other goes beside the step it belongs to, with what to do about it, not in the middle of the answer. Keep the owner's words, as a `Must say:` line in the brief so the check blocks a draft that lost them (it compares words only: read that the meaning is still there). Ask whether the warnings are complete; don't add medical, legal or financial advice of your own.

**The owner says something an official source contradicts** ("you don't need the acid"): the source wins. Write the safe version with its link, tell the owner in the first line of your message, and don't publish until they agree. Never just leave the step out: the reader won't know something is missing. **The owner measured something else than a rule of thumb** (their wood dries faster than the council's table says): give both, say which is which and how the measuring was done, and tell the reader how to check their own case.

**Stories about customers**: ask for permission even without a name, if the person or people who know them could recognise the story. Until they agree, leave out what gives them away: the name, the street, the odd detail at their home ("she keeps the table over it"). The mistake or the lesson works without it.

## Titles and descriptions
From Google's docs: unique, descriptive and concise; no repeated words; no boilerplate; not exaggerated or shocking; brand at the start or end after a separator; in the page's own language *and script*; matches the visible heading. Google may still show a different title.

| Instead of | Write | Why |
|---|---|---|
| The Ultimate Guide to Reducing No-Shows in 2026 | How we cut no-shows from 18% to 7% with two WhatsApp messages | A claim only this clinic can make (use your own real numbers) |
| 7 Tips for First-Time Homebuyers | Why we waived the inspection, and what the sewer line cost us | Google's own example of commodity vs non-commodity content, reworded |
| Best Dentist, Dental Clinic, Dentists in Pune | Dental clinic in Baner, Pune: prices and Sunday hours \| Smile Dental | Says it once, adds what people check |
| Home | Booking software for small clinics \| Acme | Says what it is |

Meta description: one or two sentences with what the page gives, plus the facts people decide on (price, place, time, who wrote it). Unique per page. Write the title last, from what the page really delivers.

## Sentences
*Practice.* The voice note wins over this list.
- Start with the answer. Delete the paragraph that explains why the topic matters.
- One idea per sentence; words the customer uses on the phone. Join them with *because*, *so* and *but*: a page of short blocks reads like notes.
- Name the thing: "a ₹300 deposit", not "a small financial commitment".
- Say who does what: "Priya calls them the evening before".
- Say what you don't know, what didn't work, and who shouldn't do this. Generic pages never do.
- Read it aloud. Cut what you wouldn't say to a customer.

## Signs of slop, and the only fix
| Sign | Fix |
|---|---|
| Any competitor could put their logo on it | Add the case, number or opinion from the brief, or don't publish |
| "Studies show…", percentages without a link | Link the original source you opened yourself, or delete the claim |
| Opening about "today's fast-paced world" | Delete it; start with the answer |
| Every section the same length, each ending in a small moral | Keep what the reader needs, cut the rest |
| Lists of three adjectives, "seamless", "game-changer" | Say what happens instead, or cut |
| A conclusion that repeats the page | End with the next step |
| The same page again with another city or keyword | One good page. Copies are doorway pages or scaled content abuse |

**Add substance or cut. Never swap words to make a check pass**: the page stays empty and only gets harder to spot.

## Before the owner sees it: the draft check
```
python3 scripts/draft.py <draft> --brief <brief.md> --against <folder(s) with all the other pages and posts> [--kind page]
```
For a page written in code (TSX, Astro, PHP…), start the dev server and give its local address instead of the file. The check is for new or rewritten text: an edit of only a title or description needs no brief (compare it with §Titles).
- `STOP`: no first-hand fact in the brief, none used in the draft, nothing the site doesn't say already, a lost `Must say:` line, placeholders or chatbot text, or a page it couldn't read. Fix before showing it to anyone.
- `FIX`: title, author, date, near-copies, topic missing from title or opening.
- `VERIFY`: a claim gets a source you opened, or goes. `[not in the brief: 71]` means the number may be mistyped or made up: check it where it came from, then keep or correct it. Don't add it to the brief just to silence the line.
- `STYLE`: habits; use judgement. The phrase list is English only: other languages need a native reader.
- `CONFIRM`: the first-hand facts it found in the draft and who they came from. The person named confirms them; you don't.

**What it can't see**: a wrong or invented claim without a number ("most patients recover fully"). Before handing over, read every sentence and point to the line in the brief, the owner's page or the linked source it comes from. No source, no sentence, except the general advice you list in the hand-over (§Finish the job).
- `REPEATS`: sentences another page already has. One line and a link is enough.
- `ASK`: six questions, based on Google's self-assessment, that go to the owner **with the draft**. A clean run is not approval, and not proof that the page is good.

The hand-over message is short (about 250 words, *practice*), most important first; what doesn't fit goes in the brief: anything you changed or refused, and why → what you couldn't verify → the general advice you added, for them to strike → where to read the draft. Then ask the six questions in plain words about *this* post ("Is the bungalow story right, and may we tell it?"); one line can cover two of them. The full fact list stays in the brief. The owner approves and publishes. Until then keep the draft on a branch or in `.get-found/drafts/`, not in a folder that goes live with the next deploy, and set the ledger to `manual` ("draft waiting for approval"): `pass` is for a published post, a refresh or a deliberate skip.

## AI-made text and images: what to disclose
- Any site: check every fact, title, description, alt text and markup by hand. Google suggests telling readers how content was made where they'd expect to know.
- **Shops in Google Merchant Center (required)**: AI-written product titles go in `structured_title` and descriptions in `structured_description` with `digital_source_type` = `trained_algorithmic_media`; AI-generated images keep the IPTC `DigitalSourceType` tag. Don't strip image metadata when compressing.
- Never AI-generate a photo of the place, team, result or product as if it were real.

## After it's live: is it in Google?
Google doesn't guarantee to crawl, index or show any page, even one that follows every rule, and suggests waiting a few weeks before judging a change. Tell the owner that; never promise a position. What this skill does instead is check:
1. **Same day**: `sync` (live URL audited, sitemap, IndexNow, links from 2+ existing pages).
2. **After 3 weeks**: `state.py due` lists posts not known to be indexed. Run `submit.py google inspect <url>` (records the result), or ask the owner for the status in URL Inspection and record it: `state.py indexed <url> --result yes|no --note "<status>"`.
3. **After 6–8 weeks** (*practice*): the monthly report compares impressions and clicks by query.

| What Search Console shows | Do this |
|---|---|
| Indexed, impressions, few clicks | Title and description don't match what people wanted: rewrite both |
| Indexed, no impressions | Nobody searches it that way, or stronger pages answer it: check the query, add what they lack |
| Crawled – currently not indexed | Common, and not always a fault. For a page that matters: rule out noindex, canonical and duplicates, then add substance or merge it. Asking again without changes doesn't help (*practice*) |
| Discovered – currently not indexed | Found, not fetched yet: check internal links and server speed, then wait |
| Duplicate, Google chose another canonical | Merge, or make the pages really different |

## Slop that's already on the site
Once per setup, and then in the quarterly refresh: list posts with almost no impressions in 6 months (`content.py`, "pages nobody finds") and run `draft.py <url>` on them and on the main money pages (`--kind page`). For each: **add** first-hand material, **merge** into a stronger page (301), or **take it out of Search** (`noindex` or delete). Google's spam policy says to exclude scaled content from Search if you host it. The owner decides, page by page; don't delete pages just because they're old, and don't expect rankings to rise from deleting.
