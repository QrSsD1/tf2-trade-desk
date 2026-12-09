import testenv  # noqa: F401  (must stay first: isolates the key store)
import threading
import time
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

import scan_job
import throttle
from market import Listing
from profit_scanner import Opportunity, ScanSettings
from scan_job import ScanJob, full_pool

NOW = 1_800_000_000
KEY_ASK = 675


def record(sku, name, bid, ask, age_days=1, keys=0):
    return {"sku": sku, "name": name, "buy": {"keys": keys, "metal": bid}, "sell": {"keys": keys, "metal": ask},
            "time": NOW - age_days * 86400, "source": "bptf"}


def deal(sku="1;6", profit=40, buy_seller="a", sell_seller="b"):
    ask = Listing("sell", {"keys": 0, "metal": 1}, buy_seller, "everyday.tf", "https://e/x", stock=3)
    bid = Listing("buy", {"keys": 0, "metal": 5}, sell_seller, "Crate.tf", "https://c/x", stock=2)
    return Opportunity("Item " + sku, sku, ask, bid, Decimal(9), Decimal(profit), Decimal(400), 2, NOW, None)


class FullPoolTests(unittest.TestCase):
    def pool(self, rows, **kw):
        args = dict(category="Alle Kategorien", budget=Decimal(900), key_ask=KEY_ASK, min_profit=Decimal(9), now=NOW)
        args.update(kw)
        return full_pool(rows, **args)

    def test_budget_value_and_age_decide_what_is_scanned(self):
        rows = [record("1;6", "Cheap", 20, 30), record("2;6", "Too expensive", 5000, 5100),
                record("3;6", "Worthless", 0.11, 0.22), record("4;6", "Stale", 20, 30, age_days=90),
                {"sku": "5;6", "name": "No price", "buy": None, "sell": None, "time": NOW}]
        self.assertEqual([r["sku"] for r in self.pool(rows)], ["1;6"])
        self.assertEqual([r["sku"] for r in self.pool(rows, max_ref_days=365)], ["1;6", "4;6"])

    def test_category_filter_and_duplicates(self):
        rows = [record("1;5;u13", "Unusual", 20, 30), record("1;5;u13", "Unusual", 20, 30), record("2;6", "Plain", 20, 30)]
        self.assertEqual([r["sku"] for r in self.pool(rows, category="Unusuals")], ["1;5;u13"])
        self.assertEqual([r["sku"] for r in self.pool(rows, category="Andere Items")], ["2;6"])
        self.assertEqual(len(self.pool(rows)), 2)

    def test_liquid_items_first_then_most_recently_priced(self):
        rows = [record("1;6", "Old", 20, 30, age_days=20), record("2;6", "New", 20, 30, age_days=1),
                record("5021;6", "Key", 20, 30, age_days=10)]
        self.assertEqual([r["sku"] for r in self.pool(rows)], ["5021;6", "2;6", "1;6"])


class FakeScan:
    """Stands in for scan_items: answers each chunk with a prepared deal per item."""

    def __init__(self, fail_at=None):
        self.calls = []
        self.fail_at = fail_at

    def __call__(self, items, settings, key_bid, key_ask, token="", browser=None, progress=None):
        self.calls.append([i["sku"] for i in items])
        if self.fail_at and self.fail_at in [i["sku"] for i in items]:
            raise RuntimeError("kaputt")
        if progress:
            progress(1, len(items), items[0]["name"])
        deals = [deal(i["sku"], profit=int(i["sku"].split(";")[0])) for i in items]
        coverage = [{"Item": i["name"], "SKU": i["sku"], "Chancen": 1, "Quellen": "", "Fehler": ""} for i in items]
        return deals, coverage


def items(n):
    return [{"sku": f"{i};6", "name": f"Item {i}"} for i in range(1, n + 1)]


class JobTests(unittest.TestCase):
    def setUp(self):
        throttle.reset()

    def job(self, n=14, scan=None, **kw):
        return ScanJob(items(n), ScanSettings(Decimal(900)), 660, 675, scan=scan or FakeScan(), sleep=lambda s: time.sleep(0.01), **kw)

    def test_walks_the_whole_list_in_chunks_and_collects_sorted_results(self):
        scan = FakeScan()
        job = self.job(14, scan)
        job.start()
        job.join(5)
        snap = job.snapshot()
        self.assertEqual(snap["status"], "done")
        self.assertEqual((snap["done"], snap["total"]), (14, 14))
        self.assertEqual([len(c) for c in scan.calls], [6, 6, 2])
        self.assertEqual(len(snap["deals"]), 14)
        profits = [d.profit_scrap for d in snap["deals"]]
        self.assertEqual(profits, sorted(profits, reverse=True))
        self.assertEqual(len(snap["coverage"]), 14)

    def test_same_pair_found_twice_is_listed_once(self):
        job = self.job(6)
        job.start()
        job.join(5)
        job._deals.update({scan_job.deal_id(d): d for d in job.snapshot()["deals"]})
        self.assertEqual(len(job.snapshot()["deals"]), 6)

    def test_stop_keeps_results_and_resume_continues_where_it_ended(self):
        gate = threading.Event()
        scan = FakeScan()

        def slow(items_, *a, **k):
            gate.wait(2)
            return scan(items_, *a, **k)

        job = self.job(18, slow)
        job.start()
        job.stop()
        gate.set()
        job.join(5)
        snap = job.snapshot()
        self.assertEqual(snap["status"], "stopped")
        self.assertEqual(snap["done"], 6)
        self.assertEqual(len(snap["deals"]), 6)
        job._scan = scan
        job.start()
        job.join(5)
        self.assertEqual(job.snapshot()["status"], "done")
        self.assertEqual(job.snapshot()["done"], 18)
        self.assertEqual(scan.calls[-1][-1], "18;6")

    def test_waits_while_every_site_limits_us_then_continues_without_requests(self):
        for host in throttle.SCAN_HOSTS:
            throttle.report(host, 429)
        scan = FakeScan()
        job = self.job(6, scan)
        job.start()
        time.sleep(0.2)
        self.assertEqual(job.snapshot()["status"], "waiting")
        self.assertEqual(scan.calls, [])  # nothing is sent during the pause
        self.assertGreater(job.snapshot()["wait_until"], time.time())
        throttle.reset()
        job.join(5)
        self.assertEqual(job.snapshot()["status"], "done")

    def test_stop_during_a_pause_ends_the_job(self):
        for host in throttle.SCAN_HOSTS:
            throttle.report(host, 429)
        job = self.job(6)
        job.start()
        time.sleep(0.1)
        job.stop()
        job.join(5)
        self.assertEqual(job.snapshot()["status"], "stopped")

    def test_unanswerable_item_never_blocks_the_scan_forever(self):
        def nothing(items_, *a, **k):
            return [], []
        job = self.job(3, nothing)
        job.start()
        job.join(5)
        self.assertEqual(job.snapshot()["status"], "done")
        self.assertEqual(job.snapshot()["done"], 3)

    def test_error_is_reported_and_results_so_far_stay(self):
        job = self.job(14, FakeScan(fail_at="8;6"))
        job.start()
        job.join(5)
        snap = job.snapshot()
        self.assertEqual(snap["status"], "error")
        self.assertIn("kaputt", snap["message"])
        self.assertEqual(snap["done"], 6)
        self.assertEqual(len(snap["deals"]), 6)

    def test_start_twice_does_not_run_two_workers(self):
        gate = threading.Event()
        scan = FakeScan()
        job = self.job(6, lambda *a, **k: (gate.wait(2), scan(*a, **k))[1])
        self.assertTrue(job.start())
        self.assertFalse(job.start())
        gate.set()
        job.join(5)

    def test_beginning_a_new_scan_stops_the_old_one(self):
        old = self.job(600)
        scan_job.begin(old)
        new = self.job(6)
        scan_job.begin(new)
        old.join(5)
        new.join(5)
        self.assertEqual(old.snapshot()["status"], "stopped")
        self.assertIs(scan_job.current(), new)


ITEM = {"name": "Non-Craftable Tour of Duty Ticket", "sku": "725;6;uncraftable",
        "buy": {"keys": 0, "metal": 30}, "sell": {"keys": 0, "metal": 35}, "time": time.time() - 3600}
KEY = {"buy": {"keys": 0, "metal": 73.33}, "sell": {"keys": 0, "metal": 75}}


class FullScanViewTests(unittest.TestCase):
    def setUp(self):
        throttle.reset()

    @patch('profit_view.reference_catalog', return_value=[ITEM])
    @patch('profit_view.reference_price', return_value=KEY)
    @patch('profit_scanner.collect_listings')
    def test_start_shows_found_pairs_and_plays_the_sound_when_finished(self, collect, key, catalog):
        from test_notify import chimes
        collect.return_value = ([Listing('sell', {'metal': 30}, 'Seller', 'everyday.tf', 'https://everyday.tf/item/131', stock=3),
                                 Listing('buy', {'metal': 34}, 'Buyer', 'Crate.tf', 'https://crate.tf/item/x', stock=2)], [], [])
        app = AppTest.from_file(str(Path(__file__).with_name('app.py')), default_timeout=20).run()
        app.radio(key='desk_mode').set_value('Profit-Scanner').run()
        self.assertEqual(app.radio(key='profit_mode').value, 'Alle Items durchsuchen')
        next(b for b in app.button if b.label == 'Alle Items durchsuchen').click().run()
        sounds = len(chimes(app))  # a fast scan can already be over in this run
        scan_job.current().join(10)
        app.run()
        sounds += len(chimes(app))
        self.assertFalse(app.exception)
        self.assertTrue(any(m.label == 'Gefundene Chancen' and m.value == '1' for m in app.metric))
        self.assertTrue(any(b.label == 'Kaufangebot öffnen' for b in app.button))
        self.assertTrue(any(b.label == 'Verkaufsangebot öffnen' for b in app.button))
        self.assertTrue(any('Fertig' in s.value for s in app.success))
        self.assertEqual(sounds, 1)  # exactly one finished-scan sound

    @patch('profit_view.reference_catalog', return_value=[dict(ITEM, time=1)])
    @patch('profit_view.reference_price', return_value=KEY)
    def test_no_candidates_explains_why_and_starts_nothing(self, key, catalog):
        scan_job._current = None
        app = AppTest.from_file(str(Path(__file__).with_name('app.py')), default_timeout=20).run()
        app.radio(key='desk_mode').set_value('Profit-Scanner').run()
        next(b for b in app.button if b.label == 'Alle Items durchsuchen').click().run()
        self.assertTrue(any('keine passenden Items' in i.value for i in app.info))
        self.assertIsNone(scan_job.current())


if __name__ == '__main__':
    unittest.main()
