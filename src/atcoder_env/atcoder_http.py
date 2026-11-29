"""Read-only HTTP access using the online-judge-tools authentication store."""

from __future__ import annotations

import warnings
from http.cookiejar import LWPCookieJar
from urllib.parse import urlsplit

import requests
from onlinejudge import utils as oj_utils

from atcoder_env import __version__
from atcoder_env.external import SOURCE_URL

ATCODER_HOSTS = frozenset({"atcoder.jp", "img.atcoder.jp"})
AUTH_HELP = (
    "Check the URL, publication, contest registration, and authentication. "
    "Run `oj login --check https://atcoder.jp/`; if necessary, sign in in "
    "host Firefox and rerun `python3 scripts/login_from_firefox.py` on the host."
)


def _atcoder_cookies(host: str) -> LWPCookieJar:
    """Load only cookies that a browser could send to this official host."""
    jar = LWPCookieJar(str(oj_utils.default_cookie_path))
    try:
        # Malformed LWP records can include cookie values in parser warnings.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            jar.load(ignore_discard=True)
    except FileNotFoundError:
        pass
    except OSError:
        raise ValueError(
            "Could not read the stored oj cookies. Re-import the AtCoder session with "
            "python3 scripts/login_from_firefox.py on the host, then retry."
        ) from None
    for cookie in list(jar):
        domain = cookie.domain.lower().lstrip(".")
        # Python's default cookie policy may send host-only cookies to subdomains.
        # Enforce the browser's host-only restriction before handing the jar to requests.
        matches = domain == host or (cookie.domain_specified and host.endswith("." + domain))
        if domain not in ATCODER_HOSTS or not matches or cookie.is_expired():
            jar.clear(cookie.domain, cookie.path, cookie.name)
    return jar


def get_atcoder(url: str, *, timeout: tuple[int, int]) -> requests.Response:
    """Stream from an official HTTPS host without following redirects or writing cookies."""
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc not in ATCODER_HOSTS:
        raise ValueError("Only official AtCoder HTTPS hosts are allowed")
    return requests.get(
        url,
        cookies=_atcoder_cookies(parsed.netloc),
        timeout=timeout,
        stream=True,
        allow_redirects=False,
        headers={"User-Agent": f"atcoder-environment/{__version__} (+{SOURCE_URL})"},
    )
