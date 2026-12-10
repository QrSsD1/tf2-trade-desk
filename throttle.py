"""Shared, polite request pacing for every marketplace.

* ``pace``   - at most one request per site every few seconds, across all threads.
* cache      - identical page requests inside a short window are answered from memory.
* cooldown   - after a rate-limit/blocked answer (429, 403, 503) a site is left alone
               for a growing time instead of being asked again for every remaining item.

No retries are ever made automatically: retrying a limited site makes the limit worse.
This module knows nothing about markets, so it can be imported from anywhere.
"""
from datetime import datetime
import threading
import time
from urllib.parse import urlparse

# host: (minimum seconds between two requests, seconds a successful page stays cached)
POLICY = {
    "everyday.tf": (1.5, 60),
    "stntrading.eu": (3.0, 60),
    "scrap.tf": (3.0, 60),
    "crate.tf": (2.0, 60),
    # The v1 snapshot API is rate limited (reports: about 6 requests a minute, 60 with Premium) and answers 429
    # with Retry-After. Asking every 10 s stays below it; the answer is kept for 5 minutes.
    "backpack.tf": (10.0, 300),
    "marketplace.tf": (3.0, 60),
    "pricedb.io": (0.5, 60),
    "sku.pricedb.io": (0.5, 600),
    "api.stntrading.eu": (1.0, 60),
    "api.crate.tf": (1.0, 60),
    "api.steampowered.com": (1.0, 60),
    "steamcommunity.com": (3.0, 120),
}
DEFAULT_POLICY = (2.0, 30)
BLOCK_STATUS = {429, 403, 503}
# Steam answers 403 for a private inventory; that is not a rate limit.
ONLY_429 = {"steamcommunity.com", "api.steampowered.com"}
MAX_COOLDOWN = 1800
CACHE_LIMIT = 400
# Sites whose requests make up a scan; when all are paused, scanning further is pointless.
SCAN_HOSTS = ("everyday.tf", "stntrading.eu", "scrap.tf", "crate.tf")


class Paused(RuntimeError):
    """The site is in a cooldown; no request was sent."""

    def __init__(self, host, until, status):
        self.host, self.until, self.status = host, until, status
        super().__init__(f"{host} pausiert bis {until_text(until)}")


_lock = threading.Lock()
_next_slot = {}
_until = {}
_strikes = {}
_last_status = {}
_cache = {}


def host_of(url):
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def until_text(until):
    return datetime.fromtimestamp(until).strftime("%H:%M")


_intervals = {}


def set_interval(host, seconds):
    """Override the minimum spacing for one site (e.g. backpack.tf Premium allows a faster pace)."""
    with _lock:
        _intervals[host] = float(seconds)


def _policy(host):
    base = POLICY.get(host, DEFAULT_POLICY)
    return (_intervals.get(host, base[0]), base[1])


def check(host, now=None):
    now = time.time() if now is None else now
    with _lock:
        until = _until.get(host, 0)
        if until > now:
            raise Paused(host, until, _last_status.get(host))


def pace(host):
    """Wait for this site's next free slot. Raises ``Paused`` during a cooldown."""
    check(host)
    interval = _policy(host)[0]
    with _lock:
        now = time.time()
        start = max(now, _next_slot.get(host, 0))
        _next_slot[host] = start + interval
    if start > now:
        time.sleep(start - now)
        check(host)  # another thread may have hit a limit while this one waited


def report(host, status, retry_after=None):
    """Record the answer of a real request. Starts or ends a cooldown."""
    if not isinstance(status, int):
        return
    blocking = {429} if host in ONLY_429 else BLOCK_STATUS
    with _lock:
        if status in blocking:
            strikes = _strikes.get(host, 0)
            base = 600 if status == 403 else 120
            wait = max(base * 2 ** strikes, _seconds(retry_after))
            _strikes[host] = strikes + 1
            _until[host] = time.time() + min(wait, MAX_COOLDOWN)
            _last_status[host] = status
        elif status < 400:
            _strikes[host] = 0


def _seconds(value):
    try:
        return max(0, int(float(value)))
    except (TypeError, ValueError):
        return 0


def paused_hosts():
    now = time.time()
    with _lock:
        return {h: u for h, u in _until.items() if u > now}


def all_paused(hosts=SCAN_HOSTS):
    paused = paused_hosts()
    return all(h in paused for h in hosts)


def cache_key(url, params=None):
    return (url, tuple(sorted((params or {}).items())))


def cached(host, key):
    ttl = _policy(host)[1]
    if ttl <= 0:
        return None
    with _lock:
        entry = _cache.get(key)
    if entry and time.time() - entry[0] <= ttl:
        return entry[1]
    return None


def store(host, key, value):
    if _policy(host)[1] <= 0 or value is None:
        return
    with _lock:
        if len(_cache) >= CACHE_LIMIT:
            for old in sorted(_cache, key=lambda k: _cache[k][0])[:CACHE_LIMIT // 4]:
                _cache.pop(old, None)
        _cache[key] = (time.time(), value)


def clear_cache():
    """Force the next lookups to ask the sites again (still paced)."""
    with _lock:
        _cache.clear()


def reset():
    """Forget all pacing state. Used by tests."""
    with _lock:
        for table in (_next_slot, _until, _strikes, _last_status, _cache, _intervals):
            table.clear()
