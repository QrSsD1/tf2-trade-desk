import testenv  # noqa: F401  (must stay first: isolates the key store)
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from streamlit.testing.v1 import AppTest

import app as desk
from market import Listing, MarketError, backpack_listings, collect_listings, get, stock_note
from marketplaces import SourceReport

SKU = "903;11;kt-2"
NAME = "Strange Specialized Killstreak Carbonado Botkiller Medi Gun Mk.I"


def answer(rows):
    response = MagicMock()
    response.json.return_value = {"listings": rows}
    return response


def row(intent="sell", keys=1, metal=5, **extra):
    return dict({"id": "x1", "intent": intent, "currencies": {"keys": keys, "metal": metal},
                 "user": {"name": "Seller"}, "steamid": "76561199100000000", "bump": 1796000000}, **extra)


class ReportTextTests(unittest.TestCase):
    def test_offers_without_quantity_are_not_called_stocked(self):
        stocked = Listing("buy", {"metal": 1}, "Bot", "STN.Trading", "https://stntrading.eu/", stock=3)
        loose = Listing("buy", {"metal": 1}, "Trader", "backpack.tf", "https://backpack.tf/")
        self.assertEqual(stock_note([stocked]), " mit Bestand")
        self.assertEqual(stock_note([loose, loose]), " ohne Mengenangabe")
        self.assertEqual(stock_note([stocked, loose]), ", davon 1 mit Bestand")
        self.assertEqual(stock_note([]), "")

    @patch("market.throttle.report")
    @patch("market.throttle.pace")
    @patch("market.requests.get")
    def test_a_server_error_is_named_as_such(self, request, pace, report):
        import requests
        response = MagicMock(status_code=503, headers={})
        response.raise_for_status.side_effect = requests.HTTPError(response=response)
        request.return_value = response
        with self.assertRaises(MarketError) as caught:
            get("https://crate.tf/item/725-6-test-server-error")
        self.assertIn("Serverfehler der Seite (503)", str(caught.exception))
        self.assertEqual(caught.exception.status, 503)


class BackpackSpecialOrderTests(unittest.TestCase):
    @patch("market.get")
    def test_dollar_prices_and_orders_for_special_pieces_are_left_out(self, get):
        # Reported case (Professional Killstreak Rocket Launcher, worth about 12 keys): a listing in USD showed as
        # "0,00 Ref" and a 46-key order for a double-spelled piece showed as the best bid.
        spelled = {"defindex": 18, "quality": 6, "attributes": [{"defindex": 2025, "float_value": 3},
                   {"defindex": 1007}, {"defindex": 1009}, {"defindex": 2013, "float_value": 2002},
                   {"defindex": 2014, "float_value": 1}, {"defindex": 229, "value": None}]}
        plain = {"defindex": 18, "quality": 6, "attributes": [{"defindex": 2025, "float_value": 3},
                 {"defindex": 229, "value": None}]}
        get.return_value = answer([row("buy", keys=46, metal=36.44, item=spelled),
                                   row("buy", keys=11, metal=71, item=plain),
                                   row("sell", keys=12, metal=24.11, item=dict(spelled)),
                                   dict(row("sell"), currencies={"usd": 29.99})])
        offers = backpack_listings("205;6;kt-3", "token", "Professional Killstreak Rocket Launcher")
        self.assertEqual(sorted((o.side, o.price["keys"]) for o in offers), [("buy", 11), ("sell", 12)])
        self.assertIn("1 nicht in Keys/Ref", offers.note)
        self.assertIn("1 Kaufgesuch nur für Sonderstücke", offers.note)

    def test_only_keys_and_refined_count_as_a_price(self):
        from market import plausible_offers, pure_price
        self.assertTrue(pure_price({"keys": 1}))
        self.assertTrue(pure_price({"metal": 0.11}))
        for bad in ({}, {"usd": 5}, {"keys": 0, "metal": 0}, {"keys": -1, "metal": 5}, {"metal": "x"}, None):
            self.assertFalse(pure_price(bad), bad)
        free = Listing("sell", {"keys": 0, "metal": 0}, "x", "everyday.tf", "u")
        self.assertEqual(plausible_offers("205;6;kt-3", [free]), ([], 1))


class BackpackTests(unittest.TestCase):
    def setUp(self):
        import market
        market._BPTF_FORM["form"] = None
        self.addCleanup(market._BPTF_FORM.update, form=None)

    @patch("market.get")
    def test_item_name_is_asked_first_and_listings_are_read(self, get):
        get.return_value = answer([row("sell"), row("buy", keys=0, metal=40)])
        offers = backpack_listings(SKU, "token", NAME)
        self.assertEqual(get.call_count, 1)
        self.assertEqual(get.call_args.kwargs["params"]["sku"], NAME)
        self.assertEqual([o.side for o in offers], ["sell", "buy"])
        self.assertIn("Name: 2 Einträge", offers.note)

    @patch("market.get")
    def test_sku_form_is_the_fallback_when_the_name_gives_nothing(self, get):
        get.side_effect = [answer([]), answer([row("sell")])]
        offers = backpack_listings(SKU, "token", NAME)
        self.assertEqual([c.kwargs["params"]["sku"] for c in get.call_args_list], [NAME, SKU])
        self.assertEqual(len(offers), 1)
        self.assertIn("Name: 0 Einträge", offers.note)
        self.assertIn("SKU: 1 Einträge", offers.note)

    @patch("market.get")
    def test_empty_result_explains_what_was_dropped(self, get):
        get.return_value = answer([row(item={"sku": "903;6"}), row(archived=True), row(currencies=None)])
        offers = backpack_listings(SKU, "token", NAME)
        self.assertEqual(list(offers), [])
        self.assertIn("1 andere Variante", offers.note)
        self.assertIn("1 archiviert", offers.note)
        self.assertIn("1 ohne Preis", offers.note)

    @patch("marketplaces.crate_listings", return_value=[])
    @patch("marketplaces.stn_listings", return_value=[])
    @patch("marketplaces.scrap_listings", return_value=[])
    @patch("market.everyday_listings", return_value=[])
    @patch("market.get")
    def test_collect_listings_puts_the_remark_into_the_source_report(self, get, everyday, scrap, stn, crate):
        get.return_value = answer([row("sell")])
        offers, errors, reports = collect_listings(NAME, SKU, "token")
        report = next(r for r in reports if r.source == "backpack.tf")
        self.assertEqual((report.state, report.count), ("Abgefragt", 1))
        self.assertIn("Abfrage per Name", report.message)


class BackpackLimitTests(unittest.TestCase):
    """backpack.tf allows only a few snapshot requests a minute: spend them carefully."""

    def setUp(self):
        import market
        import market_apis
        import throttle
        market._BPTF_FORM["form"] = None
        throttle.reset()
        market_apis.reset()
        for cleanup in (market_apis.reset, throttle.reset, lambda: market._BPTF_FORM.update(form=None)):
            self.addCleanup(cleanup)

    @patch("market.get")
    def test_the_spelling_that_worked_is_the_only_one_asked_afterwards(self, get):
        get.side_effect = [answer([]), answer([row("sell")]), answer([row("sell")]), answer([])]
        backpack_listings(SKU, "token", NAME)                      # name: empty, then sku: works
        self.assertEqual(get.call_count, 2)
        get.reset_mock()
        get.side_effect = [answer([])]
        backpack_listings("205;6;kt-3", "token", "Other Name")     # learned: only the SKU form, one request
        self.assertEqual([c.kwargs["params"]["sku"] for c in get.call_args_list], ["205;6;kt-3"])

    @patch("market.get")
    def test_one_listing_is_one_piece_unless_it_states_an_amount(self, get):
        get.return_value = answer([row("sell"), row("buy", keys=0, metal=40, amount=3)])
        offers = backpack_listings(SKU, "token", NAME)
        self.assertEqual({o.side: o.stock for o in offers}, {"sell": 1, "buy": 3})

    def test_plan_sets_the_pace(self):
        import market_apis
        import throttle
        self.assertEqual(throttle._policy("backpack.tf")[0], 10.0)
        market_apis.configure(bptf_plan="premium")
        self.assertEqual(throttle._policy("backpack.tf")[0], 1.5)
        market_apis.configure(bptf_plan="standard")
        self.assertEqual(throttle._policy("backpack.tf")[0], 10.0)
        market_apis.configure(bptf_plan="nonsense", bptf_scan="nonsense")
        self.assertEqual((market_apis._config["bptf_plan"], market_apis._config["bptf_scan"]), ("standard", "others"))

    def run_collect(self, bulk, mode, others):
        import market_apis
        market_apis.configure(bptf_scan=mode)
        everyday = [Listing("sell", {"keys": 0, "metal": 5}, "S", "everyday.tf", "u", stock=2)] if others else []
        with patch("marketplaces.crate_listings", return_value=[]), patch("marketplaces.stn_listings", return_value=[]),                 patch("marketplaces.scrap_listings", return_value=[]), patch("market.everyday_listings", return_value=everyday),                 patch("market.backpack_listings", return_value=[]) as bp:
            offers, errors, reports = collect_listings(NAME, SKU, "token", bulk=bulk)
        return bp, {r.source: r for r in reports}

    def test_scan_modes(self):
        bp, reports = self.run_collect(bulk=True, mode="others", others=False)
        bp.assert_not_called()
        self.assertEqual(reports["backpack.tf"].state, "Übersprungen")
        bp, reports = self.run_collect(bulk=True, mode="others", others=True)
        bp.assert_called_once()
        self.assertEqual(reports["backpack.tf"].state, "Abgefragt")
        bp, reports = self.run_collect(bulk=True, mode="never", others=True)
        bp.assert_not_called()
        self.assertEqual(reports["backpack.tf"].state, "Übersprungen")
        bp, reports = self.run_collect(bulk=True, mode="always", others=False)
        bp.assert_called_once()
        # a single item (price comparison, Robo-Teile) always asks backpack.tf, whatever the scan setting
        bp, reports = self.run_collect(bulk=False, mode="never", others=False)
        bp.assert_called_once()


class OverviewTests(unittest.TestCase):
    ITEM = {"name": NAME, "sku": SKU}

    def test_every_market_gets_a_row_with_status_reason_and_link(self):
        reports = [SourceReport("everyday.tf", "Nicht erreichbar", "leere Seite", 0, "u"),
                   SourceReport("STN.Trading", "Nicht gelistet", "führt die Variante nicht", 0, "u"),
                   SourceReport("scrap.tf", "Manuell prüfen", "Steam-Anmeldung erforderlich", 0, "u"),
                   SourceReport("Crate.tf", "Nicht gelistet", "nicht vorhanden", 0, "u")]
        rows = {r["Markt"]: r for r in desk.source_rows(self.ITEM, reports, token="")}
        self.assertEqual(set(rows), set(desk.SITES))
        self.assertEqual(rows["STN.Trading"]["Status"], "Nicht gelistet")
        self.assertIn("Token", rows["backpack.tf"]["Hinweis"])
        self.assertIn("Handelsbrowser", rows["scrap.tf"]["Hinweis"])
        for site in desk.CASH_SITES:
            self.assertIn("Echtgeld", rows[site]["Hinweis"])
        self.assertIn("search=", rows["everyday.tf"]["Seite"])
        self.assertTrue(all(r["Seite"].startswith("https://") for r in rows.values()))

    def test_token_removes_the_token_hint(self):
        rows = {r["Markt"]: r for r in desk.source_rows(self.ITEM, [SourceReport("backpack.tf", "Abgefragt", "0 passende", 0, "u")], token="abc")}
        self.assertNotIn("Token", rows["backpack.tf"]["Hinweis"])
        self.assertEqual(rows["backpack.tf"]["Status"], "Abgefragt")

    @patch("market.reference_price", return_value={"buy": {"keys": 0, "metal": 50}, "sell": {"keys": 0, "metal": 61.11}, "time": 1796000000})
    @patch("market.collect_listings")
    def test_empty_comparison_shows_the_market_overview_open(self, collect, price):
        collect.return_value = ([], ["everyday.tf: leer"], [SourceReport("everyday.tf", "Nicht erreichbar", "leer", 0, "u")])
        app = AppTest.from_file(str(Path(__file__).with_name("app.py")), default_timeout=20).run()
        app.session_state["results"] = [self.ITEM]
        app.run()
        titles = [e.label for e in app.expander]
        self.assertTrue(any(t.startswith("Alle Märkte im Überblick") for t in titles), titles)
        self.assertFalse(app.exception)


if __name__ == "__main__":
    unittest.main()
