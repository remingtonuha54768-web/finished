---
name: category-list-content-scraper
description: Use after category-to-list-pipeline or web-list-scraper has exported per-category article-list JSON files and a pipeline_manifest.json, when Codex needs to read those list files, skip file/external/WeChat links as configured, crawl same-site article detail pages for preserved HTML content, export per-category content JSON, outer-link JSON, and WeChat text files through bounded parallel category subagents, then hand off by default to category-content-cos-uploader after writing content_manifest.json.
---

# Category List Content Scraper

Use this skill as the content-detail stage after `web-list-scraper` has finished inside `category-to-list-pipeline`.

The main agent reads `pipeline_manifest.json`, finds each successful category's `articleListOutput`, and dispatches one subagent per category with at most three active category subagents. Each category subagent processes exactly one article-list file and writes that category's outputs.

## Runtime

Use the same browser and network configuration as `web-list-scraper`:

- Use Patchright through the shared `patchright_compat.py` runtime whenever browser rendering is needed.
- Honor `CRAWLER_COOKIE_STATE`, `CRAWLER_PROXY`, `CRAWLER_USE_FREEPROXY`, `CRAWLER_DELAY_MIN`, and `CRAWLER_DELAY_MAX`.
- Reuse the category's `cookieState` from `pipeline_manifest.json` when present.
- Crawl detail pages sequentially inside one category. Parallelism is only category-level and is capped at `3`.
- Preserve low-pressure pacing, randomized waits, warm-up behavior, fingerprint rotation, proxy recovery, and resumable progress patterns from `web-list-scraper`.

## Inputs

Required input:

```json
{
  "runDir": "category-to-list_example.com_20260622_153000",
  "manifestPath": "category-to-list_example.com_20260622_153000/pipeline_manifest.json"
}
```

The manifest category entries must contain `category`, `categoryIds`, `articleListOutput`, and preferably `cookieState`, `activeProxy`, `status`, and `validated`.

Only process categories whose manifest status is `success` and whose `articleListOutput` exists. Record skipped or missing categories in the final report.

## Main-Agent Workflow

1. Read `pipeline_manifest.json`.
2. Resolve each successful category's `articleListOutput` relative to the run directory.
3. Allocate per-category output paths:
   - `<栏目名称>正文.json`
   - `<栏目名称>外链.json`
   - `<栏目名称>WechatLink.txt`
   - `content-progress/<序号>_<栏目名称>_<categoryIds>.json`
4. Dispatch one category subagent per article-list file, preserving manifest order and keeping no more than three active at once.
5. Pass the category's `cookieState` and `activeProxy` to the subagent when present.
6. Merge category subagent results into `content_manifest.json` in the run directory.
7. Invoke `category-content-cos-uploader` with the run directory and `content_manifest.json` immediately after the manifest is written, unless the user explicitly says to skip COS upload.
8. Report processed category count, skipped category count, content item count, outer/file link count, WeChat link count, failures, and `content_manifest.json`.

Use this focused subagent prompt:

```markdown
Use `category-list-content-scraper` to process this one category only.

Input:
<category content crawl input JSON>

Constraints:
- Read only the provided article-list JSON.
- Use Patchright through `patchright_compat.py` for same-site detail pages.
- Set `CRAWLER_COOKIE_STATE` to the provided cookieState when present.
- Set `CRAWLER_PROXY` only when activeProxy is provided or proxy recovery selects one.
- Process records sequentially and persist progress after every record.
- Do not crawl file links, non-WeChat external links, or WeChat links.
- Calibrate the article body selector from the first 1-3 crawlable detail pages in this category, then prefer that selector for later pages in the same category.
- Preserve article body HTML tags by exporting the selected content container's HTML.
- Return only the structured category result JSON.
```

## Category Input

Each category subagent receives:

```json
{
  "category": "通知公告",
  "categoryIds": 103,
  "articleListPath": "category-to-list_example.com_20260622_153000/通知公告_example.com.json",
  "outputDir": "category-to-list_example.com_20260622_153000",
  "cookieState": "category-to-list_example.com_20260622_153000/cookies/001_通知公告_103.json",
  "activeProxy": null,
  "progressState": "category-to-list_example.com_20260622_153000/content-progress/001_通知公告_103.json"
}
```

## Per-Record Rules

Read the article-list JSON array. Each item is expected to follow `web-list-scraper` output:

```json
{
  "url": "https://example.com/article/123",
  "title": "Example title",
  "publishTime": "2026-05-25 00:00:00",
  "categoryIds": 103,
  "isOutLink": false,
  "isFileLink": false,
  "isWechatLink": false
}
```

Process each record with this decision order:

1. If `isWechatLink` is `true`, do not crawl it. Append its URL to `<栏目名称>WechatLink.txt`, one URL per line.
2. Else if `isFileLink` is `true`, do not crawl it. Add it to `<栏目名称>外链.json`.
3. Else if `isOutLink` is `true`, do not crawl it. Add it to `<栏目名称>外链.json`.
4. Else crawl the detail page and add the extracted article body record to `<栏目名称>正文.json`.

For outer/file link records, export this shape:

```json
{
  "title": "XXXXXXX",
  "categoryIds": [53123],
  "publishTime": "2026-05-25 00:00:00",
  "openOuterLink": true,
  "remoteUrl": "https://xxx/xxxx/xxxx"
}
```

Use the source item's `title`, `publishTime`, and `url`. Always output `categoryIds` as an array, even when the source value is a single number.

## Detail-Page Extraction

For records where `isFileLink`, `isOutLink`, and `isWechatLink` are all `false`:

1. Before bulk extraction for a category, choose the first 1-3 crawlable same-site detail records as selector-calibration samples. Skip file, external, and WeChat records.
2. Open each sample URL with Patchright using the same pacing and Cookie strategy as `web-list-scraper`.
3. Dynamically identify and validate the article body container on each sample page. Prefer the most content-dense main/article node near the title and publish time, such as `article`, `main`, `.content`, `.article-content`, `.info-content`, `#Content`, or site-specific equivalents found by inspection.
4. Select a primary category-level body selector only after it validates across the available samples. A selector is valid when it extracts the actual article body, preserves meaningful HTML, and excludes navigation, list pages, sidebars, recommendations, and footer content.
5. Persist the selected primary selector and sample evidence in the category progress state so retries use the same category-level decision.
6. For later detail pages in the same category, try the primary selector first.
7. If the primary selector fails for a page, produces empty/too-short content, selects non-body content, or misses the visible article body, dynamically re-locate the body container for that page. Export the page with the fallback selector, record the fallback selector and URL in progress/result metadata, and continue. If the fallback works repeatedly for later pages, the subagent may promote it to the category's primary selector after validating it on at least two pages.
8. Do not use one selector globally across all categories unless each category independently validates it through its own 1-3 sample calibration. Do not use a hard-coded selector blindly across sites or categories.
9. Export the selected container's HTML, preserving inner tags, tables, paragraphs, links, images, and line breaks. Use `outerHTML` when the container itself identifies the body; use `innerHTML` only when the wrapper is not meaningful.
10. If the source `publishTime` is empty, try to extract a publish date/time from the detail page. Check `time[datetime]`, visible metadata near the title, labels such as `发布时间`, `发布日期`, `来源`, and meta tags including `article:published_time`, `pubdate`, `date`, and `publishdate`.
11. Normalize `publish_date` to `yyyy-mm-dd` when possible. If only a full timestamp is found, keep the date part. If no reliable value is found, use `""`.
12. Extract `id` from the URL's last path segment after removing query, fragment, and the final file suffix. For `http://www.jsdzxh.cn/news/2789.cshtml`, `id` is `2789`.

Export detail records to `<栏目名称>正文.json` with this shape:

```json
{
  "id": "2789",
  "title": "关于发布2项团体标准的公告",
  "url": "http://www.jsdzxh.cn/news/2789.cshtml",
  "publish_date": "2026-05-12",
  "content": "<div class=\"info-content padding-top-20\" id=\"Content\">...</div>"
}
```

## Validation

Before a category subagent returns:

- Confirm every source item was classified into exactly one destination: content JSON, outer-link JSON, WeChat txt, or failed-record list.
- Confirm no WeChat, file, or external non-WeChat URL was crawled.
- Confirm the category's primary body selector was calibrated from 1-3 crawlable sample pages, or record why fewer samples were available.
- Confirm any page-level fallback selectors were recorded with their URLs and reasons.
- Confirm every content record has `id`, `title`, `url`, `publish_date`, and `content`.
- Confirm `content` contains preserved HTML tags from the selected body container.
- Spot-check at least one extracted article page when the category has content records.
- Persist progress so a retry can resume from the first unfinished source item.

Category result shape:

```json
{
  "category": "通知公告",
  "categoryIds": 103,
  "status": "success",
  "contentOutput": "通知公告正文.json",
  "outerLinkOutput": "通知公告外链.json",
  "wechatLinkOutput": "通知公告WechatLink.txt",
  "sourceCount": 42,
  "contentCount": 40,
  "outerLinkCount": 1,
  "wechatLinkCount": 1,
  "failedCount": 0,
  "primaryContentSelector": "#Content",
  "fallbackSelectors": [
    {
      "url": "https://example.com/article/alternate.html",
      "selector": ".article-body",
      "reason": "primary selector returned empty content"
    }
  ],
  "progressState": "content-progress/001_通知公告_103.json",
  "error": null
}
```

If a category cannot finish, return `status: "failed"`, include any partial outputs that were safely written, set accurate counts, and write a concise `error`.
