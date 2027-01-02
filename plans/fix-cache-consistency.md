# Cache consistency

## Acceptance criteria

- A stale or wrong cached result is reproduced offline through the public tools, then fixed.
- Default TTLs, cache keys, public APIs, and size limits are unchanged.

## Work

- [x] Trace TTL, invalidation, and key generation through the four scraping tools.
- [x] Reproduce runtime `cache_ttl_*` settings being accepted but ignored.
- [x] Apply the configured TTL when storing responses; document existing-entry behaviour.
- [x] Run the quality gates and review the diff.

## Follow-up (not in this change)

- ScrapeOps rendering and targeting options are not part of the cache key, so changing
  them across a restart can serve a response fetched with the previous options.
