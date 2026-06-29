---
name: category-article-pusher
description: Use after category-content-cos-uploader has produced cos_upload_manifest.json, when Codex needs to push COS-rewritten category content JSON and outer-link JSON records to https://www.shanghuiyi.com/open/ai/article/pushArticle, reusing the category-to-list-pipeline APP_KEY when available or asking for APP_KEY when used standalone, with one bounded-parallel subagent per category.
---

# Category Article Pusher

Use this skill as the article-publish stage after `category-content-cos-uploader`.

The main agent reads `cos_upload_manifest.json`, resolves each category's正文 and外链 JSON files, obtains `APP_KEY`, dispatches one subagent per category with at most four active subagents, and merges per-category summaries into `article_push_manifest.json`.

This stage performs real production pushes by default. Do not run the script against the production API for validation unless the user explicitly asks to publish.

## Required Inputs

```json
{
  "runDir": "category-to-list_example.com_20260622_153000",
  "cosUploadManifestPath": "category-to-list_example.com_20260622_153000/cos_upload_manifest.json",
  "appKey": "<APP_KEY from category-to-list-pipeline>"
}
```

- `runDir` defaults to the directory containing `cos_upload_manifest.json`.
- `appKey` is required. Reuse the `APP_KEY` captured when `category-to-list-pipeline` was started. If the skill is used standalone and `appKey` is missing, ask the user for `APP_KEY` before dispatching subagents.
- `cosUploadManifestPath` defaults to `runDir/cos_upload_manifest.json`.

## Main-Agent Workflow

1. Read `cos_upload_manifest.json`.
2. Keep category entries with `contentPath` or `outerLinkPath`. `status: "success"` and `status: "partial"` are both eligible because COS upload partial failures may still leave valid article records.
3. Resolve `contentPath`, `outerLinkPath`, and `summaryPath` relative to `runDir`.
4. Obtain `APP_KEY`. If this skill is invoked from `category-to-list-pipeline`, reuse the pipeline APP_KEY. If invoked standalone and APP_KEY is absent, ask for it and stop until provided.
5. Create `article-push-state/` under `runDir`.
6. Dispatch one subagent per category, preserving manifest order and keeping at most four active subagents.
7. Merge subagent summaries into `article_push_manifest.json` in `runDir`.
8. Report processed category count, skipped category count, pushed success count, failed count, category failures, and `article_push_manifest.json`.

Use this focused subagent prompt:

```markdown
Use `category-article-pusher` to push this one category only.

Input:
<category article push input JSON>

Constraints:
- Read only the provided content JSON and outer-link JSON.
- Use `category-article-pusher/scripts/push_category_articles.py`.
- This is a real production push to Shanghuiyi. Do not use dry-run behavior.
- Use the provided `appKey` as the `appKey` query parameter.
- Use the provided `categoryIds` from `cos_upload_manifest.json`; do not infer or rematch category IDs from records.
- For content JSON, push every record as a normal article.
- For outer-link JSON, push every record with `openOuterLink: true` and `remoteUrl`.
- Process records sequentially within the category.
- Write the provided per-category summary JSON.
- Return only the structured category result JSON.
```

## Category Input

Each category subagent receives:

```json
{
  "category": "通知公告",
  "categoryIds": 103,
  "contentPath": "category-to-list_example.com_20260622_153000/通知公告正文.json",
  "outerLinkPath": "category-to-list_example.com_20260622_153000/通知公告外链.json",
  "outputDir": "category-to-list_example.com_20260622_153000",
  "summaryPath": "category-to-list_example.com_20260622_153000/article-push-state/103_summary.json",
  "appKey": "<APP_KEY>"
}
```

Run:

```bash
python category-article-pusher/scripts/push_category_articles.py \
  --content-json "<contentPath>" \
  --outer-link-json "<outerLinkPath>" \
  --category-ids "<categoryIds>" \
  --app-key "<APP_KEY>" \
  --summary-json "<summaryPath>" \
  --delay 1
```

If one of the category files is missing, still run the script with the file that exists. The script accepts `--content-json` and `--outer-link-json` independently.

## Payload Mapping

For正文/content records, push:

```json
{
  "title": "文章标题",
  "content": "<div>...</div>",
  "categoryIds": ["103"],
  "oldHtmlId": "source-id",
  "publishTime": "2026-06-28 00:00:00",
  "thumbImg": "https://first-image.example/a.jpg"
}
```

Rules:

- `title` comes from `record.title`.
- `content` comes from `record.content`.
- `categoryIds` is always an array containing the manifest category ID as a string.
- `oldHtmlId` comes from `record.id`.
- `publishTime` comes from `record.publish_date` or `record.publishTime`; date-only values become `yyyy-mm-dd 00:00:00`.
- `thumbImg` is the first `<img src="...">` in `content`, or `""`.

For外链 records, push:

```json
{
  "title": "文件下载",
  "categoryIds": ["103"],
  "publishTime": "2026-06-28 09:30:00",
  "openOuterLink": true,
  "remoteUrl": "https://example.com/file.pdf"
}
```

Rules:

- `remoteUrl` comes from `record.remoteUrl`; fall back to `record.url` only if needed.
- Always set `openOuterLink: true`.
- Always use the manifest `categoryIds`, even if the record has a different `categoryIds` field.

## Output Contract

The script writes a per-category summary:

```json
{
  "status": "success",
  "categoryIds": "103",
  "contentPath": "通知公告正文.json",
  "outerLinkPath": "通知公告外链.json",
  "sourceCount": 42,
  "successCount": 42,
  "failedCount": 0,
  "results": [
    {
      "source": "content",
      "index": 0,
      "title": "文章标题",
      "success": true,
      "articleId": "123456",
      "error": null
    }
  ]
}
```

Return category result:

```json
{
  "category": "通知公告",
  "categoryIds": 103,
  "status": "success",
  "contentPath": "通知公告正文.json",
  "outerLinkPath": "通知公告外链.json",
  "summaryPath": "article-push-state/103_summary.json",
  "sourceCount": 42,
  "successCount": 42,
  "failedCount": 0,
  "error": null
}
```

Set `status: "partial"` when some records fail and some succeed. Set `status: "failed"` when all attempted records fail or a category-level error prevents pushing. Keep accurate partial counts and preserve the script summary for retry/audit.

## Validation

Before returning:

- Confirm every changed summary JSON parses.
- Confirm every request used `params: {"appKey": APP_KEY}`.
- Confirm every payload used the manifest `categoryIds`.
- Confirm content pushes include `title`, `content`, `categoryIds`, `oldHtmlId`, `publishTime`, and `thumbImg`.
- Confirm outer-link pushes include `title`, `categoryIds`, `publishTime`, `openOuterLink: true`, and `remoteUrl`.
- Confirm failures are recorded in the summary and do not stop later records in the same category.
