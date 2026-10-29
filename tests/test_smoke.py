"""The stack smoke script (T12) against a real loopback server on the SQLite fixture."""
import importlib.util
import socket
import threading
import time

import pytest
import uvicorn

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

spec = importlib.util.spec_from_file_location("smoke", ROOT / "infrastructure" / "smoke.py")
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)


@pytest.fixture
def live_server(request, portal_db, monkeypatch):
    """The real ASGI application on 127.0.0.1; yields its URL. A parameter changes the issuer's host."""
    from sevasetu import asgi
    from sevasetu.auth import oauth
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(128)
    port = listener.getsockname()[1]
    base_url = "http://127.0.0.1:%d" % port
    monkeypatch.setattr(oauth, "ISSUER", "http://%s:%d" % (getattr(request, "param", "127.0.0.1"), port))
    server = uvicorn.Server(uvicorn.Config(asgi.create_application(), log_level="error",
                                           access_log=False, loop="asyncio"))
    worker = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    worker.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started and worker.is_alive() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert server.started
        yield base_url
    finally:
        server.should_exit = True
        worker.join(timeout=10)
        listener.close()
        assert not worker.is_alive()


def test_every_check_passes_against_the_running_stack(live_server, capsys):
    results = smoke.run(live_server)
    assert [name for name, passed, _ in results if not passed] == []
    names = [name for name, _, _ in results]
    for expected in ("healthz", "authorization server metadata", "citizen protected resource",
                     "officer protected resource", "citizen 401 challenge", "officer 401 challenge",
                     "evaluation dashboard"):
        assert expected in names
    assert smoke.main([live_server]) == 0
    printed = capsys.readouterr().out
    assert "PASS healthz" in printed and "0 failed" in printed


@pytest.mark.parametrize("live_server", ["localhost"], indirect=True)
def test_a_different_spelling_of_the_host_fails_the_issuer_checks(live_server):
    # The stack advertises localhost; 127.0.0.1 tokens would carry the wrong audience.
    results = dict((name, passed) for name, passed, _ in smoke.run(live_server))
    assert results["healthz"] is True
    assert results["authorization server metadata"] is False
    assert results["citizen protected resource"] is False
    assert results["citizen 401 challenge"] is False


def test_unreachable_stack_fails_every_check_without_raising():
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    listener.close()  # Nothing listens here now.
    results = smoke.run("http://127.0.0.1:%d" % port, timeout=2)
    assert len(results) == len(smoke.CHECKS) and not any(passed for _, passed, _ in results)
    assert results[0][2].startswith("unreachable") and {detail for _, _, detail in results[1:]} == {"not attempted"}
    assert smoke.main(["http://127.0.0.1:%d" % port, "--timeout", "2"]) == 1


def test_refuses_a_url_with_path_credentials_or_query():
    for url in ("http://localhost:8000/portal", "http://user:pw@localhost:8000", "http://localhost:8000?x=1",
                "ftp://localhost", "localhost:8000"):
        with pytest.raises(ValueError):
            smoke.run(url)
    assert smoke.main(["http://localhost:8000/portal"]) == 2


class FakeHTTPS:
    """Canned responses for the HTTPS-only checks; records the requested URLs."""

    def __init__(self, *, redirect="https://site.example/", hsts="max-age=31536000", port_open=False):
        self.redirect, self.hsts, self.port_open = redirect, hsts, port_open

    def fetch(self, method, url, timeout):
        if url == "http://site.example/":
            return 308, {"location": self.redirect}, b""
        if url == "https://site.example/":
            return 200, ({"strict-transport-security": self.hsts} if self.hsts else {}), b"<html>"
        raise ConnectionRefusedError(url)

    def connect(self, host, port, timeout):
        assert (host, port) == ("site.example", 8000)
        return self.port_open


@pytest.mark.parametrize("fake, failing", [
    (FakeHTTPS(), set()),
    (FakeHTTPS(redirect="http://site.example/"), {"HTTP redirects to HTTPS"}),
    (FakeHTTPS(hsts=""), {"HSTS"}),
    (FakeHTTPS(hsts="max-age=300"), {"HSTS"}),
    (FakeHTTPS(port_open=True), {"port 8000 closed"}),
])
def test_https_checks(fake, failing):
    results = smoke.https_checks("https://site.example", fetch=fake.fetch, connect=fake.connect, timeout=5)
    assert {name for name, passed, _ in results if not passed} == failing
    assert {name for name, _, _ in results} == {"HTTP redirects to HTTPS", "HSTS", "port 8000 closed"}


def test_https_checks_stop_when_the_site_is_unreachable():
    def refuse(method, url, timeout):
        raise ConnectionRefusedError(url)
    results = smoke.https_checks("https://site.example", fetch=refuse, connect=FakeHTTPS().connect, timeout=5)
    assert [detail.split(":")[0] for _, _, detail in results] == ["unreachable", "not attempted", "not attempted"]


def canned(documents):
    """A fetch that answers from {path: (status, headers, body)}."""
    def fetch(method, url, timeout):
        path = "/" + url.split("/", 3)[3]
        return documents[path]
    return fetch


GOOD = {
    "/healthz": (200, {"cache-control": "no-store"}, b'{"status": "ok"}'),
    "/.well-known/oauth-authorization-server": (200, {}, b'{"issuer": null}'),
    "/.well-known/oauth-protected-resource/mcp/citizen": (200, {}, b'{"resource": "https://s.example/mcp/citizen", "authorization_servers": null}'),
    "/.well-known/oauth-protected-resource/mcp/officer": (200, {}, b'[1]'),
    "/mcp/citizen": (401, {}, b""),
    "/mcp/officer": (401, {}, b""),
    "/eval-dashboard": (200, {"content-type": "text/html"}, b""),
}


def test_malformed_replies_are_reported_as_failures_not_tracebacks(monkeypatch):
    import http.client
    documents = dict(GOOD)
    monkeypatch.setattr(smoke, "fetch", canned(documents))
    monkeypatch.setattr(smoke, "https_checks", lambda base, timeout: [])
    results = dict((name, (passed, detail)) for name, passed, detail in smoke.run("http://s.example"))
    assert results["healthz"][0] is True
    for name in ("authorization server metadata", "citizen protected resource", "officer protected resource"):
        assert results[name][0] is False, name

    def broken(method, url, timeout):
        raise http.client.BadStatusLine("garbage")
    monkeypatch.setattr(smoke, "fetch", broken)
    assert not any(passed for _, passed, _ in smoke.run("http://s.example"))


def test_missing_no_store_is_named(monkeypatch):
    documents = dict(GOOD, **{"/healthz": (200, {}, b'{"status": "ok"}')})
    monkeypatch.setattr(smoke, "fetch", canned(documents))
    healthz = smoke.run("http://s.example")[0]
    assert healthz[:2] == ("healthz", False) and "no-store" in healthz[2]


def test_https_checks_skipped_when_the_last_check_finds_the_site_unreachable(monkeypatch):
    def fetch(method, url, timeout):
        if url.endswith("/eval-dashboard"):
            raise ConnectionRefusedError(url)
        return smoke_ok(url)
    calls = []
    monkeypatch.setattr(smoke, "fetch", fetch)
    monkeypatch.setattr(smoke, "https_checks", lambda base, timeout: calls.append(base) or [])
    smoke.run("https://s.example")
    assert calls == []


def smoke_ok(url):
    return 500, {}, b"{}"


def test_scheme_and_host_are_normalised(monkeypatch):
    calls = []
    monkeypatch.setattr(smoke, "fetch", lambda method, url, timeout: (calls.append(url), (500, {}, b"{}"))[1])
    monkeypatch.setattr(smoke, "https_checks", lambda base, timeout: calls.append("https:" + base) or [])
    smoke.run("HTTPS://S.Example")
    assert calls[0] == "https://s.example/healthz" and calls[-1] == "https:https://s.example"
