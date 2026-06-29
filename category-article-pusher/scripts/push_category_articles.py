#!/usr/bin/env python3
import argparse
import json
import re
import time
from pathlib import Path


API_URL = "https://www.shanghuiyi.com/open/ai/article/pushArticle"


def load_json_array(path):
    if not path:
        return []
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError(f"{path} must contain a JSON array")
    return data


def extract_thumb_img(content):
    if not content:
        return ""
    match = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', content, re.IGNORECASE)
    return match.group(1) if match else ""


def normalize_publish_time(value):
    if not value:
        return ""
    value = str(value).strip()
    if not value:
        return ""
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return f"{value} 00:00:00"
    return value


def normalize_category_ids(category_ids):
    if isinstance(category_ids, list):
        return [str(item) for item in category_ids]
    return [str(category_ids)]


def build_content_payload(article, category_ids):
    body = {
        "title": article.get("title", ""),
        "content": article.get("content", ""),
        "categoryIds": normalize_category_ids(category_ids),
        "oldHtmlId": article.get("id"),
        "publishTime": normalize_publish_time(article.get("publish_date") or article.get("publishTime")),
        "thumbImg": extract_thumb_img(article.get("content", "")),
    }
    return body


def build_outer_link_payload(article, category_ids):
    remote_url = article.get("remoteUrl") or article.get("url") or ""
    return {
        "title": article.get("title", ""),
        "categoryIds": normalize_category_ids(category_ids),
        "publishTime": normalize_publish_time(article.get("publishTime") or article.get("publish_date")),
        "openOuterLink": True,
        "remoteUrl": remote_url,
    }


def default_post_json(url, params, headers, json, timeout):
    import requests

    response = requests.post(url, params=params, headers=headers, json=json, timeout=timeout)
    response.raise_for_status()
    return response.json()


def push_records(records, source, category_ids, app_key, api_url, post_json, delay):
    results = []
    headers = {"Content-Type": "application/json"}
    for index, record in enumerate(records):
        payload = (
            build_content_payload(record, category_ids)
            if source == "content"
            else build_outer_link_payload(record, category_ids)
        )
        result = {
            "source": source,
            "index": index,
            "title": payload.get("title", ""),
            "success": False,
            "articleId": None,
            "error": None,
        }
        try:
            response = post_json(
                api_url,
                params={"appKey": app_key},
                headers=headers,
                json=payload,
                timeout=30,
            )
            if response.get("errno") == 0:
                result["success"] = True
                result["articleId"] = response.get("data")
            else:
                result["error"] = response
        except Exception as exc:
            result["error"] = str(exc)
        results.append(result)
        if delay and index < len(records) - 1:
            time.sleep(delay)
    return results


def slice_records(records, start, count):
    if start < 0:
        raise ValueError("--start must be >= 0")
    if count is None:
        return records[start:]
    if count < 0:
        raise ValueError("--count must be >= 0")
    return records[start : start + count]


def push_files(
    content_path=None,
    outer_link_path=None,
    category_ids=None,
    app_key=None,
    summary_json=None,
    api_url=API_URL,
    post_json=default_post_json,
    delay=1.0,
    start=0,
    count=None,
):
    if not app_key:
        raise ValueError("app_key is required")
    if category_ids is None:
        raise ValueError("category_ids is required")

    content_records = slice_records(load_json_array(content_path), start, count)
    outer_records = slice_records(load_json_array(outer_link_path), start, count)
    results = []
    results.extend(push_records(content_records, "content", category_ids, app_key, api_url, post_json, delay))
    results.extend(push_records(outer_records, "outerLink", category_ids, app_key, api_url, post_json, delay))

    success_count = sum(1 for item in results if item["success"])
    failed_count = len(results) - success_count
    status = "success" if failed_count == 0 else ("failed" if success_count == 0 and results else "partial")
    summary = {
        "status": status,
        "categoryIds": str(category_ids),
        "contentPath": str(content_path) if content_path else None,
        "outerLinkPath": str(outer_link_path) if outer_link_path else None,
        "sourceCount": len(results),
        "successCount": success_count,
        "failedCount": failed_count,
        "results": results,
    }

    if summary_json:
        summary_path = Path(summary_json)
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def parse_args():
    parser = argparse.ArgumentParser(description="Push category content and outer-link articles to Shanghuiyi")
    parser.add_argument("--content-json", default=None)
    parser.add_argument("--outer-link-json", default=None)
    parser.add_argument("--category-ids", required=True)
    parser.add_argument("--app-key", required=True)
    parser.add_argument("--summary-json", required=True)
    parser.add_argument("--api-url", default=API_URL)
    parser.add_argument("--delay", type=float, default=1.0)
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--count", type=int, default=None)
    return parser.parse_args()


def main():
    args = parse_args()
    summary = push_files(
        content_path=args.content_json,
        outer_link_path=args.outer_link_json,
        category_ids=args.category_ids,
        app_key=args.app_key,
        summary_json=args.summary_json,
        api_url=args.api_url,
        delay=args.delay,
        start=args.start,
        count=args.count,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["status"] in {"success", "partial"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
