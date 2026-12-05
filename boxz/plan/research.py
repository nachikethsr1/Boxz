"""Research: turn "I do not know this" into a bounded, sourced specification.

The pipeline, and why each stage exists:

    queries   -> from the *gap*, not from the request.  Searching for the whole
                 user sentence finds blog spam about "making a game".
    search    -> a provider object.  Pluggable, no keys in code, no scraping of
                 private endpoints.
    fetch     -> bounded: page count, byte size, timeout, retries.
    extract   -> readable text only; navigation, scripts, styles removed.
    dedupe    -> identical and near-identical passages dropped, so ten copies
                 of the same sentence do not look like agreement.
    understand-> compact structure, with *provenance per claim* and an explicit
                 "source" / "interpretation" / "assumption" / "unknown" tag.
    bounded   -> the whole thing is truncated to a token budget before it can
                 reach a model with a 512-token context.

Honesty rules that are enforced in code, not in prose:

* A finding with no URL is not a finding.  :class:`Finding` requires one.
* If no provider is reachable, :meth:`ResearchEngine.investigate` returns
  ``available=False`` with the reason.  It never returns invented content.
* A test that needs the network is skipped, not faked.

The default provider is configurable through the environment, and each provider
declares whether it needs a key.  Nothing is hardcoded.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

__all__ = [
    "Finding",
    "Specification",
    "ResearchResult",
    "SearchProvider",
    "WikipediaProvider",
    "NullProvider",
    "HttpProvider",
    "available_providers",
    "default_provider",
    "ResearchEngine",
    "build_queries",
    "extract_text",
    "summarise",
]

USER_AGENT = "BoxzResearch/1.0 (+https://github.com/nachikethsr1/Boxz; educational)"

#: Hard limits.  Research must be bounded or it becomes a crawler.
MAX_QUERIES = 5
MAX_RESULTS_PER_QUERY = 4
MAX_PAGES = 6
MAX_PAGE_BYTES = 400_000
MAX_TEXT_CHARS = 20_000
TIMEOUT_S = 10.0
RETRIES = 1


# ------------------------------------------------------------------ findings
@dataclass(frozen=True)
class Finding:
    """One claim, with the source it came from.

    ``kind`` is the honesty tag:

    ``source``          stated by the cited page
    ``interpretation``  a reasonable reading of it, not what it says verbatim
    ``assumption``      a choice made for this project because nothing said
    ``unknown``         explicitly unresolved
    """

    claim: str
    url: str
    title: str = ""
    query: str = ""
    kind: str = "source"
    retrieved_at: str = ""
    reliability: float = 0.5
    excerpt: str = ""

    def __post_init__(self) -> None:
        if self.kind not in ("source", "interpretation", "assumption", "unknown"):
            raise ValueError(f"bad finding kind {self.kind!r}")
        if self.kind in ("source", "interpretation") and not self.url:
            raise ValueError("a sourced finding must have a url")

    def to_dict(self) -> dict:
        return {"claim": self.claim, "url": self.url, "title": self.title,
                "query": self.query, "kind": self.kind,
                "retrieved_at": self.retrieved_at,
                "reliability": self.reliability, "excerpt": self.excerpt}


@dataclass
class Specification:
    """The compact structure handed to the planner.  Never raw page text."""

    topic: str
    mechanics: List[str] = field(default_factory=list)
    values: Dict[str, Any] = field(default_factory=dict)
    objective: str = ""
    failure_modes: List[str] = field(default_factory=list)
    unresolved: List[str] = field(default_factory=list)
    findings: List[Finding] = field(default_factory=list)

    def claims_of(self, kind: str) -> List[Finding]:
        return [f for f in self.findings if f.kind == kind]

    @property
    def sourced(self) -> int:
        return len(self.claims_of("source"))

    def to_dict(self) -> dict:
        return {
            "topic": self.topic, "mechanics": list(self.mechanics),
            "values": dict(self.values), "objective": self.objective,
            "failure_modes": list(self.failure_modes),
            "unresolved": list(self.unresolved),
            "findings": [f.to_dict() for f in self.findings],
            "sourced_claims": self.sourced,
        }

    def render(self, max_chars: int = 600) -> str:
        """The bounded text form, safe to put in a small context."""
        parts = [f"topic: {self.topic}"]
        if self.mechanics:
            parts.append("mechanics: " + "; ".join(self.mechanics[:8]))
        if self.objective:
            parts.append("objective: " + self.objective)
        if self.failure_modes:
            parts.append("avoid: " + "; ".join(self.failure_modes[:4]))
        if self.unresolved:
            parts.append("unknown: " + "; ".join(self.unresolved[:4]))
        text = "\n".join(parts)
        return text[:max_chars]


@dataclass
class ResearchResult:
    topic: str
    available: bool = True
    reason: str = ""
    queries: List[str] = field(default_factory=list)
    results: List[dict] = field(default_factory=list)
    pages: List[str] = field(default_factory=list)
    spec: Optional[Specification] = None
    errors: List[str] = field(default_factory=list)
    elapsed_ms: int = 0

    def to_dict(self) -> dict:
        return {
            "topic": self.topic, "available": self.available,
            "reason": self.reason, "queries": list(self.queries),
            "results": list(self.results), "pages_fetched": len(self.pages),
            "spec": self.spec.to_dict() if self.spec else None,
            "errors": list(self.errors), "elapsed_ms": self.elapsed_ms,
        }


# ----------------------------------------------------------------- providers
class SearchProvider:
    """A source of ``{title, url, snippet}`` dicts.  Subclass and register."""

    name = "abstract"
    requires_key = False

    def available(self) -> Tuple[bool, str]:
        return True, ""

    def search(self, query: str, limit: int = 4) -> List[dict]:
        raise NotImplementedError

    def fetch(self, url: str) -> str:
        """Return raw text for a result.  Bounded by the caller."""
        raise NotImplementedError


class NullProvider(SearchProvider):
    """Stands in when nothing is configured.  Always empty, never invents."""

    name = "null"

    def available(self) -> Tuple[bool, str]:
        return False, "no search provider configured"

    def search(self, query: str, limit: int = 4) -> List[dict]:
        return []

    def fetch(self, url: str) -> str:
        return ""


def _http_get(url: str, accept: str = "text/html") -> str:
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT, "Accept": accept})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
        raw = resp.read(MAX_PAGE_BYTES)
        charset = resp.headers.get_content_charset() or "utf-8"
    return raw.decode(charset, "replace")


class WikipediaProvider(SearchProvider):
    """Wikipedia's public MediaWiki API.  No key, no scraping, rate-friendly."""

    name = "wikipedia"
    API = "https://en.wikipedia.org/w/api.php"

    def available(self) -> Tuple[bool, str]:
        return True, ""

    def reachable(self, timeout: float = 6.0) -> Tuple[bool, str]:
        """A real round-trip.  ``available`` only means "configured".

        A sandbox with restricted egress has the provider *configured* but
        cannot use it, and the engine must say that rather than reporting an
        empty result as if the web had nothing to say.
        """
        try:
            self.search("game", 1)
            return True, ""
        except Exception as exc:
            return False, f"{type(exc).__name__}: {exc}"

    def search(self, query: str, limit: int = 4) -> List[dict]:
        params = urllib.parse.urlencode({
            "action": "query", "list": "search", "srsearch": query,
            "format": "json", "srlimit": str(limit), "srprop": "snippet",
        })
        data = json.loads(_http_get(f"{self.API}?{params}", accept="application/json"))
        out = []
        for item in data.get("query", {}).get("search", []):
            out.append({
                "title": item.get("title", ""),
                "url": "https://en.wikipedia.org/wiki/"
                       + urllib.parse.quote(item.get("title", "").replace(" ", "_")),
                "snippet": re.sub(r"<[^>]+>", "", item.get("snippet", "")),
                "provider": self.name,
            })
        return out

    def fetch(self, url: str) -> str:
        title = urllib.parse.unquote(url.rsplit("/", 1)[-1]).replace("_", " ")
        params = urllib.parse.urlencode({
            "action": "query", "prop": "extracts", "explaintext": "1",
            "titles": title, "format": "json", "redirects": "1",
        })
        data = json.loads(_http_get(f"{self.API}?{params}", accept="application/json"))
        pages = data.get("query", {}).get("pages", {})
        for page in pages.values():
            text = page.get("extract", "")
            if text:
                return text
        return ""


class HttpProvider(SearchProvider):
    """A generic JSON search endpoint configured by environment variables.

    Set ``BOXZ_SEARCH_URL`` to a URL template containing ``{query}`` and
    ``{limit}``, and optionally ``BOXZ_SEARCH_KEY_ENV`` to the *name* of an
    environment variable holding the API key.  The key is read at call time and
    never logged, stored or echoed.  This is the extension point for Brave,
    Tavily, SearXNG, or a self-hosted instance.
    """

    name = "http"

    def __init__(self, url_template: Optional[str] = None,
                 key_env: Optional[str] = None) -> None:
        self.url_template = url_template or os.environ.get("BOXZ_SEARCH_URL", "")
        self.key_env = key_env or os.environ.get("BOXZ_SEARCH_KEY_ENV", "")

    def available(self) -> Tuple[bool, str]:
        if not self.url_template:
            return False, "BOXZ_SEARCH_URL is not set"
        if self.key_env and not os.environ.get(self.key_env):
            return False, f"environment variable {self.key_env} is empty"
        return True, ""

    def _headers(self) -> Dict[str, str]:
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        if self.key_env:
            headers["Authorization"] = "Bearer " + os.environ.get(self.key_env, "")
        return headers

    def search(self, query: str, limit: int = 4) -> List[dict]:
        url = self.url_template.format(query=urllib.parse.quote(query),
                                       limit=limit)
        req = urllib.request.Request(url, headers=self._headers())
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            data = json.loads(resp.read(MAX_PAGE_BYTES).decode("utf-8", "replace"))
        items = data.get("results") or data.get("web", {}).get("results") or []
        out = []
        for item in items[:limit]:
            if not isinstance(item, dict):
                continue
            out.append({
                "title": item.get("title", ""),
                "url": item.get("url") or item.get("link", ""),
                "snippet": item.get("description") or item.get("snippet", ""),
                "provider": self.name,
            })
        return out

    def fetch(self, url: str) -> str:
        return _http_get(url)


def available_providers() -> List[SearchProvider]:
    """Every provider whose configuration is present."""
    out: List[SearchProvider] = []
    for cls in (HttpProvider, WikipediaProvider):
        try:
            provider = cls()
        except Exception:                     # pragma: no cover - defensive
            continue
        ok, _ = provider.available()
        if ok:
            out.append(provider)
    return out


def default_provider() -> SearchProvider:
    """The provider to use: explicit env choice, else the first available."""
    wanted = os.environ.get("BOXZ_SEARCH_PROVIDER", "").strip().lower()
    providers = available_providers()
    if wanted:
        for p in providers:
            if p.name == wanted:
                return p
    return providers[0] if providers else NullProvider()


# ---------------------------------------------------------------- extraction
_SCRIPT = re.compile(r"<(script|style|noscript|svg|nav|footer|header)\b.*?</\1>",
                     re.I | re.S)
_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"[ \t\r\f\v]+")
_BLANKS = re.compile(r"\n{3,}")


def extract_text(raw: str, limit: int = MAX_TEXT_CHARS) -> str:
    """Readable prose from HTML or plain text.  Drops chrome, keeps sentences."""
    if not raw:
        return ""
    text = raw
    if "<" in text and ">" in text:
        text = _SCRIPT.sub(" ", text)
        text = re.sub(r"<br\s*/?>|</p>|</div>|</li>", "\n", text, flags=re.I)
        text = _TAG.sub(" ", text)
        text = html.unescape(text)
    text = _WS.sub(" ", text)
    text = _BLANKS.sub("\n\n", text)
    return text.strip()[:limit]


def _sentences(text: str) -> List[str]:
    parts = re.split(r"(?<=[.!?])\s+", text)
    return [p.strip() for p in parts if 40 <= len(p.strip()) <= 400]


def _fingerprint(sentence: str) -> str:
    """Cheap near-duplicate key: lowercase, alphanumeric words only, first 12."""
    words = re.findall(r"[a-z0-9]+", sentence.lower())[:12]
    return hashlib.sha1(" ".join(words).encode("utf-8")).hexdigest()


# -------------------------------------------------------------- query design
_QUERY_TEMPLATES = {
    "mechanics": "{topic} video game mechanics",
    "physics": "{topic} gravity jumping physics game design",
    "enemies": "{topic} enemy behaviour game design patterns",
    "level": "{topic} level design principles",
    "objective": "{topic} win condition game objective design",
    "general": "{topic} game design",
}


def build_queries(topic: str, needs: Optional[Sequence[str]] = None,
                  max_queries: int = MAX_QUERIES) -> List[str]:
    """Turn a topic and the things we are missing into specific queries.

    ``needs`` are gap names ("mechanics", "enemies", ...).  With no needs we
    ask the general question only, because a request that does not know what it
    is missing should not fan out into five searches.
    """
    topic = " ".join((topic or "").split())
    if not topic:
        return []
    keys = [n for n in (needs or ["general"]) if n in _QUERY_TEMPLATES]
    if not keys:
        keys = ["general"]
    out: List[str] = []
    for key in keys[:max_queries]:
        q = _QUERY_TEMPLATES[key].format(topic=topic)
        if q not in out:
            out.append(q)
    return out


# ------------------------------------------------------------------ summary
_MECHANIC_WORDS = re.compile(
    r"\b(jump(?:ing)?|gravity|collision|platform(?:s)?|double jump|coyote time|"
    r"enem(?:y|ies)|patrol(?:ling)?|chase|health|damage|collect(?:ible)?s?|coins?|"
    r"score|lives|checkpoint|respawn|power-?up|level design|difficulty|"
    r"camera|scroll(?:ing)?|tile(?:s|map)?|parallax|animation)\b", re.I)
_VALUE_WORDS = re.compile(
    r"\b(?:gravity|jump (?:height|force)|speed|frame rate|fps|tile size|"
    r"coyote time|jump buffer)\b[^.]{0,60}?\b(\d+(?:\.\d+)?)\s*"
    r"(px|pixels|units|m/s|per second|ms)?", re.I)


def summarise(topic: str, texts: Sequence[Tuple[str, str, str]],
              assumptions: Optional[Sequence[str]] = None) -> Specification:
    """Build the bounded spec from ``(url, title, text)`` triples.

    Only sentences that mention a mechanic survive, which is what keeps the
    output small enough for a 512-token context and stops a page of history
    from becoming "research findings".
    """
    spec = Specification(topic=topic)
    seen: Dict[str, str] = {}
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    for url, title, text in texts:
        for sentence in _sentences(text):
            if not _MECHANIC_WORDS.search(sentence):
                continue
            fp = _fingerprint(sentence)
            if fp in seen:
                continue
            seen[fp] = url
            for mention in _MECHANIC_WORDS.findall(sentence):
                mech = mention.lower()
                if mech not in spec.mechanics:
                    spec.mechanics.append(mech)
            for m in _VALUE_WORDS.finditer(sentence):
                key = m.group(0).split()[0].lower()
                spec.values.setdefault(key, m.group(1))
            spec.findings.append(Finding(
                claim=sentence.strip(), url=url, title=title,
                kind="source", retrieved_at=now,
                reliability=0.6 if "wikipedia" in url else 0.5,
                excerpt=sentence.strip()[:200]))
            if len(spec.findings) >= 40:
                break
        if len(spec.findings) >= 40:
            break

    if spec.mechanics and not spec.objective:
        spec.objective = ("reach the goal while avoiding damage"
                          if any("enem" in m for m in spec.mechanics)
                          else "reach the goal")
        # An inference from sourced mechanics is an assumption, not a claim
        # anyone made: the cited page never said "reach the goal".
        spec.findings.append(Finding(
            claim=f"objective inferred from mechanics {spec.mechanics[:4]}",
            url="", title="", kind="assumption"))

    for a in assumptions or ():
        spec.findings.append(Finding(claim=a, url="", title="", kind="assumption"))

    if not spec.mechanics:
        spec.unresolved.append("no mechanic information could be extracted")
        spec.findings.append(Finding(
            claim="research produced no usable mechanic statements",
            url="", title="", kind="unknown"))
    return spec


# ------------------------------------------------------------------- engine
class ResearchEngine:
    """Runs the pipeline.  Injected provider, injected clock, no globals."""

    def __init__(self, provider: Optional[SearchProvider] = None,
                 max_pages: int = MAX_PAGES,
                 max_queries: int = MAX_QUERIES,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self.provider = provider or default_provider()
        self.max_pages = max_pages
        self.max_queries = max_queries
        self._sleep = sleep

    # -- availability ----------------------------------------------------
    def available(self) -> Tuple[bool, str]:
        return self.provider.available()

    # -- the pipeline ----------------------------------------------------
    def investigate(self, topic: str,
                    needs: Optional[Sequence[str]] = None,
                    explicit_queries: Optional[Sequence[str]] = None) -> ResearchResult:
        started = time.time()
        ok, reason = self.available()
        result = ResearchResult(topic=topic, available=ok, reason=reason)
        if not ok:
            result.errors.append(
                "no search provider is reachable, so research was not attempted")
            result.elapsed_ms = int((time.time() - started) * 1000)
            return result

        queries = list(explicit_queries or []) or build_queries(
            topic, needs, self.max_queries)
        result.queries = queries

        # 1. search ----------------------------------------------------
        hits: List[dict] = []
        failures = 0
        for query in queries:
            try:
                found = self.provider.search(query, MAX_RESULTS_PER_QUERY)
            except Exception as exc:
                failures += 1
                result.errors.append(f"search failed for {query!r}: {exc}")
                continue
            for hit in found:
                if hit.get("url") and hit["url"] not in {h["url"] for h in hits}:
                    hit["query"] = query
                    hits.append(hit)
            self._sleep(0.2)          # be a good citizen
        result.results = hits
        if failures == len(queries) and not hits:
            # every query failed: the network is not usable here.  Reporting
            # "no results" would be a lie; say the provider is unreachable.
            result.available = False
            result.reason = ("the search provider is configured but unreachable "
                             "from this environment")
            result.spec = None
            result.elapsed_ms = int((time.time() - started) * 1000)
            return result

        # 2. fetch + extract -------------------------------------------
        texts: List[Tuple[str, str, str]] = []
        for hit in hits[: self.max_pages]:
            body = ""
            for attempt in range(RETRIES + 1):
                try:
                    body = self.provider.fetch(hit["url"])
                    break
                except Exception as exc:
                    if attempt == RETRIES:
                        result.errors.append(f"fetch failed {hit['url']}: {exc}")
            if not body:
                continue
            text = extract_text(body)
            # A short page can still be the most useful one: a stub page in a
            # test, or a one-paragraph article.  The gate is "did we get a
            # sentence or two", not "is this a long document".
            if len(text) < 40:
                continue
            result.pages.append(hit["url"])
            texts.append((hit["url"], hit.get("title", ""), text))

        if not texts:
            result.errors.append("no page yielded readable text")
            result.spec = summarise(topic, [], assumptions=[])
            result.elapsed_ms = int((time.time() - started) * 1000)
            return result

        # 3. understand ------------------------------------------------
        result.spec = summarise(topic, texts)
        result.elapsed_ms = int((time.time() - started) * 1000)
        return result
