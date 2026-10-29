"""Read-only smoke checks against a running stack (T12, docs/DEPLOYMENT.md section 6).

    python infrastructure/smoke.py http://localhost:8000
    python infrastructure/smoke.py https://<site>

Pass the stack's PUBLIC_BASE_URL exactly: discovery documents must name it.
Standard library only, so it runs from any machine with Python 3.10+. It sends
no credentials and writes nothing. Exit code 0 when every check passes, 1 when
any fails, 2 for an unusable URL.
"""

import argparse
import http.client
import json
import re
import socket
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

ROLES = ("citizen", "officer")
MIN_HSTS_SECONDS = 15552000  # 180 days


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def fetch(method, url, timeout):
    """(status, lower-cased headers, body) without following redirects; raises OSError when unreachable."""
    request = urllib.request.Request(url, method=method, data=b"" if method == "POST" else None,
                                     headers={"Accept": "application/json, text/event-stream, text/html"})
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            return response.status, {k.lower(): v for k, v in response.headers.items()}, response.read()
    except urllib.error.HTTPError as error:
        with error:
            return error.code, {k.lower(): v for k, v in error.headers.items()}, error.read()


def connect(host, port, timeout):
    """True when a TCP connection to host:port succeeds."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _base(url):
    parsed = urlparse(url)
    try:
        _ = parsed.port
    except ValueError:
        parsed = None
    if (parsed is None or parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username
            or parsed.password or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
        raise ValueError("Give the stack's base URL, such as http://localhost:8000, with no path or credentials")
    # urlparse lower-cases the scheme; host names are case-insensitive.
    return parsed.scheme + "://" + parsed.netloc.lower()


def _same(a, b):
    return isinstance(a, str) and a.rstrip("/") == b.rstrip("/")


def _json(body):
    value = json.loads(body.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("not a JSON object")
    return value


def _healthz(base, get):
    status, headers, body = get("GET", base + "/healthz")
    if status != 200 or _json(body) != {"status": "ok"}:
        return False, "HTTP %d" % status
    if "no-store" not in headers.get("cache-control", ""):
        return False, "Cache-Control lacks no-store"
    return True, "ok"


def _metadata(base, get):
    status, _, body = get("GET", base + "/.well-known/oauth-authorization-server")
    if status != 200:
        return False, "HTTP %d" % status
    document = _json(body)
    if not _same(document.get("issuer"), base):
        return False, "issuer is %r, not %s" % (document.get("issuer"), base)
    endpoints = [document.get(k) for k in ("authorization_endpoint", "token_endpoint", "registration_endpoint")]
    if not all(isinstance(e, str) and e.startswith(base + "/") for e in endpoints):
        return False, "endpoints are not on " + base
    if "S256" not in document.get("code_challenge_methods_supported", []):
        return False, "PKCE S256 not advertised"
    return True, "issuer " + base


def _resource(role):
    def check(base, get):
        status, _, body = get("GET", base + "/.well-known/oauth-protected-resource/mcp/" + role)
        if status != 200:
            return False, "HTTP %d" % status
        document = _json(body)
        if not _same(document.get("resource"), base + "/mcp/" + role):
            return False, "resource is %r" % document.get("resource")
        if not any(_same(server, base) for server in document.get("authorization_servers", [])):
            return False, "authorization server is not " + base
        return True, document["resource"]
    return check


def _challenge(role):
    def check(base, get):
        status, headers, _ = get("POST", base + "/mcp/" + role)
        challenge = headers.get("www-authenticate", "")
        expected = base + "/.well-known/oauth-protected-resource/mcp/" + role
        if status != 401:
            return False, "HTTP %d without a token" % status
        if not challenge.lower().startswith("bearer") or expected not in challenge:
            return False, "WWW-Authenticate does not point to " + expected
        return True, "401 Bearer"
    return check


def _dashboard(base, get):
    status, headers, _ = get("GET", base + "/eval-dashboard")
    return status == 200 and headers.get("content-type", "").startswith("text/html"), "HTTP %d" % status


CHECKS = [("healthz", _healthz), ("authorization server metadata", _metadata)]
CHECKS += [(role + " protected resource", _resource(role)) for role in ROLES]
CHECKS += [(role + " 401 challenge", _challenge(role)) for role in ROLES]
CHECKS += [("evaluation dashboard", _dashboard)]


class _Unreachable(Exception):
    pass


def _timed(name, check, *args):
    started = time.monotonic()
    try:
        passed, detail = check(*args)
    except (ValueError, TypeError, AttributeError, KeyError, http.client.HTTPException) as error:
        # Malformed reply; the message carries no credentials.
        passed, detail = False, type(error).__name__
    except OSError as error:
        raise _Unreachable(name, "%s (%d ms)" % (type(error).__name__, (time.monotonic() - started) * 1000))
    return name, bool(passed), "%s (%d ms)" % (detail, (time.monotonic() - started) * 1000)


def _all(checks, *args):
    """Run checks in order; once the stack is unreachable, the rest are not attempted.

    Returns (results, reachable).
    """
    results = []
    for index, (name, check) in enumerate(checks):
        try:
            results.append(_timed(name, check, *args))
        except _Unreachable as error:
            results.append((name, False, "unreachable: " + error.args[1]))
            results += [(rest, False, "not attempted") for rest, _ in checks[index + 1:]]
            return results, False
    return results, True


def https_checks(base, *, fetch=fetch, connect=connect, timeout=10):
    """Deployment-only checks: HTTP redirects to HTTPS, HSTS, and the app port is not reachable."""
    host = urlparse(base).hostname
    get = lambda method, url: fetch(method, url, timeout)

    def redirect(*_):
        status, headers, _ = get("GET", "http://%s/" % host)
        location = headers.get("location", "")
        return status in (301, 302, 307, 308) and location.startswith("https://%s/" % host), "%d %s" % (status, location)

    def hsts(*_):
        _, headers, _ = get("GET", base + "/")
        match = re.search(r"max-age=(\d+)", headers.get("strict-transport-security", ""))
        return bool(match) and int(match.group(1)) >= MIN_HSTS_SECONDS, match.group(0) if match else "missing"

    def closed(*_):
        return not connect(host, 8000, min(timeout, 5)), "%s:8000" % host

    return _all([("HTTP redirects to HTTPS", redirect), ("HSTS", hsts), ("port 8000 closed", closed)])[0]


def run(base_url, *, timeout=10):
    """Every check as (name, passed, detail); raises ValueError for an unusable URL."""
    base = _base(base_url)
    get = lambda method, url: fetch(method, url, timeout)
    results, reachable = _all(CHECKS, base, get)
    if base.startswith("https://") and reachable:
        results += https_checks(base, timeout=timeout)
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("base_url", help="The stack's PUBLIC_BASE_URL")
    parser.add_argument("--timeout", type=float, default=10, help="Seconds per request")
    args = parser.parse_args(argv)
    try:
        results = run(args.base_url, timeout=args.timeout)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2
    for name, passed, detail in results:
        print("%s %s: %s" % ("PASS" if passed else "FAIL", name, detail))
    failed = sum(not passed for _, passed, _ in results)
    print("%d checks, %d failed" % (len(results), failed))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
