"""Research: providers, bounded retrieval, provenance, and honest failure."""
from __future__ import annotations

import json
import os

import pytest

from boxz.plan import (ResearchEngine, ResearchResult, SearchProvider,
                       Specification, build_queries, default_provider,
                       extract_text, summarise)
from boxz.plan.research import Finding, HttpProvider, NullProvider, WikipediaProvider


PAGE = """<html><head><style>body{color:red}</style>
<script>var secret=1;</script></head><body>
<nav>Home | About | Contact</nav>
<h1>Platform game</h1>
<p>A platform game is a video game in which the player jumps between
platforms and avoids enemies. Gravity pulls the character down and collision
with a platform stops the fall.</p>
<p>Most platformers use coyote time of about 100 ms so a late jump still works.</p>
<footer>Privacy policy</footer></body></html>"""


class StubProvider(SearchProvider):
    name = "stub"

    def __init__(self, pages=2, fail_search=False, fail_fetch=False):
        self.pages = pages
        self.fail_search = fail_search
        self.fail_fetch = fail_fetch
        self.searches = []

    def available(self):
        return True, ""

    def search(self, query, limit=4):
        self.searches.append(query)
        if self.fail_search:
            raise OSError("network down")
        return [{"title": f"p{i}", "url": f"https://example.invalid/{i}",
                 "snippet": "x"} for i in range(self.pages)]

    def fetch(self, url):
        if self.fail_fetch:
            raise OSError("blocked")
        return PAGE


# ------------------------------------------------------------------ queries
def test_queries_are_specific_to_the_gap():
    qs = build_queries("2D platformer", ["mechanics", "physics"])
    assert len(qs) == 2
    assert all("2D platformer" in q for q in qs)
    assert any("physics" in q for q in qs)


def test_queries_are_bounded():
    qs = build_queries("x", ["mechanics", "physics", "enemies", "level",
                             "objective"], max_queries=3)
    assert len(qs) == 3


def test_empty_topic_asks_nothing():
    assert build_queries("") == []


# --------------------------------------------------------------- extraction
def test_extraction_drops_scripts_nav_and_footers():
    text = extract_text(PAGE)
    assert "secret" not in text
    assert "Home | About" not in text
    assert "Privacy policy" not in text
    assert "platforms and avoids enemies" in text


def test_extraction_is_byte_bounded():
    assert len(extract_text("<p>" + "x" * 50_000 + "</p>", limit=100)) <= 100


# --------------------------------------------------------------- provenance
def test_a_sourced_finding_requires_a_url():
    with pytest.raises(ValueError):
        Finding(claim="gravity exists", url="", kind="source")


def test_an_assumption_needs_no_url():
    f = Finding(claim="assuming 3 lives", url="", kind="assumption")
    assert f.kind == "assumption"


def test_summary_keeps_provenance_per_claim():
    spec = summarise("platformer", [("https://en.wikipedia.org/wiki/X", "X", PAGE)])
    assert spec.sourced >= 1
    for f in spec.claims_of("source"):
        assert f.url == "https://en.wikipedia.org/wiki/X"
        assert f.retrieved_at
        assert f.excerpt


def test_summary_deduplicates_repeated_sentences():
    doubled = PAGE.replace("</body>", "<p>A platform game is a video game in "
                            "which the player jumps between platforms and avoids "
                            "enemies. Gravity pulls the character down and "
                            "collision with a platform stops the fall.</p></body>")
    spec = summarise("platformer", [("https://e.invalid/a", "a", doubled)])
    claims = [f.claim for f in spec.claims_of("source")]
    assert len(claims) == len(set(claims))


def test_summary_is_bounded_for_a_small_context():
    big = PAGE * 40
    spec = summarise("platformer", [("https://e.invalid/a", "a", big)])
    assert len(spec.render()) <= 600
    assert len(spec.findings) <= 40


def test_inference_is_labelled_as_an_assumption():
    spec = summarise("platformer", [("https://e.invalid/a", "a", PAGE)])
    assert spec.objective
    assert all(f.kind != "source" or f.url
               for f in spec.findings), "an inference is never dressed as sourced"


def test_no_mechanics_means_unresolved_not_invented():
    spec = summarise("mystery", [("https://e.invalid/a", "a", "<p>hello there.</p>")])
    assert spec.unresolved
    assert spec.claims_of("unknown")


# ------------------------------------------------------------------ engine
def test_pipeline_runs_end_to_end():
    engine = ResearchEngine(StubProvider(pages=2), sleep=lambda s: None)
    result = engine.investigate("platformer", ["mechanics"])
    assert result.available
    assert result.queries
    assert result.pages
    assert result.spec is not None
    assert result.spec.sourced >= 1


def test_retrieval_is_capped():
    engine = ResearchEngine(StubProvider(pages=50), max_pages=3,
                            sleep=lambda s: None)
    result = engine.investigate("platformer", ["mechanics"])
    assert len(result.pages) <= 3


def test_fetch_failures_are_recorded_not_hidden():
    engine = ResearchEngine(StubProvider(fail_fetch=True), sleep=lambda s: None)
    result = engine.investigate("platformer", ["mechanics"])
    assert result.errors
    assert not result.pages


def test_total_search_failure_means_unavailable_not_empty():
    """A dead network must not look like 'the web has nothing to say'."""
    engine = ResearchEngine(StubProvider(fail_search=True), sleep=lambda s: None)
    result = engine.investigate("platformer", ["mechanics"])
    assert result.available is False
    assert "unreachable" in result.reason
    assert result.spec is None


def test_null_provider_never_invents():
    result = ResearchEngine(NullProvider()).investigate("anything")
    assert result.available is False
    assert result.spec is None
    assert result.errors


def test_provider_is_pluggable():
    assert isinstance(default_provider(), SearchProvider)


def test_http_provider_reports_missing_configuration(monkeypatch):
    monkeypatch.delenv("BOXZ_SEARCH_URL", raising=False)
    ok, why = HttpProvider().available()
    assert not ok and "BOXZ_SEARCH_URL" in why


def test_http_provider_names_the_missing_key_variable(monkeypatch):
    monkeypatch.setenv("BOXZ_SEARCH_URL", "https://api.example/search?q={query}")
    monkeypatch.setenv("BOXZ_SEARCH_KEY_ENV", "BOXZ_TEST_KEY")
    monkeypatch.delenv("BOXZ_TEST_KEY", raising=False)
    ok, why = HttpProvider().available()
    assert not ok and "BOXZ_TEST_KEY" in why


def test_no_credential_literal_is_embedded_in_the_source():
    """A key must come from the environment, never from the code."""
    from pathlib import Path
    src = Path("boxz/plan/research.py").read_text()
    for bad in ("api_key=", "Bearer ey", "sk-", "AIza"):
        assert bad not in src


def test_wikipedia_provider_uses_the_public_api():
    p = WikipediaProvider()
    assert p.API.startswith("https://en.wikipedia.org/w/api.php")
    assert p.requires_key is False
