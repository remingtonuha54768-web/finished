---
name: web-list-scraper
description: Analyze and crawl article-list pages from a website when the user asks to scrape a site, a full URL, or a specific path under a site, estimate how many article links will be captured, estimate the maximum page count, and export article links. Use this whenever the user asks things like "为我爬取example.com", "为我爬取http://www.example.xxx/xxx下的所有文章链接", wants article-list links from a site or栏目 path, asks to export all article links under a specific URL path, or wants a site-wide or section-level list-page link export before content scraping.
---

# Web List Scraper

Use this skill when the user wants article-list links from a website rather than full article content.

## Completion Rule (NON-NEGOTIABLE)

**The crawl is ONLY successful when: the number of exported links EQUALS the actual number of article entries visible in the article-list region across all crawled pages.**

If the counts do not match:

1. **Analyze** — Inspect the page structure and diagnose the root cause (see diagnostic checklist below).
2. **Fix** — Adjust the crawling logic based on the diagnosis.
3. **Retry** — Re-crawl with the fixed logic.
4. **Repeat** — Continue the analyze→fix→retry loop until counts match.
5. **Stop** — If after repeated repair attempts the counts still do not match, STOP and report the discrepancy with a structured failure result. Do NOT claim success while counts differ.

Every crawl pass MUST end with an explicit count comparison. The crawl is not done until the numbers agree.

## Phases

This skill is intentionally split into analysis, crawl, and validation phases so the model does not over-crawl the wrong part of the site:

1. Discover the article-list region internally and estimate the pagination range.
2. Crawl the full article list and export links without pausing for user confirmation.
3. Validate that the final exported link count matches the actual article-list count on the crawled pages, and that every exported item includes a `publishTime` field whose value is either `""` or `yyyy-mm-dd hh:mm:ss`.
4. If the counts do not match, inspect the page and fix the crawling logic, then crawl again.

## What this skill should produce

The final deliverable is a JSON file named with the category name and target domain when upstream category context is available:

`<category>_<domain>.json`

If no category context is available, use:

`<domain>.json`

**Success is defined by count validation, not by producing a file.** See [Completion Rule](#completion-rule-non-negotiable) above. A crawl whose exported count does not match the actual article-list count is a failure, regardless of whether a file was written.

Each item in the JSON array must have this base structure:

```json
{
  "url": "https://example.com/article/123",
  "title": "Example article title",
  "publishTime": "2026-06-27 09:30:00",
  "isOutLink": false,
  "isFileLink": false,
  "isWechatLink": false
}
```

When this skill is called with upstream category context, add that category's numeric `categoryIds` to every exported article item:

```json
{
  "url": "https://example.com/article/123",
  "title": "Example article title",
  "publishTime": "2026-06-27 09:30:00",
  "categoryIds": 123,
  "isOutLink": false,
  "isFileLink": false,
  "isWechatLink": false
}
```

When no category context is provided, omit `categoryIds`.

Read [references/output-format.md](./references/output-format.md) before exporting results.

The task is only complete when the exported link count matches the actual article-list count found on the crawled pages and every exported item includes `publishTime` as either `""` or a normalized `yyyy-mm-dd hh:mm:ss` value.

## High-level behavior

- Focus only on article-list pages and article links.
- Ignore navigation, banners, footers, ads, sidebars, tag pages, recommendation modules, and pagination controls.
- Use `patchright` as the sole execution strategy for analysis, crawling, and validation.
- Prefer rendered-page inspection and realistic browsing behavior when the site is dynamic or mildly protected.
- For every website, use low-pressure crawling by default: single-page traversal, no parallel page fetching, and a randomized 2-5 second sleep after every list page attempt.
- When the crawl scope is large or the network is unstable, use resumable progress tracking rather than trying to finish everything in one pass.
- Do not guess when the expected link count or maximum page count is uncertain.
- If the crawl scope is too uncertain to execute reliably, stop and explain the uncertainty instead of pausing for confirmation.
- **After extraction, self-verify the exported link count against the actual article-list count and verify every record contains `publishTime`. This is not optional — the crawl is incomplete until counts match and publish-time fields are present.**
- If the counts do not match, run the diagnostic checklist, identify the root cause, fix the crawling logic, and retry.
- If after 3 repair attempts the counts still do not match, stop and report the structured failure result.
- Do not report completion while there are unfinished pages, unresolved failed pages, or validation mismatches.

## Shared crawler runtime

When code is written or reused from the `combine` toolchain, use `combine/patchright_compat.py` as the single browser-runtime adapter. It centralizes:

- Patchright launch options.
- Randomized browser fingerprinting.
- CharlesPikachu/freeproxy lookup when `CRAWLER_USE_FREEPROXY=1`; configure sources with `CRAWLER_FREEPROXY_SOURCES`, `CRAWLER_FREEPROXY_MAX_PAGES`, and optional protocol/country/anonymity filters.
- Explicit proxy override through `CRAWLER_PROXY`.
- Cookie persistence through `CRAWLER_COOKIE_STATE`.
- Randomized delay bounds through `CRAWLER_DELAY_MIN` and `CRAWLER_DELAY_MAX`.

Use one Cookie state file per target domain or pipeline run. For a multi-page category crawl, keep session state coherent across that category when the site depends on cookies for pagination or anti-automation scoring. Rotate proxy/fingerprint between categories, retry attempts, or clearly blocked contexts.

## Default crawl pacing

Use conservative crawl pacing for every target site, even if the site does not appear protected. **The most common reason for IP/domain-level blocking is excessively fast, predictable crawling.** Do not underestimate the site's detection capability.

Required pacing rules:

- Crawl list pages with concurrency `1`.
- Add a randomized sleep after every list page attempt, including successful pages, failed pages, and pages with no extracted links.
- **Use a default per-page sleep range of `2-5 seconds`** unless the user explicitly asks for a slower range.
- Use **exponential random distribution** for wait times, not uniform random. For example, use an exponential sample capped at [2, 5] seconds — this produces less predictable pauses than a flat distribution. Do NOT use a fixed wait time.
- **Vary the inter-page interaction pattern unpredictably.** Never repeat the exact same click-wait-scroll-extract sequence on consecutive pages. Randomly choose from these behaviors on each page:
  - Wait 2-3 seconds, scroll slowly (3 increments), wait briefly, scroll back up, then extract.
  - Wait 3-5 seconds without any scroll, then extract immediately.
  - Scroll down fast, wait briefly, scroll up, wait 2-3 seconds, then extract.
  - Navigate back to page 1 (or another random early page) and then forward again before extracting.
  - Open an article link (any random one), wait 2-5 seconds simulating reading, close it, wait briefly, then extract the list.
  - Wait 2-5 seconds with no interaction at all, then extract.
- Persist progress before sleeps so the crawl can resume safely if interrupted.
- Do not open article-detail pages when the requested output only needs article-list links (unless using the occasional "simulate reading" behavior above).
- Interleave occasional "warm-up refreshes" during the crawl: every 5-7 pages, re-visit the homepage and perform a fresh warm-up (scroll, wait 2-5s) before resuming list-page traversal.

If the site shows rate-limit or blocking signals, use Patchright, request pacing, and an authorized proxy pool to recover only for content the user is allowed to access:

- Treat `403`, `429`, CAPTCHA/challenge pages, repeated empty list pages, unexpected login redirects, connection resets, or repeated timeouts as blocking signals to diagnose before retrying.
- Use Patchright's built-in anti-detection to evade rate-limiting: rotate browser fingerprints aggressively, switch IP出口 when possible, and vary request patterns to distribute the crawl footprint.
- When facing `403` or `429`, immediately rotate the browser fingerprint and retry rather than backing off. Use fingerprint rotation persistently until the page is accessible.
- When facing CAPTCHA or JS challenge interstitials, wait for Patchright to resolve them naturally. If the challenge does not auto-resolve within 30 seconds, close the context, create a fresh fingerprint, and retry.
- Do not bypass login walls, paywalls, or access controls. Stop and report that credentials or explicit access are required.
- Do not continue indefinitely against hard blocks. Use backoff, proxy rotation when available, and clear failure reporting after the retry budget is exhausted.

### Fingerprint rotation for persistent access

When a page is blocked or protected, first diagnose the blocking type, then use aggressive fingerprint rotation to regain access.

**Blocking diagnostics** — Before rotating, check what type of block occurred:

- **ERR_CONNECTION_CLOSED / ERR_CONNECTION_REFUSED (patchright)** or **HTTP 444 (curl)** — Nginx-level connection dropping. The server is alive but actively rejecting the connection. This indicates IP-level or behavior-level blocking. **Do NOT immediately retry** — apply a backoff cooling period first (see below).
- **HTTP 403 / 429** — Rate limiting or WAF rejection. Proceed with fingerprint rotation immediately.
- **DNS CNAME hijack** — The domain's CNAME record has been rewritten to point to a sinkhole (e.g. `*.ihuiyuan.org.cn`, `*.sinkhole.example`). This is the most severe blocking level. Verify by running `nslookup -type=CNAME <domain>` — if the CNAME points to an unexpected hosted-WAF sink or non-canonical host, the site has permanently blacklisted the source network, not just the current fingerprint. Requires a new egress IP.
- **CAPTCHA / JS challenge interstitial** — Cloudflare Turnstile or similar. Proceed with fingerprint rotation.

**Backoff before rotation** — When the blocking signal is severe (connection close, DNS CNAME hijack, or repeated 403 after 3 rotations):

1. **Close all browser contexts immediately** — Do not reuse anything from the blocked session.
2. **Enter backoff mode**: Wait a randomized duration based on severity:
   - 403/429 after 3 rotations: wait 15-45 minutes.
   - ERR_CONNECTION_CLOSED / HTTP 444: wait 30-120 minutes.
   - DNS CNAME hijack: wait at least 2 hours, and only retry with a new egress IP.
3. After the backoff period, create a fresh browser context with a completely different fingerprint than any previously used fingerprint (new viewport, UA, locale, timezone, device-scale-factor).
4. Perform a full warm-up session on the homepage (see [Warm-up and session establishment](#warm-up-and-session-establishment)), including extended idle time (15-30 seconds) before any navigation.
5. Retry the blocked page.
6. If still blocked, repeat the rotation + backoff cycle. After 3 full cycles with backoff, report the blocking as unresolvable and stop.

**Fingerprint rotation (after backoff or for lighter blocks):**

1. Close the current browser context entirely.
2. Create a fresh browser context with a different randomized viewport, user-agent, locale, and timezone than the blocked context.
3. Perform a new warm-up browsing session on the homepage.
4. Retry the blocked page with the new fingerprint.
5. If the page is still blocked, repeat the rotation — there is no limit on the number of fingerprint rotations. Continue rotating and retrying until the page is accessible.
6. Combine fingerprint rotation with other Patchright evasion techniques: vary the request timing, alter the navigation path, and randomize all browser attributes.

Use fingerprint rotation and proxy rotation to reduce false positives from normal rate limiting. Do not use them to bypass authentication, payment, robots restrictions, or other explicit access controls.

### Context and cookie strategy

Balance context rotation with Cookie persistence. A stable session is often required for pagination, CSRF tokens, location preferences, or anti-automation scoring; a single identity across the whole domain can also become too visible.

Rules:

1. **Within one category crawl, prefer a coherent session** — Use `CRAWLER_COOKIE_STATE` to load/save storage state when pagination or dynamic list APIs depend on cookies.

2. **Fresh context still means fresh fingerprint** — When creating a new context, use randomized viewport, user-agent, device-scale-factor, locale, and timezone from the shared runtime.

3. **Rotate at category boundaries conservatively** — For `category-to-list-pipeline`, use a fresh fingerprint per category, but do not force a new proxy unless direct access or the current proxy is blocked or network-unreachable. Keep Cookie state consistent inside that category unless it causes blocking.

4. **On block signals, discard the unhealthy context** — Close it, wait according to pacing/backoff rules, fetch a fresh proxy from freeproxy if enabled, create a new randomized context, warm up, and retry within the retry budget.

5. **Persist after successful pages** — Save storage state after successful extraction so interrupted crawls can resume with the same session when appropriate.

### Inter-category scheduling

When crawling multiple categories or sections of the same site (e.g. via the `category-to-list-pipeline`), keep category crawls synchronous and start the next category immediately after the current category succeeds or is recorded as failed. Do not add a fixed waiting gap between categories.

Use proxy rotation or backoff cooling only after network-unreachable or blocking signals. When CharlesPikachu/freeproxy is available, use a new egress IP after those signals. Do not rotate proxies merely to parallelize category crawls.

## Primary browser strategy: Patchright

Default to Patchright (a standalone Playwright fork with built-in anti-detection) for article-list analysis, pagination discovery, crawling, and post-crawl validation. Import it as `patchright` and use its built-in stealth capabilities. Treat plain HTTP requests as a secondary helper for simple static pages or for inspecting discovered network responses, not as the main crawl path.

### Browser context configuration

Before opening a browser context for any phase, configure the context to avoid presenting a stable fingerprint that anti-bot systems can track:

- Randomize viewport dimensions within the range 1280-1440px width and 720-900px height, covering the most common desktop resolutions.
- Set the device scale factor to a standard randomly chosen value (1, 1.25, 1.5, or 2).
- Set the locale to match the target site's primary language.
- Set the timezone to a realistic value for the target audience.
- Assign a user-agent string from a widely used modern browser version (Chrome 120-130 or Edge 120-130 on Windows 10/11).
- Configure Accept-Language to match the site language (e.g. `zh-CN,zh;q=0.9,en;q=0.8` for Chinese-language sites, `en-US,en;q=0.9` for English-language sites).
- Avoid reusing the same viewport and user-agent combination across different site crawls or across different sessions for the same site.

These context properties are compatible with Patchright and supplement its built-in evasion rather than conflicting with it. Patchright bakes anti-detection directly into the browser runtime, so no separate stealth plugin is needed.

### Warm-up and session establishment

Before visiting any target list page for analysis, crawling, or validation in a fresh browser context:

1. Open the site's homepage or a top-level landing page. Do not navigate directly to the deep list URL as the first request.
2. Wait 5-15 seconds for the page to fully render, including async analytics scripts and session-establishment requests.
3. Perform natural scrolling interaction (scroll down partially, pause, scroll back up).
4. Navigate to the target list page by interacting with the site's navigation if a clear navigation path exists, or by direct URL navigation as a fallback.

This warm-up establishes session cookies, server-side session state, and a natural Referer header chain. It addresses detection signals that `patchright` alone does not cover.

When continuing the crawl in the same browser context across multiple pages, the warm-up carries forward through the persistent session. Do not repeat the warm-up between every page — only when starting a fresh context.

### Natural browsing behavior simulation

When using the browser strategy, simulate natural human browsing behavior on every page in every phase (analysis, crawling, validation):

1. After the page loads, wait 1-3 seconds for initial rendering to settle.
2. Scroll down the page gradually over 1-2 seconds using small incremental scroll steps rather than an instant jump to the bottom.
3. Pause for 0.5-1.5 seconds after scrolling.
4. Move the mouse cursor in small semi-random increments within the viewport during any idle periods between interactions.
5. Before extracting content, scroll back to the article-list region if needed.

This behavior serves two purposes: it avoids detection by bot-detection scripts that monitor scroll events and mouse interaction, and it triggers lazy-loading of content that would otherwise be missing from the DOM. The scrolling and idle pauses occur within the same time window as the mandatory per-page sleep, not in addition to it.

### CDN and WAF detection

During analysis and crawling, inspect response headers, page content, and DNS resolution for signs of specific CDN or WAF protection, as well as network-level blocking:

- **Cloudflare**: Response headers `cf-ray` or `cf-chl-out`/`cf-chl-prog`; "Checking your browser before accessing" interstitial; Turnstile widget or `challenges.cloudflare.com` script references.
- **Akamai**: Response headers `X-Akamai-*` or `akamai-edge-*`; very large initial HTML with embedded fingerprinting scripts; `bmp.akamaized.net` script references.
- **Incapsula / Imperva**: Response headers `X-Iinfo` or `X-CDN`; "Just a moment..." interstitial with JavaScript challenge; requests to `_Incapsula_Resource`.
- **Sucuri**: Response headers `X-Sucuri-ID` or `X-Sucuri-Cache`; references to `cloudproxy.sucuri.net`.
- **DNS CNAME hijack (advanced WAF sinkholing)**: When Patchright reports `ERR_CONNECTION_CLOSED` or `ERR_CONNECTION_REFUSED` but the domain previously resolved correctly, run `nslookup -type=CNAME <domain>`. If the CNAME resolves to a suspicious or non-canonical hostname (e.g. `*.ihuiyuan.org.cn`, random subdomain chains, or an unexpected sinkhole domain), the site's WAF has blacklisted the source network. HTTP requests returning `444` (Nginx drop) confirm this pattern. This is the strongest blocking signal and requires a new egress IP.
- **HTTP 444 No Response**: Nginx `444` return code means the server intentionally closed the connection without sending any response. This is never a transient error — it indicates IP-level blacklisting. Do NOT retry without either a new egress IP or a backoff cooling period of at least 2 hours.

When a WAF is detected:

1. Verify that Patchright is the active browser strategy and that the target content is public or authorized.
2. Ensure the viewport, user-agent, locale, timezone, and all browser fingerprint attributes are randomized to avoid WAF fingerprinting.
3. If a JS challenge interstitial appears (e.g. Cloudflare 5-second "Checking your browser" shield), wait for Patchright to resolve it naturally. Do not reload or navigate during the challenge.
4. If the challenge does not resolve within 30 seconds, close the context, create a fresh randomized fingerprint, perform a new warm-up, and retry within the retry budget.
5. For interactive CAPTCHA widgets (e.g. Cloudflare Turnstile, reCAPTCHA), stop and report that manual access or explicit authorization is required.
6. WAF detection is a signal to increase Patchright's evasion depth, not a reason to stop.

Record WAF detection in the execution summary so the crawl and validation strategies account for the protection layer.

Use Patchright to:

- open the actual page in a browser context with built-in anti-detection
- wait for client-side rendering to complete
- inspect the rendered DOM rather than relying only on raw HTML
- click numbered pagination, next-page controls, or load-more buttons when needed
- preserve the same browser context across pages so cookies and session state remain consistent
- observe the real network behavior when article lists are loaded through XHR or fetch requests

Use Patchright exclusively. Do not fall back to ordinary Playwright.

Prefer the browser path over direct requests when you see signs such as:

- the page content is injected by JavaScript
- list data appears only after page interaction
- pagination depends on clicking rather than simple URL changes
- the site uses dynamic tokens, short-lived parameters, or request signatures
- direct requests return incomplete, empty, or misleading HTML

When the browser strategy is in use:

- follow the page's natural interaction flow instead of guessing hidden endpoints first
- extract from the rendered DOM when that is the most reliable source
- if useful, inspect the browser's real network responses to understand where list data is coming from
- keep the crawl scoped to the user-requested domain or path even if the page loads auxiliary assets from elsewhere
- keep one browser context for the crawl where practical so normal cookies and session state persist
- verify that cookies and session state survive across pages; do not recycle or close the context mid-crawl
- still apply the default per-page randomized 2-5 second sleep rules

Do not fall back to direct request scraping unless it is clearly sufficient and more reliable for the current target.

Use Patchright, freeproxy, request pacing, and Cookie persistence to make authorized public crawling stable and less brittle. If the site requires login, payment, manual CAPTCHA solving, or another explicit access grant, stop and report the access requirement instead of trying to bypass it.

## Large-crawl and unstable-network strategy

When the target scope is large, the page count is high, or the network is unreliable, do not rely on a single uninterrupted crawl.

Instead:

- persist progress after each page
- keep a retry queue for failed pages
- resume from the last unfinished point instead of restarting from zero

Prefer this strategy when:

- the total page count is high
- the article count is large
- the site is slow or intermittently reachable
- SSL, timeout, or transient network errors appear during the crawl

## Resumable progress tracking

During long crawls, maintain resumable state so the crawl can continue after interruption.

At minimum, track:

- the current page
- the set of normalized links already collected
- the list of failed pages
- which pages are complete and which are still pending
- the current output filename or run timestamp

If the crawl is interrupted, resume from the unfinished pages or failed-page queue instead of restarting the entire job unless the stored state is clearly invalid.

## SSL and network failure handling

If SSL or network-related errors occur, do not immediately treat the crawl as permanently failed.

Use this recovery order:

1. Retry the same page a limited number of times.
2. Increase wait time or timeout if the failure appears transient.
3. Apply a longer randomized backoff before retrying.
4. Prefer `patchright` page access if direct requests are failing.
5. If direct requests return incomplete content but the browser can render the page, trust the rendered browser result.
6. If the current network path is unreachable, enable freeproxy recovery before marking the page failed:
   - Treat SSL EOF, handshake failures, DNS failures, `ERR_CONNECTION_CLOSED`, `ERR_CONNECTION_REFUSED`, connection resets, repeated read timeouts, HTTP `444`, or repeated empty responses as network-unreachable signals.
   - Close the unhealthy browser context and persist completed-page progress.
   - Set `CRAWLER_USE_FREEPROXY=1` and call the shared freeproxy helper from `combine/patchright_compat.py` to collect candidate proxies.
   - Probe candidates against the same target domain. Prefer a lightweight Patchright probe; a proxy is usable only when it reaches the target and renders expected public page signals such as the site title, article-list region, or known navigation text. If only HTTP probing is possible, require more than a proxy-generated error page.
   - Set `CRAWLER_PROXY=<usableProxy>`, create a fresh randomized context, warm up on the homepage, and resume from the first unfinished page.
   - If the proxy later becomes unhealthy, repeat proxy collection and continue from saved progress rather than restarting from page 1.
7. Record the page in a failed-page queue only after retry/backoff/proxy recovery cannot complete it in the current pass.

Examples of recoverable problems include:

- SSL connection errors
- handshake failures
- read timeouts
- connection resets
- intermittent empty or partial responses

Treat these as retryable unless repeated attempts plus freeproxy recovery show the page is consistently unreachable.

## Phase 1: Analyze the site

When the user gives a domain, a full URL, or a section path URL:

1. Perform a warm-up browsing session on the site's homepage first, then navigate to the most likely article-list entry page.
   - If the user gives a full path such as `http://www.example.xxx/xxx`, still warm up on the homepage before navigating to the target path, unless the homepage is inaccessible.
2. Inspect the rendered page structure, not just raw HTML, when dynamic content is present. Apply natural scrolling simulation before inspecting the DOM.
3. Identify the DOM region that consistently contains article-list items.
4. Derive a stable internal rule for the list container or the list items.
5. Separate structural findings from URL observations:
   - Structural findings, such as `ul.six_list` or `ul.six_list > li`, are allowed to drive crawler selectors.
   - URL observations, such as `/site/content/<hash>.html`, are diagnostic/classification-only and must not become crawler selectors or candidate prefilters.
6. Check response headers and page behavior for CDN/WAF signs (Cloudflare, Akamai, Incapsula, Sucuri) and record any detected WAF.
7. Determine the pagination style:
   - query parameter pagination
   - path-based pagination
   - next-page links
   - numbered pagination
   - load-more style pagination
8. Determine the maximum page count using this priority order:
   - first, look for a `next`, `next-page`, `下一页`, or equivalent next-page control and advance through the actual pagination flow to determine where the list truly ends
   - if a real next-page flow is unavailable or unreliable, fall back to numbered pagination, last-page links, or other strong pagination evidence
   - for load-more flows, keep triggering the loading interaction until no new article entries appear
9. Estimate how many article-detail links will be exported if the crawl proceeds.

Use ordinary anti-bot-aware tactics that stay within the user's request and your available tools, such as:

- preferring `patchright` as the first choice for article-list inspection, pagination traversal, crawling, and validation
- preferring a browser-rendered view when content is injected client-side
- checking multiple adjacent pages to verify internal list-detection stability
- preferring actual next-page traversal over static page-count guessing whenever a usable next-page control exists
- comparing DOM patterns rather than relying on one fragile page snapshot

Do not treat the internal list-detection rule as reliable unless it survives that basic cross-check.

Respect the user's scope literally:

- If they ask for the whole site, search for the relevant site-wide article list entry.
- If they ask for a specific section, channel, or path under a domain, keep the crawl limited to that section unless they later broaden it.
- If the supplied URL is already a list page or a section landing page, treat it as the primary crawl scope.

## Maximum page-count rule

Do not treat the maximum page count as a static guess when a real next-page control is available.

Use this priority order:

1. First choice: find a usable `next`, `next-page`, `下一页`, or equivalent control and move through the real pagination flow until the list no longer advances.
2. Second choice: if a next-page control is missing, broken, or misleading, use numbered pagination or a visible last-page link.
3. Third choice: if the site uses load-more behavior, keep loading until no new article entries appear.
4. Final fallback: infer from other strong evidence only when direct traversal is not possible.

When using the first-choice strategy:

- verify that the list actually changes after each next-page action
- track visited pages or page states so loops or repeated pages are detected
- stop when the next-page control disappears, becomes disabled, or no longer changes the list content
- use the number of successfully advanced list pages as the authoritative max-page result

If pagination controls behave inconsistently, prefer observed traversal results over static page labels.

## Phase 1 output: Execution summary

Before crawling, determine the crawl scope with an internal summary in this shape:

```text
站点: <domain>
分页方式: <query/path/next-button/load-more/other>
WAF: <Cloudflare / Akamai / Incapsula / Sucuri / DNS-sinkhole / none detected>
反爬策略: <每页新上下文 / 2-5s指数间隔 / 代理轮换 / 其他>
列表容器选择器: <DOM selector, e.g. ul.six_list, or uncertainty note>
列表项选择器: <DOM selector, e.g. ul.six_list > li, or uncertainty note>
候选入口: <DOM/list-item structure required; URL pattern forbidden>
观察到的URL特征: <diagnostic/classification-only; never a selector or prefilter>
最大页数: <number or uncertainty note>
预计抓取链接数量: <number or uncertainty note>
判断依据: <short rationale>
```

Do not stop to ask the user to confirm these values. Use them to drive the crawl automatically.

If the expected link count or max page count is too uncertain to support reliable crawling, stop and explain the uncertainty.

## Phase 2: Crawl automatically

After the analysis completes:

Before writing or running any crawler script, perform the analysis-to-script gate:

- Use the `列表容器选择器` and `列表项选择器` from Phase 1 as the candidate-entry selectors when they are reliable.
- Do not translate `观察到的URL特征` into selectors such as `a[href*='/site/content/']` or filters such as `url.includes('/site/content/')`.
- If the only available candidate-entry rule is a URL pattern, the analysis is incomplete. Reinspect the rendered DOM and find the list region/list-item structure, or report that the DOM structure is uncertain.

1. Traverse all list pages within the determined page range.
   - Use `patchright` by default for rendered inspection and crawling when the dependency is available.
   - Apply the context and cookie strategy: use randomized fingerprints for new contexts, preserve `CRAWLER_COOKIE_STATE` when session continuity is needed, and rotate context/proxy at category boundaries or after block signals.
   - For each page: warm up when starting a fresh context → navigate to the list page URL → apply natural scrolling → extract → save progress and Cookie state when configured.
   - Persist progress after each page so the crawl can resume if interrupted.
   - Always crawl with concurrency `1` and apply the default randomized 2-5 second sleep after every list page attempt.
2. **Anti-detection monitoring per page** — Before extracting links from each page, check for blocking signals:
   - If Patchright reports `ERR_CONNECTION_CLOSED` or navigation fails with timeout, enter backoff mode (see [Fingerprint rotation for persistent access](#fingerprint-rotation-for-persistent-access)).
   - If the page content contains "Checking your browser", CAPTCHA, or a blank page with no articles where articles are expected, treat it as a WAF challenge and rotate fingerprint.
   - If the DNS was previously working but now fails, check for CNAME hijack: run a DNS lookup and compare with the original resolution. Record the finding.
3. Restrict extraction to anchors inside the internally confirmed article-list region.
4. Extract the article title and publish time that correspond to each exported link.
5. Normalize every extracted link to an absolute URL.
6. Normalize every extracted publish time to `yyyy-mm-dd hh:mm:ss`; if no reliable publish time can be found, set `publishTime` to `""`.
7. Deduplicate links after normalization.
8. If the crawl was started from an upstream category item, copy that item's numeric `categoryIds` into every exported link record.
9. Classify each link as `isOutLink`, `isFileLink`, and `isWechatLink`.
10. Write the JSON file using the required filename pattern.
11. Validate the exported link count against the actual article-list count observed across the crawled pages, and validate that every exported item includes `publishTime`.
12. If the counts do not match, or if any record lacks the `publishTime` field or has a non-empty malformed `publishTime`, analyze the page structure and the crawling logic, fix the issue, and crawl again.
13. Only report completion when the counts match and all exported records include `publishTime` as either `""` or a normalized timestamp.
14. Tell the user where the file was written and how many links were exported.

## Self-validation loop

After each crawl pass:

1. Check whether every intended page in the target range has been completed or recovered from the failed-page queue.
2. Reopen or re-render the crawled list pages for validation using the same `patchright` browser strategy when the dependency is available.
3. Count the actual number of article entries in the internally confirmed article-list region across the validated rendered pages.
4. Count the number of exported links after normalization and deduplication.
5. Confirm every exported record includes `publishTime`; non-empty values must match `yyyy-mm-dd hh:mm:ss`, and unknown values must be `""`.
6. Compare the two totals.

Validation browser rules:

- Prefer Patchright for the full workflow, including the post-crawl validation pass, so the count is based on the same fully rendered browser view used for crawling.
- Use the same target scope, same article-list region rule, and same low-pressure pacing during validation.
- Use Patchright for all article-list analysis, crawling, rendering, and count validation for public or authorized content.
- Use the same freeproxy, fingerprint, pacing, and Cookie persistence strategy during validation so validation sees the same page state as the crawl.
- If Patchright is unavailable or fails, report the failure and stop. Do NOT fall back to ordinary Playwright.
- If Patchright validation repeatedly fails, reinspect the rendered DOM and explain which issue appears before retrying or reporting a blocker.

### Validation context isolation

When performing post-crawl validation, use a fresh browser context with an independent fingerprint to ensure unbiased verification:

1. Close the crawl browser context after the crawl pass completes.
2. Wait 30-90 seconds before starting validation to avoid temporal clustering of the same-page requests.
3. Create a fresh browser context with a different randomized viewport, user-agent, and locale than the crawl session.
4. Perform a warm-up browsing session before visiting validation pages.
5. Apply the same per-page sleep rules and natural scrolling behavior during validation.
6. If the validation context encounters access restrictions, retry with the same pacing/proxy rotation budget as the crawl; stop if credentials, payment, or manual CAPTCHA solving are required.

This validation pass gives an independent view of the site while preserving required Cookie state. If both crawl and validation contexts face blocking, report the blocking signal and the retry/proxy strategy that was attempted.

### Count mismatch: diagnostic checklist

When exported count ≠ actual article-list count, systematically check each of these before retrying:

1. **Wrong list-region detection** — Is the selector matching the correct container? Is it also matching non-article elements (navigation, sidebar, related-content modules)? Re-inspect the rendered DOM and tighten the selector.
2. **Missing or partial pagination coverage** — Did every page in the range actually load? Did any pages return empty or error responses? Check the per-page log.
3. **Wrong anchor inside a list item** — Does each list item contain multiple `<a>` tags? Is the primary article link being picked correctly? Verify by spot-checking a few items.
4. **Over-filtering valid article links** — Are some article URLs being excluded by an overly strict filter? Check if valid articles have non-standard URL patterns.
5. **Under-filtering unrelated links** — Are navigation, footer, or recommendation links leaking into the export? Check a sample of exported URLs.
6. **Duplicate handling errors** — Are distinct article URLs being collapsed incorrectly (e.g. by URL-normalization that strips needed query params)? Or are duplicate URLs NOT being collapsed?
7. **Direct-request scraping vs browser rendering** — Is the DOM different between the crawl and validation passes? If using direct requests, switch to browser rendering.
8. **Load-more / infinite-scroll not exhausted** — Did the crawl click "load more" enough times? Did it scroll far enough to trigger lazy loading?
9. **Missing or malformed publish time** — Is the date/time outside the selected list item, represented by a `time[datetime]` attribute, split across sibling nodes, or present only on the detail page?
10. **SSL or network failures** — Did any pages fail silently during the crawl? Check the failed-page queue.
11. **Dynamic content / A/B testing** — Does the page serve different content on different visits? Compare two validation passes with different fingerprints.

### Count mismatch: fix and retry

After identifying the likely cause from the diagnostic checklist:

1. **Apply the fix** — Adjust the selector, expand the page range, fix the anchor or publish-time selection, correct the filter, or switch strategy.
2. **Re-crawl** — Run the full crawl again with the corrected logic. Do NOT patch the existing export — start fresh so the counts are cleanly comparable.
3. **Re-validate** — Run the exact same count comparison again.
4. **Track attempts** — Record what was tried and what changed. If the same fix was tried before without success, try a different diagnosis.
5. **Escalate** — If 3 repair attempts still leave a count mismatch, report the failure with the structured failure format below. Do NOT keep retrying indefinitely.

### Unresolvable mismatch: failure output

If after repeated diagnosis and repair attempts the counts still do not match, stop and produce this structured result:

```json
{
  "status": "failed",
  "exportedCount": <N>,
  "actualCount": <M>,
  "discrepancy": <N - M>,
  "attempts": <number of repair attempts>,
  "diagnosis": "Brief description of the likely root cause",
  "whatWasTried": ["Fix 1 description", "Fix 2 description", "Fix 3 description"],
  "remainingUncertainty": "Why the discrepancy persists despite attempted fixes",
  "recommendation": "Suggested next step for a human operator"
}
```

Include this result in the final report so the discrepancy is transparent and actionable.

## Extraction rules

Only export links that belong to article-list entries.

Never use URL-shape filters to build the article candidate set. This is a hard rule because fixed URL patterns often miss external articles, redirected articles, file links, WeChat links, and non-standard article URLs.

Violating the letter of this rule violates the workflow, even when the current site appears to make the shortcut safe. Do not justify a URL-pattern prefilter with reasoning such as "all articles on this site use `/site/content/`", "this selector is faster", "the count matches", or "it works for this domain." Those are red flags, not exceptions.

When the article-list DOM structure can be reliably located, use DOM/list-item structure as the primary extraction method. Prefer stable container and repeated-item selectors, then collect link-like targets from each item. Do not broaden to whole-page link scanning or URL-shape filtering while the list region and item structure are available.

Forbidden candidate-collection shortcuts include:

- `a[href*='/site/content/']`
- `a[href*='/news/']`
- `a[href$='.html']`
- requiring numeric IDs in the URL
- same-domain-only candidate collection
- excluding external hosts before candidate selection

If any forbidden shortcut was used to build candidates, the crawl result is invalid. Do not patch the existing JSON. Discard that crawl pass, rebuild the candidate set from DOM/list-item structure, re-export from scratch, and re-run count validation.

Required candidate flow:

1. Identify the rendered article-list region.
2. Identify repeated list-item DOM nodes inside that region.
3. If the list region and repeated list-item structure are stable, extract from those DOM nodes first. Only use broader page-level candidate discovery when the DOM structure cannot be reliably located, and record that uncertainty.
4. For each list item, collect all link-like targets before filtering: `<a href>`, `data-url`, `data-href`, `data-link`, `onclick` URLs, and redirect query targets such as `url`, `target`, `redirect`, `to`, or `link`.
5. Select the primary article destination from that item using visible title text, DOM prominence, surrounding metadata, and page context.
6. Extract the publish time from the same item whenever possible: prefer `time[datetime]`, visible date/time text, or nearby metadata nodes such as `.date`, `.time`, `.publish`, `.pubdate`, or site-specific equivalents.
7. If the list item lacks a reliable publish time, fetch the article detail page with the same low-pressure Patchright strategy and extract public publish-time metadata; do not use detail-page fallback when the list item already contains a reliable timestamp.
8. Normalize the publish time to `yyyy-mm-dd hh:mm:ss`. If only a date is present, append `00:00:00`; if seconds are missing, append `:00`; if the year is absent, fill it only from clear page context. If no reliable publish time remains, write `publishTime: ""`.
9. Use URL shape only as secondary evidence after candidates have been collected. URL shape must never be the entry condition for the candidate set.

Before claiming completion, perform this anti-shortcut self-check:

- Confirm no selector or script used fixed article URL patterns such as `/site/content/`, `/news/`, `.html`, numeric IDs, or same-domain-only collection to build candidates.
- Confirm DOM/list-item extraction was used whenever the article-list region and repeated item structure were reliably identifiable.
- Confirm every repeated list item was scanned for all link-like targets, not only the first `<a>`.
- Confirm publish times were extracted from the same repeated list items or from paced detail-page fallback only when list metadata was absent.
- Confirm every exported record includes `publishTime`; non-empty values match `yyyy-mm-dd hh:mm:ss`, empty values are `""`, and no value is invented from crawl time or filesystem timestamp.
- Confirm external links, redirected links, file links, and WeChat links were kept as candidates before classification.
- Spot-check a few non-standard or external-looking entries when present.
- State the candidate-construction method in the final report. It must say that candidates were built from the rendered list-item DOM structure, not URL patterns. If this statement cannot honestly be made, the crawl is not complete.

Do not export:

- site navigation links
- home or section landing links
- breadcrumb links
- previous or next page controls
- page number links
- recommendation or related-content modules outside the confirmed list region
- login, share, print, search, or attachment controls unless they are the article link itself

If a list item contains multiple links, prefer the primary article-detail link.

For each exported link, include the corresponding article title and publish time:

- Add a `title` string field to every output item.
- Add a `publishTime` string field to every output item. Use `yyyy-mm-dd hh:mm:ss` when a reliable publish time is found; use `""` when it is not.
- If upstream category context provides `categoryIds`, add the same numeric `categoryIds` value to every output item from that category crawl.
- Prefer the visible text of the primary article-detail link.
- If the primary link text is empty or generic, use the nearest title element inside the same article-list item, such as a heading, title span, or title attribute.
- Normalize title whitespace by trimming leading/trailing whitespace and collapsing repeated internal whitespace.
- Keep the title and publish time tied to the same list item as the exported URL.
- Prefer publish time from `time[datetime]`, visible date/time text, or nearby list-item metadata. Normalize Chinese, slash, and dot date formats; use `00:00:00` when only a date is present.
- If publish time is absent from the list item, inspect the article detail page for public publish-time metadata using the same Patchright pacing. If no reliable value is found, set `publishTime` to `""`. Do not invent a value from crawl time, current time, or filesystem timestamps.
- Do not open article-detail pages solely to fill or improve titles.

## Classification rules

Follow the exact rules in [references/output-format.md](./references/output-format.md).

In short:

- `isOutLink` is `true` when the link host falls outside the target site's domain scope.
- `isFileLink` is `true` when the link points to a downloadable document or archive, or clearly behaves like a file download URL.
- `isWechatLink` is `true` when the normalized URL host is exactly `mp.weixin.qq.com`.

## Filename rule

When upstream category context is available, use the safe category name plus the target domain:

`通知公告_example.com.json`

If no category context is available, use the target domain:

`example.com.json`

If the user provides a subdomain, keep that subdomain in the filename unless the user asks otherwise.

If the category name contains characters that are unsafe for a filename, replace them with `_`.

## Ambiguity and obstacle handling

- If there is no clear article-list page, stop and explain what you found.
- If the site requires login or paid access, stop and explain that credentials or explicit access are required.
- If the site presents CAPTCHA, JS challenges, or WAF protections, apply the configured retry, pacing, Cookie, and proxy-rotation strategy for public/authorized content only.
- If direct requests are incomplete, blocked, or inconsistent with the rendered page, use Patchright-first crawling rather than persisting with brittle request-only extraction.
- If SSL or network errors interrupt the crawl, switch into retry-and-resume mode rather than treating the first failure as final.
- **If the target domain's DNS resolution changes during the crawl** (e.g. previously working URL starts returning `ERR_CONNECTION_CLOSED`), perform a DNS CNAME check immediately. If the CNAME has been rewritten to a sinkhole (such as `*.ihuiyuan.org.cn` or a random subdomain chain), this is a WAF sinkhole attack. Record the CNAME change, enter backoff mode, and do NOT continue retrying without a new egress IP and at least 2 hours of cooling.
- If the server returns HTTP `444` (Nginx connection drop), treat this as IP-level blacklisting. Do not retry. Record the failure, apply backoff (2+ hours), and only retry with a new egress IP and complete fingerprint rotation.
- If pagination is ambiguous, do not invent a maximum page count. Present the uncertainty in the execution summary.
- If the expected link count is ambiguous, do not invent a confident total. Present the uncertainty in the execution summary.
- If multiple candidate list regions exist, show the best candidate first and briefly mention the ambiguity.
- **If repeated repair attempts still leave a count mismatch** — stop, report the structured failure result (see [Unresolvable mismatch](#unresolvable-mismatch-failure-output) above), explain what was tried and what likely caused the mismatch. Do NOT keep retrying silently.
- If repeated retries still leave unfinished pages, report exactly which pages or ranges remain incomplete and what pacing/proxy/Cookie strategy was tried.

## Examples

### Example 1

User:

`为我爬取example.com`

Expected behavior:

- estimate how many article links will likely be exported
- estimate max pages
- proceed to crawl automatically
- validate counts before reporting completion

### Example 2

User:

`帮我分析 https://news.example.com/list/1.html 预计会抓到多少条文章链接和最大页数，然后直接导出全部链接`

Expected behavior:

- analyze that list page directly
- verify pagination pattern
- proceed without a confirmation pause
- validate counts before finishing

### Example 3

User:

`为我爬取 http://www.example.xxx/xxx 下的所有文章链接`

Expected behavior:

- treat the provided path as the crawl scope
- identify article-list pages within that section only
- estimate the expected link count and max pages
- export automatically within that scope

### Example 4

User:

`爬完后自己验证一下，抓到的链接数量要和网页文章列表里的实际文章数量一致，不一致就检查并修复后重爬`

Expected behavior:

- perform the crawl
- compare exported link count with actual article-list count
- if mismatched, diagnose and retry
- only finish when the counts match or a clear blocking reason remains

### Example 5

User:

`如果内容太多就分批爬，网络不好或者 SSL 报错就断点续爬和重试，没爬完不要结束`

Expected behavior:

- crawl all list pages with concurrency `1` and randomized 2-5 second sleeps
- persist progress after each page so the crawl can resume if interrupted
- retry SSL or transient network failures
- resume unfinished pages instead of restarting blindly
- only finish when all target pages are complete and the final counts validate
