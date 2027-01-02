# Configuration Guide

Complete configuration reference for Scraper MCP.

## Environment Variables

### Server Settings

| Variable | Default | Description |
|----------|---------|-------------|
| `CACHE_DIR` | /app/cache | Cache directory path |
| `ENABLE_CACHE_TOOLS` | false | Expose cache management tools |
| `ENABLE_RESOURCES` | false | Expose MCP resources |
| `ENABLE_PROMPTS` | false | Expose MCP prompts |
| `SCRAPER_ADMIN_TOKEN` | unset | Required for dashboard and all admin API routes |
| `SCRAPER_ADMIN_ALLOWED_ORIGINS` | unset | Additional exact browser origins for authenticated administration; comma-separated |

Transport, host, and port are positional CLI arguments, not environment settings:
`python -m scraper_mcp streamable-http 127.0.0.1 8000`. The command-line default is
loopback. The Docker command explicitly listens on `0.0.0.0:8000` inside the
container; Compose publishes that port only on host loopback.

### Feature Flags

Resources and prompts are disabled by default to reduce context overhead:

```bash
# Via environment variables
ENABLE_RESOURCES=true
ENABLE_PROMPTS=true

# Via CLI flags
python -m scraper_mcp --enable-resources
python -m scraper_mcp --enable-prompts
```

### Administrative access

Inject `SCRAPER_ADMIN_TOKEN` through the deployment's secret mechanism. All
dashboard and `/api/*` requests require it, even over loopback. With no token,
these routes return HTTP 503; missing or incorrect credentials return HTTP 401.
The browser prompts for username `admin` and the token as its password. API
requests use `Authorization: Bearer <token>`. Use HTTPS for remote administration.

All administrative `curl` examples below require this additional header:

```bash
-H "Authorization: Bearer $SCRAPER_ADMIN_TOKEN"
```

Mutations also require `Content-Type: application/json`. Cross-origin requests
are rejected unless their exact origin is in `SCRAPER_ADMIN_ALLOWED_ORIGINS`.
For an HTTPS reverse proxy, set its origin explicitly, for example
`https://scraper.example.com`; do not use wildcards. Forwarded headers do not
grant access. This token does not protect the MCP endpoint: keep that endpoint
on a trusted network or behind an authenticated gateway.

Proxy URLs are returned as `[REDACTED]`. Omitted fields and unchanged mask values
preserve existing secrets; `""` clears a field. API keys remain masked.
Configuration changes are atomic and reset on restart. TLS certificate
verification defaults to enabled; configure trusted CAs for private services.

### Cache migration

Version 0.5.0 replaces pickle-backed DiskCache with SQLite and strict JSON.
The new `cache-v1.sqlite3` starts empty. Old databases and value files are not
opened, migrated, or deleted. Cache size limits and reported `size_bytes` measure
encoded keys and values; SQLite page, index, and WAL overhead is additional.
Restrict the cache directory to the service account.

### Perplexity AI

| Variable | Default | Description |
|----------|---------|-------------|
| `PERPLEXITY_API_KEY` | - | Direct Perplexity API key. Overridable at runtime. |
| `OPENROUTER_API_KEY` | - | OpenRouter API key (serves Sonar models as `perplexity/<model>`). Overridable at runtime. |
| `PERPLEXITY_PROVIDER` | `auto` | Backend: `auto` (direct preferred, OpenRouter fallback), `perplexity`, or `openrouter`. Overridable at runtime. |
| `PERPLEXITY_ENABLED_MODELS` | `sonar` | Comma-separated allowlist of usable models (opt-in). |
| `PERPLEXITY_MODEL` | sonar | Default model for the `perplexity` tool |
| `PERPLEXITY_REASONING_MODEL` | sonar-reasoning-pro | Model used by the `perplexity_reason` tool |
| `PERPLEXITY_TEMPERATURE` | 0.3 | Default temperature |
| `PERPLEXITY_MAX_TOKENS` | 4000 | Default max tokens |

The AI tools are enabled when **either** API key is set. Get keys from
[Perplexity AI](https://www.perplexity.ai/) or [OpenRouter](https://openrouter.ai/).

#### Backend selection (Perplexity vs OpenRouter)

Both backends serve the same Sonar models; tools always take the bare model name
(`sonar`, `sonar-pro`, …) and the OpenRouter backend maps it to the
`perplexity/<model>` slug automatically. Responses include a
`metadata.provider` field showing which backend served the request.

```bash
# Route all Perplexity tool calls through OpenRouter
OPENROUTER_API_KEY=sk-or-...
PERPLEXITY_PROVIDER=openrouter
```

…or switch at runtime:

```bash
curl -X POST http://localhost:8000/api/config \
  -H 'Content-Type: application/json' \
  -d '{"config": {"openrouter_api_key": "sk-or-...", "perplexity_provider": "openrouter"}}'
```

#### Model allowlist (opt-in)

To control cost, only `sonar` is enabled by default. The more expensive models —
`sonar-pro`, `sonar-reasoning`, `sonar-reasoning-pro`, and `sonar-deep-research` —
must be explicitly enabled. Requesting a disabled model returns an error **without**
making a (billable) API call.

> ⚠️ Because `sonar-reasoning-pro` is disabled by default, the `perplexity_reason`
> tool returns a "model not enabled" error until you opt that model in.

Enable models at startup via the environment:

```bash
PERPLEXITY_ENABLED_MODELS=sonar,sonar-pro,sonar-reasoning-pro
```

…or override the API key and enabled models at runtime via the admin API (changes
are not persisted and reset on restart):

```bash
# Toggle which models are enabled
curl -X POST http://localhost:8000/api/config \
  -H 'Content-Type: application/json' \
  -d '{"config": {"perplexity_enabled_models": ["sonar", "sonar-pro"]}}'

# Override the API key (the GET endpoint returns it masked, e.g. "pplx...7890")
curl -X POST http://localhost:8000/api/config \
  -H 'Content-Type: application/json' \
  -d '{"config": {"perplexity_api_key": "pplx-..."}}'
```

Unknown model names are rejected. Available models are advertised under
`available_perplexity_models` in `GET /api/config`.

---

## Proxy Configuration

The scraper supports HTTP/HTTPS proxies through standard environment variables.

### Basic Setup

Create a `.env` file:

```bash
# HTTP proxy
HTTP_PROXY=http://proxy.example.com:8080
http_proxy=http://proxy.example.com:8080

# HTTPS proxy
HTTPS_PROXY=http://proxy.example.com:8080
https_proxy=http://proxy.example.com:8080

# Bypass proxy for specific hosts
NO_PROXY=localhost,127.0.0.1,.local
no_proxy=localhost,127.0.0.1,.local
```

### With Docker Compose

Docker Compose automatically reads `.env` files:

```bash
docker-compose up -d
```

### With Docker Run

```bash
docker run -p 127.0.0.1:8000:8000 \
  -e HTTP_PROXY=http://proxy.example.com:8080 \
  -e HTTPS_PROXY=http://proxy.example.com:8080 \
  -e NO_PROXY=localhost,127.0.0.1,.local \
  cotdp/scraper-mcp:latest
```

### Proxy with Authentication

```bash
HTTP_PROXY=http://username:password@proxy.example.com:8080
HTTPS_PROXY=http://username:password@proxy.example.com:8080
```

### Build-Time vs Runtime

Proxy configuration works at two stages:

1. **Build time**: Package installation (apt, uv, pip)
2. **Runtime**: HTTP requests from the scraper

Both uppercase and lowercase variable names are supported.

---

## ScrapeOps Proxy Integration

[ScrapeOps](https://scrapeops.io/) is a premium proxy service for bypassing anti-bot measures, rendering JavaScript, and geo-targeting.

### Features

- JavaScript rendering for SPAs
- Residential proxies (less likely to be blocked)
- Geo-targeting by country
- Automatic header rotation
- High success rate with smart retries

### Quick Setup

Add your API key to `.env`:

```bash
SCRAPEOPS_API_KEY=your_api_key_here
```

All requests automatically route through ScrapeOps when enabled.

### Configuration Options

| Variable | Default | Description |
|----------|---------|-------------|
| `SCRAPEOPS_API_KEY` | - | API key (required to enable) |
| `SCRAPEOPS_RENDER_JS` | false | Enable JavaScript rendering |
| `SCRAPEOPS_RESIDENTIAL` | false | Use residential proxies |
| `SCRAPEOPS_COUNTRY` | - | Target country (us, gb, de, etc.) |
| `SCRAPEOPS_KEEP_HEADERS` | false | Keep original headers |
| `SCRAPEOPS_DEVICE` | desktop | Device type: desktop, mobile, tablet |

### Full Example

```bash
# .env file
SCRAPEOPS_API_KEY=your_api_key_here
SCRAPEOPS_RENDER_JS=true
SCRAPEOPS_RESIDENTIAL=true
SCRAPEOPS_COUNTRY=us
SCRAPEOPS_DEVICE=desktop
```

---

## Runtime Configuration

The dashboard Config tab allows runtime adjustments without restart.

### Available Settings

| Setting | Default | Description |
|---------|---------|-------------|
| Concurrency | 8 | Max parallel requests (1-50) |
| Default Timeout | 30 | Request timeout in seconds |
| Max Retries | 3 | Retry attempts on failure |
| Cache TTL - Default | 3600 | Default cache duration (1 hour) |
| Cache TTL - Realtime | 300 | API/live data cache (5 minutes) |
| Cache TTL - Static | 86400 | Static content cache (24 hours) |

### Important Notes

- Changes apply immediately without restart
- Cache TTL changes apply to newly stored responses; existing entries keep their
  original expiry until the cache is cleared. A TTL of 0 disables reuse
- Settings reset when the server restarts
- Use `.env` file for permanent configuration

---

## DNS Rebinding Protection

MCP 1.24+ enables DNS rebinding protection by default.

### Default Allowed Hosts

```
127.0.0.1:*
localhost:*
[::1]:*
```

### Adding Custom Hosts

For external access (e.g., OrbStack, reverse proxy):

```bash
# In .env file
FASTMCP_ALLOWED_HOSTS=["127.0.0.1:*","localhost:*","[::1]:*","your-domain.local","your-domain.local:*"]
FASTMCP_ALLOWED_ORIGINS=["http://127.0.0.1:*","http://localhost:*","http://[::1]:*","https://your-domain.local"]
```

### Disabling Protection

Not recommended for production:

```bash
FASTMCP_TRANSPORT_SECURITY__ENABLE_DNS_REBINDING_PROTECTION=false
```
