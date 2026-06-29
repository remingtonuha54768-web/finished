# Output Format And Link Classification

## JSON output

Write a JSON array. Each item must contain these base fields:

- `url`: normalized absolute URL
- `title`: article title text corresponding to the URL
- `publishTime`: article publish time in `yyyy-mm-dd hh:mm:ss` format, or `""` when no reliable publish time can be found
- `isOutLink`: boolean
- `isFileLink`: boolean
- `isWechatLink`: boolean

If a wrapper or pipeline invokes the scraper with a matched category record, every exported item for that crawl must also include that record's numeric `categoryIds`. If the scraper is used directly without upstream category context, omit `categoryIds`.

Example:

```json
[
  {
    "url": "https://example.com/article/123",
    "title": "Example article title",
    "publishTime": "2026-06-27 09:30:00",
    "categoryIds": 123,
    "isOutLink": false,
    "isFileLink": false,
    "isWechatLink": false
  },
  {
    "url": "https://cdn.example.net/report.pdf",
    "title": "Annual report PDF",
    "publishTime": "2026-06-27 10:00:00",
    "categoryIds": 123,
    "isOutLink": true,
    "isFileLink": true,
    "isWechatLink": false
  },
  {
    "url": "https://mp.weixin.qq.com/s/abc123",
    "title": "WeChat article title",
    "publishTime": "",
    "categoryIds": 123,
    "isOutLink": true,
    "isFileLink": false,
    "isWechatLink": true
  }
]
```

## Filename

When upstream category context is available, use:

`<category>_<domain>.json`

Examples:

- `通知公告_example.com.json`
- `政策法规_news.example.com.json`

If no category context is available, use:

`<domain>.json`

Examples:

- `example.com.json`
- `news.example.com.json`

If the category name contains characters that are unsafe for a filename, replace them with `_`.

## URL normalization

Before deduplication and classification:

1. Resolve relative URLs against the current page.
2. Prefer `https` when the resolved page is `https`.
3. Remove obvious duplicate fragments when they do not change the target resource.
4. Keep query parameters when they appear to identify the resource.

## Title extraction

Each output item must include `title`, the article title corresponding to the exported URL.

Use this priority order:

1. Visible text of the primary article-detail link.
2. The nearest title element inside the same article-list item, such as a heading, title span, or equivalent title node.
3. A meaningful `title` attribute from the primary link when visible text is empty or generic.

Normalize titles by trimming leading/trailing whitespace and collapsing repeated internal whitespace. Keep the title tied to the same list item as the URL. Do not open article-detail pages solely to fill or improve titles.

## Publish time extraction

Each output item must include a `publishTime` string field. When a reliable publication time can be found, store the publication time corresponding to the same article-list item as the exported URL. When no reliable publication time can be found after the allowed extraction attempts, set `publishTime` to `""`.

Use this priority order:

1. A `time[datetime]` value, visible date/time text, or date/time attribute inside the same repeated list item as the selected article URL.
2. The nearest date/time element adjacent to the title within the confirmed article-list region, such as `.date`, `.time`, `.publish`, `.pubdate`, or equivalent site-specific metadata.
3. The article detail page's public publish-time metadata only when the list item does not contain a reliable time. Keep the same low-pressure Patchright pacing and do not use detail pages to replace an already reliable list timestamp.

Normalize non-empty `publishTime` values to `yyyy-mm-dd hh:mm:ss`:

- Convert Chinese date formats such as `2026年6月7日 9:30` to `2026-06-07 09:30:00`.
- Convert slash or dot formats such as `2026/06/07` or `2026.06.07` to `2026-06-07 00:00:00`.
- If the source provides only a date, append `00:00:00`.
- If the source omits seconds, append `:00`.
- If the source omits the year but the surrounding page or crawl context clearly provides it, fill the year from that context; otherwise treat the time as unresolved and write `""`.
- Do not use the crawl time, current system time, or file timestamp as a fallback.

The crawl may still succeed when `publishTime` is `""`, as long as the field is present. Use `""` only after checking list-item metadata and, when appropriate, the paced detail-page fallback.

## `isOutLink` rule

Mark `isOutLink` as `true` when the normalized URL host is outside the target site's domain scope.

Examples for target domain `example.com`:

- `https://example.com/a/1` -> `false`
- `https://www.example.com/a/1` -> `false`
- `https://news.example.com/a/1` -> `false`
- `https://other-site.com/a/1` -> `true`

If the site uses a clearly separate content CDN or document host and the link still represents an article-detail destination chosen from the list, mark the value based on host reality rather than guessing intent.

## `isFileLink` rule

Mark `isFileLink` as `true` when the URL clearly points to a file or a download endpoint.

Common file extensions include:

- `.pdf`
- `.doc`
- `.docx`
- `.xls`
- `.xlsx`
- `.csv`
- `.ppt`
- `.pptx`
- `.zip`
- `.rar`
- `.7z`
- `.txt`
- `.rtf`

Also treat URLs as file links when they include strong download cues, such as:

- `/download/`
- `download=`
- `attachment`
- `file=`

When in doubt, prefer a conservative judgment and keep the reasoning consistent across all exported links.

## `isWechatLink` rule

Mark `isWechatLink` as `true` when the normalized URL host is exactly:

- `mp.weixin.qq.com`

Examples:

- `https://mp.weixin.qq.com/s/abc123` -> `true`
- `https://example.com/article/1` -> `false`
- `https://weixin.qq.com/` -> `false`

`isWechatLink` is independent from the other fields. In most cases, a WeChat article URL will also be an external link and not a file link.
