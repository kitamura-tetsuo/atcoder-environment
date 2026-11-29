"""Verify task downloads use oj authentication without leaking or changing it."""

from __future__ import annotations

import http.cookiejar
import time
import warnings

import pytest
import requests

from atcoder_env import atcoder_http, constraints, official_corpus

URL = "https://atcoder.jp/contests/abc001/tasks/abc001_1"
ENGLISH_URL = URL + "?lang=en"
PAGE = b'<html><span class="lang-en">Fixture statement</span></html>'
SESSION = "test-session-only"


def make_cookie(name, value, *, domain="atcoder.jp", expires=None):
    return http.cookiejar.Cookie(
        version=0,
        name=name,
        value=value,
        port=None,
        port_specified=False,
        domain=domain,
        domain_specified=domain.startswith("."),
        domain_initial_dot=domain.startswith("."),
        path="/",
        path_specified=True,
        secure=True,
        expires=int(time.time()) + 3600 if expires is None else expires,
        discard=False,
        comment=None,
        comment_url=None,
        rest={"HttpOnly": None},
        rfc2109=False,
    )


def save_cookies(path, *cookies):
    jar = http.cookiejar.LWPCookieJar(str(path))
    for cookie in cookies:
        jar.set_cookie(cookie)
    jar.save(ignore_discard=True, ignore_expires=True)
    path.chmod(0o600)


@pytest.fixture
def cookie_path(tmp_path, monkeypatch):
    path = tmp_path / "cookie.jar"
    monkeypatch.setattr(atcoder_http.oj_utils, "default_cookie_path", path)
    return path


def install_transport(monkeypatch, responder):
    """Inspect real prepared requests while replacing the HTTP transport only."""
    calls = []

    def send(adapter, request, **kwargs):
        calls.append((request, kwargs))
        status, body, headers = responder(request)
        response = requests.Response()
        response.status_code = status
        response.url = request.url
        response.request = request
        response.headers.update(headers)
        response._content = body
        response._content_consumed = True
        return response

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
    return calls


def test_auth_required_page_uses_existing_oj_session(cookie_path, monkeypatch):
    def responder(request):
        authenticated = request.headers.get("Cookie") == f"REVEL_SESSION={SESSION}"
        return (200, PAGE, {}) if authenticated else (404, b"Not found", {})

    calls = install_transport(monkeypatch, responder)
    with pytest.raises(ValueError, match="404"):
        constraints.fetch_statement(URL)
    save_cookies(cookie_path, make_cookie("REVEL_SESSION", SESSION))
    assert constraints.fetch_statement(URL) == PAGE
    assert [request.url for request, _ in calls] == [ENGLISH_URL, ENGLISH_URL]
    assert "Cookie" not in calls[0][0].headers
    assert calls[1][0].headers["Cookie"] == f"REVEL_SESSION={SESSION}"


def test_public_page_without_cookie_file_remains_available(cookie_path, monkeypatch):
    calls = install_transport(monkeypatch, lambda request: (200, PAGE, {}))
    assert constraints.fetch_statement(URL) == PAGE
    assert "Cookie" not in calls[0][0].headers
    assert not cookie_path.exists()


def test_cookie_scope_expiry_and_existing_file_are_preserved(cookie_path, monkeypatch):
    save_cookies(
        cookie_path,
        make_cookie("REVEL_SESSION", SESSION),
        make_cookie("ATCODER_TEST", "valid-dotted-domain", domain=".atcoder.jp"),
        make_cookie("OTHER", "other-service-secret", domain="codeforces.com"),
        make_cookie("WRONG", "lookalike-secret", domain="atcoder.jp.example.org"),
        make_cookie("SUB", "subdomain-secret", domain="other.atcoder.jp"),
        make_cookie("BROAD", "superdomain-secret", domain=".jp"),
        make_cookie("EXPIRED", "expired-secret", expires=int(time.time()) - 60),
    )
    before = cookie_path.read_bytes()
    calls = install_transport(monkeypatch, lambda request: (200, PAGE, {}))
    assert constraints.fetch_statement(URL) == PAGE
    header = calls[0][0].headers["Cookie"]
    assert set(header.split("; ")) == {
        f"REVEL_SESSION={SESSION}",
        "ATCODER_TEST=valid-dotted-domain",
    }
    assert cookie_path.read_bytes() == before
    assert cookie_path.stat().st_mode & 0o777 == 0o600


def test_redirect_is_not_followed_and_explains_authentication(cookie_path, monkeypatch):
    save_cookies(cookie_path, make_cookie("REVEL_SESSION", SESSION))
    calls = install_transport(
        monkeypatch,
        lambda request: (302, b"", {"Location": "https://example.org/login"}),
    )
    with pytest.raises(ValueError, match="302") as error:
        constraints.fetch_statement(URL)
    assert len(calls) == 1
    assert calls[0][0].url == ENGLISH_URL
    assert "oj login --check" in str(error.value)
    assert SESSION not in str(error.value)


def test_download_retains_stream_size_and_timeout_guards(cookie_path, monkeypatch):
    monkeypatch.setattr(constraints, "MAX_HTML_BYTES", 8)
    calls = install_transport(monkeypatch, lambda request: (200, b"123456789", {}))
    with pytest.raises(ValueError, match="parsing limit"):
        constraints.fetch_statement(URL)
    assert calls[0][1]["timeout"] == (15, 30)
    assert calls[0][1]["stream"] is True


def test_malformed_cookie_file_does_not_leak_values(cookie_path, monkeypatch, capsys):
    secret = "malformed-session-do-not-disclose"
    cookie_path.write_text(
        f'#LWP-Cookies-2.0\nSet-Cookie3: REVEL_SESSION={secret}; path="/"; version=0\n',
        encoding="utf-8",
    )
    before = cookie_path.read_bytes()
    calls = install_transport(monkeypatch, lambda request: pytest.fail("Must not send request"))
    with warnings.catch_warnings(record=True) as emitted:
        warnings.simplefilter("always")
        with pytest.raises(ValueError) as error:
            constraints.fetch_statement(URL)
    output = capsys.readouterr()
    assert secret not in str(error.value) + output.out + output.err
    assert all(secret not in str(warning.message) for warning in emitted)
    assert cookie_path.read_bytes() == before
    assert calls == []


def test_unreadable_cookie_file_has_sanitized_error(cookie_path, monkeypatch):
    secret = "private-load-error-details"
    save_cookies(cookie_path, make_cookie("REVEL_SESSION", SESSION))

    def denied(*args, **kwargs):
        raise PermissionError(secret)

    monkeypatch.setattr(http.cookiejar.LWPCookieJar, "load", denied)
    calls = install_transport(monkeypatch, lambda request: pytest.fail("Must not send request"))
    with pytest.raises(ValueError) as error:
        constraints.fetch_statement(URL)
    assert secret not in str(error.value)
    assert calls == []


@pytest.mark.parametrize("status", [401, 403])
def test_access_error_suggests_login_check(cookie_path, monkeypatch, status):
    install_transport(monkeypatch, lambda request: (status, b"Access denied", {}))
    with pytest.raises(ValueError, match=str(status)) as error:
        constraints.fetch_statement(URL)
    assert "oj login --check" in str(error.value)


ARCHIVE_URL = "https://img.atcoder.jp/ahc065/test.zip"
ARCHIVE = b"fixture archive"


def test_archive_auth_required_uses_same_oj_cookie_store(cookie_path, monkeypatch):
    def responder(request):
        authenticated = request.headers.get("Cookie") == f"REVEL_SESSION={SESSION}"
        return (200, ARCHIVE, {}) if authenticated else (404, b"Not found", {})

    calls = install_transport(monkeypatch, responder)
    with pytest.raises(ValueError, match="404") as error:
        official_corpus.download_archive(ARCHIVE_URL)
    assert "oj login --check" in str(error.value)

    # A domain cookie is intentionally eligible for both official hosts.
    save_cookies(cookie_path, make_cookie("REVEL_SESSION", SESSION, domain=".atcoder.jp"))
    before = cookie_path.read_bytes()
    assert official_corpus.download_archive(ARCHIVE_URL) == ARCHIVE
    assert [request.url for request, _ in calls] == [ARCHIVE_URL, ARCHIVE_URL]
    assert "Cookie" not in calls[0][0].headers
    assert calls[1][0].headers["Cookie"] == f"REVEL_SESSION={SESSION}"
    assert calls[1][1]["timeout"] == (15, 45)
    assert calls[1][1]["stream"] is True
    assert cookie_path.read_bytes() == before


def test_host_only_session_is_not_sent_to_official_cdn(cookie_path, monkeypatch):
    save_cookies(
        cookie_path,
        make_cookie("REVEL_SESSION", SESSION),
        make_cookie("CDN", "cdn-only", domain="img.atcoder.jp"),
        make_cookie("EXPIRED", "expired-secret", domain=".atcoder.jp", expires=1),
        make_cookie("BROAD", "superdomain-secret", domain=".jp"),
        make_cookie("OTHER", "unrelated-secret", domain="example.com"),
    )
    calls = install_transport(monkeypatch, lambda request: (200, ARCHIVE, {}))
    constraints.fetch_statement(URL)
    official_corpus.download_archive(ARCHIVE_URL)
    assert calls[0][0].headers["Cookie"] == f"REVEL_SESSION={SESSION}"
    assert calls[1][0].headers["Cookie"] == "CDN=cdn-only"


def test_public_archive_with_only_host_cookie_still_downloads(cookie_path, monkeypatch):
    save_cookies(cookie_path, make_cookie("REVEL_SESSION", SESSION))
    calls = install_transport(monkeypatch, lambda request: (200, ARCHIVE, {}))
    assert official_corpus.download_archive(ARCHIVE_URL) == ARCHIVE
    assert "Cookie" not in calls[0][0].headers


def test_archive_redirect_does_not_forward_domain_cookie(cookie_path, monkeypatch):
    save_cookies(cookie_path, make_cookie("REVEL_SESSION", SESSION, domain=".atcoder.jp"))
    calls = install_transport(
        monkeypatch,
        lambda request: (302, b"", {"Location": "https://example.org/archive.zip"}),
    )
    with pytest.raises(ValueError, match="302") as error:
        official_corpus.download_archive(ARCHIVE_URL)
    assert len(calls) == 1
    assert calls[0][0].url == ARCHIVE_URL
    assert SESSION not in str(error.value)


def test_archive_retains_size_limit(cookie_path, monkeypatch):
    monkeypatch.setattr(official_corpus, "MAX_ARCHIVE_BYTES", 8)
    install_transport(monkeypatch, lambda request: (200, ARCHIVE, {}))
    with pytest.raises(ValueError, match="download cap"):
        official_corpus.download_archive(ARCHIVE_URL)


@pytest.mark.parametrize(
    "url",
    [
        "http://atcoder.jp/contests/abc001/tasks/abc001_1",
        "https://atcoder.jp.example.org/secret",
        "https://atcoder.jp@example.org/secret",
        "https://other.atcoder.jp/secret",
        "https://example.org/archive.zip",
    ],
)
def test_shared_http_rejects_untrusted_destinations(cookie_path, monkeypatch, url):
    save_cookies(cookie_path, make_cookie("REVEL_SESSION", SESSION, domain=".atcoder.jp"))
    calls = install_transport(monkeypatch, lambda request: pytest.fail("Must not send request"))
    with pytest.raises(ValueError, match="official AtCoder HTTPS"):
        atcoder_http.get_atcoder(url, timeout=(15, 30))
    assert calls == []


def test_archive_rejects_non_cdn_url(cookie_path, monkeypatch):
    calls = install_transport(monkeypatch, lambda request: pytest.fail("Must not send request"))
    with pytest.raises(ValueError, match="img.atcoder.jp"):
        official_corpus.download_archive(URL)
    assert calls == []
