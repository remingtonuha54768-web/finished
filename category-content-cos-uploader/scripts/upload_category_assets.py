import argparse
import json
import mimetypes
import os
import re
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse

import requests


IMAGE_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg", ".ico", ".tif", ".tiff",
}
FILE_EXTENSIONS = {
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".wps", ".et",
    ".csv", ".txt", ".zip", ".rar", ".7z",
}
UPLOAD_EXTENSIONS = IMAGE_EXTENSIONS | FILE_EXTENSIONS
COS_PREFIX = "https://pcweb.shanghuiyidisk.com/shy/"
HTML_URL_RE = re.compile(
    r"""(?P<attr>\b(?:src|data-src|href)\s*=\s*)(?P<quote>["'])(?P<url>[^"']+)(?P=quote)""",
    re.IGNORECASE,
)


def read_cos_config(config_path):
    config = {}
    with open(config_path, "r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line or ":" not in line:
                continue
            key, value = line.split(":", 1)
            value = value.strip()
            while value and (value[0] in "'\"" or value[-1] in "'\","):
                if value[0] in "'\"":
                    value = value[1:]
                if value and value[-1] in "'\",":
                    value = value[:-1]
            config[key.strip()] = value.strip()
    required = ["Region", "SecretId", "SecretKey", "prodBucket"]
    missing = [key for key in required if not config.get(key)]
    if missing:
        raise ValueError(f"Missing COS config keys: {', '.join(missing)}")
    return config


def load_json_array(path):
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, list):
        raise ValueError(f"{path} must contain a JSON array")
    return data


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def is_skippable_url(url):
    stripped = (url or "").strip()
    lowered = stripped.lower()
    return (
        not stripped
        or stripped.startswith("#")
        or lowered.startswith(("javascript:", "mailto:", "tel:", "data:"))
        or stripped.startswith(COS_PREFIX)
    )


def extension_from_url(url):
    parsed = urlparse(url)
    path = unquote(parsed.path)
    suffix = Path(path).suffix.lower()
    return suffix


def is_content_upload_candidate(url):
    return not is_skippable_url(url) and extension_from_url(url) in UPLOAD_EXTENSIONS


def is_outer_file_candidate(url):
    return not is_skippable_url(url) and extension_from_url(url) in FILE_EXTENSIONS


def normalize_url(url, base_url=None):
    if url.startswith("//"):
        return f"https:{url}"
    parsed = urlparse(url)
    if parsed.scheme in {"http", "https"}:
        return url
    if base_url:
        return urljoin(base_url, url)
    return None


def safe_filename(url, content_type=None):
    parsed = urlparse(url)
    filename = os.path.basename(unquote(parsed.path)).strip()
    if not filename:
        guessed = mimetypes.guess_extension((content_type or "").split(";", 1)[0].strip())
        filename = f"download{guessed or '.bin'}"
    filename = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", filename)
    return filename or "download.bin"


def unique_key(shid, filename, used_keys):
    stem = Path(filename).stem or "download"
    suffix = Path(filename).suffix
    key = f"shy/{shid}/spider/upload/{filename}"
    index = 1
    while key in used_keys:
        key = f"shy/{shid}/spider/upload/{stem}_{index}{suffix}"
        index += 1
    used_keys.add(key)
    return key


class AssetUploader:
    def __init__(self, client, bucket, shid, timeout):
        self.client = client
        self.bucket = bucket
        self.shid = shid
        self.timeout = timeout
        self.cache = {}
        self.used_keys = set()

    def upload(self, original_url, base_url=None):
        full_url = normalize_url(original_url, base_url)
        if not full_url:
            raise ValueError(f"Cannot normalize relative URL without base: {original_url}")
        if full_url in self.cache:
            return self.cache[full_url]

        response = requests.get(full_url, timeout=self.timeout)
        response.raise_for_status()

        filename = safe_filename(full_url, response.headers.get("content-type"))
        key = unique_key(self.shid, filename, self.used_keys)
        self.client.put_object(
            Bucket=self.bucket,
            Body=response.content,
            Key=key,
            StorageClass="STANDARD",
        )
        cos_url = f"https://pcweb.shanghuiyidisk.com/{key}"
        self.cache[full_url] = cos_url
        return cos_url


def process_content_records(records, uploader, summary):
    changed = False
    for index, record in enumerate(records):
        content = record.get("content")
        if not isinstance(content, str):
            continue
        base_url = record.get("url") if isinstance(record.get("url"), str) else None
        replacements = {}

        for match in HTML_URL_RE.finditer(content):
            original_url = match.group("url")
            if not is_content_upload_candidate(original_url):
                summary["skippedCount"] += 1
                continue
            try:
                cos_url = uploader.upload(original_url, base_url)
                replacements[original_url] = cos_url
                summary["mappings"].append({
                    "source": "content",
                    "recordIndex": index,
                    "originalUrl": original_url,
                    "cosUrl": cos_url,
                })
            except Exception as exc:
                summary["failures"].append({
                    "source": "content",
                    "recordIndex": index,
                    "originalUrl": original_url,
                    "error": str(exc),
                })

        if replacements:
            for original_url, cos_url in replacements.items():
                content = content.replace(original_url, cos_url)
            record["content"] = content
            summary["replacedCount"] += len(replacements)
            changed = True

    return changed


def process_outer_links(records, uploader, summary, base_url=None):
    changed = False
    for index, record in enumerate(records):
        remote_url = record.get("remoteUrl")
        if not isinstance(remote_url, str) or not is_outer_file_candidate(remote_url):
            summary["skippedCount"] += 1
            continue
        try:
            cos_url = uploader.upload(remote_url, base_url)
            record["remoteUrl"] = cos_url
            summary["replacedCount"] += 1
            summary["mappings"].append({
                "source": "outerLink",
                "recordIndex": index,
                "originalUrl": remote_url,
                "cosUrl": cos_url,
            })
            changed = True
        except Exception as exc:
            summary["failures"].append({
                "source": "outerLink",
                "recordIndex": index,
                "originalUrl": remote_url,
                "error": str(exc),
            })
    return changed


def build_client(config):
    from qcloud_cos import CosConfig, CosS3Client

    cos_config = CosConfig(
        Region=config["Region"],
        SecretId=config["SecretId"],
        SecretKey=config["SecretKey"],
    )
    return CosS3Client(cos_config)


def parse_args():
    parser = argparse.ArgumentParser(description="Upload category content and outer-link assets to Tencent COS.")
    parser.add_argument("--content-json", help="Per-category content JSON file to update in place.")
    parser.add_argument("--outer-link-json", help="Per-category outer-link JSON file to update in place.")
    parser.add_argument(
        "--cos-config",
        default=str(Path(__file__).with_name("cosConfig.config")),
        help="COS config file containing Region, SecretId, SecretKey, prodBucket. Defaults to cosConfig.config beside this script.",
    )
    parser.add_argument("--shid", required=True, help="商会 ID used in COS object keys.")
    parser.add_argument("--summary-json", required=True, help="Path to write upload summary JSON.")
    parser.add_argument("--outer-base-url", help="Optional base URL for root-relative outer links.")
    parser.add_argument("--timeout", type=int, default=30, help="Download timeout in seconds.")
    parser.add_argument("--dry-run", action="store_true", help="Detect candidates without downloading, uploading, or writing input JSON.")
    return parser.parse_args()


def main():
    args = parse_args()
    if not args.content_json and not args.outer_link_json:
        raise SystemExit("At least one of --content-json or --outer-link-json is required.")

    summary = {
        "status": "success",
        "contentPath": args.content_json,
        "outerLinkPath": args.outer_link_json,
        "uploadedCount": 0,
        "replacedCount": 0,
        "dryRunCandidateCount": 0,
        "skippedCount": 0,
        "failedCount": 0,
        "mappings": [],
        "failures": [],
        "error": None,
    }

    try:
        content_records = load_json_array(args.content_json) if args.content_json and Path(args.content_json).exists() else None
        outer_records = load_json_array(args.outer_link_json) if args.outer_link_json and Path(args.outer_link_json).exists() else None

        if args.dry_run:
            uploader = None
        else:
            config = read_cos_config(args.cos_config)
            client = build_client(config)
            uploader = AssetUploader(client, config["prodBucket"], args.shid, args.timeout)

        content_changed = False
        outer_changed = False
        if content_records is not None:
            if args.dry_run:
                summary["dryRunCandidateCount"] += count_content_candidates(content_records)
            else:
                content_changed = process_content_records(content_records, uploader, summary)
        if outer_records is not None:
            if args.dry_run:
                summary["dryRunCandidateCount"] += count_outer_candidates(outer_records)
            else:
                outer_changed = process_outer_links(outer_records, uploader, summary, args.outer_base_url)

        summary["uploadedCount"] = len({item["cosUrl"] for item in summary["mappings"]})
        summary["failedCount"] = len(summary["failures"])
        if summary["failedCount"]:
            summary["status"] = "partial"

        if content_changed and content_records is not None:
            save_json(args.content_json, content_records)
            load_json_array(args.content_json)
        if outer_changed and outer_records is not None:
            save_json(args.outer_link_json, outer_records)
            load_json_array(args.outer_link_json)
    except Exception as exc:
        summary["status"] = "failed"
        summary["error"] = str(exc)
    finally:
        summary_path = Path(args.summary_json)
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        save_json(summary_path, summary)

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if summary["status"] == "failed":
        raise SystemExit(1)


def count_content_candidates(records):
    count = 0
    for record in records:
        content = record.get("content")
        if not isinstance(content, str):
            continue
        for match in HTML_URL_RE.finditer(content):
            if is_content_upload_candidate(match.group("url")):
                count += 1
    return count


def count_outer_candidates(records):
    return sum(1 for record in records if is_outer_file_candidate(record.get("remoteUrl", "")))


if __name__ == "__main__":
    main()
