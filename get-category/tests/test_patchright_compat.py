import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

COMBINE_ROOT = Path(__file__).resolve().parents[2]
if str(COMBINE_ROOT) not in sys.path:
    sys.path.insert(0, str(COMBINE_ROOT))

import patchright_compat


class PatchrightCompatTests(unittest.TestCase):
    def test_freeproxy_is_disabled_by_default(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(patchright_compat.freeproxy_enabled())

    def test_parse_proxy_for_patchright_adds_scheme(self):
        self.assertEqual(
            patchright_compat.parse_proxy_for_patchright("1.2.3.4:8080"),
            {"server": "http://1.2.3.4:8080"},
        )
        self.assertEqual(
            patchright_compat.parse_proxy_for_patchright("socks5://1.2.3.4:1080"),
            {"server": "socks5://1.2.3.4:1080"},
        )

    def test_context_args_include_cookie_storage_when_enabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            cookie_path = Path(tmp) / "cookies.json"
            cookie_path.write_text("{}", encoding="utf-8")
            with mock.patch.dict(
                os.environ,
                {
                    "CRAWLER_COOKIE_STATE": str(cookie_path),
                    "CRAWLER_PROXY": "http://1.2.3.4:8080",
                },
                clear=True,
            ):
                args = patchright_compat.new_context_args()

        self.assertEqual(args["storage_state"], str(cookie_path))
        self.assertEqual(args["proxy"], {"server": "http://1.2.3.4:8080"})
        self.assertIn("viewport", args)
        self.assertIn("user_agent", args)

    def test_freeproxy_fetch_uses_configured_source_and_filter(self):
        calls = []

        class FakeSession:
            def __init__(self, cfg):
                calls.append(cfg)

            def refreshproxies(self):
                return [
                    types.SimpleNamespace(
                        proxy="https://8.8.8.8:8443",
                        protocol="https",
                    )
                ]

        fake_modules = types.SimpleNamespace(
            BuildProxiedSession=lambda cfg: FakeSession(cfg),
        )

        with mock.patch.dict(sys.modules, {"freeproxy.modules": fake_modules}):
            with mock.patch.dict(
                os.environ,
                {
                    "CRAWLER_USE_FREEPROXY": "1",
                    "CRAWLER_FREEPROXY_SOURCES": "FreeproxylistProxiedSession",
                    "CRAWLER_FREEPROXY_MAX_PAGES": "2",
                    "CRAWLER_FREEPROXY_PROTOCOLS": "https",
                    "CRAWLER_FREEPROXY_COUNTRIES": "CN,US",
                    "CRAWLER_FREEPROXY_ANONYMITY": "elite,anonymous",
                },
                clear=True,
            ):
                proxy = patchright_compat.get_proxy_from_freeproxy()

        self.assertEqual(proxy, {"server": "https://8.8.8.8:8443"})
        self.assertEqual(
            calls,
            [
                {
                    "type": "FreeproxylistProxiedSession",
                    "max_pages": 2,
                    "disable_print": True,
                    "filter_rule": {
                        "protocol": ["https"],
                        "country_code": ["CN", "US"],
                        "anonymity": ["elite", "anonymous"],
                    },
                }
            ],
        )

    def test_get_distinct_proxies_from_freeproxy_deduplicates(self):
        class FakeSession:
            def __init__(self, cfg):
                self.cfg = cfg

            def refreshproxies(self):
                return [
                    types.SimpleNamespace(proxy="http://1.1.1.1:8000"),
                    types.SimpleNamespace(proxy="http://1.1.1.1:8000"),
                    types.SimpleNamespace(proxy="https://2.2.2.2:8443"),
                    types.SimpleNamespace(protocol="http", ip="3.3.3.3", port="9000"),
                ]

        fake_modules = types.SimpleNamespace(
            BuildProxiedSession=lambda cfg: FakeSession(cfg),
        )

        with mock.patch.dict(sys.modules, {"freeproxy.modules": fake_modules}):
            with mock.patch.dict(
                os.environ,
                {"CRAWLER_USE_FREEPROXY": "1"},
                clear=True,
            ):
                proxies = patchright_compat.get_distinct_proxies_from_freeproxy(3)

        self.assertEqual(
            proxies,
            [
                "http://1.1.1.1:8000",
                "https://2.2.2.2:8443",
                "http://3.3.3.3:9000",
            ],
        )

    def test_delay_range_is_configurable(self):
        with mock.patch.dict(
            os.environ,
            {"CRAWLER_DELAY_MIN": "7", "CRAWLER_DELAY_MAX": "9"},
            clear=True,
        ):
            self.assertEqual(patchright_compat.delay_range(), (7.0, 9.0))


if __name__ == "__main__":
    unittest.main()
