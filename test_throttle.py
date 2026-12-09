import testenv  # noqa: F401  (must stay first: isolates the key store)
import time
import unittest
from unittest.mock import Mock, patch

import throttle
from market import MarketError, SourcePaused, get


def response(status=200, headers=None):
    r = Mock()
    r.status_code = status
    r.headers = headers or {}
    if status >= 400:
        import requests
        error = requests.HTTPError(response=r)
        r.raise_for_status.side_effect = error
    return r


class ThrottleTests(unittest.TestCase):
    def setUp(self):
        throttle.reset()

    def test_requests_to_one_site_are_spaced(self):
        with patch.dict(throttle.POLICY, {"slow.test": (0.2, 0)}):
            start = time.time()
            for _ in range(3):
                throttle.pace("slow.test")
            self.assertGreaterEqual(time.time() - start, 0.38)

    def test_limit_answer_pauses_site_and_sends_nothing_more(self):
        with patch("market.requests.get", return_value=response(429, {"Retry-After": "300"})) as sent:
            with self.assertRaises(MarketError):
                get("https://everyday.tf/item/1")
            self.assertEqual(sent.call_count, 1)
            with self.assertRaises(SourcePaused) as raised:
                get("https://everyday.tf/item/2")
            self.assertEqual(sent.call_count, 1)  # nothing was sent during the pause
            self.assertEqual(raised.exception.status, 429)
        self.assertIn("everyday.tf", throttle.paused_hosts())
        self.assertGreaterEqual(throttle.paused_hosts()["everyday.tf"] - time.time(), 290)

    def test_the_answer_that_starts_a_pause_already_reports_the_pause(self):
        with patch("market.requests.get", return_value=response(503)):
            with self.assertRaises(SourcePaused) as raised:
                get("https://crate.tf/item/725-6")
        self.assertEqual(raised.exception.status, 503)
        self.assertIn("Serverfehler der Seite (503)", str(raised.exception))
        self.assertIn("Pause bis", str(raised.exception))

    def test_other_sites_keep_working_during_a_pause(self):
        throttle.report("stntrading.eu", 403)
        with patch.dict(throttle.POLICY, {"everyday.tf": (0, 0)}), \
                patch("market.requests.get", return_value=response(200)) as sent:
            get("https://everyday.tf/item/3")
            self.assertEqual(sent.call_count, 1)
        with self.assertRaises(SourcePaused):
            get("https://stntrading.eu/item/tf2/Test")

    def test_repeated_limits_extend_the_pause_up_to_a_maximum(self):
        waits = []
        for _ in range(8):
            throttle.report("crate.tf", 429)
            waits.append(throttle.paused_hosts()["crate.tf"] - time.time())
        self.assertLess(waits[0], waits[1])
        self.assertLessEqual(max(waits), throttle.MAX_COOLDOWN + 1)

    def test_private_steam_inventory_is_not_a_rate_limit(self):
        throttle.report("steamcommunity.com", 403)
        self.assertEqual(throttle.paused_hosts(), {})
        throttle.report("steamcommunity.com", 429)
        self.assertIn("steamcommunity.com", throttle.paused_hosts())

    def test_same_page_is_cached_briefly(self):
        with patch.dict(throttle.POLICY, {"cache.test": (0, 60)}), \
                patch("market.requests.get", return_value=response(200)) as sent:
            first = get("https://cache.test/a", params={"q": 1})
            second = get("https://cache.test/a", params={"q": 1})
            get("https://cache.test/a", params={"q": 2})
            self.assertIs(first, second)
            self.assertEqual(sent.call_count, 2)
            throttle.clear_cache()
            get("https://cache.test/a", params={"q": 1})
            self.assertEqual(sent.call_count, 3)

    def test_failed_answers_are_not_cached(self):
        with patch.dict(throttle.POLICY, {"fail.test": (0, 60)}), \
                patch("market.requests.get", return_value=response(404)) as sent:
            for _ in range(2):
                with self.assertRaises(MarketError):
                    get("https://fail.test/x")
            self.assertEqual(sent.call_count, 2)

    def test_scan_stops_instead_of_asking_paused_sites(self):
        from decimal import Decimal
        from profit_scanner import ScanSettings, scan_items
        for host in throttle.SCAN_HOSTS:
            throttle.report(host, 429)
        items = [{"name": f"Item {i}", "sku": f"{i};6"} for i in range(5)]
        with patch("profit_scanner.collect_listings") as collect:
            deals, coverage = scan_items(items, ScanSettings(Decimal(1000)), Decimal(60), Decimal(60))
        collect.assert_not_called()
        self.assertEqual((deals, coverage), ([], []))


if __name__ == "__main__":
    unittest.main()
