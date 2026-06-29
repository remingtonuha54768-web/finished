import importlib.util
import json
import unittest
from pathlib import Path


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "push_category_articles.py"


def load_module():
    spec = importlib.util.spec_from_file_location("push_category_articles", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PushCategoryArticlesTests(unittest.TestCase):
    def setUp(self):
        self.module = load_module()

    def test_builds_content_payload_with_thumb_and_publish_time(self):
        payload = self.module.build_content_payload(
            {
                "id": "abc123",
                "title": "Example title",
                "publish_date": "2026-06-28",
                "content": '<p>hello</p><img alt="x" src="https://cdn.example/a.jpg">',
            },
            "112169",
        )

        self.assertEqual(payload["title"], "Example title")
        self.assertEqual(payload["content"], '<p>hello</p><img alt="x" src="https://cdn.example/a.jpg">')
        self.assertEqual(payload["categoryIds"], ["112169"])
        self.assertEqual(payload["oldHtmlId"], "abc123")
        self.assertEqual(payload["publishTime"], "2026-06-28 00:00:00")
        self.assertEqual(payload["thumbImg"], "https://cdn.example/a.jpg")

    def test_builds_outer_link_payload_from_remote_url(self):
        payload = self.module.build_outer_link_payload(
            {
                "title": "Download file",
                "publishTime": "2026-06-28 09:30:00",
                "remoteUrl": "https://files.example/report.pdf",
                "openOuterLink": True,
                "categoryIds": [999],
            },
            "112169",
        )

        self.assertEqual(payload["title"], "Download file")
        self.assertEqual(payload["categoryIds"], ["112169"])
        self.assertEqual(payload["publishTime"], "2026-06-28 09:30:00")
        self.assertTrue(payload["openOuterLink"])
        self.assertEqual(payload["remoteUrl"], "https://files.example/report.pdf")

    def test_push_files_writes_summary_and_uses_app_key(self):
        tmp_path = Path.cwd() / ".test-tmp" / "category-article-pusher"
        tmp_path.mkdir(parents=True, exist_ok=True)
        content_path = tmp_path / "content.json"
        outer_path = tmp_path / "outer.json"
        summary_path = tmp_path / "summary.json"
        content_path.write_text(
            json.dumps(
                [
                    {
                        "id": "abc123",
                        "title": "Content article",
                        "publish_date": "2026-06-28",
                        "content": "<p>body</p>",
                    }
                ],
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        outer_path.write_text(
            json.dumps(
                [
                    {
                        "title": "Outer article",
                        "publishTime": "2026-06-27 08:00:00",
                        "remoteUrl": "https://example.com/doc.pdf",
                    }
                ],
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        calls = []

        def fake_post(url, params, headers, json, timeout):
            calls.append(
                {
                    "url": url,
                    "params": params,
                    "headers": headers,
                    "json": json,
                    "timeout": timeout,
                }
            )
            return {"errno": 0, "data": f"id-{len(calls)}"}

        summary = self.module.push_files(
            content_path=content_path,
            outer_link_path=outer_path,
            category_ids="112169",
            app_key="test-app-key",
            summary_json=summary_path,
            post_json=fake_post,
            delay=0,
        )

        self.assertEqual(summary["status"], "success")
        self.assertEqual(summary["successCount"], 2)
        self.assertEqual(summary["failedCount"], 0)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0]["params"], {"appKey": "test-app-key"})
        self.assertEqual(calls[1]["json"]["remoteUrl"], "https://example.com/doc.pdf")
        persisted = json.loads(summary_path.read_text(encoding="utf-8"))
        self.assertEqual(persisted["categoryIds"], "112169")
        self.assertEqual(persisted["results"][0]["articleId"], "id-1")


if __name__ == "__main__":
    unittest.main()
