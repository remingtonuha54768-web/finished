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

_VIEWPORT_WIDTH_RANGE = (1280, 1440)
_VIEWPORT_HEIGHT_RANGE = (720, 900)
_DEVICE_SCALE_FACTORS = (1, 1.25, 1.5, 2)
_CHROME_VERSION_RANGE = (120, 130)


def delay_range() -> tuple[float, float]:
    """Return the currently configured request delay range."""
    return (
        float(os.environ.get("CRAWLER_DELAY_MIN", "2")),
        float(os.environ.get("CRAWLER_DELAY_MAX", "5")),
    )


def random_delay_seconds() -> float:
    """Return a random delay between CRAWLER_DELAY_MIN and CRAWLER_DELAY_MAX."""
    delay_min, delay_max = delay_range()
    return random.uniform(delay_min, delay_max)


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
        ctx["proxy"] = parse_proxy_for_patchright(proxy_url)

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


def freeproxy_enabled() -> bool:
    """Return whether freeproxy recovery is enabled for this process."""
    return os.environ.get("CRAWLER_USE_FREEPROXY", "").lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def parse_proxy_for_patchright(proxy_url: str) -> dict[str, str]:
    """Normalize a proxy URL to Patchright's context proxy shape."""
    proxy_url = proxy_url.strip()
    if "://" not in proxy_url:
        proxy_url = f"http://{proxy_url}"
    return {"server": proxy_url}


def _csv_env(name: str) -> list[str]:
    return [item.strip() for item in os.environ.get(name, "").split(",") if item.strip()]


def _freeproxy_filter_rule(
    protocols: list[str] | None = None,
    countries: list[str] | None = None,
    anonymity: list[str] | None = None,
) -> dict[str, list[str]]:
    filter_rule: dict[str, list[str]] = {}
    protocols = protocols or _csv_env("CRAWLER_FREEPROXY_PROTOCOLS")
    countries = countries or _csv_env("CRAWLER_FREEPROXY_COUNTRIES")
    anonymity = anonymity or _csv_env("CRAWLER_FREEPROXY_ANONYMITY")
    if protocols:
        filter_rule["protocol"] = protocols
    if countries:
        filter_rule["country_code"] = countries
    if anonymity:
        filter_rule["anonymity"] = anonymity
    return filter_rule


def _load_freeproxy_builder() -> Any:
    try:
        from freeproxy.modules import BuildProxiedSession

        return BuildProxiedSession
    except ImportError:
        from pyfreeproxy import BuildProxiedSession

        return BuildProxiedSession


def _proxy_value(proxy: Any) -> str | None:
    if isinstance(proxy, dict):
        raw = proxy.get("proxy") or proxy.get("server")
        protocol = proxy.get("protocol")
        ip = proxy.get("ip")
        port = proxy.get("port")
    else:
        raw = getattr(proxy, "proxy", None) or getattr(proxy, "server", None)
        protocol = getattr(proxy, "protocol", None)
        ip = getattr(proxy, "ip", None)
        port = getattr(proxy, "port", None)

    if raw:
        return raw if "://" in raw else f"http://{raw}"
    if protocol and ip and port:
        return f"{protocol}://{ip}:{port}"
    if ip and port:
        return f"http://{ip}:{port}"
    return None


def get_distinct_proxies_from_freeproxy(
    count: int = 10,
    protocols: list[str] | None = None,
    countries: list[str] | None = None,
    anonymity: list[str] | None = None,
) -> list[str]:
    """Collect distinct proxies from freeproxy sources.

    Returns normalized proxy URLs. Returns an empty list when freeproxy is not
    enabled, unavailable, or all configured sources fail.
    """
    if not freeproxy_enabled():
        return []

    try:
        BuildProxiedSession = _load_freeproxy_builder()
    except ImportError:
        return []

    sources_raw = os.environ.get(
        "CRAWLER_FREEPROXY_SOURCES", "FreeproxylistProxiedSession"
    )
    max_pages = int(os.environ.get("CRAWLER_FREEPROXY_MAX_PAGES", "1"))

    filter_rule = _freeproxy_filter_rule(protocols, countries, anonymity)

    all_proxies: list[str] = []
    seen: set[str] = set()

    for source_name in (s.strip() for s in sources_raw.split(",") if s.strip()):
        mapped = FREEPROXY_SOURCE_MAP.get(source_name.lower(), source_name)
        try:
            session = BuildProxiedSession(
                {
                    "type": mapped,
                    "max_pages": max_pages,
                    "disable_print": True,
                    "filter_rule": filter_rule,
                }
            )
            proxies = session.refreshproxies()
            for p in proxies:
                raw = _proxy_value(p)
                if raw and raw not in seen:
                    seen.add(raw)
                    all_proxies.append(raw)
        except Exception:
            continue

    return all_proxies[:count]


def get_proxy_from_freeproxy() -> dict[str, str] | None:
    """Return the first freeproxy candidate in Patchright context shape."""
    proxies = get_distinct_proxies_from_freeproxy(1)
    if not proxies:
        return None
    return parse_proxy_for_patchright(proxies[0])
