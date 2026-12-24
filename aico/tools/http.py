"""HTTP helpers with retries."""

from __future__ import annotations

import httpx

from aico.retry import retry_call
from aico.security import assert_public_http_url

USER_AGENT = "ZyberTeamResearch/0.2 (https://github.com/anmolpreetsran177-ui/zyber-team; personal research bot) python-httpx"
BROWSER_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
)


def get_text(
    url: str,
    *,
    timeout: float = 20.0,
    check_public: bool = True,
    user_agent: str | None = None,
) -> str:
    if check_public:
        assert_public_http_url(url)
    headers = {"User-Agent": user_agent or USER_AGENT, "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}

    def _call() -> str:
        with httpx.Client(timeout=timeout, follow_redirects=True, headers=headers) as client:
            response = client.get(url)
            response.raise_for_status()
            return response.text

    return retry_call(_call, attempts=3, what=f"GET {url}")


def get_json(url: str, *, timeout: float = 20.0) -> object:
    assert_public_http_url(url)

    def _call() -> object:
        with httpx.Client(timeout=timeout, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
            response = client.get(url)
            response.raise_for_status()
            return response.json()

    return retry_call(_call, attempts=4, base_delay=1.0, what=f"GET JSON {url}")
