"""
Pre-check script: visit each matched category URL, extract pagination info.
Uses Patchright through patchright_compat.py
"""
import asyncio
from html.parser import HTMLParser
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

COMBINE_ROOT = Path(__file__).resolve().parents[2]
if str(COMBINE_ROOT) not in sys.path:
    sys.path.insert(0, str(COMBINE_ROOT))

from patchright_compat import browser_launch_args, new_context_args, controlled_sleep, save_cookie_state
from patchright.async_api import async_playwright


SKIP_LOCATION_TAGS = {"nav", "header", "footer", "aside"}
PAGINATION_TEXT = {
    "上一页",
    "下一页",
    "首页",
    "末页",
    "尾页",
    "prev",
    "previous",
    "next",
    "first",
    "last",
}


def normalize_space(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


class ArticleCandidateParser(HTMLParser):
    """Count visible article-list link candidates without URL-pattern filtering."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack: list[tuple[str, dict[str, str]]] = []
        self.count = 0
        self._active_href: str | None = None
        self._active_text: list[str] = []
        self._active_skip_location = False
        self._active_in_pager = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        attr_map = {name.lower(): value or "" for name, value in attrs}
        self.stack.append((tag, attr_map))
        if tag != "a":
            return

        href = attr_map.get("href", "").strip()
        if not href or href.startswith("#"):
            return

        lower_href = href.lower()
        if lower_href.startswith(("javascript:", "mailto:", "tel:", "sms:", "data:")):
            return

        self._active_href = href
        self._active_text = []
        self._active_skip_location = any(item_tag in SKIP_LOCATION_TAGS for item_tag, _ in self.stack)
        self._active_in_pager = self._is_in_pagination_region()

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "a" and self._active_href is not None:
            text = normalize_space("".join(self._active_text))
            if self._is_article_candidate(text):
                self.count += 1
            self._active_href = None
            self._active_text = []
            self._active_skip_location = False
            self._active_in_pager = False

        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break

    def handle_data(self, data: str) -> None:
        if self._active_href is not None:
            self._active_text.append(data)

    def _is_in_pagination_region(self) -> bool:
        for _, attrs in self.stack:
            marker = " ".join(
                value.lower() for key, value in attrs.items() if key in {"class", "id", "aria-label"}
            )
            if any(token in marker for token in ("page", "pager", "pagination", "fenye")):
                return True
        return False

    def _is_article_candidate(self, text: str) -> bool:
        if not text or self._active_skip_location or self._active_in_pager:
            return False
        normalized = text.casefold()
        if normalized in PAGINATION_TEXT or re.fullmatch(r"\d+", normalized):
            return False
        return True


def count_article_candidates_in_html(html: str) -> int:
    """Count visible, non-navigation article candidates without URL pattern matching."""
    parser = ArticleCandidateParser()
    parser.feed(html)
    return parser.count


async def check_pagination(category: dict) -> dict:
    """Visit a category URL and extract pagination info."""
    url = category["url"]
    result = {
        "category": category["category"],
        "categoryIds": category["categoryIds"],
        "url": url,
        "totalPages": 1,
        "perPage": 15,
    }

    domain = urlparse(url).netloc

    async with async_playwright() as p:
        browser = await p.chromium.launch(**browser_launch_args())
        context = await browser.new_context(**new_context_args())
        page = await context.new_page()

        try:
            print(f"  Navigating to {url} ...")
            await page.goto(url, wait_until="networkidle", timeout=30000)
            await asyncio.sleep(2)

            # Try to find pagination text like "共 N 页"
            try:
                pagination_text = await page.text_content(".pagination, .page, .pager, .fenye, #page, .pageNav, .page-box, [class*=page], [class*=pager]")
                if pagination_text:
                    print(f"    Pagination element text: '{pagination_text.strip()[:100]}'")
            except Exception:
                pass

            # Also check for page links / select options
            try:
                page_links = await page.query_selector_all("a[href*='page'], a[href*='Page'], a[aria-label*='page']")
                print(f"    Found {len(page_links)} page links")
            except Exception:
                pass

            # Get full page content to find pagination patterns
            html = await page.content()

            # Look for common pagination patterns
            # Pattern: 共 N 页
            matches = re.findall(r'共\s*(\d+)\s*页', html)
            if matches:
                result["totalPages"] = int(matches[-1])
                print(f"    Found 共 {matches[-1]} 页")

            # Pattern: /page/1,2,3... or ?page=1,2,3...
            page_nums = set()
            for m in re.finditer(r'[?&]page[=/](\d+)', html):
                page_nums.add(int(m.group(1)))
            if page_nums:
                max_page_from_links = max(page_nums)
                if max_page_from_links > result["totalPages"]:
                    result["totalPages"] = max_page_from_links
                print(f"    Found page links up to {max_page_from_links}")

            # Count visible article candidates without URL-pattern prefiltering.
            article_count = count_article_candidates_in_html(html)
            print(f"    Found {article_count} article candidate links on page 1")

            await save_cookie_state(context)

        except Exception as e:
            print(f"    Error: {e}")
        finally:
            await browser.close()

    return result


async def main():
    matched_path = Path("matched_categories.json")
    categories = json.loads(matched_path.read_text(encoding="utf-8"))

    print(f"Pre-checking {len(categories)} categories...\n")
    results = []
    for i, cat in enumerate(categories, 1):
        print(f"[{i}/{len(categories)}] {cat['category']} ({cat['categoryIds']})")
        result = await check_pagination(cat)
        results.append(result)
        print()
        controlled_sleep()

    print("\n=== Pre-check Results ===")
    for r in results:
        print(f"  {r['category']:10s} | totalPages={r['totalPages']} | perPage={r['perPage']} | {r['url']}")

    # Save results
    output_path = Path("precheck_results.json")
    output_path.write_text(
        json.dumps(results, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\nSaved pre-check results to {output_path}")


if __name__ == "__main__":
    asyncio.run(main())
