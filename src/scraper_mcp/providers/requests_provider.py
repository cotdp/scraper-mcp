"""Basic scraper provider using Python requests library with disk-based caching."""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Iterable
from typing import Any, cast
from urllib.parse import quote, quote_plus, unquote, urlencode, urlparse

import requests
import urllib3

from scraper_mcp.cache_manager import CacheManager, get_cache_manager
from scraper_mcp.providers.base import ScrapeResult, ScraperProvider

# Configure logging
logger = logging.getLogger(__name__)

# Suppress InsecureRequestWarning when SSL verification is disabled
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

_RETRYABLE_HTTP_STATUS_CODES = frozenset({408, 425, 429, 500, 502, 503, 504})


def _is_retryable_http_error(error: requests.HTTPError) -> bool:
    """Return whether an HTTP failure is likely transient."""
    response = error.response
    return response is None or response.status_code in _RETRYABLE_HTTP_STATUS_CODES


def redact_credentials(text: str, proxy_urls: Iterable[str], secrets: Iterable[str] = ()) -> str:
    """Remove proxy URLs, their credentials and other secrets, including URL-encoded forms."""
    private_values = {secret for secret in secrets if secret}
    for proxy_url in proxy_urls:
        private_values.add(proxy_url)
        parsed = urlparse(proxy_url)
        for credential in (parsed.username, parsed.password):
            if credential:
                private_values.add(unquote(credential))

    encoded_values = {
        form
        for value in private_values
        for form in (value, quote(value, safe=""), quote_plus(value))
    }
    for value in sorted(encoded_values, key=len, reverse=True):
        text = text.replace(value, "[REDACTED]")
    return text


class RequestsProvider(ScraperProvider):
    """Web scraper using requests library with persistent disk-based caching and retry support."""

    def __init__(
        self,
        timeout: int = 30,
        max_retries: int = 3,
        retry_delay: float = 1.0,
        user_agent: str = (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
        cache_enabled: bool = True,
    ) -> None:
        """Initialize the requests provider with caching support.

        Args:
            timeout: Request timeout in seconds (default: 30)
            max_retries: Maximum number of retry attempts (default: 3)
            retry_delay: Initial delay between retries in seconds (default: 1.0)
            user_agent: User agent string (default: Chrome 131 on macOS)
            cache_enabled: Enable HTTP caching (default: True)
        """
        self.timeout = timeout
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.user_agent = user_agent
        self.cache_enabled = cache_enabled

        # Initialize standard requests session
        self.session = requests.Session()

        # ScrapeOps proxy configuration (optional, enabled if API key present)
        self.scrapeops_api_key = os.getenv("SCRAPEOPS_API_KEY")
        self.scrapeops_enabled = bool(self.scrapeops_api_key)

        if self.scrapeops_enabled:
            # ScrapeOps configuration options with sensible defaults
            render_js_env = os.getenv("SCRAPEOPS_RENDER_JS", "false").lower()
            self.scrapeops_render_js = render_js_env in ("true", "1", "yes")
            residential_env = os.getenv("SCRAPEOPS_RESIDENTIAL", "false").lower()
            self.scrapeops_residential = residential_env in ("true", "1", "yes")
            self.scrapeops_country = os.getenv("SCRAPEOPS_COUNTRY", "")
            keep_headers_env = os.getenv("SCRAPEOPS_KEEP_HEADERS", "false").lower()
            self.scrapeops_keep_headers = keep_headers_env in ("true", "1", "yes")
            self.scrapeops_device = os.getenv("SCRAPEOPS_DEVICE", "desktop")

            logger.info(
                f"RequestsProvider initialized with ScrapeOps proxy enabled "
                f"(render_js={self.scrapeops_render_js}, residential={self.scrapeops_residential})"
            )

        # Get cache manager if caching is enabled
        self.cache_manager: CacheManager | None
        if cache_enabled:
            self.cache_manager = get_cache_manager()
            logger.info("RequestsProvider initialized with caching enabled")
        else:
            self.cache_manager = None
            logger.info("RequestsProvider initialized with caching disabled")

    def supports_url(self, url: str) -> bool:
        """Check if this provider supports the given URL.

        Args:
            url: The URL to check

        Returns:
            True if the URL uses http or https scheme
        """
        # URL parsing can fail with ValueError (malformed URL),
        # TypeError (url is None/not string), or AttributeError (missing attributes)
        try:
            parsed = urlparse(url)
            return parsed.scheme in ("http", "https")
        except (ValueError, TypeError, AttributeError):
            return False

    def _build_scrapeops_url(self, target_url: str) -> str:
        """Build ScrapeOps proxy URL with configured options.

        Args:
            target_url: The target URL to scrape

        Returns:
            ScrapeOps proxy URL with all configured parameters
        """
        params = {
            "api_key": self.scrapeops_api_key,
            "url": target_url,
        }

        # Add optional parameters if configured
        if self.scrapeops_render_js:
            params["render_js"] = "true"

        if self.scrapeops_residential:
            params["residential"] = "true"

        if self.scrapeops_country:
            params["country"] = self.scrapeops_country

        if self.scrapeops_keep_headers:
            params["keep_headers"] = "true"

        if self.scrapeops_device and self.scrapeops_device != "desktop":
            params["device"] = self.scrapeops_device

        # Build full proxy URL
        proxy_url = f"https://proxy.scrapeops.io/v1/?{urlencode(params)}"
        return proxy_url

    def _should_bypass_proxy(self, url: str, no_proxy: str) -> bool:
        """Check if URL should bypass proxy based on no_proxy setting.

        Args:
            url: URL to check
            no_proxy: Comma-separated list of hosts to bypass

        Returns:
            True if proxy should be bypassed for this URL
        """
        if not no_proxy:
            return False

        parsed = urlparse(url)
        hostname = parsed.hostname or ""

        # Parse no_proxy list
        bypass_hosts = [h.strip() for h in no_proxy.split(",")]

        for bypass_host in bypass_hosts:
            # Direct match
            if hostname == bypass_host:
                return True
            # Suffix match (e.g., .local matches test.local)
            if bypass_host.startswith(".") and hostname.endswith(bypass_host):
                return True
            # Suffix match without leading dot
            if hostname.endswith("." + bypass_host):
                return True

        return False

    def _get_proxies(self, url: str) -> dict[str, str] | None:
        """Get proxy configuration from runtime config.

        Args:
            url: URL being requested (to check against no_proxy)

        Returns:
            Dictionary with proxy URLs or None if proxies disabled/bypassed
        """
        # Import here to avoid circular dependency
        from scraper_mcp.admin.service import get_config

        proxy_enabled = get_config("proxy_enabled", False)
        if not proxy_enabled:
            return None

        # Check no_proxy list
        no_proxy = get_config("no_proxy", "")
        if self._should_bypass_proxy(url, no_proxy):
            logger.debug(f"Bypassing proxy for URL: {url} (matches no_proxy)")
            return None

        proxies = {}
        http_proxy = get_config("http_proxy", "")
        https_proxy = get_config("https_proxy", "")

        if http_proxy:
            proxies["http"] = http_proxy
        if https_proxy:
            proxies["https"] = https_proxy

        return proxies if proxies else None

    def _redact_proxy_credentials(self, text: str, proxies: dict[str, str] | None) -> str:
        """Remove configured transport credentials, including URL-encoded forms."""
        secrets = [self.scrapeops_api_key] if self.scrapeops_api_key else []
        return redact_credentials(text, (proxies or {}).values(), secrets)

    async def scrape(self, url: str, **kwargs: Any) -> ScrapeResult:
        """Scrape content from a URL using requests with caching and retry logic.

        Args:
            url: The URL to scrape
            **kwargs: Additional options
                - timeout: Request timeout in seconds
                - max_retries: Maximum number of retry attempts
                - headers: Custom HTTP headers

        Returns:
            ScrapeResult containing the scraped content and metadata

        Raises:
            requests.RequestException: If the request fails after all retries
        """
        # Extract options
        timeout = kwargs.get("timeout", self.timeout)
        max_retries = kwargs.get("max_retries", self.max_retries)
        headers = kwargs.get("headers", {})

        # Set default user agent if not provided (unless using ScrapeOps)
        if "User-Agent" not in headers and not self.scrapeops_enabled:
            headers["User-Agent"] = self.user_agent

        # Determine request URL (original or via ScrapeOps proxy)
        original_url = url

        # Get proxy configuration from runtime config (after determining original_url)
        proxies = self._get_proxies(original_url)

        # Get SSL verification setting from runtime config
        from scraper_mcp.admin.service import get_config

        verify_ssl = get_config("verify_ssl", True)

        if self.scrapeops_enabled:
            request_url = self._build_scrapeops_url(url)
            logger.debug(f"Using ScrapeOps proxy for URL: {url}")
        else:
            request_url = url

        # Check cache if enabled (use original URL for cache key)
        cache_key = None
        if self.cache_enabled and self.cache_manager:
            # Generate cache key using original URL (not proxy URL)
            cache_key = self.cache_manager.generate_cache_key(
                url=original_url,
                headers=headers,
                verify_ssl=verify_ssl,
            )

            # Try to get from cache
            cached_value = self.cache_manager.get(cache_key)
            if cached_value is not None:
                cached_result = cast(ScrapeResult, cached_value)
                logger.debug(f"Cache HIT for URL: {original_url}")
                # Add cache metadata
                cached_result.metadata["from_cache"] = True
                cached_result.metadata["cache_key"] = cache_key
                return cached_result

            logger.debug(f"Cache MISS for URL: {original_url}")

        # Retry loop with exponential backoff
        last_exception: Exception | None = None
        attempt = 0

        while attempt <= max_retries:
            try:
                # Run requests in a worker thread to avoid blocking the event loop.
                response = await asyncio.to_thread(
                    self.session.get,
                    request_url,
                    headers=headers,
                    timeout=timeout,
                    proxies=proxies,
                    verify=verify_ssl,
                )

                # Raise for bad status codes
                response.raise_for_status()

                # Extract metadata including retry info
                content_type = response.headers.get("Content-Type")
                metadata = {
                    "headers": {
                        key: self._redact_proxy_credentials(value, proxies)
                        for key, value in response.headers.items()
                    },
                    "elapsed_ms": response.elapsed.total_seconds() * 1000,
                    "attempts": attempt + 1,
                    "retries": attempt,
                    "from_cache": False,
                }

                # Add proxy metadata if used
                if proxies:
                    metadata["proxy_used"] = True
                else:
                    metadata["proxy_used"] = False

                # Add ScrapeOps metadata if enabled
                if self.scrapeops_enabled:
                    metadata["scrapeops_enabled"] = True
                    metadata["scrapeops_render_js"] = self.scrapeops_render_js

                # Include cache_key in metadata for downstream use
                if cache_key:
                    metadata["cache_key"] = cache_key

                result = ScrapeResult(
                    # ScrapeOps response.url identifies the credential-bearing transport.
                    url=original_url
                    if self.scrapeops_enabled
                    else self._redact_proxy_credentials(response.url, proxies),
                    content=self._redact_proxy_credentials(response.text, proxies),
                    status_code=response.status_code,
                    content_type=self._redact_proxy_credentials(content_type, proxies)
                    if content_type is not None
                    else None,
                    metadata=metadata,
                )

                # Store in cache if enabled
                if self.cache_enabled and self.cache_manager and cache_key:
                    ttl = self.cache_manager.get_ttl_for_url(original_url)
                    # A zero-TTL write could evict live entries or resurface on clock rollback.
                    if ttl > 0:
                        self.cache_manager.set(cache_key, result, expire=ttl)
                        logger.debug(f"Cached result for URL: {original_url} (TTL: {ttl}s)")

                return result

            except requests.RequestException as e:
                if self.scrapeops_enabled or proxies:
                    # Do not propagate attached request/response objects or transport causes.
                    last_exception = type(e)(f"Request failed for {original_url}")
                else:
                    last_exception = e
                attempt += 1

                retryable = isinstance(e, (requests.Timeout, requests.ConnectionError)) or (
                    isinstance(e, requests.HTTPError) and _is_retryable_http_error(e)
                )
                if not retryable or attempt > max_retries:
                    break

                # Calculate exponential backoff delay
                delay = self.retry_delay * (2 ** (attempt - 1))

                logger.debug(
                    f"Retry attempt {attempt}/{max_retries} for {original_url} "
                    f"after {delay:.2f}s delay"
                )

                # Sleep before retry (run in thread pool to not block event loop)
                await asyncio.sleep(delay)

        # Raise outside the handler so credential-bearing exceptions are not chained.
        if last_exception:
            raise last_exception
        raise RuntimeError("Unexpected error in retry loop")
