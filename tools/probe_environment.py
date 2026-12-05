"""Probe what this environment can actually do, and record the answer.

Two of the D1 requirements cannot be satisfied from code alone: live research
needs the network, and browser verification needs a real browser.  Rather than
assert either in prose, this tool *tests the environment* and writes the result
to a JSON record, so "unavailable" is a measured fact with a timestamp rather
than a claim in a document.

Usage::

    PYTHONPATH=. python3 tools/probe_environment.py --out reports/environment.json

Exit code is always 0: this is a measurement, not a gate.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import socket
import subprocess
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))


#: Hosts the research provider abstraction is meant to reach.  A failure here is
#: evidence about the sandbox, not about the provider code.
RESEARCH_HOSTS = ("en.wikipedia.org", "api.search.brave.com", "api.tavily.com")


def _tcp(host: str, port: int = 443, timeout: float = 6.0) -> dict:
    started = time.time()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return {"host": host, "ok": True,
                    "ms": int((time.time() - started) * 1000)}
    except Exception as exc:
        return {"host": host, "ok": False, "error": f"{type(exc).__name__}: {exc}"}


def _tls(host: str, timeout: float = 8.0) -> dict:
    """A real HTTPS request, because TCP can succeed where TLS is intercepted."""
    import urllib.error
    import urllib.request
    started = time.time()
    try:
        req = urllib.request.Request(f"https://{host}/",
                                     headers={"User-Agent": "BoxzEnvProbe/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return {"host": host, "ok": True, "status": resp.status,
                    "ms": int((time.time() - started) * 1000)}
    except Exception as exc:
        return {"host": host, "ok": False, "error": f"{type(exc).__name__}: {exc}"}


def probe_research() -> dict:
    from boxz.plan.research import ResearchEngine, WikipediaProvider
    provider = WikipediaProvider()
    ok, why = provider.reachable()
    engine = ResearchEngine(provider)
    result = engine.investigate("platform game", ["mechanics"])
    return {
        "tcp": [_tcp(h) for h in RESEARCH_HOSTS],
        "tls": [_tls(h) for h in RESEARCH_HOSTS],
        "provider_configured": provider.available()[0],
        "provider_reachable": ok,
        "provider_reason": why,
        "engine_available": result.available,
        "engine_reason": result.reason,
        "engine_pages": len(result.pages),
        "engine_errors": result.errors[:3],
        #: The honest conclusion: a provider that cannot be reached has not been
        #: tested against a live endpoint, no matter how good its unit tests.
        "live_research_verified": bool(ok and result.available and result.pages),
    }


def probe_browser() -> dict:
    """Look for something that is actually a browser rendering engine."""
    import json as _json
    candidates = {
        "chromium": ["chromium", "chromium-browser", "chrome", "google-chrome"],
        "firefox": ["firefox"],
    }
    found = {}
    for name, binaries in candidates.items():
        for binary in binaries:
            path = shutil.which(binary)
            if path:
                found[name] = path
                break
    caches = []
    for base in (pathlib.Path.home() / ".cache" / "ms-playwright",
                 pathlib.Path("/root/.cache/ms-playwright")):
        try:
            if base.exists():
                caches.extend(str(p) for p in base.iterdir())
        except (PermissionError, OSError):
            # Another user's cache is not evidence about this environment.
            continue
    # jsdom is a DOM implementation, not a rendering engine: it has no layout,
    # no paint and no computed pixels.  It is listed so nobody mistakes it for
    # a browser.
    jsdom = None
    probe_dir = pathlib.Path(__file__).resolve().parents[1] / "tools" / "browser_probe"
    pkg = probe_dir / "node_modules" / "jsdom" / "package.json"
    if pkg.exists():
        try:
            jsdom = _json.loads(pkg.read_text())["version"]
        except Exception:
            jsdom = "present"
    return {
        "binaries": found,
        "playwright_cache": caches,
        "jsdom_version": jsdom,
        "jsdom_is_a_browser": False,
        #: True only if a real rendering engine exists AND was exercised.
        "real_browser_verified": False,
        "reason": ("no chromium/firefox binary and no downloaded Playwright "
                   "browser; the sandbox blocks the download host"
                   if not found else
                   "a browser binary exists but has not been driven here"),
    }


def probe_playwright_download() -> dict:
    """Can a browser be installed?  Measured, because the answer gates task 7."""
    attempts = []
    for host in ("cdn.playwright.dev", "playwright.azureedge.net",
                 "storage.googleapis.com"):
        attempts.append(_tls(host))
    return {"hosts": attempts,
            "installable": any(a.get("ok") for a in attempts)}


def probe_gpu() -> dict:
    try:
        import torch
        return {"torch": torch.__version__,
                "cuda_available": bool(torch.cuda.is_available())}
    except Exception as exc:
        return {"torch": None, "error": f"{type(exc).__name__}: {exc}"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="reports/environment.json")
    args = ap.parse_args()

    report = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "python": sys.version.split()[0],
        "research": probe_research(),
        "browser": probe_browser(),
        "playwright_download": probe_playwright_download(),
        "gpu": probe_gpu(),
    }
    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n")

    r, b = report["research"], report["browser"]
    print(f"live research verified : {r['live_research_verified']}")
    print(f"  provider reachable   : {r['provider_reachable']} ({r['provider_reason'][:60]})")
    print(f"real browser verified  : {b['real_browser_verified']}")
    print(f"  browser binaries     : {sorted(b['binaries']) or 'none'}")
    print(f"  jsdom (not a browser): {b['jsdom_version']}")
    print(f"  installable          : {report['playwright_download']['installable']}")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
