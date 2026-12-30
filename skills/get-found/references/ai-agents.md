# AI agents that act: agent-friendly pages, ChatGPT business profile, feeds, MCP (`agent-ready`)

Verified 2026-12-29 (sources `google-ai-optimization`, `agent-friendly-sites`, `webmcp`, `openai-webmcp`, `openai-commerce`, `openai-product-feeds`, `openai-accept-payments`, `chatgpt-business`, `google-ucp`, `google-ucp-guide`, `google-business-agent`, `google-merchant-listing`, `mcp-intro`, `claude-connector-submit`). This area changes monthly: refresh the rules before advising on steps 4–6.

For sites where a visitor **does** something: buys, books, signs up, asks for a quote. Google calls it relevant "if you have extra time", so finish crawlability, AI-readable pages and titles first. The docs don't present any of it as a way to rank higher; it decides whether an assistant can finish the job on the site.

## Contents
- Order of work
- 1 Let agents in · 2 Agent-friendly pages · 3 True prices and availability · 4 Claim the business · 5 Feeds and checkout programs · 6 MCP and WebMCP

## Order of work
Steps 1–4 fit almost every shop, clinic, restaurant or SaaS. Step 5 is for shops selling products. Step 6 is a development project: propose it only when the owner has an API or booking system and a reason.

## 1. Let agents in
CDN/WAF rules for Google-Agent, ChatGPT's browser and Claude-Agent: ai-visibility.md §CDN. Test the whole journey, not only the homepage: search, cart, booking, form, checkout. ChatGPT Wallet pays through the site's normal checkout with no integration, but bot and fraud rules can make those purchases fail: ask the risk provider whether it reads the `User-Signals` header (OpenAI is rolling it out).

## 2. Agent-friendly pages
Agents read a page three ways: a screenshot, the HTML, and the accessibility tree (what a screen reader gets). From Chrome's guidance (web.dev):
- Real `<button>` and `<a>` for anything clickable; if that's impossible, `role` and `tabindex`.
- Every input has a `<label for="…">`.
- No transparent overlays over buttons; controls visible and larger than 8 square pixels; `cursor: pointer` on clickable things.
- Stable layout: the Add to cart / Book button in the same place on every page, no late shifts (same work as CLS in `page-experience`).
- *Practice*: prices, opening hours, stock and policies as text in the HTML; guest checkout or booking without a forced account; error messages in words next to the field.
**Check**: Chrome DevTools → Accessibility tree on the main journey: does every control have a role and a name that says what it does? Then ask an assistant with a browser to go as far as the last step before paying or sending, and note where it gets stuck. Never let a test place a real order or booking.

## 3. True prices and availability
- The visible page, the markup and any feed must agree.
- Shops: `Product` + `Offer` markup with `price`, `priceCurrency`, `availability` (plus shipping and returns). Put it in the **initial HTML**: Google says markup added by JavaScript makes Shopping crawls less frequent and less reliable, which matters for price and stock.
- Services: publish a price or a "from" price, what's included, and how to book. An agent can't quote "contact us".
- After a price or stock change: update page, markup and feed together, then `sync`.

## 4. Claim the business (the owner does this)
- **ChatGPT**: openai.com/business/businesses-in-chatgpt → *Claim your business* → Business Hub. The owner can correct key details, set guidelines for the Business Agent that answers customers, and see how often ChatGPT mentions the business and in which topics (use it in the monthly report). Shopify stores can connect directly. The page doesn't state countries or cost: check both with the owner before relying on it. It needs an account and an identity check, so the owner may decide against it: record the reason.
- **Google**: Business Profile (offsite.md), Merchant Center for shops. Google's own *Business Agent* chat in Search can be customised by US shops with a claimed brand profile and at least 50 approved free listings; a simpler version runs in the US, Canada, Australia and India.

## 5. Feeds and checkout programs (shops)
| Program | What it does | Who can use it (2026-12) |
|---|---|---|
| Google Merchant Center free listings | Products in Search, Images, Lens, YouTube, Gemini and the Shopping tab | Start here; check the owner's country in Merchant Center |
| ChatGPT product feed | Products, prices and stock for ChatGPT's product answers; upload, hosted URL or SFTP in Business Hub | After claiming the business and verifying identity |
| Google UCP checkout (Universal Commerce Protocol) | "Buy" inside AI Mode and Gemini; the shop stays the seller | Selected merchants: US rolling out, Australia and Canada to follow; lodging and food have a waitlist |
A feed doesn't guarantee being shown. Tell the owner when their country or business type isn't covered yet instead of starting the integration.

## 6. MCP and WebMCP (optional, for developers)
- **MCP server**: connects an assistant to the business's data and actions through an API, without a web page (check free slots, look up an order). To be found by users it has to be submitted: as a *plugin* for ChatGPT, as a *connector* for Claude. Both have a review against published criteria.
- **WebMCP**: the open web page itself offers tools to the browser's agent (JavaScript, or annotations on an ordinary HTML form). A proposed standard, still changing: Chrome opened an origin trial (a time-limited test) with version 149 and has announced its intent to ship; ChatGPT's desktop browser supports it as *site tools*. Check the `webmcp` source for today's status before proposing it. Add it only on top of a page that works without it.
- **When it's worth it**: the product already has an API, customers would ask an assistant to do the task, and somebody will maintain it. A brochure site or blog needs neither. Publishing an MCP server doesn't make pages rank or get cited.
- **Safety**: start with read-only tools; require sign-in for personal data; ask the person to confirm purchases, bookings, messages and deletions; validate every input on the server; never put instructions to the model in tool descriptions beyond what the tool does.

Record: `state.py mark agent-ready --status pass|warn --evidence "<date>: DevTools tree ok on booking flow; ChatGPT business claimed (or: owner declined, <reason>); feed n/a; MCP not needed"`.
