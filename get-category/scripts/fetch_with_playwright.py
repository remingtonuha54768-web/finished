"""Extract candidate links using Patchright (anti-detection Playwright fork)."""
import argparse
import asyncio
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

# Use Patchright instead of standard Playwright for anti-detection
from patchright.async_api import async_playwright

COMBINE_ROOT = Path(__file__).resolve().parents[2]
if str(COMBINE_ROOT) not in sys.path:
    sys.path.insert(0, str(COMBINE_ROOT))

from patchright_compat import (  # noqa: E402
    browser_launch_args,
    new_context_args,
    random_delay_seconds,
    save_cookie_state,
)


async def extract_candidates(url: str, timeout: int = 30) -> list[dict]:
    async with async_playwright() as p:
        browser = await p.chromium.launch(**browser_launch_args())
        context = await browser.new_context(**new_context_args())
        page = await context.new_page()
        try:
            # Navigate with longer timeout
            await page.goto(url, wait_until="networkidle", timeout=timeout * 1000)
            await asyncio.sleep(random_delay_seconds())
            # Scroll for lazy loading
            await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await asyncio.sleep(1)
            await page.evaluate("window.scrollTo(0, 0)")
            await asyncio.sleep(1)

            # Extract all links
            links = await page.evaluate("""
                () => {
                    const results = [];
                    const links = document.querySelectorAll('a[href]');
                    for (const a of links) {
                        const href = a.getAttribute('href');
                        if (!href || href.startsWith('javascript:') || 
                            href.startsWith('mailto:') || href.startsWith('#') ||
                            href.startsWith('tel:')) continue;
                        const text = (a.textContent || '').trim().replace(/\\s+/g, ' ');
                        if (!text) continue;
                        const loc = a.closest('nav') ? 'nav' : 
                                    a.closest('header') ? 'header' :
                                    a.closest('footer') ? 'footer' :
                                    a.closest('aside') ? 'aside' : 'body';
                        results.push({
                            text: text,
                            url: new URL(href, document.baseURI).href,
                            location: loc
                        });
                    }
                    return results;
                }
            """)
            # Deduplicate
            seen = set()
            unique = []
            for link in links:
                key = (link['text'].strip().lower(), link['url'])
                if key in seen:
                    continue
                seen.add(key)
                unique.append(link)
            await save_cookie_state(context)
            return unique
        finally:
            await browser.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("-o", "--output", default="candidate-links.json")
    parser.add_argument("--timeout", type=int, default=30)
    args = parser.parse_args()

    candidates = asyncio.run(extract_candidates(args.url, args.timeout))
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(candidates, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {len(candidates)} candidate links to {args.output}")


if __name__ == "__main__":
    main()
