# Rules that need a reader

The scripts check several hundred rules of Google's documentation. These are the ones they can't judge, because they depend on what the words mean. Go through them once in the reading step (references/reading.md), after the technical lines. Use the code in the list of `show` that fits; if none does, `other-rule` with the address given here. They go in as hints: say what stands on the page and what the page asks for.

The addresses are Google's own pages (two rules are Bing's). Before you quote one to the owner as a rule, open it: wording changes (references/live-docs.md).

## What the page offers its readers

| Rule | How it shows | Official page |
|---|---|---|
| Titles and headings neither exaggerate nor tease | "You won't believe what this shelf did", "The secret joiners hide". Name the fact that is held back or blown up. Quotes, book titles and jokes are fine | https://developers.google.com/search/docs/fundamentals/creating-helpful-content |
| A page has something of its own beside what it takes from elsewhere | Forty embedded films with a sentence each; a "news" page that repeats feeds. Press pages and an owner's own films are fine | https://developers.google.com/search/docs/essentials/spam-policies |
| Reviews show that somebody used the thing | "The best glue", and no word why or against which; "The 10 best drills" with the makers' texts, no photo, no test, no drawback, one shop linked. A maker describing its own goods isn't a review | https://developers.google.com/search/docs/specialty/ecommerce/write-high-quality-reviews |
| A new date needs new content | "Updated this month" on every post while the text speaks of an earlier year. Say 'check', don't accuse | https://developers.google.com/search/docs/fundamentals/creating-helpful-content |
| The date is the day the article went online | Dated the day of the fair, while the text says "in three weeks". The date of the event belongs into the text and into Event markup | https://developers.google.com/search/docs/appearance/publication-dates |
| One date per article stands out | An article with several unlabelled dates in the same form (its own, those of other posts): mark which is which | https://developers.google.com/search/docs/appearance/publication-dates |
| Where people would expect to be told, say that a machine helped to write | Many texts a day under one person's name. Advice, not a duty | https://developers.google.com/search/docs/fundamentals/creating-helpful-content |
| The answer comes early; one page has one subject | 400 words on the history of oil before "How long does it dry?" is answered; tax advice, kitchens and the summer party on one address. Not for stories, homepages and link lists | https://www.bing.com/webmasters/help/webmasters-guidelines-30fba23a |
| Films have captions or a written version | A film with speech, no track, no transcript, one line of text beside it | https://www.bing.com/webmasters/help/webmasters-guidelines-30fba23a |

## Trust

| Rule | How it shows | Official page |
|---|---|---|
| It is clear who wrote it, and the person exists | A doctor in the byline whom the about page doesn't know, or calls invented; a portrait that serves three names | https://developers.google.com/search/docs/fundamentals/creating-helpful-content |
| Nobody promises what can't be true | A balm that "heals" eczema, a cream that replaces the doctor's, a sure profit. For shops, Google Merchant Center suspends accounts for it | https://support.google.com/merchants/answer/6150127 |
| Every cost stands where people decide | A fee for packing, booking or paying that only the terms name; "see the price in the basket" | https://support.google.com/merchants/answer/6324371 |
| The text has been read by somebody | Five or more spelling mistakes on one page, words missing, sentences cut off | https://developers.google.com/search/docs/fundamentals/creating-helpful-content |
| Nobody poses as somebody else's official service | "Official support for …" with a phone number on an unrelated domain. Partners who say so openly are fine | https://developers.google.com/search/docs/essentials/spam-policies |
| Profiles and uploads aren't used by others for advertising | Member pages about casinos, PDF files on free gift cards on a club's site | https://developers.google.com/search/docs/essentials/spam-policies |
| Adult content is marked | A page for adults on a mixed site with neither `<meta name="rating" content="adult">` nor a Rating header. Health, education, art and underwear aren't meant | https://developers.google.com/search/docs/specialty/explicit/guidelines |
| Reviews are neither bought nor invented | A reward for five stars; a voucher for every review that nobody mentions beside them; the same words under several names; staff praising the shop | https://developers.google.com/search/docs/appearance/structured-data/review-snippet |
| Employer ratings come from a site where people can rate employers | A firm that marks up stars about itself as an employer | https://developers.google.com/search/docs/appearance/structured-data/employer-rating |

## Addresses, links, languages

| Rule | How it shows | Official page |
|---|---|---|
| Links after a move name the new address | Menu and text still link to the old domain, which redirects back | https://developers.google.com/search/docs/crawling-indexing/site-move-with-url-changes |
| A link's words say where it leads, also when it stands alone | "here", "this page" in the middle of the main text; four links side by side that read as one | https://developers.google.com/search/docs/crawling-indexing/links-crawlable |
| Addresses hold words, in the language of the readers | `/node/18233`; `/de/our-services/delivery` on a German page | https://developers.google.com/search/docs/crawling-indexing/url-structure |
| Colours and sizes have addresses of their own | A list to choose from changes price and picture, and the address stays the same | https://developers.google.com/search/docs/specialty/ecommerce/designing-a-url-structure-for-ecommerce-sites |
| What must leave the index answers 404 and stays open to Google | `Disallow: /old-shop/` for pages that are gone | https://developers.google.com/search/docs/crawling-indexing/troubleshoot-crawling-errors |
| AdsBot is named by itself | A comment says the site is closed to all, but the rule stands under `User-agent: *`, which AdsBot passes over | https://developers.google.com/crawling/docs/robots-txt/useful-robots-txt-rules |
| Test versions of a page name the original as canonical | `/landing-b` with noindex instead; or a 301 to the test version, where a 302 belongs | https://developers.google.com/search/docs/crawling-indexing/website-testing |

## Pictures, films, notices

| Rule | How it shows | Official page |
|---|---|---|
| The preview picture isn't full of writing or a bare logo | An og:image made of title, author and date in large letters. Only Discover advises against it | https://developers.google.com/search/docs/appearance/google-discover |
| Nothing lies over a video | A coloured box that stays over the player. A play button that goes away on a click is fine | https://developers.google.com/search/docs/appearance/video |
| A notice on a closure stays out of the snippets | "We are closed until 4 May" as the first words of every page, without `data-nosnippet` | https://developers.google.com/search/docs/crawling-indexing/pause-online-business |
| The picture in the markup shows the thing itself | A mood picture, a logo or another product as `image` | https://developers.google.com/search/docs/appearance/structured-data/sd-policies |

## Markup whose sense a script can't judge

| Rule | How it shows | Official page |
|---|---|---|
| Comments aren't answers | "Same question here!" as `suggestedAnswer`: it belongs into `comment` | https://developers.google.com/search/docs/appearance/structured-data/qapage |
| A post's markup holds the person's own words | The text of the reply or of the site as `text` of the question; a machine's post without `digitalSourceType` | https://developers.google.com/search/docs/appearance/structured-data/discussion-forum |
| Counts on a profile are those of this site | Followers elsewhere given as `interactionStatistic` | https://developers.google.com/search/docs/appearance/structured-data/profile-page |
| Sections of a recipe are parts of one dish | "Vegan version" as a `HowToSection` beside the usual one: it needs a recipe of its own | https://developers.google.com/search/docs/appearance/structured-data/recipe |
| A list names everything the page shows, and only that | Five of twelve places in the `ItemList` | https://developers.google.com/search/docs/appearance/structured-data/carousel |
| The type is the narrowest that is true | A dentist as `LocalBusiness`, a firm as `Person`, a service as `Product`, a talk as `Course` | https://developers.google.com/search/docs/appearance/structured-data/sd-policies |
| Banned and strongly regulated goods get no product result | Product markup for weapons, tobacco or drugs: the owner should expect nothing from it | https://developers.google.com/search/docs/appearance/structured-data/product-snippet |
| Every author the page names is in the markup, each on their own | "Words by Ann, tests by Ben", and only Ann in `author` | https://developers.google.com/search/docs/appearance/structured-data/article |
