import testenv  # noqa: F401  (must stay first: isolates the key store)
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

import open_tab
from market import Listing

ITEM = {"name": "Non-Craftable Tour of Duty Ticket", "sku": "725;6;uncraftable"}
QUOTE = dict(ITEM, buy={"keys": 0, "metal": 34.66}, sell={"keys": 0, "metal": 35}, time=1796747662)
KEY = {"buy": {"keys": 0, "metal": 73.88}, "sell": {"keys": 0, "metal": 74.88}, "time": 1796747662}
LISTING_URL = "https://everyday.tf/item/131"
TRADE_URL = "https://steamcommunity.com/tradeoffer/new/?partner=123&token=example"


class AllowedTests(unittest.TestCase):
    def test_only_known_markets_trade_links_and_the_steam_inventory(self):
        ok = open_tab.allowed_target
        self.assertTrue(ok("everyday.tf", LISTING_URL))
        self.assertTrue(ok("STN.Trading", "https://stntrading.eu/item/tf2/Name%20Tag"))
        self.assertTrue(ok("everyday.tf", TRADE_URL))
        self.assertTrue(ok(open_tab.STEAM_INVENTORY, "https://steamcommunity.com/profiles/76561199100000000/inventory/"))

    def test_everything_else_is_refused(self):
        ok = open_tab.allowed_target
        for site, url in [("everyday.tf", "http://everyday.tf/item/1"),                  # not https
                          ("everyday.tf", "javascript:alert(1)"),
                          ("everyday.tf", "https://evil.example/item/1"),                  # other host
                          ("everyday.tf", "https://everyday.tf.evil.example/item/1"),
                          ("everyday.tf", "https://user:pw@everyday.tf/item/1"),            # credentials in the address
                          ("Unbekannt", LISTING_URL),                                       # not a known market
                          ("everyday.tf", "https://steamcommunity.com/id/someone"),         # Steam, but not a trade link
                          (open_tab.STEAM_INVENTORY, "https://steamcommunity.com/profiles/123/inventory/"),
                          (open_tab.STEAM_INVENTORY, "https://steamcommunity.com.evil.example/profiles/76561199100000000/inventory/"),
                          (open_tab.STEAM_INVENTORY, LISTING_URL)]:
            self.assertFalse(ok(site, url), (site, url))


def script_open(site, url):
    import open_tab as module
    module.open_in_tab(site, url)


class OpenInTabTests(unittest.TestCase):
    def run_script(self, site, url):
        return AppTest.from_function(script_open, args=(site, url), default_timeout=20).run()

    def test_a_tab_request_reaches_the_browser_with_a_fallback_link(self):
        app = self.run_script("everyday.tf", LISTING_URL)
        self.assertFalse(app.exception)
        components = app.get("bidi_component")
        self.assertEqual(len(components), 1)
        data = json.loads(components[0].proto.json)
        self.assertEqual(data["url"], LISTING_URL)
        self.assertTrue(data["nonce"])
        self.assertTrue(any("neuen Tab" in s.value for s in app.success))
        self.assertEqual([b.url for b in app.get("link_button")], [LISTING_URL])

    def test_every_request_gets_its_own_nonce_so_a_rerun_never_reopens_a_tab(self):
        first = json.loads(self.run_script("everyday.tf", LISTING_URL).get("bidi_component")[0].proto.json)
        second = json.loads(self.run_script("everyday.tf", LISTING_URL).get("bidi_component")[0].proto.json)
        self.assertNotEqual(first["nonce"], second["nonce"])

    def test_a_refused_address_opens_nothing(self):
        app = self.run_script("everyday.tf", "https://evil.example/x")
        self.assertFalse(app.exception)
        self.assertEqual(len(app.get("bidi_component")), 0)
        self.assertTrue(app.error)
        self.assertEqual(len(app.get("link_button")), 0)

    def test_the_script_only_opens_https_addresses_and_opens_each_request_once(self):
        js = open_tab.JS
        self.assertIn('startsWith("https://")', js)
        self.assertIn("seen.has(data.nonce)", js)
        self.assertIn("tab.opener = null", js)


class AppOpenTests(unittest.TestCase):
    def app(self):
        return AppTest.from_file(str(Path(__file__).with_name("app.py")), default_timeout=20).run()

    def compare(self):
        app = self.app()
        app.button(key="pick_Ticket").click().run()
        self.assertFalse(app.exception)
        return app

    @patch("market.trade_link", return_value=TRADE_URL)
    @patch("market.collect_listings")
    @patch("market.reference_price")
    def test_the_offer_buttons_open_a_tab_in_this_browser_by_default(self, price, listings, link):
        price.side_effect = lambda sku: KEY if sku == "5021;6" else QUOTE
        listings.return_value = ([Listing("sell", {"keys": 0, "metal": 35}, "Seller", "everyday.tf", LISTING_URL, stock=3,
                                          steamid="76561199100000000"),
                                  Listing("buy", {"keys": 0, "metal": 34.66}, "Buyer", "everyday.tf", LISTING_URL, stock=10)], [], [])
        with patch("trading_browser.TradingBrowser.open") as separate_window:
            app = self.compare()
            next(b for b in app.button if b.label == "Zum günstigsten Angebot").click().run()
        self.assertFalse(app.exception)
        separate_window.assert_not_called()  # no extra Chrome window
        data = json.loads(app.get("bidi_component")[-1].proto.json)
        self.assertEqual(data["url"], TRADE_URL)  # the seller's Steam trade link, opened in a tab of this browser

    @patch("market.trade_link", return_value="")
    @patch("market.collect_listings")
    @patch("market.reference_price")
    def test_the_old_behaviour_stays_available_as_a_setting(self, price, listings, link):
        price.side_effect = lambda sku: KEY if sku == "5021;6" else QUOTE
        listings.return_value = ([Listing("sell", {"keys": 0, "metal": 35}, "Seller", "everyday.tf", LISTING_URL, stock=3)], [], [])
        with patch("trading_browser.TradingBrowser.open") as separate_window:
            app = self.compare()
            app.selectbox(key="open_mode").set_value("window").run()
            next(b for b in app.button if b.label == "Zum günstigsten Angebot").click().run()
        self.assertFalse(app.exception)
        separate_window.assert_called_once()
        self.assertEqual(separate_window.call_args.args[0], "everyday.tf")
        self.assertEqual(len([c for c in app.get("bidi_component") if json.loads(c.proto.json).get("url")]), 0)

    def test_the_market_list_opens_pages_and_logins_in_tabs(self):
        app = self.app()
        with patch("trading_browser.TradingBrowser.open") as separate_window:
            next(b for b in app.button if b.key == "login-STN.Trading").click().run()
        self.assertFalse(app.exception)
        separate_window.assert_not_called()
        self.assertEqual(json.loads(app.get("bidi_component")[-1].proto.json)["url"], "https://stntrading.eu/login")


if __name__ == "__main__":
    unittest.main()
