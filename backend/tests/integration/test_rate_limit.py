from collections.abc import Iterator

import pytest
import respx
from fastapi.testclient import TestClient

from app.core.rate_limit import RateLimiter, client_key
from app.main import create_app
from app.providers.registry import ProviderRegistry
from tests.conftest import FakePriceProvider, test_settings
from tests.integration.conftest import NOW

PRICES = "/api/v1/assets/BIST:THYAO/prices?interval=1d&range=1mo"
ANALYSIS = "/api/v1/assets/BIST:THYAO/analysis"
ORIGIN = "http://localhost:8081"


@pytest.fixture
def client(mocked: respx.MockRouter, fake_provider: FakePriceProvider) -> Iterator[TestClient]:
    app = create_app(
        test_settings(rate_limit_per_minute=5, rate_limit_analysis_per_minute=2),
        registry=ProviderRegistry([fake_provider]),
        llm=None,
        clock=lambda: NOW,
    )
    with TestClient(app) as c:
        yield c


def test_bucket_refills_over_time() -> None:
    now = 0.0
    limiter = RateLimiter(60, now=lambda: now)
    assert all(limiter.retry_after("a") == 0 for _ in range(60))
    assert limiter.retry_after("a") == pytest.approx(1.0)
    assert limiter.retry_after("b") == 0  # separate client
    now = 2.0
    assert [limiter.retry_after("a") == 0 for _ in range(3)] == [True, True, False]


def test_old_clients_are_forgotten() -> None:
    limiter = RateLimiter(1, now=lambda: 0.0, size=2)
    for key in ("a", "b", "c"):
        assert limiter.retry_after(key) == 0
    assert limiter.retry_after("a") == 0  # evicted, starts over: memory stays bounded


@pytest.mark.parametrize(
    ("host", "key"),
    [
        ("192.168.1.5", "192.168.1.5"),
        ("2001:db8:1:2:aaaa::1", "2001:db8:1:2::/64"),
        ("::ffff:10.0.0.1", "10.0.0.1"),
        ("testclient", "testclient"),
        (None, "unknown"),
    ],
)
def test_client_key(host: str | None, key: str) -> None:
    assert client_key(host) == key


def test_general_limit_returns_the_error_envelope(client: TestClient) -> None:
    assert [client.get(PRICES).status_code for _ in range(5)] == [200] * 5
    blocked = client.get(PRICES, headers={"Origin": ORIGIN})
    assert blocked.status_code == 429
    error = blocked.json()["error"]
    assert error["code"] == "TOO_MANY_REQUESTS"
    assert error["request_id"] == blocked.headers["X-Request-ID"]
    assert int(blocked.headers["Retry-After"]) == error["details"]["retry_after_seconds"] >= 1
    assert blocked.headers["access-control-allow-origin"] == ORIGIN
    forged = client.get(PRICES, headers={"X-Forwarded-For": "203.0.113.9"})
    assert forged.status_code == 429
    assert client.get("/api/v1/health").status_code == 200  # probes are exempt


def test_analysis_has_a_stricter_limit(client: TestClient) -> None:
    assert [client.get(ANALYSIS).status_code for _ in range(3)] == [200, 200, 429]
    assert client.get(PRICES).status_code == 200
