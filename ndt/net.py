"""HTTP for the tools: one place for TLS, user agents, gzip, retries and pacing.

Hosts used (all public except Upstox, which needs your token):
  api.upstox.com, assets.upstox.com      Upstox market data, instruments, holidays
  www.nseindia.com, nsearchives.nseindia.com   NSE filings, IPOs, deals, lists
  query1/query2.finance.yahoo.com        free delayed charts (fallback)
  news.google.com                        headline RSS (fallback)
"""

import gzip
import http.cookiejar
import json
import os
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

from .util import NDTError

UA = "nse-day-trader/1.0 (personal research tool)"
YAHOO_UA = "Mozilla/5.0 (compatible; nse-day-trader/1.0)"
TIMEOUT = 30


def ipv4_first(infos):
    """getaddrinfo results with IPv4 addresses first. Some Indian mobile and home connections hand out IPv6
    addresses that do not route (2026-10-26: Upstox and Yahoo over IPv6 timed out, IPv4 answered in 0.13 s), and
    Python tries each address in order with the full timeout. Every host these tools use has an IPv4 address."""
    return sorted(infos, key=lambda r: r[0] != socket.AF_INET)


_getaddrinfo = socket.getaddrinfo
socket.getaddrinfo = lambda *a, **k: ipv4_first(_getaddrinfo(*a, **k))

_ctx = None
_last = {}          # host -> time of the last request, for pacing
MIN_GAP = {         # seconds between requests to one host: be polite
    "www.nseindia.com": 1.0,
    "nsearchives.nseindia.com": 0.5,
    "www.bseindia.com": 1.0,
    "api.gdeltproject.org": 10.0,    # GDELT asks for one request every 5 seconds; 6 s still drew HTTP 429
    "query1.finance.yahoo.com": 0.3,
    "query2.finance.yahoo.com": 0.3,
    "news.google.com": 0.5,
    "api.upstox.com": 0.05,
}


class HTTPError(NDTError):
    def __init__(self, msg, code=None, body=b""):
        NDTError.__init__(self, msg)
        self.code = code
        self.body = body


def ssl_context():
    """TLS that verifies certificates. A python.org Python on macOS often ships
    without CA certificates ('Install Certificates.command' was never run):
    then use certifi if it is installed, else the system bundle /etc/ssl/cert.pem.
    Verification is never turned off."""
    global _ctx
    if _ctx is not None:
        return _ctx
    paths = ssl.get_default_verify_paths()
    env = os.environ.get("SSL_CERT_FILE")
    has_default = bool(env and os.path.exists(env)) or \
        (paths.cafile and os.path.exists(paths.cafile)) or \
        (paths.openssl_cafile and os.path.exists(paths.openssl_cafile)) or \
        (paths.capath and os.path.isdir(paths.capath) and os.listdir(paths.capath))
    cafile = None
    if not has_default:
        try:
            import certifi  # optional
            cafile = certifi.where()
        except ImportError:
            for p in ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt"):
                if os.path.exists(p):
                    cafile = p
                    break
    _ctx = ssl.create_default_context(cafile=cafile) if cafile else ssl.create_default_context()
    return _ctx


def _pace(host):
    gap = MIN_GAP.get(host, 0.2)
    last = _last.get(host)
    if last is not None:
        wait = gap - (time.time() - last)
        if wait > 0:
            time.sleep(wait)
    _last[host] = time.time()


def _decode(resp, raw):
    enc = (resp.headers.get("Content-Encoding") or "").lower()
    if enc == "gzip":
        return gzip.decompress(raw)
    if enc == "deflate":
        try:
            return zlib.decompress(raw)
        except zlib.error:
            return zlib.decompress(raw, -zlib.MAX_WBITS)
    return raw


def request(url, headers=None, opener=None, timeout=TIMEOUT, data=None, method=None):
    """One HTTP request -> (status, bytes). Raises HTTPError on HTTP >= 400 or a network failure."""
    host = urllib.parse.urlparse(url).hostname or ""
    _pace(host)
    h = {"User-Agent": UA, "Accept": "*/*", "Accept-Encoding": "gzip, deflate"}
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h, data=data, method=method)
    try:
        if opener is not None:
            resp = opener.open(req, timeout=timeout)
        else:
            resp = urllib.request.urlopen(req, timeout=timeout, context=ssl_context())
        with resp:
            return resp.status, _decode(resp, resp.read())
    except urllib.error.HTTPError as e:
        try:
            body = _decode(e, e.read())
        except Exception:
            body = b""
        finally:
            try:
                e.close()
            except Exception:
                pass
        raise HTTPError("%s answered HTTP %d" % (host, e.code), e.code, body)
    except urllib.error.URLError as e:
        reason = getattr(e, "reason", e)
        if isinstance(reason, ssl.SSLError):
            raise HTTPError("TLS problem talking to %s: %s (on a python.org Mac Python, run "
                            "'Install Certificates.command' once)" % (host, reason))
        raise HTTPError("could not reach %s: %s" % (host, reason))
    except (OSError, ValueError) as e:
        raise HTTPError("network error talking to %s: %s" % (host, e))


def get(url, headers=None, retries=1, backoff=3.0, timeout=TIMEOUT):
    """GET with one retry on 429/5xx after a pause."""
    last = None
    for attempt in range(retries + 1):
        try:
            return request(url, headers, timeout=timeout)[1]
        except HTTPError as e:
            last = e
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(backoff * (attempt + 1))
                continue
            raise
    raise last


def get_json(url, headers=None, retries=1):
    raw = get(url, headers, retries)
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        raise NDTError("%s did not return JSON" % urllib.parse.urlparse(url).hostname)


# ---------------------------------------------------------------- NSE website

class NSE(object):
    """www.nseindia.com's JSON API, as its own web pages call it.

    NSE sets cookies on the home page and checks them on /api/ calls, so the
    session visits the home page first and again once if a call is refused.
    It identifies itself honestly (UA) and keeps at least a second between
    calls. NSE can change or block this unofficial API at any time; every
    tool says so when it fails instead of guessing."""

    HOME = "https://www.nseindia.com/"

    def __init__(self):
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar),
                                                  urllib.request.HTTPSHandler(context=ssl_context()))
        self.warm = False

    def _warm(self):
        request(self.HOME, {"Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
                            "Accept-Language": "en-US,en;q=0.9"}, opener=self.opener)
        self.warm = True

    def api(self, path, referer="https://www.nseindia.com/"):
        """GET https://www.nseindia.com/api/<path> -> parsed JSON."""
        url = path if path.startswith("http") else "https://www.nseindia.com/api/" + path.lstrip("/")
        hdr = {"Accept": "application/json, text/plain, */*", "Accept-Language": "en-US,en;q=0.9",
               "Referer": referer}
        for attempt in (0, 1):
            if not self.warm:
                try:
                    self._warm()
                except HTTPError as e:
                    raise NDTError("nseindia.com refused the session (%s). NSE blocks some networks "
                                   "and cloud servers; run this on your own computer." % e)
            try:
                _, raw = request(url, hdr, opener=self.opener)
            except HTTPError as e:
                if e.code in (401, 403) and attempt == 0:
                    self.warm = False
                    time.sleep(2)
                    continue
                if e.code in (429, 500, 502, 503) and attempt == 0:
                    time.sleep(4)
                    continue
                raise NDTError("nseindia.com answered %s for %s" % (e.code or e, path.split("?")[0]))
            try:
                return json.loads(raw.decode("utf-8", "replace"))
            except ValueError:
                if attempt == 0:
                    self.warm = False
                    continue
                raise NDTError("nseindia.com sent something that is not JSON for %s" % path.split("?")[0])
        raise NDTError("nseindia.com did not answer %s" % path.split("?")[0])

    def archive(self, url):
        """A file on nsearchives.nseindia.com -> bytes."""
        try:
            return get(url, {"Referer": self.HOME})
        except HTTPError as e:
            raise NDTError("nsearchives.nseindia.com: %s for %s" % (e, url.rsplit("/", 1)[-1]))


_nse = None


def nse():
    global _nse
    if _nse is None:
        _nse = NSE()
    return _nse
