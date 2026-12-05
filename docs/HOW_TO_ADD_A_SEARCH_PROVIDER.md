# How to add or replace a search provider

Research is the one part of the engine that reaches outside the process, so it
is also the part most likely to be abused: scraping private endpoints, keys
committed to source, a crawl that never stops. The provider interface exists to
make those things hard and the legitimate case easy.

Nothing in the engine knows what a "search engine" is. It knows
`SearchProvider`.

---

## The interface

```python
class SearchProvider:
    name: str = "base"
    requires_key: bool = False

    def available(self) -> tuple[bool, str]:
        """(can this be used, why not). Configuration only — no network."""

    def reachable(self, timeout: float = 6.0) -> tuple[bool, str]:
        """(can we actually talk to it, why not). A real round-trip."""

    def search(self, query: str, limit: int = 4) -> list[dict]:
        """[{"title": str, "url": str, "snippet": str}, ...]"""

    def fetch(self, url: str) -> str:
        """The page body as text. Raise on failure; the engine records it."""
```

Two methods return a `(ok, why)` pair because "configured" and "usable" are
different questions. A sandbox with restricted egress has a provider that is
*configured* and not *usable*, and the difference has to be reportable:
returning `[]` from `search` would look like "the web says nothing", which is a
lie the whole research path is built to avoid.

## Adding a provider in 30 lines

```python
# boxz/plan/research.py
class BraveProvider(SearchProvider):
    name = "brave"
    ENDPOINT = "https://api.search.brave.com/res/v1/web/search"

    def __init__(self, key_env: str = "BRAVE_API_KEY") -> None:
        self.key_env = key_env

    def available(self):
        if not os.environ.get(self.key_env):
            return False, f"{self.key_env} is not set"
        return True, ""

    def search(self, query, limit=4):
        url = self.ENDPOINT + "?" + urllib.parse.urlencode(
            {"q": query, "count": min(limit, 20)})
        req = urllib.request.Request(url, headers={
            "Accept": "application/json",
            "X-Subscription-Token": os.environ[self.key_env],   # read at call time
            "User-Agent": USER_AGENT,
        })
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            data = json.loads(resp.read(MAX_PAGE_BYTES).decode("utf-8", "replace"))
        return [{"title": r.get("title", ""),
                 "url": r.get("url", ""),
                 "snippet": r.get("description", "")}
                for r in data.get("web", {}).get("results", [])[:limit]]

    def fetch(self, url):
        return _http_get(url)          # reuse the module helper
```

then add it to the list that is offered to selection — one line, no other code
change:

```python
def available_providers() -> List[SearchProvider]:
    for cls in (HttpProvider, WikipediaProvider, BraveProvider):
        ...
```

`BOXZ_SEARCH_PROVIDER` only ever picks *by name* from that list, so adding a
provider cannot silently change which one existing installations use.

and select it at runtime:

```bash
BOXZ_SEARCH_PROVIDER=brave BRAVE_API_KEY=... python3 ...
```

`default_provider()` reads `BOXZ_SEARCH_PROVIDER`, falling back to `http` when
`BOXZ_SEARCH_URL` is set, else `wikipedia`, else `NullProvider`. An unknown name
gives `NullProvider` and a stated reason — never a silent fallback to another
vendor.

## Rules the code enforces, and why

| rule | where it lives |
|---|---|
| **No key in source.** A key is read from the environment at call time, never stored on the object, never logged. | `HttpProvider._headers` |
| **No scraping of private endpoints.** Use a documented public API. `WikipediaProvider` uses `https://en.wikipedia.org/w/api.php` — the public one, with a stated User-Agent and rate limits. | `WikipediaProvider` |
| **Bounded retrieval.** ≤5 queries, ≤4 results each, ≤6 pages, 400 KB per page, one retry, 10 s timeout. | `MAX_*`, `RETRIES`, `TIMEOUT_S` |
| **A claim without a URL is not a finding.** `Finding.__post_init__` raises. | `Finding` |
| **Honest failure.** Every query failing means `available=False` with a reason, not an empty spec. | `ResearchEngine.investigate` |
| **Deduplication.** Repeated and near-identical passages are dropped so ten copies of one sentence do not read as agreement. | `summarise` |

A test asserts that no credential-shaped literal appears in `research.py`;
add your provider without breaking it.

## Replacing the pipeline's policy, not just the vendor

A provider answers "what pages exist". The *policy* — when to research at all,
which queries to generate, how much to trust a page — lives in `ResearchEngine`
and `build_queries`, and is deliberately separate:

```python
engine = ResearchEngine(provider=BraveProvider(), max_pages=3,
                        sleep=lambda s: None)     # inject sleep in tests
result = engine.investigate("2D platformer", ["mechanics", "physics"])
```

You do not need to touch the engine to change vendor, and you do not need to
change the vendor to change policy.

## Testing a provider without the network

Subclass it in the test and return fixed bytes. That is what the suite does —
`tests/test_research.py` drives the *real* pipeline through a `StubProvider`
and asserts provenance, deduplication, bounding and failure handling. A provider
test that hits the live internet must be skipped when the network is absent, not
faked:

```python
@pytest.mark.skipif(not os.environ.get("BOXZ_LIVE_NETWORK"),
                    reason="needs the public internet")
def test_brave_end_to_end(): ...
```

## Adding a provider to the docs is not enough

If a provider cannot be reached from the environment Boxz runs in, the honest
output is `available: False` with the reason — which is exactly what the
orchestrator reports today:

```
research unavailable: the search provider is configured but unreachable
from this environment
```

That sentence, in a trace, is worth more than a fabricated citation.
