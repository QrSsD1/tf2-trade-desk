import testenv  # noqa: F401  (must stay first: isolates the key store)
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from streamlit.testing.v1 import AppTest

import market_apis
import throttle
from market import MarketError, collect_listings
from marketplaces import ManualSearch, NotListed, crate_listings, stn_listings

NAME = "Strange Specialized Killstreak Carbonado Botkiller Medi Gun Mk.I"
SKU = "903;11;kt-2"
URL = "https://stntrading.eu/item/tf2/x"


def reply(status=200, body=None, headers=None):
    response = MagicMock()
    response.status_code = status
    response.headers = headers or {}
    response.json.return_value = body
    return response


STN_OK = {"success": 1, "item": {"full_name": NAME,
          "pricing": {"buy": {"keys": 1, "metal": 10.0}, "sell": {"keys": 1, "metal": 12.33}},
          "stock": {"level": 3, "level_for_quick_buy": 2, "limit": 10}}}


class Base(unittest.TestCase):
    def setUp(self):
        throttle.reset()
        market_apis.reset()
        patcher = patch.object(throttle, "pace")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(market_apis.reset)
        self.addCleanup(throttle.reset)


class StnApiTests(Base):
    @patch("market_apis.requests.get")
    def test_prices_and_stock_become_a_bid_and_an_ask(self, get):
        market_apis.configure(stn="KEY")
        get.return_value = reply(200, STN_OK, {"X-Api-Credit-Available": "100", "X-Api-Credit-Cost": "3"})
        offers = market_apis.stn_api_listings(NAME, URL)
        by_side = {o.side: o for o in offers}
        self.assertEqual(by_side["buy"].price, {"keys": 1, "metal": 10.0})    # STN pays the lower price
        self.assertEqual(by_side["buy"].stock, 7)                              # limit - level: room to buy more
        self.assertEqual(by_side["sell"].price, {"keys": 1, "metal": 12.33})  # STN asks the higher price
        self.assertEqual(by_side["sell"].stock, 3)                             # level: in stock
        self.assertEqual(get.call_args.kwargs["params"], {"full_name": NAME, "apikey": "KEY"})
        self.assertIn("API", offers.note)
        self.assertEqual(market_apis.credit()["available"], 97)  # 100 before the call, 3 spent

    @patch("market_apis.requests.get")
    def test_keeps_the_api_side_when_key_and_metal_amounts_cross(self, get):
        market_apis.configure(stn="KEY")
        swapped = {"success": 1, "item": {"pricing": {"buy": {"keys": 2, "metal": 0}, "sell": {"keys": 1, "metal": 50}},
                                          "stock": {"level": 1, "limit": 5}}}
        get.return_value = reply(200, swapped)
        by_side = {o.side: o for o in market_apis.stn_api_listings(NAME, URL)}
        self.assertEqual(by_side["buy"].price, {"keys": 2, "metal": 0.0})
        self.assertEqual(by_side["sell"].price, {"keys": 1, "metal": 50.0})

    @patch("market_apis.requests.get")
    def test_one_sided_stn_prices_keep_their_side(self, get):
        market_apis.configure(stn="KEY")
        for side, metal in (("buy", 10), ("sell", 11)):
            with self.subTest(side=side):
                throttle.clear_cache()
                get.return_value = reply(200, {"success": 1, "item": {
                    "pricing": {side: {"metal": metal}}, "stock": {"level": 3, "limit": 10}}})
                offers = market_apis.stn_api_listings(NAME, URL)
                self.assertEqual([(o.side, o.price["metal"], o.stock) for o in offers],
                                 [(side, metal, 7 if side == "buy" else 3)])

    @patch("market_apis.requests.get")
    def test_full_stock_means_no_ask_and_no_room_means_no_bid(self, get):
        market_apis.configure(stn="KEY")
        get.return_value = reply(200, {"success": 1, "item": {"pricing": STN_OK["item"]["pricing"], "stock": {"level": 0, "limit": 0}}})
        self.assertEqual(list(market_apis.stn_api_listings(NAME, URL)), [])

    @patch("market_apis.requests.get")
    def test_rejected_key_switches_the_api_off_until_the_key_changes(self, get):
        market_apis.configure(stn="BAD")
        get.return_value = reply(401, {"success": 0, "error": "Invalid API key"})
        with self.assertRaises(market_apis.ApiUnavailable):
            market_apis.stn_api_listings(NAME, URL)
        self.assertFalse(market_apis.stn_enabled())
        get.reset_mock()
        with self.assertRaises(market_apis.ApiUnavailable):
            market_apis.stn_api_listings(NAME, URL)
        get.assert_not_called()  # no second call with a key that was refused
        market_apis.configure(stn="NEW")
        self.assertTrue(market_apis.stn_enabled())

    @patch("market_apis.requests.get")
    def test_stn_reports_a_wrong_key_as_http_200_with_success_0(self, get):
        market_apis.configure(stn="BAD")
        get.return_value = reply(200, {"success": 0, "error": "Invalid API Key"})  # the real answer, measured
        with self.assertRaises(market_apis.ApiUnavailable):
            market_apis.stn_api_listings(NAME, URL)
        self.assertFalse(market_apis.stn_enabled())
        self.assertEqual(market_apis.check_stn_key("BAD"), (False, "STN.Trading hat den Schlüssel abgelehnt."))

    @patch("market_apis.requests.get")
    def test_api_errors_and_missing_credits_fall_back_with_a_reason(self, get):
        market_apis.configure(stn="KEY")
        get.return_value = reply(400, {"success": 0, "error": "Item not found"})
        with self.assertRaisesRegex(market_apis.ApiUnavailable, "Item not found"):
            market_apis.stn_api_listings(NAME, URL)
        get.return_value = reply(402, {"success": 0})
        with self.assertRaisesRegex(market_apis.ApiUnavailable, "Credits"):
            market_apis.stn_api_listings(NAME, URL)
        self.assertFalse(market_apis.stn_enabled())  # credits are 0 now

    def test_modes_decide_when_the_credit_costing_api_is_used(self):
        self.assertFalse(market_apis.stn_enabled())  # no key
        market_apis.configure(stn="KEY", stn_mode="single")
        self.assertTrue(market_apis.stn_enabled(bulk=False))
        self.assertFalse(market_apis.stn_enabled(bulk=True))  # scans spare the credits
        market_apis.configure(stn="KEY", stn_mode="always")
        self.assertTrue(market_apis.stn_enabled(bulk=True))
        market_apis.configure(stn="KEY", stn_mode="off")
        self.assertFalse(market_apis.stn_enabled())
        market_apis.configure(stn="KEY", stn_mode="nonsense")
        self.assertTrue(market_apis.stn_enabled())  # unknown mode falls back to the safe default

    @patch("market_apis.requests.get")
    def test_low_credit_keeps_the_api_off(self, get):
        market_apis.configure(stn="KEY")
        get.return_value = reply(200, STN_OK, {"X-Api-Credit-Available": "21", "X-Api-Credit-Cost": "3"})
        market_apis.stn_api_listings(NAME, URL)
        self.assertFalse(market_apis.stn_enabled())  # 18 left, below the limit of 20

    @patch("marketplaces.market_html", return_value="<html>Item not found!</html>")
    @patch("market_apis.requests.get")
    def test_stn_listings_uses_the_api_first_and_the_page_when_the_api_fails(self, get, page):
        market_apis.configure(stn="KEY")
        get.return_value = reply(200, STN_OK)
        offers = stn_listings(NAME, SKU)
        self.assertEqual(len(offers), 2)
        page.assert_not_called()
        market_apis.reset()
        throttle.reset()
        market_apis.configure(stn="KEY")
        get.return_value = reply(400, {"success": 0, "error": "Item not found"})
        with self.assertRaises(NotListed):  # the page is read and says "Item not found"
            stn_listings(NAME, SKU)
        page.assert_called_once()

    @patch("marketplaces.market_html", return_value="<html>Item not found!</html>")
    @patch("market_apis.requests.get")
    def test_scans_do_not_touch_the_stn_api_by_default(self, get, page):
        market_apis.configure(stn="KEY")
        with self.assertRaises(NotListed):
            stn_listings(NAME, SKU, bulk=True)
        get.assert_not_called()


CRATE_PAGE_1 = {"items": [{"sku": "5021;6", "buy_price": {"keys": 0, "refined": 57.88}, "sell_price": {"keys": 0, "refined": 58.22},
                           "user_can_buy_qty": 12, "user_can_sell_qty": 8, "updated_at": "2026-12-09T10:00:00Z"}],
                "total": 2, "page": 1, "limit": 250, "has_more": True}
CRATE_PAGE_2 = {"items": [{"sku": "5822;6", "buy_price": {"keys": 0, "refined": 1.0}, "sell_price": None,
                           "user_can_buy_qty": 0, "user_can_sell_qty": None, "updated_at": "2026-12-09T10:00:00Z"}],
                "total": 2, "page": 2, "limit": 250, "has_more": False}


class CrateApiTests(Base):
    @patch("market_apis.requests.get")
    def test_catalog_is_read_page_by_page_and_cached(self, get):
        market_apis.configure(crate="CKEY")
        get.side_effect = [reply(200, CRATE_PAGE_1), reply(200, CRATE_PAGE_2)]
        catalog = market_apis.crate_catalog()
        self.assertEqual(set(catalog), {"5021;6", "5822;6"})
        self.assertEqual([c.kwargs["params"]["page"] for c in get.call_args_list], [1, 2])
        self.assertEqual(get.call_args.kwargs["headers"], {"X-API-Key": "CKEY"})
        get.reset_mock()
        market_apis.crate_catalog()
        get.assert_not_called()  # a minute of cache: a scan of any size costs no further request

    @patch("market_apis.requests.get")
    def test_listings_use_the_quantities_of_the_catalog(self, get):
        market_apis.configure(crate="CKEY")
        get.side_effect = [reply(200, CRATE_PAGE_1), reply(200, CRATE_PAGE_2)]
        offers = market_apis.crate_api_listings("5021;6", "https://crate.tf/item/5021-6")
        by_side = {o.side: o for o in offers}
        self.assertEqual((by_side["buy"].price, by_side["buy"].stock), ({"keys": 0, "metal": 57.88}, 8))
        self.assertEqual((by_side["sell"].price, by_side["sell"].stock), ({"keys": 0, "metal": 58.22}, 12))
        self.assertEqual(by_side["buy"].updated, "2026-12-09T10:00:00Z")
        # a missing price or zero quantity gives no offer
        self.assertEqual(list(market_apis.crate_api_listings("5822;6", "u")), [])
        self.assertIsNone(market_apis.crate_api_listings("205;6;kt-3", "u"))

    @patch("marketplaces.market_html", side_effect=AssertionError("page must not be read"))
    @patch("market_apis.requests.get")
    def test_crate_listings_trusts_the_catalog_for_not_listed(self, get, page):
        market_apis.configure(crate="CKEY")
        get.side_effect = [reply(200, CRATE_PAGE_1), reply(200, CRATE_PAGE_2)]
        self.assertEqual(len(crate_listings("5021;6")), 2)
        with self.assertRaises(NotListed):
            crate_listings(SKU)
        page.assert_not_called()

    @patch("market_apis.crate_catalog")
    def test_one_sided_crate_prices_keep_their_side(self, catalog):
        for side, quantity_key, stock in (("buy", "user_can_sell_qty", 8), ("sell", "user_can_buy_qty", 12)):
            with self.subTest(side=side):
                catalog.return_value = {"5021;6": {f"{side}_price": {"refined": 58}, quantity_key: stock}}
                offers = market_apis.crate_api_listings("5021;6", "https://crate.tf/item/5021-6")
                self.assertEqual([(o.side, o.price["metal"], o.stock) for o in offers], [(side, 58, stock)])

    @patch("marketplaces.market_html")
    @patch("market_apis.requests.get")
    def test_rejected_crate_key_only_offers_manual_review(self, get, page):
        market_apis.configure(crate="BAD")
        get.return_value = reply(401, {"detail": "invalid_api_key"})
        with self.assertRaisesRegex(ManualSearch, "Schlüssel abgelehnt"):
            crate_listings(SKU)
        get.reset_mock()
        with self.assertRaises(ManualSearch):
            crate_listings(SKU)
        get.assert_not_called()
        page.assert_not_called()

    @patch("marketplaces.market_html")
    @patch("market_apis.requests.get")
    def test_without_a_key_crate_does_not_make_requests(self, get, page):
        with self.assertRaisesRegex(ManualSearch, "kein API-Schlüssel"):
            crate_listings(SKU)
        get.assert_not_called()
        page.assert_not_called()


class KeyCheckTests(Base):
    @patch("market_apis.requests.get")
    def test_stn_check_shows_the_credit_balance(self, get):
        get.return_value = reply(200, {"success": 1, "credit": 2024})
        ok, text = market_apis.check_stn_key("KEY")
        self.assertTrue(ok)
        self.assertIn("2024", text)
        get.return_value = reply(401, {"success": 0})
        self.assertFalse(market_apis.check_stn_key("KEY2")[0])
        self.assertEqual(market_apis.check_stn_key(""), (False, "Kein Schlüssel eingetragen."))

    @patch("market_apis.requests.get")
    def test_crate_check_reads_the_key_rate(self, get):
        get.return_value = reply(200, {"buy_refined": 57.88, "sell_refined": 58.22, "updated_at": "x"})
        ok, text = market_apis.check_crate_key("KEY")
        self.assertTrue(ok)
        self.assertIn("57.88", text)
        get.return_value = reply(403, {"detail": "api_key_suspended"})
        self.assertFalse(market_apis.check_crate_key("KEY")[0])


class CollectTests(Base):
    @patch("marketplaces.scrap_listings", return_value=[])
    @patch("market.everyday_listings", return_value=[])
    @patch("market_apis.requests.get")
    def test_source_report_names_the_api_route(self, get, everyday, scrap):
        market_apis.configure(stn="KEY", crate="CKEY")
        get.side_effect = lambda url, **kw: (reply(200, STN_OK) if "stntrading" in url else
                                             reply(200, CRATE_PAGE_1 if kw["params"]["page"] == 1 else CRATE_PAGE_2))
        offers, errors, reports = collect_listings("Mann Co. Supply Crate Key", "5021;6")
        states = {r.source: r for r in reports}
        self.assertIn("STN-API", states["STN.Trading"].message)
        self.assertIn("Crate.tf-API", states["Crate.tf"].message)
        self.assertEqual(errors, [])


class SettingsTests(unittest.TestCase):
    def setUp(self):
        market_apis.reset()
        self.addCleanup(market_apis.reset)

    def test_settings_have_the_api_fields_and_hand_the_keys_to_the_apis(self):
        app = AppTest.from_file(str(Path(__file__).with_name("app.py")), default_timeout=20).run()
        app.text_input(key="stn_api_key_input").set_value("STNKEY")
        app.text_input(key="crate_api_key_input").set_value("CRATEKEY").run()
        self.assertFalse(app.exception)
        self.assertEqual(market_apis._config["stn"], "STNKEY")
        self.assertEqual(market_apis._config["crate"], "CRATEKEY")
        self.assertEqual(market_apis._config["stn_mode"], "single")
        app.selectbox(key="stn_api_mode").set_value("always").run()
        self.assertEqual(market_apis._config["stn_mode"], "always")
        app.selectbox(key="bptf_plan").set_value("premium").run()
        app.selectbox(key="bptf_scan").set_value("always").run()
        self.assertEqual((market_apis._config["bptf_plan"], market_apis._config["bptf_scan"]), ("premium", "always"))
        self.assertEqual(throttle._policy("backpack.tf")[0], 1.5)

    @patch("market_apis.requests.get")
    def test_test_button_reports_per_service(self, get):
        get.return_value = reply(200, {"success": 1, "credit": 55})
        throttle.reset()
        with patch.object(throttle, "pace"):
            app = AppTest.from_file(str(Path(__file__).with_name("app.py")), default_timeout=20).run()
            app.text_input(key="stn_api_key_input").set_value("STNKEY").run()
            next(b for b in app.button if b.label == "API-Schlüssel testen").click().run()
        self.assertTrue(any("55 Credits" in s.value for s in app.success))


if __name__ == "__main__":
    unittest.main()
