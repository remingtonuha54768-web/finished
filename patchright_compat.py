"""
Shared Patchright browser runtime for the combine toolchain.

Provides:
- Randomized browser fingerprint (viewport, user-agent, locale, timezone, DSF)
- CharlesPikachu/freeproxy integration via CRAWLER_USE_FREEPROXY
- Explicit proxy override via CRAWLER_PROXY
- Cookie persistence via CRAWLER_COOKIE_STATE
- Randomized request delay via CRAWLER_DELAY_MIN / CRAWLER_DELAY_MAX
"""

import os
import random
import time
from typing import Any

# ---------------------------------------------------------------------------
# Configuration defaults
# ---------------------------------------------------------------------------

_DELAY_MIN = float(os.environ.get("CRAWLER_DELAY_MIN", "2"))
_DELAY_MAX = float(os.environ.get("CRAWLER_DELAY_MAX", "5"))
_VIEWPORT_WIDTH_RANGE = (1280, 1440)
_VIEWPORT_HEIGHT_RANGE = (720, 900)
_DEVICE_SCALE_FACTORS = (1, 1.25, 1.5, 2)
_CHROME_VERSION_RANGE = (120, 130)


def random_delay_seconds() -> float:
    """Return a random delay between CRAWLER_DELAY_MIN and CRAWLER_DELAY_MAX."""
    return random.uniform(_DELAY_MIN, _DELAY_MAX)


def controlled_sleep() -> None:
    """Sleep for a random duration within the configured bounds."""
    time.sleep(random_delay_seconds())


def _random_viewport() -> dict[str, int]:
    return {
        "width": random.randint(*_VIEWPORT_WIDTH_RANGE),
        "height": random.randint(*_VIEWPORT_HEIGHT_RANGE),
    }


def _random_user_agent() -> str:
    major = random.randint(*_CHROME_VERSION_RANGE)
    return (
        f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        f"AppleWebKit/537.36 (KHTML, like Gecko) "
        f"Chrome/{major}.0.0.0 Safari/537.36"
    )


def _random_dsf() -> float:
    return random.choice(_DEVICE_SCALE_FACTORS)


# ---------------------------------------------------------------------------
# Browser launch args
# ---------------------------------------------------------------------------


def browser_launch_args() -> dict[str, Any]:
    """Return kwargs for ``async_playwright().chromium.launch(**args)``."""
    args = [
        "--disable-blink-features=AutomationControlled",
        "--no-sandbox",
        "--disable-web-security",
        "--disable-features=IsolateOrigins,site-per-process",
    ]
    launch: dict[str, Any] = {
        "headless": True,
        "args": args,
    }
    return launch


# ---------------------------------------------------------------------------
# Context args (randomized fingerprint)
# ---------------------------------------------------------------------------


def new_context_args() -> dict[str, Any]:
    """Return kwargs for ``browser.new_context(**args)`` with a randomized
    browser fingerprint."""
    viewport = _random_viewport()
    ctx: dict[str, Any] = {
        "viewport": viewport,
        "user_agent": _random_user_agent(),
        "device_scale_factor": _random_dsf(),
        "locale": "zh-CN",
        "timezone_id": "Asia/Shanghai",
        "geolocation": {"latitude": 39.9042, "longitude": 116.4074},
        "permissions": ["geolocation"],
        "color_scheme": "light",
        "reduced_motion": "no-preference",
        "forced_colors": "none",
    }

    # Proxy configuration
    proxy_url = os.environ.get("CRAWLER_PROXY")
    if proxy_url:
        ctx["proxy"] = {"server": proxy_url}

    # Cookie state persistence
    cookie_state = os.environ.get("CRAWLER_COOKIE_STATE")
    if cookie_state and os.path.isfile(cookie_state):
        ctx["storage_state"] = cookie_state

    return ctx


# ---------------------------------------------------------------------------
# Cookie state persistence
# ---------------------------------------------------------------------------


async def save_cookie_state(context: Any) -> None:
    """Save the current browser context storage state (cookies + localStorage)
    to the path specified by ``CRAWLER_COOKIE_STATE``."""
    cookie_path = os.environ.get("CRAWLER_COOKIE_STATE")
    if not cookie_path:
        return

    os.makedirs(os.path.dirname(cookie_path) or ".", exist_ok=True)
    try:
        state = await context.storage_state(path=cookie_path)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Freeproxy integration
# ---------------------------------------------------------------------------

FREEPROXY_SOURCE_MAP: dict[str, str] = {
    "freeproxylistproxiedsession": "FreeproxylistProxiedSession",
    "freeproxylistsession": "FreeproxylistSession",
    "geosessionsession": "GeosessionSession",
    "githubproxysession": "GithubProxySession",
}


def get_distinct_proxies_from_freeproxy(
    count: int = 10,
    protocols: list[str] | None = None,
    countries: list[str] | None = None,
    anonymity: list[str] | None = None,
) -> list[dict[str, str]]:
    """Collect distinct proxies from freeproxy sources.

    Returns a list of ``{"server": "http://host:port"}`` dicts suitable for
    Patchright context proxy configuration.  Returns an empty list when
    pyfreeproxy is not installed or all sources fail.
    """
    try:
        from pyfreeproxy import BuildProxiedSession
    except ImportError:
        return []

    sources_raw = os.environ.get(
        "CRAWLER_FREEPROXY_SOURCES", "FreeproxylistProxiedSession"
    )
    max_pages = int(os.environ.get("CRAWLER_FREEPROXY_MAX_PAGES", "1"))

    filter_rule: dict[str, Any] = {}
    if protocols:
        filter_rule["protocols"] = protocols
    if countries:
        filter_rule["countries"] = countries
    if anonymity:
        filter_rule["anonymity"] = anonymity

    all_proxies: list[str] = []
    seen: set[str] = set()

    for source_name in (s.strip() for s in sources_raw.split(",") if s.strip()):
        mapped = FREEPROXY_SOURCE_MAP.get(source_name.lower(), source_name)
        try:
            session = BuildProxiedSession(
                {"type": mapped, "max_pages": max_pages, "filter_rule": filter_rule}
            )
            proxies = session.refreshproxies()
            for p in proxies:
                raw = p.get("proxy", "")
                if raw and raw not in seen:
                    seen.add(raw)
                    all_proxies.append(raw)
        except Exception:
            continue

    random.shuffle(all_proxies)
    return [{"server": p} for p in all_proxies[:count]]
