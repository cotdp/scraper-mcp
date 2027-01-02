"""Cache freshness and key behaviour observed through the public scraping tools."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from datetime import timedelta
from unittest.mock import Mock

import pytest
import requests

from scraper_mcp import cache
from scraper_mcp.admin import service as admin_service
from scraper_mcp.cache_manager import get_cache_manager
from scraper_mcp.providers import RequestsProvider
from scraper_mcp.tools import router, service


class Origin:
    """Offline origin whose body changes on every fetch, with a controllable clock."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.fetches = 0

    def get(self, url: str, **_: object) -> requests.Response:
        self.fetches += 1
        response = requests.Response()
        response.url = url
        response.status_code = 200
        response.headers["Content-Type"] = "text/html"
        response.elapsed = timedelta(milliseconds=5)
        response._content = f'<p>v{self.fetches}</p><a href="/next">next</a>'.encode()
        return response


@pytest.fixture
def origin(monkeypatch: pytest.MonkeyPatch) -> Iterator[Origin]:
    origin = Origin()
    monkeypatch.setattr("scraper_mcp.cache_storage.time.time", lambda: origin.now)
    monkeypatch.setattr(admin_service, "_runtime_config", dict(admin_service._runtime_config))
    monkeypatch.delenv("SCRAPEOPS_API_KEY", raising=False)
    provider = RequestsProvider(max_retries=0)
    monkeypatch.setattr(provider.session, "get", Mock(side_effect=origin.get))
    monkeypatch.setattr(service, "get_provider", lambda *args: provider)
    yield origin
    provider.session.close()


async def fetch_text(url: str) -> str:
    response = await router.scrape_url_text([url])
    assert response.results[0].data is not None, response.results[0].error
    return response.results[0].data.content.split()[0]


@pytest.mark.parametrize("configured", [False, True], ids=["default", "configured"])
@pytest.mark.parametrize(
    ("url", "setting", "default_ttl"),
    [
        ("https://example.com/page", "cache_ttl_default", 3600),
        ("https://cdn.example.com/page", "cache_ttl_static", 86400),
        ("https://api.example.com/page", "cache_ttl_realtime", 300),
    ],
)
async def test_tool_results_expire_at_the_effective_ttl(
    origin: Origin, url: str, setting: str, default_ttl: int, configured: bool
) -> None:
    ttl = 60 if configured else default_ttl
    if configured:
        admin_service.update_config({setting: ttl})

    assert await fetch_text(url) == "v1"
    origin.now += ttl - 1
    assert await fetch_text(url) == "v1"
    origin.now += 1
    assert await fetch_text(url) == "v2"


async def test_zero_ttl_always_fetches_fresh_content(origin: Origin) -> None:
    admin_service.update_config({"cache_ttl_default": 0})

    assert await fetch_text("https://example.com/page") == "v1"
    assert await fetch_text("https://example.com/page") == "v2"


async def test_zero_ttl_response_is_not_reused_after_clock_rollback(origin: Origin) -> None:
    admin_service.update_config({"cache_ttl_default": 0})

    assert await fetch_text("https://example.com/page") == "v1"
    origin.now -= 5
    assert await fetch_text("https://example.com/page") == "v2"


async def test_zero_ttl_response_leaves_existing_entries_intact(origin: Origin) -> None:
    storage = get_cache_manager().cache
    cached_url = "https://example.com/cached"
    assert await fetch_text(cached_url) == "v1"
    storage.size_limit = storage.volume() * 2 - 1  # A second response fits only by evicting.

    admin_service.update_config({"cache_ttl_default": 0})
    assert await fetch_text("https://example.com/uncached") == "v2"
    assert await fetch_text(cached_url) == "v1"


async def test_unrepresentable_ttl_is_ignored_and_caching_continues(origin: Origin) -> None:
    largest = int(sys.float_info.max)
    assert admin_service.update_config({"cache_ttl_default": 60})["updated"]
    assert not admin_service.update_config({"cache_ttl_default": largest * 10})["updated"]
    assert admin_service.get_config("cache_ttl_default") == 60

    assert await fetch_text("https://example.com/page") == "v1"
    assert await fetch_text("https://example.com/page") == "v1"
    origin.now += 60
    assert admin_service.update_config({"cache_ttl_default": largest})["updated"]
    assert await fetch_text("https://example.com/page") == "v2"
    assert await fetch_text("https://example.com/page") == "v2"


async def test_output_options_share_one_fetch_until_invalidated(origin: Origin) -> None:
    url = "https://example.com/page"

    filtered = await router.scrape_url_html([url], css_selector="p")
    full = await router.scrape_url_html([url], include_headers=True)
    markdown = await router.scrape_url([url], strip_tags=["a"])
    links = await router.scrape_extract_links([url])

    assert filtered.results[0].data.content == "<p>v1</p>"
    assert full.results[0].data.content == '<p>v1</p><a href="/next">next</a>'
    assert full.results[0].data.metadata["headers"] == {"Content-Type": "text/html"}
    assert markdown.results[0].data.content.strip() == "v1"
    assert links.results[0].data.links[0]["url"] == "https://example.com/next"
    assert origin.fetches == 1

    cache.clear_all_cache()
    assert await fetch_text(url) == "v2"
