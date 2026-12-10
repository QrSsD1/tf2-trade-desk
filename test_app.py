import testenv  # noqa: F401  (must stay first: isolates the key store)
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest
from market import Listing

ITEM = {"name": "Non-Craftable Tour of Duty Ticket", "sku": "725;6;uncraftable"}
QUOTE = dict(ITEM, buy={"keys":0,"metal":34.66}, sell={"keys":0,"metal":35}, time=1796747662)
KEY = {"buy":{"keys":0,"metal":73.88},"sell":{"keys":0,"metal":74.88},"time":1796747662}


class AppTests(unittest.TestCase):
    def app(self):
        return AppTest.from_file(str(Path(__file__).with_name("app.py")), default_timeout=20).run()

    def test_initial_screen_has_no_demo_prices(self):
        app = self.app()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.metric), 0)
        self.assertTrue(any("Itemname" in x.label for x in app.text_input))
        self.assertEqual(len([b for b in app.button if b.label=="Anmelden"]),8)

    @patch("market.search_items", return_value=[])
    def test_screenshot_search_sends_only_the_selected_item_name(self, search):
        import base64
        app = self.app()
        item = "Mann Co. Supply Crate Key"
        app.session_state["image_bytes"] = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=")
        app.session_state["image_digest"] = "ocr-search"
        app.session_state["candidates"] = [item]
        app.session_state["traits"] = {"quality": None}
        app.session_state["ocr"] = [f"Private screenshot text {item}"]
        app.run()
        self.assertFalse(app.exception)
        search.assert_called_once_with(item)

    @patch("market.search_items")
    def test_unusual_without_effect_never_prices_a_random_effect(self, search):
        import base64
        app = self.app()
        app.session_state["image_bytes"] = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=")
        app.session_state["image_digest"] = "test"
        app.session_state["candidates"] = ["Splitting Headache"]
        app.session_state["traits"] = {"quality":5,"effect":None}
        app.session_state["ocr"] = ["Schädelspaltende", "Kopfschmerzen -", "Ungewohnlich"]
        app.run()
        self.assertFalse(app.exception)
        self.assertTrue(any(x.label=="Unusual-Effekt" for x in app.selectbox))
        self.assertEqual(len(app.metric),0)
        search.assert_not_called()

    @patch("market.collect_listings", return_value=([],[],[]))
    @patch("market.reference_price")
    @patch("market.recognized_item")
    def test_recognized_sapped_search_can_be_retried(self, resolve, price, listings):
        import base64
        item = {"name":"Sapped Splitting Headache","sku":"31390;5;u295"}
        resolve.return_value = item
        price.side_effect = lambda sku: KEY if sku=="5021;6" else dict(QUOTE,**item)
        app = self.app()
        app.session_state["image_bytes"] = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=")
        app.session_state["image_digest"] = "sapped"
        app.session_state["candidates"] = ["Splitting Headache"]
        app.session_state["traits"] = {"quality":5,"effect":296}
        app.session_state["ocr"] = ["Ungewöhnlicher Effekt: Sabotiert"]
        app.session_state["results"] = []
        app.session_state["selected_identity"] = ("Splitting Headache",5,295)
        app.run()
        self.assertFalse(app.exception)
        resolve.assert_called_with("Splitting Headache",5,295)
        self.assertTrue(any(x.value=="Sapped Splitting Headache" for x in app.subheader))
        next(x for x in app.button if x.label=="Angebote suchen").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(resolve.call_count,2)

    @patch("market.trade_link", return_value="https://steamcommunity.com/tradeoffer/new/?partner=123&token=example")
    @patch("market.collect_listings")
    @patch("market.reference_price")
    @patch("market.search_items", return_value=[ITEM])
    def test_search_displays_real_source_prices_and_quantity_filter(self, search, price, listings, link):
        price.side_effect = lambda sku: KEY if sku=="5021;6" else QUOTE
        listings.return_value = ([
            Listing("sell", {"keys":0,"metal":35},"Seller","everyday.tf","https://everyday.tf/item/131",stock=3),
            Listing("sell", {"keys":0,"metal":34},"Only one","everyday.tf","https://everyday.tf/item/131",stock=1),
            Listing("buy", {"keys":0,"metal":34.66},"Buyer","everyday.tf","https://everyday.tf/item/131",stock=10),
        ], [], [])
        app = self.app()
        next(x for x in app.text_input if "Itemname" in x.label).set_value(ITEM["name"])
        next(x for x in app.button if x.label=="Item suchen").click().run()
        self.assertFalse(app.exception)
        self.assertIn("34,00 Ref", [m.value for m in app.metric])
        app.number_input[0].set_value(3).run()
        self.assertFalse(app.exception)
        self.assertNotIn("34,00 Ref", [m.value for m in app.metric])
        self.assertIn("35,00 Ref", [m.value for m in app.metric])
        self.assertTrue(any(b.label=="Zum günstigsten Angebot" for b in app.button))
        self.assertTrue(any(b.label=="Zum höchsten Gebot" for b in app.button))


    @patch("market.collect_listings", return_value=([], [], []))
    @patch("market.reference_price", return_value=QUOTE)
    @patch("market.search_items", return_value=[])
    def test_empty_new_search_clears_previous_result(self, search, price, offers):
        app = self.app()
        app.button(key="pick_Hut").click().run()
        self.assertEqual(app.session_state["results"][0]["sku"], "31390;5;u295")
        app.text_input(key="search_query").set_value("does-not-exist")
        next(b for b in app.button if b.label == "Item suchen").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.metric), 0)
        self.assertTrue(any("Keine passende Variante" in msg.value for msg in app.info))

    @patch("market.collect_listings")
    @patch("market.reference_price")
    def test_estimate_and_bulk_offers_use_scrap_and_stock(self, price, offers):
        price.side_effect = lambda sku: KEY if sku == "5021;6" else QUOTE
        offers.return_value = ([Listing("sell", {"metal": 1}, "A", "everyday.tf", "", stock=None)], [], [])
        app = self.app()
        app.button(key="pick_Ticket").click().run()
        metrics = {m.label: m.value for m in app.metric}
        self.assertEqual(metrics["Geschätzter Marktwert"], "34,88 Ref")
        self.assertEqual(metrics["Du kaufst ab"], "1,00 Ref")
        app.number_input[0].set_value(2).run()
        self.assertEqual(next(m.value for m in app.metric if m.label == "Du kaufst ab"), "—")


if __name__ == "__main__":
    unittest.main()
