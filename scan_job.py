"""Whole-catalog scan that runs in the background while the page stays usable.

The job walks a prepared item list in small chunks, so a stop request takes effect within a
few seconds and results show up while the scan is still running. It never talks to Streamlit:
the page only reads ``snapshot()``. Pacing and cooldowns stay in throttle.py; when every
marketplace is limiting us the job waits by itself and then continues, without sending anything.
"""
import threading
import time

import throttle
from market import MarketError, total_scrap
from profit_scanner import LIQUID_SKUS, in_category, offer_identity, scan_items

CHUNK = 6
# Rough cost of one item: one paced request per site, the slowest site sets the speed.
SECONDS_PER_ITEM = 4.0  # measured live: 18 items in about 70 s


def full_pool(records, category, budget, key_ask, min_profit, now=None, max_ref_days=30):
    """Every catalog item that can possibly pay off, ordered by how likely it is to be traded now.

    The reference price only decides WHAT to look at (budget, a price worth the effort, a market
    that was priced recently). It is never used as the other side of a trade.
    """
    now = time.time() if now is None else now
    found = {}
    for row in records:
        sku = row.get("sku", "")
        if not row.get("name") or ";" not in sku or sku in found:
            continue
        if not isinstance(row.get("buy"), dict) or not isinstance(row.get("sell"), dict):
            continue
        if not in_category(sku, category):
            continue
        try:
            stamp = float(row.get("time") or 0)
            bid = total_scrap(row["buy"], key_ask)
            ask = total_scrap(row["sell"], key_ask)
        except (ValueError, TypeError, ArithmeticError):
            continue
        if bid <= 0 or bid > budget * 3 or max(bid, ask) <= min_profit:
            continue
        if stamp <= 0 or now - stamp > max_ref_days * 86400:
            continue
        found[sku] = row
    return sorted(found.values(),
                  key=lambda r: (0 if r["sku"] in LIQUID_SKUS else 1, -float(r.get("time") or 0), r["sku"]))


def deal_id(deal):
    return "|".join(map(str, (deal.sku, *offer_identity(deal.purchase), *offer_identity(deal.resale))))


class ScanJob:
    def __init__(self, items, settings, key_bid, key_ask, token="", browser=None,
                 scan=None, sleep=time.sleep):
        self.items = list(items)
        self.settings = settings
        self.key_bid, self.key_ask = key_bid, key_ask
        self.token, self.browser = token, browser
        self._scan = scan or scan_items
        self._sleep = sleep
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._deals = {}
        self._coverage = {}
        self.index = 0
        self.status = "ready"
        self.message = ""
        self.current = ""
        self.wait_until = 0.0
        self.started = None
        self.finished = None
        self.worked = 0.0  # seconds spent on items, for the time estimate

    # ---- control -------------------------------------------------------------------------
    def start(self):
        thread = self._thread
        if thread is not None and thread.is_alive() and not self.active():
            # The worker has already set "stopped"/"done" and is about to exit: let it, so "Fortsetzen" works at once.
            thread.join(2)
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return False
            self._stop.clear()
            self.status = "running"
            self.message = ""
            self.finished = None
            self.started = self.started or time.time()
            self._thread = threading.Thread(target=self._run, name="full-scan", daemon=True)
            self._thread.start()
            return True

    def stop(self):
        self._stop.set()

    def join(self, timeout=None):
        thread = self._thread
        if thread is not None:
            thread.join(timeout)

    def active(self):
        return self.status in ("running", "waiting")

    # ---- worker --------------------------------------------------------------------------
    def _run(self):
        try:
            while self.index < len(self.items) and not self._stop.is_set():
                if throttle.all_paused():
                    self._wait_for_sites()
                    continue
                chunk = self.items[self.index:self.index + CHUNK]
                begun = time.time()
                deals, coverage = self._scan(chunk, self.settings, self.key_bid, self.key_ask,
                                             self.token, self.browser,
                                             progress=lambda d, t, name: self._note(name))
                done = {row["SKU"] for row in coverage}
                processed = 0
                for row in chunk:
                    if row["sku"] not in done:
                        break
                    processed += 1
                if processed == 0 and not throttle.all_paused():
                    processed = 1  # never loop forever on an item that cannot be answered
                with self._lock:
                    for deal in deals:
                        self._deals[deal_id(deal)] = deal
                    for row in coverage:
                        self._coverage[row["SKU"]] = row
                    self.index += processed
                    self.worked += time.time() - begun
                    self.current = ""
            with self._lock:
                self.finished = time.time()
                self.status = "stopped" if self.index < len(self.items) else "done"
        except Exception as exc:  # the page must be able to show what went wrong
            with self._lock:
                self.finished = time.time()
                self.status = "error"
                self.message = str(exc) if isinstance(exc, MarketError) else f"{type(exc).__name__}: {exc}"

    def _note(self, name):
        with self._lock:
            self.current = name

    def _wait_for_sites(self):
        paused = throttle.paused_hosts()
        until = min((paused[h] for h in throttle.SCAN_HOSTS if h in paused), default=time.time())
        with self._lock:
            self.status = "waiting"
            self.wait_until = until
        while throttle.all_paused() and not self._stop.is_set():
            self._sleep(1)
        with self._lock:
            if not self._stop.is_set():
                self.status = "running"

    # ---- reading -------------------------------------------------------------------------
    def snapshot(self):
        with self._lock:
            deals = sorted(self._deals.values(), key=lambda d: (d.profit_scrap, d.roi), reverse=True)
            total = len(self.items)
            remaining = total - self.index
            per_item = self.worked / self.index if self.index else SECONDS_PER_ITEM
            return {"status": self.status, "message": self.message, "done": self.index, "total": total,
                    "current": self.current, "deals": deals, "coverage": list(self._coverage.values()),
                    "wait_until": self.wait_until, "started": self.started, "finished": self.finished,
                    "eta_seconds": max(0, remaining) * per_item}


_lock = threading.Lock()
_current = None


def current():
    return _current


def begin(job):
    """Make ``job`` the scan the page shows. A scan still running is stopped first."""
    global _current
    with _lock:
        if _current is not None and _current is not job:
            _current.stop()
        _current = job
    job.start()
    return job


def estimate_minutes(count):
    return max(1, round(count * SECONDS_PER_ITEM / 60))


def duration_text(count):
    minutes = estimate_minutes(count)
    return f"{minutes} Min." if minutes < 90 else f"{minutes / 60:.1f} Std.".replace(".", ",")
