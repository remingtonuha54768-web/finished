---
name: category-to-list-pipeline
description: Use when the user wants to identify website category links, crawl article-list links for each matched category, automatically continue into content-detail extraction after pipeline_manifest.json is written, automatically continue into COS asset upload after content_manifest.json is written, and automatically continue into Shanghuiyi article pushing after cos_upload_manifest.json is written, especially when connecting get-category output to web-list-scraper, category-list-content-scraper, category-content-cos-uploader, and category-article-pusher through parallel, resumable per-category subagent crawls.
---

# Category To List Pipeline

Use this skill to run a staged workflow: first get matched category links with `get-category`, then crawl each matched category with `web-list-scraper` by dispatching bounded parallel category subagents. After `pipeline_manifest.json` is written, continue with `category-list-content-scraper` by default to extract 正文内容 and classify 外链/微信 links, unless the user explicitly asks for article-list links only or explicitly says to skip 正文/content extraction. After `content_manifest.json` is written, continue with `category-content-cos-uploader` by default to upload 正文图片/附件 and 外链文件 to Tencent COS, unless the user explicitly says to skip COS upload. After `cos_upload_manifest.json` is written, continue with `category-article-pusher` by default to push the COS-rewritten articles to Shanghuiyi, reusing the pipeline `APP_KEY`, unless the user explicitly says to skip article pushing/publishing.

The main agent coordinates pre-checks, allocates isolated per-category state, dispatches category crawl subagents, and merges their structured results. Run at most four category subagents at the same time.

## Runtime architecture

Use the shared Patchright runtime in `combine/patchright_compat.py` for every browser step in this pipeline.

Configure the runtime with environment variables before running `get-category`, pre-check, or downstream article-list crawls:

| Variable | Purpose |
|---|---|
| `CRAWLER_USE_FREEPROXY=1` | Enable CharlesPikachu/freeproxy proxy collection. |
| `CRAWLER_FREEPROXY_SOURCES` | Comma-separated freeproxy session classes, default `FreeproxylistProxiedSession`. |
| `CRAWLER_FREEPROXY_MAX_PAGES` | Pages to scrape per source, default `1`. |
| `CRAWLER_FREEPROXY_PROTOCOLS` | Optional protocol filter, for example `http,https`. |
| `CRAWLER_FREEPROXY_COUNTRIES` | Optional country-code filter, for example `CN,US`. |
| `CRAWLER_FREEPROXY_ANONYMITY` | Optional anonymity filter, for example `elite,anonymous`. |
| `CRAWLER_PROXY` | Optional explicit proxy, such as `http://host:port` or `socks5://host:port`; overrides freeproxy. |
| `CRAWLER_COOKIE_STATE` | Path for persisted Patchright storage state. Use one file per domain or run. |
| `CRAWLER_DELAY_MIN` / `CRAWLER_DELAY_MAX` | Randomized request-delay bounds in seconds; default `2` to `5`. |
| `CATEGORY_PIPELINE_MAX_CONCURRENCY` | Optional maximum number of concurrent category subagents. Default `4`; cap any higher value at `4`. |

The intended stack is:

`Patchright + CharlesPikachu/freeproxy + randomized browser fingerprint + request frequency control + Cookie persistence`.

Use the local `pyfreeproxy` package from `https://github.com/CharlesPikachu/freeproxy/tree/master`. The runtime calls `BuildProxiedSession({"type": <source>, "max_pages": <N>, "filter_rule": ...}).refreshproxies()`, deduplicates returned proxies, and converts each `.proxy` value to Patchright's context proxy shape: `{"server": "http://host:port"}`.

Persist cookies through `CRAWLER_COOKIE_STATE` when a site needs a stable browsing session. Use one Cookie state file per category crawl. Rotate proxy/fingerprint at category boundaries, and rotate inside a category only when the current context is blocked or network-unreachable. This keeps list pagination coherent while still avoiding a single long-lived crawler identity across the whole run.

## Required inputs

- `targetUrl`: the website URL to analyze for category links.
- `appKey`: required by `get-category` before crawling or matching categories.

If `appKey` is missing, ask for it first and do not start crawling.

## Workflow

1. Run `get-category` for `targetUrl` and `appKey`.
2. Produce `categories.json` and `matched_categories.json`, unless the user provides different paths.
3. Read `matched_categories.json` as the handoff contract. Each item must contain:

```json
{
  "category": "栏目名称",
  "categoryIds": 123,
  "url": "https://example.com/news"
}
```

4. If `matched_categories.json` is empty, stop and report that there are no matched categories to crawl.
5. **Pre-check phase — main agent determines page counts.** For each matched category URL:
   - Use Patchright through `combine/patchright_compat.py` to open the page and read `共 N 页` from the pagination area.
   - Enable freeproxy and Cookie persistence if the site is rate-limited, session-sensitive, or protected by traffic-shaping.
   - If pagination is load-more style or the total page count is not directly available, determine the maximum page count by clicking through or counting loaded items.
   - Record the total page count and articles-per-page count for each category.
   - Record the structural selectors separately from URL observations: list container selector, list item selector, and any observed article URL shape.
   - Treat observed article URL shapes as diagnostic/classification-only. They must not become pre-check selectors, crawler selectors, or candidate filters.
   - When estimating articles-per-page, never use fixed article URL-pattern prefilters such as `/site/content/`, `/news/`, `.html`, numeric IDs, or same-domain-only collection.
   - Do not treat "this site appears to use one stable article URL prefix" as an exception. That reasoning is a red flag, not permission to prefilter.
   - If the rendered article-list DOM structure can be reliably located, use that DOM/list-item structure as the primary extraction and counting method.
   - Determine candidate article items dynamically from the rendered list region, repeated list-item DOM structure, visible title text, DOM position, surrounding metadata, and page context.
   - For each sampled list item, scan all link-like targets before deciding: `<a href>`, `data-url`, `data-href`, `data-link`, `onclick` URLs, and redirect query targets such as `url`, `target`, `redirect`, `to`, or `link`.
   - Use URL shape only as secondary evidence after candidates have been collected; it must not exclude external links, redirected links, file links, WeChat links, or non-standard article URLs.
   - If the pre-check used a fixed URL pattern to count article candidates, the pre-check result is invalid. Rerun the pre-check from rendered DOM/list-item structure before crawling the category.
   - This step is **mandatory**. Do not defer page-count detection to a later category crawl, as window-style pagination can be misread (e.g. only seeing pages 1-7 when 25 pages exist).
6. Allocate one Cookie state file per matched category before crawling. Do not pre-allocate a different proxy for every category unless the current network path is already unhealthy.
7. Crawl matched categories with category subagents, keeping at most four subagents active at once.
   - Use the pre-determined `totalPages` and `perPage`.
   - Iterate `for page in 1..totalPages` by constructing page URLs directly, rather than detecting pagination controls again during the crawl.
   - Persist progress after each page so a network failure can resume from the next unfinished page.
   - Preserve `matched_categories.json` order when assigning stable filenames and manifest entries, even though category crawls complete out of order.
8. Pass the category `url` as the crawl target and the numeric `categoryIds` as upstream category context.
9. Ensure every exported article item includes the same `categoryIds` value.
10. Write each category crawl to a separate output file so categories from the same domain cannot overwrite each other.
11. Collect each category subagent result and write `pipeline_manifest.json` after all category crawls complete or are recorded as failed.
12. Invoke `category-list-content-scraper` with the run directory and `pipeline_manifest.json` immediately after the manifest is written. Only skip this stage when the user explicitly asks for article-list links only or explicitly says to skip 正文/content extraction. That stage reads each `articleListOutput`, skips file/external/WeChat links according to the list-item flags, crawls same-site detail pages, and writes `<栏目名称>正文.json`, `<栏目名称>外链.json`, and `<栏目名称>WechatLink.txt` outputs with at most three category subagents active.
13. Invoke `category-content-cos-uploader` with the run directory and `content_manifest.json` immediately after `content_manifest.json` is written. Only skip this stage when the user explicitly says to skip COS upload. That stage asks for `shid` if missing, processes each category's正文 and外链 JSON, uploads matching files/images to COS, skips videos for stability, replaces URLs in place, and writes `cos_upload_manifest.json` with at most four category subagents active.
14. Invoke `category-article-pusher` with the run directory, `cos_upload_manifest.json`, and the existing pipeline `APP_KEY` immediately after `cos_upload_manifest.json` is written. Only skip this stage when the user explicitly says to skip article pushing/publishing. That stage reads each category's COS-rewritten正文 and外链 JSON, pushes records to `https://www.shanghuiyi.com/open/ai/article/pushArticle`, and writes `article_push_manifest.json` with at most four category subagents active.

## Parallel Category Crawl

Dispatch one subagent per matched category crawl. The main agent may start multiple category subagents concurrently, but must never exceed `min(4, matched category count, CATEGORY_PIPELINE_MAX_CONCURRENCY if set)` active category subagents.

Each category subagent receives exactly one category crawl input and must return exactly one structured category result. Do not give a subagent responsibility for multiple categories unless there are no more than one active category task and the user explicitly asks to batch them.

The main agent must:

1. Complete the mandatory pre-check for every matched category before dispatching crawl subagents.
2. Allocate a unique `cookieState`, `resumeState`, and article output filename for every category before dispatch.
3. Dispatch category subagents in `matched_categories.json` order until the active-subagent limit is reached.
4. Start the next queued category when any active category subagent returns.
5. Preserve original category order in `pipeline_manifest.json` by sorting or indexing results with their pre-dispatch category index.
6. Record subagent failures as failed category results and continue dispatching queued categories unless a permission-failure stop condition is met.

Use a focused subagent prompt:

```markdown
Use `web-list-scraper` to crawl this one category only.

Input:
<category crawl input JSON>

Constraints:
- Use Patchright through `combine/patchright_compat.py`.
- Set `CRAWLER_COOKIE_STATE` to the provided `cookieState`.
- Set `CRAWLER_PROXY` only if `activeProxy` is provided or proxy recovery selects one.
- Use the provided `totalPages` and `perPage`; do not rediscover pagination.
- Persist progress to the provided `resumeState` after every page.
- Add the provided numeric `categoryIds` to every exported article item.
- Add `publishTime` to every exported article item. Use `yyyy-mm-dd hh:mm:ss` when found; use `""` when no reliable publish time can be found.
- Write only this category's article-list JSON under `outputDir`.
- Return only the structured category result JSON.
```

### Pre-check (main agent, mandatory)

Before crawling any category, the main agent must determine the page count for each category URL. This is non-negotiable — deferring page-count detection to the category crawl introduces variability (e.g. misreading window-style pagination that shows 1-7 when the actual total is 25).

Use Patchright to:
1. Navigate to the category URL.
2. Extract the total page count from the `共 N 页` text in the pagination area.
3. Record `totalPages` and `perPage` (articles per page, typically 15 or 20).
4. For load-more pagination: keep triggering "load more" until no new items appear, then compute `totalPages = ceil(totalItems / perPage)`.
5. Store these values for each category entry.

Before starting pre-check, set `CRAWLER_COOKIE_STATE` to a file under the run output directory, for example:

`category-to-list_example.com_20260622_153000/cookies/example.com.json`

If the pre-check or a category crawl hits a network-unreachable condition, enable CharlesPikachu/freeproxy and obtain candidate proxies with `get_distinct_proxies_from_freeproxy(...)` from `combine/patchright_compat.py` when available. Probe candidates against the target domain and continue with the first proxy that can render the expected public page. Keep the selected proxy scoped to the affected category subagent until it becomes unhealthy, then refresh the proxy pool and retry from the saved progress point.

### Proxy Recovery

Do not assign proxies for parallelism. Use direct access first unless the site is already unreachable or the user explicitly requested proxy use.

When direct access or the current proxy fails with network-unreachable symptoms, follow this order:

1. Close the unhealthy browser context and save any completed-page progress.
2. Treat SSL EOF, handshake failures, DNS failures, `ERR_CONNECTION_CLOSED`, `ERR_CONNECTION_REFUSED`, connection resets, repeated read timeouts, HTTP `444`, or repeated empty responses as network-unreachable signals.
3. Set `CRAWLER_USE_FREEPROXY=1` and refresh freeproxy candidates.
4. Probe candidate proxies against the same target domain with a lightweight browser or HTTP check. A proxy is usable only when it reaches the target domain and, for browser checks, renders expected public page signals such as the site title, article-list region, or known navigation text.
5. Set `CRAWLER_PROXY=<usableProxy>` and keep the same category's `CRAWLER_COOKIE_STATE` unless the cookie state appears to cause the block.
6. Resume the current category from the first unfinished page. Do not restart completed pages unless validation later finds a count mismatch.
7. If no usable proxy is found, back off, refresh freeproxy again, and retry within the retry budget. Record the failed page queue and attempted proxy list if the category still cannot complete.

### Category Crawl Input

Each category subagent crawl should use this shape:

```json
{
  "category": "通知公告",
  "categoryIds": 103,
  "url": "https://example.com/news",
  "totalPages": 25,
  "perPage": 15,
  "activeProxy": null,
  "cookieState": "category-to-list_example.com_20260531_173000/cookies/001_通知公告_103.json",
  "concurrency": 1,
  "outputDir": "category-to-list_example.com_20260531_173000",
  "resumeState": "category-to-list_example.com_20260531_173000/progress/001_通知公告_103.json"
}
```

The category crawl must:

- Use `web-list-scraper`.
- **Use Patchright through `combine/patchright_compat.py` for all browser-based crawling.** Do NOT use ordinary Playwright.
- Use `activeProxy` only when direct access is unhealthy. If `activeProxy` is set, configure it with `CRAWLER_PROXY=<activeProxy>` before browser context creation.
- Use the provided `cookieState` by setting `CRAWLER_COOKIE_STATE=<cookieState>` for the whole category crawl.
- Preserve the configured architecture inside the single-category crawl: randomized fingerprint per context, controlled randomized delays, resumable progress, proxy recovery through freeproxy, and Cookie persistence via `CRAWLER_COOKIE_STATE`.
- Crawl only the provided `url`.
- **Use the provided `totalPages` and `perPage` to determine the page range.** Construct page URLs directly as `url?page={N}&per-page={perPage}` for N in `1..totalPages`. Do NOT attempt to detect pagination controls or count page links from the DOM — this value was already determined by the main agent.
- Treat the provided numeric `categoryIds` as upstream category context.
- Add that same `categoryIds` value to every exported article item.
- Extract the publish time for every exported article item and write it as `publishTime` in `yyyy-mm-dd hh:mm:ss` format. If no reliable publish time can be found, write `publishTime: ""`.
- Write the article-list JSON under `outputDir`.
- Persist `resumeState` after every successfully crawled page and after recording any failed page.
- Preserve `web-list-scraper` crawl pacing, browser warm-up, natural scrolling, and validation rules.
- Return only the structured result described below.

Category result must use this shape:

```json
{
  "category": "通知公告",
  "categoryIds": 103,
  "url": "https://example.com/news",
  "status": "success",
  "articleListOutput": "category-to-list_example.com_20260531_173000/通知公告_example.com.json",
  "articleCount": 42,
  "activeProxy": null,
  "attemptedProxies": [],
  "resumeState": "category-to-list_example.com_20260531_173000/progress/001_通知公告_103.json",
  "validated": true,
  "error": null
}
```

For failed category crawls, return `status: "failed"`, `articleListOutput`: `null`, `articleCount`: `0`, `validated`: `false`, and a concise `error`.

For permission failures, the `error` should identify the missing capability, for example:

`Permission denied: PowerShell(Get-Content ...) required to inspect the exported JSON file`

Run pages within a single category crawl sequentially. Category-level parallelism is controlled only by the main agent's subagent limit.

## Article output

Each downstream article-list JSON item must follow the `web-list-scraper` output format and include `categoryIds`:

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

`categoryIds` must come only from the current matched category record. Do not infer or rematch it inside `web-list-scraper`.

## Output organization

Use a stable per-run output directory, for example:

`category-to-list_<domain>_<YYYYMMDD_HHMMSS>/`

Inside the directory, store:

- `categories.json`
- `matched_categories.json`
- `cookies/` with one Cookie state file per category crawl
- `progress/` with one resumable progress file per category crawl
- one article-list JSON file per matched category
- `pipeline_manifest.json`
- default content extraction outputs: `content-progress/`, `content_manifest.json`, and per-category `<栏目名称>正文.json`, `<栏目名称>外链.json`, and `<栏目名称>WechatLink.txt` files from `category-list-content-scraper`
- default COS upload outputs: `cos-upload-state/` and `cos_upload_manifest.json` from `category-content-cos-uploader`
- default article pushing outputs: `article-push-state/` and `article_push_manifest.json` from `category-article-pusher`

Use filenames that include the safe category label and target domain, for example:

`通知公告_example.com.json`

If the category name contains characters that are unsafe for a filename, replace them with `_`.

## Manifest

Write `pipeline_manifest.json` with this structure:

```json
{
  "sourceUrl": "https://example.com",
  "matchedCategoriesPath": "matched_categories.json",
  "categories": [
    {
      "category": "通知公告",
      "categoryIds": 103,
      "url": "https://example.com/news",
      "activeProxy": null,
      "attemptedProxies": [],
      "cookieState": "cookies/001_通知公告_103.json",
      "resumeState": "progress/001_通知公告_103.json",
      "status": "success",
      "articleListOutput": "通知公告_example.com.json",
      "articleCount": 42,
      "validated": true,
      "error": null
    }
  ]
}
```

Build the manifest from category subagent results. Include `activeProxy`, `attemptedProxies`, `cookieState`, and `resumeState` for every category so recovery decisions can be audited. For failed category crawls, set `status` to `failed`, set `articleListOutput` to `null`, set `articleCount` to `0`, set `validated` to `false`, and record a concise `error`.

When writing the manifest, normalize successful `articleListOutput` to a path relative to `outputDir` if the category result returns a path that includes `outputDir`. This keeps the manifest portable inside the run directory.

## Failure handling

- Keep category-subagent concurrency at or below `4`.
- If one category reports a clear blocker after retry/proxy recovery is exhausted, record the failure in the manifest and continue with the next category.
- If one category reports `Permission denied:`, record that category as failed and continue with the next category. At the end, report that the failed category needs additional tool permission before retrying.
- If two consecutive categories fail with the same `Permission denied:` capability, stop the batch early, write the manifest for completed and failed categories so far, and report the missing permission instead of producing repeated failures.
- Preserve `web-list-scraper` validation rules for each category. A category is successful when its exported link count matches the actual article-list count and every exported item includes `publishTime` as either `""` or a normalized timestamp; a clear blocker is a failed category with an `error` in the manifest.
- At the end, report the matched category count, successful crawl count, failed crawl count, and manifest path.
