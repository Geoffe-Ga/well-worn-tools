"""The clicklist skill's link checker against a real local web server: every verdict, both ways."""

from __future__ import annotations

import datetime as dt
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from clicklist_kit import links

# --- a tiny web server with the shapes the link checker must tell apart ------

PAGES: dict[str, tuple[int, dict[str, str], str]] = {
    "/good": (
        200,
        {},
        "<title>Create a role</title><h1>Create a role</h1><p id='step-3'>Body</p>",
    ),
    "/soft404": (200, {}, "<title>Page not found</title><h1>Sorry</h1>"),
    "/gone": (404, {}, "<title>Nope</title>"),
    "/removed": (410, {}, ""),
    "/teapot": (418, {}, ""),
    "/forbidden": (403, {}, "<title>Forbidden</title>"),
    "/wall": (200, {}, "<title>Just a moment...</title>"),
    "/boom": (503, {}, ""),
    "/to-home": (302, {"Location": "/"}, ""),
    "/": (200, {}, "<title>Home</title><h1>Welcome</h1>"),
    "/to-login": (302, {"Location": "/login?next=/app/x"}, ""),
    "/login": (200, {}, "<title>Sign in</title><h1>Sign in</h1>"),
    "/fix404": (200, {}, "<title>Fix 404 errors</title><h1>Fix 404 errors</h1>"),
    "/certnf": (200, {}, "<title>Certificate not found: troubleshooting</title>"),
    "/err404": (200, {}, "<title>Error 404 - Docs</title>"),
    "/ratelimit": (429, {}, "<title>Too many requests</title>"),
    "/cfwall": (403, {}, "<title>Just a moment...</title>"),
    "/proxy-says-no": (403, {"Content-Type": "application/json"}, '{"message": "not allowed"}'),
    "/unauth": (401, {}, "<title>Unauthorized</title>"),
    "/bogus-charset": (200, {}, "<title>Odd charset page</title>"),
    "/access-doc": (200, {}, "<title>Fix 'Access denied' errors</title>"),
    "/two-h1": (200, {}, "<title>T</title><h1>First</h1><p>x</p><h1>Second</h1>"),
    "/dead-end-redirect": (302, {}, "<title>Moved</title>"),
    "/spa": (
        200,
        {},
        "<title>App</title><div id='root'></div><script>var x='Create a role';</script>",
    ),
}


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        path = self.path.split("?")[0]
        if path == "/garbage":  # not HTTP at all: http.client raises BadStatusLine
            self.wfile.write(b"HELLO THERE\r\n\r\n")
            return
        status, headers, body = PAGES.get(path, (404, {}, "<title>404 Not Found</title>"))
        self.send_response(status)
        charset = "bogus" if path == "/bogus-charset" else "utf-8"
        for key, value in {"Content-Type": f"text/html; charset={charset}", **headers}.items():
            self.send_header(key, value)
        data = body.encode("utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args: Any) -> None:
        pass


@pytest.fixture(scope="session")
def site() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.fixture(autouse=True)
def _local_server_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    """The test server lives on 127.0.0.1, which real runs refuse."""
    monkeypatch.setattr(links, "ALLOW_PRIVATE_HOSTS", True)


def link(url: str, expect: list[str] | None = None, auth: bool = False, **extra: Any) -> dict[str, Any]:
    return {"url": url, "expect": expect or [], "auth": auth, "where": "test", **extra}


def verdict(lk: dict[str, Any]) -> tuple[str, str]:
    v, reason, _ = links.check_one(lk, retry_delay=0)
    return v, reason


def test_good_page_with_expected_heading(site: str) -> None:
    assert verdict(link(f"{site}/good", ["Create a role"]))[0] == "ok"


def test_missing_expect_term_is_a_mismatch(site: str) -> None:
    v, reason = verdict(link(f"{site}/good", ["Delete a role"]))
    assert v == "mismatch" and "Delete a role" in reason


def test_public_link_without_expect_terms_cannot_pass(site: str) -> None:
    assert verdict(link(f"{site}/good"))[0] == "mismatch"
    assert verdict(link(f"{site}/good", auth=True))[0] == "ok"


@pytest.mark.parametrize("path", ["/gone", "/removed", "/teapot", "/nothing-here"])
def test_dead_pages_are_broken(site: str, path: str) -> None:
    assert verdict(link(f"{site}{path}", ["x"]))[0] == "broken"


def test_soft_404_is_broken_even_with_status_200(site: str) -> None:
    v, reason = verdict(link(f"{site}/soft404", ["Sorry"]))
    assert v == "broken" and "soft 404" in reason


def test_redirect_to_home_page_is_moved(site: str) -> None:
    assert verdict(link(f"{site}/to-home", ["Welcome"]))[0] == "moved"
    # Positive control: the home page itself is fine.
    assert verdict(link(f"{site}/", ["Welcome"]))[0] == "ok"


def test_signin_redirect_passes_only_for_auth_links(site: str) -> None:
    assert verdict(link(f"{site}/to-login", auth=True))[0] == "signin"
    assert verdict(link(f"{site}/to-login", ["Settings"]))[0] == "mismatch"


def test_forbidden_and_bot_walls(site: str) -> None:
    assert verdict(link(f"{site}/forbidden", ["x"]))[0] == "blocked"
    assert verdict(link(f"{site}/wall", ["x"]))[0] == "blocked"
    assert verdict(link(f"{site}/forbidden", auth=True))[0] == "signin"


def test_server_error_after_retry(site: str) -> None:
    assert verdict(link(f"{site}/boom", ["x"]))[0] == "error"


def test_unreachable_host_is_broken() -> None:
    v, reason = verdict(link("http://127.0.0.1:9/nowhere", ["x"]))
    assert v == "broken" and reason.startswith("no answer")


def test_missing_anchor_warns_but_passes(site: str) -> None:
    v, _ = verdict(link(f"{site}/good#step-9", ["Create a role"]))
    assert v == "anchor-missing"
    assert verdict(link(f"{site}/good#step-3", ["Create a role"]))[0] == "ok"


def test_script_text_does_not_count_as_page_text(site: str) -> None:
    assert verdict(link(f"{site}/spa", ["Create a role"]))[0] == "mismatch"


MANUAL = {
    "on": dt.date.today().isoformat(),
    "how": "signed-in browser",
    "saw": "Rulesets page",
}


def test_manual_verification_rescues_blocked_and_mismatch(site: str) -> None:
    assert verdict(link(f"{site}/forbidden", ["x"], verified=MANUAL))[0] == "verified"
    assert verdict(link(f"{site}/spa", ["Create a role"], verified=MANUAL))[0] == "verified"


def test_manual_verification_rescues_a_404_only_on_auth_links(site: str) -> None:
    v, reason = verdict(link(f"{site}/gone", auth=True))
    assert v == "broken" and "check it signed in" in reason
    assert verdict(link(f"{site}/gone", auth=True, verified=MANUAL))[0] == "verified"
    assert verdict(link(f"{site}/gone", ["x"], verified=MANUAL))[0] == "broken"


def test_manual_verification_never_rescues_a_move(site: str) -> None:
    assert verdict(link(f"{site}/to-home", ["Welcome"], verified=MANUAL))[0] == "moved"


def test_check_links_dedupes_and_sorts_failures_first(site: str) -> None:
    found = [
        link(f"{site}/good", ["Create a role"]),
        {**link(f"{site}/good", ["role"]), "where": "second place"},
        link(f"{site}/gone", ["x"]),
    ]
    results = links.check_links(found, workers=2, retry_delay=0)
    assert [r.passed for r in results] == [False, True]
    assert results[1].where == ["test", "second place"]
    assert "FAIL broken" in links.format_line(results[0])
    assert "PASS ok" in links.format_line(results[1])


def test_report_problem_gates_the_build(site: str) -> None:
    found = [link(f"{site}/good", ["Create a role"])]
    now = dt.datetime.now(dt.timezone.utc)
    good = links.report(found, links.check_links(found, retry_delay=0))
    assert links.report_problem(good, found, now) is None
    assert "no link report" in str(links.report_problem(None, found, now))
    changed = [link(f"{site}/good", ["Create"])]
    assert "links changed" in str(links.report_problem(good, changed, now))
    later = now + dt.timedelta(days=8)
    assert "over 7 days old" in str(links.report_problem(good, found, later))
    assert "some links failed" in str(links.report_problem({**good, "passed": False}, found, now))
    assert "checked_at" in str(links.report_problem({**good, "checked_at": "x"}, found, now))
    naive = {**good, "checked_at": "2026-12-02T10:00:00"}
    assert "checked_at" in str(links.report_problem(naive, found, now))


def test_link_set_hash_ignores_order_and_where() -> None:
    a = [link("https://a.test/1", ["x"]), link("https://a.test/2")]
    b = [{**a[1], "where": "elsewhere"}, a[0]]
    assert links.link_set_hash(a) == links.link_set_hash(b)
    assert links.link_set_hash(a) != links.link_set_hash([a[0]])


def test_titles_that_mention_404_are_not_soft_404s(site: str) -> None:
    assert verdict(link(f"{site}/fix404", ["Fix 404 errors"]))[0] == "ok"
    assert verdict(link(f"{site}/certnf", ["Certificate not found"]))[0] == "ok"
    assert verdict(link(f"{site}/err404", ["Docs"]))[0] == "broken"


def test_auth_links_pass_only_real_signin_answers(site: str) -> None:
    assert verdict(link(f"{site}/unauth", auth=True))[0] == "signin"
    assert verdict(link(f"{site}/ratelimit", auth=True))[0] == "blocked"
    assert verdict(link(f"{site}/cfwall", auth=True))[0] == "blocked"
    assert verdict(link(f"{site}/unauth", ["x"]))[0] == "blocked"


def test_malformed_response_is_one_broken_link_not_a_crash(site: str) -> None:
    results = links.check_links(
        [link(f"{site}/garbage", ["x"]), link(f"{site}/good", ["Create a role"])],
        retry_delay=0,
    )
    assert [r.verdict for r in results] == ["broken", "ok"]
    assert results[0].reason.startswith("no answer")


def test_manual_check_never_rescues_dead_hosts_or_soft_404s(site: str) -> None:
    unreachable = link("http://127.0.0.1:9/x", auth=True, verified=MANUAL)
    assert verdict(unreachable)[0] == "broken"
    assert verdict(link(f"{site}/removed", auth=True, verified=MANUAL))[0] == "broken"
    assert verdict(link(f"{site}/soft404", auth=True, verified=MANUAL))[0] == "broken"
    assert verdict(link(f"{site}/boom", ["x"], verified=MANUAL))[0] == "error"


def test_stale_manual_check_must_be_redone(site: str) -> None:
    old = {**MANUAL, "on": (dt.date.today() - dt.timedelta(days=91)).isoformat()}
    v, reason = verdict(link(f"{site}/forbidden", ["x"], verified=old))
    assert v == "blocked" and "not from the last 90 days" in reason
    recent = {**MANUAL, "on": (dt.date.today() - dt.timedelta(days=89)).isoformat()}
    assert verdict(link(f"{site}/forbidden", ["x"], verified=recent))[0] == "verified"
    bad = {**MANUAL, "on": "not-a-date"}
    assert verdict(link(f"{site}/forbidden", ["x"], verified=bad))[0] == "blocked"


def test_private_and_metadata_hosts_are_refused(site: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(links, "ALLOW_PRIVATE_HOSTS", False)
    v, reason = verdict(link(f"{site}/good", ["Create a role"]))
    assert v == "broken" and "non-public address" in reason
    assert "169.254.169.254" in str(links.host_problem("https://169.254.169.254/x"))
    assert "10.0.0.5" in str(links.host_problem("https://10.0.0.5/"))
    assert links.host_problem("https://") == "the URL has no host"
    assert links.host_problem("https://no-such-host.invalid/") is None


def test_redirects_to_private_hosts_are_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(links, "ALLOW_PRIVATE_HOSTS", False)
    handler: Any = links._GuardedRedirect()
    req = urllib.request.Request("https://example.com/")
    with pytest.raises(urllib.error.URLError, match="redirect refused"):
        handler.redirect_request(req, None, 302, "Found", {}, "https://127.0.0.1/admin")
    monkeypatch.setattr(links, "ALLOW_PRIVATE_HOSTS", True)
    assert handler.redirect_request(req, None, 302, "Found", {}, "https://127.0.0.1/") is not None


def test_future_dated_manual_check_does_not_count(site: str) -> None:
    future = {**MANUAL, "on": (dt.date.today() + dt.timedelta(days=30)).isoformat()}
    assert verdict(link(f"{site}/forbidden", ["x"], verified=future))[0] == "blocked"


def test_unknown_charset_falls_back_to_utf8(site: str) -> None:
    assert verdict(link(f"{site}/bogus-charset", ["Odd charset page"]))[0] == "ok"


def test_redirects_may_not_change_scheme_or_downgrade() -> None:
    handler: Any = links._GuardedRedirect()
    secure = urllib.request.Request("https://example.com/")
    for target in ("http://example.com/", "ftp://example.com/file"):
        with pytest.raises(urllib.error.URLError, match="redirect refused"):
            handler.redirect_request(secure, None, 302, "Found", {}, target)
    plain = urllib.request.Request("http://127.0.0.1/")
    with pytest.raises(urllib.error.URLError, match="ftp://"):
        handler.redirect_request(plain, None, 302, "Found", {}, "ftp://127.0.0.1/")


def test_docs_about_access_errors_are_not_bot_walls(site: str) -> None:
    assert verdict(link(f"{site}/access-doc", ["Access denied"]))[0] == "ok"
    assert verdict(link(f"{site}/wall", ["x"]))[0] == "blocked"


def test_only_the_first_h1_counts(site: str) -> None:
    _, _, got = links.check_one(link(f"{site}/two-h1", ["First"]), retry_delay=0)
    assert got.h1 == "First"


def test_refused_hosts_are_not_retried(site: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(links, "ALLOW_PRIVATE_HOSTS", False)
    slept: list[float] = []
    monkeypatch.setattr("time.sleep", slept.append)
    assert links.check_one(link(f"{site}/good", ["x"]), retry_delay=5)[0] == "broken"
    assert slept == []
    monkeypatch.setattr(links, "ALLOW_PRIVATE_HOSTS", True)
    links.check_one(link("http://127.0.0.1:9/x", ["x"]), retry_delay=5)
    assert slept == [5]


@pytest.mark.parametrize(
    ("original", "final", "expected"),
    [
        (
            "https://github.com/o/r/settings",
            "https://github.com/login?return_to=x",
            "signin",
        ),
        (
            "https://console.aws.amazon.com/iam",
            "https://signin.aws.amazon.com/oauth",
            "signin",
        ),
        ("https://app.vendor.io/x", "https://acme.okta.com/login/default", "signin"),
        ("https://app.vendor.io/x", "https://parked-domain.example/login", "blocked"),
    ],
)
def test_signin_redirects_must_stay_on_the_site_or_a_known_provider(original: str, final: str, expected: str) -> None:
    got = links.Fetched(200, final, "Sign in", "Sign in", "Sign in")
    assert links.classify(link(original, auth=True), got)[0] == expected


def test_refused_redirects_are_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    slept: list[float] = []
    monkeypatch.setattr("time.sleep", slept.append)
    refused = links.Fetched(None, "https://a.example/", error="redirect refused: ftp:// target")
    monkeypatch.setattr(links, "fetch", lambda url, timeout=20.0: refused)
    assert links.check_one(link("https://a.example/", ["x"]), retry_delay=5)[0] == "broken"
    assert slept == []


def test_site_respects_two_level_country_suffixes() -> None:
    assert links._site("app.acme.co.uk") == "acme.co.uk"
    assert links._site("evil.co.uk") == "evil.co.uk"
    assert links._site("signin.aws.amazon.com") == "amazon.com"
    assert links._site("example.io") == "example.io"
    got = links.Fetched(200, "https://evil.co.uk/login", "Sign in", "", "")
    assert links.classify(link("https://app.acme.co.uk/x", auth=True), got)[0] == "blocked"


def test_timeouts_are_broken_as_documented(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("time.sleep", lambda _s: None)
    silent = links.Fetched(None, "https://a.example/", error="timed out")
    monkeypatch.setattr(links, "fetch", lambda url, timeout=20.0: silent)
    assert links.check_one(link("https://a.example/", ["x"]))[0] == "broken"
    assert "no answer at all" in (links.__doc__ or "")


def test_a_redirect_that_is_not_followed_is_broken(site: str) -> None:
    v, reason = verdict(link(f"{site}/dead-end-redirect", ["Moved"]))
    assert v == "broken" and "302" in reason


def test_future_dated_report_is_refused(site: str) -> None:
    found = [link(f"{site}/good", ["Create a role"])]
    now = dt.datetime.now(dt.timezone.utc)
    good = links.report(found, links.check_links(found, retry_delay=0))
    future = {**good, "checked_at": (now + dt.timedelta(days=30)).isoformat()}
    assert "dated in the future" in str(links.report_problem(future, found, now))


def test_a_proxy_that_refuses_a_site_proves_nothing_about_the_page(site: str, monkeypatch: pytest.MonkeyPatch) -> None:
    proxy = urllib.request.ProxyHandler({"https": site})
    monkeypatch.setattr(links, "_OPENER", urllib.request.build_opener(proxy))
    page = "https://docs.example/setup"
    v, reason = verdict(link(page, ["Setup"]))
    assert v == "blocked" and "the network here doesn't allow this site" in reason
    assert verdict(link(page, ["Setup"], verified=MANUAL))[0] == "verified"


def test_a_refusal_that_is_no_page_is_not_a_sign_in(site: str) -> None:
    """Some proxies let the connection through and then answer 403 themselves."""
    assert verdict(link(f"{site}/proxy-says-no", auth=True))[0] == "blocked"
    assert verdict(link(f"{site}/forbidden", auth=True))[0] == "signin"
