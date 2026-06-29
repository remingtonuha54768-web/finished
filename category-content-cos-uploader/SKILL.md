---
name: category-content-cos-uploader
description: Use by default immediately after category-list-content-scraper has produced content_manifest.json and per-category content/outer-link JSON files, when Codex needs to upload file and image URLs from category-to-list outputs to Tencent Cloud COS, replace remoteUrl and HTML content links with COS URLs, skip video assets for pipeline stability, write cos_upload_manifest.json, then immediately continue to category-article-pusher by default.
---

# Category Content COS Uploader

Use this skill as the default COS asset-upload stage immediately after `category-list-content-scraper` writes `content_manifest.json`.

The main agent reads `content_manifest.json`, asks the user for `shid` if it was not provided, resolves each successful category's正文 and外链 files, and dispatches one subagent per category with at most four active subagents. Each subagent runs the bundled script for exactly one category and returns a structured result. After `cos_upload_manifest.json` is written, immediately invoke `category-article-pusher` by default unless the user explicitly says to skip article pushing/publishing.

## Required Inputs

```json
{
  "runDir": "category-to-list_example.com_20260622_153000",
  "contentManifestPath": "category-to-list_example.com_20260622_153000/content_manifest.json",
  "shid": "929",
  "cosConfigPath": "category-content-cos-uploader/scripts/cosConfig.config"
}
```

- `runDir` defaults to the directory containing `content_manifest.json`.
- `cosConfigPath` defaults to `cosConfig.config` in the same directory as `scripts/upload_category_assets.py`.
- `shid` is required. If absent, ask the user for it before dispatching subagents.

## Main-Agent Workflow

1. Read `content_manifest.json`.
2. Keep only category entries with `status: "success"`.
3. Resolve each category's `contentOutput` and `outerLinkOutput` relative to `runDir`.
4. Ask for `shid` if it is missing. Do not infer it from sample scripts.
5. Confirm the Tencent COS config file exists. It must contain `Region`, `SecretId`, `SecretKey`, and `prodBucket`.
6. Dispatch one subagent per category, preserving manifest order and keeping at most four active.
7. Merge subagent summaries into `cos_upload_manifest.json` in `runDir`.
8. Invoke `category-article-pusher` immediately with `runDir`, `cos_upload_manifest.json`, and the current pipeline `APP_KEY`. If this skill is used standalone and APP_KEY is not available, ask the user for APP_KEY before invoking `category-article-pusher`.
9. Report processed category count, skipped category count, uploaded count, replaced count, failed URL count, failures, `cos_upload_manifest.json`, and the downstream `article_push_manifest.json` when article pushing runs.

Use this focused subagent prompt:

```markdown
Use `category-content-cos-uploader` to process this one category only.

Input:
<category COS upload input JSON>

Constraints:
- Read only the provided content JSON and outer-link JSON.
- Use `category-content-cos-uploader/scripts/upload_category_assets.py`.
- Upload only URLs that match image/file features and are not already COS URLs.
- For outer-link JSON, replace `remoteUrl` when it matches file features.
- For content JSON, scan each record's `content` HTML for image/file links, upload them, and replace the original links inside `content`.
- Preserve all other JSON fields and record order.
- Return only the structured category result JSON.
```

## Category Input

Each subagent receives:

```json
{
  "category": "通知公告",
  "categoryIds": 103,
  "contentPath": "category-to-list_example.com_20260622_153000/通知公告正文.json",
  "outerLinkPath": "category-to-list_example.com_20260622_153000/通知公告外链.json",
  "outputDir": "category-to-list_example.com_20260622_153000",
  "cosConfigPath": "category-content-cos-uploader/scripts/cosConfig.config",
  "shid": "929"
}
```

Run:

```bash
python category-content-cos-uploader/scripts/upload_category_assets.py \
  --content-json "<contentPath>" \
  --outer-link-json "<outerLinkPath>" \
  --shid "<shid>" \
  --summary-json "<outputDir>/cos-upload-state/<categoryIds>_summary.json"
```

If `cosConfigPath` is provided and differs from the default, add `--cos-config "<cosConfigPath>"`. If one of the category files is missing, still run the script with the file that exists. The script accepts either file independently.

## URL Rules

Treat a URL as an upload candidate only when it is HTTP(S), protocol-relative, root-relative, or document-relative and has a recognized suffix.

Image suffixes:

`.jpg`, `.jpeg`, `.png`, `.gif`, `.webp`, `.bmp`, `.svg`, `.ico`, `.tif`, `.tiff`

File suffixes:

`.pdf`, `.doc`, `.docx`, `.xls`, `.xlsx`, `.ppt`, `.pptx`, `.wps`, `.et`, `.csv`, `.txt`, `.zip`, `.rar`, `.7z`

Video assets are intentionally out of scope for pipeline stability. Do not upload or replace video links such as `.mp4`, `.m4v`, `.mov`, or `.webm`; leave the original link unchanged and count it as skipped/non-candidate.

Skip:

- `javascript:`, `mailto:`, `tel:`, empty, and fragment-only links.
- URLs already under `https://pcweb.shanghuiyidisk.com/shy/`.
- URLs without a recognized suffix, even if they are external pages.
- Video URLs, including `.mp4`, because large video downloads/uploads can destabilize the category pipeline.

Normalize relative links against the article `url` for正文 records. For outer-link records, use `remoteUrl` as-is unless it is root-relative; root-relative outer links require a usable category/source base URL and should otherwise be recorded as failed, not guessed.

## Output Contract

The script updates JSON files in place and writes a summary:

```json
{
  "status": "success",
  "contentPath": "通知公告正文.json",
  "outerLinkPath": "通知公告外链.json",
  "uploadedCount": 12,
  "replacedCount": 18,
  "dryRunCandidateCount": 0,
  "skippedCount": 5,
  "failedCount": 0,
  "mappings": [
    {
      "source": "content",
      "recordIndex": 0,
      "originalUrl": "https://example.com/a.pdf",
      "cosUrl": "https://pcweb.shanghuiyidisk.com/shy/929/spider/upload/a.pdf"
    }
  ],
  "failures": []
}
```

For a category-level failure, return `status: "failed"` with accurate partial counts and a concise `error`.

## Validation

Before returning:

- Confirm each changed JSON file still parses.
- Confirm replacements are only applied to recognized image/file URLs and never to video URLs.
- Confirm every successful mapping uses the `https://pcweb.shanghuiyidisk.com/shy/{shid}/spider/upload/` prefix.
- Confirm failed downloads/uploads are recorded in the summary and do not delete the original URL.
- Spot-check one changed正文 record when content replacements occurred.
