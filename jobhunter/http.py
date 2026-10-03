import logging
import time
from urllib.parse import urlparse

import httpx2 as httpx  # requests/urllib3 blokuje CloudFront na kariérních webech firem (TLS otisk)

import config

log = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/128.0 Safari/537.36"
)
RETRY_STATUSES = {429, 500, 502, 503, 504}
RETRIES = 3


class Http:
    """HTTP klient s retry, timeoutem a zpožděním mezi requesty na stejný host."""

    def __init__(self, delay: float = config.REQUEST_DELAY):
        self.delay = delay
        self._last: dict[str, float] = {}
        self.client = httpx.Client(
            headers={"User-Agent": USER_AGENT, "Accept-Language": "cs,en;q=0.8"},
            timeout=config.REQUEST_TIMEOUT,
            follow_redirects=True,
            limits=httpx.Limits(max_connections=10),
        )

    def _throttle(self, url: str) -> None:
        host = urlparse(url).netloc
        wait = self._last.get(host, 0) + self.delay - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._last[host] = time.monotonic()

    def request(self, method: str, url: str, **kw) -> httpx.Response:
        for attempt in range(RETRIES + 1):
            self._throttle(url)
            try:
                resp = self.client.request(method, url, **kw)
            except httpx.TransportError:
                if attempt == RETRIES:
                    raise
            else:
                if resp.status_code not in RETRY_STATUSES or attempt == RETRIES:
                    resp.raise_for_status()
                    return resp
            time.sleep(2 ** attempt)
        raise AssertionError("unreachable")

    def get(self, url: str, **kw) -> httpx.Response:
        return self.request("GET", url, **kw)

    def post(self, url: str, **kw) -> httpx.Response:
        return self.request("POST", url, **kw)
