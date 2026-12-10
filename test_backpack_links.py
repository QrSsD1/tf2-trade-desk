import testenv  # noqa: F401  (must stay first: isolates the key store)
import json
import re
import unittest
from unittest.mock import MagicMock, patch

import streamlit as st
from streamlit.testing.v1 import AppTest

import app as desk_module  # noqa: F401  imported before any patching: it binds names such as trade_link
from market import Listing, _backpack_rows, backpack_item_url, collect_listings
from marketplaces import extra_market_links

STATS = "https://backpack.tf/stats/"


class UrlTests(unittest.TestCase):
    def test_a_crate_goes_to_its_series_page(self):
        self.assertEqual(backpack_item_url("Mann Co. Supply Crate #101", "5022;6;c101"),
                         STATS + "Unique/Mann%20Co.%20Supply%20Crate/Tradable/Craftable/101")

    def test_common_variants(self):
        cases = [("Mann Co. Supply Crate Key", "5021;6", "Unique/Mann%20Co.%20Supply%20Crate%20Key/Tradable/Craftable"),
                 ("Strange Professional Killstreak Rocket Launcher", "205;11;kt-3",
                  "Strange/Professional%20Killstreak%20Rocket%20Launcher/Tradable/Craftable"),
                 ("Non-Craftable Tour of Duty Ticket", "725;6;uncraftable", "Unique/Tour%20of%20Duty%20Ticket/Tradable/Non-Craftable"),
                 ("Sapped Splitting Headache", "31390;5;u295", "Unusual/Splitting%20Headache/Tradable/Craftable/295"),
                 ("Vintage Team Captain", "378;3", "Vintage/Team%20Captain/Tradable/Craftable"),
                 ("Collector's Specialized Killstreak Brass Beast", "312;14;kt-2",
                  "Collector%27s/Specialized%20Killstreak%20Brass%20Beast/Tradable/Craftable"),
                 ("Non-Craftable Mann Co. Supply Crate #5", "5022;6;uncraftable;c5",
                  "Unique/Mann%20Co.%20Supply%20Crate/Tradable/Non-Craftable/5")]
        for name, sku, tail in cases:
            self.assertEqual(backpack_item_url(name, sku), STATS + tail, sku)

    def test_a_unique_item_that_merely_starts_with_a_quality_word_keeps_its_name(self):
        self.assertEqual(backpack_item_url("Strange Part: Kills", "6001;6"), STATS + "Unique/Strange%20Part%3A%20Kills/Tradable/Craftable")

    def test_without_enough_information_only_the_search_parameter_every_link_has_is_used(self):
        self.assertEqual(backpack_item_url("Some Item", None), "https://backpack.tf/classifieds?item=Some+Item")
        self.assertEqual(backpack_item_url("Some Item", "1;99"), "https://backpack.tf/classifieds?item=Some+Item")
        self.assertEqual(backpack_item_url("", "1;6"), "https://backpack.tf/classifieds")

    def test_the_address_never_carries_a_sku_parameter_or_a_raw_semicolon(self):
        for name, sku in [("Mann Co. Supply Crate #101", "5022;6;c101"), ("X", "1;11;kt-3;festive"), ("Y", None)]:
            url = backpack_item_url(name, sku)
            self.assertNotIn("sku=", url)
            self.assertNotIn(";", url)
            self.assertTrue(url.startswith("https://backpack.tf/"))


class OfferLinkTests(unittest.TestCase):
    def rows(self, **extra):
        row = dict({"id": "440_1_2", "intent": "buy", "currencies": {"keys": 0, "metal": 20}, "user": {"name": "Buyer"},
                    "steamid": "76561199100000000", "bump": 1796000000}, **extra)
        response = MagicMock()
        response.json.return_value = {"listings": [row]}
        return response

    @patch("market.get")
    def test_a_backpack_offer_opens_the_item_page_not_the_old_sku_link(self, get):
        get.return_value = self.rows()
        offers, _, _ = _backpack_rows("Mann Co. Supply Crate #101", "5022;6;c101", "token", "Mann Co. Supply Crate #101")
        self.assertEqual(offers[0].listing_url, STATS + "Unique/Mann%20Co.%20Supply%20Crate/Tradable/Craftable/101")

    @patch("market.get")
    def test_the_source_report_and_the_market_list_use_the_same_address(self, get):
        expected = STATS + "Unique/Mann%20Co.%20Supply%20Crate/Tradable/Craftable/101"
        self.assertEqual(dict(extra_market_links("Mann Co. Supply Crate #101", "5022;6;c101"))["backpack.tf"], expected)
        with patch("marketplaces.crate_listings", return_value=[]), patch("marketplaces.stn_listings", return_value=[]), \
                patch("marketplaces.scrap_listings", return_value=[]), patch("market.everyday_listings", return_value=[]), \
                patch("market.backpack_listings", return_value=[]):
            _, _, reports = collect_listings("Mann Co. Supply Crate #101", "5022;6;c101", "token")
        self.assertEqual(next(r for r in reports if r.source == "backpack.tf").url, expected)

    def test_no_code_builds_a_classifieds_sku_link_any_more(self):
        from pathlib import Path
        for name in ("market.py", "marketplaces.py", "app.py", "bulk_sell.py"):
            text = (Path(__file__).with_name(name)).read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"classifieds\?[\"']?\s*\+?\s*urlencode\(\{[\"']sku|classifieds\?sku=", text), name)


def script_open(offer):
    import app as desk
    desk.open_offer(offer)


class OpenOfferTests(unittest.TestCase):
    def setUp(self):
        st.cache_data.clear()  # cached_trade_link remembers a seller's link for minutes
        self.addCleanup(st.cache_data.clear)

    def run_open(self, offer):
        return AppTest.from_function(script_open, args=(offer,), default_timeout=20).run()

    def offer(self, **kwargs):
        base = dict(side="buy", price={"keys": 0, "metal": 20}, seller="Buyer", source="backpack.tf",
                    listing_url=STATS + "Unique/Mann%20Co.%20Supply%20Crate/Tradable/Craftable/101",
                    steamid="76561199100000000", stock=1)
        base.update(kwargs)
        return Listing(**base)

    @patch("app.trade_link")
    def test_a_backpack_buyer_opens_the_item_page_and_no_everyday_lookup_is_made(self, trade_link):
        app = self.run_open(self.offer())
        self.assertFalse(app.exception)
        trade_link.assert_not_called()  # asking everyday.tf about a backpack.tf buyer only costs a request
        data = json.loads(app.get("bidi_component")[0].proto.json)
        self.assertEqual(data["url"], STATS + "Unique/Mann%20Co.%20Supply%20Crate/Tradable/Craftable/101")
        self.assertTrue(any("Suche das Gebot von Buyer" in i.value for i in app.info))

    def test_a_valid_trade_offer_link_still_wins(self):
        partner = 76561199100000000 - 76561197960265728
        trade = f"https://steamcommunity.com/tradeoffer/new/?partner={partner}&token=abc"
        app = self.run_open(self.offer(trade_url=trade))
        self.assertEqual(json.loads(app.get("bidi_component")[0].proto.json)["url"], trade)
        self.assertFalse(any("Suche das Gebot" in i.value for i in app.info))

    @patch("app.trade_link", return_value="https://steamcommunity.com/tradeoffer/new/?partner=123&token=x")
    def test_everyday_sellers_still_get_their_trade_link(self, trade_link):
        app = self.run_open(self.offer(source="everyday.tf", listing_url="https://everyday.tf/item/1"))
        trade_link.assert_called_once()
        self.assertTrue(json.loads(app.get("bidi_component")[0].proto.json)["url"].startswith("https://steamcommunity.com/tradeoffer/"))


if __name__ == "__main__":
    unittest.main()
