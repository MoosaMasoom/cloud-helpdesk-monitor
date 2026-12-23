"""HTTP health checks with an injectable checker.

Production code uses ``urllib``; tests (and the demo) pass a fake checker, so
the test suite never touches the network and stays fast and deterministic.
"""
from __future__ import annotations

import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable

from .models import CheckResult, Endpoint, utcnow

# A checker returns (status_code, latency_ms). It may raise OSError/URLError.
Checker = Callable[[Endpoint], tuple[int, float]]


def urllib_checker(endpoint: Endpoint) -> tuple[int, float]:
    """Real checker: GET the URL, measure latency, return the status code.

    HTTP error statuses (404, 503, ...) are *results*, not exceptions, so
    they are returned like any other status. Only transport failures raise.
    """
    request = urllib.request.Request(
        endpoint.url, headers={"User-Agent": "cloud-helpdesk-monitor/1.0"}
    )
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=endpoint.timeout_seconds) as resp:
            resp.read(512)  # enough to confirm the body is flowing; don't download it all
            return resp.status, (time.perf_counter() - start) * 1000
    except urllib.error.HTTPError as exc:
        return exc.code, (time.perf_counter() - start) * 1000


def check_endpoint(endpoint: Endpoint, checker: Checker = urllib_checker) -> CheckResult:
    try:
        status_code, latency_ms = checker(endpoint)
    except Exception as exc:  # transport failure, DNS, timeout, TLS, ...
        return CheckResult(
            name=endpoint.name, url=endpoint.url, ok=False,
            error=f"{type(exc).__name__}: {exc}", checked_at=utcnow(),
        )
    ok = status_code == endpoint.expected_status
    return CheckResult(
        name=endpoint.name, url=endpoint.url, ok=ok, status_code=status_code,
        latency_ms=round(latency_ms, 1),
        error=None if ok else f"expected HTTP {endpoint.expected_status}, got {status_code}",
        checked_at=utcnow(),
    )


def check_all(endpoints: Iterable[Endpoint], checker: Checker = urllib_checker) -> list[CheckResult]:
    return [check_endpoint(ep, checker) for ep in endpoints]


def uptime_percent(results: Iterable[CheckResult]) -> float | None:
    results = list(results)
    if not results:
        return None
    return round(100.0 * sum(r.ok for r in results) / len(results), 1)
